"""``testerkit validate``, a profile without a sequence: its keys and sweeps against the
project's tests, which are read and never run."""

from __future__ import annotations

import ast
import configparser
import fnmatch
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from testerkit.config_errors import ConfigError, with_file
from testerkit.execution.profile_steps import (
    ambiguous_key_error,
    ambiguous_keys,
    check_discovered_steps,
    discovered_entry,
    discovered_keys,
    discovered_replaced,
    no_test_error,
    static_tests,
    unmatched_keys,
)
from testerkit.execution.sequence import CodeLayers, StepVectors, StepWarning, check_sequence
from testerkit.execution.test_source import source_loader
from testerkit.models.sequence import CodeStep, SequenceConfig, SequenceStep

if TYPE_CHECKING:
    from testerkit.cli.validate_profiles import ProfileCheck
    from testerkit.models.project import ProfileConfig

# The one step each test is made into; its name is swapped for the test's in every answer.
_STEP = "discovered_test"

_CONFIG_FILES = (
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
)
# The pytest settings that decide what a project's tests are, with the values under which
# reading the tests gives what pytest finds: pytest's own, and those of `testerkit init`.
_SAME = {
    "python_files": ({"test_*.py", "*_test.py"}, {"test_*.py"}),
    "python_functions": ({"test"}, {"test_*"}),
    "python_classes": ({"Test"},),
}
_SETTINGS = ("testpaths", *_SAME)
# The folders that reading the tests leaves out (profile_steps.static_tests).
_SKIPPED = (".*", "build", "dist", "node_modules", "venv", "*.egg")


def check_discovered(
    root: Path,
    path: Path,
    profile: ProfileConfig,
    found: ProfileCheck,
    on_file: Callable[[Path | None], None],
    roles: set[str],
) -> None:
    """Put what *profile* (of the file *path*) says of the project's tests into *found*."""
    name = path.stem
    try:
        check_discovered_steps(name, profile)
    except ConfigError as exc:
        found.errors.append(with_file(exc, path))
        return
    files: list[Path] = []
    partial: list[Path] = []

    def read(file: Path, tree: ast.Module | None) -> None:
        on_file(file)
        if _nested(root, file.relative_to(root).as_posix()):
            return
        files.append(file.relative_to(root))
        if tree is None or _only_in_part(tree):
            partial.append(file)

    tests = [t for t in static_tests(root, on_file=read) if not _nested(root, t[2])]
    settings = _pytest_settings(root, on_file, files, [t[1] for t in tests])
    ambiguous = ambiguous_keys(profile, tests)
    for key, nodes in ambiguous.items():
        error = ambiguous_key_error(name, key, nodes)
        # pytest, so set up, can see fewer of them than reading does.
        if settings:
            found.previews.append(
                f"note: {error.problem} that can be read, and pytest may see other ones "
                f"({', '.join(settings)}); {error.fix}"
            )
        else:
            found.errors.append(with_file(error, path))
    for key in unmatched_keys(profile, tests):
        error = no_test_error(name, key)
        why = []
        if partial:
            unread = ", ".join(sorted(f.relative_to(root).as_posix() for f in partial))
            why.append(f"read only in part: {unread}")
        if settings:
            why.append(f"pytest may find tests that are not read ({', '.join(settings)})")
        if why:
            found.previews.append(f"note: {error.problem} that can be read; {'; '.join(why)}")
        else:
            found.errors.append(with_file(error, path))

    source = source_loader(root, on_file, of_a_step=False)

    def load(step: CodeStep) -> tuple[Callable[..., object] | None, CodeLayers]:
        func, code = source(step)
        code.fixtures = code.fixtures | roles  # a station role is a fixture of the run
        return func, code

    for cls_name, func_name, node_id in tests:
        keys = discovered_keys(profile, cls_name, func_name, node_id)
        if keys and not ambiguous.keys() & set(keys):
            _check_test(path, profile, (cls_name, func_name, node_id), keys, load, found)


def _check_test(
    path: Path,
    profile: ProfileConfig,
    test: tuple[str | None, str, str],
    keys: list[str],
    load: Callable[[CodeStep], tuple[Callable[..., object] | None, CodeLayers]],
    found: ProfileCheck,
) -> None:
    """One test as the only step of a sequence, with what the profile gives it laid over."""
    cls_name, func_name, node_id = test
    shown = f"{cls_name}/{func_name}" if cls_name else func_name
    replaces_sweeps = "sweeps" in discovered_replaced(profile, *test)

    def read(replace: bool, step: CodeStep):
        try:
            func, code = load(step)
        except (ConfigError, LookupError):
            return None, CodeLayers(partial=True)  # not what a sequence step can read
        if replace:
            code.sweeps = []
        return func, code

    def check(step: SequenceStep, replace: bool, **answers) -> list[str]:
        sequence = SequenceConfig(id="tests", main=[step])
        return check_sequence(sequence, path, lambda s: read(replace, s), **answers)

    bare = SequenceStep(name=_STEP, test=node_id)
    counted: list[StepVectors] = []
    warned: list[StepWarning] = []
    try:
        entry = discovered_entry(profile, *test)
        step = SequenceStep.model_validate(
            {
                "name": _STEP,
                "test": node_id,
                # The entry holds a sequence's sweep models, which the dump remarks on.
                **entry.model_dump(exclude_unset=True, warnings=False),
            }
        )
        lines = check(step, replaces_sweeps, counted=counted, warned=warned)
    except ValueError as exc:
        try:
            check(bare, False)
        except ValueError as own:
            if str(own) == str(exc):
                return  # the test has the fault without the profile
        found.errors.append(_of_the_key(exc, path, profile, keys, shown))
        return
    found.previews += [line.replace(_STEP, shown) for line in lines]
    found.vectors += [v.model_copy(update={"step": shown}) for v in counted]
    found.warnings += [
        w.model_copy(update={"step": shown, "problem": w.problem.replace(_STEP, shown)})
        for w in warned
    ]


def _of_the_key(
    error: Exception, path: Path, profile: ProfileConfig, keys: list[str], shown: str
) -> ConfigError:
    """*error* of the made-up step, as an error of the profile's key."""
    name = path.stem
    if not isinstance(error, ConfigError):
        return ConfigError(file=path, field=f"steps.{keys[0]}", problem=f"{name!r}: {error}")
    rest = (error.field or "").partition(_STEP)[2].lstrip(".")
    stated = [k for k in keys if rest.split(".")[0] in profile.steps[k].model_fields_set]
    key = (stated or keys)[-1]
    problem = error.problem.removeprefix(f"step {_STEP!r}: ").replace(_STEP, shown)
    return ConfigError(
        file=path,
        field=".".join(filter(None, ["steps", key, rest])),
        problem=f"profile {name!r}: {problem.removeprefix(f'profile {name!r}: ')}",
        fix=error.fix,
    )


def _pytest_settings(
    root: Path,
    on_file: Callable[[Path | None], None],
    files: list[Path],
    functions: list[str],
) -> list[str]:
    """The settings, as ```name` in file``, under which pytest may not find just what was
    read: the test *files* and their test *functions*. pytest's own reader of them is private,
    so their values are compared here."""
    found: list[str] = []
    for file_name in _CONFIG_FILES:
        on_file(root / file_name)
        try:
            settings = _written(root / file_name)
        except (OSError, ValueError, configparser.Error):
            found.append(f"a file that cannot be read, {file_name}")
            continue
        for name, value in settings.items():
            if name not in (*_SETTINGS, "addopts"):
                continue
            words = value.split() if isinstance(value, str) else [str(v) for v in value]
            if name == "testpaths":
                same = _holds_all(root, words, files)
            elif name == "addopts":
                same = not any(_narrows(root, word) for word in words)
            else:
                same = set(words) in _SAME[name] and (
                    name == "python_classes"
                    or all(
                        any(_selects(pattern, read) for pattern in words)
                        for read in (
                            functions if name == "python_functions" else [f.name for f in files]
                        )
                    )
                )
            if not same:
                found.append(f"`{name}` in {file_name}")
    return found


def _written(path: Path) -> dict[str, Any]:
    """The pytest settings that the file at *path* writes, none for a missing file."""
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toml":
        data = tomllib.loads(text)
        if path.name != "pyproject.toml":
            return data.get("pytest", {})
        table = data.get("tool", {}).get("pytest", {})
        return {**table, **table.get("ini_options", {})}
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read_string(text)
    section = "tool:pytest" if path.name == "setup.cfg" else "pytest"
    return dict(ini[section]) if ini.has_section(section) else {}


def _holds_all(root: Path, testpaths: list[str], files: list[Path]) -> bool:
    """Whether ``testpaths`` names folders that are read, with every test file under them."""
    folders = [Path(p) for p in testpaths]
    read = all(
        not folder.is_absolute()
        and not any(c in str(folder) for c in "*?[")
        and not any(part == ".." or _skipped(part) for part in folder.parts)
        and not _nested(root, f"{folder.as_posix()}/x.py")
        for folder in folders
    )
    return read and all(any(file.is_relative_to(f) for f in folders) for file in files)


def _narrows(root: Path, word: str) -> bool:
    """Whether a word of ``addopts`` can change which tests pytest finds."""
    if any(name in word for name in _SETTINGS):
        return True
    if word.startswith("-"):
        options = ("--config-file", "--rootdir", "--ignore", "--deselect", "--import-mode")
        return word.startswith(("-c", "-p", *options))
    return "/" in word or "::" in word or word.endswith(".py") or (root / word).exists()


def _selects(pattern: str, name: str) -> bool:
    """pytest's rule: a pattern with a glob character is a glob, any other is a prefix."""
    if any(c in pattern for c in "*?["):
        return fnmatch.fnmatch(name, pattern)
    return name.startswith(pattern)


def _skipped(folder: str) -> bool:
    return any(fnmatch.fnmatch(folder, pattern) for pattern in _SKIPPED)


def _nested(root: Path, test: str) -> bool:
    """Whether the file of *test* belongs to a project inside this one."""
    folders = Path(test.partition("::")[0]).parents
    return any((root / f / "testerkit.yaml").is_file() for f in folders if f.parts)


def _only_in_part(tree: ast.Module) -> bool:
    """Whether a test file can have tests that reading it does not show."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "globals":
            return True
    for node in tree.body:
        if isinstance(node, ast.ImportFrom | ast.Import):
            if any(a.name == "*" or _names_a_test(a.asname or a.name) for a in node.names):
                return True
        elif isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and _names_a_test(t.id) for t in node.targets):
                return True
        elif isinstance(node, ast.If | ast.Try | ast.For | ast.While | ast.With):
            return True
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            if any(not (isinstance(b, ast.Name) and b.id == "object") for b in node.bases):
                return True
            if any(isinstance(n, ast.ClassDef) and n.name.startswith("Test") for n in node.body):
                return True
    return False


def _names_a_test(name: str) -> bool:
    return name.startswith(("test", "Test"))

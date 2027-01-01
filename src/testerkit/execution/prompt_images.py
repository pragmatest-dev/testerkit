"""The picture of a prompt (``image:``): a file in the project.

Read, checked and kept before the first step (and checked by ``testerkit validate``), so that
a run never meets a picture that is missing or unusable.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from testerkit.config_errors import ConfigError
from testerkit.data._catalog_keys import CONTENT_FOLDER
from testerkit.data.pictures import PICTURE_NAMES, picture_ending, picture_is_cut_off
from testerkit.models.names_and_units import get_project_root, project_folder
from testerkit.models.sequence import SequenceConfig
from testerkit.models.test_config import PromptConfig

if TYPE_CHECKING:
    from testerkit.data.files import FileStore

# The pictures this run has kept, by ``image:`` as written: a file renamed or changed while
# the run goes on changes nothing.
_kept: dict[str, str] = {}


def picture_file(image: str, root: Path | None = None) -> Path:
    """The file that ``image:`` names, a path from the project's folder *root*.

    Raises:
        ConfigError: it is not a file, or a link leads it out of the project.
    """
    root = (root or get_project_root() or project_folder() or Path.cwd()).resolve()
    if "\0" in image:
        raise ConfigError(
            field="image",
            problem=f"the picture {image!r} has a NUL character in its path",
            fix="correct the path",
        )
    file = (root / image).resolve()
    if not file.is_relative_to(root):
        raise ConfigError(
            field="image",
            problem=f"the picture {image!r} is outside the project",
            fix=f"copy it into the project's folder, such as images/; {PICTURE_NAMES}",
        )
    if not file.is_file():
        raise ConfigError(
            field="image",
            problem=f"there is no picture {image!r} in the project ({root})",
            fix=(
                f"add the file ({PICTURE_NAMES}), or correct the path: it starts at the "
                "project's folder"
            ),
        )
    return file


def read_picture(image: str, root: Path | None = None) -> tuple[bytes, str]:
    """The bytes of the picture ``image:`` names, and the ending its content gives it.

    Raises:
        ConfigError: there is no such file, it cannot be read, or it is no picture that
            TesterKit shows.
    """
    file = picture_file(image, root)
    fix = f"use a {PICTURE_NAMES} file"
    try:
        data = file.read_bytes()
    except OSError as exc:
        problem = f"the picture {image!r} cannot be read ({exc.strerror})"
        raise ConfigError(field="image", problem=problem, fix=fix) from exc
    if (ending := picture_ending(data)) is None:
        if not data:
            what = "is empty"
        elif picture_is_cut_off(data):
            what = "is cut off"
        else:
            what = f"is not a {PICTURE_NAMES} picture"
        raise ConfigError(field="image", problem=f"the picture {image!r} {what}", fix=fix)
    return data, ending


def keep_picture(image: str, store: FileStore) -> str:
    """Keep the picture ``image:`` names in *store*, once in a run; return its address.

    Raises:
        ConfigError: as :func:`read_picture`, or the files store cannot be written.
    """
    if (uri := _kept.get(image)) is None:
        data, ending = read_picture(image)
        try:
            uri = _kept[image] = store._keep_content(data, ending)
        except OSError as exc:
            folder = f"{store._backend.root}/{CONTENT_FOLDER}"
            raise ConfigError(
                field="image",
                problem=f"the picture {image!r} cannot be saved in {folder} ({exc})",
                fix="make that a folder TesterKit can write to",
            ) from exc
    return uri


def forget_pictures() -> None:
    """A new run reads its pictures again."""
    _kept.clear()


def picture_problem(
    prompt: PromptConfig, field: str, root: Path | None = None, store: FileStore | None = None
) -> ConfigError | None:
    """What is wrong with the picture of *prompt*, named *field*; ``None`` when nothing is.

    With a *store*, a good picture is kept there, for the run to use.
    """
    if prompt.image is None:
        return None
    try:
        if store is None:
            read_picture(prompt.image, root)
        else:
            keep_picture(prompt.image, store)
    except ConfigError as exc:
        return ConfigError(field=f"{field}.image", problem=exc.problem, fix=exc.fix)
    return None


def check_prompt_pictures(
    prompts: Mapping[str, PromptConfig | None],
    within: str = "prompts",
    root: Path | None = None,
    store: FileStore | None = None,
) -> None:
    """Every picture of the named *prompts* is usable; *within* is the key that holds them."""
    for name, prompt in prompts.items():
        if prompt is None:
            continue
        if problem := picture_problem(prompt, f"{within}.{name}", root, store):
            raise problem


def _prompts_in(value: Any, field: str) -> Iterator[tuple[str, PromptConfig]]:
    if isinstance(value, PromptConfig):
        yield field, value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            # a sequence's main list is named by the word its file writes
            word = value.keyed_word(name) if isinstance(value, SequenceConfig) else name
            yield from _prompts_in(getattr(value, name), f"{field}.{word}".lstrip("."))
    elif isinstance(value, Mapping):
        for key, item in value.items():
            yield from _prompts_in(item, f"{field}.{key}".lstrip("."))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            name = getattr(item, "name", None)
            label = name if isinstance(name, str) else index
            yield from _prompts_in(item, f"{field}.{label}".lstrip("."))


def picture_problems(definition: object, root: Path | None = None) -> list[ConfigError]:
    """What is wrong with the pictures of every prompt a loaded file writes."""
    return [
        problem
        for field, prompt in _prompts_in(definition, "")
        if (problem := picture_problem(prompt, field, root)) is not None
    ]

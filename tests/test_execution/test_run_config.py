"""The run configuration a run saves (``run_config.yaml``) and its ``config_hash``.

Nothing here spawns a daemon. That the git state does not change the hash is in
``test_recent_inputs.py``, which has a committed repository.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import RunStarted
from testerkit.data.schemas import ADDITIVE_RUN_COLUMNS, RUN_ROW_SCHEMA
from testerkit.execution.run_config import config_files, inline_key, key_place, project_key
from testerkit.execution.run_config import config_hash as hash_of
from testerkit.execution.run_scope import RunScope
from testerkit.pytest_plugin import run_config as run_config_plugin
from testerkit.store import kind_yaml_files, parse_file_map
from tests.polling import wait_until
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]


class TestKeys:
    def test_from_the_project_folder_else_the_full_path(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        inside = project / "stations" / "a.yaml"
        outside = tmp_path / "elsewhere" / "a.yaml"
        assert project_key(inside, project) == "stations/a.yaml"
        assert project_key(outside, project, "station") == "stations/_outside/a.yaml"

    def test_inline(self) -> None:
        assert inline_key("sequence") == "sequences/_inline/inline.yaml"
        assert inline_key("profile") == "profiles/_inline/inline.yaml"

    def test_a_key_stays_in_the_rebuilt_folder(self, tmp_path: Path) -> None:
        for key in ("/shared/a.yaml", "../a.yaml"):
            with pytest.raises(ValueError):
                key_place(key, tmp_path)

    @pytest.mark.parametrize("name", ["_inline", "_outside"])
    def test_the_folder_is_reserved(self, tmp_path: Path, name: str) -> None:
        folder = tmp_path / "sequences" / name
        folder.mkdir(parents=True)
        (folder / "inline.yaml").write_text("steps: []\n")
        with pytest.raises(ValueError, match="reserved"):
            list(kind_yaml_files(tmp_path / "sequences"))


class TestConfigHashColumn:
    def test_additive_nullable_run_column(self) -> None:
        assert {"config_hash", "run_config_uri"} <= set(ADDITIVE_RUN_COLUMNS)
        field = RUN_ROW_SCHEMA.field("config_hash")
        assert field.nullable

    def test_flows_run_scope_to_run_started(self) -> None:
        scope = RunScope(
            uut_serial="SN-CFG", station_definition=None, config_hash="c" * 64
        )  # fmt: skip
        assert scope.test_run.config_hash == "c" * 64
        assert RunStarted.model_fields["config_hash"].default is None


def saved_run(
    pytester: pytest.Pytester, *args: str, run_id: str | None = None
) -> tuple[str, dict[str, str], str]:
    """One inner run: its ``run_config.yaml`` text, its files, and the run row's hash."""
    run_id = run_id or str(uuid.uuid4())
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_RUN_ID", run_id)
        env.setenv("_TESTERKIT_SESSION_ID", run_id)
        proc = run_pytest(
            pytester, f"--uut-serial-number=SN-{uuid.uuid4().hex[:10]}", "-p",
            "no:cacheprovider", *args,
        )  # fmt: skip
    assert proc.ret == 0, proc.stdout.str()
    (file,) = (resolve_data_dir() / "files").glob(f"*/{run_id}/run_config*.yaml")
    text = file.read_bytes().decode("utf-8")
    row = wait_until(lambda: RunsQuery().get(run_id), timeout=60, what="the run row")
    assert row.config_hash is not None
    return text, parse_file_map(text), row.config_hash


def _assert_every_row_links(run_id: str, field: str, text: str) -> None:
    """Each row of the run file holds the address of the file with *text*."""
    wait_until(
        lambda: getattr(RunsQuery().get(run_id), "file_path", None),
        timeout=60,
        what="the run file",
    )
    row = RunsQuery().get(run_id)
    assert row is not None and row.file_path
    uri = getattr(row, field)
    rows = pq.read_table(row.file_path, columns=["record_type", field]).to_pylist()
    assert {r[field] for r in rows} == {uri}
    assert {"run", "step", "vector"} <= {r["record_type"] for r in rows}
    assert (resolve_data_dir() / "files" / uri.removeprefix("file://")).read_text() == text


def _project(pytester: pytest.Pytester) -> Path:
    project = pytester.path
    (project / "stations").mkdir()
    (project / "pytest.ini").write_text(INI)
    (project / "testerkit.yaml").write_text("name: demo\n")
    (project / "stations" / "bench_a.yaml").write_text("# by the door\nname: Bench A\n")
    (project / "test_x.py").write_text("def test_ok(context):\n    pass\n")
    return project


def test_a_run_saves_the_files_it_used_as_written(pytester: pytest.Pytester) -> None:
    project = _project(pytester)
    (project / "stations" / "unused.yaml").write_text("name: Unused\n")
    sections = resolve_data_dir() / "files" / "_sections"
    before = set(sections.rglob("*.json"))
    # A sweep, so that the run file has vector rows too.
    (project / "test_x.py").write_text(
        "import pytest\n\n\n@pytest.mark.parametrize('v', [1, 2])\n"
        "def test_ok(context, v):\n    pass\n"
    )
    run_id = str(uuid.uuid4())
    text, files, config_hash = saved_run(pytester, "--station-definition=bench_a", run_id=run_id)
    _assert_every_row_links(run_id, "run_config_uri", text)
    assert files == {
        "testerkit.yaml": "name: demo\n",
        "stations/bench_a.yaml": "# by the door\nname: Bench A\n",
    }
    assert config_hash == hash_of(files)
    assert set(sections.rglob("*.json")) == before


@pytest.mark.parametrize("given_as", ["path", "id"])
def test_a_definition_given_by_path_is_saved(
    pytester: pytest.Pytester, tmp_path_factory: pytest.TempPathFactory, given_as: str
) -> None:
    """The saved files are the ones the run used: given by path, also one outside
    ``stations/`` with its base, or outside the project (#409)."""
    project = pytester.path
    outside = tmp_path_factory.mktemp("elsewhere")
    for folder in ("stations", "config"):
        (project / folder).mkdir()
    (project / "pytest.ini").write_text(INI)
    (project / "testerkit.yaml").write_text("name: demo\n")
    (project / "stations" / "bench_a.yaml").write_text("name: Bench A\n")
    (project / "config" / "bench_base.yaml").write_text("name: Base\n")
    # One id in two places: the file that was given is saved.
    (project / "config" / "bench_a.yaml").write_text("base: bench_base\nname: Bench A\n")
    (outside / "rig.yaml").write_text("name: Rig\n")
    (project / "test_x.py").write_text("def test_ok(context):\n    pass\n")
    args = (
        ["--station-definition=config/bench_a.yaml", f"--fixture-definition={outside / 'rig.yaml'}"]
        if given_as == "path"
        else ["--station-definition=bench_a"]
    )
    _, files, _ = saved_run(pytester, *args)
    if given_as == "id":
        assert set(files) == {"testerkit.yaml", "stations/bench_a.yaml"}
        return
    assert set(files) == {
        "testerkit.yaml",
        "config/bench_a.yaml",
        "config/bench_base.yaml",
        "fixtures/_outside/rig.yaml",
    }


def test_two_outside_files_of_one_name_stop_the_launch(
    pytester: pytest.Pytester,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _project(pytester)
    one, other = (tmp_path_factory.mktemp(name) / "main.yaml" for name in ("one", "other"))
    for file in (one, other):
        file.write_text("steps:\n  - name: ok\n    test: test_x.py::test_ok\n")
    (project / "sequences").mkdir()
    shutil.copy(one, project / "sequences" / "main.yaml")
    (project / "test_x.py").write_text(
        "def test_ok(context):\n    pass\n\n\ndef test_too(context):\n    pass\n"
    )
    # No launch can name two such files today, so the sequence's files are given here.
    monkeypatch.setattr(run_config_plugin, "sequence_files", lambda *_: [one, other])
    session_id = str(uuid.uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)

    proc = run_pytest(pytester, "--uut-serial-number=SN-CLASH", "--sequence=main")

    # One usage error before any test, not a setup error on each.
    assert proc.ret == pytest.ExitCode.USAGE_ERROR
    said = proc.stdout.str() + proc.stderr.str()
    assert said.count("both be saved as") == 1
    assert str(one) in said and str(other) in said and "sequences/_outside/main.yaml" in said
    assert not list((resolve_data_dir() / "files").glob(f"*/{session_id}/run_config*"))


def test_the_sequences_a_sequence_calls_are_saved(pytester: pytest.Pytester) -> None:
    project = _project(pytester)
    (project / "sequences").mkdir()
    (project / "sequences" / "main.yaml").write_text(
        "steps:\n  - name: power\n    sequence: rail\n"
    )
    (project / "sequences" / "rail.yaml").write_text(
        "steps:\n  - name: ok\n    test: test_x.py::test_ok\n"
    )
    _, files, _ = saved_run(pytester, "--sequence=main")
    assert {k for k in files if k.startswith("sequences/")} == {
        "sequences/main.yaml",
        "sequences/rail.yaml",
    }


def test_a_file_that_is_not_utf8_is_named(tmp_path: Path) -> None:
    file = tmp_path / "bench.yaml"
    file.write_bytes("name: Pr\u00fcfplatz\n".encode("latin-1"))
    with pytest.raises(ConfigError, match="not UTF-8") as refused:
        config_files([file], tmp_path)
    assert "bench.yaml" in str(refused.value)


def test_the_hash_is_over_paths_and_texts_in_a_fixed_form() -> None:
    files = {"testerkit.yaml": "name: demo\n", "stations/a.yaml": "name: a\n"}
    assert hash_of(files) == ("8b7efa0474b7568763671066c2ff54145133e59c0a45c04c94642b3c5011a56f")
    assert hash_of(dict(reversed(files.items()))) == hash_of(files)
    crlf = {path: text.replace("\n", "\r\n") for path, text in files.items()}
    assert hash_of(crlf) == hash_of(files)
    assert hash_of({"a": "x\r"}) != hash_of({"a": "x\n"})
    assert hash_of({"a": "bc"}) != hash_of({"ab": "c"})

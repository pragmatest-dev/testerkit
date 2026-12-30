"""Run config provenance: the manifest, section source kinds, the phase decision, config_hash.

Git is real (a throwaway repo under ``tmp_path``, ``GIT_*`` stripped); nothing here spawns a
daemon.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from testerkit.data.events import RunStarted
from testerkit.data.schemas import ADDITIVE_RUN_COLUMNS, RUN_ROW_SCHEMA
from testerkit.execution._git import file_source_kinds
from testerkit.execution.run_scope import RunScope
from testerkit.models.run_config import (
    ConfigSection,
    PhaseDecision,
    RunConfigManifest,
)

pytest_plugins = ["pytester"]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _section(name: str = "bench_a", content_hash: str = "a" * 64) -> ConfigSection:
    return ConfigSection(
        kind="station", name=name, source="committed", path="stations/bench_a.yaml",
        content_hash=content_hash,
    )  # fmt: skip


class TestManifest:
    def test_hash_is_stable_and_follows_the_content(self) -> None:
        one = RunConfigManifest(sections=[_section()])
        same = RunConfigManifest(sections=[_section()])
        other = RunConfigManifest(sections=[_section(content_hash="b" * 64)])
        assert one.config_hash() == same.config_hash()
        assert one.config_hash() != other.config_hash()
        assert len(one.config_hash()) == 64

    def test_derived_from_run_id_is_null_until_a_run_is_derived(self) -> None:
        assert RunConfigManifest().derived_from_run_id is None

    def test_source_kinds(self) -> None:
        kinds = {"committed", "modified", "inline", "env-launch", "unknown"}
        for kind in kinds:
            ConfigSection.model_validate(
                {"kind": "station", "name": "x", "source": kind, "content_hash": "a" * 64}
            )
        with pytest.raises(ValueError):
            ConfigSection.model_validate(
                {"kind": "station", "name": "x", "source": "bogus", "content_hash": "a" * 64}
            )


class TestSourceKinds:
    @pytest.fixture(autouse=True)
    def _no_git_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Under pre-commit GIT_DIR / GIT_INDEX_FILE point at the repo being committed.
        for name in [k for k in os.environ if k.startswith("GIT_")]:
            monkeypatch.delenv(name)

    def test_unknown_when_not_a_repo(self, tmp_path: Path) -> None:
        f = tmp_path / "p.yaml"
        f.write_text("id: p\n")
        with patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(tmp_path.parent)}):
            assert file_source_kinds([f], tmp_path) == {f: "unknown"}

    def test_config_files_in_git_submodule_use_their_own_commit(self, tmp_path: Path) -> None:
        source = tmp_path / "source"
        source.mkdir()
        _git(source, "init", "-q")
        (source / "unchanged.yaml").write_text("id: a\n")
        (source / "changed.yaml").write_text("id: b\n")
        _git(source, "add", ".")
        _git(source, "commit", "-qm", "definitions")

        project = tmp_path / "project"
        project.mkdir()
        _git(project, "init", "-q")
        _git(
            project, "-c", "protocol.file.allow=always", "submodule", "add", str(source), "stations"
        )
        part = project / "part.yaml"
        part.write_text("id: part\n")
        _git(project, "add", ".")
        _git(project, "commit", "-qm", "project")
        assert _git(project, "status", "--porcelain") == ""
        submodule = project / "stations"
        assert _git(submodule, "status", "--porcelain") == ""

        unchanged = submodule / "unchanged.yaml"
        changed = submodule / "changed.yaml"
        untracked = submodule / "untracked.yaml"
        changed.write_text("id: edited\n")
        untracked.write_text("id: untracked\n")
        assert file_source_kinds([part, unchanged, changed, untracked], project) == {
            part: "committed",
            unchanged: "committed",
            changed: "modified",
            untracked: "modified",
        }


class TestSectionStore:
    def test_content_lands_under_its_hash_and_is_written_once(self, tmp_path: Path) -> None:
        from testerkit.execution.run_config import content_hash, section_path, store_section

        content = PhaseDecision(requested="production", phase="development", reasons=["x"])
        digest = store_section(content, tmp_path)
        path = tmp_path / "files" / "_sections" / digest[:2] / f"{digest}.json"
        assert digest == content_hash(content)
        assert section_path(digest, tmp_path) == path
        assert PhaseDecision.model_validate_json(path.read_text()) == content
        path.write_text(path.read_text())  # unchanged bytes, new mtime
        mtime = path.stat().st_mtime_ns
        assert store_section(content, tmp_path) == digest
        assert path.stat().st_mtime_ns == mtime  # not rewritten
        assert [p.name for p in path.parent.iterdir()] == [path.name]  # no temp left

    def test_different_content_has_a_different_file(self, tmp_path: Path) -> None:
        from testerkit.execution.run_config import store_section

        one = store_section(PhaseDecision(phase="a"), tmp_path)
        two = store_section(PhaseDecision(phase="b"), tmp_path)
        assert one != two


class TestConfigHashColumn:
    def test_additive_nullable_run_column(self) -> None:
        assert "config_hash" in ADDITIVE_RUN_COLUMNS
        field = RUN_ROW_SCHEMA.field("config_hash")
        assert field.nullable

    def test_flows_run_scope_to_run_started(self) -> None:
        scope = RunScope(
            uut_serial="SN-CFG", station_definition=None, config_hash="c" * 64
        )  # fmt: skip
        assert scope.test_run.config_hash == "c" * 64
        assert RunStarted.model_fields["config_hash"].default is None


class TestRunWritesItsManifest:
    def test_a_run_stamps_config_hash_and_writes_the_manifest_file(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import json
        import uuid

        from testerkit.analysis.runs_query import RunsQuery
        from testerkit.data.data_dir import resolve_data_dir
        from tests.polling import wait_until
        from tests.test_execution.inner_run import run_pytest
        from tests.test_execution.test_sequence_run import INI

        project = pytester.path
        station_repo = project.parent / f"{project.name}-station-source"
        station_repo.mkdir()
        _git(station_repo, "init", "-q")
        (station_repo / "bench_a.yaml").write_text("name: Bench A\n")
        _git(station_repo, "add", ".")
        _git(station_repo, "commit", "-qm", "station")
        _git(project, "init", "-q")
        _git(
            project,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(station_repo),
            "stations",
        )
        (project / "pytest.ini").write_text(INI)
        (project / "testerkit.yaml").write_text("name: demo\nphases:\n  production:\n")
        (project / "test_x.py").write_text("def test_ok(context):\n    pass\n")
        _git(project, "add", ".gitmodules", "stations", "pytest.ini", "testerkit.yaml", "test_x.py")
        _git(project, "commit", "-qm", "project")
        run_id = str(uuid.uuid4())
        monkeypatch.setenv("_TESTERKIT_RUN_ID", run_id)
        monkeypatch.setenv("_TESTERKIT_SESSION_ID", run_id)
        monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
        proc = run_pytest(
            pytester,
            "--test-phase=production",
            f"--uut-serial=SN-{uuid.uuid4().hex[:10]}",
            "-p",
            "no:cacheprovider",
        )
        assert proc.ret == 0, proc.stdout.str()

        files = list((resolve_data_dir() / "files").glob(f"*/{run_id}/run_config*.json"))
        manifest_files = [f for f in files if not f.name.endswith(".meta.json")]
        assert len(manifest_files) == 1
        manifest = RunConfigManifest.model_validate(json.loads(manifest_files[0].read_text()))
        assert manifest.phase is not None
        assert (manifest.phase.requested, manifest.phase.phase) == ("production", "production")
        station = next(s for s in manifest.sections if s.kind == "station" and s.name == "bench_a")
        assert station.path == "stations/bench_a.yaml"
        assert station.source == "committed"
        assert any(o.name == "--test-phase" and o.value == "production" for o in manifest.overrides)

        for section in manifest.sections:
            stored = resolve_data_dir() / "files" / "_sections" / section.content_hash[:2]
            assert (stored / f"{section.content_hash}.json").is_file()

        row = wait_until(lambda: RunsQuery().get(run_id), timeout=60, what="the run row")
        assert row.config_hash == manifest.config_hash()

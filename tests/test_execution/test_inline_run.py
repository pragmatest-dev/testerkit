"""E1 end to end: an inline sequence and profile run in a project with no saved config."""

from __future__ import annotations

import json
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.models import InlineSequence
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.inline import write_inline_files
from testerkit.models.project import ProfileConfig
from testerkit.models.run_config import RunConfigManifest
from tests.polling import wait_until
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, TEST_RAIL

pytest_plugins = ["pytester"]


def test_inline_bodies_run_with_no_station_part_fixture_or_instrument_files(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = pytester.path
    (project / "tests").mkdir()
    (project / "pytest.ini").write_text(INI)
    (project / "tests" / "test_rail.py").write_text(TEST_RAIL)

    run_id = str(uuid.uuid4())
    sequence = InlineSequence.model_validate(
        {
            "limits": {
                "v_rail": {"low": 3.2, "high": 3.4, "unit": "V"},
                "v_aux": {"low": 1.0, "high": 2.0, "unit": "V"},
            },
            "steps": [{"name": "rail", "test": "tests/test_rail.py::test_rail"}],
        }
    )
    profile = ProfileConfig.model_validate({"mock_instruments": True})
    env = {
        "_TESTERKIT_RUN_ID": run_id,
        "_TESTERKIT_SESSION_ID": run_id,
        **write_inline_files(run_id, resolve_data_dir(), sequence=sequence, profile=profile),
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    for name in (
        "TESTERKIT_USE_AUTO_ANSWERS",
        "TESTERKIT_TEST_PROFILE",
        "TESTERKIT_MOCK_INSTRUMENTS",
    ):
        monkeypatch.delenv(name, raising=False)
    result = run_pytest(
        pytester, f"--uut-serial-number=SN-{uuid.uuid4().hex[:10]}", "-p", "no:cacheprovider"
    )
    assert result.ret == 0, result.stdout.str()
    # No definition lands in the project: no yaml file, no sequences/ or profiles/ folder.
    assert not list(project.rglob("*.yaml"))
    assert not (project / "sequences").exists() and not (project / "profiles").exists()

    files = list((resolve_data_dir() / "files").glob(f"*/{run_id}/run_config*.json"))
    (manifest_file,) = [f for f in files if not f.name.endswith(".meta.json")]
    manifest = RunConfigManifest.model_validate(json.loads(manifest_file.read_text()))
    assert {(s.kind, s.name, s.source, s.path) for s in manifest.sections} == {
        ("sequence", "inline", "inline", None),
        ("profile", "inline", "inline", None),
    }
    assert manifest.derived_from_run_id is None
    for section in manifest.sections:
        stored = resolve_data_dir() / "files" / "_sections" / section.content_hash[:2]
        assert (stored / f"{section.content_hash}.json").is_file()

    row = wait_until(lambda: RunsQuery().get(run_id), timeout=60, what="the run row")
    assert (row.sequence_id, row.profile_id) == ("inline", "inline")
    assert row.config_hash == manifest.config_hash()

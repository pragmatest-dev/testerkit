"""A key written ``null`` is kept when a sequence or profile is written again (Y218 (96))."""

from __future__ import annotations

from pathlib import Path

from testerkit.api.responses import SequenceResponse, with_id
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import SequenceConfig
from testerkit.store import (
    authoring_dump,
    load_profile,
    load_sequence,
    save_profile,
    save_sequence,
)


def test_a_saved_profile_and_sequence_keep_their_clears(tmp_path: Path) -> None:
    profile = ProfileConfig.model_validate(
        {"sequence": "buck", "timeout_seconds": None, "steps": {"rail": {"on_fail": None}}}
    )
    sequence = SequenceConfig.model_validate(
        {"id": "buck", "steps": [{"name": "rail", "test": "t.py::test_a", "on_error": None}]}
    )

    save_profile("p", profile, project_root=tmp_path)
    (tmp_path / "sequences").mkdir()
    save_sequence(sequence, project_root=tmp_path)

    saved = load_profile(tmp_path / "profiles" / "p.yaml")
    assert "timeout_seconds" in saved.model_fields_set
    assert "on_fail" in saved.steps["rail"].model_fields_set
    step = load_sequence(tmp_path / "sequences" / "buck.yaml").steps[0]
    assert "on_error" in step.model_fields_set


def test_a_value_changed_to_null_in_a_file_stays_a_clear(tmp_path: Path) -> None:
    def profile(timeout: float | None) -> ProfileConfig:
        return ProfileConfig.model_validate(
            {
                "sequence": "buck",
                "timeout_seconds": timeout,
                "steps": {"rail": {"timeout_seconds": timeout}},
            }
        )

    save_profile("p", profile(30), project_root=tmp_path)
    save_profile("p", profile(None), project_root=tmp_path)

    saved = load_profile(tmp_path / "profiles" / "p.yaml")
    assert "timeout_seconds" in saved.model_fields_set
    assert "timeout_seconds" in saved.steps["rail"].model_fields_set
    assert saved.timeout_seconds is None and saved.steps["rail"].timeout_seconds is None


def test_what_is_read_says_only_the_clears_that_are_written() -> None:
    """A ``null`` sent back to save is a clear, so a key nobody wrote is not read as one."""
    sequence = SequenceConfig.model_validate(
        {
            "id": "buck",
            "on_fail": None,
            "steps": [{"name": "rail", "test": "t.py::test_a", "timeout_seconds": None}],
        }
    )

    body = with_id(SequenceResponse, sequence).model_dump(mode="json")

    assert body["on_fail"] is None and body["steps"][0]["timeout_seconds"] is None
    assert not {"on_error", "timeout_seconds"} & set(body)
    assert not {"on_fail", "on_error"} & set(body["steps"][0])
    shown = authoring_dump(sequence)
    assert "on_fail: null" in shown and "timeout_seconds: null" in shown
    assert "on_error" not in shown

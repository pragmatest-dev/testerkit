"""A key written ``null`` is kept when a sequence or profile is written again (Y218 (96))."""

from __future__ import annotations

from pathlib import Path

from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import SequenceConfig
from testerkit.store import load_profile, load_sequence, save_profile, save_sequence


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

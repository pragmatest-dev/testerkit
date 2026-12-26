"""The issue templates have the parts of the filed issues, and the procedure can be found."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO = Path(__file__).parents[1]
_TEMPLATES = _REPO / ".github" / "ISSUE_TEMPLATE"
_SKILL = ".claude/skills/work-an-issue/SKILL.md"
_COMMAND = ".claude/commands/decisions.md"
_ISSUE_PARTS = [
    "What happens",
    "Steps to reproduce",
    "What should happen",
    "Done when",
    "Where to look",
    "Docs",
    "Related",
]


@pytest.mark.parametrize(
    ("template", "label", "parts"),
    [
        ("bug_report.md", "bug", _ISSUE_PARTS),
        ("feature_request.md", "enhancement", _ISSUE_PARTS),
        (
            "decision.md",
            "needs-decision",
            ["What happens now", "Options", "Recommendation", "What it blocks"],
        ),
    ],
)
def test_a_template_has_the_parts_of_the_filed_issues(
    template: str, label: str, parts: list[str]
) -> None:
    text = (_TEMPLATES / template).read_text(encoding="utf-8")
    assert f"\nlabels: {label}\n" in text
    assert re.findall(r"^\*\*([A-Z][a-z ]+)", text, re.MULTILINE) == parts


def test_claude_md_points_to_the_skill_and_the_command() -> None:
    text = (_REPO / "CLAUDE.md").read_text(encoding="utf-8")
    assert _SKILL in text
    assert "`/decisions`" in text


@pytest.mark.parametrize("path", [_SKILL, _COMMAND])
def test_the_files_the_procedure_names_exist(path: str) -> None:
    text = (_REPO / path).read_text(encoding="utf-8")
    named = re.findall(r"`((?:docs|\.github)/[^`<>]+\.md|[A-Z]+\.md)`", text)
    assert named
    assert [name for name in named if name != "README.md" and not (_REPO / name).is_file()] == []

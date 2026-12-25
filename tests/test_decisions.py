"""The decision files under ``docs/_internal/decisions``: one file per decision."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

_INTERNAL = Path(__file__).parent.parent / "docs" / "_internal"
_FILES = [p for p in (_INTERNAL / "decisions").glob("*.md") if p.name != "README.md"]
_NAME = re.compile(r"([SY]\d+(?:\.\d+)?)-[a-z0-9-]+\.md")
_HEADER = re.compile(r'---\nid: (\S+)\ndate: \d{4}-\d\d-\d\d\ntitle: "?\S.*\n---\n\n\S')


def test_every_decision_has_a_name_and_a_header_with_its_number() -> None:
    wrong = []
    for path in _FILES:
        name = _NAME.fullmatch(path.name)
        header = _HEADER.match(path.read_text(encoding="utf-8"))
        if name is None or header is None or name[1] != header[1]:
            wrong.append(path.name)
    assert _FILES
    assert not wrong, f"see docs/_internal/decisions/README.md for the form: {sorted(wrong)}"


def test_no_number_is_used_twice() -> None:
    numbers = Counter(path.name.split("-")[0] for path in _FILES)
    twice = sorted(number for number, count in numbers.items() if count > 1)
    assert not twice, f"give the newer decision the next free number: {twice}"


def test_no_decision_is_added_to_the_old_table() -> None:
    old = (_INTERNAL / "explorations" / "sequences-and-yaml.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([SY]\d+) \|", old, flags=re.MULTILINE)
    assert not rows, f"write each as a file in docs/_internal/decisions instead: {rows}"

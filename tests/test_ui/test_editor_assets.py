"""The asset editor: what each action writes, who uses an item, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor.page import open_page
from testerkit.ui.pages.assets import editor
from testerkit.ui.pages.assets import editor_data as data

_FILES = {
    "testerkit.yaml": "name: example\n",
    "instruments/dmm.yaml": "manufacturer: A\nmodel: M1\ntype: dmm\n",
    "instruments/bench_dmm.yaml": "base: dmm\nmodel: M2\n",
    "stations/bench.yaml": """\
name: Bench
instruments:
  meter: {type: dmm, definition: bench_dmm, serial_number: "SN-1", mock: true}
  other: {type: dmm, definition: dmm, serial_number: "SN-2", mock: true}
""",
    "assets/one.yaml": """\
# Kept.
instrument: dmm  # its definition
serial_number: "SN-1"
cal_last: 2026-01-31
""",
}


def _project(root: Path) -> Workspace:
    for name, text in _FILES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def test_uses_changes_and_kinds(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ws.open("asset", "one")
    ed = data.Editor(ws, "one")
    project = data.Project(ws)
    # a role takes a copy of its definition or of one it builds on, by serial number
    assert project.used_by(ed.own) == ["bench › meter"]
    assert project.row("one", ed.own).what == "M1"

    ed.due_after(1)  # to the end of the shorter month
    assert ed.own["cal_due"] == date(2026, 2, 28)
    ed.value("location", "Lab 2")
    ed.value("location", "")
    assert "location" not in ed.own
    ws.save()
    assert "cal_due: 2026-02-28" in ws.text("asset", "one")

    ed.change_kind("station", "bench")
    assert ed.own == {"station": "bench", "serial_number": "SN-1"}
    assert ed.said.startswith("one is a station now. A station has no calibration")
    assert "# its definition" in ws.text("asset", "one")
    assert ws.problems() == []
    ed.value("serial_number", "")
    assert [p.existed_before for p in ws.problems()] == [False]


def test_calibration_words_and_tabs() -> None:
    today = date(2030, 1, 1)
    assert data.calibration(None, today) == ("", "no calibration date")
    assert data.calibration(date(2029, 12, 31), today) == ("fail", "1 day overdue")
    assert data.calibration(date(2030, 1, 27), today) == ("warn", "26 days left")
    assert data.calibration(date(2030, 7, 1), today) == ("", "6 months left")
    row = data.AssetRow(
        id="a", kind="fixture", serial="1", what="x", where="", last=None, due=date(2030, 1, 27)
    )
    assert [t for t in ("all", "due", "instrument", "fixture") if row.on(t, today)] == [
        "all",
        "due",
        "fixture",
    ]


async def test_the_page(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.AssetEditorPage] = []

    async def page() -> None:
        pages.append(editor.AssetEditorPage(Path.cwd(), "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/assets/edit")(page)
        await user.open("/assets/edit")
        await user.should_see("SN-1", retries=50)
        await user.should_see("bench › meter")
        shown = pages[-1]
        with user:
            shown.new_file()
        await user.should_see("needs a serial", retries=50)
        with user:
            shown.rename_file("spare")
        await user.should_see("Renamed to spare", retries=50)
        with user:
            shown._delete()
        await user.should_not_see("needs a serial")
        assert [f.id for f in shown.ws.changed()] == []

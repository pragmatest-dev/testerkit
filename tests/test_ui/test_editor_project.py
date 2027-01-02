"""The project settings editor: what each action writes, what it hides, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

import asyncio
import random
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import EditorProblem, Workspace
from testerkit.execution.redaction import HIDDEN, hide_userinfo
from testerkit.models.project import DEFAULT_ON, PhasePolicy, PolicyName, ProjectConfig
from testerkit.ui.editor.controls import _seen
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.project import editor
from testerkit.ui.pages.project import editor_data as data
from testerkit.ui.pages.stations.editor import StationEditorPage
from testerkit.yaml_save import UnwritableChangeError

_PROJECT = """\
# The bench project.
name: example
default_station: bench  # the usual one
phases:
  production: {require_calibration: true}
required_inputs:
  operator_id: {message: Your badge number, prompt_type: text}
  shift: Which shift?
stream: {checkpoint_interval_seconds: 5}  # no field for this
"""
_FILES = {
    "testerkit.yaml": _PROJECT,
    "stations/bench.yaml": "name: Bench\ninstruments:\n  spare: {type: psu, mock: true}\n",
    "fixtures/jig.yaml": "name: Jig\n",
    "profiles/line.yaml": "test_phase: production\n",
}


def _project(root: Path, text: str | None = None) -> Workspace:
    for name, content in (_FILES | ({"testerkit.yaml": text} if text else {})).items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return Workspace(root)


def _new(ws: Workspace) -> list[str]:
    return [p.problem for p in ws.problems() if not p.existed_before]


def _text(ws: Workspace) -> str:
    return ws.text("project", "testerkit")


def _ed(ws: Workspace) -> data.Editor:
    ws.open("project", "testerkit")
    return data.Editor(ws)


def test_values_change_only_their_lines(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    _ed(ws).value(("server", "url"), "https://results.example")
    _ed(ws).value(("session", "idle_lease_seconds"), 1200)
    _ed(ws).value(("default_fixture",), "jig")
    assert "stream: {checkpoint_interval_seconds: 5}  # no field for this" in _text(ws)
    assert "default_station: bench  # the usual one" in _text(ws)
    assert _new(ws) == []
    _ed(ws).value(("server", "url"), "")
    _ed(ws).value(("session", "idle_lease_seconds"), None)
    _ed(ws).value(("default_fixture",), "")
    assert _text(ws) == _PROJECT
    # what the loader refuses is for validate to say, and Save to hold
    _ed(ws).value(("session", "idle_lease_seconds"), 10)
    assert "idle_lease_seconds" in _new(ws)[0]


def test_every_requirement_has_its_words() -> None:
    listed = [name for name, _ in data.requirements()]
    assert sorted(listed) == sorted(get_args(PolicyName))
    assert listed[: len(DEFAULT_ON)] == list(DEFAULT_ON)
    assert set(data.WORDS) <= set(get_args(PolicyName))


def test_ticks_keep_only_what_differs(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    for phase in ("development", "production"):
        for name in get_args(PolicyName):
            _ed(ws).tick(phase, name)
            found = data.Project(ws)
            assert found.holds(phase, name) != found.holds_usually(phase, name) or (
                (phase, name) == ("production", "require_calibration")
            )
            _ed(ws).tick(phase, name)
    # the one the file stated was not the usual one: back to it is written again
    assert data.Project(ws).written("production", "require_calibration") is True
    assert "development" not in _text(ws)
    assert PhasePolicy().setting("require_committed_files", "production")


def test_phases(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    with pytest.raises(Refused, match="named by profiles/line.yaml"):
        _ed(ws).rename_phase("production", "line")
    with pytest.raises(Refused, match="named by profiles/line.yaml"):
        _ed(ws).delete_phase("production")
    name = _ed(ws).add_phase()
    assert data.Project(ws).phases == ["development", "production", name]
    for text, said in (("", "needs a name"), ("production", "taken"), ("development", "taken")):
        with pytest.raises(Refused, match=said):
            _ed(ws).rename_phase(name, text)
    assert _ed(ws).rename_phase(name, "validation") == "validation"
    _ed(ws).delete_phase("validation")
    assert _text(ws) == _PROJECT
    with pytest.raises(Refused):
        _ed(ws).delete_phase("development")


def test_prompts(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    _ed(ws).prompt_text("shift", "Which shift are you?")
    assert "shift: Which shift are you?" in _text(ws)
    _ed(ws).prompt_kind("shift", "choice")
    assert any("choose" in p for p in _new(ws))
    _ed(ws).prompt_choices("shift", "day, night, day")
    assert ws.content("project", "testerkit")["required_inputs"]["shift"]["choices"] == [
        "day",
        "night",
    ]
    assert _new(ws) == []
    with pytest.raises(Refused, match="TesterKit sets itself"):
        _ed(ws).rename_prompt("shift", "uut_serial")
    with pytest.raises(Refused, match="taken"):
        _ed(ws).rename_prompt("shift", "operator_id")
    assert _ed(ws).rename_prompt("shift", "crew") == "crew"
    added = _ed(ws).add_prompt()
    assert "no text" in _new(ws)[0]
    _ed(ws).delete_prompt(added)
    assert _new(ws) == []


def test_names_and_units(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    dimension = _ed(ws).add_entry("condition_names")
    assert _ed(ws).rename_entry("condition_names", dimension, "temperature") == "temperature"
    _ed(ws).entry_value("condition_names", "temperature", "description", "Chamber air")
    unit = _ed(ws).add_entry("units")
    with pytest.raises(Refused, match="(?i)unit"):
        _ed(ws).rename_entry("units", unit, "V")
    assert _ed(ws).rename_entry("units", unit, "rpm") == "rpm"
    _ed(ws).entry_value("units", "rpm", "quantity", "frequency")
    assert _new(ws) == []
    _ed(ws).delete_entry("condition_names", "temperature")
    _ed(ws).delete_entry("units", "rpm")
    assert _text(ws) == _PROJECT


def test_defaults_offer_what_the_project_has(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ws.open("project", "testerkit")
    found = data.Project(ws)
    assert found.options("default_station") == ["bench"]
    assert found.options("default_profile") == ["line"]
    assert found.options("default_fixture") == ["jig"]


_SECRETS = ("AKIAKEY", "s3cr/et", "urlpass", "12/abc", "notepass", "barepass")
_SECRET_PROJECT = """\
name: example
# old: s3://AKIAKEY:notepass@bucket/x
server: {url: "https://me:urlpass@results.example"}
files: {backend: "s3://AKIAKEY:s3cr/et@bucket/folder"}
session: {abandon_reason: "see ftp://k:12/abc@host"}
required_inputs:
  lot: "Scan from https://op:urlpass@mes.example/lot"
"""


def test_hiding_an_address() -> None:
    assert hide_userinfo("s3://AKIA:ab/cd@bucket/f") == f"s3://{HIDDEN}@bucket/f"
    assert hide_userinfo("s3://AKIA:12/cd@bucket") == f"s3://{HIDDEN}@bucket"
    assert hide_userinfo("me:pw@host", address=True) == f"{HIDDEN}@host"
    assert hide_userinfo("token@host", address=True) == f"{HIDDEN}@host"
    for plain in ("s3://bucket/folder", "http://host:8000/a", "/data/a@b", "file:///mnt/a@b"):
        assert hide_userinfo(plain, address=True) == plain
    for said in ("write to a@b.example", "Mail: a@b"):
        assert hide_userinfo(said) == said
    assert hide_userinfo(hide_userinfo(_SECRET_PROJECT)) == hide_userinfo(_SECRET_PROJECT)


def test_what_is_shown_holds_no_password(tmp_path: Path) -> None:
    ws = _project(tmp_path, _SECRET_PROJECT)
    ws.open("project", "testerkit")
    found = data.Project(ws)
    shown = f"{found.shown}|{found.shown_text()}"
    assert not [s for s in _SECRETS if s in shown], shown
    # typing the dots back would lose the password, so it is refused
    with pytest.raises(Refused, match="whole"):
        _ed(ws).value(("server", "url"), f"https://{HIDDEN}@other.example")
    _ed(ws).value(("server", "url"), "bare:barepass@results.example")
    found = data.Project(ws)
    diff = found.hide("\n".join(change.diff for change in ws.preview()))
    assert f"{HIDDEN}@results.example" in diff
    assert not [s for s in _SECRETS if s in f"{found.shown}|{found.shown_text()}|{diff}"]
    # what was not typed over keeps its text
    assert '"s3://AKIAKEY:s3cr/et@bucket/folder"' in _text(ws)


_VALUES: dict[tuple[str, ...], list[Any]] = {
    ("name",): ["", "a", "two words", "a: b # c", "true", "0043"],
    ("data_dir",): ["", "data", "C:\\runs", "~/x"],
    ("server", "url"): ["", "https://a.example", "- x"],
    ("files", "backend"): ["", "s3://bucket/folder", "{x}"],
    ("default_station",): ["", "bench", "gone"],
    ("mock_instruments",): [True, False, None],
    ("session", "idle_lease_seconds"): [None, 900, 10, -1],
    ("channels", "display_max_points"): [None, 100, 1.5],
    ("multi_site", "child_grace_seconds"): [None, 0.5, 30],
}
_NAMES = ["", "a", "production", "line 2", "uut_serial", "V", "on", "x: y", "operator_id"]


_TEXTS = ["", "Scan it", "on", "Which shift?", "a, b: {c}"]


_EXPECTED = re.compile(
    "needs a name|is taken|always there|is named by|already a shipped unit"
    "|is a run value TesterKit sets|cannot be written into the file without"
)


def test_random_edits_load_or_are_refused(tmp_path: Path) -> None:
    _project(tmp_path)
    pick = random.Random(11)
    made = 0
    ws = _ed(Workspace(tmp_path)).ws
    said, kept, saves, refusals = "", _PROJECT, 0, set()
    for turn in range(170):
        if turn and turn % 40 == 0:  # a short history each time: every change copies it
            if turn % 80:  # back to what the file held
                while ws.can_undo:
                    assert ws.undo()
                assert _text(ws) == kept
            else:  # or save, once nothing speaks against it
                while _new(ws):
                    assert ws.undo()
                if ws.changed():
                    saving = _text(ws)
                    ws.save()
                    assert (tmp_path / "testerkit.yaml").read_text() == saving, turn
                    kept, saves = saving, saves + 1
            ws = _ed(Workspace(tmp_path)).ws
        ed = _ed(ws)
        what = pick.choice(["value", "value", "tick", "phase", "prompt", "entry", "undo"])
        found = data.Project(ws) if what not in ("value", "undo") else None
        try:
            if what == "value":
                path = pick.choice(list(_VALUES))
                ed.value(path, pick.choice(_VALUES[path]))
            elif what == "undo":
                ws.undo()
            elif what == "tick":
                assert found
                ed.tick(pick.choice(found.phases), pick.choice(get_args(PolicyName)))
            elif what == "phase":
                assert found
                name = pick.choice(found.phases)
                pick.choice(
                    [
                        ed.add_phase,
                        lambda: ed.rename_phase(name, pick.choice(_NAMES)),
                        lambda: ed.delete_phase(name),
                    ]
                )()
            elif what == "prompt":
                assert found
                names = list(found.prompts()) or [""]
                name = pick.choice(names)
                if not name or pick.random() < 0.15:
                    ed.add_prompt()
                else:
                    pick.choice(
                        [
                            lambda: ed.prompt_text(
                                name,
                                pick.choice(_TEXTS),
                            ),
                            lambda: ed.prompt_kind(
                                name, pick.choice(["confirm", "choice", "text", "number"])
                            ),
                            lambda: ed.prompt_choices(name, pick.choice(["", "a, b", "on, off"])),
                            lambda: ed.prompt_unit(name, pick.choice(["", "V", "degC"])),
                            lambda: ed.rename_prompt(name, pick.choice(_NAMES)),
                            lambda: ed.delete_prompt(name),
                        ]
                    )()
            else:
                assert found
                mapping = pick.choice(["condition_names", "units"])
                names = list(found.entries(mapping)) or [""]
                name = pick.choice(names)
                if not name or pick.random() < 0.2:
                    ed.add_entry(mapping)
                else:
                    key, value = (
                        ("description", pick.choice(["", "air", "a: b"]))
                        if mapping == "condition_names"
                        else ("quantity", pick.choice(["voltage", "time"]))
                    )
                    pick.choice(
                        [
                            lambda: ed.entry_value(mapping, name, key, value),
                            lambda: ed.rename_entry(mapping, name, pick.choice(_NAMES)),
                            lambda: ed.delete_entry(mapping, name),
                        ]
                    )()
        except (Refused, UnwritableChangeError) as exc:
            refusals.add(str(exc))
            continue
        made += 1
        if _text(ws) == said:
            continue
        said = _text(ws)
        with ws.reading():
            try:
                store.load_project_file(tmp_path)
            except ConfigError as exc:
                assert exc.problem, (turn, said)
        assert "stream: {checkpoint_interval_seconds: 5}" in said, turn
    assert made > 85 and saves, (made, saves)
    assert not [r for r in refusals if not _EXPECTED.search(r)], sorted(refusals)
    while ws.can_undo:
        assert ws.undo()
    assert _text(ws) == kept


def _sent(user: Any) -> str:
    """Everything the server holds for the browser: each element's text, properties and HTML."""
    found = []
    for element in list(user.client.elements.values()):
        found.append(str(element._to_dict()))
    return "\n".join(found)


async def _open(user: Any, pages: list[editor.ProjectEditorPage], tab: str = "") -> None:
    async def page(tab: str = "") -> None:
        pages.append(editor.ProjectEditorPage(Path.cwd(), tab, ""))
        await open_page(pages[-1])

    ui.page("/project/edit")(page)
    await user.open(f"/project/edit?tab={tab}")


async def test_the_page(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.ProjectEditorPage] = []
    async with user_simulation(root=lambda: None) as user:
        await _open(user, pages)
        await user.should_see("When a run does not say", retries=50)
        await user.should_see("Rarely needed")
        shown = pages[-1]
        with user:
            shown._tab("phases")
        await user.should_see("+ Phase", retries=50)
        await user.should_see("Each verify has a limit")
        with user:
            shown.pick("ph|production")
        await user.should_see("In production:", retries=50)
        with user:
            shown._delete_phase("production")
        await user.should_see("named by profiles/line.yaml", retries=50)
        with user:
            shown._tab("prompts")
        await user.should_see("+ Add a prompt", retries=50)
        with user:
            shown.pick("pr|operator_id")
        await user.should_see("Answer", retries=50)
        with user:
            shown._tab("names")
        await user.should_see("+ Add a unit", retries=50)


async def test_the_page_sends_no_password(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path, _SECRET_PROJECT)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.ProjectEditorPage] = []

    def clean(where: str) -> None:
        sent = _sent(user)
        assert not [s for s in _SECRETS if s in sent], (where, [s for s in _SECRETS if s in sent])

    async with user_simulation(root=lambda: None) as user:
        await _open(user, pages)
        await user.should_see("Has a password.", retries=50)
        clean("fields and the YAML of the file")
        assert "results.example" in _sent(user) and f"{HIDDEN}@bucket" in _sent(user)
        shown = pages[-1]
        with user:
            shown._value(("name",), "other")
        await user.should_see("Name changed", retries=50)
        with user:
            shown._value(("server", "url"), "https://me:newpass@results.example")
        await user.should_see("Server address changed", retries=50)
        assert "newpass" not in _sent(user)
        clean("after typing")
        with user:
            shown.save({})
        await user.should_see("results.example", retries=50)
        clean("the save dialog")
        assert "newpass" not in _sent(user)
        with user:
            shown._tab("prompts")
        await user.should_see("+ Add a prompt", retries=50)
        with user:
            shown.pick("pr|lot")
        clean("prompts")


async def test_a_file_that_does_not_load_shows_no_password(
    tmp_path: Path, monkeypatch: Any
) -> None:
    # the model's own message quotes this key
    _project(tmp_path, 'name: x\nphases: {production: {"s3://k:qqq@b": true}}\n')
    monkeypatch.chdir(tmp_path)
    async with user_simulation(root=lambda: None) as user:
        await _open(user, [])
        await user.should_see("does not load", retries=50)
        assert "qqq" not in _sent(user)


async def test_a_project_without_the_file(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    pages: list[editor.ProjectEditorPage] = []
    async with user_simulation(root=lambda: None) as user:
        await _open(user, pages)
        await user.should_see("no testerkit.yaml", retries=50)
        shown = pages[-1]
        with user:
            shown.new_file()
        await user.should_see("Drop this new file", retries=50)
        assert not shown.frame.offers_new
        with user:
            shown._drop()
        await user.should_see("no testerkit.yaml", retries=50)
        assert not shown.ws.changed() and shown.frame.offers_new
        with user:
            shown.new_file()
        await user.should_see("When a run does not say", retries=50)
        with user:
            pages[-1].new_file()  # once is all
        assert not (tmp_path / "testerkit.yaml").exists()
        pages[-1].ws.save()
        assert (tmp_path / "testerkit.yaml").read_text().startswith("name: ")


_FORMS = {
    "a": 'server: {url: "https://me:qqa qqb@results.example"}',
    "b": 'server:\n  url: "https://me:qqa\n    qqb@results.example"',
    "c": 'server: {url: "https://me:qqa\\x40results.example"}',
    "d": 'server:\n  url: "https://me:qqa\\\n    @results.example"',
    "e": "files: {backend: 's3://key:12/qq\"a@bucket'}",
    "f": 'server: {url: "https//me:qqa@results.example"}',
    "g": 'server: {url: "qqatoken@results.example"}',
    "h": "# old me:qqa@results.example",
}


@pytest.mark.parametrize("form", _FORMS)
def test_what_is_shown_and_saved_of_an_address(tmp_path: Path, form: str) -> None:
    ws = _project(tmp_path, f"name: x\n{_FORMS[form]}\n")
    ws.open("project", "testerkit")
    found = data.Project(ws)
    shown = [found.shown, found.shown_text(), found.value(("server", "url"))]
    shown.append(found.value(("files", "backend")))
    assert "qq" not in str(shown)
    data.Editor(ws).value(("name",), "y")
    page = EditorPage("testerkit", tmp_path, "", "")
    page.ws = ws
    assert "qq" not in str(page._diffs())


@pytest.mark.parametrize("form", ["b", "c", "d"])
def test_a_file_that_cannot_be_masked_is_not_shown(tmp_path: Path, form: str) -> None:
    ws = _project(tmp_path, f"name: x\n{_FORMS[form]}\n")
    ws.open("project", "testerkit")
    assert data.Project(ws).shown_text().startswith("# Not shown")


async def _station(user: Any, root: Path, pages: list[StationEditorPage]) -> None:
    async def page() -> None:
        pages.append(StationEditorPage("bench", root, "", ""))
        await open_page(pages[-1])

    ui.page("/stations/bench/edit")(page)
    await user.open("/stations/bench/edit")


_QQ = "https://me:qqa@results.example"


async def test_another_editor_masks_it_too(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[StationEditorPage] = []
    found = EditorProblem(
        id="bench",
        file="stations/bench.yaml",
        problem=f"problem {_QQ} here",
        existed_before=False,
    )
    async with user_simulation(root=lambda: None) as user:
        await _station(user, tmp_path, pages)
        for _ in range(100):
            if pages and pages[-1].opened:
                break
            await asyncio.sleep(0.05)
        page = pages[-1]
        for said, say in (
            ("note", lambda: page.frame.note.refused(f"note {_QQ} here")),
            ("conflict", lambda: page._conflict(f"conflict {_QQ} here")),
            ("problem", lambda: (page._checked([found]), page._list_problems())),
        ):
            with user:
                say()
            await user.should_see(f"{said} https", retries=50)
            assert "qqa" not in _sent(user), said
        with user:
            page.frame.note.refused(_STAYS[0])
        await user.should_see(_STAYS[0], retries=50)


def test_dots_are_not_taken_into_a_prompt(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    with pytest.raises(Refused, match="whole"):
        _ed(ws).prompt_text("shift", f"see {HIDDEN}")


def test_a_change_of_kind_leaves_no_key_behind(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    _ed(ws).prompt_kind("shift", "number")
    _ed(ws).prompt_unit("shift", "V")
    assert "choices" not in _text(ws)
    _ed(ws).prompt_kind("shift", "text")
    assert "unit" not in _text(ws)


def test_a_refused_name_is_said_plainly(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    with pytest.raises(Refused) as refused:
        _ed(ws).rename_prompt("shift", "uut_serial")
    assert "--uut-serial-number" in str(refused.value)
    assert "validation error" not in str(refused.value)


def test_a_wait_below_zero_is_refused() -> None:
    with pytest.raises(ValueError, match="greater than or equal to 0"):
        ProjectConfig.model_validate({"name": "x", "multi_site": {"child_grace_seconds": -5}})


def test_a_changed_tick_names_the_requirement(tmp_path: Path) -> None:
    ed = _ed(_project(tmp_path))
    ed.tick("production", "require_uut_serial_number")
    assert "The unit has a serial number" in ed.said


_FAULTY = """\
name: example
default_station: gone
phases: {a_phase_with_a_very_long_name: {}}
required_inputs:
  lot: {message: Lot}
"""


async def test_what_the_page_says(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path, _FAULTY)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.ProjectEditorPage] = []
    async with user_simulation(root=lambda: None) as user:
        await _open(user, pages)
        await user.should_see("A station naming this computer", retries=50)
        assert "gone (not in the project)" in _sent(user)
        await user.should_see("links to earlier files stop working")
        shown = pages[-1]
        with user:
            shown._value(("session", "idle_lease_seconds"), 600)
        await user.should_see("at least 900", retries=50)  # beside the field
        with user:
            shown._value(("channels", "display_max_points"), 1.5)
        await user.should_see("valid integer", retries=50)
        with user:
            shown.apply(lambda e: e.prompt_kind("lot", "choice"))
        for _ in range(200):
            if any("required_inputs" in (p.field or "") for p in shown.problems):
                break
            await asyncio.sleep(0.02)
        with user:
            shown._tab("phases")
        await user.should_see("+ Phase", retries=50)
        assert "'title': 'a_phase_with_a_very_long_name'" in _sent(user)
        with user:
            shown._go_to(next(p for p in shown.problems if "required_inputs" in (p.field or "")))
        await user.should_see("Asked once when a run starts", retries=50)
        assert (shown.tab, shown.selected) == ("prompts", "pr|lot")
        await user.should_see("choices")  # the reason, in the panel


def test_where_a_problem_leads(tmp_path: Path) -> None:
    page = editor.ProjectEditorPage(tmp_path, "", "")
    for field, led in (
        ("required_inputs.lot.choices", ("prompts", "pr|lot", "lot")),
        ("phases.production.x", ("phases", "ph|production", "production")),
        ("units.rpm", ("names", "settings", "rpm")),
        ("session", ("general", "settings", "")),
    ):
        found = EditorProblem(
            id="testerkit", file="testerkit.yaml", field=field, problem="x", existed_before=False
        )
        assert page.place(found) == led


_STAYS = [
    "J1:3@J2 is used by spec rail_3v3",
    "Guide at http://bench-pc:8000/guide, questions to ann@lab.example",
    "description: Guide at http://bench-pc:8000/guide,\n  questions to ann@lab.example",
    "# wire J1:3@J2",
    "# load:2A@5V",
    "# Mail:me@b.example",
    "a: 'a@b.example'",
    "a: 'VOUT@TP1'",
    "a: test_a.py::test_x@v2",
    "a: USB0::0x1::0x2::SN@1::INSTR",
    "a: mailto:ann@lab.example",
    "a: http://host:8000/x@y",
    "a: C:\\data@x",
    "a: psu@J1",
    "a: dmm_psu@J3",
    "a: dmm_me@J3",
]


@pytest.mark.parametrize("address", ["psu@h.example", "https://me@h.example"])
def test_another_file_and_its_messages_stay_as_they_are(tmp_path: Path, address: str) -> None:
    ws = _project(tmp_path, f"name: x\nserver: {{url: '{address}'}}\n")
    page = EditorPage("bench", tmp_path, "", "")
    page.ws = ws
    path = tmp_path / "stations" / "bench.yaml"
    for text in _STAYS:
        assert page.short(text) == text
        assert page.hidden().diff(path, text, text, text) == text


def test_a_known_password_is_hidden_in_another_file_as_a_word_of_its_own(tmp_path: Path) -> None:
    ws = _project(tmp_path, "name: x\nserver: {url: 'https://me:qqa@results.example'}\n")
    page = EditorPage("bench", tmp_path, "", "")
    page.ws = ws
    path = tmp_path / "stations" / "bench.yaml"
    assert page.short("+me:qqa@lab") == f"+{HIDDEN}@lab"
    assert page.short("dmm_me:qqa@lab") == "dmm_me:qqa@lab"
    assert page.short("at ftp://you:qqb@lab/x") == f"at ftp://{HIDDEN}@lab/x"
    text = 'description: "me:qqa\\x40lab"'
    assert page.hidden().diff(path, text, text, text).startswith("# Not shown")


async def test_what_the_server_says_it_has(tmp_path: Path, monkeypatch: Any) -> None:
    """A typed text that holds a password is not sent back; any other is."""
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[StationEditorPage] = []
    async with user_simulation(root=lambda: None) as user:
        await _station(user, tmp_path, pages)
        for _ in range(100):
            if pages and pages[-1].opened:
                break
            await asyncio.sleep(0.05)
        page = pages[-1]
        with user:
            with page.frame.list:
                field = ui.input()
            _seen(field, f"typed {_QQ}")
            assert "qqa" not in _sent(user)
            _seen(field, "J1:3@J2")
        assert "J1:3@J2" in page.frame.element.props["data-seen"]


_NAMES_WITH_PASSWORDS = """\
name: example
phases: {'x://me:qqa@ph': {}}
required_inputs: {'x://me:qqb@pr': {message: Lot, prompt_type: number}}
condition_names: {'x://me:qqc@co': {description: 'x://me:qqd@de'}}
units: {'x://me:qqe@un': {quantity: time}}
"""


async def test_names_are_drawn_without_passwords(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path, _NAMES_WITH_PASSWORDS)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.ProjectEditorPage] = []
    async with user_simulation(root=lambda: None) as user:
        await _open(user, pages)
        await user.should_see("When a run does not say", retries=50)
        shown = pages[-1]
        for tab, key, seen in (
            ("phases", "ph|x://me:qqa@ph", "What it means"),
            ("prompts", "pr|x://me:qqb@pr", "Asked once"),
            ("names", "", "+ Add a unit"),
        ):
            with user:
                shown._tab(tab)
                if key:
                    shown.pick(key)
            await user.should_see(seen, retries=50)
            sent = _sent(user)
            assert not [s for s in ("qqa", "qqb", "qqc", "qqd", "qqe") if s in sent], tab
            assert f"{HIDDEN}@" in sent

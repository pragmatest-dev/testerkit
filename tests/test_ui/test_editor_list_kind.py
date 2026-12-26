"""An editor whose rows are all the files of a kind, built on the shared page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit import store
from testerkit.editing import Workspace
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.project import folder_contents

_ASSET = "station: bench\nserial_number: SN-1\n"


class _Assets(EditorPage):
    kind = "asset"
    folder = "assets"
    route = "/things"
    title = "Things"
    hint = "Hint."
    phone_hint = "Tap."
    new_stem = "new_thing"
    new_content = {"station": "bench", "serial_number": "SN-0"}
    new_note = "New thing"
    one_file = False

    def disk_ids(self) -> set[str]:
        return {
            p.stem for p in store.definition_files(self.root / "assets", project_root=self.root)
        }

    def broken(self) -> list[Any]:
        return []

    def read(self) -> None:
        self.found = folder_contents(self.ws, "assets")

    def first(self, tab: str) -> str:
        return next(iter(self.found), "settings")

    def list_key(self) -> Any:
        return tuple(self.found)

    def draw_list(self) -> None:
        for name in self.found:
            with self.row(name):
                ui.label(f"row {name}")

    def panel_key(self, key: str) -> Any:
        return None

    def draw_panel(self, key: str) -> None:
        bodies = self.show(key, [], "asset", self.rename_file)
        self.yaml_view(bodies["yaml"])

    def editor(self) -> FileEditor:
        return FileEditor(self.ws, "asset", self.selected)


def _root() -> None:
    ui.label("root")


async def test_a_kind_lists_its_files_as_rows(tmp_path: Path, monkeypatch: Any) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "testerkit.yaml").write_text("name: example\n", encoding="utf-8")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations/bench.yaml").write_text("name: Bench\n", encoding="utf-8")
    (tmp_path / "assets/one.yaml").write_text(_ASSET, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    pages: list[_Assets] = []

    async def page() -> None:
        pages.append(_Assets("", Path.cwd(), "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=_root) as user:
        ui.page("/things/edit")(page)
        await user.open("/things/edit")
        await user.should_see("row one", retries=50)
        shown = pages[-1]

        with user:
            shown.new_file()
        await user.should_see("row new_thing", retries=50)
        with user:
            shown.rename_file("two")
        await user.should_see("row two", retries=50)
        await user.should_not_see("row new_thing")
        with user:
            shown.apply(lambda editor: editor.commit("Took it", []))
            shown.save({})
        await user.should_see("1 file changed", retries=100)
        buttons = [b for b in user.find(kind=ui.button).elements if b.text == "Save"]
        newest = max(buttons, key=lambda b: b.id)
        for listener in list(newest._event_listeners.values()):
            if listener.type == "click":
                assert user.client is not None
                user.client.handle_event({"id": newest.id, "listener_id": listener.id, "args": {}})
        await user.should_see("Saved 1 file", retries=100)
        assert 'serial_number: "SN-0"' in Workspace(tmp_path).text("asset", "two")

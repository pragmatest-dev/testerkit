"""The list of what can be added, with its search: the column beside the list, and the sheet
that opens from an Add button."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui
from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.controls import button
from testerkit.ui.editor.drag import draggable
from testerkit.ui.editor.elements import el, hit
from testerkit.ui.editor.icons import icon_svg
from testerkit.ui.editor.keeping import redrawn


class AddItem(BaseModel):
    """One thing to add. ``token`` is what is given back when it is picked or dropped."""

    model_config = ConfigDict(frozen=True)

    token: str
    icon: str
    name: str
    doc: str = ""
    note: str = ""


class AddGroup(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    items: list[AddItem]


Find = Callable[[str], list[AddGroup]]


class AddList:
    """A search field over the groups ``find`` gives for what is typed. Enter in the field
    picks the first."""

    def __init__(
        self,
        find: Find,
        on_pick: Callable[[str], None],
        *,
        nothing: str,
        placeholder: str = "Search",
        drag: bool = False,
    ) -> None:
        self._find, self._on_pick = find, on_pick
        self._nothing, self._drag = nothing, drag
        self._query = ""
        self._shown: list[AddGroup] | None = None
        self.search = ui.input(
            placeholder=placeholder, on_change=lambda e: self._searched(e.value or "")
        )
        self.search.props("borderless dense hide-bottom-space").classes("tk-inp tk-search")
        self.search.props["aria-label"] = placeholder
        self.search.on("keydown.enter", lambda _: self._first())
        self._box = el("div", "tk-addlist")
        self.refresh()

    def _searched(self, text: str) -> None:
        self._query = text
        self.refresh()

    def _first(self) -> None:
        for group in self._shown or []:
            self._on_pick(group.items[0].token)
            return

    def refresh(self) -> None:
        """Draw the groups again, when what they hold changed."""
        groups = [g for g in self._find(self._query) if g.items]
        if groups == self._shown:
            return
        self._shown = groups
        with redrawn(self._box):
            if not groups:
                ui.label(self._nothing).classes("tk-why")
            for group in groups:
                el("h3", "", group.title)
                for item in group.items:
                    self._item(item)

    def _item(self, item: AddItem) -> None:
        with hit("tk-li", lambda: self._on_pick(item.token)) as line:
            ui.html(icon_svg(item.icon, 15), sanitize=False, tag="span")
            el("b", "", item.name)
            el("span", "tk-mute tk-one tk-grow", item.doc)
            if item.note:
                el("span", "tk-faint tk-used", item.note)
        line.props["title"] = f"{item.name}. {item.doc}" if item.doc else item.name
        if self._drag:
            draggable(line, item.token, item.name)


def add_sheet(
    title: str, find: Find, on_pick: Callable[[str], None], *, nothing: str, placeholder: str
) -> None:
    """The list as a dialog, a sheet at the bottom of a phone. Picking closes it."""
    with ui.dialog().classes("tk-dialog") as dialog, ui.card().classes("tk-card"):
        with el("div", "tk-sheet-hd"):
            el("h2", "", title)
            button(icon="x", label="Close", on_click=dialog.close, ghost=True)

        def pick(token: str) -> None:
            dialog.props("no-refocus")  # the page says where the focus goes now
            dialog.close()
            on_pick(token)

        found = AddList(find, pick, nothing=nothing, placeholder=placeholder)
        found.search.props("autofocus")
    dialog.on("hide", dialog.delete)
    dialog.open()

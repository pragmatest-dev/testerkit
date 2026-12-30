"""The viewer's sidebar: the headings, topics and pages of ``docs/sidebar.txt`` that have a file.

A heading is plain text. A topic is closed until opened, one at a time, and the topic of the
current page is open. A page under another stands indented; under a folded entry it is shown
only when that entry is opened.
"""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from testerkit.docs_tree import Sidebar, SidebarEntry, SidebarTopic, load_sidebar


def _written(entries: list[SidebarEntry], root: Path) -> list[SidebarEntry]:
    """*entries* without the pages that have no file. What stands under a missing page moves up
    to its place; a label with nothing left under it goes."""
    shown: list[SidebarEntry] = []
    for entry in entries:
        under = _written(entry.pages, root)
        if entry.address is None:
            if under:
                shown.append(entry.model_copy(update={"pages": under}))
        elif (root / f"{entry.address}.md").is_file():
            shown.append(entry.model_copy(update={"pages": under}))
        else:
            shown.extend(under)
    return shown


def written_sidebar(root: Path, sidebar: Sidebar | None = None) -> Sidebar:
    """The sidebar as the docs under *root* can fill it: only written pages, no empty topic."""
    topics: list[SidebarTopic] = []
    for topic in (load_sidebar() if sidebar is None else sidebar).topics:
        pages = _written(topic.pages, root)
        if pages:
            topics.append(topic.model_copy(update={"pages": pages}))
    return Sidebar(topics=topics)


def topic_of(sidebar: Sidebar, address: str) -> SidebarTopic | None:
    return next((t for t in sidebar.topics if any(e.address == address for e in t.walk())), None)


def _link(entry: SidebarEntry, current: str | None, under: bool, note: str = "") -> None:
    indent = "pl-6" if under else "pl-2"
    look = (
        "border-accent bg-accent-soft text-text font-medium"
        if entry.address == current
        else "border-transparent hover:border-line-strong hover:bg-raised hover:text-accent "
        + ("text-muted" if under else "text-text")
    )
    with ui.link(target=f"/docs/{entry.address}").classes(
        f"block w-full text-sm py-1 {indent} pr-2 border-l-2 rounded-r no-underline {look}"
    ):
        ui.label(entry.title).classes("text-sm")
        if note:
            ui.label(note).classes("text-xs text-muted")


def _entry(entry: SidebarEntry, current: str | None, under: bool) -> None:
    holds_current = any(e.address == current for e in entry.walk())
    if entry.address is None:
        with (
            ui.expansion(entry.title, value=holds_current)
            .classes("w-full")
            .props("dense header-class='text-sm text-text pl-2'")
        ):
            for page in entry.pages:
                _entry(page, current, under=True)
        return
    folded = entry.fold and not holds_current
    count = len(entry.pages)
    _link(entry, current, under, f"{count} page{'s' * (count != 1)}" if folded and count else "")
    if not folded:
        for page in entry.pages:
            _entry(page, current, under=True)


def render_sidebar(root: Path, current: str | None = None) -> None:
    """Draw the sidebar beside a page; *current* is that page's address."""
    sidebar = written_sidebar(root)
    if not sidebar.topics:
        return
    open_topic = topic_of(sidebar, current) if current else None
    with ui.column().classes("docs-tree gap-0"):
        toggle = (
            ui.button("Menu", icon="menu")
            .classes("testerkit-button")
            .props("flat no-caps dense")
            .classes("docs-menu")
        )
        nav = ui.column().classes(
            "docs-sidebar docs-nav w-56 p-3 gap-0 flex-nowrap border-r border-line bg-sunken"
        )
        toggle.on_click(lambda: nav.classes(toggle="docs-nav-open"))
        with nav:
            heading = None
            for topic in sidebar.topics:
                if topic.heading and topic.heading != heading:
                    ui.label(topic.heading).classes("text-xs text-muted font-medium mt-3 px-2")
                heading = topic.heading
                with (
                    ui.expansion(topic.title, value=topic is open_topic, group="docs-topics")
                    .classes("w-full")
                    .props("dense header-class='text-sm text-text font-semibold px-2'")
                ):
                    for page in topic.pages:
                        _entry(page, current, under=False)

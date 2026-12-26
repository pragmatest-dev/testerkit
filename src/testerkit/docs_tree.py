"""Where the shipped docs are, and the sidebar that orders them.

``docs/sidebar.txt`` states the headings, topics and pages once; the viewer, ``testerkit docs``
and the tests read it through this module. The wheel carries the docs at ``testerkit/_docs/``
(see ``hatch_build.py``); a source checkout reads the repo's ``docs/``.
"""

from __future__ import annotations

import importlib.resources
import re
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel

#: The folders of the structure the sidebar replaces. They keep working until they are empty.
OLD_SECTIONS = ("concepts", "how-to", "reference", "tutorial", "integration")

_PAGE = re.compile(r"(?P<address>[a-z0-9-]+(?:/[a-z0-9-]+)+): (?P<title>.+)")
_FOLD = "+ "


class SidebarEntry(BaseModel):
    """A page, or a folded label with no page of its own, and the pages under it."""

    title: str
    address: str | None = None
    fold: bool = False
    pages: list[SidebarEntry] = []

    def walk(self) -> Iterator[SidebarEntry]:
        yield self
        for page in self.pages:
            yield from page.walk()


class SidebarTopic(BaseModel):
    title: str
    heading: str | None = None
    pages: list[SidebarEntry] = []

    def walk(self) -> Iterator[SidebarEntry]:
        """Every entry of the topic, in reading order."""
        for page in self.pages:
            yield from page.walk()


class Sidebar(BaseModel):
    topics: list[SidebarTopic] = []

    def addresses(self) -> list[str]:
        return [e.address for topic in self.topics for e in topic.walk() if e.address]


def docs_dir() -> Path:
    """The docs directory of a wheel install, or else of a source checkout."""
    package = Path(str(importlib.resources.files("testerkit")))
    bundled = package / "_docs"
    if bundled.exists():
        return bundled
    return package.parent.parent / "docs"


def parse_sidebar(text: str) -> Sidebar:
    """Read the sidebar format described at the top of ``docs/sidebar.txt``."""
    sidebar = Sidebar()
    heading: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        content = line.strip()
        if not content or content.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        fold = content.startswith(_FOLD)
        content = content.removeprefix(_FOLD)
        page = _PAGE.fullmatch(content)
        if indent == 0:
            if content.startswith("[") and content.endswith("]"):
                heading = content[1:-1]
            else:
                sidebar.topics.append(SidebarTopic(title=content, heading=heading))
            continue
        entry = SidebarEntry(
            title=page["title"] if page else content,
            address=page["address"] if page else None,
            fold=fold,
        )
        topic = sidebar.topics[-1] if sidebar.topics else None
        if topic is not None and indent == 2 and (page or fold):
            topic.pages.append(entry)
        elif topic is not None and topic.pages and indent == 4 and page:
            topic.pages[-1].pages.append(entry)
        else:
            raise ValueError(f"sidebar.txt line {number} is not a topic or a page: {line!r}")
    return sidebar


def load_sidebar() -> Sidebar:
    path = docs_dir() / "sidebar.txt"
    return parse_sidebar(path.read_text(encoding="utf-8")) if path.is_file() else Sidebar()


def load_redirects() -> dict[str, str]:
    """``docs/redirects.txt``: the address of each replaced page, and its new one."""
    path = docs_dir() / "redirects.txt"
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    pairs = (line.split() for line in lines if line.strip() and not line.startswith("#"))
    return {old: new for old, new in pairs}


def moved_to(address: str) -> str | None:
    """The new address of a replaced page. ``concepts`` is short for ``concepts/index``."""
    redirects = load_redirects()
    return redirects.get(address) or redirects.get(f"{address}/index")


def topic_folders(sidebar: Sidebar) -> list[str]:
    """The folders under ``docs/`` that the sidebar's pages live in, in sidebar order."""
    return list(dict.fromkeys(address.split("/", 1)[0] for address in sidebar.addresses()))


def doc_sections() -> tuple[str, ...]:
    """Every folder of shipped pages: the old sections and the topic folders."""
    return tuple(dict.fromkeys((*OLD_SECTIONS, *topic_folders(load_sidebar()))))

"""Where the versions of a definition are shown, and where it is edited."""

from __future__ import annotations

from urllib.parse import quote

from testerkit.models.run_config import SectionKind

_PAGES: dict[SectionKind, str] = {
    "station": "stations",
    "fixture": "fixtures",
    "part": "parts",
    "instrument": "instruments",
    "sequence": "sequences",
    "profile": "profiles",
}


def versions_url(kind: SectionKind, name: str) -> str:
    """The page, or the tab of the page, that lists the versions of a definition."""
    if kind == "project":
        return "/project/versions"
    page = f"/{_PAGES[kind]}/{quote(name, safe='')}"
    return f"{page}/versions" if kind == "sequence" else f"{page}#versions"


def editor_url(kind: SectionKind, name: str, *, sequence: str = "") -> str:
    """The editor of a definition; a profile is edited on a tab of its *sequence*'s page."""
    if kind == "project":
        return "/project/edit"
    if kind == "profile":
        return f"/sequences/{quote(sequence, safe='')}/edit?profile={quote(name, safe='')}"
    return f"/{_PAGES[kind]}/{quote(name, safe='')}/edit"

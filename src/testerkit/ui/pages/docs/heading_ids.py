"""Heading ids for the docs viewer: GitHub's slug rule, one rule everywhere.

The docs are published on pragmatest.com with ``rehype-slug`` (github-slugger),
and GitHub renders them the same way, so an anchor link such as
``limits.md#per-step-limits`` must name the same id in every place the page is
shown. markdown2's own ids differ (it collapses runs of hyphens and drops the
duplicate-suffix convention), so the viewer renders with ``GithubIdMarkdown``.
"""

from __future__ import annotations

import html
import re
import unicodedata
from functools import lru_cache

import markdown2

_CODE_SPAN = re.compile(r"(`+)(.+?)\1")
_IMAGE_OR_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_REF_LINK = re.compile(r"!?\[([^\]]*)\]\[[^\]]*\]")
_HTML_TAG = re.compile(r"<[^>]+>")
_EMPHASIS = re.compile(r"(?<!\\)(\*{1,3}|~~)")
_UNDERSCORE_EMPHASIS = re.compile(r"(?<![\w\\])(_{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w])")
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
_TRAILING_HASHES = re.compile(r"\s+#+\s*$")


def plain_text(heading_markdown: str) -> str:
    """The text a reader sees for a heading: inline markdown removed, as in the rendered HTML."""
    text = _TRAILING_HASHES.sub("", heading_markdown.strip())
    # Markup is removed between code spans only: a code span keeps its text verbatim
    # (`stations/<id>.yaml` keeps `<id>`).
    pieces: list[str] = []
    position = 0
    for match in _CODE_SPAN.finditer(text):
        pieces.append(_strip_markup(text[position : match.start()]))
        pieces.append(match.group(2).strip())
        position = match.end()
    pieces.append(_strip_markup(text[position:]))
    return "".join(pieces)


def _strip_markup(text: str) -> str:
    """Links, raw tags and emphasis removed from a stretch of heading text with no code span."""
    text = _IMAGE_OR_LINK.sub(r"\1", text)
    text = _REF_LINK.sub(r"\1", text)
    text = _HTML_TAG.sub("", text)
    text = _UNDERSCORE_EMPHASIS.sub(r"\2", text)
    text = _EMPHASIS.sub("", text)
    return html.unescape(_ESCAPED.sub(r"\1", text))


def github_slug(text: str) -> str:
    """github-slugger's ``slug``: lowercase, keep letters, decimal and letter numbers, marks, ``_``
    and ``-`` (not other numbers such as ``②``, ``²``, ``½``); each space becomes
    ``-`` (hyphens are neither collapsed nor trimmed)."""
    kept = []
    for char in text.lower():
        category = unicodedata.category(char)
        if char == " ":
            kept.append("-")
        elif char in "-_" or category[0] in "LM" or category in {"Nd", "Nl"} or category == "Pc":
            kept.append(char)
    return "".join(kept)


class HeadingSlugger:
    """Ids for the headings of one document, in order: duplicates get ``-1``, ``-2``, ..."""

    def __init__(self) -> None:
        self._occurrences: dict[str, int] = {}

    def id_for(self, heading_markdown: str) -> str:
        """The id of the next heading, given its markdown source text."""
        base = github_slug(plain_text(heading_markdown))
        slug = base
        while slug in self._occurrences:
            self._occurrences[base] += 1
            slug = f"{base}-{self._occurrences[base]}"
        self._occurrences[slug] = 0
        return slug


class GithubIdMarkdown(markdown2.Markdown):
    """markdown2 whose ``header-ids`` extra produces GitHub-style heading ids."""

    def convert(self, text: str) -> markdown2.UnicodeWithAttrs:
        self._slugger = HeadingSlugger()
        return super().convert(text)

    def header_id_from_text(self, text: str, prefix: str, n: int | None = None) -> str:
        return self._slugger.id_for(text)


@lru_cache(maxsize=256)
def render_docs_html(content: str) -> str:
    """Render one docs page's markdown to HTML with GitHub-style heading ids."""
    renderer = GithubIdMarkdown(
        extras=["fenced-code-blocks", "tables", "strike", "task_list", "header-ids"]
    )
    return str(renderer.convert(content))

"""Stream the shipped user-facing documentation to stdout.

Single-source replacement for the removed ``testerkit refs`` command: instead of
a separate curated ref corpus, this streams straight from the same
``docs/`` tree that ships in the wheel (see ``hatch_build.py`` and
``testerkit.docs_tree``).
"""

from __future__ import annotations

from pathlib import Path

import click

from testerkit.cli._common import argument
from testerkit.cli.root import main
from testerkit.docs_tree import doc_sections, moved_to
from testerkit.docs_tree import docs_dir as _docs_dir

# Folders that ship as user-facing docs.
KNOWN_SECTIONS = doc_sections()


def docs_page_text(path: str) -> str | None:
    """The text of the shipped docs page at *path* (with or without ``.md``), or ``None``.

    The old address of a page that is gone gives its new page.
    """
    root = _docs_dir()
    address = path.removesuffix(".md")
    doc_path = (root / f"{address}.md").resolve()
    shipped = address.split("/", 1)[0] in KNOWN_SECTIONS
    if shipped and doc_path.is_relative_to(root.resolve()) and doc_path.is_file():
        return doc_path.read_text()
    new = moved_to(address)
    return docs_page_text(new) if new else None


@main.group()
def docs():
    """Stream the shipped documentation to stdout.

    The shipped doc pages live inside the installed package (or the repo's
    ``docs/`` dir in a dev checkout), so the CLI is the env-stable way for
    agents (and humans) to read them without baking absolute paths into
    project config.
    """
    pass


@docs.command("list")
@argument(
    "section",
    required=False,
    help="Only the pages of this section, such as tests; left out, all pages.",
)
def docs_list(section: str | None):
    """List available documentation pages, optionally filtered to SECTION.

    Example:
        testerkit docs list
        testerkit docs list tests
    """
    root = _docs_dir()
    if section is not None:
        if section not in KNOWN_SECTIONS:
            available = ", ".join(KNOWN_SECTIONS)
            raise click.ClickException(f"Unknown docs section {section!r}. Available: {available}")
        sections = (section,)
    else:
        sections = KNOWN_SECTIONS

    # Only ever walk known shipped sections — a dev checkout's docs/ root
    # also holds docs/_internal (contributor material excluded from the
    # wheel via force-include), which must never show up as "shipped" docs.
    pages: list[Path] = []
    for name in sections:
        section_dir = root / name
        if section_dir.exists():
            pages.extend(section_dir.rglob("*.md"))

    for path in sorted(pages):
        click.echo(str(path.relative_to(root).with_suffix("")))


@docs.command("show")
@argument("path", help="Address of the page in the documentation, such as tests/measurements.")
def docs_show(path: str):
    """Print the named documentation page to stdout.

    PATH is relative to the docs root, e.g. ``tests/measurements`` or
    ``get-started/tutorial/part``, with or without a trailing ``.md``. The old
    address of a page that has moved shows the new page. PATH can also be a
    starting file the MCP tools give: ``template:test``, ``template:instrument``,
    ``template:instrument_yaml`` or ``template:capabilities``.

    Example:
        testerkit docs show tests/measurements
        testerkit docs show get-started/tutorial/part
        testerkit docs show template:test
    """
    if path.startswith("template:"):
        # Imported here: the tools module imports this one.
        from testerkit.mcp.tools import read_template

        template = read_template(path)
        if template is None:
            raise click.ClickException(f"Unknown template {path!r}")
        click.echo(template["content"], nl=False)
        return
    text = docs_page_text(path)
    if text is None:
        available = ", ".join(KNOWN_SECTIONS)
        raise click.ClickException(f"Unknown doc path {path!r}. Available sections: {available}")
    click.echo(text, nl=False)

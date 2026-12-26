"""Stream the shipped user-facing documentation to stdout.

Single-source replacement for the removed ``testerkit refs`` command: instead of
a separate curated ref corpus, this streams straight from the same
``docs/`` tree that ships in the wheel (see ``hatch_build.py`` and
``testerkit.docs_tree``).
"""

from __future__ import annotations

from pathlib import Path

import click

from testerkit.cli.root import main
from testerkit.docs_tree import doc_sections
from testerkit.docs_tree import docs_dir as _docs_dir

# Folders that ship as user-facing docs.
KNOWN_SECTIONS = doc_sections()


def docs_page_text(path: str) -> str | None:
    """The text of the shipped docs page at *path* (with or without ``.md``), or ``None``."""
    root = _docs_dir()
    rel = path if path.endswith(".md") else f"{path}.md"
    doc_path = (root / rel).resolve()
    if rel.split("/", 1)[0] not in KNOWN_SECTIONS or not doc_path.is_relative_to(root.resolve()):
        return None
    return doc_path.read_text() if doc_path.is_file() else None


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
@click.argument("section", required=False)
def docs_list(section: str | None):
    """List available documentation pages, optionally filtered to SECTION.

    Example:
        testerkit docs list
        testerkit docs list concepts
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
@click.argument("path")
def docs_show(path: str):
    """Print the named documentation page to stdout.

    PATH is relative to the docs root, e.g. ``concepts/data/three-verbs`` or
    ``how-to/execution/operator-prompts`` (with or without a trailing
    ``.md``), or a starting file the MCP tools give: ``template:test``,
    ``template:instrument``, ``template:instrument_yaml`` or ``template:capabilities``.

    Example:
        testerkit docs show concepts/data/three-verbs
        testerkit docs show how-to/execution/operator-prompts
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

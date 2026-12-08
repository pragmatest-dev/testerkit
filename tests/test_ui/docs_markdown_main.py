"""NiceGUI simulation entry point for the docs viewer's markdown element."""

from nicegui import ui

from testerkit.ui.pages.docs.page import _DocsMarkdown


@ui.page("/ids")
def ids_page() -> None:
    _DocsMarkdown("## Station — `stations/<id>.yaml`\n\n## Layer ② x\n\n## Foo\n\n## Foo\n")


ui.run(storage_secret="simulated secret")

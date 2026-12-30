"""One frame for every page: the same margins, title, tabs and fields.

A page takes these from the shared code: ``page_layout()`` for the frame, ``page_header()`` for the
title, ``filter_row()`` and ``refresh_button()`` for its filters, and the theme's defaults for tabs
and fields. It sets none of them itself.
"""

import ast
from pathlib import Path

from testerkit import ui as testerkit_ui

_UI = Path(testerkit_ui.__file__).parent
_PAGES = _UI / "pages"
_FIELDS = {"input", "number", "select", "textarea", "multi_select_filter"}
_STYLES = {"outlined", "filled", "borderless", "standout"}


def _own_frame(path: Path) -> bool:
    """The docs are a page to read, and the editors have the editors' frame."""
    return path.parent.name == "docs" or path.stem.startswith("editor")


def _modules() -> dict[str, ast.Module]:
    """Every module that draws pages, but the editors."""
    paths = [p for part in ("pages", "components", "shared") for p in (_UI / part).rglob("*.py")]
    return {
        str(p.relative_to(_UI)): ast.parse(p.read_text(encoding="utf-8"))
        for p in sorted(paths)
        if not p.stem.startswith("editor")
    }


def _name(node: ast.expr) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _calls(tree: ast.Module) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _text(call: ast.Call) -> str:
    """Every literal string of a call's arguments."""
    parts = [n for arg in call.args for n in ast.walk(arg)]
    return " ".join(n.value for n in parts if isinstance(n, ast.Constant) and type(n.value) is str)


def _chain(node: ast.expr) -> set[str]:
    """The names called to make the element that *node* stands for."""
    names: set[str] = set()
    while isinstance(node, ast.Call | ast.Attribute):
        if isinstance(node, ast.Call):
            names.add(_name(node.func))
            node = node.func
        else:
            node = node.value
    return names


def test_every_page_is_on_the_shared_frame() -> None:
    for path in _PAGES.rglob("*.py"):
        if _own_frame(path):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called = {_name(c.func) for c in _calls(tree)}
        if "create_layout" in called:
            assert "page_layout" in called, f"{path.name} draws outside page_layout()"
        for call in _calls(tree):  # the frame has the page's margin
            if _name(call.func) == "classes" and {"column"} & _chain(call):
                assert "p-6" not in _text(call).split(), f"{path.name} pads a page of its own"


def test_no_page_styles_its_fields_or_tabs() -> None:
    for name, tree in _modules().items():
        for call in _calls(tree):
            if _name(call.func) != "props":
                continue
            props = set(_text(call).split())
            made_by = _chain(call)
            where = f"{name}:{call.lineno}"
            assert not props & _STYLES, f"{where}: the theme decides how a field looks"
            assert not ("tabs" in made_by and props), f"{where}: the theme decides how tabs look"
            if made_by & _FIELDS:
                assert "dense" not in props, f"{where}: fields are dense by default"


def test_no_page_brings_css_of_its_own() -> None:
    for name, tree in _modules().items():
        if not name.startswith("pages/"):
            continue
        for call in _calls(tree):
            assert _name(call.func) != "add_css", f"{name}: the look is in ui/static"
            if _name(call.func) == "add_head_html":
                assert ".q-" not in _text(call), f"{name}: the theme decides how Quasar looks"


def test_every_button_is_marked_as_testerkits() -> None:
    """theme.css sets the text colour of these only, so a page's own button keeps its colour."""
    for name, tree in _modules().items():
        marked = {
            id(call.func.value)
            for call in _calls(tree)
            if isinstance(call.func, ast.Attribute)
            and call.func.attr == "classes"
            and "testerkit-button" in _text(call)
        }
        for call in _calls(tree):
            if ast.unparse(call.func) in ("ui.button", "ui.toggle"):
                assert id(call) in marked, f'{name}:{call.lineno}: .classes("testerkit-button")'


def test_refresh_is_the_shared_button() -> None:
    for name, tree in _modules().items():
        if name == "shared/components.py":
            continue
        for call in _calls(tree):
            if _name(call.func) == "button":
                assert _text(call).split()[:1] != ["Refresh"], f"{name}: use refresh_button()"

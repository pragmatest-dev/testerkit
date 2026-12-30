"""The named values of the theme, read from ``theme.css`` for what can't use the stylesheet:
charts, and reports, which are read without it.
"""

import re
from functools import lru_cache
from pathlib import Path

STYLESHEET = Path(__file__).parent.parent / "ui" / "static" / "theme.css"

_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_VALUE = re.compile(r"--tk-([a-z0-9-]+):([^;}]+)")


def theme_values(*, dark: bool = False) -> dict[str, str]:
    """Name (without ``--tk-``) -> value, light or dark."""
    light, dark_only = _read(STYLESHEET, STYLESHEET.stat().st_mtime_ns)
    return {**light, **dark_only} if dark else dict(light)


def six_digits(value: str) -> str:
    """A hex value in its six digit form."""
    return re.sub(r"^#(\w)(\w)(\w)$", r"#\1\1\2\2\3\3", value.strip().lower())


@lru_cache(maxsize=4)
def _read(sheet: Path, _mtime: int) -> tuple[dict[str, str], dict[str, str]]:
    css = _COMMENT.sub("", sheet.read_text(encoding="utf-8"))
    return _block(css, "body"), _block(css, "body.body--dark")


def _block(css: str, selector: str) -> dict[str, str]:
    found = re.search(rf"^{re.escape(selector)}\{{(.*?)^\}}", css, re.MULTILINE | re.DOTALL)
    assert found, f"theme.css has no {selector} block"
    return {name: value.strip() for name, value in _VALUE.findall(found[1])}

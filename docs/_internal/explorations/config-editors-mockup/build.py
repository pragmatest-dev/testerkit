"""Join the mockup's parts into one page, index.html. Run it with any Python 3."""

import base64
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = HERE.parents[3] / "branding" / "selawik" / "selawkb.ttf"

HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>TesterKit config editors, mockup</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono&display=swap" rel="stylesheet">
"""  # noqa: E501


def read(*names: str) -> str:
    return "\n".join((HERE / name).read_text(encoding="utf-8") for name in names)


def main() -> None:
    font = base64.b64encode(FONT.read_bytes()).decode()
    face = (
        "@font-face{font-family:Selawik;font-weight:700;font-display:swap;"
        f'src:url(data:font/ttf;base64,{font}) format("truetype")}}\n'
    )
    css = face + read("style.css", "editor.css", "kinds.css")
    js = read("lib.js", "model.js", "profiles.js", "editor.js", "kdata.js", "kinds.js")
    page = (
        f"{HEAD}<style>\n{css}</style>\n</head>\n<body>\n"
        f'<div id="app"></div>\n<script>\n{js}</script>\n</body>\n</html>\n'
    )
    (HERE / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()

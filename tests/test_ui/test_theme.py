"""One theme for the operator UI (Y298): theme.css is the only place that names a colour.

No process and no browser: the pages are built in NiceGUI's in-process user simulation.
"""

from __future__ import annotations

import importlib
import io
import itertools
import math
import re
import tokenize
from collections.abc import Iterable
from pathlib import Path

import pytest
from nicegui import app, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit import ui as testerkit_ui
from testerkit.data import outcome_colors, theme_values
from testerkit.ui.shared import components, layout, theme

_UI = Path(testerkit_ui.__file__).parent
_SRC = _UI.parent
_THEME = _UI / "static" / "theme.css"

# Files that still name a colour of their own. The list only shrinks, and ends empty.
_NOT_CONVERTED: set[str] = set()

_HUES = (
    "slate gray zinc neutral stone red orange amber yellow lime green emerald teal cyan sky blue "
    "indigo violet purple fuchsia pink rose"
).split()
_QUASAR = (
    "red pink purple deep-purple indigo blue light-blue cyan teal green light-green lime yellow "
    "amber orange deep-orange brown grey blue-grey white black"
).split()
# Every colour word of CSS.
_NAMED = "|".join(
    (
        "aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue "
        "blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk "
        "crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki "
        "darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen "
        "darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue "
        "dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite "
        "gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki "
        "lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan "
        "lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen "
        "lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen "
        "linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen "
        "mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream "
        "mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid "
        "palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum "
        "powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown "
        "seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen "
        "steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow "
        "yellowgreen"
    ).split()
)
_PARTS = "bg|text|border(?:-[trblxy])?|ring|from|to|via|fill|stroke|outline|divide|shadow|accent"
_FIXED_COLOUR = re.compile(
    "|".join(
        (
            r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b",
            r"\b(?:rgb|rgba|hsl|hsla|oklch)\(",
            rf"\b(?:{_PARTS})-(?:(?:{'|'.join(_HUES)})-\d{{2,3}}|white|black)\b",
            rf"\b(?:{_PARTS})-\{{[^}}\n]*\}}-\d{{2,3}}\b",  # f"text-{color}-500"
            rf"\b(?:{_PARTS})-\[(?:{_NAMED})\]",
            rf"\bcolor\s*=\s*[\"']?(?:{'|'.join(_QUASAR)})(?:-\d+)?\b",
            rf"[?:] '(?:{'|'.join(_QUASAR)})(?:-\d+)?'",  # a choice in a table's template
            rf"(?:[Cc]olor|background|border(?:-[a-z]+)?)[\"']?\s*:\s*[\"']?"
            rf"(?:[\w.%]+[ \t]+)*(?:{_NAMED})\b",
            rf"\bcolor\s*=\s*[\"'](?:{_NAMED})[\"']",
        )
    )
)


def _without_comments(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path.suffix != ".py":
        return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    lines = text.splitlines(keepends=True)
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT:
            row, column = token.start
            lines[row - 1] = lines[row - 1][:column] + "\n"
    return "".join(lines)


def _files() -> list[Path]:
    """Everything that draws a page, and the outcome colours that pages and reports share."""
    found = [p for suffix in ("py", "css", "js") for p in _UI.rglob(f"*.{suffix}")]
    return sorted([*(p for p in found if p != _THEME), _SRC / "data" / "outcome_colors.py"])


def _fixed_colours() -> dict[str, list[str]]:
    found = {
        str(p.relative_to(_SRC)): _FIXED_COLOUR.findall(_without_comments(p)) for p in _files()
    }
    return {name: colours for name, colours in found.items() if colours}


def test_only_the_theme_names_a_colour() -> None:
    new = {n: c for n, c in _fixed_colours().items() if n not in _NOT_CONVERTED}
    assert not new, f"name the colour in ui/static/theme.css and use its name: {new}"


def test_the_list_of_files_not_converted_only_shrinks() -> None:
    done = _NOT_CONVERTED - set(_fixed_colours())
    assert not done, f"no fixed colour left, take it off the list: {sorted(done)}"


def test_every_name_in_use_is_in_the_theme() -> None:
    declared = set(theme_values.theme_values())
    for path in _files():
        text = _without_comments(path)
        unknown = set(re.findall(r"var\(--tk-([a-z0-9-]+)\)", text)) - declared
        assert not unknown, f"{path.name} uses names theme.css lacks: {sorted(unknown)}"
        if path.suffix == ".css":  # a second value would win over the theme's
            own = set(re.findall(r"--tk-([a-z0-9-]+)\s*:", text)) & declared
            assert not own, f"{path.name} gives {sorted(own)} a value of its own"


def _blocks(css: str) -> list[tuple[str, str]]:
    """The (selector, body) of each block that stands directly in *css*."""
    found: list[tuple[str, str]] = []
    depth = start = opened = 0
    for at, character in enumerate(css):
        if character == "{":
            if not depth:
                opened = at
            depth += 1
        elif character == "}":
            depth -= 1
            if not depth:
                found.append((css[start:opened].strip(), css[opened + 1 : at]))
                start = at + 1
        elif character == ";" and not depth:
            start = at + 1
    return found


def test_the_theme_keeps_its_rules_in_their_layers() -> None:
    """A rule outside a layer beats every class that a page puts on an element."""
    top = _blocks(_without_comments(_THEME))
    values = {"body", "body.body--dark", "@font-face"}
    assert {s for s, _ in top} - values == {"@layer components", "@layer theme"}
    for selector, body in top:
        if selector in ("body", "body.body--dark"):  # names and values only
            own = [d.split(":")[0].strip() for d in body.split(";") if d.strip()]
            assert all(n.startswith("--tk-") or n == "color-scheme" for n in own), own
    # The layer "theme" is for what must outrank Quasar's !important, a Tailwind class or a rule
    # in no layer, and for the focus ring.
    for selector, body in _blocks(dict(top)["@layer theme"]):
        if not all(part.strip().endswith(":focus-visible") for part in selector.split(",")):
            assert all("!important" in d for d in body.split(";") if d.strip()), selector
            own = "testerkit-button" in selector or selector == ".q-tab__icon"
            assert own or selector.startswith("body.body--dark "), selector  # or for dark only


def test_the_editors_short_names_are_gone() -> None:
    short = re.compile(
        r"var\(--(?:page|raise|sunk|line2?|ink|mute|faint|band|rail|act|actbg|actfg|pass|passbg|fail|"
        r"failbg|warn|warnbg|dot|shadow|ui|mono|disp)\b(?!-)"
    )
    for path in _files():
        assert not short.findall(path.read_text(encoding="utf-8")), path.name


# Every text on the grounds it stands on.
_GROUNDS = ("surface", "surface-raised", "surface-sunken")
_PAIRS = [
    *((text, ground) for text in ("text", "text-muted") for ground in _GROUNDS),
    *(
        (text, ground)
        for text in ("accent", "pass", "fail", "warn", "skip", "run")
        for ground in ("surface", "surface-raised", f"{text}-soft")
    ),
    ("text", "skip-soft"),
    *(("on-accent", fill) for fill in ("accent", "action", "action-hover")),
    *(("on-accent", fill) for fill in ("pass", "fail", "warn", "skip", "run")),  # timeline bars
    ("on-accent", "text-muted"),  # Quasar's "secondary" as a ground, in dark
    *(
        (text, ground)
        for text in ("menu-text", "menu-text-muted", "menu-mark", "menu-warn")
        for ground in ("menu", "menu-raised")
    ),
]


def _luminance(colour: str) -> float:
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(d * 2 for d in digits)
    channels = [int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(one: str, other: str) -> float:
    low, high = sorted((_luminance(one), _luminance(other)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_every_text_can_be_read(dark: bool) -> None:
    values = theme_values.theme_values(dark=dark)
    weak = {
        f"{text} on {ground}": round(ratio, 2)
        for text, ground in _PAIRS
        if (ratio := _contrast(values[text], values[ground])) < 4.5
    }
    assert not weak


@pytest.mark.parametrize(
    ("selector", "name"),
    [
        (".text-white", "on-accent"),  # a notification, a filled button, the chosen day
        (".q-badge:is(", "on-accent"),
        (".q-date__header,.q-time__header", "on-accent"),
        (".q-date__calendar-weekdays>div", "text-muted"),
        (".q-table__bottom .q-btn.text-grey-8", "text-muted"),
        (".codehilite :is(", "text-muted"),
        (".q-tooltip", "text"),
    ],
)
def test_what_quasar_draws_in_fixed_colours_is_themed_in_dark(selector: str, name: str) -> None:
    """The names' pairs are measured above; here, that the dark page uses them."""
    css = _without_comments(_THEME)
    rules = re.findall(r"^\s*(body\.body--dark [^{]*)\{([^}]*)\}", css, re.MULTILINE)
    assert any(selector in s and f"color:var(--tk-{name})" in body for s, body in rules)


def _mixed(colour: str, ground: str, opacity: float) -> str:
    """What is seen of *colour* at *opacity* on *ground*."""
    channels = (
        opacity * int(colour[i : i + 2], 16) + (1 - opacity) * int(ground[i : i + 2], 16)
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{round(c):02x}" for c in channels)


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_an_unchosen_tab_can_be_read(dark: bool) -> None:
    """Quasar fades an unchosen tab to .85, unless the theme says otherwise."""
    values = theme_values.theme_values(dark=dark)
    own = re.search(r"\.q-tab--inactive\{opacity:([\d.]+)\}", _without_comments(_THEME))
    opacity = float(own[1]) if own else 0.85
    for ground in ("surface", "surface-raised"):
        seen = _mixed(values["text-muted"], values[ground], opacity)
        assert _contrast(seen, values[ground]) >= 4.5, ground


# The rule that draws the edge of a field or a button, and the file it stands in.
_EDGES = {
    "theme.css": (
        ".q-btn--outline:before",
        ".q-field--outlined .q-field__control:before",
        ".q-field--standard .q-field__control:before",
    ),
    "editor/editor.css": (
        "body.tk-editor .tk-inp .q-field__control",
        "body.tk-editor .q-btn.tk-btn",
        "body.tk-editor .tk-seg",
    ),
}


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_the_edges_of_fields_and_buttons_can_be_seen(dark: bool) -> None:
    values = theme_values.theme_values(dark=dark)
    for ground in _GROUNDS:
        assert _contrast(values["line-control"], values[ground]) >= 3, ground
    for sheet, selectors in _EDGES.items():
        css = _without_comments(_UI / "static" / sheet)
        for selector in selectors:
            rule = re.search(rf"^\s*{re.escape(selector)}\{{([^}}]*)\}}", css, re.MULTILINE)
            assert rule and "var(--tk-line-control)" in rule[1], selector


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_the_focus_ring_can_be_seen(dark: bool) -> None:
    """Accent on the pages, the menu's mark in the side menu."""
    css = _without_comments(_THEME)
    assert ":focus-visible{outline:2px solid var(--tk-accent)!important" in css
    assert ".q-drawer :focus-visible{outline-color:var(--tk-menu-mark)!important}" in css
    values = theme_values.theme_values(dark=dark)
    for ring, grounds in (("accent", _GROUNDS), ("menu-mark", ("menu", "menu-raised"))):
        for ground in grounds:
            assert _contrast(values[ring], values[ground]) >= 3, f"{ring} on {ground}"


# What each kind of colour blindness makes of a colour (Machado, Oliveira and Fernandes, 2009).
_SIGHT = {
    "normal": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "protan": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deutan": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.01182, 0.04294, 0.968881),
    ),
    "tritan": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.3039),
    ),
}


def _seen(colour: str, sight: str) -> tuple[float, float, float]:
    """The colour as OKLab, a scale on which equal distances look equally different."""
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    r, g, b = (
        min(1.0, max(0.0, sum(k * c for k, c in zip(row, rgb, strict=True))))
        for row in _SIGHT[sight]
    )
    long = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    medium = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    short = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * long + 0.793617785 * medium - 0.0040720468 * short,
        1.9779984951 * long - 2.428592205 * medium + 0.4505937099 * short,
        0.0259040371 * long + 0.7827717662 * medium - 0.808675766 * short,
    )


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_the_chart_colours_can_be_told_apart(dark: bool) -> None:
    """The eight colours were found by a search with these rules. 8 is a good distance for a
    red-green colour-blind reader and 15 for normal sight; the least here is what they reach."""
    values = theme_values.theme_values(dark=dark)
    chart = [values[f"chart-{n}"] for n in range(1, theme.CHART_COLOURS + 1)]

    def closest(sight: str, pairs: Iterable[tuple[str, str]]) -> float:
        return min(100 * math.dist(_seen(a, sight), _seen(b, sight)) for a, b in pairs)

    pairs = list(itertools.combinations(chart, 2))
    assert closest("protan", pairs) >= 7.5 and closest("deutan", pairs) >= 7.5
    assert closest("normal", pairs) >= 14
    assert closest("tritan", pairs) >= 5.5
    # No series looks like an outcome.
    outcomes = [values["pass"], values["fail"]]
    assert closest("normal", itertools.product(chart, outcomes)) >= 12
    # Visible as a line on a card. The lighter ones on white are the price of vivid colours.
    card = _luminance(values["surface-raised"])
    contrast = [(max(card, own) + 0.05) / (min(card, own) + 0.05) for own in map(_luminance, chart)]
    assert min(contrast) >= (3 if dark else 2.2)
    assert sum(ratio >= 3 for ratio in contrast) >= (8 if dark else 5)


def test_a_colour_that_repeats_is_dashed_then_dotted() -> None:
    types = [theme.line_type(n) for n in range(25)]
    assert types == ["solid"] * 8 + ["dashed"] * 8 + ["dotted"] * 8 + ["solid"]


def test_done_is_filled_and_what_did_not_run_is_an_outline() -> None:
    values = theme_values.theme_values()
    done, _ = outcome_colors.outcome_bar("done")
    skipped, _ = outcome_colors.outcome_bar("skipped")
    assert done == {"color": values["skip"]}
    assert skipped["borderColor"] == values["skip"] and skipped["color"] != values["skip"]
    assert values["skip-soft"] not in (values["surface"], values["surface-raised"])


_LAYOUTS = {
    "create_layout": lambda: layout.create_layout("Bring-up"),
    "page_layout": lambda: components.page_layout(),
    "page_header": lambda: components.page_header("Bring-up", icon="speed"),
    "data_table": lambda: components.data_table(
        columns=[{"name": "a", "label": "A", "field": "a"}], rows=[{"a": 1}], row_key="a"
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", _LAYOUTS)
async def test_each_layout_function_brings_the_theme(name: str) -> None:
    def page() -> None:
        _LAYOUTS[name]()
        _LAYOUTS[name]()

    async with user_simulation(root=lambda: None) as user:  # a server of the user's own
        ui.page("/own")(page)
        html = (await user.http_client.get("/own")).text
        for sheet in ("theme.css", "global.css"):
            assert html.count(f"{theme.URL}/{sheet}?v=") <= 2, sheet  # the link, and its JSON
            assert f"{theme.URL}/{sheet}?v=" in html, sheet
        assert "--color-muted:var(--tk-text-muted)" in html


@pytest.mark.asyncio
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
async def test_a_pages_own_colours_win(before: bool) -> None:
    def page() -> None:
        if before:
            ui.colors(primary="#ff0000")
        components.page_layout()
        if not before:
            ui.colors(primary="#ff0000")

    async with user_simulation(root=lambda: None) as user:
        ui.page("/own")(page)
        await user.open("/own")
        # The browser applies them in the page's order, so the last one wins.
        assert user.client
        found = [e for e in user.client.layout.descendants() if isinstance(e, ui.colors)]
        assert [e.props["primary"] for e in found] == ["var(--tk-accent)", "#ff0000"]


@pytest.mark.skipif(not hasattr(app, "colors"), reason="app.colors() is from NiceGUI 3.6")
def test_app_colours_win(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(app.config.quasar_config, "brand", {"primary": "#ff0000"})
    assert theme._brand()["primary"] == "#ff0000"
    assert theme._brand()["negative"] == "var(--tk-fail)"


@pytest.mark.asyncio
async def test_a_pages_own_header_and_button_are_left_alone() -> None:
    def page() -> None:
        ui.header().mark("own-header")
        ui.button("Own").mark("own-button")
        components.page_header("Bring-up")
        components.refresh_button(lambda: None)

    async with user_simulation(root=lambda: None) as user:
        ui.page("/own")(page)
        ui.page("/built-in")(lambda: layout.create_layout("Bring-up"))
        await user.open("/own")
        own = user.find(marker="own-header").elements | user.find(marker="own-button").elements
        assert not any({"testerkit-header", "testerkit-button"} & set(e.classes) for e in own)
        assert "testerkit-button" in next(iter(user.find("Refresh").elements)).classes
        await user.open("/built-in")
        header = user.find(kind=ui.header).elements
        assert all("testerkit-header" in e.classes for e in header)
    css = _without_comments(_UI / "static" / "global.css")
    moved = [line for line in css.splitlines() if ".q-header" in line]
    assert moved and all(".q-header.testerkit-header" in line for line in moved)


@pytest.mark.asyncio
async def test_the_server_serves_the_theme_and_the_charts_take_it() -> None:
    charts: list[ui.echart] = []
    async with user_simulation(root=lambda: None) as user:
        importlib.reload(theme)  # the simulation starts with no routes, as a new server does
        ui.page("/chart")(lambda: charts.append(ui.echart({})))
        await user.http_client.get("/chart")
        assert charts[0].props["theme"] == theme.CHART_THEME_URL
        css = await user.http_client.get(f"{theme.URL}/theme.css")
        assert css.text == _THEME.read_text(encoding="utf-8")
        chart = await user.http_client.get(theme.CHART_THEME_URL)
        assert chart.json() == theme.chart_theme()


def test_one_changed_value_reaches_every_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pages, editors and custom pages use the served theme.css and only its names (above).
    Charts, the timeline and reports can't, so they read the file."""
    changed = _THEME.read_text(encoding="utf-8")
    for old, new in (("chart-1:#0067c8", "chart-1:#123456"), ("fail:#b81039", "fail:#654321")):
        changed = changed.replace(f"--tk-{old}", f"--tk-{new}", 1)
    sheet = tmp_path / "theme.css"
    sheet.write_text(changed, encoding="utf-8")
    monkeypatch.setattr(theme_values, "STYLESHEET", sheet)

    assert theme.chart_theme()["color"][0] == "#123456"
    assert outcome_colors.outcome_bar("failed")[0] == {"color": "#654321"}
    assert "color:#654321" in outcome_colors.outcome_css("failed")

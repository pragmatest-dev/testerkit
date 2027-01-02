"""The theme: the named colours, fonts and shadows of every page.

``load_theme()`` brings them to the page being built. Every layout function calls it, so a page
gets them from any of these functions, under ``testerkit serve`` and in a script with a server of
its own: importing this module makes the server serve the stylesheet.
"""

import inspect
import json
from typing import Any

from nicegui import app, ui

from testerkit.data.theme_values import STYLESHEET, six_digits, theme_values

_STATIC = STYLESHEET.parent
URL = "/_testerkit/static"
CHART_THEME_URL = "/_testerkit/chart-theme.json"


#: The names a chart or a drawing uses, in the order that decides between two names of one value.
_DRAWN = (
    "text text-muted line line-strong surface surface-raised surface-sunken accent accent-soft "
    "pass pass-soft fail fail-soft warn warn-soft skip skip-soft run run-soft band band-edge dot "
    "chart-1 chart-2 chart-3 chart-4 chart-5 chart-6 chart-7 chart-8 on-accent"
).split()


def colour(name: str) -> str:
    """The light value of a name, for a chart's options: a chart can't read the names. In dark
    the page changes the values of every chart to the dark ones."""
    return six_digits(theme_values()[name])


CHART_COLOURS = 8


def series_dash(index: int) -> int:
    """How often the chart colours were used up before the series at ``index``: 0 for the first
    eight, 1 for the next eight, 2 for the eight after them, then 0 again."""
    return index // CHART_COLOURS % 3


def line_type(index: int) -> str:
    """The line of the series at ``index``: solid, and dashed or dotted when its colour repeats."""
    return ("solid", "dashed", "dotted")[series_dash(index)]


def _dark_script() -> str:
    """Script that gives every chart the dark values while the page is dark."""
    light, dark = theme_values(), theme_values(dark=True)
    to_dark: dict[str, str] = {}
    to_light: dict[str, str] = {}
    for name in _DRAWN:
        to_dark.setdefault(six_digits(light[name]), six_digits(dark[name]))
        to_light.setdefault(six_digits(dark[name]), six_digits(light[name]))
    return (
        _FOLLOW.replace("__DARK__", json.dumps(to_dark))
        .replace("__LIGHT__", json.dumps(to_light))
        .replace("__THEME__", json.dumps(CHART_THEME_URL))
    )


_FOLLOW = """<script>
document.addEventListener('DOMContentLoaded', () => {
  const toDark = __DARK__, toLight = __LIGHT__;
  const dark = () => document.body.classList.contains('body--dark');
  window.tkColor = name => getComputedStyle(document.body).getPropertyValue('--tk-' + name).trim();
  const swap = (v, map) =>
    typeof v === 'string' ? v.replace(/#[0-9a-f]{6}/gi, c => map[c.toLowerCase()] || c)
    : Array.isArray(v) ? v.map(x => swap(x, map))
    : v && Object.getPrototypeOf(v) === Object.prototype
      ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, swap(x, map)]))
      : v;
  const follow = el => {
    const element = getElement(el), chart = element?.chart;
    if (!chart) return;
    if (element.theme && element.theme !== __THEME__) return;  // its own theme: its own colours
    if (!chart.tkSet) {
      chart.tkSet = chart.setOption.bind(chart);
      chart.tkDark = false;
      chart.setOption = (option, ...rest) => {
        if (!dark()) return chart.tkSet(option, ...rest);
        chart.tkSet(swap(option, toDark), ...rest);
        repaint(chart);  // what the theme gave the chart is light: a first or a replaced option
      };
    }
    if (chart.tkDark === dark() || !chart.getOption()?.series) return;
    repaint(chart);
  };
  const repaint = chart => {
    chart.tkDark = dark();
    chart.tkSet(swap(chart.getOption(), chart.tkDark ? toDark : toLight), {notMerge: true});
  };
  const all = () => document.querySelectorAll('.nicegui-echart').forEach(follow);
  new MutationObserver(all).observe(document.body,
      {subtree: true, childList: true, attributes: true, attributeFilter: ['class']});
  all();  // a chart of a page that was dark from the start
});
</script>"""


#: The choices of the light and dark switch: what is saved, its icon and its name.
_CHOICES = (
    ("device", "devices", "Device"),
    ("light", "light_mode", "Light"),
    ("dark", "dark_mode", "Dark"),
)

# The choice is kept in the browser. This runs in the head, before the body is drawn: a saved
# dark is on the body from the first paint. With nothing saved, or a value that is none of the
# three, it changes nothing and Light is marked.
#
# The VS Code extension shows a page in a frame and names the frame after the editor's theme. There
# Device is the editor, and a page starts on it. The name stays while the user goes from page to
# page; a message brings a new one when the theme changes.
_CHOSEN = """<script>
(() => {
  const key = 'testerkit-theme';
  let chosen = null;
  try {
    const saved = localStorage.getItem(key);
    if (__CHOICES__.includes(saved)) chosen = saved;
  } catch {}  // a browser that keeps nothing
  const editors = ['testerkit-light', 'testerkit-dark'];
  const inEditor = () => window !== parent && editors.includes(window.name);
  if (inEditor()) chosen ||= 'device';
  const dark = () => chosen === 'dark' || (chosen === 'device' && (inEditor()
      ? window.name === 'testerkit-dark' : matchMedia('(prefers-color-scheme: dark)').matches));
  const mark = () => {
    const marked = document.body.dataset.tkTheme = chosen || 'light';
    document.querySelectorAll('[data-choice]').forEach(
        button => button.setAttribute('aria-pressed', button.dataset.choice === marked));
  };
  const apply = () => {
    if (chosen) Quasar.Dark.set(chosen === 'device' && !inEditor() ? 'auto' : dark());
  };
  const choose = choice => {
    chosen = choice;
    try { localStorage.setItem(key, choice); } catch {}
    apply();
    mark();
  };
  window.tkTheme = {apply, choose};
  addEventListener('message', event => {
    if (event.source !== parent || !inEditor() || !editors.includes(event.data)) return;
    window.name = event.data;
    if (window.Quasar) apply();
  });
  if (dark()) new MutationObserver((_, observer) => {
    if (!document.body) return;
    document.body.classList.add('body--dark');
    observer.disconnect();
  }).observe(document.documentElement, {childList: true});
  document.addEventListener('DOMContentLoaded', mark);
  // Paper is white: a page is light while it prints.
  addEventListener('beforeprint', () => chosen && Quasar.Dark.set(false));
  addEventListener('afterprint', apply);
})();
</script>"""

# NiceGUI sets the page's own light or dark while it starts; the choice is set right after,
# before anything of the page is drawn.
_APPLY = "\nwindow.tkTheme?.apply();\n"


def _chosen_script() -> str:
    values = json.dumps([value for value, _, _ in _CHOICES])
    return _CHOSEN.replace("__CHOICES__", values)


def theme_switch() -> None:
    """The Device / Light / Dark control. A click changes the page in the browser alone, so
    nothing on the page is loaded or drawn again."""
    ui.add_head_html(_chosen_script())
    if _APPLY not in app.config.vue_config_script:
        app.config.vue_config_script += _APPLY
    with ui.row().classes("testerkit-theme").props('role=group aria-label="Light or dark"'):
        for value, icon, name in _CHOICES:
            button = ui.button(icon=icon, color=None).classes("testerkit-button")
            button.props(f'flat dense aria-label="{name}" data-choice={value}').tooltip(name)
            button.on("click", js_handler=f"() => window.tkTheme.choose('{value}')")


def data_range(low: float, high: float, *, round_low: bool = False) -> dict[str, Any]:
    """The ``min`` and ``max`` of a value axis that a chart works out from its data. Such an
    end is no round number, and ECharts would write it with every digit, so it gets no label;
    the round labels between stay. *round_low* keeps the label of a *low* that is one (0)."""
    labels = (
        {"showMaxLabel": False} if round_low else {"showMinLabel": False, "showMaxLabel": False}
    )
    return {"min": low, "max": high, "axisLabel": labels}


def chart_theme() -> dict[str, Any]:
    """The ECharts theme, made from theme.css: a chart can't read the names."""
    text, muted, line = colour("text"), colour("text-muted"), colour("line")
    axis = {
        "axisLine": {"lineStyle": {"color": colour("line-strong")}},
        "axisTick": {"lineStyle": {"color": colour("line-strong")}},
        "axisLabel": {"color": muted},
        "splitLine": {"lineStyle": {"color": line}},
        "nameTextStyle": {"color": muted},
    }
    return {
        "color": [colour(f"chart-{n}") for n in range(1, CHART_COLOURS + 1)],
        "backgroundColor": "transparent",
        "textStyle": {"fontFamily": theme_values()["font-text"]},
        "title": {"textStyle": {"color": text}, "subtextStyle": {"color": muted}},
        "legend": {
            "textStyle": {"color": text},
            "inactiveColor": colour("line-strong"),
            "pageTextStyle": {"color": muted},
            "pageIconColor": colour("accent"),
            "pageIconInactiveColor": colour("line-strong"),
        },
        "tooltip": {
            "backgroundColor": colour("surface-raised"),
            "borderColor": colour("line-strong"),
            "textStyle": {"color": text},
        },
        "toolbox": {"iconStyle": {"borderColor": muted}},
        "dataZoom": {"textStyle": {"color": muted}, "borderColor": line},
        "categoryAxis": axis,
        "valueAxis": axis,
        "timeAxis": axis,
        "logAxis": axis,
        "markLine": {"label": {"color": text}},
        "gauge": {
            "axisLine": {"lineStyle": {"color": [[1, line]]}},
            "axisTick": {"lineStyle": {"color": muted}},
            "splitLine": {"lineStyle": {"color": text}},
            "axisLabel": {"color": muted},
        },
    }


app.get(CHART_THEME_URL, include_in_schema=False)(chart_theme)
app.add_static_files(URL, _STATIC)
# A chart that sets a theme of its own keeps it.
ui.echart.default_props(f"theme={CHART_THEME_URL}")
# Tabs as on the run page: the icon beside the word. Fields short. A page's own props win.
ui.tabs.default_props("inline-label no-caps dense")
for _field in (ui.input, ui.number, ui.select, ui.textarea):
    _field.default_props("dense")


def class_names() -> dict[str, str]:
    """Name of a Tailwind colour class -> name of the value: ``bg-raised``, ``text-muted``,
    ``border-line`` ..."""
    return {
        name.removeprefix("surface-").replace("text-muted", "muted"): name
        for name in theme_values()
        if not name.startswith(("font-", "shadow", "radius"))
    }


def load_theme() -> None:
    """Put the theme on the page being built, once."""
    client = ui.context.client
    if getattr(client, "testerkit_theme", False):
        return
    client.testerkit_theme = True  # type: ignore[attr-defined]
    # run_configuration.css is on every page: the tab that uses it is filled after the page was
    # sent. Its rules are under .tk-config and .tk-versions.
    for sheet in ("theme.css", "global.css", "run_configuration.css"):
        version = int((_STATIC / sheet).stat().st_mtime)
        ui.add_head_html(f'<link rel="stylesheet" href="{URL}/{sheet}?v={version}">')
    colours = "".join(f"--color-{cls}:var(--tk-{name});" for cls, name in class_names().items())
    theme = f"@theme inline{{{colours}--text-sm:13px}}"
    ui.add_head_html(f'<style type="text/tailwindcss">{theme}</style>')
    ui.add_head_html(_dark_script())
    # On the layout itself: a list that is drawn again must not take the colours with it.
    # First in the layout, so a page's own ui.colors(), wherever it stands, is applied after it.
    with client.layout:
        ui.colors(**_brand()).move(target_index=0)


def _brand() -> dict[str, str]:
    """NiceGUI's named colours as the theme's, but for those the script set with app.colors()."""
    colours = {
        "primary": "var(--tk-accent)",
        "secondary": "var(--tk-text-muted)",
        "accent": "var(--tk-accent)",
        "dark": "var(--tk-surface-raised)",
        "dark_page": "var(--tk-surface)",
        "positive": "var(--tk-pass)",
        "negative": "var(--tk-fail)",
        "info": "var(--tk-accent)",
        "warning": "var(--tk-warn)",
    }
    set_colours = getattr(app, "colors", None)  # NiceGUI 3.6 and newer
    if set_colours is None:
        return colours
    own = app.config.quasar_config.get("brand", {})
    for name, parameter in inspect.signature(set_colours).parameters.items():
        key = name.replace("_", "-")
        if name in colours and own.get(key, parameter.default) != parameter.default:
            colours[name] = own[key]
    return colours

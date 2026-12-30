# One theme for the operator UI (#317, Y298): plan and log

Adopted by the owner on 2026-12-28, as shown in the pictures: "Yes, consistent and easy to change later".

## What users see

- Every page has the look of the editors: paper ground, Geist and Selawik, one blue for actions, lines instead of
  shadows, column heads in plain case.
- Side menu in dark slate. At 1180 pixels or less it is folded behind a button (Y312).
- Table rows of 34 pixels. No page gets taller than it was.
- Outcome colours as in Y326, always with the word.
- Information, order and behaviour of the pages stay as they are.

## The rule

`static/theme.css` is the only file that names a colour, a font or a shadow, light and dark. Pages, components, the
editors, charts and the reports' screens use the names. A test refuses a new fixed colour. Changing one value there
changes it on every page, in the editors, in the charts and on users' own pages.

## Names

Public, so users' own pages can use them: `--tk-` in front, so that they can't clash with a user's own names.

- Grounds: surface (page), surface-raised (cards), surface-sunken (strips, hover). Lines: line, line-strong
- Text: text, text-muted. Actions: accent, accent-soft, on-accent
- Outcomes, each with -soft: pass, fail, warn, skip, run (Y326)
- Drawings: band, band-edge, dot. Charts: chart-1 to chart-8. Menu: menu, menu-raised, menu-line, menu-text,
  menu-text-muted, menu-mark, menu-warn
- shadow, font-text, font-code, font-title

The editors' short names (ink, mute, act and so on) go: one word for one thing.

## How it works

- Tailwind classes made from the names (`text-muted`, `bg-raised`, `border-line`, `text-pass`) through an
  `@theme inline` block. NiceGUI's CSS layers need NiceGUI 3.0: raise the minimum after checking PyPI.
- `shared/theme.py` serves the stylesheet itself, so a script with a server of its own gets it. `load_theme()` adds it
  once per page; the menu, `create_layout`, `page_layout`, `page_header` and `data_table` call it.
- Rules for NiceGUI's own elements are in the layer "components": a user's class or style wins.
- Charts can't read CSS names: their theme is made from `theme.css`, never a second copy by hand. Users' own charts get
  it too, unless they set their own.

## Steps, one branch, one merge

1. theme.css, theme.py, the editors on the names, the tests
2. Menu, header, shared components
3. Dashboard, results, run
4. Launch, live, metrics, measurements, explore
5. Channels, events, files, units
6. Lists and detail pages of the configuration
7. Designer, docs pages
8. Charts
9. Docs (custom-pages.md), the skill testerkit-interactive, screenshots, CHANGELOG

## Tests

- No Tailwind palette class, hex, rgb() or Quasar palette name in `ui/**/*.py` or any CSS but theme.css. The list of
  files not converted yet may only shrink and ends empty.
- Contrast of every text pair at least 4.5 to 1, light and dark, calculated from theme.css.
- Each layout function of custom-pages.md brings the styles by itself, under `testerkit serve` and on an own server.
- One changed value in theme.css reaches a list page, an editor, a chart and a custom page.

## Not in this work

A way to switch dark on: asked separately. The dark values stay complete.

## Log

- 2026-12-27: prototype of the menu, dashboard, results, run and a custom page; pictures sent to the owner.
- 2026-12-28: adopted.
- 2026-12-28: steps 1 to 3 built on dev (not committed). NiceGUI minimum 3.0. Choices for the owner: the
  class for --tk-text is `text-text`; --tk-skip-soft is darker so that "done" reads as filled; --tk-menu-mark
  is lighter for 4.5 to 1. Found, not changed: the timeline is empty when its tab is opened by address;
  a server of one's own shows no logo. Left for step 8: charts have the light values only.
- 2026-12-29: caught up with dev (cb5b70a9); steps 4 to 7 built (not committed). No new names. Event
  categories use chart-1 to chart-7, chart-8, warn and skip. The smallest heights of a table follow the 34
  pixel rows (6.5rem, 10.75rem from three rows, 16rem from six), so no table has empty space (#373 stays).
  Left for step 8, and why five files are still on the test's list: the colours that carry data in charts
  and drawings (channels list and detail, designer graph, explore chart, metrics charts), the diagrams of
  the docs pages (mermaid's own theme). Found, not changed: the station page's last-run badge shows HTML
  as text; on a narrow window the requirements table is wider than its card, and labels of a channel's
  card overlap.
- 2026-12-29: paused partway through the shared page frame, tabs, fields and step 8. Before going on, bring the
  branch up to dev (b00b0207 or later). In `layout.py` the Active Tests block is gone (Y366): drop its restyled
  version and give `_create_running_tests` and `_render_running_test` in the header the colours of the bell. The
  bell's button keeps `color=None`, or it turns blue instead of amber. The screenshots tour, dashboard, results
  and run-page are new on dev. Long serial numbers in tables: #389, no rule decided yet.
- 2026-12-29: caught up with dev and finished (not committed): the shared frame, tabs, fields and Refresh, chart
  colours from theme.css, the running tests in the header, custom-pages.md, the skill testerkit-interactive,
  CHANGELOG, the docs screenshots. Detail pages of parts, stations, instruments and fixtures have their title
  and buttons in the shared header, above the card; launch and designer got a title. Fixed on the way: below
  1024 pixels the tabs' scroll arrows were hidden with the icons, and the fixture diagram was not turned for
  dark. Open: the chart palette fails the dataviz validator in light and dark (values unchanged, owner's
  choice); the dashboard, channel, profile, test, run and two part pages keep title rows of their own.
- 2026-12-29: review fixes (not committed). A page's own `ui.colors()`, `app.colors()`, header, buttons and
  empty columns are left alone; tables of one to five rows show every row; the panels and tables bring the
  theme by themselves; the timeline and a chart with a theme of its own are right in dark. NiceGUI minimum
  3.5: below that, charts don't take the theme.
- 2026-12-30: the chart palette is decided by the owner. No published palette (13 measured, IBM Carbon the best fit)
  passes contrast on white and dark and red-green colour blindness for eight lines, so the eight come from a search:
  vivid, the same hue in light and dark, no red or green, line 1 the accent. Reached: red-green distance 9.3 light and
  7.8 dark (8 is good), normal sight 15.8 and 14.6. Accepted: 3, 4 and 8 are below 3 to 1 on white (lowest 2.3), so no
  words in a chart colour. test_theme.py measures it. A colour that repeats is dashed, then dotted. Hues spread evenly
  and ten colours were tried and lost too much distance.
- 2026-12-30: style "B, Front panel" built (Y403), chosen by the owner from pictures of three directions. It
  replaces the paper ground, Selawik titles and lines without shadows above; the Selawik font files are gone. New names:
  line-control, action, action-hover, radius, radius-small, shadow-raised. Field and button edges are 3 to 1, the focus ring
  shows on every control (the side menu's in menu-mark), and test_theme.py measures both and the unchosen tab. Heights:
  tabbed detail pages are up to 23 pixels shorter. Docs screenshots follow in a commit of their own. Open: in dark, Quasar writes white on the
  light accent (notifications, the date picker); no page turns dark by itself, because no dark setting is passed to NiceGUI.

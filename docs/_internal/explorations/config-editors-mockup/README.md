# Config editor mockup

A clickable mockup of the editors for every config kind. Open `index.html` in a browser.
Nothing is saved, and every name and reading in it is invented. It is not product code: the
JavaScript is dense because it was written to be thrown away. Copy the behaviour, not the code.

After changing a part, run `python build.py` to write `index.html` again.

| File | Holds |
|---|---|
| `model.js` | the example project, limits, sweeps, what is still missing, the YAML |
| `profiles.js` | what a profile changes, the layers, the compare view, the selector's data |
| `editor.js` | the list, the settings panel, every action |
| `kdata.js` | example parts, fixtures, stations, instruments, assets and project settings |
| `kinds.js` | the editors for those six kinds, on one shared frame |
| `lib.js`, `style.css`, `editor.css`, `kinds.css` | drawing helpers and looks |

## State

Accepted for building on 2026-12-25, all kinds. The build plan is `config-editors.md` on the branch
`feat/config-editors`.

## Rules for these editors

- Start with visual research: look at how other tools show the same thing, and be no worse.
- An editor edits. It does not draw results again next to a YAML box.
- It prevents schema errors and missing information while you work, and says why it refuses.
- One line per item, tabs that fit, no long scroll. The settings panel does not jump between tabs.
- One design for every kind, on a laptop and on a phone.
- A change shows what it does to past readings before it is saved, and can be undone.
- The files stay the source: an editor saves only the lines that changed (Y256).
- Part, limit and test setup stay in separate files. The part says what is true of the product, the
  limit says how it is judged.

## How profiles are shown

- A profile builds on the test code (plain pytest) or on one sequence, which builds on the test code.
- Pick what is tested first: a sequence, or "Tests, no sequence". Its profiles are then tabs.
- Each limit lists every layer that sets it, with the one in use on top.
- Compare shows every step once, with a column per profile.

## Checked

In Chrome at 360 to 1440 pixels wide. The example profiles were run through TesterKit in a real
project: the limits it reports and the number of vectors were the same. Not checked in Safari.

## Known gaps

- Sweeps and retries show only the old value, not every layer.
- Limits set once for a whole sequence are missing.
- Steps inside a called sequence and role mapping cannot be edited.
- With more than a few profiles, the compare view shows marks instead of values.
- Instrument ranges that change with conditions, fixtures with a driver or built-in instruments, and
  most data storage settings cannot be edited.

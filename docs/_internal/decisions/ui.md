# UI

Not carried over from the old log yet: search it for older `ui` decisions.

**Y298 – Every page of the operator UI has the look of the editors, from one theme.** Named colours, fonts
and shadows, light and dark, are in one file, and no page names a fixed colour. A user's own page gets
them from any of TesterKit's layout functions, also in a script with its own server. *Why (owner):*
"something I can restyle later without massive file edits".

**Y308 – A unit is its part number and serial number.** For a run without a part number, UUT History shows
only runs with the same serial number that also have no part number. *Why:* without a part number, nobody
knows that it is the same unit.

**Y309 – A person chooses a session from a list of recent ones,** each shown by its start time and what
started it, never by typing an id. *Why:* a person can recognize those.

**Y312 – In a window of 1180 pixels or less the sidebar closes, on every page,** and a menu button in the
header opens it. On a phone, the Measurements tab of a run is a list with one line for each value: its
outcome, its name, where it lies between its limits, and the value. A tap on the line shows the limits,
the step and what was saved. *Why:* the menu and wide tables left too little room for the results in a
narrow VS Code tab and on a phone.

**Y326 – An outcome has one colour everywhere, and grey means that nothing was judged.** Done is filled
grey, not green. Skipped, waiting and never run are a grey outline, because they did not run. Passed is
green, failed and aborted red, errored and terminated amber, running blue. The word always stands beside
the colour, except on a timeline bar, which has the name of the step. The operator UI, its timeline and
the reports take the colours from one place. *Why:* green for done claims a pass that nobody checked.

**Y330 – In the VS Code extension's side panel, a step or a reading says its outcome in its line unless
it passed;** for a passed one the word shows when you point at the line. *Why:* problems stand out, and
"passed" does not repeat down the list. *Amends Y326, whose word stands beside every colour.*

**Y366 – What goes on now is in the top bar, not in the sidebar (2026-12-29).** The tests that run are a number
beside the bell, such as "2 running", with a list like the bell's; nothing is shown while none runs. Each
entry names the unit, the step and the station, never the run ID, and a click opens its readings, or the live
page when it waits for an answer. A launch with several sites is one entry. The Active Tests block of the
sidebar goes away. *Why:* it pushed the menu down with every test, and the entries of the menu are about the
past. Rejected: a line in the sidebar that is always there, a list that opens out of the sidebar, and a count
beside Results. *Built with #367.*

**Y392 – The eight chart colours are one set, found by a search and measured by a test (2026-12-30).** They are
vivid, keep their hue in light and dark, avoid red and green, and stay apart for a red-green colour-blind reader.
Three of them are light on white, so no words are written in a chart colour. From the ninth line on a colour
repeats and the line is dashed. *Why (owner):* asked for colours "already balanced" for white, dark and colour-blind
readers that also "pop" on white; chose this set knowing the light ones, with "We can change later". Rejected: 13
published palettes, IBM Carbon the closest, because none passed everything for eight lines; hues spread evenly,
because the lines came closer together. Measurements: `docs/_internal/explorations/ui-theme.md`. *Built with #317.*

**Y398 – A run's settings are shown against its git commit (2026-12-30).** A run's page has a Configuration tab,
and each definition's page a Versions tab. A file the run found committed is shown from git; one that was not is
shown from what the run saved, as a version of its own beside the commits. A run belongs to a definition by
repository, project name, kind and path, never by the optional display name. The version equal to the file on disk is marked
Current. A dot is black for a commit, orange for a version git does not have, and grey when the project is not in
git. *Why:* a run knows its settings and git knows who changed them and why, but no page showed both, so a setting
changed at the bench and never committed could not be found. Nothing more is saved with a run, so either tab can be
changed or removed later. Rejected: grouping committed runs by the fingerprint of their settings, because a new
release changes it for a file nobody touched. Design and known limits: `docs/_internal/explorations/config-versions.md`.

**Y403 – The operator UI looks like the front panel of an instrument (2026-12-30).** White panels stand on a cool grey
page, and a chosen tab is joined to the panel it opens, with a blue line on top. Fields and buttons have an edge of
at least 3 to 1 against their ground, and every control shows a ring when the keyboard reaches it; a test measures
both. Pages keep their layout. *Why (owner):* did not "love the flatness of the tabs or the cream everywhere" and wants
the framework "to feel precise, professional, intentional, clean"; chose this from three directions shown on the real
pages. Rejected: a white page ruled with heavy black lines, and black on pure grey with raised tabs. Measurements:
`docs/_internal/explorations/ui-theme.md`. Changes the colours of Y298, not its rule that they live in one file.

**Y406 – The operator UI has a light and dark switch (2026-12-30).** Device, Light or Dark, as the last line of the
sidebar; it starts on Light, and the browser remembers the choice. *Why:* a bench and a desk differ and there is no
login, so the choice belongs to the browser, not the project; starting on Light leaves a user's own page with fixed
colours as it was. Rejected: starting on Device, which would turn such a page dark after an update, and a place in the
top bar, for a control that is used rarely.

**Y451 – In a VS Code tab, a page is light or dark as the VS Code theme is (2027-01-02).** There the switch of Y406
starts on Device, and Device is the editor's theme, also when it changes. Light or Dark chosen in the page still wins,
until VS Code closes: the page server gets a new address each time. In a browser Y406 stays as it is. *Why:* a light page in a dark editor is glaring, and the marks and lists of the
extension follow the theme already.

**Y419 – A run's page shows which inputs each reading was taken with (2026-12-31).** On a wide screen the
Measurements table has an Inputs column, only when the run has inputs; on a phone the inputs stay beside the
measurement's name. The line shows only the inputs that differ between the readings of that step, with a
retry first (`retry 1, vin=4.5 V, load=1.0 A`); long text ends in "…" and no line gets taller. All inputs
show on hover, and on a phone on the second line after a tap. Readings saved on the step and on its vectors
look the same. In the Steps table the Vector column shows the number of vectors of the step, and nothing for a
step without any. *Why:* the readings of a test with several vectors could not be told apart.

**Y435 – A sequence made from picked steps gets a copy of the limits, retry, timeout, on fail and on error
that applied to them (2026-12-31).** *Why:* nothing is judged or repeated differently, and one undo takes it
back. *Not built yet: #190.*

**Y436 – A profile's changes to the steps of a called sequence are edited on the profile's tab, after 0.8.0
(2026-12-31).** A click on the call opens it: its steps appear below and are edited like the others, and the
change is saved in the profile. On the sequence's own tab the call stays closed. *Why:* those steps belong to
a shared file. *Not built yet: #443.*

**Y449 – The browser UI shows the project's git branch and says when it changed under unsaved edits (2027-01-01).**
The branch name stands in the top bar of every page, also on a phone; a project without git shows nothing. It is only
shown: switching stays in the terminal or VS Code. When the branch changes while a tab has unsaved edits, the edits
are kept, the name turns amber and the editor names both branches. There is no extra question: the save window that
comes anyway says on which branch the edits were started, and its button names the one that is written to. Open lists
of config files follow the files. *Why:* `testerkit serve` works on the files of a clone whose branch can be switched
under it, and edits started on one branch were saved on another without a word. Rejected: only the branch name, which
leaves it to the user to notice the switch.

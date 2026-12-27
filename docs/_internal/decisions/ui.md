# UI

Not carried over from the old log yet: search it for older `ui` decisions.

**Y298 – Every page of the operator UI has the look of the editors, from one theme.** Named colours, fonts
and shadows, light and dark, are in one file, and no page names a fixed colour. A user's own page gets
them from any of TesterKit's layout functions, also in a script with its own server. *Why (owner):*
"something I can restyle later without massive file edits". Not built yet: #317.

**Y308 – A unit is its part number and serial number.** For a run without a part number, UUT History shows
only runs with the same serial number that also have no part number. *Why:* without a part number, nobody
knows that it is the same unit. Not built yet: #272.

**Y309 – A person chooses a session from a list of recent ones,** each shown by its start time and what
started it, never by typing an id. *Why:* a person can recognize those. Not built yet: #170.

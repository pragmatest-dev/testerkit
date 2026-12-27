# UI

Not carried over from the old log yet: search it for older `ui` decisions.

**Y298 – Every page of the operator UI has the look of the editors, from one theme.** Named colours, fonts
and shadows, light and dark, are in one file, and no page names a fixed colour. A user's own page gets
them from any of TesterKit's layout functions, also in a script with its own server. *Why (owner):*
"something I can restyle later without massive file edits". Not built yet: #317.

# operator-ui/designer
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/designer/page.py
- src/testerkit/ui/pages/designer/properties.py
- src/testerkit/ui/pages/designer/matching.py
Decisions: Y256
Claims:
- "Any pin can go to any channel": page.py, _handle_chart_click
- a click on a line opens Delete Connection: page.py, _handle_chart_click; properties.py
- "The station file isn't changed": properties.py, show_add_instrument_dialog
- 1 is drawn as CH1: src/testerkit/ui/pages/designer/graph.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- TP_GND wired by clicks to the LO terminal of dmm: 3/3 pins wired
- a click on a line opens its properties with the button Delete Connection (the button itself: properties.py, not clicked)
- Auto-Match, YAML Preview, Clear All
- an empty project: the empty state

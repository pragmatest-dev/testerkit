# operator-ui/fixtures
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/fixtures/list.py
- src/testerkit/ui/pages/fixtures/detail.py
- src/testerkit/ui/shared/services.py
Decisions: none
Claims:
- Versions tab, observed rows open: fixtures/detail.py, fixtures/list.py
- "any": fixtures/detail.py, info_field Parts and Stations
- the columns: src/testerkit/ui/pages/fixtures/detail.py
- New and Edit open the editor: fixtures/list.py, fixtures/detail.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- /fixtures/buck_3v3_bench: the three tabs
- a project without fixtures: the empty state

# operator-ui/sequences
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/sequences/list.py
Decisions: Y218 (12), (14), (15), (35)
Claims:
- Versions in the editor: sequences/profile_ui.py, tabs
- a row opens the editor and New makes a sequence: sequences/list.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- one sequence listed; a click changes nothing
- a file with an error: row Error
- testerkit sequence show rail, testerkit sequence list
- a project without sequences: the empty state

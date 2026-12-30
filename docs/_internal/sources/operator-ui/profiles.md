# operator-ui/profiles
Checked: bc898930
Code:
- src/testerkit/ui/pages/profiles/list.py
- src/testerkit/ui/pages/profiles/detail.py
- src/testerkit/api/config_lists.py
- src/testerkit/api/responses.py
- src/testerkit/ui/pages/sequences/editor.py
Decisions: none
Claims:
- Overview and Versions tabs: profiles/detail.py
- the layer names: responses.py, LimitLayer; config_lists.py
- State: profiles/detail.py, the skipped state (read, not run)
- no sweeps column: profiles/detail.py
- Edit: profiles/detail.py
- New: profiles/list.py, _ask_the_sequence; sequences/editor.py, open_new_profile
Runs:
- tests/test_ui/test_profiles_new.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- /profiles/production and /profiles/characterization (limits removed, a sweep shown only in Profile YAML)
- Launch Test opens /launch?test_profile=production with the profile chosen

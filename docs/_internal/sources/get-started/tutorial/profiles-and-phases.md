# get-started/tutorial/profiles-and-phases
Checked: 644d438b
Code:
- src/testerkit/execution/profiles.py
- src/testerkit/execution/profile_steps.py
- src/testerkit/models/project.py
Decisions: Y18, Y223
Claims:
- "A profile can't add steps or change their order": src/testerkit/execution/profile_steps.py, check_profile_steps
- "mocks run only in development": run below
Runs:
- pytest -v: development, limit 3.135 to 3.465
- --test-profile production: refused, message on the page
- --test-profile production --rehearse: refused for the same reasons
- --test-phase development with production: limit 3.234 to 3.366; with characterization: 5 vectors, 6 passed

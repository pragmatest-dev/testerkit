# get-started/tutorial/index
Checked: 644d438b
Code:
- examples/README.md
- examples/01-vanilla to 07-profiles
- src/testerkit/execution/profile_steps.py
Decisions: Y2
Claims:
- "A profile works without a sequence": src/testerkit/execution/profile_steps.py, check_discovered_steps
- "Most of their tests never switch the supply off": examples/*/tests, only TestPowerSequence.test_cooldown in 03 calls disable_output
Runs:
- the lessons, from an empty folder with a fresh venv, typing only what the pages say
- a station file and one test, no part and no sequence: 1 passed

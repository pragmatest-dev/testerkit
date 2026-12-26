# reference/cli
Checked: f1fa48c8
Code:
- scripts/generate_reference_docs.py
- src/testerkit/cli/__init__.py
Runs:
- exit codes: runs --bogus, an unknown command and validate with a missing path give 2; show with an unknown run and docs show with an unknown page give 1

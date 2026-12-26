# ai-agents/datasheet-to-tests
Checked: f1fa48c8
Code:
- src/testerkit/skills/testerkit-datasheets/SKILL.md
- src/testerkit/skills/testerkit-datasheets/references/test-pipeline.md
- src/testerkit/mcp/tools.py
Decisions: Y218 (145, 146, 150, 156)
Claims:
- stages, stopping points, the replaced conftest.py, the pattern without a current limit: test-pipeline.md
Runs:
- the calls of the first four stages, by a script: init, save test, run, save sequence, validate, save part, new instrument, save station, match
- the test on the page: passed on simulated instruments
- no assistant read a datasheet
- the test on the page, closed during its wait: the output was switched off by the finally

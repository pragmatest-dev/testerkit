# sequences/steps
Checked: d23454b9
Code:
- src/testerkit/models/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/step_code.py
- src/testerkit/cli/runs.py
- src/testerkit/cli/sequence.py
- src/testerkit/ui/pages/profiles/detail.py
Decisions: S1, S2, Y75, Y76, Y142, Y218 (185)
Claims:
- characters of a name, YAML booleans, "/": src/testerkit/models/sequence.py, _Name
- "unique in the whole file": src/testerkit/models/sequence.py, SequenceConfig._check_unique_step_names
- "exactly one of these keys": src/testerkit/models/sequence.py, _step_kind
- forms of a target: src/testerkit/pytest_plugin/hooks.py, _step_file, _resolve_step_test
- settings by step type: src/testerkit/models/sequence.py, _StepFields, TestStepConfig, ActionStep, SequenceStepConfig, PromptStep
- "never with results": Y142; src/testerkit/ui/pages/profiles/detail.py and src/testerkit/cli/sequence.py show it
- step path with -v: src/testerkit/cli/runs.py, show
Runs (the project of sequences/sequences):
- the two rail steps: the output on the page
- wrong names, a name used twice in one list and in two lists, two and no type keys, a missing file and function: refused by testerkit validate
- a dotted module as target: runs; a class alone: pytest passed, outcome done, no test ran
- description: in sequence show; not in show, its JSON or its HTML
- a sequence that calls power_board twice, warm and cold: the paths on the page
Runs after the reading review (daebbc7a, one simulated project for all pages):
- sequences/temps.yaml, which calls power_board as cold and warm: show -v, the rows on the page
Open issues that change this page: #252 (a target that names a class)

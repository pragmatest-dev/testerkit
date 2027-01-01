# runs/required-inputs
Checked: d23454b9
Code:
- src/testerkit/execution/phase_policy.py
- src/testerkit/execution/profiles.py
- src/testerkit/execution/site_runner.py
- src/testerkit/models/project.py
- src/testerkit/models/test_config.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/data/exporters/json_exporter.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/pages/results/list.py
- src/testerkit/models/local_state.py
- src/testerkit/cli/prompts_cmd.py
- src/testerkit/ui/shared/dialogs.py
Decisions: Y33, Y180, Y181, Y202, Y223, Y236
Claims:
- "`image:` adds a picture": src/testerkit/models/test_config.py, PromptConfig.image; src/testerkit/pytest_plugin/hooks.py, _resolve_identity
- "Listing uut_serial, uut_part_number or uut_revision here is an error": src/testerkit/models/project.py, REFUSED_INPUT_KEYS, _check_required_input_keys
- "every phase except development requires all of them": src/testerkit/models/project.py, DEFAULT_ON, PhasePolicy.setting; Y202, Y223
- "plain pytest doesn't ask", "It saves a value you give", order of the sources, "An empty answer": src/testerkit/execution/profiles.py, resolve_required_inputs
- "in the order of the file, except that the operator comes first": src/testerkit/execution/profiles.py, required_input_stages, resolve_required_inputs (goes through the inputs as declared); src/testerkit/pytest_plugin/hooks.py, _ask_run_inputs
- "The unit's serial number is asked last": src/testerkit/pytest_plugin/hooks.py, _resolve_serials
- "Earlier answers are shown", "unless the input's name contains serial", "first in the list of choices": src/testerkit/prompts/core.py, ask, is_serial_field, _newest_first; Y33
- "asks again if you type something else", "A number or choice question is asked again": src/testerkit/prompts/core.py, _tty_handler
- "phases lists the phases you use besides development": src/testerkit/execution/phase_policy.py; src/testerkit/models/project.py, ProjectConfig
- timeout_seconds with CI set: src/testerkit/prompts/core.py; src/testerkit/execution/profiles.py, resolve_required_inputs
- names of the option and the variable: src/testerkit/execution/profiles.py, required_input_key_to_cli_flag, required_input_key_to_env_var
- "each question is asked once": src/testerkit/execution/site_runner.py, _resolved_flags
- "checked like a typed answer", a number and a choice: src/testerkit/execution/profiles.py, _checked_input
- the login name, --operator: src/testerkit/execution/profiles.py, fill_operator, os_login_user, install_session_inputs; Y181
- "saved as the run's operator", "the unit's lot number": src/testerkit/execution/profiles.py, RUN_COLUMN_OPTIONS; Y180
- "Every other input is saved under its own name, for the whole run": src/testerkit/execution/profiles.py, record_required_inputs; src/testerkit/data/exporters/json_exporter.py; Y236
- "The last three answers": src/testerkit/models/local_state.py, RECENT_LIMIT; the list in the browser: src/testerkit/ui/shared/dialogs.py; recent values: src/testerkit/cli/prompts_cmd.py, _describe
Runs (new small project with git and its own data folder):
- pytest --test-phase production in a terminal, answered WO-4711 and SN001: the output on the page, lines left out; its JSON export: the lines on the page
- the page's YAML as written, for production and with the development setting: asked in both; an empty answer to a number and a choice question: asked again
- the same with --work-order; without a phase: not asked, passed
- the same with CI set and no work order: the message on the page; with timeout_seconds 3: refused after 3 s
- operator, number, choice and lot inputs, asked twice: order as on the page, earlier answers shown, text refused for a number, an empty answer refuses the start
- values as options and variables, a choice outside the list (refused), a number that isn't one (refused), --operator and --operator-id
- a value given in development: saved; operator not given: login name
- required_inputs_recorded false for production: not asked; true for development: asked
- uut_part_number as a required input: refused
- two sites (copy of 12-parallel-sites): asked once, saved with both runs
- five starts with WO-1 to WO-5: the fifth question shows "Recent: WO-4, WO-3, WO-2"; testerkit dialogs list during a sixth: "recent values: WO-5, WO-4, WO-3", with --json as suggestions

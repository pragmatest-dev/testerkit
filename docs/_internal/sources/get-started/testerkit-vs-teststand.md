# get-started/testerkit-vs-teststand
Checked: d3a8a21b
Code:
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/client.py
- src/testerkit/cli/runs.py
- src/testerkit/instruments/switch.py
Decisions: none
Claims:
- "goes to cleanup by default", "goes on with the next step": src/testerkit/pytest_plugin/hooks.py, StepPolicy, _policy_of; docs sequences/failures-and-errors
- what a step can run: src/testerkit/models/sequence.py, _step_kind
- report formats: testerkit show --help (html, pdf, json, csv)
- "TesterKit judges each reading again": src/testerkit/client.py, _build_measurement
- "keeps TesterKit runs apart": src/testerkit/instruments/switch.py, locks of TesterKit (filelock)
- "You write the YAML in a text editor": src/testerkit/ui/pages/sequences/list.py has only a launch button
- TestStand (official NI pages, opened 2026-12-26, read as quoted by WebFetch; the online help at ni.com/docs could not be read):
  - https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html: adapters for LabVIEW, C/C++, .NET, Python; single installer
  - https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html: sequence editor, steps, code modules, test socket, operator interfaces, reporting and database logging
  - https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html: step groups, run-time error goes to Cleanup, Numeric Limit step type, Property Loader, subsequence
  - https://www.ni.com/en/support/documentation/supplemental/08/teststand-report-generation-and-customization.html: report formats with XML and ATML
Runs (one simulated project):
- pytest --sequence power_board --uut-serial=SN001 -v: 3 passed (the page's sequence and test)

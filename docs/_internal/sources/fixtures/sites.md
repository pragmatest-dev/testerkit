# fixtures/sites
Checked: f1fa48c8
Code:
- src/testerkit/execution/sites.py
- src/testerkit/execution/site_runner.py
- src/testerkit/execution/uut_provider.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/api/run_status.py
- src/testerkit/models/project.py
- examples/12-parallel-sites/fixtures/dual_site_bench.yaml
Decisions: Y122, Y179, Y218 (131)
Claims:
- names, index: src/testerkit/models/test_config.py, FixtureDefinition._validate_connections_and_sites; src/testerkit/execution/sites.py, resolve_site_token
- what a site states: src/testerkit/models/test_config.py, FixtureDefinition.site_connections
- one process per site: src/testerkit/execution/site_runner.py, SiteRunner
- -n refused: src/testerkit/pytest_plugin/hooks.py, _refuse_workers_with_sites
- asked per site: src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial
- most severe outcome: src/testerkit/api/run_status.py, launch_status
- child_grace_seconds: src/testerkit/models/project.py, MultiSiteConfig
Runs:
- copy of examples/12-parallel-sites: two runs, one session; --site right
- a misspelled connection in a site: the message
- one site fails: the last line, exit code 1
- -n 2: refused
- no serials in a phase that requires them, at a terminal: asked per site
Open issues that change this page: none

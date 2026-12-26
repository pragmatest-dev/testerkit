# stations/check-a-match
Checked: daebbc7a
Code:
- src/testerkit/ui/pages/parts/detail.py
- src/testerkit/ui/pages/parts/stations.py
- src/testerkit/mcp/tools.py
- src/testerkit/mcp/server.py
- src/testerkit/matching/service.py
Decisions: Y207, Y218 (31)
Claims:
- the tab lists compatible stations only: src/testerkit/ui/shared/services.py, get_compatible_stations_for_part
- no link to the page with the missing capabilities: src/testerkit/ui/pages/parts/requirements.py is the only page that links to it, and only it links there
- the tool's forms: src/testerkit/mcp/tools.py, _match, match_report
- the search compares accuracy and resolution: src/testerkit/matching/service.py, _infer_depth, capability_satisfies
- project in another folder: src/testerkit/matching/service.py, _add_catalog_capabilities uses the working directory
Runs:
- testerkit serve, both pages read in a browser; GET /api/match
- the tool's function with the arguments on the page; with project from another folder: everything missing
- the search answers bd_65, the multimeter of bench_2

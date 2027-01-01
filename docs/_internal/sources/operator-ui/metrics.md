# operator-ui/metrics
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/metrics_page.py
Decisions: none, Y408
Claims:
- tabs and cards: src/testerkit/ui/pages/metrics_page.py, _render_summary_cards, _render_ppk_table, _render_retest_body, _render_time_loss_body, _render_assets_body
- the filters of each tab: src/testerkit/ui/pages/metrics_page.py, _filter_args, _load_assets
- 30 days: src/testerkit/ui/pages/metrics_page.py, _initial_filter_state
- development left out, the note: src/testerkit/ui/pages/metrics_page.py, _fetch_development_view, _development_banner_visibility (the hidden state not run)
- updates when a run ends: src/testerkit/ui/pages/metrics_page.py, subscribe_with_refresh on run.ended
- no screen names simulated instruments: grep of src/testerkit/ui/pages for "mock" finds only the launch form; the policies refuse mocks outside development (docs/profiles/policies.md)
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- each tab with data and with none; the address after Part, Phase and Group by
- a run with --mock-instruments: no word about it on /, /results, the run page, /metrics, /explore, /uuts; run_config.json lists the option

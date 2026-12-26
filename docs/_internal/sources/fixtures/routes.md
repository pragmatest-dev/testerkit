# fixtures/routes
Checked: f1fa48c8
Code:
- src/testerkit/instruments/route_manager.py
- src/testerkit/instruments/routed_proxy.py
- src/testerkit/instruments/switch.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/reservation.py
- src/testerkit/data/events.py
Decisions: Y48, Y199. Y200 was not found in the decision log.
Claims:
- with block, opens only its own: src/testerkit/instruments/route_manager.py, RouteManager.for_pin, deactivate
- pins closes at the first call, until the test ends: src/testerkit/instruments/routed_proxy.py, RoutedProxy.__getattr__; src/testerkit/pytest_plugin/__init__.py, routes
- reserved before the test: src/testerkit/pytest_plugin/reservation.py, item_take
- settling: src/testerkit/instruments/route_manager.py, RouteManager.activate
Runs:
- simulated switch that logs each call: the test on the page; the same loop without routes (passed, nothing closed); pins for one and two pins
- two runs at once: one after the other
- kill -9 with a closed route: the next run opened it before its test
- testerkit events --event-type route.closed --json
- a simulated meter whose value depends on the closed channel: the test on the page
Open issues that change this page: none

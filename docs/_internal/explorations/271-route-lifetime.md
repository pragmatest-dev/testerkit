# Issue #271: how long a route stays closed (design, nothing decided)

A *route* is the set of relays that connects an instrument to a pin of the board. **The proposed rule fails in two places:** moving an instrument to another pin automatically, and always sending a refused cleanup call. In trials, each put 24 V on a 3.3 V pin. The rule below repairs both.

## The rule I would record

> A route stays closed, with its instrument and switch channels reserved, until its owner's cleanup has run. The owner is the run's sequence, for all its steps and called sequences; without a sequence, the test with its function-scoped fixtures. A class or wider fixture owns what its own code closes.
> TesterKit opens a route earlier only if its connection is marked *measures only*: when another call needs its place, and when the step ends. Anything else in the way is an error naming both pins, and nothing switches. In a cleanup, the call is still sent if its instrument channel is on no pin; the cleanup is errored either way.
> A sequence reserves all this before its first step, with its `reserve:`. A route it could not know by then is an error.

The mark is new and needs the owner's yes (choice 1); its name is open.

## One case, step by step

Supply on VIN and meter on VOUT, through one switch card.

1. Before setup, the run reserves supply, meter and channels, all or none. If it must wait, nothing is powered yet.
2. Setup closes VIN, then switches the supply on.
3. Each of the two steps closes VOUT and reads. If VOUT is marked, it opens after each step.
4. Cleanup switches the supply off. VIN is still closed, so nothing switches.
5. VIN opens without load, and the reservation ends.

Today VIN opens after setup with the supply on, and closes again under voltage in cleanup (ran).

## The nine points

"Ran": once, with `dev`'s real reservation code and the new lifetime modelled in a `conftest.py`.

1. **Reserve at the start.** The selected steps already say what they take (ran: connections, calls, sweeps, `-k`; read: bare roles, profiles). With first use, two sequences in opposite order hung with a supply on (ran). Too broad: `pins` counts every connection of the site, so my example held an unused oscilloscope. `connections:` on the step narrows it.
2. **No circle between sequences.** For instruments without a route, the existing order check makes the second run wait before it starts (ran). Circles remain with:
   - module and session fixtures: two plain runs of the *built branch* hung, supply on; adding these fixtures to the order check fixed it (ran);
   - a connection looked up but not listed: hung (ran), hence the error in the rule;
   - a script without a time limit (inferred; with `timeout=8` it gave up, ran).

   A prompt only makes others wait for hours (inferred).
3. **Always sending a refused cleanup call is unsafe.** A cleanup that set 24 V for VIN reached the 3.3 V pin that a class fixture held (ran). Never sending skips a harmless switch-off when only a shared relay is in the way (ran). So send only when the instrument channel is on no pin (ran); otherwise that pin's owner switches it off.
4. **Sites do run one after the other.** Two boards with own supplies and one switched meter: 9.0 s today, 14.0 s with the rule, 9.3 s with the meter marked (ran).
5. **Called sequences** belong to the run's sequence. A swept call with its own `reserve:` and cleanup, then a retry, worked (ran).
6. **Module, package and session fixtures** own their routes. In a sequence, a module fixture's supply relay switched under load twice today, never in the model (ran).
7. **Steps that never run:** deselected and `skip:` steps count for nothing. One skipped by `requires` still counts, which costs only waiting (ran).
8. **Stops:** after a step timeout or Ctrl-C, cleanup switched off first and the relays opened last (ran). A sequence time limit isn't built; it should do the same (inferred). After `kill -9`, the waiting run opened the dead run's supply relay under load (ran; choice 3).
9. **Others wait longer and see nothing** (ran). Print the text that cleanup steps already use, "waits for dmm held by pid …, run …" (ran). A lookup by name fails at once with "in use by PID …" (ran), now during the whole sequence.

**A fault in `dev` today:** a plain run waited in mid-run for a meter whose holder was killed. It then closed a second pin onto that meter: two pins joined (ran). It must first open every channel the dead run left in its way.

**Unsafe under any rule:** if no cleanup switches a supply off, its relay opens under load at the end (ran).

## What users must change

- **Meters that move between pins, or that sites share:** mark their connections. Unmarked, a second pin is an error, as today.
- **Breaks: two instruments sharing a relay in two steps of a sequence.** Works today, becomes an error; the mark fixes it (ran).
- **Breaks: one supply for two pins in one sequence.** Switch it off and open the route by hand in between.
- **Breaks: a step that looks up an unlisted connection.** List it under `connections:`.
- **Slower:** runs that took turns step by step now wait for the whole sequence.

## Open choices, by weight

**1. May TesterKit move an instrument to another pin?** Example: `pins["VIN"]` is on at 24 V, then `pins["V3"]` is set to 3.3 V. V3 closes while the supply still gives 24 V (ran).
- A. Any instrument: no fixture change, but it can destroy a board.
- B. Only marked connections: one line each, and a new key that is hard to take back. Forgetting it costs an error or time, never hardware.
- C. None, use `with routes`: no new key, but #271's meter loop stays an error and sites sharing a meter stay slow.

**Recommend B.** The owner's condition rules out A.

**2. What does a sequence reserve at its start?** Example: a middle step takes an electronic load wired without a switch.
- A. Instruments with a route, plus `reserve:`. The run can wait for the load with the board powered, as today.
- B. Everything its steps take. No wait under power, but sites sharing any instrument run one after the other.

**Recommend A.** `reserve:` gives B where wanted, and A can be widened later.

**3. A killed run left relays closed. What does the next run do?**
- A. Open them, as today: runs unattended, can switch under load, and now more relays are left closed.
- B. Stop and name them until someone confirms the supplies are off: safe, needs a way to confirm.

**Recommend B,** as its own issue.

**4. A bare `dmm.read()` when the meter has several pins and an earlier step left one connected.** It reads that pin without a message (ran).
- A. An error naming the pin: may stop a test that relied on it. B. A warning: the value is still saved. C. Nothing.

**Recommend A.** With marked meters it is rare.

*Settled:* no reserving at first use (it hangs); no unconditional sending (owner's condition); say whom a run waits for (Y294).

## The branch

- **Keep:** the call path in `proxy.py` (`set_router`, `testerkit_calls`, `_switched_call`, `_access_is_use`, `wired`, `_named_channels`); `RouteManager.using`, `_hold`, `_let_go`, `_wait_for`, `_making_way`, `never_connected`; `_unconnected_reading`, `bare_connections`, `enter_fixture`, `leave_fixture`.
- **Change:** `_current_owner`, `owner_done`, `_open_routes_after_test` (the sequence is an owner); `_check_may_open`, `_in_way_of`, `closing_by_hand` (the mark decides); `opened_by_hand` (refuse another owner's route); `unconnected_instruments` (this step's calls only). Also, in today's code, `_reserve_sequence`, `_end_sequence_hold`, `_nesting_paths`, `reserve_looked_up`, `_close_route`.
- **Drop:** Y343, Y344, the reworded Y322, and the docs, changelog and skill text built on them. Rewrite the table in `test_route_owners.py`.

The trials ran on mocks, one run per case, with `dev` at a769d096. The projects aren't kept here.


---

# State of the branch

**This branch is unfinished work.** Its docs, changelog, skills and tests describe rules (called Y343 and Y344 in them) that are not decided and that the trials above partly rule out. Its entry in the decision log was taken back.

## Handover: #271, the call closes the route
Branch feat/call-closes-route base a769d096. Built for 0.8.0 after this batch, with another rule for when a route opens.

### Finished (code and tests)
- One proxy path: instruments/proxy.py (set_router, testerkit_calls, _followed, _switched_call, _access_is_use,
  _set_is_use, wired, _named_channels). routed_proxy.py, FixtureManager.route() and its route_manager argument removed.
- Connection of a call, thread safety, callbacks: RouteManager.using / _hold / _let_go / _wait_for / _making_way.
- Error at save: execution/verify.py _unconnected_reading + RouteManager.never_connected.
- Warning at end of test: hooks.py _warn_unconnected_instruments, in_body; RouteManager.unconnected_instruments.
- Bare instrument reserves its sole connection: run_instruments.bare_connections; reservation.class_fixture_take.
- testerkit_calls() around lifecycle.disconnect, mocks patcher, reset_mock_state / set_mock_value.

### Written for rules that are not settled (kept in small functions; change or take out)
- When a route opens: FixtureOwner, enter_fixture / leave_fixture, RouteManager.owner_done (the one place),
  _open_driver_channels; hooks.pytest_fixture_setup, _open_routes_after_test. `routes` is session-scoped.
- Making room: _closed_as, _in_way_of, _check_may_open, closing_by_hand, _joins_message, _in_way_message,
  _close_by_hand (a for_pin block opens only what it, or the same owner's call, closed).
- Tests: tests/test_instruments/test_route_owners.py (table), WIDER run in test_call_closes_route.py.
- THE BRANCH'S DOCS CALL THESE DECIDED: docs/_internal/decisions/instruments.md has Y343 and Y344, Y322 is
  reworded and its "Not built yet: #271" is gone; CHANGELOG, docs/fixtures/routes.md, pytest-fixtures.md and the
  stations skill describe them. Revisit all of it before any merge.

### Not started
- Anything for steps of a sequence, `reserve:`, retries (a supply switched on in one step and used in the next).
- Several-sites test, retry test (no processes allowed). Docs audit. examples/ uses no routes.
- Call cost after the rework (before it: bare 1.15 us, connection 1.41, closed route 3.6-3.8; dev 1.19-1.57).

### Test state
- test_route_owners.py: 166 passed.
- After the rework one run had 3 failures: two old message regexes in test_route_manager.py and one expected count
  in the WIDER run. All three were edited; the final narrowed run (25 files, -n 2) was STOPPED part way (past 50%,
  no failure shown). So the last state is not confirmed as a whole. ruff and pyright on changed files were clean.
- test_call_closes_route.py expects one inner failure and one inner error on purpose.
- The behaviour tests failed on HEAD's src, as they should (checked before the rework).

### Module and session fixture routes
- On the branch they stay closed between tests until the fixture's cleanup. The instrument reservation is kept
  (asserted in the WIDER module test); route channel keys stay in RouteManager._held_keys (read in code only, the
  test's switch is mocked and takes none). Sites that share an instrument still refuse long-lived fixtures.
- A test's channel reservation does not look at route keys: another run starts, then waits at its route up to
  lock_timeout (30 s) and errors. It never changes the held route.
- On dev nothing stays closed between tests: _route_cleanup opens all routes after every test.

### Point 2: driver open_channels / open_all on dev (read in code, not run)
- RouteManager is not told. _active_routes, _channel_owners, held keys and the reservation stay. activate() is then
  a no-op and a RoutedProxy already used (_activated) never closes again: the next reading is of an open input, with
  no error. Another route on the same channels is still refused. Teardown sends a harmless second open.
- Bookkeeping-only fix: dev has no hook from a switch call to RouteManager. Take set_router/current_router,
  testerkit_calls (so TesterKit's own opens don't re-enter), the after-part of _switched_call,
  RouteManager.opened_by_hand and the `opened=` argument of _end_route/_open_route: about 30-40 lines plus tests.
- It does not by itself make an already used RoutedProxy close again (RoutedProxy would have to ask whether its
  route is still active, a small extra change). routes.activate and a newly made proxy would close again.

### Point 3: `routes` teardown calling deactivate_all on dev (read in code, not run)
Harm: a test whose powering fixture is set up before `routes`, so `routes` is torn down first and opens the supply's
route while it is on; the fixture's `off` then runs with the relay open (the proxy does not close it again).

    @pytest.fixture
    def powered(pins):
        vin = pins["VIN"]          # supply behind a route
        vin.instrument.on()
        yield
        vin.instrument.off()

    def test_x(powered, routes): ...

With `def powered(routes)` there is no harm (routes is torn down after it). Fix: delete the two teardown lines of
the `routes` fixture and add that test; autouse _route_cleanup still opens everything, after the test's fixtures.
NOT fixed by it: a CLASS fixture that powers through a route, because _route_cleanup also opens all routes after
every test of the class. That needs the new opening rule.

### Found on the way
- Stuck case: in cleanup, a call that switches a supply off is refused because a hand-closed route is in the way.
- A user's own driver fixture (not an InstrumentProxy) is invisible: the error at save complains wrongly.
- A bare multi-channel call with `channel`, on an instrument with 2+ routes, is not reserved before the test.
- A vendor callback on ANOTHER thread that needs a colliding route waits without limit (option: lock_timeout).
- Common-relay wiring, driver closing channel by channel while TesterKit's route is closed: making room can open a
  channel the test just closed. Not tested.
- Error at save "since last called" variants would wrongly complain for a buffered fetch or a reset made after the
  route opened.

---
name: testerkit-debug
description: Use when a user asks why a run failed, errored, looks wrong, or is missing — triage a run before guessing a cause from the test source.
---

# Triaging a failed run

Work outside-in: find the run, read its steps, read its events, then open
the UI only if you need the visual. Don't guess a cause before you've read
what actually happened.

## 0. Triage sequence

With the `testerkit_*` tools: `testerkit_runs` to find the run, its action `get` to read it, then
`testerkit_history` if a limit failed. Without them:

```bash
testerkit runs --since 1h                 # 1. find it — run_id, UUT serial, station, outcome
testerkit show <run_id>                   # 2. read it — per-step outcomes, first failure
testerkit history <run_id>                # 3. a limit failed: the same reading in the other runs
```

For the ordered timeline (connect, mock, retry, failure) read the events: `testerkit events`
(`--session-id`, `--event-type`, `--instrument-role`, `--since`), MCP `testerkit_events`, or the
operator UI `/events` page. `testerkit show <run_id> -v` adds each step's `step_path` and
parquet file as a location locator; `--env` swaps in the captured
environment snapshot; `-f html|pdf|json|csv` writes a report instead of
printing. For the UI: `/results/<run_id>`, finished or
in progress — same data as `show`, rendered.

## 1. Read the failure signature

| Signature in `testerkit show` | Class | Go to |
|---|---|---|
| a measurement's `[failed]` next to a plausible-looking value | limit fail (`testerkit history`) | §2 |
| a step's outcome is `error` (not `failed`) before any measurement prints | instrument/driver error | §3 |
| the run never appears in `testerkit runs` at all | config validation / collection error | §4 |
| `testerkit show` looks stale, or a new run is missing | stale index | §5 |
| the same step name appears twice with different outcomes | retry | §6 |
| the run hangs with no progress, or `PromptUnavailableError` in CI | operator prompt waiting | §7 |
| a message naming `policy '<name>' (testerkit.yaml:<line>)`, or a step `ERRORED` for `verify(...) has no limit` | phase policy | §8 |

## 2. Limit fail — why, and where did the limit come from?

Start with `testerkit history <run_id>` (MCP `testerkit_history(run_id=...)`, HTTP
`GET /api/runs/{run_id}/history`), before you export or collect runs yourself: it already
holds the same reading from the other runs. It gives the evidence and names no cause;
finding the variable that matters is your job. The plain output ends with every check of
every run side by side. In the object (`--json`, MCP, HTTP), `readings`
has one entry per failed reading, and `table`, `patterns`, `always_together` and
`never_recorded` are inside each entry; `overview` is beside `readings`.

1. **Read `table`** (CSV, oldest first). Look for a variable that goes with the
   bad readings: unit, lot, station, fixture, an instrument, operator, code
   version, time of day, an observed value. Look too for drift, a step at one
   date, two variables only in combination, one unit that is always bad, and a
   fault that comes and goes. `overview` has every check of every run side by
   side: whether the unit, or its whole lot or bench, is off in one check or in
   many, and by how much at each condition. Do not write a query for this.
2. **Decide whether anything stands out.** `patterns` gives each single
   variable's averages and `chance`, how often shuffled readings look as strong.
   It does not see drift, combinations or intermittent faults, so judge those
   from the table: read each station's rows on their own, in order. A bench that drifts
   looks ordinary in its average, because its early readings were good. Among many variables one always looks strongest: being first
   in the list is not evidence. An observed value can be the same measurement
   seen another way (the output voltage, for a dropout): a result, not a cause.
3. **If nothing stands out, say so and stop there**: the readings look like
   ordinary scatter, and give the scatter against the limit. Name no weak
   suspect and offer no test for one; that costs the user a test for nothing.
   A limit inside the ordinary scatter is a finding; say that instead.
4. **If something does, name the fewest variables that explain it.** Add a
   second one only when the readings need it: compare them with the first held
   still. `always_together` lists variables that changed together; name all of
   those. Something may matter that nobody recorded: ask about
   `never_recorded`, repairs, reseating, a changed part or lead, and room
   temperature.
5. **Report it as suspected**, with the readings that show it, and offer the one
   test that would confirm it: change only that variable, on the same units.
   To tell the unit from the bench, that test is the same unit on another station.
   Retest without touching anything before reseating. One good retest does not
   prove what fixed it. Run a test only with the user's approval; never start a
   run or retest on your own.

`testerkit show` prints the value, outcome, limit and the input values it was
taken at, not the limit's origin. The
limit is the first of these that states one: the profile, the sequence
step's `limits:`, the top of the sequence (both with `--sequence`), `limit={...}`
on the call, the `testerkit_limits` marker, the part characteristic of the
measurement's name — see `testerkit-tests` (usage)
and `testerkit-parts` (spec lookup) for the resolution order.

## 3. Instrument / driver error

| Symptom | Cause |
|---|---|
| a role fails to connect (`instruments["dmm"]`, `instrument("dmm")`, or before step 1) | the run stops: a lookup by name errors the step that asked, later steps do not start, and the run message names the role, its address and why (a `ConfigError`); a role every step takes up front stops the run before step 1 |
| `--mock-instruments` set, but `psu`/`dmm` return an empty dict / are missing | no station resolved (no `--station-definition`, no `stations/*.yaml`) — `--mock-instruments` swaps drivers for roles a station already declares; it does not invent roles |
| a mocked call returns `None` instead of raising | a typo'd `mock_config:` key — the mock is built as `Mock(object, **mock_config)`; any attribute not in `mock_config` and not on `object` resolves to a no-op returning `None` |
| `isinstance(dmm, MyDriverClass)` is `False` on a mocked instrument | same cause — the mock is `Mock(object, ...)`, not `Mock(MyDriverClass, ...)`; it doesn't inherit from the real driver |
| `is not the one the role declares` (`IdentityMismatch`) | the instrument at the role's resource reports a different model or serial number than the role's definition `model:` or `serial_number:` — stops the run in every phase |

## 4. Config validation & collection errors

```bash
testerkit validate                 # scans instruments/, assets/, parts/, stations/, fixtures/, sequences/, profiles/, testerkit.yaml
testerkit validate <path> -t <type> --json
```

An invalid `testerkit_retry` or a `testerkit_*` marker stacked twice at the same
scope raises `pytest.UsageError` at collection — the test never runs and
never shows up in `testerkit runs`. A profile key matching no collected test
name emits a `UserWarning` at collection instead — the test still runs,
just without the intended override.

## 5. Stale index

Runs/events/channels are read through background services caching a warm
DuckDB index over the parquet on disk. If `testerkit runs`/`testerkit show` look
out of date after another process wrote data:

```bash
testerkit service status                           # PID, alive/dead, ref count per service
testerkit service stop [events|runs|channels|--all]
testerkit data index list [--store runs|events|channels|files|all]   # every index epoch: fingerprint, schema version, row count
testerkit data index build [--store ...] [--rebuild] [--background]  # --rebuild needs --store; plain build covers all four
testerkit data reindex [--store ...]               # stop the index services (all four unless named), drop index files, rebuild from the durable files
```

Rebuilding an index is never a data-loss risk — it's a cache over durable
parquet.

## 6. Retries

A test marked `@pytest.mark.testerkit_retry(max_retries=N, delay_seconds=S, when="failed"|"errored")`
runs each attempt as its own step row (`step_retry` 0, 1, ... N). The
container/run-level rollup keeps only the final attempt's outcome per test
node id; earlier attempts stay as retest metadata, not separate
contributions to the run outcome. `testerkit show`'s terminal output doesn't
yet label which printed row is a retry attempt — filter `StepsQuery` by
`step_retry > 0` if you need that distinction explicitly.

## 7. Hung / timed-out operator prompt

The test is blocked on an operator `prompt` with no way to resolve it:
`TESTERKIT_USE_AUTO_ANSWERS` unset and nobody answering — it waits on the keyboard
or for an answer offered from the operator UI, `testerkit prompts answer` or
`testerkit_prompts`. A run with no terminal prints one line naming the question
and `testerkit prompts answer <id> ...`, then waits. Under `CI` a prompt with no
`timeout_seconds` stops the whole run (like a timeout) with a message naming
`TESTERKIT_USE_AUTO_ANSWERS` instead. Fix: pass `--use-auto-answers` in CI (every non-confirm prompt
needs an auto answer, else a `ConfigError` names the step), or answer it:
`testerkit prompts list` shows every open question. A run you started with
`testerkit_run` asks through `testerkit_prompts`: list the open questions, relay each
to the user, answer with what they said and `answered_by="agent_relayed"`. A `timeout_seconds` on
the prompt ends the run `TERMINATED` instead of hanging forever — see
`testerkit-interactive`.

## 8. A phase policy stopped or failed the run

Every stop or failure from a phase policy names the policy, the
`testerkit.yaml` line that turned it on (or `built in`), what was found, and
the fix. The start banner lists the policies in force. A run is held to the
policies of the phase it asked for, also under `--rehearse`, which saves it in that
phase with `run_rehearsal: true`, so it does not count. Everything knowable at launch stops the run before anything
connects, with every problem listed (mocks, auto answers, uncommitted files,
steps left out).

| Policy named | What happened | Fix |
|---|---|---|
| `require_uut_serial_number` / `require_fixture_serial_number` | run stopped before step 1: no serial from the unit's driver (or, for a `serialized: true` fixture, the fixture's own driver), `--uut-serial-number` / `--fixture-serial-number`, their `TESTERKIT_*` variables, or a prompt | give the serial; a serial the unit reports must match one given |
| `require_real_hardware` | run stopped before step 1: mock instruments, `mock: true` on a role the run uses, or `mocks:` | run on real instruments, or turn the policy off in a phase made for running without hardware |
| `require_operator_answers` | run stopped before step 1: auto answers are on, or an AI agent chose a value itself (named in the message); at a prompt the agent's own answer is not taken | ask the operator, and pass the value as `relayed` |
| `require_calibration` | session stopped before the first step, or at the step that calls `instrument("<role>")`, listing each real instrument with its reason: no calibration record (a date the instrument reports itself is not one), past due, reported date differs from the record, or no identity | `testerkit asset cal <asset> --due YYYY-MM-DD`, pin `serial_number` on the role, or turn the policy off in the phase |
| `require_characteristics` | a test failed at its end: a measurement names no `characteristic`; a pin alone is not enough (only with a part in use) | give it a limit with `characteristic:`, or mark the test with `testerkit_characteristics` |
| `require_limits` | a step is `ERRORED` (a configuration mistake, not a failed unit; yield still counts the errored run as an attempt that did not pass): `verify('<name>', ...)` found no limit | give it a limit, or `<name>: null` under `limits:` to record it unjudged, or use `measure` |

Without the policy, every calibration finding (no record, no identity, past
due, conflicting date) and a `verify` with no limit are warnings (the value is recorded `DONE`). Policies are yes/no
settings under `phases:` in `testerkit.yaml`; one left out keeps its default. See `testerkit docs show profiles/policies`.

## Best-practice defaults

- **Outside-in** — `testerkit runs` → `testerkit show` → events → UI. Don't open
  the test source first.
- **A missing run is a collection problem, not a data problem** — check
  `testerkit validate` and marker stacking before touching the index.
- **A query waits while an index is built** — after a rebuild or an upgrade a read returns everything or an error (`IndexNotReadyError`, HTTP 503, or an MCP tool error with `files_read` and `files_total`), never a part; try again, it is not data loss
- **Index staleness is never data loss** — `testerkit data reindex` rebuilds
  from parquet.

## Deeper
Read the docs:
```bash
testerkit docs show analysis/diagnosis
testerkit docs show analysis/flaky-tests
testerkit docs show runs/outcomes
```
Sibling skills: `testerkit-data` (reading runs past the single failing one),
`testerkit-analysis` (yield/Ppk across many runs), `testerkit-tests` (limit
resolution order), `testerkit-mocks` (mock setup),
`testerkit-stations` (driver/connection setup), `testerkit-interactive` (guided
prompts during a debug session).

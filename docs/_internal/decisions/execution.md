# Starting, stopping and retrying

**Y229 – Once the first step or fixture starts there is always a run,** however it ends. TesterKit's
own checks and questions come before it. A start stopped there is not a run; it is shown with the
reason. *Why:* the worst fault is to capture no data.

**Y204, Y216 – One launch request for HTTP, the screens and MCP,** with the same field names and every
choice the command line has. A field is named after the column it fills.

**Y283 – An execution has one `mock_instruments` value,** set when its session opens and saved with it.
Everything in the execution reads that value, including the processes it starts; a missing value is an
error, never a new read of the settings. A `connect()` that asks for something different is refused
before anything connects. Outside an execution, `connect()` uses `mock=` if given, otherwise it reads the
settings once, and that becomes the value of the session it opens. *Why (owner):* "One source of truth
for the execution".
**Y284 – An execution has one project folder,** found once at its start: the nearest `testerkit.yaml` at or
above. Settings, definitions, names, the data folder, `connect()` and the processes the run starts all use
it. When the folder it was started in and pytest's root folder belong to different projects, the run stops
and names both. Commands find the project the same way. Without a `testerkit.yaml` nothing changes. *Why:*
a run started in `tests/` ignored the project's limits and mocks and opened the real instruments. *Not
built yet: the setup commands that create files (`init`, `new-test`, `setup`) still use the current folder,
#261.*

**Y238 – A run ends when whatever started it is gone,** and its cleanup runs. It never goes on in the
background. Closing a browser tab changes nothing, because `testerkit serve` started the run.
*Why:* nobody would be there to see an output left on.

**Y252 – A run started with `nohup` goes on when its terminal closes.** Whoever types it asks for
exactly that. *Amends Y238.*

**Y299 – Quitting the debugger with `q` runs the cleanup steps,** as Ctrl-C and **Stop** in VS Code do.
The run is saved as terminated. *Why:* `q` is the usual way to quit Python's debugger, and it was the
one stop that left a supply on.

**Y300 – With `--pdb`, retries are off for that run, and the run says so.** The debugger opens at the
first failure. *Why:* whoever starts the debugger wants to look at the failure, not have it retried.
The run stopped with an error at the first step with a retry, and the cleanup was skipped.

**Y301 – `kill` stops a `connect()` script as Ctrl-C does:** the script is interrupted, its own
`finally:` runs, then the instruments are closed, and it ends with an error code. *Why:* the switch-off
is in the script and needs the connection. Accepted: a script that never switches off leaves the output
on. *Completes Y238.*

**Y238 – Cleanup has no time limit; a person ends a stuck one.** *Why:* a limit would cut off a slow
ramp-down. A cleanup step may have its own `timeout_seconds`.

**Y238 – Four words for how a run ended early:** failed (measured, outside the limit), errored (no
verdict was possible), terminated (stopped, cleanup attempted), aborted (ended without cleanup).

**Y218 (197) – A timeout or Ctrl-C interrupts a test once.** The test's own cleanup then runs to its
end. *Why:* repeating it cut off a long safe-off and left an output on.

**Y254 – A step's time limit does not count while a debugger is attached.**

**Y225 – A run in which pytest itself crashes is saved as errored.** *Why:* what ran so far may all
have passed.

**Y218 (123) – A run's outcome comes from its own record,** never from the exit code of a process.

**Y218 (75) – A session whose steps were all skipped is still recorded as a run.**

**Y218 (131) – A launch of several sites reports the most severe outcome of its sites.**

## Readings

**Y348 – No readings in a fixture** (2026-12-28). `measure` and `verify` while a pytest fixture is set up
or torn down are refused, at every scope. Events, channels and files can still be made there.
*Why:* fixtures aren't tests. Can be allowed later.

## Retries

**Y224 – `retry: when: failed` or `errored`;** both when left out. No exception names. *Why (owner):*
"simplify to on failure and on error. Not the magic names".

**Y221 – VS Code is told a test's final attempt,** not its first.

**Y232 – `xfail` is recorded as pytest records it:** an expected failure is a passed step whose
message says so. The missed reading stays failed. The docs advise against it.

**Y350 – A value marked `skip` is left out of a `vectors` loop (2026-12-28).** A value of a sweep that a test loops
over itself can be marked `skip`, or `skipif` with a true condition: the loop leaves it out and the run lists its
vector as skipped with the reason. Any other mark on such a value is an error before the body starts. *Why:* the same
line means the same in both kinds of test, and the value may be one that must not be set at the bench.

**Y418 – A test can choose to have its own loop over `vectors` handle retries, `on_fail` and `on_error` for
each vector, like pytest's loop (2026-12-31).** It is a choice: a plain `for vector in vectors:` stays in the
test's hands and works as today. How a test asks for it is open. It comes after 0.8.0. *Why:* a sweep behaves
differently depending on who loops: in the test's own loop a retry repeats the whole loop and one error ends
it. *Not built yet: #437.*

See also: `on_fail`, `on_error` and `timeout_seconds` in [sequences](sequences.md); mocks and rehearsals
in [phases](phases.md).

**Y388 – `pytest.fail()` in a test is `failed` (2026-12-30),** for the step and the run, in place of `errored`.
*Why:* whoever writes it means the unit; pytest reports a failed test, too. As `errored`, a damaged board was
missing from the failed units and the yield looked better than it was. TesterKit's own calls, such as for an
instrument that isn't reserved, stay `errored`. Saved runs stay as they are. **It acts like every other failure
and follows `on_fail` (owner):** a sequence carries on by default, as after a false `assert`, where it went
straight to its cleanup steps before. That is breaking. *Decides #127.*

**Y396 – A check the test wrote that does not hold is `failed`, whichever tool checks it (2026-12-30).**
`pytest.raises`, `pytest.RaisesGroup`, `pytest.warns`, `pytest.deprecated_call` and a `unittest` unexpected
success, like `assert`; it follows `on_fail`. `errored` is for an exception nobody asked for, a time-out or a
test used wrong, so pytest's usage complaints and TesterKit's refusals stay. *Why:* the missing refusal is the
verdict; a bad board was missing from the failures; `assertRaises` and `assert` were `failed` already; pytest,
`unittest`, JUnit 5 and Robot Framework count it as a failed check. *Considered:* leave it `errored` because a
sequence then stops, but that stop came only from the spelling. *Owner:* yes, 2026-12-30.

**Y390 – A passing `assert` in a helper file counts (2026-12-30).** *Owner:* "a helper with an assert called by a test
should impact that test". It counts in every Python file in the tests folder: the test is `passed`, not `done`, as
with the `assert` in the test itself. A false one was `failed` already. In a driver it doesn't count: it says
something about the driver, not the unit, and a step that only records would become `passed`. *Considered:* leave it
and explain `verify` or `pytest.register_assert_rewrite` on the Outcomes page. *Decides #158.*

**Y410 – A name that was never set has not changed (2026-12-30).** `context.changed` is `False` for a name that no
swept value, sequence parameter or `configure` set in the test, now or in an earlier vector, and warns;
`context.last` without a default warns about a name that is neither an input nor an output, once a vector has
run to its end. The warning is saved with the run, appears once for a name and line in a test and stops nothing.
*Why:* the first voltage worked and only the later ones were wrong, and nothing said so; a value never set can't
have changed. *Decides #160.*

**Y414 – A measurement needs a name (2026-12-31).** What a function of `TestHarness` returns or yields is saved
by name: a dict or named tuple as one judged measurement for each name, a pair or one number as one, and a list,
tuple or array without names as one output named after the step. The order and the number of the limits never
decide a name or how values are saved. In a step with limits where only values without names came back, a
warning says that nothing was checked. *Why:* values returned in another order were saved under the wrong names
and judged by the wrong limits, without a message. *Decides #434.*

**Y417 – Changing an input after a reading is an error (2026-12-31).** `context.configure` that changes or adds
an input after a reading in the same place stops the test. The place is one vector, or the step outside a loop.
`verify`, `measure` and `observe` are readings; what TesterKit saves by itself from an instrument call is not.
*Why:* the reading was saved with inputs that were not there when it was taken, without a message. No config can
cause it: it is in the test's own code, so whoever writes the test sees it. Starting a new vector instead is
#438, after 0.8.0. *Decides #125.*

**Y446 – What a fixture observes is no reading (2027-01-01).** An `observe` in a fixture, such as noting the
firmware version, leaves the test free to set its inputs. *Why:* the note is taken before the test has set
anything. *Changes Y417.*

**Y441 – `verify` judges, `measure` only records, everywhere (2026-12-31),** in a test, the results client and
`TestHarness`. A limit given to `measure` is an error that names `verify`. *Why:* the same line was `done` in a
test and `failed` in the client, so a bad unit could be saved as `done`. *Decides #446.*

**Y415 – `testerkit init` does not hide pytest's warning about a test that returns a value (2026-12-31).** It
no longer writes the `filterwarnings` line for `PytestReturnNotNoneWarning`. Existing projects keep the line
until they delete it, and the upgrade page says so. *Why:* a returned value is neither saved nor checked, and
the warning says so.

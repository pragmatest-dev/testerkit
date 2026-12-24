# Build design: a run ends when whatever started it is gone (row Y238)

Design and research only. Read against main `4cdfcd39`. Trials ran on Linux (WSL2, Python 3.13) with a throwaway plugin that imitated the mechanism; no product code was changed. macOS and Windows were not tried, and CI runs on Linux only (`.github/workflows/ci.yml`). What is not tried is marked **untested**.

## The rulings this design follows

- **Y238.** Terminal, `serve` or assistant gone: the run does what Ctrl-C does (`TERMINATED`, cleanup runs). Questions in cleanup stay open. No time limit; a person ends a stuck cleanup (`ABORTED`). The reason goes in the run's message.
- **Server plan (docs/48).**
  - 2026-12-18, "stopping a multi-site run waits for cleanup": every site is asked at once, and the wait has no limit.
  - 2026-12-19, "stopping and skipping cleanup are two different actions": `testerkit stop <run>` and `--now`.
  - 2026-12-19, "one Ctrl-C stops the run": a test is interrupted once.
  - 2026-12-19, "a stopped run stays TERMINATED even when its cleanup breaks".
  - 2026-12-21, "a sequence holds the stop until its cleanup has run".
  - 2026-12-21, "the stop tests keep every proof": the count of started processes only goes down.
  - 2026-12-13, E4: a run-stop tool exists, with the hint `idempotent=true`.
- **Decision log.** Y173 (MCP returns what HTTP returns), Y176 (the run message), Y218 (107) (any process may answer a question), Y218 (115), (118) and (123) (run status), Y218 (131) (a launch id covers its sites), Y218 (148) (sites have no keyboard), Y234 (short run ids).

## The mechanism in short

1. **Terminal gone.** The run treats the hang-up signal as a stop. It also checks four times a second that its terminal still exists. Before it goes on, it points its output at nothing, so that printing can't break cleanup.
2. **Starter gone.** The starter holds one end of a pipe and the run holds the other. When the starter ends in any way, the operating system closes the pipe and the run stops itself. No process id, no polling, no time limit. An orchestrator does the same for its sites.
3. **Asked to stop.** Every running session keeps a small locked file on its own machine. A request is a file put beside it. The command, the website and MCP all use this one path.
4. **One entry point.** All three call the same stop as Ctrl-C does today (`StopSignals`), with a reason.

No new event, column or setting. The files in 3 exist while a session runs and are not stored data. They extend `RunRecord` (`pytest_plugin/run_records.py`), which today only runs with a nesting order write. One API value is a question (question 1).

## 1. Terminal gone

### What arrives

| Case | What the run gets | Today | With the mechanism |
|---|---|---|---|
| Linux, run is the terminal's program or was typed at a shell | `SIGHUP` | Gone in 0.3 s, no cleanup, `aborted` (tried) | Full cleanup, `terminated` (tried) |
| Linux, several sites | `SIGHUP` to orchestrator and sites; they share the process group | No cleanup on any site (tried) | Cleanup on every site (tried) |
| Linux, started with `&`, shell left with `exit` | **No signal** | Runs on for good (tried) | Noticed because the terminal no longer exists; full cleanup, one and two sites (tried) |
| `tmux`, detached | Nothing | Runs on | Runs on (tried) |
| `tmux`, session killed | `SIGHUP` | - | Full cleanup (tried) |
| Terminal alive but not read for 8 s (frozen window) | Nothing | Runs on | Runs on to its normal end (tried) |
| Dropped ssh connection | sshd closes the terminal, so as row 1 | - | As row 1. Not tried with a real sshd (none installed) |
| macOS | `SIGHUP`, same rules | - | **Untested** |
| Windows, console closed | `CTRL_CLOSE_EVENT` to every attached process | - | **Untested**, see below |

**Dropped ssh.** The run learns of it only when sshd does. Without keepalive settings on the server that can take minutes to hours. Until then the run goes on, and it waits if it prints more than the terminal holds (19,000 bytes measured here). The docs should name `ClientAliveInterval`, and the website or `tmux` for long runs.

**VS Code** (read in its public source, not tried in an editor):

- **Terminal, window reloaded.** The terminal process lives in a separate process and is reattached. `terminal.integrated.enablePersistentSessions` is on by default. If nobody reattaches, the terminal is shut down after 60 s locally or 3 h on a remote. So a reload does not end the run.
- **Terminal, window frozen.** VS Code stops reading at 100,000 unconfirmed characters. The run then waits when it prints. It does not end.
- **stdio MCP server, window reloaded.** The extension host starts the server with pipes, and a reload restarts the host. Stopping a server means: close its stdin, after 10 s `SIGTERM` to its **whole process tree**, after 10 s more `SIGKILL` to the tree. That a reload takes this path, rather than only dropping the pipes, is **untested**. Both end the server.

### Writes to a dead terminal

A write to a closed terminal gives `EIO`. A write to a dead pipe gives `BrokenPipeError`. `make_output_tolerant` catches only the second, only for pytest's own writer, and only in sequence runs.

Tried with the hang-up signal handled and the output left alone: **cleanup is still lost**. pytest crashes on its next line and the run is `aborted`. So handling the signal alone does not fix issue 122.

The fix that worked: on "gone", every open descriptor that is the old terminal, pipe or socket (same device and inode as descriptors 0 to 2 at the start) is replaced by the null device. That covers pytest, prompts, `print()` under `-s`, and tools started by a test. `make_output_tolerant` stays for the moment before the swap. It must also accept `EIO` and apply to every run.

**A second fault on the same path.** In a multi-site run, the orchestrator's reader thread for a site ends when *its own* output is dead. The orchestrator then takes the run for finished and kills a site after 5 s, in the middle of cleanup. Reproduced twice: one site was killed and its run never got an end. Replacing the output fixed it in one try. `_monitor_site` must also survive a failing callback. `pytest | tee` with several sites probably has the same fault when `tee` ends (not tried).

### Windows

Microsoft gives a process about 5 s after `CTRL_CLOSE_EVENT` and then ends it, whatever its handler does. Python should see the event as `SIGBREAK` (**untested**). A cleanup of more than about 5 s can therefore not finish inside a process attached to the console. See question 5.

Also on Windows, `SiteRunner` calls `proc.terminate()`, which kills a site without cleanup. The pipe from section 2 replaces that call.

## 2. Starter gone

### The pipe

A new small class, `Lifeline` (`execution/lifeline.py`), used by `api/runner.py` (for `serve` and MCP) and by `SiteRunner` (for its sites):

- **Starter.** It makes a pipe, gives the read end to the child as stdin, and keeps the write end. An internal environment variable tells the child what its stdin is and who the starter is. It can write `stop <reason>` or `now <reason>` into the pipe.
- **Child.** When the plugin loads, before pytest's capture starts, it moves the pipe to a private descriptor, puts the null device on stdin and removes the variable. A thread reads the pipe. End of file means the starter is gone.
- **Forks.** A forked child of the starter would keep the write end open, and the run would never notice. Tried: the run went on. So the starter closes its write ends in forked children (`os.register_at_fork`).

Stdin works on all three systems and needs nothing extra passed on Windows. Today a launched run gets the null device there, so nothing is lost.

| Tried | Today | With the pipe |
|---|---|---|
| `serve` killed with `-9`, `SIGTERM` or `SIGINT` (only `serve`) | Run goes on | Full cleanup in all three |
| `serve` killed with `-9`, two sites | - | Full cleanup on both, once the output is replaced |
| MCP server killed with `-9`, or its stdin closed | Run goes on (TOOL-2) | Full cleanup |
| Shell and starter both killed with `-9` | - | Full cleanup, one and two sites |
| Orchestrator killed with `-9` | Sites go on | Sites stop and run cleanup |

**Known limit.** An orchestrator killed with `-9` takes the shared instruments' connections with it. The sites' cleanup steps ran into errors on them (tried), so a shared supply can stay on. The run message names those steps. Nothing inside TesterKit can prevent this. The same goes for a run that is itself killed with `-9`.

**Not chosen.** Checking the parent's process id (polling, and ids are reused); Linux's parent-death signal (Linux only, and tied to a thread); a heartbeat (needs a time limit).

### `serve` waits for its runs

Today, with `serve` as the terminal's own program, Ctrl-C ended the run 0.9 s later, in the middle of cleanup (issue 123, reproduced).

Waiting after the server has stopped is not enough. uvicorn raises `SIGTERM` again on its way out, so code after it never runs (exit by signal 15 in the trial). The website would also be gone while cleanup may be asking a question.

So `serve` takes the stop **before** uvicorn. At startup it wraps the installed handlers for `SIGINT`, `SIGTERM`, `SIGHUP` and, on Windows, `SIGBREAK`:

1. First stop: refuse new launches, send `stop` down every pipe, print which runs it waits for. The website stays up.
2. Further stops: print the same status. They skip nothing.
3. Ctrl-\: send `now` to every run, then stop.
4. When the last run has ended: hand the first signal to uvicorn.

Tried with Ctrl-C and with a closed terminal: cleanup finished and `serve` ended 0.6 to 1 s later. A question in cleanup was answered through the website's API while `serve` was stopping.

`serve --reload` restarts its worker when a source file changes. That worker is the starter, so an edit stops its runs, and the restart waits for them. The command's help should say so.

**As a service.** systemd kills everything that is left after `TimeoutStopSec` (90 s by default). Tried with a limit of 2 s: cleanup was cut off and the run never got an end. With `TimeoutStopSec=infinity` cleanup finished. The docs page gives `TimeoutStopSec=infinity` with `KillMode=mixed`, which signals only `serve` first and so leaves the data services running during cleanup. macOS has `ExitTimeOut`; Windows service wrappers have their own limit (both **untested**). A PC that shuts down can still cut a cleanup off.

### The MCP server does not wait

It must leave at once when its stdin closes. If it waited, VS Code would signal and then kill its whole tree after 10 to 20 s, run included. Once the server is gone, the run no longer belongs to that tree. In the trials the server left within 1 to 2 s and the run finished its cleanup alone.

**For the VS Code extension.** A run started through its own stdio `testerkit mcp serve` ends when the window is reloaded. That is Y238 (1) as ruled. A run that should survive a reload has to be started in a VS Code terminal, or through `POST /api/runs` of a `testerkit serve` that runs outside the extension host, for example in a VS Code terminal.

## 3. `testerkit stop`

### How a request arrives

Every process that runs steps or holds instruments (single run, orchestrator, each site, `connect()` script) keeps a record in `<TesterKit home>/locks/running/`, from the start of its session to its end. It holds a lock on the file beside it. The operating system frees that lock when the process ends, however it ends, so a reused process id can't mislead anyone.

- `RunRecord` gains: the session id, the real run id once there is one, the data folder, who started it, and, after a stop, the reason and what is running now. Today its `run_id` is made up (`start_run` calls `uuid4()`), so "Waiting for the run ..." names a run nobody can find. This fixes that too.
- A request is a file beside the record: stop or now, and who asked. It is written in one move.
- The watching thread from section 1 looks for it four times a second, calls `StopSignals`, and writes the answer into the record.
- An orchestrator passes the request to its sites through their pipes, with the reason. This also gives Windows a stop with cleanup.

Tried: an ordinary stop was taken within 0.05 s and cleanup started. `now` on a cleanup that waited at a question ended the run within 0.2 s, `aborted`.

**Not chosen.**

- *A new event*, like the offered answers of Y218 (107): it needs a new event type, and a stop must also work when the data service is down.
- *A signal to the process id*: no such thing across processes on Windows, and ids are reused.
- *A network port in every run*: more to go wrong for the same result.

### Who may send it, and what they see

- **Command line.** Anyone who can write to the TesterKit home, in practice the same user on the same PC. Another user gets "not found on this PC for this user".
- **Website and HTTP.** Whoever can open the website. It has no login today, and the same people can already start runs and answer questions. By default it listens on this PC only.
- **MCP.** Question 4.

The caller waits up to 5 s for the run's answer. That limit is on the caller, never on the run.

| Situation | Answer |
|---|---|
| Stop received | `Stop received. Cleanup is running: turn_off.` and how to follow or end it. Never "ended". |
| The running step can't be interrupted yet | `Stop received. Waiting for rail_ripple to end; cleanup runs after it.` |
| No answer in 5 s (stuck in vendor code) | Says so, that the request stays, and that outputs may be on. |
| Second ordinary stop | Same answer. Skips nothing. |
| `--now` | `Ended now. The rest of cleanup was skipped; outputs may be on.` |
| Run already ended | Says when, with its outcome and message. Not an error. |
| Process died without an end | Says that the process is gone and cleanup did not run. |
| Run on another machine | Error naming that PC (`machine_id` and `station_hostname` are stored). |
| Unknown or ambiguous id | As Y234. |

Ids are first compared with the live records, so a whole id works while the data service is down. The cloud website can't stop a bench run until the bench daemon exists (docs/48, 2026-12-13).

### HTTP, MCP, website

- **HTTP:** `POST /api/runs/{run_id}/stop` with the body `{"now": false}`. It answers 202 with the run's `RunStatus`. 404 and 422 as elsewhere; 409 for a run on another machine. A JSON body is required, so another web page can't send it from a browser.
- **MCP:** `testerkit_stop`, the same function and the same object (Y173).
- **Website:** **Stop** on the live page and the run page. After a stop it is replaced by **End now**, which asks once and says that outputs may stay on. The page says that it can be closed. Each site has its own buttons if question 3 is answered with A.

### Running or cleaning up

Existing events give this only in part. After a stop they show a step that ended `terminated` and then steps with `step_section: cleanup`. They do not show a stop that comes between two steps or in plain pytest's fixture teardown, and the **reason** arrives only with `run.ended`. `step_section: cleanup` alone also occurs at every normal end.

The live record has both. On the run's own machine, `RunStatus` can say "stopping" and why, without a new event or column. A machine that has only the data (the cloud) can't. Whether this is a new value of `status` is question 1.

## 4. Open sessions

**The command: `testerkit sessions`.** It matches `testerkit runs`, `GET /api/sessions` and the MCP tool `testerkit_sessions`, and it is the list that `testerkit attach` is to show later. `runs` lists runs, so it has no place for a session without one. `testerkit daemon status` is about the data services.

```
SESSION        STARTED   STARTED BY         RUN            SITE   UNIT    STATE
3f9a1c2b-4d5e  09:12:04  terminal           7b20c1d4-91aa  left   SN-101  running: rail_ripple
                                            8c31d2e5-02bb  right  SN-102  waiting for an answer
a1b2c3d4-0f1e  09:15:40  testerkit serve    c4d5e6f7-1a2b         SN-103  cleaning up: the terminal was closed
b7c8d9e0-2f3a  09:16:02  script bringup.py  -                             connected: psu, dmm
d0e1f2a3-3b4c  08:01:19  assistant          e5f6a7b8-4c5d         SN-099  process gone, no cleanup
```

- **Which sessions:** the events index already keeps `open_sessions` (started, not ended). A read method like `open_dialog_events` returns their `session.started` events. Their runs come from `RunsQuery.list_for_session`.
- **Live or dead:** the lock of its record. No record, or a free lock, on this machine means that the process is gone. Until the reaper closes such a session (after 20 minutes by default, 65 for `connect()`) it is listed as "process gone". A session from another machine, by `machine_id`, is listed without this claim.
- **No run yet:** listed with `-` and what it waits for (a serial number, another run's instruments).
- **Who started it:** not in the data today. `client` is meant for this, but a launched run stores `__main__.py` there (seen in every trial, terminal runs included, because they used `python -m pytest`). The live record says it: terminal, `testerkit serve`, assistant, or the script's name. The starter passes it with the pipe. After the session has ended it is not known (TOOL-16 stays open).
- **HTTP and MCP:** `GET /api/sessions?open=true` and `testerkit_sessions(open=true)` return the same list. Without `open` both stay as they are.

## 5. The reason, and the line at the start

**Reason.** `RunEnded.message` and the run row's message already exist (Y176). Today every stopped run in the trials reads `KeyboardInterrupt`. `StopSignals` keeps the first reason, and the two places that write the message (`pytest_keyboard_interrupt`, `_record_interrupt`) use it:

- `stopped with Ctrl-C`
- `stopped: the terminal was closed`
- `stopped: testerkit serve, which started this run, has ended`
- `stopped: the assistant that started this run has gone`
- `stopped from the website`, `stopped with testerkit stop`, `stopped by an assistant`
- `stopped by the system (SIGTERM)`

The existing note about broken cleanup steps follows it. **End now** adds `; ended now from the website, the rest of cleanup was skipped`. Today that text is lost: only the first message is kept, and the trial's run said `KeyboardInterrupt` with outcome `aborted`.

A run that never started keeps no message (Y229). A run killed with `-9` has none either.

**Line at the start**, in the existing pytest header (`pytest_report_header`):

```
testerkit: closing this terminal stops the run; its cleanup still runs
```

Not printed when output is not a terminal, with `-q`, with `--collect-only`, in a site or an xdist worker (the orchestrator prints it once), or in a run started by `serve` or an assistant. There the run page says that the page can be closed. `serve` prints its own line: stopping `serve` stops its runs and waits for their cleanup.

## 6. `kill` on a `connect()` script (issue 125)

Reproduced with `with` and with `start()`/`stop()`: after `kill` the instruments are closed, the script runs on to its end, its own switch-off comes after the connection is gone, and the exit code is 0. A closed terminal ends it at once with no switch-off.

- **A (suggested): the same as Ctrl-C.** The signal raises `SystemExit` in the script. Its `finally:` runs while the instruments are still connected, then they are closed. Tried with `SIGTERM` for both styles and `SIGHUP` for `with`: the switch-off reached a connected instrument, exit codes 143 and 129. Weak point: a script without `finally:` switches nothing off, exactly as with Ctrl-C today.
- **B: close the instruments and leave at once.** Simple, but the script's own switch-off never runs.
- **C: leave it.** The script goes on without instruments.

With A, `signals.py` no longer closes anything in the handler. A script that installed its own handler keeps it. `testerkit stop <session>` reaches the script through the same record; a script has no cleanup steps, so `--now` closes the instruments and ends it.

## Files to change

| File | Change |
|---|---|
| `pytest_plugin/stop_signals.py` | `SIGHUP`/`SIGBREAK`; `stop(reason)` and `end_now(reason)` for callers that are not signals; the watching thread; the output swap |
| `pytest_plugin/pytest_internals.py` | `make_output_tolerant`: also `EIO`; for every run |
| `pytest_plugin/hooks.py` | Reason in the message, header line, record from session start to end |
| `pytest_plugin/sequence_cleanup.py` | Reason instead of "stopped by the operator" |
| `pytest_plugin/run_records.py` | The record for every session, with its real run id; the request file. Moves to `execution/`, because `connect()` and the API need it |
| `pytest_plugin/xdist_workers.py` | A request for one run of a `-n` run goes to its controller and stops them all |
| `execution/lifeline.py` (new) | The pipe, both ends |
| `execution/site_runner.py` | Pipe to each site instead of `terminate()`; reader thread survives dead output |
| `execution/run_scope.py` | The "ended now" part of the message |
| `api/runner.py` | Pipe instead of the null device; `stop_all` for `serve` |
| `cli/serve_cmd.py`, `ui/_asgi.py` | Wait for the runs, also with `--reload` |
| `cli/stop_cmd.py`, `cli/sessions_cmd.py` (new) | The two commands |
| `api/app.py`, `api/models.py`, `api/run_status.py`, `mcp/server.py`, `mcp/tools.py` | Stop, open sessions, status |
| `data/event_store.py` | Read method for open sessions |
| `ui/pages/live.py`, `ui/pages/results/detail.py` | The buttons and the sentence |
| `connect.py`, `signals.py` | Section 6 |
| `docs/` | Stopping a run, service set-up, Windows limit, outcomes, generated reference pages |

## Build steps, safety first

1. **Closed terminal.** Signal, terminal check, output swap, reader-thread fix, reason, header line. Closes issue 122 on Linux and, once tried there, macOS.
2. **Starter gone.** The pipe in the runner and the site runner. Closes TOOL-2 and half of issue 123.
3. **`serve` waits.** Closes the rest of issue 123. Same release as step 2.
4. **`connect()`** once question 2 is answered. Small, and depends on nothing.
5. **Records and requests**, with `testerkit stop` and `--now`. Until this step a stuck cleanup with no terminal can be ended only by `kill -QUIT` on Linux and macOS, so steps 1 to 5 should ship together.
6. **HTTP, MCP and the buttons.** Closes issue 124.
7. **`testerkit sessions`** with its HTTP and MCP forms.
8. **Windows and macOS.** A manual run of the table in section 1 on each, before the docs promise anything there. For Windows, then question 5.

## Tests

The suite may start 138 processes and the number may not rise (`_PROCESS_STARTS`). These need five or six starts, so the same number has to be saved first by joining existing stop tests, without losing a proof.

1. **Closed terminal:** two sites in a pseudo-terminal that is closed. Cleanup asks a question that the test answers from outside. Checks: both cleanups ran, `terminated`, the reason, no killed site. One run proves the signal, the output swap, the reader thread and the open question.
2. **Background job, shell gone:** can run in the same terminal as test 1.
3. **Starter killed with `-9`:** a small starter using the real `TestRunner`, with a forked child that outlives it.
4. **`serve`:** one launch, Ctrl-C, the question in cleanup answered over HTTP while `serve` waits, then `serve` ends.
5. **Stop, then now:** one run, asked first over HTTP in the test's own process, then ended with the command's function. Checks both answers, `aborted` and the joined message.
6. **`connect()`:** one script, `kill`, switch-off reached a connected instrument, exit code.

Without starting anything: the record and its lock, a stale record, a request for an ended, unknown or foreign run, the list of sessions, when the header line is printed, HTTP and MCP answers equal.

## What can go wrong

- **An accidental stop.** Someone closes a terminal and ends a long run. This is the ruling; the header line warns.
- **`nohup` and the terminal check.** `nohup` makes the run ignore the hang-up signal and redirects its output. See question 6.
- **The output swap hits a wrong descriptor.** It compares device and inode, not numbers. A test that opened the same terminal itself is cut off too, which is right.
- **A forked child keeps the pipe or the lock.** Both ends close theirs in forked children. A library that forks in C without Python's hook would escape this.
- **The run hangs in vendor code that blocks all of Python.** Neither the thread nor a handler runs. The caller is told after 5 s.
- **Two TesterKit homes on one PC.** `stop` and `sessions` see only their own.
- **An older TesterKit's run.** It has no record. `stop` says so and points to Ctrl-C.
- **xdist.** It ends its workers 10 s after the controller stops, whatever they do. This limit exists today for Ctrl-C and stays. Sequence runs refuse xdist.
- **`live_url` with two `serve` processes.** There is one `serve.json` per home, so a run's link can point to the other server (seen in the trials). Not part of this work.

## Questions for the owner

1. **Status of a run that is cleaning up after a stop.** A: a new value `stopping` beside `pending`, `running`, `ended`. B: it stays `running` and the message carries the reason. **Suggested: A.** A program can't rely on reading a sentence. It changes the list ruled in Y218 (118).
2. **`kill` on a `connect()` script.** A: like Ctrl-C, its own `finally:` runs first. B: close the instruments and leave. C: no change. **Suggested: A.**
3. **`testerkit stop` with the run id of one site.** A: only that site stops; the launch id stops all, and the answer names the sites that go on. B: always all sites. **Suggested: A.** A stop at one site's question already ends only that site.
4. **What an assistant may do.** Y238 says that a person ends a stuck cleanup. A: it may stop freely, and `now` is a separate tool that the user has to approve each time (approval is set per tool, not per argument). B: one tool with approval for both, which delays an ordinary stop. C: it may stop, never end. **Suggested: A.**
5. **Windows: a closed console leaves about 5 s.** A: accept it; the line at the start says so. B: the run gets a process of its own without the console, and the terminal only shows it. The pipe then stops it with no limit. **Suggested: B for a later release, A until it is tried on Windows.**
6. **`nohup pytest ... &`.** Y238 says that a run never goes on in the background. A: respect `nohup`, because the person asked for exactly that. B: stop anyway. **Suggested: A.**

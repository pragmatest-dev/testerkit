# Coverage: the reader

Lens: what a person needs, from the first hour to years of running a line. Written 2026-12-22 against the plan (topic map in docs-redesign.md), the 22 drafts, the published pages they draw from, and code at 2ee6bd5f.

How to read it: C = COVERED, H = HIDDEN, M = MISSING, T = THIN (a page owns it but the reader still gets stuck), R = REFERENCE ONLY, NOT = do not write. "Product" says whether TesterKit can do the job. Paths are relative to the code checkout. Verified by reading the code unless a line says "run".

The job list at the end was written before the plan was opened.

## 1. New pages to add

Suggested new section, **Deploy and maintain**: "Put TesterKit on station PCs and keep it healthy. Go here when tests leave your desk." It holds pages 2, 3, 4, 5 and 6. The others go in existing sections.

| # | Page | Section | Question it answers | Why it ranks here |
|---|---|---|---|---|
| 1 | Leave the bench safe | Set up the bench | What is still switched on after a failure, a stop or a crash? | A person can touch a live board |
| 2 | Upgrade TesterKit | Deploy and maintain | What changes, and can I still see my old results? | Old runs leave every list after a data-format change |
| 3 | Back up, move and clean up results | Deploy and maintain | How do I not lose years of results, or fill the disk? | Permanent loss |
| 4 | Troubleshooting | Deploy and maintain | I see this message or symptom. What now? | Every reader, on a bad day |
| 5 | Set up a station PC | Deploy and maintain | How do I get from a blank PC to an operator pressing Start, and roll out the next version? | Nothing in the plan crosses from desk to line |
| 6 | Who can reach TesterKit | Deploy and maintain | Who can open the screens, start runs and read results? | No login exists, and the pages can edit limits |
| 7 | When a unit fails | Run and operate | Retest, repair or scrap? What is the unit's final result? | Daily work of operators and quality |
| 8 | Change a limit or a spec | Build tests | How do I change it safely, and which units were judged by the old one? | Yearly at least; audits ask |
| 9 | Check the bench with a known unit | Analyze results | Is it the board or my bench? | Reference units and gauge studies |
| 10 | Install | Get started | What do I need on this PC, Windows and VISA included? | First hour |
| 11 | Run in CI | Build tests | How do I check every change without a bench? | The exit code can mislead |
| 12 | Organise a project | Get started | What goes in which folder, one repo or several, what do I commit? | Everyone, once |

### What each page must contain, and the proof

**1. Leave the bench safe.**
- At the end of a run TesterKit calls the driver's `disconnect()` or `close()` and nothing else (src/testerkit/instruments/lifecycle.py:346). It does not switch outputs off. Only the user's driver, fixture teardown or `cleanup:` step does. No draft says so.
- Table wanted: missed limit, error, prompt cancelled, Ctrl-C, Ctrl-\, killed process, PC power cut, instrument not answering; each with "does cleanup run?". The facts exist, spread over docs/concepts/execution/outcomes.md:218-226, docs/how-to/execution/sequences.md:481-483, multi-uut-testing.md:170-186, and the Stations and Order drafts.
- **On Windows, stopping a multi-site run ends the sites without their cleanup** (multi-uut-testing.md:186). No draft carries this.
- If an instrument does not connect, no step runs and neither does cleanup (Stations draft).
- Say plainly: software is not a safety device. Interlocks and emergency stops must be hardware. No published page contains the words interlock or emergency stop.
- Comparable: pytest's fixtures how-to has a section on safe teardown: one state-changing action per fixture, bundled with its own teardown. The OpenHTF community site's plugs page only says teardown runs "after the test concludes".

**2. Upgrade TesterKit.**
- The product already sends people to this page. Results and `testerkit runs` print "… written by an older TesterKit … not shown. They are still on disk. **See the upgrade notes.**" (src/testerkit/analysis/runs_query.py:177). No upgrade notes exist in docs/ and nothing in the plan would hold them.
- Readers accept only the current data format; no converter ships for old ones (docs/concepts/data/data-stores.md, "No adapters ship for old epochs"). A site that must keep results for years has to know this before upgrading.
- Also: pre-1.0, breaking changes in minor releases (CHANGELOG.md:8), `testerkit schema refresh`, bench and server upgraded together, pin the version, try it on one station with `testerkit validate` and a mock run, how to go back.
- Comparable: Django has an "Upgrading Django to a newer version" how-to and a deprecation timeline; pytest has a compatibility policy; OpenTAP lists release notes per version in its navigation.

**3. Back up, move and clean up results.**
- Product: `testerkit data import` merges another data folder and is meant for a new PC (src/testerkit/cli/data_cmd.py, data_import). `data prune` deletes; nothing is deleted automatically. There is no backup command.
- Today the prune advice sits inside "Managing sessions" and `data import` is only in the CLI reference and a tutorial aside. The planned "Interactive sessions" page, "How do I use the bench from Python?", is the wrong home.
- Must answer: which folder to copy, whether it may be copied while runs are in progress, how much disk a year takes, merging several benches, a shared network folder. Those answers are not in any page and need testing first. Instrument locks work on one machine only (src/testerkit/instruments/locks.py:7).
- Results saved with the Python client are never uploaded by `testerkit forward` (src/testerkit/data/retention.py:100), so a LabVIEW or TestStand bench must copy files.
- A full disk: I found no handling of it in the data writers (searched for ENOSPC, disk_usage). Behaviour unknown; test before writing.

**4. Troubleshooting.** One page, by symptom, each answer three lines and a link. First entries, all from things I or earlier reviews met:
- "No instruments found" when the real cause is that no VISA library is installed (see product findings).
- fixture 'dmm' not found; module 'drivers' not found; driver could not be loaded.
- Run not in the list; run says RUNNING; run says aborted.
- Asked for production, saved as development (will change with `run_flags`).
- pytest says PASSED, TesterKit says errored.
- Instrument in use by another run.
- Port 8000 taken; operator screen does not open.
- Works with mocks, fails on the bench. Passes on bench 1, fails on bench 2.
- What to send with a bug report: version, run id, `testerkit show <run> --env`, `testerkit daemon status`.
Two published tutorial pages have Troubleshooting tables (01-first-test.md:98, 07-real-instruments.md:278); the plan drops both. Comparable: the OpenHTF community site's FAQ is a list of symptoms ("Why a test fails when every measurement is within limits", "Why the Operator UI is blank").

**5. Set up a station PC.**
- Steps: Python, VISA and vendor drivers, get the project from git, pinned versions, station file with `hostname`, `station check`, start `testerkit serve` at boot, open the browser full screen, a first unit. Then: release a new version by git tag, roll back, all stations on the same commit.
- Product: there is no deploy, autostart or kiosk command (searched src for systemd, kiosk, autostart). It works with the operating system's own tools. Say so.
- The CI runs on Linux only (.github/workflows, `os: [ubuntu-latest]`), while most station PCs run Windows. State what is tested.
- The commit is saved on every run, which is how you prove which version ran (src/testerkit/execution/_git.py).
- Offline: runs stay on the bench. The operator UI's own pages work offline; only diagrams in the docs viewer need the internet (src/testerkit/ui/pages/docs/page.py:219).
- Comparable: the OpenHTF community site's production guide covers per-station files by hostname, a systemd unit, a Windows Task Scheduler job, kiosk, updates and rollback. TofuPilot has Deployments, Kiosk UI and Upload queue pages. NI has a deployment best-practice paper that weighs installers against a network drive, and warns that an outage of the drive can stop the line.

**6. Who can reach TesterKit.**
- No login, users or roles. The one line about it is in the API reference (docs/reference/runtime/api.md:264).
- `testerkit serve` listens on this PC only by default. With `--host 0.0.0.0`, anyone on the network can start a run on real hardware (POST /api/runs) and change limits and stations (POST /api/save/…) (src/testerkit/api/app.py:712, 1417).
- `testerkit grafana serve` listens on every network interface **by default** (src/testerkit/grafana/cli.py:51); docs/integration/data/grafana.md:135 says it suits only a trusted LAN.
- The operator name is typed, not proven, else it is the PC's login name. Not an electronic signature.
- Data stays on the PC unless you run `testerkit forward`. Secrets in recorded settings are redacted (docs/concepts/data/sessions.md:55).

**7. When a unit fails.**
- Flow: read the failed reading, tell failed from errored, retest with the same serial number, look at the UUT History tab, record the repair, test again.
- Product: no repair record, no disposition, no check that the previous stage passed, no limit on retests. A repair can be recorded with an operator prompt or a required input. Say so honestly.
- Must state which result stands: the last run, per serial, part, phase and sequence.
- Comparable: TofuPilot's repair and rework guide: same serial number, short fixed list of repair codes, a repair-cycle count, a rework limit.

**8. Change a limit or a spec.**
- Where to change it, `validate`, commit, prove the new limit was used, tell the operators. Each reading keeps the limits it was judged by, so old runs do not change.
- Which units were tested to the old limit: the limit set is part of a measurement's cells on the Measurements page and in the export.
- Product cannot re-judge old readings against a new limit. Export and compute it. Do not call the result a TesterKit verdict.
- Part revisions: `revision:` and `--uut-revision` (docs/concepts/configuration/parts.md:296).

**9. Check the bench with a known unit.**
- A reference unit each shift, and a gauge study (several units, repeated, across stations).
- Product: nothing built for either (searched src and docs). An open owner question under `run_flags`.
- Works today: a phase can have any name (docs/reference/configuration.md:69), so `--test-phase reference` keeps these runs apart when you filter Metrics by production. With no phase picked, Metrics counts them, so say that. The spread comes from an export and a short script.
- **Rewrite when `run_flags` is built.** Until the owner decides golden units, draft only the outline.
- Comparable: TofuPilot leaves Reference Samples out of yield by default.

**10. Install.** Quickstart gives one sentence: Python 3.11, `python -m venv .venv`, "then activate it". Missing: Windows activation, uv, choosing an editor, a VISA library, extras ([pdf], [ni], [lxi]), a proxy or no internet, "command not found". Comparable: PyVISA has pages for choosing and installing a VISA library; Playwright lists exact supported systems and how to update; OpenTAP has a part for each system.

**11. Run in CI.** Mocks, prompts, `CI` ending a prompt at once, `testerkit validate` as a first job, keeping results, a bench as a CI runner. Must warn that plain pytest exits 0 when a reading was empty (issues 28 and 38). Published text: one line in concepts/overview/pytest.md:26. Comparable: Playwright and OpenTAP each have a CI page, pytest an exit-code page.

**12. Organise a project.** Folder table, one project per product or many parts in one, sharing drivers as a package, what git ignores (`data/`, `reports/`, and `exports/`, issue 32), why uncommitted files matter, editor completion that `init` sets up. "Choose your starting point" is only about init tiers. It could hold this if renamed; one page is enough for both.

## 2. THIN: pages that exist and still leave the reader stuck, by harm

| # | Page | Where the reader is stuck | Who does it better |
|---|---|---|---|
| 1 | Learn 7 and Sequences | Learn 3 switched the supply off after every test. Learn 7 moves that to one cleanup step at the end, and does not say the supply now stays on between steps, after a failed one and while a prompt waits. Nor does it name a killed process or a Windows multi-site stop, where cleanup does not run. Order (draft) covers a stuck cleanup but not this. Sequences says "after a failure, an error or Ctrl-C", which reads as "always" | pytest, "How to use fixtures", safe teardown |
| 2 | Launch a test, Watch a run live (published launch.md, live.md) | "How do I stop it?" There is no Stop button on the live page and no stop in the API; only cancelling a prompt, or Ctrl-C in a terminal the operator does not have. Neither page says so. Also: no word on testing the next unit. After a run the operator goes back to the form and retypes | TofuPilot's kiosk and unit pages: "Run again", barcode entry, what the screen shows when the station stops |
| 3 | Yield and metrics (published metrics.md); Learn 9 | "Can I report this number?" First-pass yield is each serial's first run **inside the dates and filters you picked** (measurements_query.py, first_runs over runs_filtered). A board that failed last week and passed today counts as a first pass if you look at today. An errored first run counts against it; the page never says so. Learn 9 and Retries give the simple definition. DPPM is given as "Defective parts per million" but counts failed and errored **runs**. DPMO has no formula | TofuPilot analytics: states what aborted, errored and reference units do, and that a retest on another day is never a first pass |
| 4 | Results from LabVIEW, TestStand and scripts (results-api.md, client.md) | Runs saved this way are never uploaded by `testerkit forward`; that fact is only in the prune advice. A finished run may not be listed until the service restarts (issue 4). If the calling program dies before `finish()`, what is kept? How do I send a waveform, text or an earlier date? The TestStand recipe starts at a JSON text the reader must build; nothing shows how to get it from TestStand. `measure` takes numbers only | TofuPilot's migration page: run both side by side, move one layer or one procedure at a time |
| 5 | Stations; Instrument drivers; Find and address instruments | First real instrument. Stations lists addresses and never says a VISA library is needed. Nothing on a wrong address, a timeout or what the failure looks like. "station setup" is one paragraph with no sample session. Custom drivers sends Python beginners through base classes, although Learn 3 says any class works | PyVISA: choosing a backend, `pyvisa-info`, matching 32 and 64 bit |
| 6 | Describe the part (Learn 6) and Limits from a part spec | "My datasheet says 100 mA max", or "min 3.20, typ 3.30, max 3.45". Learn shows only a value plus or minus a percentage. A part can state only an equal window around a value; an uneven min and max has no form in the part file (src/testerkit/execution/limits.py, _calculate_bounds; SpecBand in models/capability.py). A value with no accuracy means "must equal". The tolerance is called `accuracy: pct_reading`, instrument words the reader must guess at | Nobody compared; it is the first thing an engineer copies from a datasheet |
| 7 | Traceability (traceability.md) | It is a list of stored fields. The auditor asks "show me everything for this serial number", "prove this meter was in calibration", "which units did this bad meter test?". The first takes the results page. The last has no answer: Metrics > Assets lists role and address, not serial number, and shows no units | TofuPilot's unit history and device-history guides (seen in search results; not opened) |
| 8 | AI agents (ai-integration.md, mcp-integration.md) | "Can it switch on my hardware?" The page lists "Run the test" as something AI integration does not do, yet `testerkit_run` starts runs, on real instruments too. The only guard is that an agent cannot auto-confirm on real hardware (src/testerkit/execution/agent_launch.py). The page also says nothing about results going to the AI vendor through the assistant. The how-to gives several screens to cell queries before one useful prompt | Nobody opened does this well; it is our chance |
| 9 | Coming from TestStand, OpenHTF or OpenTAP | A list of words is not a migration. Needed: what has no equal here (previous-stage check, user levels, deployment tool, a stop button), what to move first, how to run both and compare. Published text mentions an "OpenHTF bridge"; there is none in src. LabVIEW is missing from the title, as is a pile of scripts and spreadsheets | TofuPilot, Incremental Migration |
| 10 | Stations | "Second bench, same tests" is answered with `hostname`. Left open: a meter whose driver has other method names. The page says a swapped model changes "this file and no tests", true only if the new driver has the same methods | None |
| 11 | Quickstart | `UUT001` appears and is not explained; "global storage" is offered and not said where. Sends readers to raw files | Playwright: install, run, what you should see, update |
| 12 | Limits (417 published lines) | Everything is there and nothing is first. A reader who wants "less than 50 mA" meets characteristics, bands and callables before the one-sided form at line 289. Splitting it in three, as planned, fixes it if page 1 has only low, high, one-sided and units | None |
| 13 | Compare two runs; Find flaky tests | Both need a Python script. Fine for engineers. An operator or quality reader needs the screen route finished first; Compare does this, Find flaky does not | None |
| 14 | Export results | No template guide. A project template at reports/templates/<name>.html works (src/testerkit/reports/core.py:401) and is documented nowhere; the page says only "switch with -t". Observed values, skip reasons and instruments are missing from the report (issues 43, 53, 58), so a customer certificate would lack the meter. The page must say so | NI lists report customisation as its own article |

Drafts I followed and would not call thin: Learn 1, 2, 4 and 5, Outcomes, Order, Retries, Sweeps, Record a value, Profiles, Mock instruments, Operator prompts, Serial numbers and calibration.

## 3. HIDDEN: a planned page should own it; add it to the "Answers" line

| Job | Page | Add |
|---|---|---|
| Licence, price, is there a cloud, does data leave the building, alpha status, systems tested, help | What TesterKit is | Apache 2.0 (README), "3 - Alpha" (pyproject.toml:26). Cloud: "after it is built" |
| Compared with TestStand, OpenHTF, plain pytest | What TesterKit is | Short table, including when not to use it |
| Barcode, serial number formats, badge, lot, own fields | Production runs | `required_inputs`; own fields are in session inputs only; no format check on a serial number |
| Previous stage passed? | Production runs | Not supported; say so |
| Two programs want one bench | Shared instruments and switching | Locks cover one PC |
| Long tests, chamber, overnight | Live streams | Also what survives a crash |
| From characterization data to production limits | Explore measurements | Spread and Ppk; the page is Ppk, not Cpk |
| Talk to the board: serial, CAN, SSH, flash firmware | Instrument drivers | Same pattern as any driver; the part file also takes a `driver:` |
| Vendor DLL | Instrument drivers | One example |
| Measurement uncertainty | Limits from a part spec | Guard band is a percentage; no uncertainty budget. Issue 3 is open |
| Bring-up from a notebook | Interactive sessions | Rename to "Use the bench from Python"; "session" means nothing yet to this reader |
| Time zones, wrong clock | Where your data goes | |
| Crash or power cut: what survives | Where your data goes | Issues 42 and 60 |
| Delete or correct a run, wrong serial number | Where your data goes, linked from Traceability | No delete or edit of one run. Prune is by age only |
| Send each result to MES or ERP | Logs and external storage (rename "Send results to other systems") | No webhook. Poll the API or run a script after pytest |
| Alerts when yield drops | Yield and metrics | Not built in; Grafana can |
| Excel, pandas, BI | Export results | |
| Learn enough Python and pytest | Write a test | Links out |
| Test drivers and tests | Mock instruments | |
| Reduce test time | Yield and metrics (Time loss) and Sweeps | |
| Stage sequences: board, final, debug | Sequences | |
| Print and send to a customer | Export results | |
| Requirements coverage | Capabilities and matching | `bands_covered`; not a requirements tool |

## 4. Full job table

| Job | Verdict | Where | Product |
|---|---|---|---|
| E1 what is it | C | What TesterKit is | yes |
| E2 compared with others | H | What TesterKit is | n/a |
| E3 licence, cost, cloud, data | H | What TesterKit is | local; cloud after it is built |
| E4 systems and PC size | H | What TesterKit is; Install | Python 3.11 to 3.14; CI on Linux only |
| E5 maturity, help | H | What TesterKit is | alpha |
| E6 try without hardware | C | Quickstart | yes |
| I1 install on Windows with VISA | M | Install | user installs VISA |
| I2 proxy or no internet | M | Install | ordinary pip; not tested |
| I3 new to Python | H | Install, Write a test | links out |
| I4 first test and limit | C | Quickstart, Learn 1-2 | yes |
| I5 existing pytest project | C | Add it to an existing pytest project | yes |
| I6 where data went, clear trial runs | H | Where your data goes | by age only |
| T1 project layout | M | Organise a project | yes |
| T2 commit and ignore | M | Organise a project | issue 32 |
| T3 share drivers | M | Organise a project | ordinary Python package |
| T4 editor help for YAML | H | Organise a project | yes, set up by init |
| T5 test without hardware | C | Mock instruments | yes |
| T6 CI | M | Run in CI | yes, with the exit-code trap |
| T7 which code made a result | H | Traceability | commit saved |
| D1 new station PC | M | Set up a station PC | by hand |
| D2 same tests, several stations | T | Stations | yes |
| D3 roll out, roll back | M | Set up a station PC | git only |
| D4 start at boot, kiosk | M | Set up a station PC | no command |
| D5 pin versions | M | Set up a station PC | lock file |
| D6 open from another PC | M | Who can reach TesterKit | yes, no login |
| D7 upgrade | M | Upgrade TesterKit | old formats not read |
| D8 self check | H | Set up a station PC; Stations | `station check`, `fixture check` |
| S1 power down | M, T | Leave the bench safe | user's cleanup only |
| S2 emergency stop, interlock | M | Leave the bench safe | no |
| S3 hang, disconnect | C | Order, dependencies and stopping | `timeout_seconds` |
| S4 two programs, one instrument | H | Shared instruments and switching | one PC |
| S5 switches, wiring | C | Shared instruments; Fixtures and wiring | yes |
| S6 several units | C | Test several units at once | yes |
| S7 talk to the board | H | Instrument drivers | user's code |
| S8 drivers, DLL | T | Instrument drivers | user's code |
| S9 calibration | C | Serial numbers and calibration | yes |
| B1 first board from a notebook | H | Interactive sessions | `connect()` |
| B2 sweep, plot, compare units | C | Sweeps, Explore measurements | yes |
| B3 long tests | H | Live streams | yes |
| B4 waveforms, images | C | Waveforms, Files and images | yes |
| B5 characterization to limits | H | Explore measurements | by eye |
| B6 datasheet table | NOT | | export |
| P1 start a run | C | Launch a test | yes |
| P2 what failed, what next | M | When a unit fails | yes |
| P3 serial format, previous stage | H | Production runs | no |
| P4 stop, continue, retry | C | Order; Retries | yes |
| P5 yield, Pareto | T | Yield and metrics | yes |
| P6 stages | H | Sequences | yes |
| P7 shorten test time | H | Yield and metrics | partly |
| P8 lots, operator, own fields | H | Production runs | yes |
| P9 certificate | T | Export results | HTML, PDF; gaps in issues 43, 53, 58 |
| P10 MES, ERP, database | H | Logs and external storage | script |
| P11 alerts | H | Yield and metrics | no |
| P12 watch the line | C | Watch a run live | yes, no stop |
| Q1 reference unit | M | Check the bench with a known unit | not built |
| Q2 gauge study | M | Check the bench with a known unit | not built |
| Q3 uncertainty | H | Limits from a part spec | percentage only |
| Q4 spec changed | M | Change a limit or a spec | limits saved per reading |
| Q5 re-judge | M | Change a limit or a spec | no; say so |
| Q6 audit one serial | T | Traceability | yes |
| Q7 units tested with a bad meter | T | Traceability | saved, no query or screen |
| Q8 rework, final result | M | When a unit fails | no repair record |
| Q9 change or delete a result | H | Where your data goes | no |
| Q10 signatures, regulated work | H | Who can reach TesterKit | no; one honest sentence |
| Q11 requirement coverage | H | Capabilities and matching | partly |
| Q12 validate before release | H | Set up a station PC | mock run and validate |
| O1 size, disk, retention | M | Back up, move and clean up | `data prune` |
| O2 back up | M | Back up, move and clean up | copy files; untested |
| O3 new PC, merge | M | Back up, move and clean up | `data import` |
| O4 offline | M | Set up a station PC | local first |
| O5 network folder | M | Back up, move and clean up | unknown |
| O6 access | M | Who can reach TesterKit | none |
| O7 pandas, Excel, BI | H | Export results | yes |
| O8 import old results | H | Results from LabVIEW, TestStand and scripts | client; no past dates in `start_run` as documented |
| O9 crash, disk full | H | Where your data goes | crash yes; disk full unknown |
| O10 clock | H | Where your data goes | yes |
| O11 uninstall | NOT | | one line in Install |
| M1 TestStand | T | Coming from | partly |
| M2 LabVIEW | T | Results from LabVIEW… | results only |
| M3 OpenHTF | T | Coming from | no adapter |
| M4 scripts, spreadsheets | H | Coming from | yes |
| M5 run both | M (section, not a page) | Coming from | yes |
| X1-X7 troubleshooting | M | Troubleshooting | yes |
| A1 connect | C | AI agents | yes |
| A2 what it can touch | T | AI agents | can start real runs |
| A3 prompts and checking | C | Ask an agent about results; From datasheet to tests | yes |
| A4 data to the vendor | T | AI agents | depends on the assistant |
| A5 docs for agents | R | Skills; `testerkit docs show` | yes |
| N1 own page, own report | C, T | Build your own operator page; Export results | yes |
| N2 C# and other languages | H | Results from LabVIEW… | Python only, no HTTP upload |
| N3 own runner | C | Your own test runner | yes |

## 5. What I would not write

- **Electronic signatures, 21 CFR Part 11, ISO 17025 pages.** The product claims none of it. One sentence on the access page.
- **Generic lessons:** statistics, how to pick a VISA address, Python, git. Link out.
- **A page per product compared.** One table; it ages badly.
- **A gauge-study tutorial with a calculator.** Wait for the owner's decision on flags.
- **FAQ.** Answers belong on their topic page; Troubleshooting covers symptoms.
- **Uninstall, datasheet table, tuning the uploader.** A line, nothing, and the CLI reference.
- **Cloud pages.** After it is built.
- **Flight streaming, schema versions, benchmarks as topics.** Reference is enough.

## 6. Product findings, not in the issue list (1 to 68)

1. **`testerkit discover` says "No instruments found" when no VISA library is installed.** The error is caught and written to the debug log (src/testerkit/instruments/discovery/visa.py). `pyvisa-py` is not a dependency. Run: `discover_visa()` returned [] with "Could not locate a VISA implementation" visible only at debug level. A new user on a clean PC will hunt for a cable fault.
2. **"See the upgrade notes" points at nothing** (src/testerkit/analysis/runs_query.py:177).
3. **No way to stop a run from the operator UI or the API.** Read in the code: the UI's only launch control is Start; POST routes are launch, try again, save, new, answer and metric queries.
4. **First-pass yield depends on the date filter.** A retest counts as a first pass when the first failure is outside the window. Read in the query, not run.
5. **`testerkit grafana serve` listens on all interfaces by default,** while `serve` listens on this PC only. Read, not run.
6. **`serve --host 0.0.0.0` gives the network unprotected run and save routes,** with no warning at start. Read, not run.
7. **A part cannot state an uneven min and max.** Read, not run. May be intended; I did not look for a ruling.
8. **Metrics > Assets has no serial number,** so a bad meter cannot be traced to its units on screen.
9. **Published text to correct:** "OpenHTF bridge" (logging.md:9, integration/index.md:10) does not exist; ai-integration.md lists running tests as something AI does not do.

## 7. Sources opened

- TofuPilot docs: home, run analytics, offline upload, kiosk UI, unit under test, deployments, incremental migration, security; guide on repair and rework; guides index.
- OpenHTF: github.com/google/openhtf README; openhtf.com (published by TofuPilot): home, plugs, FAQ, production deployment, OpenHTF vs pytest.
- TestStand: ni.com deployment best practices and the architecture series index. Two pages under ni.com/docs returned only site navigation, so nothing here rests on them.
- pytest: contents, exit codes, CI, fixtures, compatibility policy.
- OpenTAP: home, FAQ, Known Issues, Editors, CLI usage.
- PyVISA: home, configuring the backend, NI-VISA installation. Playwright: intro. Django: home, upgrading.
- Pages were read through a summarising fetch tool, so check wording before quoting.
- Not covered by any of these: gauge studies.

## 8. Jobs, as written before opening the plan

```text
EVALUATING
E1 Engineer/lead: what is it, what does it replace, what does it not do
E2 Lead: how does it compare with TestStand, OpenHTF, plain pytest, OpenTAP, TofuPilot
E3 Lead/IT: licence, cost, is there a cloud, does my data leave the building
E4 Lead: which operating systems, Python versions, hardware does it run on; PC size
E5 Lead: how mature is it, what may change, where do I get help or report a bug
E6 Lead: can I try it without hardware
FIRST HOUR
I1 Install on Windows with instrument drivers (VISA, USB rights, NI/Keysight)
I2 Install behind a proxy or without internet
I3 I am new to Python: venv, uv/pip, editor, enough pytest to start
I4 First test, first measurement, first limit, see the result
I5 Start in an existing pytest project
I6 Where did my data go; how do I delete my trial runs
PROJECT AND TEAM
T1 Lay out a project; how many projects/repos for many products
T2 What to commit, what to ignore; review config changes
T3 Share drivers and tests between projects
T4 Editor help for YAML (schema, completion)
T5 Test the tests and drivers without hardware
T6 Run in CI (no hardware) and with hardware in the loop
T7 Know which code version made a result
DEPLOY
D1 Set up a new station PC from nothing
D2 Same project on several stations with different instruments/addresses
D3 Roll out a new test version to all stations; roll back
D4 Start the operator screen at boot; keep it running; kiosk
D5 Pin versions so every station is the same
D6 Reach the operator screen from another PC; ports, firewall
D7 Upgrade TesterKit; does old data still read; what changed (release notes)
D8 Station passes a self check before production
SAFETY AND HARDWARE
S1 Power down safely when a test fails, is stopped or crashes
S2 Emergency stop, interlocks, high voltage: what software must not be trusted with
S3 Instrument hangs or disconnects mid run; timeouts
S4 Two programs want one instrument
S5 Switch matrix, relays, fixtures, wiring to pins
S6 Test several units at once (panel, multi-site)
S7 Flash firmware, talk to the board over serial/CAN/I2C/SSH/JTAG
S8 Write a driver; wrap a vendor DLL
S9 Calibration due dates; block expired instruments
BRING-UP AND CHARACTERIZATION
B1 First board on the bench: poke from a notebook or script and keep the data
B2 Sweep conditions, plot, compare units
B3 Long tests: thermal chamber, soak, burn-in, overnight
B4 Waveforms, images, files with a run
B5 Move from characterization to production limits
B6 Datasheet table from characterization data
PRODUCTION
P1 Operator starts a run: serial scan, choose a sequence, prompts
P2 Operator sees what failed and what to do next
P3 Serial number formats, check that the previous stage passed (routing)
P4 Fail stops / continue on fail; retry policy
P5 Yield, failure Pareto, Cpk, cycle time
P6 Sequences for stages: board, final, sample, debug
P7 Reduce test time
P8 Lots, work orders, operator names, custom fields on a run
P9 Report or certificate per unit for the customer
P10 Send results to MES, ERP, database, Slack
P11 Alert when yield drops
P12 Monitor a running line live
QUALITY
Q1 Reference (golden) unit daily check
Q2 Gauge study (repeatability and reproducibility)
Q3 Measurement uncertainty and guard bands
Q4 Specification changed: update limits, know which units were tested to which limits
Q5 Re-judge old data against new limits
Q6 Audit: find everything about one serial number; prove which limits, instrument, calibration, code
Q7 Trace: which units were tested with a bad instrument
Q8 Failed board, debug, rework, retest; final result of a unit; first-pass yield
Q9 Can results be changed or deleted; correct a wrong serial number
Q10 Who changed what; approval; electronic signatures; regulated industries
Q11 Test coverage: which requirement has a test
Q12 Validate the test software before release
DATA AND OPERATIONS
O1 Where data is; how large it grows; free disk space, retention
O2 Back up and restore
O3 Move data to a new PC; merge data of several stations
O4 Offline station; send later
O5 Shared folder/network drive: allowed?
O6 Access control: logins, operator versus engineer, network exposure, secrets
O7 Read data from pandas, Excel, BI tools
O8 Import old results
O9 PC crash, power cut, disk full mid run: what survives
O10 Clock wrong, time zones
O11 Uninstall
MIGRATE
M1 From TestStand: concept map, order, what has no equal
M2 From LabVIEW: keep VIs, call them, or only send results
M3 From OpenHTF: adapter and port
M4 From plain pytest / unittest scripts / spreadsheets
M5 Run old and new side by side and compare
TROUBLESHOOT
X1 By symptom: error text to cause to fix
X2 Instrument not found
X3 Run missing from list, or stuck running
X4 Measurement has no limit, or test passes though it should not
X5 Screen does not open, port in use
X6 Mocks work, hardware fails; results differ between stations
X7 Logs: where, how to turn on; what to send in a bug report
AI
A1 Connect an assistant; which ones
A2 What it can do, what it can touch: can it switch on my hardware
A3 Good prompts and workflow; check its work
A4 Does data go to the AI vendor
A5 Documentation in a form an agent can read
EXTEND
N1 Custom operator page, own report template
N2 Write to TesterKit from C#, or another language
N3 Use as a library from own runner; events, hooks
```

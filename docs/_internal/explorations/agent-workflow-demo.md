# Agent-driven test workflow — demo design and execution diary

Status: shaping (started 2026-12-21). Demo target: about 2027-01-04.

This file is the design contract and progress log for the agent-driven workflow demo. Decisions
are added only after the owner adopts them; open questions stay marked OPEN.

## Goal

Show what TesterKit does better than other hardware test tools, and how it is built to work with
AI agents, in one demo that starts from nothing: a part with no tests written and no config
created. The agent builds, runs, prompts, analyzes and helps debug.

Audience (owner, 2026-12-21): "show Test Engineers what might be possible if only they could escape the
closed ecosystems like NI", with interactive widgets as "an example of generative UI as applied to
hardware test".

## Decisions

| # | Date | Decision |
|---|---|---|
| A1 | 2026-12-21 | **Scope.** Start hardware test from scratch, from a part with "literally no tests written or config created"; the agent executes, prompts the operator, analyzes the results and helps the user debug. End to end. |
| A2 | 2026-12-21 | **Bench.** A real part's public datasheet, with mock instruments. |
| A3 | 2026-12-21 | **Staged.** The demo follows seven stages: (1) start from the part (datasheet to part spec), (2) set up the bench (station, instruments, mocks), (3) write the tests (limits from the spec), (4) run them, (5) prompt the operator, (6) analyze, (7) debug. |
| A4 | 2026-12-21 | **Climax: failure triage.** When a failure happens, the agent pulls up history live and says what to do next (owner's friend's idea). Three histories, one question each: this serial's past runs (is it the unit?), this station's recent runs and its instruments' calibration (is it the station?), this measurement against the population at the same conditions (is it the spec or the design?). Two new pieces to build: an interactive widget in chat showing the triage (research gap 3, MCP App), and one "failure context" call that gathers all three histories for a failing step. The agent may then act adaptively (rerun or extend the failing corner) with the user's approval; the platform itself never calls a model. |
| A5 | 2026-12-21 | **Part: TI LP2985** (150 mA LDO, 5 pins, fixed outputs from 1.2 V to 5.0 V; datasheet SLVS522S, https://www.ti.com/lit/ds/symlink/lp2985.pdf). Chosen for its electrical-characteristics table: for the new chip, 43 DC rows carry their own conditions (output tolerance 5, line regulation 2, dropout 10, ground current 13, UVLO 3, ON/OFF voltage 4, ON/OFF current 4, peak and short-circuit current 2). Dropout and ground current are both specified over load current at 25 °C and over -40 to 125 °C. The ON/OFF pin gives an operator prompt. |
| A6 | 2026-12-22 | **Dry run first.** Before fixing the known problems or building the triage widget, a fresh Claude agent goes from an empty folder and the LP2985 datasheet to a debugged failure, with TesterKit from local `main`, mock instruments and no hints. Every stall, guess or wrong call is recorded and ranked by its effect on the demo. |
| A7 | 2026-12-22 | **Agent-started runs use the Python installation of the TesterKit server that starts them**, not `uv run`. |
| A8 | 2026-12-22 | **Failure history: what it says about cause** (refines A4). (1) It always shows every cause still possible (the unit, the contact or leads, the bench, the batch, the design, the limit or test), with the evidence for and against each. The unit stays on the list even when it cannot be confirmed. (2) It calls one cause "likely" only when the data supports it, by standard 3-sigma control-chart limits, and shows the readings behind it. (3) Otherwise it says "not enough data to know" and suggests the check that would narrow the list most (confirm the limit and test, reseat and retest, another bench, a second unit). Suggesting checks was singled out by the owner as a great inclusion. (4) It can be asked for at any time, also about a reading that passed. Chat first for the demo; a command and a button on the run page later. A first unit has no history: the answer says so and uses only what the run itself shows. |
| A9 | 2026-12-22 | **Simulation** (refines A2). A simulated bench is instruments that react to each other through one part and its wiring, reached by the user's normal drivers. TesterKit owns the wiring (from the fixture file), the faults (bad lead, bad contact) and the marking of results as simulated. The user or their agent brings the part model: how the pins behave. Simulated instruments come from outside libraries, as real drivers do; `scpi-sim` is the first, optional and pinned. The electronic load it lacks lives in the demo project. TesterKit does not become a circuit simulator: a part model may call SPICE. Mocks stay the default and are unchanged. Contract: `simulated-bench-contract.md`. |
| A10 | 2026-12-22 | **`--simulate-uut` chooses a simulated run**, the only simulation option for now. It simulates the unit and the instruments together; drivers, tests and the station file are unchanged; the run is marked simulated automatically; with `--mock-instruments` it is an error; it stops on a part that has its own `driver:`. Adopted "provided mock for instruments is the right term and distinct": mock = the driver is replaced and its methods return set answers; simulate = the driver runs and something answers it. The places that call a mock "simulated" are corrected in the same build (list in the contract). |
| A11 | 2026-12-22 | **The part file names the part model** in one line, `simulation: <module.Class>`, beside the unit's own `driver:`. Without it, `--simulate-uut` stops and says which line to add. |
| A12 | 2026-12-22 | **The instrument definition names its simulated instrument** in the same form, `simulation: <module.Class>`, for library and home-made ones alike. No automatic matching. Without it the run stops before the first test, and the error gives the line to paste when `scpi-sim` has that model. A role with no definition cannot be simulated. |
| A13 | 2026-12-22 | **No fault feature** (narrows A9). TesterKit's wiring code can carry a lead or contact resistance, with no command, key or documentation to set one. For the demo a private script outside the project sets it, and the agent has to work the fault out from the evidence. If users later want to check that their tests catch faults, that is a separate design, where the results say which fault was set. |
| A14 | 2026-12-22 | **Marking.** The run saves `uut_simulated`, and each entry in its `instruments` saves `simulated` beside `mocked`. Shown wherever a run is shown, and the failure history keeps simulated and real readings apart. A simulated run is allowed only in `development`, as mocks are (phases-design.md, rule 2, on `docs/redesign`). |
| A15 | 2026-12-22 | **No simulation feature in TesterKit for now; the demo has its own bench** (shelves A9 to A14). One program outside the repo simulates one LP2985 bench on network addresses, so the agent connects to instruments it did not write, and the fault is out of its reach. The station's name says it is simulated, because TesterKit records the runs as real. Why shelved: a format for every part was tried on four unlike parts and needed special rules (a source that is off or missing, a chamber with no pin, supplies and loads with no `function:`). Steps 1 and 2 of the build stay unmerged on `build/simulate-uut` (`3b0fefd0`). |
| A16 | 2026-12-22 | **Projects use the shared store by default; a local data folder only when asked for.** Not built: it waits for phases, a project filter, and a diagnosis that does not compare mocked with real readings (ROADMAP, Later). The demo keeps its local folder, because nothing marks its simulated readings. |
| A17 | 2026-12-22 | **`testerkit_diagnose` gives evidence and names no cause** (replaces A8's causes and next checks). It returns every reading like the failed one with what was recorded about each run, each variable's averages with how often chance looks as strong, what always changed together and what was never recorded. The agent finds the variable, calls it suspected, and a test decides. Owner: "it's a game of finding the important variable and agents are good at pattern recognition". Built on `build/diagnosis-evals`; reasons and figures in `failure-history-contract.md` there. |

**A5 facts were re-read from the datasheet by the coordinator (2026-12-21)**; the first shortlist came
from a model the owner no longer trusts. It had missed one thing that matters: **the datasheet covers
two different chips with different limits.** The legacy chip (CSO: DLN or GF8) and the new chip
(CSO: RFB) are told apart by the CSO code on the reel label. Example: maximum dropout at 150 mA, 25 °C,
is 350 mV for the legacy chip and 198 mV for the new one. An agent that mixes the two columns writes
wrong limits.

## Differentiators the demo should show (candidates, not ruled)

Checked against TofuPilot's open-source framework and templates on 2026-12-21:

- Datasheet to config, not code: spec tables become part spec bands with conditions (TofuPilot
  templates rebuild spec tables in Python `recipe.py` files).
- Declared sweeps with every point judged; any number of named conditions; a failure names its
  point (TofuPilot: sweeps are loops in phase code, a second condition becomes a series name such
  as `eff_277` / `eff_230`, and a condition-dependent limit is judged on slice minimums).
- Agents launch runs safely through MCP: approval, refusal on real hardware, mocks, inline
  sequences. Claim it narrowly: TofuPilot's MCP has no tool that starts a run, but an agent can start
  one through its CLI (`tofupilot run --json`).
- Analysis by condition, which the third triage history depends on.
- pytest underneath: extensible, and agents already know it.
- **Not a differentiator:** live data during the run. TofuPilot streams live measurements and operator
  prompts to an agent.
- TofuPilot's agent starter kit (2026-11-10) overlaps stages 2 to 5. The research found nothing in it for
  datasheet to part spec; its root-cause analysis is documented as "currently not available in the
  dashboard" and starts from a yield or drift alert. So the two ends, datasheet and triage, carry the demo.

## Widget test results (2026-12-21)

One throwaway widget (`ui://`, MCP Apps), served over stdio from WSL and installed in Claude Desktop on
Windows as an `.mcpb` that launches `wsl.exe`:

| Where the same chat was opened | Tool call | Widget |
|---|---|---|
| Claude Desktop, Windows | works | drawn; its button reaches the WSL server |
| VS Code 1.151 with Copilot, WSL window | works | drawn; its button reaches the WSL server in about 13 ms |
| VS Code with Anthropic's Claude extension, WSL window (its session reported Claude Code 2.1.355) | works | text only |
| Phone app | works | text only |
| claude.ai website | works | text only |

- Source: owner's report for each, with a screenshot for VS Code; the server log confirms the tool calls, the widget fetch and the
  button calls.
- The log shows repeated button round trips under about 0.25 s each, so a widget can poll a run in progress.
- Claude Desktop started **two copies** of the server at once. TesterKit's MCP server has to allow that.
- Every widget tool must also return a useful text result, for phone, web and Claude's extension. The test
  returned a bare `time`, and the agent could not tell whether it was a clock reading, an uptime or a test
  duration: name each value, give its unit, and state the outcome.
- VS Code puts a widget's message (`ui/message`) in the chat input box, and the user presses send. A
  widget button that must act at once should call a tool instead.
- VS Code reads the workspace `.mcp.json`. Its chat column is narrow, so widgets must work at phone width.
- The same server and widget ran in both apps with no change to either.
- Copilot in VS Code also told the server that it supports input forms (elicitation), tasks and skills.
  Claude's extension listed input forms but not widgets. None of these is tested.
- Not tested: a remotely hosted server's widget on the phone or website; VS Code's own "Claude" agent;
  Cursor; Antigravity.

### What the documentation and issue trackers say

- No Anthropic page states that a local server's widget draws only in the desktop app. The evidence fits it:
  local tools relayed to another device run, but the widget is never fetched (claude-ai-mcp#1168).
- A remote server's widgets were reported drawing in Claude chat on web, desktop and mobile, but not in Cowork
  on mobile (claude-ai-mcp#1085). A hosted TesterKit would be the way to phones and the web.
- Claude Desktop, Windows, open bugs: activity in a Code session can stop widgets from messaging the chat, or
  from drawing (claude-ai-mcp#1438); linking a chat to the computer partway drops its local tools (#1190).
  For a demo: restart the app, use a fresh chat, leave Code sessions alone.
- VS Code (experimental), Cursor and Antigravity document widget support. Claude Code and its VS Code extension
  do not draw them (claude-code#116997).
- Billing: Copilot chat uses the Copilot subscription, also with a Claude model selected.
- A2UI 1.0 (Google) is not drawn by Claude directly; its renderer ships inside an MCP App. Its useful idea is
  an agent composing a screen from approved parts. Not decided.

## Research findings that shape the build (2026-12-21)

Full reports, local only: `.tmp/agent-research-2026-12/` (`harness-design`, `skills`, `mcp-practice`,
`claude-hosts`, `hardware-agents`). Items marked (checked) were confirmed in source by the coordinator; the
others are the researchers' findings.

1. The two YAML examples in the MCP server's instructions reach the agent as "example file ... not found"
   (checked).
2. If pytest dies before a run starts, the agent sees only "pytest exit N", not the output that explains it.
3. No single call returns a failure with its limits, conditions, messages and three histories.
4. `testerkit show` on an unknown run prints "not found" but exits 0 (checked).
5. The datasheets skill gives two conflicting orders of work. This is the demo's opening path.
6. Agents often do not open a skill by themselves; a short docs index in `AGENTS.md` did much better in
   Vercel's test (100% against 53%).
7. The agent polls run status and operator dialogs separately, and run status does not say a question is waiting.
8. The Claude Desktop package written by `testerkit setup claude-desktop` does not match the published manifest
   format (checked: it writes `schema_version`, a text `author` and no `mcp_config`).

## Open questions

- OPEN: the main stage. Recommended, not yet adopted: VS Code with Copilot chat, closing with a minute in
  Claude Desktop.
- OPEN: operator prompts through the agent are polled today (research gap 4); whether the demo
  needs native MCP elicitation.
- OPEN: `llms.txt` / `AGENTS.md` (research gaps 1, 2) for the demo.

## Inputs

- `.tmp/agent-default-research/report.md` (2026-12-10): gaps ranked by impact on agent choice.
- testerkit-server `docs/48-cloud-architecture-plan.md`: MCP execution decisions E1, E3, E4, E5
  (built); E2, E6-E10 open, not yet read for this design.
- ROADMAP.md Later rows: "Natural-language adaptive test logic" (2026-12-06), "Non-numeric
  measurements and limits" (2026-12-21).

## Progress log

| Date | Step | Result | Commit | Notes |
|---|---|---|---|---|
| 2026-12-21 | Shaping started | A1-A4 adopted | — | — |
| 2026-12-21 | Part chosen, facts re-read | A5 adopted | `b3bc875e` | two chips, two sets of limits |
| 2026-12-21 | Research, five topics | done | — | findings above |
| 2026-12-21 | Widget test | drawn in Claude Desktop and VS Code Copilot | `8fbd0a1b`, `0ff4abd0`, `ecdd488c` | results above |
| 2026-12-22 | Dry run (A6) | all seven stages completed in 17 minutes; diagnosis correct | — | 24 issues in `agent-dry-run-issues.md` |
| 2026-12-22 | Owner decision (A7) | agent-started runs use the Python installation of the TesterKit server that starts them, not `uv run` | — | issue 13 in `agent-dry-run-issues.md`; packages the tests need must be installed beside TesterKit |
| 2026-12-22 | Failure history design | A8 adopted | — | simulation, 5 equally likely causes, 50 earlier units per bench: a fixed rule named the right cause in 74% from history alone (it called every bad contact a bad unit) and 96% after a retest on the same bench and on another. Simplified faults, so the pattern counts, not the figures |
| 2026-12-22 | Failure history built (A8, chat version) | `testerkit_diagnose` on branch `build/failure-history` | `71bf1139`, `d1347087` | names the bench on the dry-run data and flags LP-026, which had passed; a new agent found and used it unprompted |
| 2026-12-22 | Simulated bench trial (A9) | `scpi-sim` fails as shipped, passes as the instrument side of our own wiring | — | `simulated-bench-contract.md`, "Trial"; LP-030 read 179.2 mV good and 203.3 mV with a 0.16 ohm VIN contact, through unchanged tests |
| 2026-12-23 | Third rehearsal, bad lot | right cause in 34 s, confirmed by one test | — | from an empty folder with the new diagnosis; `agent-dry-run-issues.md`, issues 47 to 53. It did not call `testerkit_diagnose` |
| 2026-12-23 | Fourth rehearsal, on the version about to be merged | empty folder to a passing part in under 5 min after the plan was approved; right cause in 40 s, with `testerkit_diagnose` as its first analysis | — | hidden fault: room heat; confirmed by a cool retest |
| 2026-12-24 | Seventh rehearsal, recorded | 11 min from the opening to the proof; contact put at 137 milliohm (136 planted), 183 mV predicted, 182.7 read | — | `agent-dry-run-issues.md`, issues 72 to 76 |
| 2026-12-23 | Stage fault tried, worn contact | two fresh agents both found bench 1's VIN contact, the unit it started at and its resistance (136 milliohm) in about 45 s | — | `agent-demo-runbook.md` |

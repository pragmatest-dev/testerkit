# Agent-driven test workflow — demo design and execution diary

Status: shaping (started 2026-12-21). Demo target: about 2027-01-04.

This file is the design contract and progress log for the agent-driven workflow demo. Decisions
are added only after the owner adopts them; open questions stay marked OPEN.

## Goal

Show what TesterKit does better than other hardware test tools, and how it is built to work with
AI agents, in one demo that starts from nothing: a part with no tests written and no config
created. The agent builds, runs, prompts, analyzes and helps debug.

## Decisions

| # | Date | Decision |
|---|---|---|
| A1 | 2026-12-21 | **Scope.** Start hardware test from scratch, from a part with "literally no tests written or config created"; the agent executes, prompts the operator, analyzes the results and helps the user debug. End to end. |
| A2 | 2026-12-21 | **Bench.** A real part's public datasheet, with mock instruments. |
| A3 | 2026-12-21 | **Staged.** The demo follows seven stages: (1) start from the part (datasheet to part spec), (2) set up the bench (station, instruments, mocks), (3) write the tests (limits from the spec), (4) run them, (5) prompt the operator, (6) analyze, (7) debug. |
| A4 | 2026-12-21 | **Climax: failure triage.** When a failure happens, the agent pulls up history live and says what to do next (owner's friend's idea). Three histories, one question each: this serial's past runs (is it the unit?), this station's recent runs and its instruments' calibration (is it the station?), this measurement against the population at the same conditions (is it the spec or the design?). Two new pieces to build: an interactive widget in chat showing the triage (research gap 3, MCP App), and one "failure context" call that gathers all three histories for a failing step. The agent may then act adaptively (rerun or extend the failing corner) with the user's approval; the platform itself never calls a model. |
| A5 | 2026-12-21 | **Part: TI LP2985** (150 mA LDO, 5 pins, fixed outputs from 1.2 V to 5.0 V; datasheet SLVS522S, https://www.ti.com/lit/ds/symlink/lp2985.pdf). Chosen for its electrical-characteristics table: for the new chip, 43 DC rows carry their own conditions (output tolerance 5, line regulation 2, dropout 10, ground current 13, UVLO 3, ON/OFF voltage 4, ON/OFF current 4, peak and short-circuit current 2). Dropout and ground current are both specified over load current at 25 °C and over -40 to 125 °C. The ON/OFF pin gives an operator prompt. |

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
  sequences (TofuPilot's MCP has no tool that starts a run).
- Analysis by condition, which the third triage history depends on.
- pytest underneath: extensible, and agents already know it.
- To recheck before claiming: live data during the run (TofuPilot's CLI now streams events).

## Widget test results (2026-12-21)

One throwaway widget (`ui://`, MCP Apps), served over stdio from WSL and installed in Claude Desktop on
Windows as an `.mcpb` that launches `wsl.exe`:

| Where the same chat was opened | Tool call | Widget |
|---|---|---|
| Claude Desktop, Windows | works | drawn; its button reaches the WSL server |
| VS Code 1.151 with Copilot, WSL window | works | drawn; its button reaches the WSL server in about 13 ms |
| VS Code with Anthropic's Claude extension 2.1.346, WSL window | works | text only |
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
- Not tested: whether a remotely hosted server's widget draws on the phone or website.

## Open questions

- OPEN: the first build step (a scripted end-to-end dry run from an empty folder was proposed, to
  find where an agent stalls, guesses or calls an API wrongly).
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

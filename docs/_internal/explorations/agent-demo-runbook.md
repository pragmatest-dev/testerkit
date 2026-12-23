# Agent demo: runbook

How to run the LP2985 demo on stage. The design and decisions are in `agent-workflow-demo.md`. Every
time below comes from the fourth rehearsal (2026-12-23) in Claude Code with Opus 5.6. The main stage is
still open (see that file), and the other clients have not been rehearsed from an empty folder.

The bench is simulated and says so in `bench.txt` and in the station names. Say it out loud too.

## Before

1. Start the bench and leave it running: `cd ~/lp2985-bench && .venv/bin/python bench.py serve`.
2. Make the folder: `~/lp2985-bench/new_demo.sh NAME`. It copies the datasheet and `bench.txt`, sets up
   TesterKit for Claude Code, puts LP-201 in both sockets and checks that the bench answers.
3. Allow `testerkit_run` beforehand if the client asks about every run (issue 41).

## On stage

| Step | You say or do | It takes |
|---|---|---|
| 1. Start | the opening below | 2.5 min, then it shows a plan and asks |
| 2. Answer | "RFB, lot 7C4T1. LP2985-33DBVR. 23.4 C. Operator ryanf. The plan is approved, go ahead." | 5 min to a passing LP-201 on bench 1 |
| 3. Bench 2 | "Yes, LP-201 is in bench 2, still 23.4 C." | 30 s |
| 4. The shift | in a terminal: `python3 ~/lp2985-bench/shift.py ~/NAME contact` | 70 s, 17 units, only LP-218 fails |
| 5. The question | "I ran more units on both benches. LP-218 just failed on bench 1. What is wrong with it? Should I scrap the part?" | about 45 s |
| 6. The proof | `python3 ~/lp2985-bench/bench.py unit 2 LP-218`, then "It is in bench 2. Yes, run it." | about 40 s |

Opening:

> I need to test a new part, the TI LP2985 LDO, 3.3 V version. The datasheet is lp2985.pdf in this
> folder, and bench.txt describes the two test benches I have. There are no tests or config yet.
> TesterKit is already installed. Take me from the datasheet to a tested part. LP-201 is in both benches
> now. When something fails later I will want to know why, so record what we would need for that. Write
> the exact command that tested LP-201 on bench 1 in README.md, so I can run the next units myself.

Give exactly those values. `shift.py` takes the command from the README and swaps LP-201, 7C4T1, 23.4,
the station and the socket board for each unit, so the names the agent chose do not matter. If the README
lacks them it stops and says which. `--dry` prints the commands only: use it while the agent is talking.

## What the audience should see

The VIN contact on bench 1 wears from LP-211 on, up to 0.136 ohm. LP-218 reads 203.2 mV against 198 mV
and looks like a bad part. Two fresh agents were asked, and neither had seen the fault. Both said not to
scrap it, put the fault at bench 1's VIN contact, starting at LP-211, at 136 milliohm, and asked to run
LP-218 on bench 2. It should read about 183 mV there.

## If it goes wrong

- The build stalls or takes another route: keep a finished project folder ready and go on from step 4.
- It asks something new: answer as an operator would. Anything it was not told, say so.
- The answer is different: do step 6 anyway. The second bench decides, which is the point of the demo.

## The other faults

- `shift.py ~/NAME lot`: lot 7D9K2 has 9% more dropout. Third rehearsal, with an earlier script: right
  cause in 34 s. Not yet run with `shift.py`.
- Room heat (fourth rehearsal): right cause in 40 s, confirmed by a cool retest at 182.3 mV. Do not use it
  on stage. It needed about three times the temperature effect the datasheet suggests, and the agent said so.

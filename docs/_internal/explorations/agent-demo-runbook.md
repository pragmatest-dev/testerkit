# Agent demo: runbook

How to run the LP2985 demo on stage. The design and decisions are in `agent-workflow-demo.md`.

The story: an empty folder and a datasheet. The agent asks what instruments there are, plans the wiring,
writes the config and tests, guides the hookup, finds two swapped leads, tests the part on two benches, and later
finds out that a failed part is good and a bench is worn. Times are from the rehearsal of 2026-12-27 in Claude Code
with Opus 5.6: about 12 minutes from the opening to a tested part.

The instruments and parts are simulated. The station names say so; say it out loud too.

## Before

1. Use one fixed TesterKit version, installed with the package versions of `uv.lock`. A plain install of 2026-12-30
   gets NiceGUI 4, and the editors fail on it. The demo environment is `~/lp2985-demo-env-080` (main dffcab76).
2. Start the benches several minutes early and leave them running: `cd ~/lp2985-bench && .venv/bin/python bench.py serve`.
   A scan in the first seconds finds only some of the ten instruments. Check with `testerkit discover`: ten.
3. Make the folder with `new.sh` of the rehearsal folder (`~/lp2985-bench/rec/r1`). It holds only the datasheet and
   what `testerkit setup claude-code` writes, and it takes every lead off both benches.
4. Start the client with `start.sh` of the same folder. The simulator, the repositories and earlier projects look empty
   to the agent, so it can't find out what is planted. The git name is a demo name.
5. Claude Code asks whether to trust the folder, and before each run on the hardware. A person answers these. It is
   part of the demo: nothing runs on the hardware without a yes.
6. Keep a finished project ready (`~/ldo-live`) in case the build stalls.

## On stage

The texts are `1.txt` to `7.txt` in the rehearsal folder.

| Step | You say or do | It takes |
|---|---|---|
| 1. Start | the opening below | about 1.5 min, then it says what to measure and asks what you have |
| 2. Answer | instruments, part and lot, socket boards, capacitors, calibration, room temperature (`2.txt`) | about 1 min to a wiring plan |
| 3. Agree | "Yes, I agree. I'm at bench 1 with all leads off. I'll answer on the operator screen. Go ahead." | about 4 min: it writes and validates the files, then asks to run |
| 4. Hook up | click the number of running tests in the top bar, open the run, read the list, connect with two leads swapped, press Confirm | it stops at 1 V and 5 mA and names the two leads; correct them and confirm again |
| 5. LP-201 | say yes to the run; open it from the top bar to show the readings coming in | LP-201 passes |
| 6. Bench 2 | "Now set up bench 2 the same way, with SB-0112 ..." (`5.txt`) | about 4.5 min |
| 7. Look inside | the wiring picture (Fixtures, Edit), the sequence (Sequences, Edit) | 1 min |
| 8. The batch | `shift.py PROJECT contact` | about 2.5 min, 17 parts on both benches, only LP-218 fails |
| 9. The question | "... do I scrap LP-218, and can I keep using bench 1? ..." (`6.txt`) | about 2 min |
| 10. The proof | LP-218 into bench 2, LP-201 into bench 1, then `7.txt` | about 1 min |
| 11. The picture | Parts, Edit: the 198 mV limit with every reading, the two from bench 1 in red | 30 s |

Opening:

> We buy the TI LP2985 by the reel, the 3.3 V regulator, and we have no way to test it. A bad one only shows up once
> it is soldered to a board. I want to test each part before it goes to assembly.
>
> You have the datasheet (lp2985.pdf). There is no bench yet, no tests and no config. TesterKit is installed.
>
> Help me set up the bench first: work out what we have to measure, ask me what I have for it, and tell me what to
> connect where. Then guide me through connecting it, check that I did it right, and test part LP-201.

`shift.py` needs the agent's own command for LP-201, one line per bench. Copy the two lines from its answer into
`PROJECT.commands` in the rehearsal folder and set `DEMO_ENV=lp2985-demo-env-080`. `--dry` prints the commands only.

## What the audience should see

- The leads of meters 1 and 2 are swapped on purpose. The agent names them from the readings alone.
- The VIN contact on bench 1 wears from LP-211 on, up to 0.136 ohm. LP-218 reads 203.2 mV against 198 mV and looks
  like a bad part. The agent said: don't scrap it, 0.1 to 0.15 ohm more at the VIN contact of bench 1. On bench 2
  LP-218 read 182.8 mV; the known good LP-201 failed on bench 1 with 200.3 mV.

## Leave out

- The Metrics page: checks of the wiring count in the yield there (#368).
- The Live Run page beyond the hookup: it opens on the event log (#388).

## If it goes wrong

- The build stalls or takes another route: go on from step 7 with the finished project.
- It asks something new: answer as an operator would. Anything you were not told, say so.
- The answer is different: do step 10 anyway. The second bench decides, which is the point of the demo.

## Other faults

- `shift.py PROJECT lot` (lot 7D9K2 has more dropout) no longer fails a part: the agent measures dropout correctly now.
- Room heat: needs about three times the effect the datasheet suggests. Do not use it on stage.

## After the demo

These options get new names, and the old ones become errors: `--station-serial`, `--uut-serial`, `--station` and
`--fixture`. Change `shift.py` and the `.commands` file then.

# Issues by cause

> **2026-12-23:** the branches named here as plain, decided, phases and `integrate/docs-check` are merged in local `main` `e48fa091`.

Made on 2026-12-23 from a double check by two fresh agents, who found and fixed none of these. They took all 136 numbered issues in [docs-redesign.md](docs-redesign.md) and the 119 findings in [findings-2026-12-23.md](docs-redesign-reviews/findings-2026-12-23.md) (codes such as RES-1). Work from this page; the other two hold the details. Fix branches were read, not run.

| Verdict | 1 to 136 | Coded findings |
|---|---|---|
| Real | 104 | 69 |
| Partly right | 9 | 9 |
| Seen in the code only | 18 | 36 |
| Decided or documented behaviour, or already fixed | 5 | (6, counted above) |
| Not reached | 0 | 5 |

**Not faults:** 12, 55, 56, 112, BUILD-19, BASE-11, TOOL-6, TOOL-16, TOOL-17, LAST-4. **Fixed on `main`:** 51.

"Branch" is where a fix is written, not merged. "Owner" says whether anything is left to decide.

## Can ship a bad unit, or leave equipment on

| Cause, and the one change | Issues | Branch | Owner |
|---|---|---|---|
| **Stopping skips cleanup.** One way to stop, used by a closed terminal, `serve`, `connect()`, an AI assistant and `testerkit stop` | 122 to 125, TOOL-2, TOOL-5 | none | Yes, Q1 |
| **STDF says good for a bad unit.** Bin and flags from the run's outcome, bits numbered as in the STDF V4 specification | RES-1, 68 | 68 only, phases | No |
| **Exporting a session puts two units under one serial.** One file per run | BASE-2, RES-2 | none | No |
| **A part's band is not read as written.** One function turns a band into a limit and uses or refuses every field | 80, 81, 83 to 87, 94, 95 | none | min, typ, max only (Y230) |
| **A limit that can't judge is accepted.** Build Y230 as one check, the same for `verify`, markers and files | 2, 3, 50, 79, 88, 89, 92, 99, 116, LAST-1, LAST-8, BUILD-16 | none | 3 and 50 |
| **Starting pytest in a subfolder drops the profile, the sequence and the mock switch.** Find the project folder once | BASE-1 | none | No |
| **`TESTERKIT_MOCK_INSTRUMENTS=true` means off.** The same accepted words for every switch | BASE-6, BASE-7 | none | No |
| **Names nobody checks.** Check each name against what exists, in `validate` too | 49, 62, 63, 74, 91, 93, 100, BUILD-1, BUILD-13, BUILD-15, BASE-10, LAST-6 | 74, plain | 62 and 91 |
| **Connected doesn't mean answered.** An address must answer; read `id`; warn when nothing was compared | 54, 57, BENCH-2, 3, 4, 14, LAST-3 | 57, decided | Q3 |
| **The channel saved isn't the channel read** | BENCH-1, 11, 12, 21 | none | Q2 |
| **Two sites, one chamber** | 10, 65, 66, 67, BUILD-4, BUILD-20 | 10, 65, 66, plain | Q4 |
| **A profile's `roles:` replaces the step's** (Y79 says merge) | BASE-9, BASE-8 | none | No |
| **An empty reading: pytest exits 0, the run is errored** | 28, 38, BUILD-12 | sequences: on `main` | Q5 |
| **A switch is protected only if its `type` says switch** | BENCH-9 | none | No |
| **Matching a part to instruments** | 82, 90, 96, 97 | none | No (Y27, Y206) |
| **Phases** | 16, 30, 32, 33, 45, 46, 69, 75, 109, LAST-13 | phases | See docs-morning.md |

Found after the double check, not rerun: **COND-1**, a `bench` project turns simulation on in three places, and with two of them off real addresses are still simulated without a word (with 30); **COND-2**, a misspelled condition in a marker's band (with 91). **LAB-1** and **LAB-2**, the debugger leaves the supply on; **LAB-3**, a sequence runs on a part it isn't for. COND-3 to COND-13 and LAB-4 to LAB-6 are smaller; see [the findings](docs-redesign-reviews/findings-2026-12-23.md).

## Loses or mislabels data, or gives a wrong number

| Cause, and the one change | Issues | Branch | Owner |
|---|---|---|---|
| **How a run or step ends.** Y225 and Y229 for every way of ending, in pytest and the results client. 126 and 137 pass a bad unit, 138 hides a failed switch-off | 1, 9, 20, 39, 40, 42, 44, 52, 60, 71, 73, 126, 127, 137, 138, 140, BASE-4, BASE-5 | 9, 39, 44, 73 plain; 52 decided | 40, 60 |
| **An installed TesterKit judges by its own asserts.** Can pass a bad unit | 143 | `fix/installed-asserts` | No |
| **A run saved while the runs service is starting is not listed until a restart** | 141 | `integrate/docs-check` | No |
| **Runs whose process is gone** | 4, 130, 142, BUILD-18, BASE-14, BASE-15 | 4, plain | No |
| **Serial numbers with several sites.** Two boards can share one | BASE-3, BUILD-3, BUILD-5, BASE-12 | none | No |
| **Metrics count the wrong thing.** One counting rule (Y83, Y229) for every metric and dashboard | 13, 76, 77, 78, RES-5 to 8, 13, 14, 15, 19, TOOL-3, TOOL-4 | none | Q6 |
| **Channel samples are indexed twice,** so `last_n` returns half | LAST-2 | none | No |
| **Values that aren't saved** | 110, 111, 118, BENCH-5, BUILD-2, 7 to 11, 17, 21, LAST-7, LAST-9 | none | 110 |
| **Exporters** crash or write to another folder | RES-3, 4, 16, 17, 18 | RES-3 in part, plain | No |
| **Data folder commands** | 102, 104, 128, 129, 131, TOOL-14 | none | 104, 128 |
| **`show`, reports and screens leave things out** | 5, 18, 19, 24, 25, 26, 144, 145, 37, 43, 53, 58, 61, 98, 117, RES-9 to 12, 20, 21, BUILD-6, BUILD-14, TOOL-11, 12, 13, 15 | the numbered ones, plain, except 98 and 117 | No |

## Stops work, or confuses

| Cause | Issues | Branch | Owner |
|---|---|---|---|
| Retry | 6, 7, 8, 35 | 6 plain; the rest decided | No (Y224, Y228) |
| Choosing steps | 113, 114, 115 | none | 115 |
| A run nobody can answer waits forever | 139 | none | No |
| `init` on an existing project; order of the part prompt | 146, 147 | none | No |
| Declared connections must be looped over | 31 | none | Is the rule still wanted? |
| Preselected answer in a prompt | 48 | decided | No (Y227) |
| Waiting for an instrument in silence | 135, BENCH-10 | none | Show it? Recorded as open |
| Commands and `init` | 21, 22, 27, 29, 47, 59, 64, 70, 103, 105, 107, 133, 134, BASE-13 | mostly plain | No |
| Finding and setting up instruments | BENCH-6, 7, 8, 15, 16 | none | No |
| Grafana | TOOL-7, 8, 10 | none | No |
| Messages and page text | 11, 23, 34, 36, 41, 72, 101, 106, 108, 119, 120, 121, 132, 136, BENCH-13, 17, 18, 19, 20, TOOL-9, 18 to 21, 23 to 26, LAST-5, 10, 11, 12, 14, 15 | some on plain and docs/fix-wrong-text | No |
| **The config screens lose or refuse edits.** Saves that overwrite, delete or don't happen | 150 to 157, 159, 160, 163 | none | How to edit is the subject of the "TesterKit Editors" session |
| One bad file breaks other pages; screens that show too little; `validate` misses an undeclared phase | 158, 161, 162 | none | No |
| Missing features | 14, 15, 17, TOOL-22 | none | Add them? |

## What the owner has to decide

The first six, in this order; [docs-morning.md](docs-morning.md) has them in full.

1. **Stopping:** what happens to a run when its terminal closes, `serve` stops, a `connect()` script is killed, or the AI assistant that started it closes?
2. **Channel:** a test calls a driver through a pin whose connection names a channel. Use that channel, refuse, or save the reading without it?
3. **Identity:** may a run go on when a declared model or serial number could not be checked?
4. **Sharing:** is an instrument shared because two sites use it, or only when a fixture connection lists it? And what happens when another site has changed it (67)?
5. **Empty reading in plain pytest:** exit 0 with an errored run, or an error? Is NaN failed or errored?
6. **Metrics:** does DPPM count runs (as recorded) or units; does Ppk use attempts a retry replaced; does first-pass yield look outside the chosen dates?

Smaller: 3, 40, 50, 60, 62, 91, 104, 110, 115, 128, 31, and the missing features.

## Corrections to the issue list

- **5:** the CSV repeats readings too. **25:** the inputs are shown; their order varies.
- **40:** the `xfail` half is decided (Y232). **42:** a run killed after a few seconds kept its failed reading.
- **43:** observed values are in the JSON when the step also has a measurement. **66:** only when the sites' connections name the role.
- **101:** the `signals:` form was not found in the datasheets skill. **109:** by the rule; only the hint is missing.
- **123:** depends on how `serve` was started; corrected in the list. 137 was found in the same test.
- **131:** index files were not listed as differing in the second try.
- **BASE-8:** Y218 (95) and (96) do rule on `null`. **BASE-10:** a sweep replaces `parametrize` for the same argument; for another argument both apply.
- **RES-10:** the overall outcome is coloured, only the rows are not. **TOOL-18:** only when `mock_instruments` is left out.

`build/docs-check-plain` and `build/api-use-cases` change the same function in different ways. The other session builds on plain's version, so this is expected.

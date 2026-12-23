# Who can reach TesterKit

Who can open the operator UI, start a run or read your results. Read it before you open TesterKit to another PC.

**TesterKit has no login.** Whoever can open the screens can do everything on them. By default, that is only someone using this PC.

## What is open

| You start | Who can reach it by default | What they can do |
|---|---|---|
| `testerkit serve` | This PC only | Everything: read results, start runs on real instruments, answer prompts, change limits and stations |
| `testerkit grafana serve` | **Every PC on the network** | Read all your results |
| `testerkit mcp serve` | The AI program that started it | Read results, change files, start runs |
| Background services | This PC only | Read results. Other accounts on this PC count too |

"This PC only" means the address `127.0.0.1`, which other computers can't open.

## Close Grafana's door

`testerkit grafana serve` lets Grafana read your results. If Grafana runs on the same PC, keep it there:

```bash
testerkit grafana serve --host 127.0.0.1
```

Do this even on a network you trust, unless Grafana runs on another PC.

## Open the screens to other PCs

```bash
testerkit serve --host 0.0.0.0
```

`0.0.0.0` means every network this PC is on. From then on, anyone who can reach the PC can start a run, with no password:

```bash
curl -X POST http://bench-pc:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{"sequence": "board_check", "uut_serial_number": "SN300"}'
```

```text
{"run_id": "4d54d40e-18b6-441b-89f5-4d311a9b1931", "status": "running", …}
```

That switches on real outputs, with nobody standing at the bench. This request was tried on one PC, not across a network.

> **Someone may have their hands in the fixture.** Don't open a bench that can hurt a person unless a hardware interlock keeps it safe.

If you need the screens elsewhere, take the first of these that works for you:

1. **Use the PC's own remote desktop.** It has a login already, and TesterKit stays closed.
2. **Put a web server with a login in front.** This is called a reverse proxy. TesterKit stays on `127.0.0.1`, and the proxy asks who you are. Your IT department will know how.
3. **Allow only certain PCs** in the bench PC's firewall.

To show results to many people, don't open the bench. [Copy the results](keep-move-and-clean-up-data.md#move-to-a-new-pc-or-bring-benches-together) to an office PC and run `testerkit serve` there. It has no instruments to switch on.

## Whose name is on the run

The operator name is what somebody typed, or else the name of the PC account. Nobody checks it, so it isn't a signature. If your quality system needs one, get it from somewhere that checks who you are.

## What leaves the PC

Nothing, unless you ask for it. Results stay in your [data folder](../fundamentals/where-your-data-goes.md#find-the-folder). They leave when:

- you run `testerkit forward`, which uploads them to the server you connected
- you open a door above
- you use an AI assistant: what it reads through TesterKit goes to the company that runs it

Each run also saves the settings it used. TesterKit blanks out passwords it recognises, and it can't recognise them all. Keep passwords out of station and sequence files.

## Good to know

- **Anyone with an account on the PC** can read or change the result files, unless the folder's permissions stop them.
- **An AI assistant can start a run on real instruments.** It can't switch on automatic confirmation of prompts there, so a run with prompts still needs a person.

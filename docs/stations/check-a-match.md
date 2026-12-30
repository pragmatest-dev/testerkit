# Check a match

At the end you know which stations can test a part, and what the others lack. You need a [part](../parts/parts.md) with characteristics, the electrical values it is specified by, and stations whose instruments have [definitions with capabilities](write-a-definition.md). [Matching](matching.md) explains the comparison.

The part and the two stations here are those of that page. A check reads files and contacts no instrument.

You can check on the Parts screen, in the terminal, through an AI agent, or from a program over HTTP.

## Parts screen

Start the [operator screens](../operator-ui/tour.md) in the project folder:

```bash
testerkit serve
```

Open **Parts**, then the part, then the tab **Stations**. It lists the part's characteristics, and under **Compatible Stations** the stations that cover all of them:

```text
Compatible Stations
1 found
Bench 2
```

The column **Inst. Direction** shows the direction from the part's file. The instrument needs the opposite one.

The tab doesn't show stations that cover only some. They are on a page of their own. To open it, add `/stations` to the part's address:

```text
http://localhost:8000/parts/buck_3v3/stations
```

There, Bench 1 is listed with what it lacks:

```text
Needs Additional Instruments
Bench 1
Missing:
dc_current output, current range 0 A to 500 mA
66%
```

**Notes** appear under a station when [one instrument serves characteristics on different pins](matching.md#one-instrument-several-characteristics) or a supply's readback is used, also under **Compatible Stations**. **Gaps** and **Can't check** appear when a [condition](matching.md#unchecked-conditions) isn't covered or can't be compared.

## Command

In the project folder, `testerkit match` gives the same answer in the terminal, for every station or for one:

```bash
testerkit match --part-definition buck_3v3
testerkit match --part-definition buck_3v3 --station-definition bench_1
```

## Agent tool

An AI agent connected to TesterKit's [MCP server](../ai-agents/mcp-server.md), which gives it access to the project, has the tool `testerkit_match`. Ask it, for example, "Which stations can test buck_3v3?" With only the part, the tool returns every station in three groups:

```json
{"part_definition": "buck_3v3"}
```

With a station as well, it returns what covers each characteristic:

```json
{"part_definition": "buck_3v3", "station_definition": "bench_1"}
```

This is part of the answer:

```json
{
  "coverage": 66,
  "missing": ["dc_current output, current range 0 A to 500 mA"],
  "compatible": false,
  "matches": [
    {
      "characteristic": "rail_3v3",
      "function": "dc_voltage",
      "direction": "output",
      "matched_by": {"role": "dmm", "capability": "dc_voltage_input", "channel": null, "readback": false}
    },
    {
      "characteristic": "load_current",
      "function": "dc_current",
      "direction": "output",
      "matched_by": null
    }
  ]
}
```

**Start the MCP server in the project's folder.** If the tool's optional setting `project` names another folder, the stations are found but their instruments' definitions aren't, and everything is reported as missing.

While `testerkit serve` runs, `/api/match?part_definition=buck_3v3` gives the same answer to a program.

## Missing capability

The characteristic with `"matched_by": null` is the one that nothing covers. Look for the cause in this order:

1. **The role has no `definition`,** or its definition has no capabilities. Then everything that instrument should cover is missing.
2. **The capability isn't in the file.** The instrument can do it, and the definition doesn't say so. Add it from the datasheet.
3. **The names differ,** such as the signal `voltage` in one file and `vout` in the other.
4. **The supply channel is already used.** Characteristics at another pin took it. One channel serves [what is asked of one pin](matching.md#one-instrument-several-characteristics), and a meter's channel serves any number of pins.
5. **The instrument can't do it.** The station needs another one.

For the last case, the tool can search the definitions in your project. Here `direction` is the instrument's:

```json
{
  "requirements": [
    {"function": "dc_current", "direction": "input", "high": 0.5, "unit": "A"}
  ],
  "project": "."
}
```

The answer lists the definitions that fit, here `bd_65`, the multimeter on Bench 2. This search also compares `accuracy` and `resolution`, if you give them. A definition that doesn't state them counts as fitting.

After a change in the files, reload the page or ask again.

## Related pages

- [Matching](matching.md): what is compared, and what isn't.
- [Write a definition](write-a-definition.md): add a capability.
- [Parts](../operator-ui/parts.md): the rest of the screen.
- [MCP server](../ai-agents/mcp-server.md): connect an agent.

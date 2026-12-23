# Instrument definitions

An instrument definition is a file that describes one model of instrument: who makes it, what it is, and which driver talks to it. The [station file](stations.md) then says where one of them is connected.

Without it, TesterKit can't notice that the wrong model answers at an address. Write one for each model on your bench, not one for each instrument.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. The instruments were simulated.

## Start with four lines

```yaml
# instruments/bench_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

The station refers to it by its file name, without `.yaml`:

```yaml
# stations/bench_1.yaml
name: "Bench 1"
instruments:
  dmm:
    definition: bench_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

| Key | What it does |
|---|---|
| `manufacturer`, `model` | Say what it is. `model` must match what the instrument reports |
| `type` | The kind of instrument: `dmm`, `psu`, `oscilloscope`, `electronic_load`, `function_generator`, `smu` and others |
| `driver` | [Your class](instrument-drivers.md). Optional, because a station can name one instead |

If another model answers, no step runs:

```text
dmm: the instrument at 'TCPIP::192.168.1.100::INSTR' is not the one the role declares
(model: expected 'DMM-2', found 'DMM-1').
```

> **Only the model is compared.** With `model: ""` nothing is, and with the wrong manufacturer the run still starts.

## Say what it can do

You can leave this out until you want TesterKit to check a bench against a [part](../fundamentals/parts-stations-and-fixtures.md). Then it needs to know what the instrument can measure or supply, and over what range. Each entry is a **capability**:

```yaml
# instruments/bench_dmm.yaml (add to the lines above)
capabilities:
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range: {low: 0, high: 1000, unit: V}
      accuracy: {pct_reading: 0.0035, pct_range: 0.0005}
```

- **`direction` is seen from the instrument.** A meter takes a voltage in, so it's `input`. A supply gives one, so it's `output`. A part is seen from the part, so the two are opposite: an output of the board needs an instrument whose `direction` is `input`.
- **`accuracy`** is written as datasheets do: a percentage of the reading plus a percentage of the range.

The accuracy doesn't change your limits, and a match isn't a promise that the meter is [good enough for them](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit). To allow for its error, set a [guardband](../build-tests/limits.md#allow-for-the-meters-error).

## Three ways to get the capabilities

| Way | Good for | How far to trust it |
|---|---|---|
| Copy a template | Trying things, simulated benches | Typical values, not your model's |
| Ask an AI assistant, from the model number | A quick start with a well-known model | From memory. Check what matters to you |
| Give an AI assistant the datasheet PDF | A production bench | Read from the document. Still compare the ranges you use |

A template needs no AI:

```bash
testerkit instrument new bench_dmm --from generic_dmm
```

There are six: `generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen` and `generic_smu`. The file is yours to change. Put in the real manufacturer and model first: a template leaves the model empty.

For the other two, [connect your assistant](../connect-other-tools/ai-agents.md) and ask, for example, "Write an instrument definition from this datasheet". When a file was checked against a datasheet, add `datasheet:` with its path or address, so that others can tell it from a guess.

## Describe a model that's nearly the same

Build on the first file and write only the difference:

```yaml
# instruments/bench_dmm_b.yaml
base: bench_dmm
model: "DMM-2"
```

## Check it

```bash
testerkit instrument list
```

```text
bench_dmm (base of bench_dmm_b)  dmm  Tutorial DMM-1
bench_dmm_b  dmm  Tutorial DMM-2
```

`testerkit instrument show bench_dmm_b` prints one with everything filled in. A mistake is found by `testerkit validate`:

```text
instruments/bad.yaml FAIL
instruments/bad.yaml: accuracy: Extra inputs are not permitted
```

To read a long one comfortably, turn it into a page with `testerkit instrument datasheet instruments/bench_dmm.yaml`.

## Good to know

- **Serial numbers and calibration dates don't go here.** They belong to one physical instrument, so they have [a file of their own](serial-numbers-and-calibration.md).
- **Addresses don't go here either.** They belong to the bench, in the station file.
- **TesterKit ships no definitions of real models.** It only looks in your project's `instruments/` folder.
- **Two files can't have the same name,** also not in different subfolders.

Every key, including accuracy that changes with range or frequency, is in the [instrument definition reference](../reference/instruments/schema.md).

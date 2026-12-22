# 7. Connect real instruments

Our instrument addresses are buried in `conftest.py`. A second bench with other addresses would need its own copy of the code. In this step we describe the bench in a **station** file, so the same tests run on any bench.

## Say what each instrument is

One file per model. It names the driver to use:

```yaml
# instruments/tutorial_psu.yaml
manufacturer: Tutorial
model: "PSU-1"
type: psu
driver: drivers.bench.PSU
```

```yaml
# instruments/tutorial_dmm.yaml
manufacturer: Tutorial
model: "DMM-1"
type: dmm
driver: drivers.bench.DMM
```

## Say where they're connected

```yaml
# stations/bench_1.yaml
name: "Bench 1"

instruments:
  psu:
    definition: tutorial_psu
    resource_name: "TCPIP::192.168.1.101::INSTR"
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

`psu` and `dmm` are **roles**: the job an instrument does on this bench. Your tests ask for roles, so they never mention a model or an address.

On a real bench, `testerkit discover` lists the instruments it can see, and `testerkit station setup` writes the station file for you.

## Remove psu and dmm from conftest.py

This step is easy to miss. If `conftest.py` still defines `psu` and `dmm`, your tests keep using those and ignore the station. Replace the file:

```python
# tests/conftest.py
# psu and dmm come from the station file
```

```bash
pytest -v --uut-serial PB-0001
```

```text
station:  bench_1   (the only station definition)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 25%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 50%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]
ConfigWarning: dmm: no calibration record
ConfigWarning: psu: no calibration record
4 passed, 2 warnings in 0.68s
```

The run found the station, and it has a complaint: neither instrument has a calibration record.

## Record the calibration

A model doesn't have a calibration date. One particular meter does. Record each one as an **asset**, by its serial number:

```yaml
# assets/bench_psu.yaml
instrument: tutorial_psu
serial_number: "PSU001"
cal_due: 2027-12-01
```

```yaml
# assets/bench_dmm.yaml
instrument: tutorial_dmm
serial_number: "DMM001"
cal_due: 2027-12-01
```

```bash
pytest -v --uut-serial PB-0001
```

```text
station:  bench_1   (the only station definition)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 25%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 50%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]
4 passed in 0.28s
```

The warnings are gone. Each time it connects, TesterKit reads the `manufacturer`, `model` and `serial` we put in the drivers. It stops if the wrong model answers, and it warns when the calibration is due.

## No bench today?

`pytest --mock-instruments` runs without any hardware. First say what each role should return, in the station file:

```yaml
  dmm:
    definition: tutorial_dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock_config: {measure_dc_voltage: 3.29}
```

Do the same for `psu`, with `measure_current: 0.11`. A role without `mock_config` returns nothing, so its readings are saved as errored, even though pytest says they passed. See [Mock instruments](../build-tests/mock-instruments.md).

## Next

The bench and the part are both described. Next we'll connect the two and [run it in production](8-run-it-in-production.md).

# Ways to reach an instrument

The pattern to teach in the docs, the starter project, the examples and the skills (Y293). It goes from
the least setup to the most, always with the same check: is VOUT between 3.2 V and 3.4 V? VOUT is wired
to channel 2 of the meter.

**Not built yet (#101):** a connection with an `instrument`, `pins[...]` that gives a connection, `connections[...]` without
listing the name in a step, and `connection=` (Y295). The part file's `low`, `nominal` and `high` come
with #89. Until then, user pages describe what the code does today.

Forms 1 to 4 use this limit:

```python
LIMIT = {"low": 3.2, "high": 3.4, "unit": "V"}
```

## 1. Your own instrument

Setup: none. The test knows the driver, the address and the channel.

```python
@pytest.fixture
def dmm():
    return Meter("TCPIP::192.168.1.102::INSTR")


def test_output(dmm, verify):
    verify("v_out", dmm.measure_dc_voltage("2"), limit=LIMIT)
```

## 2. The station's instrument

Adds a station file. The address leaves the code; the test is the same.

```yaml
# stations/bench.yaml
name: bench
instruments:
  dmm:
    type: dmm
    driver: drivers.meter.Meter
    resource_name: TCPIP::192.168.1.102::INSTR
```

```python
def test_output(dmm, verify):
    verify("v_out", dmm.measure_dc_voltage("2"), limit=LIMIT)
```

## 3. A pin of the UUT

Adds a fixture file. The test no longer knows the instrument or the channel.

```yaml
# fixtures/board.yaml
name: board
connections:
  vout_measure:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "2"
```

```python
def test_output(pins, verify):
    vout = pins["VOUT"]
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("v_out", reading, limit=LIMIT, connection=vout)
```

## 4. A wire by name

Adds nothing. For a pin with two instruments, such as a load and a meter.

```python
def test_output(connections, verify):
    vout = connections["vout_measure"]
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("v_out", reading, limit=LIMIT, connection=vout)
```

## 5. A spec of the part

Adds a part file and a sequence. The test knows neither the pin nor the limit, so it can run on other
boards.

```yaml
# parts/psu.yaml
part_number: PSU-1
pins:
  VOUT: {designator: J1.2}
characteristics:
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - {low: 3.2, nominal: 3.3, high: 3.4}
```

```yaml
# sequences/output.yaml
steps:
  - name: rail
    test: tests/test_output.py::test_rail
    limits:
      v_rail: {characteristic: rail_3v3}
```

```python
def test_rail(connections, verify):
    for connection in connections:
        verify("v_rail", connection.instrument.measure_dc_voltage(connection.instrument_channel))
```

## What each form gives

| Form | Can change without touching the test | Pin saved with the reading |
|---|---|---|
| 1 | nothing | no |
| 2 | address, instrument | no |
| 3, 4 | also the channel and the wiring | yes, with `connection=` |
| 5 | also the pin and the limit | yes, from the loop |

## Mixing

One test can use several forms. `dmm` and `psu` are for setup, power and a call that reads many channels
at once; a connection is for a reading at a pin. In a loop, use the connection. `for _ in connections:`
with a call to `dmm` saves the wired channel, whatever the driver read.

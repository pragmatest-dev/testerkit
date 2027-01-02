# Set up a station

At the end you have a [station file](stations.md) for your bench, and a check that its instruments answer. You need a [project](../configuration/projects.md), instruments that [a scan finds](find-instruments.md), and a [driver](drivers.md) for each, the Python class that talks to it.

The output on this page comes from two mock instruments. On your bench, the commands contact the real ones.

## Scan

In the project folder, on the bench's computer, run this while no test is running:

```bash
testerkit station setup
```

`--protocol` limits the scan to one [backend](find-instruments.md#backends).

It scans, then asks only what a scan can't know. Enter accepts the value in square brackets. This is the start, with the answers for the power supply:

```text
Scanning for instruments...
  Keysight Technologies E36312A (SN: MY61000001) (TCPIP0::192.168.1.101::inst0::INSTR)
  Keysight Technologies 34461A (SN: MY53000001) (TCPIP0::192.168.1.102::inst0::INSTR)
Station id [bench_01]:
  Keysight Technologies E36312A (TCPIP0::192.168.1.101::inst0::INSTR): role name (skip to leave it out) [keysight_technologies_e36312a]: psu
  Type of Keysight Technologies E36312A [other]: psu
  Keysight Technologies E36312A (TCPIP0::192.168.1.101::inst0::INSTR): calibration due (YYYY-MM-DD, blank to skip): 2027-06-30
```

The multimeter's questions follow. Then it lists the changes, and writes them only if you answer `y`:

```text
Changes:
  add role psu: type psu, definition keysight_technologies_e36312a, resource_name TCPIP0::192.168.1.101::inst0::INSTR
  add role dmm: type dmm, definition keysight_technologies_34461a, resource_name TCPIP0::192.168.1.102::inst0::INSTR
  write instruments/keysight_technologies_e36312a.yaml
  write instruments/keysight_technologies_34461a.yaml
  set assets/keysight_technologies_e36312a_MY61000001.yaml cal_due 2027-06-30
  set hostname bench-pc-1
Write these changes? [y/N]: y
Written. Check them with: testerkit validate
```

When a backend could not search, such as `LXI: Not searched.` for a missing package, a line under the first one says so. An instrument that can't be identified is left out. Add its role by hand, with its [address](addresses.md#resource-name) and driver.

## Station file

The file has a [role](roles.md) for each instrument and the computer's name, which [selects this station](stations.md#station-selection) on this computer. Setup also writes `mock: false` and `mock_config: {}` for each role, left out here:

```yaml
# stations/bench_01.yaml
hostname: "bench-pc-1"
instruments:
  psu:
    type: "psu"
    resource_name: "TCPIP0::192.168.1.101::inst0::INSTR"
    definition: "keysight_technologies_e36312a"
  dmm:
    type: "dmm"
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
    definition: "keysight_technologies_34461a"
```

Each model that has none yet gets a definition, here without its empty settings:

```yaml
# instruments/keysight_technologies_e36312a.yaml
manufacturer: "Keysight Technologies"
model: "E36312A"
type: "psu"
```

```yaml
# instruments/keysight_technologies_34461a.yaml
manufacturer: "Keysight Technologies"
model: "34461A"
type: "dmm"
```

The file in `assets/` holds the calibration date of one power supply.

When the bench changes, run setup again. It shows only what differs, and keeps your comments:

```text
Changes:
  change role dmm: resource_name TCPIP0::192.168.1.102::inst0::INSTR -> TCPIP0::192.168.1.112::inst0::INSTR
```

## Roles

A test asks for an instrument by its role, so choose short names such as `dmm`. Answer `skip` for anything that isn't part of the bench, such as a USB serial adapter.

Setup doesn't know your drivers. Without one, the test gets PyVISA's own object, which has no `measure_dc_voltage()`. Add one to each role:

```yaml
# stations/bench_01.yaml (under instruments:)
psu:
  type: "psu"
  driver: drivers.bench.PSU
  resource_name: "TCPIP0::192.168.1.101::inst0::INSTR"
  definition: "keysight_technologies_e36312a"
```

`drivers.bench.PSU` is the class `PSU` in your project's file `drivers/bench.py`.

## Station check

`testerkit validate` checks that the files are correct, without hardware. `testerkit station check` connects each instrument and compares it with the files. Run it while no test is running, because it doesn't [reserve](reservation.md) them:

```bash
testerkit station check
```

```text
station: bench_01 (hostname bench-pc-1)
  psu: reachable; identity reported; calibration config, due 2027-06-30 (186 days)
  dmm: reachable; identity reported; calibration none, no date
```

The output also has a warning that `dmm` has no calibration record, left out here. `calibration config` means the date is from the asset, and `calibration none` that there is no date.

- **`reachable`** means the driver connected without an error. A driver that sends nothing when it connects is `reachable` with the instrument off, so look for `identity reported` too: the instrument answered.
- **A role without a driver** is asked `*IDN?`, and is `reachable` only if something replies.
- **`not reachable`** is followed by the reason: the driver's error, that nothing answered, or that no VISA library is installed.
- **`identity mismatch`** means another model or serial number answered. With two swapped addresses, both roles report it, `psu` like this:

```text
  psu: identity mismatch: psu: the instrument at 'TCPIP0::192.168.1.102::inst0::INSTR' is not the one the role declares (model: expected 'E36312A', found '34461A'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

The check connects real instruments even if `testerkit.yaml` has `mock_instruments: true`.

## Second bench

For a second bench of the same design, run `testerkit station setup` on its computer, with the same project files, and give the same station id. Setup sees that `bench_01` belongs to another computer. It asks for this bench's serial number, here `BENCH-0002`, and writes an [asset](assets.md), leaving the station file unchanged:

```text
Changes:
  write assets/bench_01_BENCH-0002.yaml: station bench_01, serial BENCH-0002, hostname bench-pc-2
  set assets/bench_01_BENCH-0002.yaml instruments.psu.resource_name TCPIP0::192.168.1.201::inst0::INSTR
  set assets/bench_01_BENCH-0002.yaml instruments.dmm.resource_name TCPIP0::192.168.1.202::inst0::INSTR
```

**Check that every role is in the list.** Add one that the scan didn't find to the asset by hand. Until [every role has an address](assets.md#station-copies), a run here stops, and so does `testerkit station check`.

Once an asset exists, setup on the first computer also asks for a serial number and writes an asset there.

Then run `testerkit station check` on the second bench. Its first line names this bench. A copy is one of several benches built to the same station file:

```text
station: bench_01, copy BENCH-0002 (hostname bench-pc-2, asset bench_01_BENCH-0002)
```

## Related pages

- [Find instruments](find-instruments.md): what to do when the scan finds nothing.
- [Assets](assets.md): the files for one bench or one instrument.
- [Station PC](../deployment/station-pc.md): prepare the bench's computer.

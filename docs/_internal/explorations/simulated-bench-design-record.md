# Simulated bench: design record (shelved 2026-12-22, decision A15)

Shelved, not rejected. This page holds what a later attempt needs; the decisions are A9 to A15 in
[agent-workflow-demo.md](agent-workflow-demo.md) and the contract is
[simulated-bench-contract.md](simulated-bench-contract.md).

## What was settled

- Mock: the driver is replaced and its methods return set answers. Simulate: the driver runs and something
  answers it. Mocks stay the default.
- TesterKit does not ship simulated instruments, as it ships no drivers. It would own only the wiring and the mark.
- `--simulate-uut` simulates the unit and the instruments together. `simulation: <module.Class>` names what
  stands in, beside `driver:` in the part file and the instrument definition. The run saves `uut_simulated`,
  each instrument `simulated`. Allowed only in `development`.
- Simulate below the user's HAL or driver, so both run for real. Known gap: instruments that do not use VISA.
- No feature for setting faults.

## Why it was shelved: no general form for a part

TesterKit rarely defines interfaces, so the part had to be a plain function. Three forms were considered:

1. `behave(volts, loads)`, then `operating_point`: a name and result type of ours, and DC only. Rejected.
2. A plain function, volts and loads in, volts and amps out. DC only; fine for a power part.
3. **Pin and function on both sides**, the words part and fixture files already use. The best candidate:

~~~python
def lp2985(pins):
    vin, load = pins["VIN"]["dc_voltage"], pins["VOUT"]["dc_current"]
    return {"VOUT": {"dc_voltage": min(3.3, vin - dropout(load))},
            "VIN": {"dc_current": load + ground_current(load)}}
~~~

Form 3 was written for an LP2985, a buck converter, an RF amplifier and a thermistor (`fmt.py` below). With
everything applied, all four worked. It then needed special rules:

- a source that is off or missing: 0 V for a supply, but nothing natural for an RF generator or a chamber;
- a chamber has no pin; a fixture file accepts that, the form has no place for it;
- supplies and loads usually have no `function:` in a fixture, and a supply and a meter on one pin cannot both
  say `dc_voltage`, so the function has to come from the instrument.

Not covered by any form: startup and timing, messages over a bus, measurements between two pins.

**Where to start again:** answer those three. A first idea, not examined: let the model state its own defaults
(`pins.get(...)`), key what has no pin by its connection name, and read direction and function from the
instrument definition's `capabilities:`.

## What the build found (`build/simulate-uut`, `2021aa4a` and `3b0fefd0`, not merged)

Steps 1 and 2 of the contract, DC only: about 600 lines and 16 tests (about 1.5 s); the full suite passed there.

- `scpi-sim` 0.8.0 over HiSLIP can run commands for different instruments out of order: write A, write B,
  query A was reordered in 120 to 132 of 200 tries. Over raw sockets the demo bench read no old value in 300.
- A driver given only an address works over HiSLIP and VXI-11 and times out on a raw socket, unless it sets line
  endings.
- The trial's solver accepted an unsettled answer (50 ohm in series at 150 mA); the branch fixes it.
- To decide: `instrument_channel: CH1` is refused though our examples use it; an `ac_voltage` connection reads DC
  volts; two supplies both in current limit are untested; two roles of one class report the same serial number.
- With `pyvisa-py` installed, `testerkit discover` searches the network and leaks sockets.
- `scpi-sim` has no public hook for current readings and no electronic load.
- Whether NI-VISA accepts the HiSLIP address with a port in it is not known.

## Prior art looked at

`scpi-sim` (instruments that share wiring; two months old, one main author), `pyvisa-sim` (scripted answers, no
link between instruments), NI simulated devices (a fixed noisy sine wave), `sinstruments`, `lewis`, `tickit`,
PySpice, virtual testers for chips. FMI, a standard for exchanging simulation models, was not looked into.

## The trial's files, as run

In `~/sim-bench-trial` on the owner's machine; copied here because that folder is not in git. Needs `scpi-sim`
0.8.0, `pyvisa-py` and TesterKit.

### `CRITERIA.md`

~~~text
# Does scpi-sim fit TesterKit's general needs? (written before running anything, 2026-12-22)

An experiment, not a build. "No" is a valid result.

Two candidates: (S) scpi-sim as shipped, using only its documented extension points;
(I) only its instrument side, with our own wiring taken from a fixture file.

| # | Need | Passes when |
|---|---|---|
| 1 | Part whose output depends on load (LP2985 dropout) | within 1 mV of the part model at 1, 10, 50, 150 mA |
| 2 | Current in a pin (ground current, series meter) | within 1 % of the part model at each load |
| 3 | Bad contact at a pin | LP-030 reads 179.2 mV good, 203.2 mV with 0.16 ohm (+-0.5 mV), set while running |
| 4 | Bad lead is different from bad contact | the input meter sees the lead's drop, not the contact's |
| 5 | A second, different part (buck converter) with no change to wiring code | input current follows output power |
| 6 | Wiring comes from a normal fixture file | loads through TesterKit's own loader, no extra keys |
| 7 | Switched wiring (`route:`) and two sites | reads only with its relay closed; sites are independent |
| 8 | Real drivers, unchanged | PyMeasure drivers work over VISA |
| 9 | Instruments it lacks | electronic load in under ~60 lines, documented API only |
| 10 | Non-SCPI instrument | a vendor-style Python driver reads the same bench |
| 11 | Never hangs or gives a wrong value quietly | wrong command, overload, unwired channel, part-model error |
| 12 | Cheap | start under 1 s, reading under 10 ms, no leaked threads after 50 starts |
| 13 | Safe to install next to users' tests | its pytest plugin changes nothing for tests that don't use it |

Verdict rule: S or I is adopted only if every row passes; a row we could fix by writing
our own code counts against it, with the size of that code stated.
~~~

### `FINDINGS.md`

~~~text
# Findings, 2026-12-22 (criteria in CRITERIA.md)

Verdict by the rule set beforehand: scpi-sim does NOT fit our general needs as shipped.
Its instrument side does, joined to our own wiring, but rows 2 and 9 needed our code.

- As shipped (stock.py): dropout stayed 1 mV with 150 mA drawn (should be 180), ground/series current
  is a fixed number, a series lead cannot be expressed; all with no error. Rows 1, 2, 3, 4 fail.
- Instrument side only (trial.py, wire.py, e2e.sh): every measured row passes. Our code: engine.py 37 lines,
  scpi_side.py 63 lines including a 30-line electronic load.
- Row 2 replaces a private method (`_input`): no documented hook for current. Upstream change is small.
  The supply's settings are read from `_channels`, also private.
- PyMeasure's E36312A and 34401A drivers work unchanged; 0.2 ms per reading; no thread leak.
- Profiles caught two real mistakes in my driver/wiring: `OUTP1 ON` and 16 V on a 6 V channel.
- A part-model error reaches the driver as a timeout; the reason is only in SYST:ERR?.
- An unconnected meter reads 0.0 V, not an error.
- Fixture file: loads with no new keys. A supply and a meter on one pin cannot both say dc_voltage, so
  drive/read comes from the instrument type.
- TesterKit records these runs as real instruments: nothing marks them simulated.
- Not tested: Windows, scopes, AC/RF, two supplies both in current limit, vendor (non-SCPI) drivers beyond a stub.
~~~

### `parts_models.py`

~~~python
"""What a user would write: how the pins behave. No instruments, no wiring.

behave(volts, demand): volts at each driven pin, amps each load asks for at each loaded pin
-> (volts at each output pin, amps INTO the part at each pin; negative = delivered)
"""
import random
LOADS = (0.0, 0.001, 0.01, 0.05, 0.15)

def interp(x, ys):
    for a, b, p, q in zip(LOADS, LOADS[1:], ys, ys[1:]):
        if x <= b:
            return p + (q - p) * (x - a) / (b - a)
    return ys[-1]

class LP2985:
    outputs = ("VOUT",)
    def __init__(self, serial=None):
        self.vnom, self.drop, self.ign = 3.3, 1.0, 1.0
        if serial:  # the dry run's hidden per-unit spread, so LP-030 is the same unit
            r = random.Random(serial); tol = r.gauss(0, .0011); self.drop = r.gauss(1, .012); self.ign = r.gauss(1, .02)
            self.vnom *= 1 + max(-.003, min(.003, tol))
    def dropout(self, i): return interp(i, (0.001, 0.0115, 0.098, 0.120, 0.180)) * self.drop
    def ground(self, i): return interp(i, (69e-6, 78e-6, 175e-6, 380e-6, 765e-6)) * self.ign
    def behave(self, volts, demand):
        vin, en = volts.get("VIN", 0.0), volts.get("ON_OFF", 0.0)
        if vin < 2.2 or en < 0.85:
            q = 1.25e-6 if vin > 0 else 0.0
            return {"VOUT": 0.0}, {"VIN": q, "GND": -q, "VOUT": 0.0}
        i = demand.get("VOUT", 0.0); g = self.ground(i)
        v = min(self.vnom * (1 + 2e-5 * (vin - 4.3)), vin - self.dropout(i))
        return {"VOUT": v}, {"VIN": i + g, "GND": -g, "VOUT": -i}

class Buck:
    """A second, different shape: input current depends on output POWER."""
    outputs = ("TP_VOUT",)
    def behave(self, volts, demand):
        vin = volts.get("TP_VIN", 0.0)
        if vin < 4.0:
            return {"TP_VOUT": 0.0}, {"TP_VIN": 0.0, "TP_VOUT": 0.0}
        i = demand.get("TP_VOUT", 0.0)
        return {"TP_VOUT": 3.3}, {"TP_VIN": 3.3 * i / (0.9 * vin) + 0.002, "TP_VOUT": -i}
~~~

### `engine.py`

~~~python
"""Our side: pins, wiring and faults. Knows nothing about SCPI."""
import threading
class Unsolved(RuntimeError): pass
class SimBench:
    def __init__(self, connections, part):
        self.connections, self.part = connections, part   # name -> FixtureConnection
        self.drives, self.pulls, self.lead, self.contact = {}, {}, {}, {}
        self.closed = lambda role, channels: True
        self.lock = threading.RLock()
    def live(self, c): return c.route is None or self.closed(c.route.switch_role, c.route.channels)
    def solve(self, force=None):
        """Volts at each net (what a meter sees) and amps into each pin.
        force: one supply asks what it would deliver; the others then count as at their set voltage."""
        with self.lock:
            sup = {}
            for name, get in self.drives.items():
                c = self.connections[name]
                if self.live(c): sup[c.uut_pin] = (name, force[name] if force and name in force else get(bool(force)))
            ask = {}
            for name, get in self.pulls.items():
                c = self.connections[name]
                if self.live(c): ask[c.uut_pin] = ask.get(c.uut_pin, 0) + get()
            amps, last = {}, None
            for _ in range(200):
                net = {p: v - amps.get(p, 0) * self.lead.get(n, 0) for p, (n, v) in sup.items()}
                gnd = -amps.get("GND", 0) * self.contact.get("GND", 0)
                pin = {p: v - amps.get(p, 0) * self.contact.get(p, 0) - gnd for p, v in net.items()}
                out, new = self.part.behave(pin, ask)
                for p, v in out.items(): net[p] = v + gnd + new.get(p, 0) * self.contact.get(p, 0)
                key = {**net, **{("I", p): a for p, a in new.items()}}
                if last and max(abs(key[k] - last.get(k, 9)) for k in key) < 1e-9: return net, new
                last, amps = key, {p: (a + amps.get(p, a)) / 2 for p, a in new.items()}
            raise Unsolved("the part and wiring have no stable answer at these settings")
    def volts(self, name):
        c = self.connections[name]; return self.solve()[0].get(c.uut_pin, 0.0) if self.live(c) else 0.0
    def amps(self, name):
        c = self.connections[name]; return abs(self.solve()[1].get(c.uut_pin, 0.0)) if self.live(c) else 0.0
~~~

### `scpi_side.py`

~~~python
"""Joins scpi-sim's instruments to our bench. The only file that knows scpi-sim."""
from scpi_sim import Instrument, InstrumentServer, Multimeter, PowerSupply, scpi
from scpi_sim.instruments.mux import Multiplexer
from scpi_sim.errors import ScpiError
from scpi_sim.scpi.params import parse_bool, parse_number

class ElectronicLoad(Instrument):              # row 9: the one scpi-sim lacks
    model, serial = "ELOAD", "SIM00009"
    def __init__(self, *, channels=1, max_amps=10.0, serial=None):
        super().__init__(serial=serial); self.n, self.max_amps = channels, max_amps
        self.volts = [lambda: 0.0] * channels; self.reset()
    def reset(self): self.amps, self.on = [0.0] * self.n, [False] * self.n
    def _i(self, call):
        i = (call.suffixes[0] if call.suffixes and call.suffixes[0] else 1) - 1
        if not 0 <= i < self.n: raise ScpiError(-114)
        return i
    def drawn(self, i): return self.amps[i] if self.on[i] else 0.0
    @scpi("[SOURce#:]CURRent[:LEVel][:IMMediate]")
    def curr(self, call): self.amps[self._i(call)] = parse_number(call.arg(0), "A", minimum=0.0, maximum=self.max_amps, default=0.0)
    @scpi("[SOURce#:]CURRent[:LEVel][:IMMediate]?")
    def curr_q(self, call): return self.amps[self._i(call)]
    @scpi("INPut#[:STATe]")
    def inp(self, call): self.on[self._i(call)] = parse_bool(call.arg(0))
    @scpi("INPut#[:STATe]?")
    def inp_q(self, call): return self.on[self._i(call)]
    @scpi("MEASure:VOLTage[:DC]?")
    def mv(self, call): return self.volts[0]()
    @scpi("MEASure:CURRent[:DC]?")
    def mi(self, call): return self.drawn(0) if self.volts[0]() > 0 else 0.0

class _Seen:
    """What a meter's input or a supply's output is joined to."""
    def __init__(self, benches, role): self.at, self.role = benches, role
    def _one(self, amps):
        hit = [(b, n) for b in self.at for n, c in b.connections.items() if c.instrument_role == self.role and b.live(c)
               and ((c.function or "dc_voltage") == "dc_current") == amps]
        if len(hit) > 1: raise ScpiError(-221)     # two pins shorted through the switch
        return hit[0] if hit else None
    def volts(self): h = self._one(False); return h[0].volts(h[1]) if h else 0.0
    def amps(self): h = self._one(True); return h[0].amps(h[1]) if h else 0.0
    def ohms(self): raise ScpiError(-221)

def meter_input(self, function):               # not documented: scpi-sim has no current hook
    return float({"VOLT": self.source.volts, "CURR": self.source.amps, "RES": self.source.ohms}[function]())

def join(benches, instruments):
    for role, inst in instruments.items():
        if isinstance(inst, Multimeter):
            inst.source = _Seen(benches, role); inst._input = meter_input.__get__(inst)
        for b in benches:
            for name, c in b.connections.items():
                if c.instrument_role != role: continue
                ch = int(c.instrument_channel or 1)
                if isinstance(inst, PowerSupply):
                    b.drives[name] = lambda asked, i=inst, ch=ch: (i._channels[ch-1].volts * i._channels[ch-1].output) if asked else i.output(ch)[0]
                    class Draw:
                        def current(self, volts, b=b, name=name, pin=c.uut_pin): return b.solve({name: volts})[1].get(pin, 0.0)
                    inst.loads[ch - 1] = Draw()
                elif isinstance(inst, ElectronicLoad):
                    b.pulls[name] = lambda i=inst, ch=ch: i.drawn(ch - 1)
                    inst.volts[ch - 1] = lambda b=b, name=name: b.volts(name)
    for b in benches:
        b.closed = lambda role, channels: all(int(x) in instruments[role].closed for x in channels)
~~~

### `stock.py`

~~~python
"""Candidate S: scpi-sim as shipped, documented extension points only."""
from scpi_sim import Bench, Device
import parts_models as pm
MODEL = pm.LP2985()
class Ldo(Device):
    terminals = {"vin": "input", "en": "input", "vout": "output"}
    def current(self, t, volts):
        return MODEL.behave({"VIN": volts, "ON_OFF": 2.0}, {"VOUT": 0.0})[1]["VIN"] if t == "vin" else 0.0
    def voltage(self, t):   # nothing tells the part what its output delivers
        return MODEL.behave({"VIN": self.input_voltage("vin"), "ON_OFF": self.input_voltage("en")}, {"VOUT": 0.0})[0]["VOUT"]
BASE = {"instruments": {"psu": {"type": "psu", "port": 0, "channels": 2}, "dmm": {"type": "dmm", "port": 0, "noise": 0},
        "dmm_vin": {"type": "dmm", "port": 0, "noise": 0}},
        "devices": {"u1": {"class": "stock:Ldo"}},
        "wiring": ["psu.ch1 -> u1.vin", "psu.ch2 -> u1.en", "dmm_vin.input -> u1.vin", "dmm.input -> u1.vout"]}
def reading(ohms):
    cfg = {**BASE, "loads": {}, "wiring": list(BASE["wiring"])}
    if ohms: cfg["loads"] = {"rload": {"type": "resistor", "ohms": ohms}}; cfg["wiring"].append("rload -> u1.vout")
    with Bench.from_dict(cfg) as b:
        b.psu.process("SOUR1:VOLT 3.2;:SOUR1:CURR 1;:OUTP1 ON;:SOUR2:VOLT 2;:OUTP2 ON")
        vin, vout = float(b.dmm_vin.process("MEAS:VOLT?")), float(b.dmm.process("MEAS:VOLT?"))
        return vin - vout, float(b.psu.process("INST:NSEL 1;:MEAS:CURR?")), float(b.dmm.process("MEAS:CURR?")), b.psu.process("SYST:ERR?")
if __name__ == "__main__":
    print("150 mA dropout should be 0.180 V, supply current should be 0.1508 A")
    for ohms in (None, 20.13): print("load", ohms, "dropout %.4f  psu amps %.6f  meter amps %.4f  %s" % reading(ohms))
    try:
        cfg = {**BASE, "loads": {"lead": {"type": "resistor", "ohms": 0.16}}, "wiring": BASE["wiring"][1:] + ["psu.ch1 -> lead", "lead -> u1.vin"]}
        with Bench.from_dict(cfg) as b:
            b.psu.process("SOUR1:VOLT 3.2;:SOUR1:CURR 1;:OUTP1 ON"); print("resistor as a series lead -> supply reads", b.psu.process("OUTP1:MODE?;:MEAS:VOLT?;:MEAS:CURR?"), "(a short to ground, not a lead)")
    except Exception as e: print("series lead:", type(e).__name__, e)
~~~

### `trial.py`

~~~python
import time, threading, sys
from pathlib import Path
from testerkit.store import load_fixture
import parts_models as pm
from engine import SimBench
from scpi_side import *
def ok(row, text, good): print(f"{'PASS' if good else 'FAIL'}  {row:>2}  {text}")
def f(x): return float(x)
fx = load_fixture(Path("fixtures/ldo.yaml"))
def ldo(serial=None):
    b = SimBench(dict(fx.connections), pm.LP2985(serial))
    ins = {"psu": PowerSupply(channels=2), "eload": ElectronicLoad(), **{r: Multimeter(noise=0) for r in ("dmm", "dmm_vin", "dmm_gnd")}}
    join([b], ins); return b, ins
def setup(ins, vin, amps):
    ins["psu"].process(f"SOUR1:VOLT {vin};:SOUR1:CURR 1;:OUTP1 ON;:SOUR2:VOLT 2;:OUTP2 ON"); ins["eload"].process(f"CURR {amps};:INP ON")
def drop(ins): return f(ins["dmm_vin"].process("MEAS:VOLT?")) - f(ins["dmm"].process("MEAS:VOLT?"))
b, ins = ldo(); worst = wg = 0; m = b.part
for i in (.001, .01, .05, .15):
    setup(ins, 3.2, i); worst = max(worst, abs(drop(ins) - m.dropout(i)))
    setup(ins, 4.3, i); g = f(ins["dmm_gnd"].process("MEAS:CURR?")); wg = max(wg, abs(g / m.ground(i) - 1))
ok(1, f"dropout worst error {worst*1000:.4f} mV", worst < .001); ok(2, f"ground current worst error {wg*100:.4f} %", wg < .01)
b, ins = ldo("LP-030"); setup(ins, 3.2, .15); good = drop(ins); b.contact["VIN"] = .16; bad = drop(ins)
ok(3, f"LP-030 dropout {good*1000:.1f} mV good, {bad*1000:.1f} mV with a 0.16 ohm contact", abs(good-.1792)<5e-4 and abs(bad-.2032)<5e-4)
b.contact.clear(); b.lead["vin_supply"] = .16; vin = f(ins["dmm_vin"].process("MEAS:VOLT?"))
ok(4, f"0.16 ohm lead: meter sees VIN {vin:.4f} (3.2 set), dropout {drop(ins)*1000:.1f} mV", abs(vin-3.1759)<1e-3 and abs(drop(ins)-good)<5e-4)
b.lead.clear(); setup(ins, 4.3, .15); ins["psu"].process("SOUR1:CURR 0.05"); r = ins["psu"].process("OUTP1:MODE?;:MEAS:VOLT?;:MEAS:CURR?")
ok("4b", f"supply current limit below the load: {r}, VOUT {ins['dmm'].process('MEAS:VOLT?')}", r.startswith("CC"))
d = load_fixture(Path("fixtures/buck_routed.yaml")); bs = [SimBench(d.site_connections(i), pm.Buck()) for i in (0, 1)]
B = {"psu": PowerSupply(channels=2), "eload": ElectronicLoad(channels=2), "dmm": Multimeter(noise=0), "mux": Multiplexer()}; join(bs, B)
B["psu"].process("SOUR1:VOLT 5;:SOUR1:CURR 3;:OUTP1 ON;:SOUR2:VOLT 12;:SOUR2:CURR 3;:OUTP2 ON"); B["eload"].process("SOUR1:CURR 1;:INP1 ON;:SOUR2:CURR 2;:INP2 ON")
a1, a2 = (f(B["psu"].process(f"INST:NSEL {n};:MEAS:CURR?")) for n in (1, 2)); e1, e2 = 3.3/(.9*5)+.002, 6.6/(.9*12)+.002
ok(5, f"buck input current {a1:.4f}/{a2:.4f} A, expected {e1:.4f}/{e2:.4f}", abs(a1-e1)<1e-4 and abs(a2-e2)<1e-4)
rd = {}
for ch in (None, 101, 102, 103, 104):
    B["mux"].process("ROUT:OPEN:ALL" + (f";:ROUT:CLOS (@{ch})" if ch else "")); rd[ch] = f(B["dmm"].process("MEAS:VOLT?"))
B["mux"].process("ROUT:CLOS (@101:102)"); sh = B["dmm"].process("MEAS:VOLT?"), B["dmm"].process("SYST:ERR?")
ok(7, f"readings by relay {rd}; two relays closed: {sh}", list(rd.values()) == [0.0, 5.0, 3.3, 12.0, 3.3] and sh[0] is None)
b, ins = ldo(); setup(ins, 4.3, .01)
class VendorDaq:                                # row 10: a Python driver with no SCPI
    def read_analog(self, name): return b.volts(name)
ok(10, f"vendor-style driver reads VOUT {VendorDaq().read_analog('vout_sense'):.4f}", abs(VendorDaq().read_analog("vout_sense") - 3.3) < 1e-3)
r1 = ins["dmm"].process("MEAZ:VOLT?"), ins["dmm"].process("SYST:ERR?")
ins["psu"].process("SOUR1:VOLT 99"); r2 = ins["psu"].process("SYST:ERR?")
b.part.behave = lambda *a: 1/0; r3 = ins["dmm"].process("MEAS:VOLT?"), ins["dmm"].process("SYST:ERR?")
print("      11  wrong command", r1, "| out of range", r2, "| part model error", r3)
b, ins = ldo(); setup(ins, 3.2, .15); b.contact["VIN"] = 50; r = ins["dmm"].process("MEAS:VOLT?"), ins["dmm"].process("SYST:ERR?"); print("          impossible wiring (50 ohm at 150 mA)", r)
n = threading.active_count(); t = time.perf_counter()
for _ in range(50):
    _, ins = ldo(); ss = [InstrumentServer(i, port=0) for i in ins.values()]; [s.start() for s in ss]; [s.stop() for s in ss]
per = (time.perf_counter() - t) / 50; ok(12, f"start+stop of 5 instruments {per*1000:.1f} ms; threads before/after 50: {n}/{threading.active_count()}", per < 1 and threading.active_count() == n)
~~~

### `wire.py`

~~~python
import threading, time, gc, statistics as st
src = open("trial.py").read().split("b, ins = ldo(); worst")[0]; exec(src)
from scpi_sim import InstrumentServer
from scpi_sim.profiles import get_profile
for n in (50, 100):
    for _ in range(n):
        _, i0 = ldo(); ss = [InstrumentServer(i, port=0) for i in i0.values()]; [s.start() for s in ss]; [s.stop() for s in ss]
    print("after", n, "more starts: threads", threading.active_count(), [t.name for t in threading.enumerate()])
b = SimBench(dict(fx.connections), pm.LP2985())
ins = {"psu": get_profile("keysight-e36312a")(), "eload": ElectronicLoad(), "dmm": get_profile("agilent-34401a")(noise=0) , "dmm_vin": get_profile("keysight-34461a")(noise=0), "dmm_gnd": Multimeter(noise=0)}
join([b], ins); srv = {k: InstrumentServer(i, port=0) for k, i in ins.items()}; [s.start() for s in srv.values()]
addr = lambda k: f"TCPIP0::127.0.0.1::{srv[k].port}::SOCKET"
from pymeasure.instruments.keysight import KeysightE36312A
from pymeasure.instruments.hp import HP34401A
kw = dict(visa_library="@py", read_termination="\n", write_termination="\n", timeout=2000)
psu, dmm = KeysightE36312A(addr("psu"), **kw), HP34401A(addr("dmm"), **kw)
print("PyMeasure IDN:", psu.id, "|", dmm.id)
psu.ch_1.voltage_setpoint = 4.3; psu.ch_1.current_limit = 1; psu.ch_1.output_enabled = True
psu.ch_2.voltage_setpoint = 2.0; psu.ch_2.output_enabled = True; ins["eload"].process("CURR 0.15;:INP ON")
print("PyMeasure: supply", psu.ch_1.voltage, "V", psu.ch_1.current, "A; meter", end=" ")
dmm.function_ = "DCV"; print(dmm.reading, "V; supply error queue:", ins["psu"].process("SYST:ERR?"), "meter:", ins["dmm"].process("SYST:ERR?"))
ts = []
for _ in range(300): t = time.perf_counter(); dmm.reading; ts.append((time.perf_counter() - t) * 1000)
print(f"reading over VISA: median {st.median(ts):.2f} ms, worst {max(ts):.1f} ms")
import pyvisa
r = pyvisa.ResourceManager("@py").open_resource(addr("dmm_vin"), read_termination="\n", write_termination="\n", timeout=1000)
b.part.behave = lambda *a: 1/0
t = time.perf_counter()
try: print(r.query("MEAS:VOLT?"))
except Exception as e: print(f"part model error, as the driver sees it: {type(e).__name__} after {time.perf_counter()-t:.1f} s: {e}; then SYST:ERR? ->", r.query("SYST:ERR?"))
[s.stop() for s in srv.values()]
~~~

### `addr.py`

~~~python
"""Do drivers connect with ONLY an address, as TesterKit gives them? Tries each address form scpi-sim offers."""
import time, warnings; warnings.simplefilter("ignore")
from scpi_sim import InstrumentServer, Multimeter
from scpi_sim.hislip import HislipServer
from scpi_sim.vxi11 import Vxi11Server
from scpi_sim.profiles import get_profile
from scpi_side import ElectronicLoad
from pymeasure.instruments.keysight import KeysightE36312A
from pymeasure.instruments.hp import HP34401A
import pyvisa; print("default VISA library:", pyvisa.ResourceManager())
ins = {"psu": get_profile("keysight-e36312a")(), "dmm": get_profile("agilent-34401a")(noise=0), "eload": ElectronicLoad()}
h = HislipServer(ins, host="127.0.0.1", port=0); h.start(); v = Vxi11Server(ins, host="127.0.0.1", port=0); v.start()
s = {k: InstrumentServer(i, port=0) for k, i in ins.items()}; [x.start() for x in s.values()]
forms = {"socket": lambda n: f"TCPIP0::127.0.0.1::{s[n].port}::SOCKET", "hislip": lambda n: f"TCPIP0::127.0.0.1::hislip_{n},{h.port}::INSTR", "vxi11": lambda n: f"TCPIP0::127.0.0.1,{v.port}::{n}::INSTR"}
def plain(a):
    r = pyvisa.ResourceManager().open_resource(a); r.timeout = 1500; x = r.query("*IDN?").strip(); r.close(); return x
for f, a in forms.items():
    for label, fn in (("PyMeasure supply", lambda: KeysightE36312A(a("psu")).id), ("PyMeasure meter", lambda: HP34401A(a("dmm")).id), ("plain PyVISA load", lambda: plain(a("eload")))):
        t = time.perf_counter()
        try: r = "OK   " + str(fn())[:50]
        except Exception as e: r = f"FAIL {type(e).__name__}: {str(e)[:70]}"
        print(f"{f:7} {label:18} {r}  ({time.perf_counter()-t:.1f} s)")
for x in (h, v, *s.values()): x.stop()
~~~

### `fmt.py`

~~~python
"""Can one function shape, pins[pin][function] -> same, serve four unlike parts with one runner and no special rules?"""
import math, traceback; from pathlib import Path
from testerkit.store import load_fixture
D = (0.001, 0.0115, 0.098, 0.12, 0.18); G = (69e-6, 78e-6, 175e-6, 380e-6, 765e-6)
import parts_models as pm
def lp2985(p):
    vin, en, i = p["VIN"]["dc_voltage"], p["ON_OFF"]["dc_voltage"], p["VOUT"]["dc_current"]
    if vin < 2.2 or en < .85: return {"VOUT": {"dc_voltage": 0.0}, "VIN": {"dc_current": 1.25e-6}}
    return {"VOUT": {"dc_voltage": min(3.3, vin - pm.interp(i, D))}, "VIN": {"dc_current": i + pm.interp(i, G)}}
def buck(p):
    vin, i = p["TP_VIN"]["dc_voltage"], p["TP_VOUT"]["dc_current"]
    return {"TP_VOUT": {"dc_voltage": 3.3}, "TP_VIN": {"dc_current": 3.3*i/(.9*vin)+.002}}
def rf_amp(p):
    rf = p["RF_IN"]["rf_cw"]; on = p["VCC"]["dc_voltage"] > 4.5
    return {"RF_OUT": {"rf_cw": {"frequency": rf["frequency"], "power": min(rf["power"] + (20 if on else -30), 18)}}, "VCC": {"dc_current": .08 if on else 0.0}}
def thermistor(p):
    t = p["T1"]["temperature"] + 273.15
    return {"T1": {"resistance": 1e4*math.exp(3950*(1/t - 1/298.15))}}
def run(name, model, applied, want):
    try:
        out = model(applied); bad = [(w, out.get(w[0], {}).get(w[1])) for w in want if w[1] not in out.get(w[0], {})]
        print(f"  {name:34}", "missing "+str(bad) if bad else {f"{a}.{b}": out[a][b] for a, b in want})
    except Exception as e: print(f"  {name:34} FAILS {type(e).__name__}: {e}")
print("1. shape holds when everything is applied")
run("LP2985 dropout", lp2985, {"VIN": {"dc_voltage": 3.2}, "ON_OFF": {"dc_voltage": 2}, "VOUT": {"dc_current": .15}}, [("VOUT","dc_voltage"),("VIN","dc_current")])
run("buck", buck, {"TP_VIN": {"dc_voltage": 5}, "TP_VOUT": {"dc_current": 1}}, [("TP_VOUT","dc_voltage"),("TP_VIN","dc_current")])
run("RF amp", rf_amp, {"VCC": {"dc_voltage": 5}, "RF_IN": {"rf_cw": {"frequency": 1e9, "power": -10}}}, [("RF_OUT","rf_cw"),("VCC","dc_current")])
run("thermistor", thermistor, {"T1": {"temperature": 85}}, [("T1","resistance")])
print("2. one source missing or switched off")
run("LP2985, no load wired", lp2985, {"VIN": {"dc_voltage": 4.3}, "ON_OFF": {"dc_voltage": 2}}, [("VOUT","dc_voltage")])
run("buck, supply off (0 V)", buck, {"TP_VIN": {"dc_voltage": 0}, "TP_VOUT": {"dc_current": 1}}, [("TP_VOUT","dc_voltage")])
run("RF amp, generator off", rf_amp, {"VCC": {"dc_voltage": 5}, "RF_IN": {}}, [("RF_OUT","rf_cw")])
run("thermistor, no chamber", thermistor, {}, [("T1","resistance")])
print("3. asked for something the model leaves out")
run("LP2985 output ripple", lp2985, {"VIN": {"dc_voltage": 4.3}, "ON_OFF": {"dc_voltage": 2}, "VOUT": {"dc_current": .1}}, [("VOUT","ac_voltage")])
print("4. do normal fixture files give a pin and a function for every connection?")
for f in sorted(Path("fmt").glob("*.yaml")):
    try:
        d = load_fixture(f); print(f"  {f.name:18}", {k: (c.uut_pin, c.function and c.function.value) for k, c in d.connections.items() if not (c.uut_pin and c.function)} or "all have both")
    except Exception as e: print(f"  {f.name:18} refused: {str(e)[:150]}")
~~~

### `fixtures/ldo.yaml`

~~~yaml
name: LP2985 bench fixture
connections:
  vin_supply:   {uut_pin: VIN,    instrument_role: psu,     instrument_channel: "1"}
  vin_sense:    {uut_pin: VIN,    instrument_role: dmm_vin, function: dc_voltage}
  enable:       {uut_pin: ON_OFF, instrument_role: psu,     instrument_channel: "2"}
  vout_load:    {uut_pin: VOUT,   instrument_role: eload,   instrument_channel: "1"}
  vout_sense:   {uut_pin: VOUT,   instrument_role: dmm,     function: dc_voltage}
  gnd_current:  {uut_pin: GND,    instrument_role: dmm_gnd, function: dc_current}
~~~

### `fixtures/buck_routed.yaml`

~~~yaml
name: Buck, one meter switched between pins, two sites
connections:
  vin:       {uut_pin: TP_VIN,  instrument_role: psu,   instrument_channel: "1"}
  load:      {uut_pin: TP_VOUT, instrument_role: eload, instrument_channel: "1"}
  vin_read:  {uut_pin: TP_VIN,  instrument_role: dmm, function: dc_voltage, route: {switch_role: mux, channels: ["101"]}}
  vout_read: {uut_pin: TP_VOUT, instrument_role: dmm, function: dc_voltage, route: {switch_role: mux, channels: ["102"]}}
sites:
  - name: left
  - name: right
    connections:
      vin:       {instrument_channel: "2"}
      load:      {instrument_channel: "2"}
      vin_read:  {route: {switch_role: mux, channels: ["103"]}}
      vout_read: {route: {switch_role: mux, channels: ["104"]}}
~~~

### `fmt/ldo.yaml`

~~~yaml
name: ldo
connections:
  vin:  {uut_pin: VIN, instrument_role: psu, instrument_channel: "1"}
  vins: {uut_pin: VIN, instrument_role: dmm_vin, function: dc_voltage}
  en:   {uut_pin: ON_OFF, instrument_role: psu, instrument_channel: "2"}
  load: {uut_pin: VOUT, instrument_role: eload}
  out:  {uut_pin: VOUT, instrument_role: dmm, function: dc_voltage}
~~~

### `fmt/rf.yaml`

~~~yaml
name: rf amp
connections:
  vcc: {uut_pin: VCC, instrument_role: psu}
  drive: {uut_pin: RF_IN, instrument_role: siggen, function: rf_cw}
  out: {uut_pin: RF_OUT, instrument_role: analyzer, function: rf_cw}
~~~

### `fmt/therm_nopin.yaml`

~~~yaml
name: thermistor, chamber wired to no pin
connections:
  air: {instrument_role: chamber, function: temperature}
  r:   {uut_pin: T1, instrument_role: dmm, function: resistance}
~~~

### `fmt/spar.yaml`

~~~yaml
name: gain between two pins
connections:
  s21: {uut_pin: RF_IN, instrument_role: vna, instrument_channel: "1", function: s_parameters}
  s21b: {uut_pin: RF_OUT, instrument_role: vna, instrument_channel: "2", function: s_parameters}
~~~

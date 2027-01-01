# Instruments, stations and fixtures

**Y38 – The station says where, the instrument says who.** A station role gives the address; what
answers there reports its make, model and serial number, and that finds its calibration record.

**Y60 – Four words, one job each:** a **role** is the name a test asks for (`dmm`), a **type** is a
class of instrument, a **definition** is one model's file, an **asset** is one physical unit.

**Y46, Y156, Y163 – Roles bind by name.** When names differ, a step's `roles:` translates a test's
name into the sequence's, and the profile's `roles:` translates the sequence's into the station's.
It holds for everything the step uses.

**Y40, Y135 – Users bring their own drivers.** TesterKit wraps drivers from any library and never
sends vendor commands of its own.

## Identity and calibration

**Y41, Y257 – Only a clear mismatch stops a run,** in every phase: a full identity (make and model)
that differs from the station file. Anything unclear runs with a warning. *Why:* a run is never
stopped on a guess about a driver; the stricter rule blocked four of six ordinary drivers.
*Replaces Y239 and Y250.*

**Y198, Y218 (42) – What the chosen tests use is connected and checked before step 1,** and only
that. An instrument looked up by name inside a test is checked at first use. *Why (owner):* "I don't
like the surprise of a step ending a run perhaps hours into it". The rest of the bench may be off.

**Y262 – A value that can never be right is refused everywhere:** by the editors, by `testerkit validate`
and by a run before it starts, with the same message. For example a range that starts above its end, a
negative accuracy, a switch channel the switch does not have, a negative wait. *Why:* a mistake typed
into a file must not pass unseen. Limits: #86.

**Y84 – A calibration date the driver reports is used** (`cal_due`); nothing is asked of a driver that
has none.

**Y226 – An instrument name in both `conftest.py` and the station is an error,** before anything
connects. *Why:* the test would silently use the other one.

**Y302 – The same holds for a fixture in a test file or a test class,** also one that takes the station's
instrument: `def dmm(dmm):`. The message shows the form that works: `def my_dmm(dmm):`. *Why (owner):*
"sequences and config override tests and bad things happen when the test masks settings". A replacement
hides the station's meter. A wrapper with the same name is skipped without a message when a step points
`dmm` at another role; with its own name it sets up whichever meter it gets. *Completes Y226.*

**Y61, Y177, Y182 – Hardware that reports its serial is not asked about.** The unit's or fixture's
driver connects first. A serial also given must match, or the run stops.

**Y178 – A part number the unit reports checks the chosen part;** it never chooses it.

## Stations

**Y63, Y167 – `base:` links designs only.** A second bench of the same design is an asset record, not
another station file. A design with no addresses that others build on cannot be selected.

**Y323 – A second bench states the address of every instrument.** If its asset leaves out a role that has a
`resource_name` in the station file, the run stops before the first test, and `validate` reports it. An
entry that is the same on both benches, such as an alias, is written in both. An asset for the station
file's own bench (same `hostname`) need not repeat it. It holds for `testerkit.connect()` too, which
chooses the station as a run does. *Why:* the test controlled the other bench's supply,
without a message. A warning would come after it.

**Y62, Y189 – Facts about one bench live in the project's files,** never in a file for the whole
machine. The station is found by hostname; `--station` overrides.

**Y96 – "The only one there is" is used for hardware,** and announced. With a second file it becomes
an error that lists them. *Why:* adding a file must not change the answer silently.

**Y171 – The generic instrument definitions are templates to copy.** TesterKit ships no vendor
definitions, and `base:` works only within the project.

## Fixtures

**Y67, Y139 – A step needs a fixture only when its test asks for wiring** (pins or connections). A
limit from the part never needs one.

**Y121 – One connection per pin and function.** Two that could both serve are an error.

**Y122 – A site states only what differs** from the fixture's shared connections.

**Y69 – A fixture says which parts and stations it fits.** The instruments it needs follow from its
connections.

**Y293 – A test can start from an instrument, a UUT pin, a wire or a spec, and the last three give the
same object.** `dmm` gives the instrument itself, from the user's own pytest fixture or the station.
`pins["VOUT"]`, `connections["vout_measure"]` and a loop over `connections` give a connection, with its
`instrument` and `instrument_channel`. A name works without listing it in a step, and so does `for_characteristic("rail_3v3")` (Y393). A pin with two
connections is an error that lists them. `pins.channel()` goes away. The test passes the channel to the
driver; TesterKit never fills it in, and warns where it can see that the driver used another channel than
the wired one. *Why (owner):* "They're all different ways of thinking about the test and require different
levels of setup and station/sequence/test coupling". With one object, going from one way to the next
changes how the wire is found, not the line that measures. An exception to Y49, which leaves changes to
test code for later: it breaks tests, so it comes before 0.8.0. The five forms, for teaching:
[ways to reach an instrument](../teaching/ways-to-reach-an-instrument.md).

**Y400 – `connections` takes what its step lists.** A test that takes `connections` reserves and
connects, before it starts, only the instruments of what its step lists (`characteristics:` or
`connections:`, from the step, a marker, a class or a profile), as a test that takes `context` does.
With nothing listed, or a listed name that can't be read before the test, it takes all of the site's
connections: never less than the step may need. A lookup of an unlisted connection takes its instrument
at first use and doesn't wait; the error says to take the instrument as an argument. `pins`, `routes` and `fixture_manager` still
take all. *Amends* the rule of #101 that `connections` always takes all of the site's connections.
*Why:* tests use `connections` (Y394), and taking all would reserve and connect unused instruments
(Y393). *Considered:* keep taking everything; docs with `context.connections`. *Owner:* yes,
2026-12-30.

**Y404 – A loop over a characteristic gives only connections of its function,** in a plain loop and in
`for_characteristic`, also when the test or step lists the connections itself. A connection without
`function` fits any (a current measured with a voltmeter across a resistor: leave `function` off). A
listed connection of another function is left out of the loop, without an error. Where none of the listed
ones fits, the loop is an error that names both, at that call and before anything is measured (also `len`,
`values`, `keys` and `bool`); not before the first step, since whether a test loops can't be known.
`validate` warns there and is never an error for it. A connection taken by name stays as it is: a supply
listed to be switched on, or meters read for a calculated value. *Why:* 3.3 V was saved as 3.3 mA and
passed, where the same test without the list stopped. No known test relies on it, so there is no
transition. *Owner:* yes, 2026-12-30.

**Y295 – A reading names its connection with `connection=`,** in `verify` and `measure`:
`verify("v_out", reading, connection=vout)`. It is then saved with the pin, instrument and channel, as in a
loop. It is optional; without it, a reading outside a loop is saved without a pin. In a loop, the loop's
connection is used unless the call names another. *Why:* the call gets only a number, and taking the
connection looked up last would save the wrong pin as soon as a test looks up two. *Completes Y293.*

**Y296 – A listed connection that the test never uses gives a warning; the outcome is unchanged.** It
counts for `connections:` and `characteristics:` on a step or a marker. A loop, a lookup by pin or name,
and `connection=` count as using it. A limit linked to the part asks for no connection (Y139) and lists none (Y393). *Why:* the
error came after the readings were taken and judged, adding a fixture file broke working tests, and
people wrote empty loops to avoid it. Same rule as an unused limit (Y288). Accepted: a test that reads
one of a characteristic's eight pins with the instrument itself gets no message.

**Y314 – Every loop over the connections visits every connection,** also the second one in a test, and a
loop over one saved selection. *Why:* the second loop ran zero times, so its checks were skipped and the
test passed. A loop that works as any list in Python needs no rule to learn. *Completes Y233.*

**Y313 – In matching, one meter may serve several readings, and the result says how it gets to them.**
With a switch in the station the result names it. Without one it says that someone has to move the probe
during the test; the station is still `compatible`. A supply channel serves one input. *Why (owner):* "To use
a multimeter on two test points through automation you'd need a switch/mux", and "some tests might have an
operator manually move a test probe". Counting a meter once made the usual bench look incomplete. The
station shows that a switch exists; only the fixture shows what is wired to it. *Not built yet: #138, #162.
Amended by Y397.*

**Y397 – A channel that sources serves everything asked of its pin:** it supplies the voltage, delivers
the current and reads both back, and an SMU channel measures there too. Pins of one `net` are one pin.
Different pins each need their own output. Meters are unchanged (Y313): a free meter is used before one
is shared, also at one pin, and a meter comes before a readback. *Considered:* keeping one job per output. *Why:*
example 06 asks 5 V and 0.05 A at `TP_VIN`, and a supply with one output was reported as missing the
voltage. *Owner: yes, 2026-12-30.*

**Y399 – In the match, the part's `temperature` and `humidity` are never compared with an instrument's
surroundings.** The part's are the unit's (in a chamber); what an instrument states under `conditions` or a
band's `when` is around the instrument. The match lists the instrument's range under `unchecked`, one line
per signal, also when the part gives 25 °C or none. A temperature that is measured, sourced or set (a signal
or `controls`) is compared, and so is every other name (Y22, Y168). *Follows from the decision:* all values
of a signal are compared in one temperature range, the widest whose bands cover them; bands of two ranges are
never mixed, since the instrument stands in one place; humidity the same. *Considered:* two names, such as
`ambient_temperature` for the instrument's; not chosen, because every instrument file would have to use it
and a forgotten one gives the wrong result again. *Known limit:* an instrument put in the chamber too is only
covered by that line. *Owner: yes, 2026-12-30.*

**Y123 – A wiring check is an ordinary step.** *Why (owner):* "anyone can write a step and not rely on
magic".

## Sharing and switches

**Y241 – An instrument is shared when more than one site uses it,** listed in the fixture or not.
*Not built, not for 0.8.0.* Until then the fixture lists a connection for it.

**Y218 (184), Y218 (189) – A step reserves what it takes, for the whole step, and never waits in the
middle of a test.** A sequence keeps what its `reserve:` names until its cleanup ends.
*Why:* two sites waiting for each other would hang. *Amended by Y294: a lookup waits if the test gives
it a `timeout`.*

**Y329 – A cleanup step that waits for an instrument says so at once:** which instrument, which run holds
it, and that `reserve:` keeps the instrument until cleanup has ended. The order stays: a run that is
stopping doesn't pass others that wait. *Why:* the output it would switch off stays on meanwhile, and
nobody was told. `reserve:` already closes the gap, and a priority can still be added later.

**Y294 – Nothing talks to an instrument unless it holds the reservation, and that includes connecting.**
- At run start each instrument is reserved, connected, identified and released, one at a time. A run
  waits for a busy one and says who has it.
- What a test takes as arguments is reserved before the test starts and kept for the whole step.
  `instruments` reserves the whole station.
- `instrument("dmm")`, in a test or a script, reserves only that instrument and stops at once if it is
  busy. In a test it is kept until the step ends, in a script until it disconnects. `timeout=30` waits up
  to 30 seconds and says for whom. `reserve=False` works outside the lock, at the program's own risk.
  Only a script may wait without a limit.
- A run stops, and says so, when the program that started it holds an instrument it needs.
- Connecting to a switch does not block another run's routes.

*Why:* in a trial with real processes on a simulated instrument with one reply buffer, a run that started
read and disturbed another run's measurement, and `instrument("dmm")` gave both runs wrong numbers with
no error. A lookup reserves one instrument, not the station, because only what is needed is limited
(Y218 (42)). Multi-site runs whose sites share instruments still refuse tests that take `instrument` or
`instruments`. Open: disconnecting at run end, how a run recognises that its starter holds an instrument,
and instruments that accept one connection only. *Not built yet: #150.*

**Y48, Y199 – A closed route belongs to the run that closed it.** Others wait; each run opens only its
own routes. Whoever talks to the switch protects it. *Why:* opening everything would cut another
site's power.

**Y322 – The call to an instrument closes the route, not the loop.** *Replaced by Y412 for 0.8.0.* Before every call TesterKit checks that
the route of the call's connection is closed. If not, it first opens the routes it closed itself that share
the instrument channel or a switch channel, then closes this one and waits for it to settle.
`connection.instrument` uses its own connection. A bare instrument uses the connection the loop is at, else
the only one the fixture has for its channel; where the channel can't be told, TesterKit doesn't guess.
**A route closed by hand,** with `routes` or the switch's driver, is never opened by TesterKit; if a call would need
that, it is an error naming both pins. There is no separate mode for a test that takes either. A
value saved for a pin whose route was never closed for a call is an error, checked at each save (the value
is kept; a value of another instrument names its own with `connection=`, Y295). An instrument wired only
through routes that a test calls while none of them is ever closed gives a warning at the end of the test.
Neither check looks at the names of a driver's methods: an error must not rest on a guess. Routes open after the test's own cleanup.
*Why (owner):* one single rule, after an audit of the scenarios; and "otherwise you're writing to a specific
topology". Accepted: with the supply already on, the switch closes under voltage; where the order matters,
use `routes`. Replaces Y319 and Y321, which were never built. *Not built yet: #271.*

**Y316 – An instrument that the fixture routes through is a switch, also without `type: switch`.** A test
that uses it directly follows the rules of Y48 and Y199, as routes already do without the word:
`open_all()` is refused while another run has a route closed, and taking the whole switch waits for other
runs' routes. *Why:* the fixture already says what the instrument is, so nobody has to say it twice.

**Y228 – `context.changed` remembers a value only if the test asked about it,** and forgets it when
the vector breaks right after the change.

**Y303 – A skipped vector makes `context.changed` forget the change too,** so the next vector sets the
value again. *Why:* the skip can come before the setting was made, and the next vectors were then
measured at the old temperature and saved with the new one. Setting once more than needed is harmless.
*Completes Y228.*

**Y412 – 0.8.0 has only explicit routes.** TesterKit closes a route only where the test says so. Using a
routed connection's instrument, or saving a reading for it, while the route isn't closed is an error.
*Why (owner):* the automatic switching was too complex for the speed 0.8.0 needs, and people are not
inconvenienced by a little more explicitness. Replaces Y322 for 0.8.0; automatic switching is designed
after 0.8.0 (#271).

**Y425 – The driver base classes are internal.** Shipped templates name none of them. *Why:* they are not
part of what users build on.

**Y438 – Calls to a driver are not recorded.** Channels hold what a test or script puts there. *Why:*
recording by method name guesses what a call means.

**Y439 – A route is closed and opened, on every surface:** `routes.close`, `routes.open`, `open_all`,
`closed_routes`. *Why:* "connect" also means the link to an instrument, and "activate" suggests driving
a signal.

**Y440 – A station has no `configure`.** *Why:* it sent nothing to the instrument.

**Y443 – `instrument.connected` is saved only for an instrument that connected.** A run lists only those.
Replaces the declared entry of Y42 and Y115. *Why:* the station file saved with the run says what the
station has.

**Y448 – TesterKit does nothing by itself about relays a killed run left closed when no test uses the
switch.** A run that does use the switch opens them, as before. *Why (owner):* a good sequence has a setup
step that puts the signals in a known state before testing starts.

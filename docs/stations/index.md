# Stations and instruments

Describe your bench and its instruments, so that tests use them by name.

## Prerequisites

Read [Tests](../tests/tests.md) first. Tests that create their instruments in code also hold the addresses, so a second bench needs other code.

## Terms

- **Station:** a test bench.
- **Role:** the name a test asks for, such as `dmm`.
- **Type:** a kind of instrument, such as multimeter.
- **Driver:** the Python class that talks to an instrument.
- **Definition:** the file that describes one model.
- **Asset:** the file for one physical item, such as one instrument with its serial number.

## Pages

- [Stations](stations.md): the bench, and how a run finds it.
  - [Set up a station](set-up-a-station.md): from a scan to a checked file.
- [Instruments](instruments.md): how a test gets an instrument.
- [Roles](roles.md): the names tests use.
- [Drivers](drivers.md): the Python classes that talk to instruments.
  - [Bring a driver](bring-a-driver.md): your own or a library's.
  - [What is recorded](recorded-calls.md): a driver call saves nothing by itself.
- [Addresses](addresses.md): how an instrument is reached.
  - [Find instruments](find-instruments.md): what this computer can see.
- [Identity checks](identity-checks.md): is it the right instrument?
- [Reservation](reservation.md): one instrument, several runs.
- [Mocks](mocks.md): objects that take the place of drivers and return the values you gave them.
  - [Run without hardware](run-without-hardware.md): test on any computer.
- [Instrument definitions](instrument-definitions.md): a model and what it can do.
  - [Write a definition](write-a-definition.md): from the datasheet to a file.
- [Capabilities](capabilities.md): what a model can measure or supply.
- [Matching](matching.md): can this bench test this part?
  - [Check a match](check-a-match.md): see what is missing.
- [Assets](assets.md): files for one physical item.
- [Calibration](calibration.md): due dates, and what happens after them.
  - [Track calibration](track-calibration.md): record the dates.

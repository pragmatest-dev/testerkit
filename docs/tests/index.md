# Tests

This topic is about writing tests: what a test can measure, record, repeat and ask.

## Before this topic

You have [installed TesterKit](../get-started/quickstart.md) and can run `pytest`. A plain pytest test reports whether it passed. The pages here show how a test also saves its readings, their limits and the conditions they were taken under.

## Pages

- [Tests](tests.md): what a test is, and what TesterKit saves of it.
  - [Write a test](write-a-test.md): judge a rail and leave the supply off.
- [Measurements](measurements.md): numbers saved with their outcome.
  - [Record a value](record-a-value.md): choose the function that fits a value.
- [Inputs and outputs](inputs-and-outputs.md): the conditions of a reading, and values without a limit.
- [Context](context.md): what a test can ask about the unit, the station and its limits.
- [Sweeps](sweeps.md): one test under several conditions.
  - [Sweep a condition](sweep-a-condition.md): check a rail over a range of input voltages.
- [Retries](retries.md): what happens when a test runs again.
  - [Retry a step](retry-a-step.md): set a retry in code, a sequence or a profile.
- [Prompts](prompts.md): questions to the operator.
  - [Ask the operator](ask-the-operator.md): ask in a sequence or in a test.
  - [Automatic answers](automatic-answers.md): run without an operator.
- [Waveforms](waveforms.md): traces, and the numbers judged from them.
  - [Capture a waveform](capture-a-waveform.md): save an oscilloscope trace and judge it.
- [Attach a file](attach-a-file.md): save a photo, a log or a vendor file with a run.
- [Stream a signal](stream-a-signal.md): record a signal continuously.
- [Program the board](program-the-board.md): load firmware as a step and check its version.
- [Debug a test](debug-a-test.md): stop a test and look around.

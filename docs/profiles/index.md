# Profiles and phases

This topic is about running the same tests in different situations, and what a run must meet for the stage of testing it is in.

## Before this topic

You have a [sequence](../sequences/sequences.md) that tests your product in one way. A second situation, such as the production line, can need other limits or input voltages. Without profiles, that can mean a second copy of the sequence, and every later change then has to be made in both.

## Pages

- [Profiles](profiles.md): what a profile is, and what it can change.
  - [Write a profile](write-a-profile.md): create one, override a step and run it.
- [Phases](phases.md): what a phase is, and why each run has one.
  - [Set up a phase](set-up-a-phase.md): declare a phase, choose its policies and select it.
- [Policies](policies.md): what a phase can require of every run, and what each policy prevents.
- [Rehearsals](rehearsals.md): try a production profile without saving the run as production.
- [Production setup](production-setup.md): what to set up so that runs count as production.

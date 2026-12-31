# Profiles

The Profiles screen shows what each profile runs and which limits apply to every step when you use it. Open it at `/profiles`.

![The Steps table of the profile production: for each step the test it runs, its description and its limits with the place that sets them](../_assets/operator-ui/profiles.png)

## Contents

The list has one row for each file in `profiles/`, with its **Phase**, **Sequence**, **Stations**, **Fixture** and the number of steps it changes. A file that doesn't load has the status [**Error**](tour.md#file-status).

A profile's own page has two tabs, **Overview** and [**Versions**](versions.md). **Overview** has:

- **Summary:** the same choices
- **Steps:** the whole sequence as the profile leaves it. Each limit names the layer it comes from, the place that sets it. In `rail_3v3 (profile): +/-1% from rail_3v3`, the first `rail_3v3` is the measurement, the second the part's [characteristic](../parts/characteristics.md), and the profile sets the limit. `(sequence default)` and `(step)` are set in the sequence. A limit the profile takes away is `(removed by profile)`. **State**, at the far right, says when a step is skipped, and by which layer.
- **Keys:** the steps that each entry under the profile's `steps:` applies to
- **Profile YAML:** the profile's own file

The steps table has no sweeps. When a profile changes one, you see it in **Profile YAML** only.

## Actions

- Press **New** to make a profile. Choose the sequence it is for and press **Create**. The new profile opens on its tab of that sequence's [editor](profile-editor.md#make-a-profile), and nothing is written until you press **Save**. With one sequence in the project, it is chosen already. With none, **New** can't be pressed: make a sequence on the [Sequences](sequences.md) screen first.
- Click a profile to open its page.
- Click **Edit** there to change the profile in the [profile editor](profile-editor.md). It is shown for a profile that names a sequence.
- Click **Launch Test** there to open the [Launch](launch.md) screen with this profile chosen. Nothing runs until you start it.

## Empty state

"No profiles configured." asks you to press **New**, or to add a file in `profiles/`.

## Related pages

- [Profile editor](profile-editor.md): make and change a profile.
- [Profiles](../profiles/profiles.md): what a profile is.
- [Setting precedence](../configuration/setting-precedence.md): which layer wins when several set the same value.
- `testerkit profile show <profile>` prints one profile as written.

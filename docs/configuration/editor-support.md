# Set up editor support

With this setup, your editor suggests the settings of TesterKit's YAML files and marks wrong ones while you type. You need a [project](projects.md) and, for the steps here, VS Code with Red Hat's [YAML extension](https://marketplace.visualstudio.com/items?itemName=redhat.vscode-yaml).

## Schemas

A schema is a file that lists the settings one kind of YAML file can have, and what each accepts. The editor needs one for each kind, and has to know which files it is for.

A project made with `testerkit init` has both for VS Code, in its `.vscode` folder. For another project, follow the next section.

For another editor, write the schemas to a folder:

```bash
testerkit schema export
```

```text
  schemas/instrument.schema.json
  schemas/part.schema.json
  schemas/station.schema.json
  schemas/fixture.schema.json
  schemas/asset.schema.json
  schemas/project.schema.json
  schemas/profile.schema.json
  schemas/sequence.schema.json

Exported 8 schema(s) to schemas/
```

Then assign each schema to its folder in the editor's settings: `station.schema.json` to `stations/`, and so on. `project.schema.json` is for `testerkit.yaml`.

## VS Code

`testerkit schema refresh` changes `.vscode/settings.json`. If the project has that file, look at it first:

- **If it has comments, remove them.** The command can't read a file with comments, and replaces everything in it.
- The command replaces `yaml.schemas` as a whole. Add your own entries again afterwards.

Then run it in the project folder:

```bash
testerkit schema refresh
```

```text
Refreshed 8 schema(s) in .vscode/schemas/
Updated .vscode/settings.json
```

The settings now assign a schema to each folder, here in part:

```json
{
  "yaml.schemas": {
    ".vscode/schemas/station.schema.json": [
      "stations/**/*.yaml"
    ]
  }
}
```

Open the project folder itself in VS Code, because these paths start there. To see that it works, add a line `stesp: []` to a sequence: the editor marks it as not allowed. Delete the line again.

**The editor also marks some correct files:**

- an instrument definition with [`base:`](base-definitions.md) that inherits its `manufacturer`, `model` or `type`, as missing them
- an entry set to `null` to [remove it](base-definitions.md#entry-removal) from a station, fixture, instrument definition or part
- a phase in `testerkit.yaml` with nothing under it

The editor doesn't check whether a name, such as a station's driver, exists. [`testerkit validate`](validation.md#validate-command) checks that, and accepts the files above.

## Schema updates

The schemas in the project stay as they were when TesterKit is upgraded. Run `testerkit schema refresh` again, with the same care for `settings.json`, or `testerkit schema export` for another editor. The schemas then match the installed version.

## Related pages

- [VS Code](../integrations/vs-code.md): run and debug tests in the editor.
- [Validation](validation.md): what TesterKit checks in the files, and how to read a message.

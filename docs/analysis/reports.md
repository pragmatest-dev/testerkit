# Reports

At the end you have a report of one [run](../runs/runs.md), the saved results of testing one unit once, as a file you can print or send. You need the ID of the run; [Find a run](find-a-run.md) shows how to get it.

## Report

The run here is of a 3.3 V power board, tested without real instruments. The start of its ID is enough:

```bash
testerkit show ec0b3300 -f html
```

```text
Report generated: report_ec0b3300.html
```

Open the file in a browser. It shows the unit, the run and the station, a summary, any [warnings](../data/events.md#warnings) of TesterKit, the measurements, the steps and the instruments. The times are in the computer's time zone, which the report names; `--utc` gives UTC.

- A measurement has its value and unit, its conditions, its limit and its outcome. The conditions are the inputs of its [vector](../data/data-model.md#vector), such as `vin=5`, followed by `retry 1` for a repeated attempt. A limit that nothing checked says `(not judged)`.
- Every step is listed with its outcome, its message and its observed values. A vector that did not start is listed after its step.
- A [mock instrument](../stations/mocks.md) has `(mock)` beside its role. Only the instruments that the run connected are listed; a run of 0.7 also lists the others, marked `not connected`.
- Each outcome has a colour, the same as on the [run page](../operator-ui/run-page.md), and its word beside it. `done` is grey, because nothing was judged. A grey outline marks a step that did not run.

Without `-o`, the report goes to the current folder. `-o out/` puts it in the folder `out`, and `-o board.html` gives it a name.

## Formats

| `-f` | Use |
|---|---|
| `html` | to read in a browser |
| `pdf` | to send or archive |
| `csv` | the measurements as a table, for a spreadsheet |
| `json` | the same facts, for a script |

The CSV report uses the same limit columns as the CSV export. For example,
if a reading must differ from 3.3 V, look for `3.3` in `limit_nominal` and
`NE` (not equal) in `limit_comparator`. A blank `limit_low` and `limit_high`
doesn't mean there was no limit.

`-f` always writes a file. For a script, `--json` prints what `-f json` writes to standard output and makes no file:

```bash
testerkit show ec0b3300 --json
```

It can't be combined with `-f` or `-o`.

PDF needs an extra package:

```bash
pip install "testerkit[pdf]"
```

[Export formats](../reference/export-formats.md) lists what each one holds. Other file formats, such as STDF, come from [exports](exports.md).

## Own template

For your own layout, put an HTML file in the folder `reports/templates` of your project. It is a [Jinja](https://jinja.palletsprojects.com/en/stable/templates/) template, a page with places that TesterKit fills in:

```html
<!-- reports/templates/certificate.html -->
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Test certificate {{ data.uut_serial_number }}</title>
<style>
  @page { size: A4; margin: 20mm; }
  body { font-family: sans-serif; }
  td, th { border: 1px solid #999; padding: 4px 8px; text-align: left; }
  table { border-collapse: collapse; }
</style>
</head>
<body>
<h1>Test certificate</h1>
<p>Unit {{ data.uut_serial_number }}, part {{ data.uut_part_number }}: <strong>{{ data.outcome }}</strong></p>
<p>Tested {{ data.started_at | fmt_dt }}, {{ report_tz }}</p>
<table>
<tr><th>Measurement</th><th>Value</th><th>Unit</th><th>Conditions</th><th>Outcome</th></tr>
{% for m in data.measurements %}
<tr>
  <td>{{ m.measurement_name }}</td>
  <td>{{ m.value | fmt_value }}</td>
  <td>{{ m.unit }}</td>
  <td>{% for name, value in m.inputs.items() %}{{ name }} = {{ value }} {% endfor %}</td>
  <td>{{ m.outcome }}</td>
</tr>
{% endfor %}
</table>
</body>
</html>
```

`-t` names the template, without `.html`. Run the command in the project folder:

```bash
testerkit show ec0b3300 -f html -t certificate
```

`data` is the run, and `report_tz` is the time zone of the times. `fmt_dt` writes a time and `fmt_value` a number. [Report fields](../reference/export-formats.md#report-fields) lists the names in `data`.

A template called `default.html` replaces the built-in one, so you don't need `-t`. The option works for HTML and PDF; CSV and JSON ignore it. If the name is wrong, the command stops with a Python error whose last line lists the places it looked in:

```text
FileNotFoundError: Template 'nope' not found. Searched: reports/templates/nope.html, …
```

## Printing

Print the HTML file from the browser, or make a PDF with the same template:

```bash
testerkit show ec0b3300 -f pdf -t certificate
```

`@page` in the template sets the paper size and the margins.

## Related pages

- [Exports](exports.md): get a run out for another program.
- [Extension points](../integrations/extension-points.md): the other places where your code can join in.
- [Run page](../operator-ui/run-page.md): the same run on a screen.

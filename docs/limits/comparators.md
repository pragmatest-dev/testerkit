# Comparators

A comparator is the rule a limit uses to compare a reading, such as `LT`, less than `high`. It is a field of the [limit](limits.md).

Without one, both ends of a limit are inside it. You need a comparator when a reading exactly at the end must fail, or when only one exact value may pass.

## Comparator

This limit fails an input current of exactly 0.3 A:

```yaml
# sequences/rail.yaml (under limits:)
i_in: {high: 0.3, unit: A, comparator: LT}
```

`i_in` is the name of the measurement in the test. The failure shows the rule as a sign:

```text
i_in = 0.3 A fails limit i_in < 0.3 A
```

| Comparator | Passes when the reading is | Uses |
|---|---|---|
| `GELE` | at least `low` and at most `high` | `low`, `high` |
| `GELT` | at least `low` and below `high` | `low`, `high` |
| `GTLE` | above `low` and at most `high` | `low`, `high` |
| `GTLT` | above `low` and below `high` | `low`, `high` |
| `LE` | at most `high` | `high` |
| `LT` | below `high` | `high` |
| `GE` | at least `low` | `low` |
| `GT` | above `low` | `low` |
| `EQ` | equal to `nominal` | `nominal` |
| `NE` | different from `nominal` | `nominal` |

The names join GT (greater than), GE (greater or equal), LT (less than) and LE (less or equal): the first pair of letters is for `low`, the second for `high`. Write them in capitals; `<=` and `le` are errors.

`NaN`, "not a number", fails with every comparator, also `NE`.

## Default

A limit with `low`, `high` or both uses `GELE` if you state no comparator. An end you leave out isn't checked.

A number as `nominal` alone is [an error](limits.md#limit-forms): write `comparator: EQ` to require exactly that value. A [text](#text-values) as `nominal` alone means `EQ` in a marker, sequence or profile.

## One-sided limits

For a limit with one end, state only that end:

```yaml
# sequences/rail.yaml (under limits:)
i_in: {high: 0.3, unit: A}
```

A reading of 0.042 A passes, and so does 0.3 A:

```text
Measurements:
  i_in: 0.042 A [passed]  limit <= 0.3
```

A one-sided limit accepts everything on its open side. Here a reading of -0.2 A passes too. Add `low: 0` if a negative current is a fault. Many instruments send [9.91E37](../tests/measurements.md#empty-readings) when they have no valid reading. With only `low`, it passes. Add a `high` if such a number would be wrong, and leave it out where "open" is a good result, as in an isolation test.

`LT` and `LE` accept only `high`, and `GT` and `GE` only `low`. The other end is an error. `{low: 0, high: 5, comparator: LE}` gives:

```text
comparator LE uses only 'high'; 'low' is not allowed.
  Fix: write {high: 5, comparator: LE}, or use GT/GE for a lower bound.
```

With a [tolerance](tolerances.md) or a limit [from the part](spec-limits.md), a one-sided comparator uses the matching end. `LE` on 3.3 V ± 2 % checks only the upper end, 3.366 V.

## Equality

`EQ` compares with `nominal`. It fits whole numbers, such as a hardware code read from the board:

```python
# tests/test_code.py
def test_hw_code(verify):
    code = 3  # replace with your read of the board
    verify("hw_code", code, limit={"nominal": 3, "comparator": "EQ"})
```

```text
Measurements:
  hw_code: 3 [passed]  limit == 3
```

The comparison is exact. A calculated value can differ from the number you wrote in its last digits: in Python, `0.1 + 0.2` is not equal to `0.3`. For a measured quantity, use `low` and `high` or a tolerance.

`EQ` and `NE` need a `nominal` and compare with nothing else. A limit such as `{low: 1, high: 2, comparator: EQ}` is [refused](limits.md#limit-forms), and so is a `low`, `high`, tolerance or [guardband](guardbands.md) beside `nominal`:

```text
`low` has no effect with comparator EQ, which compares with `nominal` only
  Fix: remove `low`
```

## Text values

`verify` takes only numbers. For a text, such as a firmware version `1.4.2`, it stops the test with an error:

```text
TypeError: verify('fw_version', ...): verify takes a number, not text ('1.4.2'). Check it with `assert`, or record it with `observe('fw_version', value)`.
```

A limit with text judges an operator's answer to a [prompt](../tests/prompts.md):

```yaml
# sequences/ask.yaml
steps:
  - name: led_color
    prompt:
      message: "Which color is the status LED?"
      prompt_type: choice
      choices: [green, red]
      limit: {nominal: green}
```

The answer `red` fails the step:

```text
led_color: answer 'red' is not as required (EQ 'green')
```

Only `EQ`, the default here, and `NE` compare text.

## Related pages

- [Limits](limits.md): what a limit is and where to write it.
- [Spec limits](spec-limits.md): one-sided checks on a part's specification.
- [Limit fields](../reference/limit-fields.md): every field of a limit.

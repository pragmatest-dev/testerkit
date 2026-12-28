"""``limits`` resolution.

* **Limit resolution** (:func:`resolve_limit_config`, :func:`resolve_limit`).
  Turn a typed :class:`MeasurementLimitConfig` into a concrete
  :class:`Limit` against a part context + vector params, including
  condition-indexed ``bands:`` with sibling-as-catch-all fallback. The one
  resolver: the pytest path and ``TestHarness`` both call it.

The schema is fully Pydantic-validated at YAML load — no hand-rolled
dispatch / parse / coerce layer. The resolver only walks typed objects.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_characteristic,
    get_active_limits,
    get_active_part_context,
    get_active_vector_params,
    get_current_context,
)
from testerkit.execution.limits import (
    _apply_guardband,
    band_gap_error,
    check_condition_names,
    check_limit_can_judge,
    derive_limit,
    evaluate_callable_limit,
    limit_in_unit,
    part_unit,
    unsupplied_name_error,
)
from testerkit.models.bounds import window_ends
from testerkit.models.capability import (
    describe_values,
    describe_when,
    select_band,
    unsupplied_when_name,
)
from testerkit.models.enums import Comparator
from testerkit.models.names_and_units import (
    check_units_meet,
    converted,
    project_names_and_units,
    resolve_unit,
)
from testerkit.models.part import band_in_unit
from testerkit.models.test_config import (
    Limit,
    MeasurementLimitConfig,
    inherit_band,
)


def _window_limit(
    cfg: MeasurementLimitConfig,
    nominal: float,
    *,
    unit: str,
    characteristic: str | None,
    spec_ref: str | None,
) -> Limit:
    """``nominal`` +/- the entry's tolerance, guardbanded by the entry's own margin.

    A one-sided comparator keeps only its own edge of the window.
    """
    comparator = cfg.comparator or Comparator.GELE
    low: float | None
    high: float | None
    low, high = window_ends(nominal, cfg.tolerance_pct, cfg.tolerance_abs)
    if comparator in (Comparator.LT, Comparator.LE):
        low = None
    elif comparator in (Comparator.GT, Comparator.GE):
        high = None
    low, high = _apply_guardband(low, high, cfg.guardband_pct, cfg.guardband_abs)
    return Limit(
        low=low,
        high=high,
        nominal=nominal,
        unit=unit,
        characteristic=characteristic,
        spec_ref=spec_ref,
        comparator=comparator,
    )


def _check_conditions(spec_ctx: Any, char_id: str, params: Mapping[str, Any]) -> None:
    """:func:`check_condition_names` for a characteristic of the run's part."""
    char = spec_ctx.part.characteristics[char_id]
    check_condition_names(char, params, char_id=char_id, part_id=spec_ctx.part.id)


def _check_band_names(
    name: str | None, cfg: MeasurementLimitConfig, params: Mapping[str, Any]
) -> None:
    """Every `when:` name of a limit's own bands is among *params*."""
    unsupplied = unsupplied_when_name(cfg.bands, params)
    if unsupplied is not None:
        raise unsupplied_name_error(
            unsupplied,
            field=f"limits.{name}.bands" if name else "bands",
            of=f"the limit of `{name}`" if name else "a limit",
            params=params,
            fix=f"give `{unsupplied}` as a param or sweep of the test, or correct the name "
            "in the limit",
        )


def check_limit_names(
    name: str, cfg: MeasurementLimitConfig, part: Any, supplied: Mapping[str, Any]
) -> None:
    """What can be said of one limit entry before the run: every `when:` name it judges by,
    its own bands' and those of the part characteristics it reads, is among *supplied*.

    Raises:
        ConfigError: one is not.
    """
    _check_band_names(name, cfg, supplied)
    if part:
        check_characteristic_units(name, cfg, part)
    for char_id in sorted(limit_characteristics(name, cfg)) if part else ():
        if char_id in part.characteristics:
            check_condition_names(
                part.characteristics[char_id], supplied, char_id=char_id, part_id=part.id
            )


def bare_tolerance_error(field: str | None = None) -> ConfigError:
    """A tolerance with nothing to be a tolerance of, as a run and the check say it."""
    return ConfigError(
        field=field,
        problem="the limit states a tolerance but no `nominal` and no `characteristic:`",
        fix="state `nominal`, name a `characteristic:`, or mark the test with "
        "`testerkit_characteristics`",
    )


def unknown_characteristic_error(part: Any, char_id: str, field: str | None = None) -> ConfigError:
    """A characteristic that *part* does not have, as a run and the check say it."""
    available = ", ".join(sorted(part.characteristics)) or "none"
    return ConfigError(
        field=field,
        problem=f"characteristic {char_id!r} is not on part {part.id!r}",
        fix=f"use one of the part's characteristics: {available}",
    )


def characteristics_read(
    name: str, cfg: MeasurementLimitConfig, params: Mapping[str, Any]
) -> set[str]:
    """The part characteristics whose bands judge measurement *name* at *params*: the band of
    the entry that holds there, else the entry's own fields."""
    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is None and cfg.bands and not cfg.has_direct_policy():
        return set()  # the entry itself has a gap there
    if band is None:
        return limit_characteristics(name, cfg.model_copy(update={"bands": []}))
    found = _band_characteristic(cfg, band)
    return set() if found is None else {found}


def callable_read(cfg: MeasurementLimitConfig, params: Mapping[str, Any]) -> str | None:
    """The ``callable:`` that a run calls for the entry at *params*; ``None`` when it calls
    none, or when *params* does not say which band holds."""
    wanted = {name for band in cfg.bands for name in band.when}
    if not wanted <= params.keys():
        return None
    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is None and cfg.bands and not cfg.has_direct_policy():
        return None
    single = cfg if band is None else inherit_band(cfg, band)
    if band is not None and _takes_an_end(single, cfg, band) and not band.characteristic:
        return cfg.callable  # the function gives the end that the band leaves out
    stated = (single.low, single.high, single.nominal, single.characteristic)
    return single.callable if all(value is None for value in stated) else None


def _part_characteristic(spec_ctx: Any, char_id: str, params: Mapping[str, Any]) -> Any:
    """The part's characteristic ``char_id``; a name the part lacks is a ``ConfigError``, and
    so is a condition name of its bands that *params* does not supply."""
    char = spec_ctx.part.characteristics.get(char_id)
    if char is None:
        raise unknown_characteristic_error(spec_ctx.part, char_id)
    _check_conditions(spec_ctx, char_id, params)
    return char


def _in_characteristic_unit(
    cfg: MeasurementLimitConfig, unit: str | None
) -> MeasurementLimitConfig:
    """The entry with its own amounts in the characteristic's `unit`, which the limit from the
    part is in (Y306).

    Raises:
        ConfigError: the entry's unit does not convert.
    """
    if not cfg.unit or not unit or cfg.unit == unit:
        return cfg
    names = project_names_and_units()
    _check_entry_unit(cfg, unit)
    update: dict[str, Any] = {
        key: converted(value, cfg.unit, unit, names)
        for key in ("tolerance_abs", "guardband_abs")
        if (value := getattr(cfg, key)) is not None
    }
    return cfg.model_copy(update=update | {"unit": None})


def _check_entry_unit(cfg: MeasurementLimitConfig, unit: str | None) -> None:
    """The unit of an entry that reads a characteristic in `unit` converts to it."""
    try:
        check_units_meet(cfg.unit, unit, project_names_and_units())
    except ConfigError as error:
        raise ConfigError(
            field="unit",
            problem=f"the limit is in {cfg.unit} and its characteristic in {unit}, which do "
            "not convert",
            fix=f"state the limit in {unit}, or a unit that differs from it only in the prefix",
        ) from error


def check_characteristic_units(name: str, cfg: MeasurementLimitConfig, part: Any) -> None:
    """Every unit of *cfg* that meets the unit of a characteristic of the part converts to it:
    of one that the entry or a band names, or takes its numbers from.

    Raises:
        ConfigError: one does not.
    """
    rows = [(cfg, False), *((row, True) for row in _with_bands(cfg)[1:])]
    named = {row.characteristic for row, _ in rows if isinstance(row.characteristic, str)}
    for char_id in sorted(named | limit_characteristics(name, cfg)):
        char = part.characteristics.get(char_id)
        if char is None:
            continue
        for row, is_band in rows:
            # From the part: every number, or the end that a band leaves out.
            from_part = row.low is None and row.high is None and row.nominal is None
            from_part = from_part or (is_band and bool(_missing_ends(row)))
            if row.characteristic == char_id or (row.characteristic is None and from_part):
                _check_entry_unit(row, char.unit)


def _tolerance_limit(
    cfg: MeasurementLimitConfig,
    char_id: str,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
) -> Limit:
    """Derive nominal +/- tolerance from the characteristic's band at ``params``."""
    char = _part_characteristic(spec_ctx, char_id, params)
    band = char.get_spec_at(dict(params))
    if band is None:
        raise band_gap_error(char, dict(params), char_id=char_id, part_id=spec_ctx.part.id)
    unit = part_unit(char, band)
    cfg = _in_characteristic_unit(cfg, unit)
    band = band_in_unit(band, char.unit)
    if not isinstance(band.nominal, (int, float)):
        raise ConfigError(
            problem=f"the spec band of characteristic {char_id!r} states no numeric `nominal`, "
            "so a tolerance has nothing to apply to",
            fix="give the band a `nominal:`, or state `nominal` on the limit",
        )
    return _window_limit(
        cfg,
        float(band.nominal),
        unit=unit or cfg.unit or "",
        characteristic=char_id,
        spec_ref=char_id,
    )


def _with_bands(entry: Limit | MeasurementLimitConfig) -> list[Limit | MeasurementLimitConfig]:
    if isinstance(entry, Limit):
        return [entry]
    return [entry, *(inherit_band(entry, band) for band in entry.bands)]


def limit_units(
    name: str,
    layers: Iterable[Limit | MeasurementLimitConfig | None],
    *,
    part: Any,
    params: Mapping[str, Any],
    test_char: str | None,
    named_char: str | None,
) -> tuple[dict[str, str], tuple[str, str] | None]:
    """Every unit that the limits of measurement `name` state, by its symbol (Y306), and apart
    from them the characteristic that the test checks with its unit, where that one counts.

    `layers` are the entries of the marker, the sequence, the step and the profile, the weakest
    first, the replaced ones too; a ``None`` (``null``) drops those beneath it. The limit
    they resolve to counts as the strongest of them. The part adds the unit of each
    characteristic that any of them names, else of the one `name` is. With neither, the one the
    test, the call or the loop names (`named_char`) counts, when its unit converts to one
    stated: another quantity is not a reading of it. `test_char` is what an entry without
    values takes, which another limit of the test may name.
    """
    found: set[str] = set()
    named: set[str] = set()
    for entry in layers:
        if entry is None:
            found.clear()
            named.clear()
            continue
        for row in _with_bands(entry):
            if row.unit:
                found.add(row.unit)
            char_id = (
                row.characteristic
                if isinstance(row, Limit)
                else _named_characteristic(row, test_char)
            )
            if isinstance(char_id, str):
                named.add(char_id)
    names = project_names_and_units()
    characteristics = {} if part is None else part.characteristics

    def unit_of(char_id: str) -> str | None:
        char = characteristics.get(char_id)
        return None if char is None else part_unit(char, char.get_spec_at(dict(params)))

    own = named or ({name} if name in characteristics else set())
    found.update(unit for char_id in own if (unit := unit_of(char_id)))
    stated = {resolve_unit(unit, names).symbol: unit for unit in found}
    if not own and named_char and (unit := unit_of(named_char)):
        kind = resolve_unit(unit, names)
        others = [resolve_unit(other, names) for other in stated]
        if any((o.quantity, o.base) == (kind.quantity, kind.base) for o in others):
            return stated, (named_char, unit)
    return stated, None


def check_one_unit(
    name: str,
    unit: str | None,
    value: Any,
    layers: Iterable[Limit | MeasurementLimitConfig | None],
    *,
    part: Any,
    params: Mapping[str, Any],
    test_char: str | None,
    named_char: str | None,
) -> None:
    """A reading that states no unit, under limits that state two, has none to take (Y306).
    With no reading there is nothing to take one for: that is its own error.

    Raises:
        ConfigError: it does.
    """
    if unit or value is None:
        return
    stated, checked = limit_units(
        name, layers, part=part, params=params, test_char=test_char, named_char=named_char
    )
    if checked is not None:
        char_id, char_unit = checked
        symbol = resolve_unit(char_unit, project_names_and_units()).symbol
        if len(stated) == 1 and symbol not in stated:
            raise ConfigError(
                problem=f"the limit of {name!r} is in {next(iter(stated.values()))}, the test "
                f"checks {char_id!r}, which is in {char_unit}, and the reading states no unit",
                fix="say the reading's unit with `unit=`",
            )
        stated[symbol] = char_unit
    if len(stated) > 1:
        raise ConfigError(
            problem=f"the limits of `{name}` state the units {' and '.join(sorted(stated))}, "
            "and the reading states none",
            fix="say the reading's unit with `unit=`, or state the same unit in every limit",
        )


def resolve_characteristic_limit(
    spec_ctx: Any, name: str, params: Mapping[str, Any]
) -> Limit | None:
    """The limit of the part characteristic called ``name`` at ``params``.

    The fallback for a measurement with no limit entry of its own, used by the
    pytest path and by ``TestHarness``. ``None`` when no part is loaded or the
    part has no characteristic of that name; a band gap is a ``ConfigError``.
    """
    if spec_ctx is None or name not in spec_ctx.part.characteristics:
        return None
    _check_conditions(spec_ctx, name, params)
    return derive_limit(
        spec_ctx.part.characteristics[name],
        conditions=dict(params),
        char_id=name,
        part_id=spec_ctx.part.id,
    )


def unjudging_band_note(name: str) -> str:
    """A sentence for a measurement whose part band states only ``nominal`` or ``typical``;
    empty when that is not why it has no limit."""
    spec_ctx = get_active_part_context()
    cfg = get_active_limits().get(name)
    if spec_ctx is None:
        if cfg is None:
            return ""
        params = dict(get_active_vector_params())
        band = select_band(cfg.bands, params) if cfg.bands else None
        if band is None:
            return ""
        state: dict[str, Any] = {
            "spec_ctx": None,
            "params": params,
            "test_char": get_active_characteristic(),
            "context": None,
        }
        if _with_ends_from_above(inherit_band(cfg, band), cfg, band, **state) is None:
            return "The band takes its other end from the part, and no part is loaded. "
        return ""
    char_id = name if cfg is None else _named_characteristic(cfg, get_active_characteristic())
    char = spec_ctx.part.characteristics.get(char_id or "")
    band = char.get_spec_at(dict(get_active_vector_params())) if char else None
    if band is None or not (band.low is None and band.high is None and band.accuracy is None):
        return ""
    states = " and ".join(
        f"`{key}`" for key in ("nominal", "typical") if getattr(band, key) is not None
    )
    if not states:
        return ""
    return (
        f"The band of characteristic {char_id!r} states only {states}, which judges nothing "
        "without a tolerance or an accuracy. "
    )


def _named_characteristic(cfg: MeasurementLimitConfig, test_char: str | None) -> str | None:
    """The characteristic an entry names, or takes from the test when it states no values."""
    states_own = any(v is not None for v in (cfg.low, cfg.high, cfg.nominal))
    return cfg.characteristic or (None if states_own or cfg.callable else test_char)


def _missing_ends(row: MeasurementLimitConfig) -> tuple[str, ...]:
    """The ends that the comparator of *row* reads and *row* does not have."""
    code = row.comparator.value if row.comparator else "GELE"
    read = {"LE": ("high",), "LT": ("high",), "GE": ("low",), "GT": ("low",)}
    if code in ("EQ", "NE") or row.tolerance_pct is not None or row.tolerance_abs is not None:
        return ()
    return tuple(end for end in read.get(code, ("low", "high")) if getattr(row, end) is None)


def _with_ends_from_above(
    row: MeasurementLimitConfig,
    entry: MeasurementLimitConfig,
    band: MeasurementLimitConfig,
    **state: Any,
) -> MeasurementLimitConfig | None:
    """A band with one end of its own, under an entry whose ends come from the part or from a
    function, takes the other end from there (Y307)."""
    if not _takes_an_end(row, entry, band):
        return row
    missing = _missing_ends(row)
    update: dict[str, Any] = {
        "guardband_pct": None,
        "guardband_abs": None,
        "comparator": row.comparator,
    }
    if band.characteristic:  # the band names its source; the entry's own values are not it
        update |= dict.fromkeys(("low", "high", "nominal", "callable"))
        update["characteristic"] = band.characteristic
    source = entry.model_copy(update=update)
    above = _resolve_single(source, **state)
    if above is None:
        # A part that is not loaded would give the other end, so one end alone judges nothing.
        named = _named_characteristic(source, state["test_char"])
        no_part = state["spec_ctx"] is None and named is not None and not source.callable
        return None if no_part else row
    above = limit_in_unit(above, row.unit)
    update: dict[str, Any] = {
        end: getattr(above, end) for end in missing if getattr(above, end) is not None
    }
    update["characteristic"] = row.characteristic or above.characteristic
    update["nominal"] = above.nominal if row.nominal is None else row.nominal
    update["unit"] = above.unit or None
    update["spec_ref"] = row.spec_ref or above.spec_ref
    merged = row.model_copy(update=update)
    merged._check_values()  # pyright: ignore[reportCallIssue]
    return merged


def _states_values(cfg: MeasurementLimitConfig) -> bool:
    return any(value is not None for value in (cfg.low, cfg.high, cfg.nominal))


def _takes_an_end(
    row: MeasurementLimitConfig, entry: MeasurementLimitConfig, band: MeasurementLimitConfig
) -> bool:
    """Whether *band* has one end of its own and takes the other from the part or function of
    its entry, or from the characteristic it names (Y307). *row* is the band with what it
    inherits."""
    if _states_values(entry) and not band.characteristic:
        return False  # the entry's own values, which *row* has already
    return bool(_missing_ends(row)) and (band.low, band.high) != (None, None)


def _band_characteristic(entry: MeasurementLimitConfig, band: MeasurementLimitConfig) -> str | None:
    """The characteristic that a band of *entry* reads; ``None`` when it has its own values."""
    row = inherit_band(entry, band)
    if _states_values(row) and not _takes_an_end(row, entry, band):
        return None
    return row.characteristic


def limit_characteristics(name: str, cfg: MeasurementLimitConfig) -> set[str]:
    """The part characteristics whose bands the limit entry of measurement *name* reads, as far
    as the entry alone says: the ones it or its bands name (unless they state their own
    values), and *name* itself for an entry that states nothing to judge by."""
    read = [_band_characteristic(cfg, band) for band in cfg.bands]
    if (not cfg.bands or cfg.has_direct_policy()) and not _states_values(cfg):
        read.append(cfg.characteristic)
    found = {char_id for char_id in read if char_id is not None}
    if not cfg.bands and not cfg.has_direct_policy():
        found.add(name)
    return found


def _resolve_single(
    cfg: MeasurementLimitConfig,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    test_char: str | None,
    context: Any,
) -> Limit | None:
    """Resolve one :class:`MeasurementLimitConfig` (no band recursion) to a concrete :class:`Limit`.

    What the entry states wins (Y22, Y79):

    * ``low`` / ``high`` → exactly those values (with the comparator); the
      test-wide characteristic is not consulted.
    * ``nominal`` + ``tolerance_pct`` / ``tolerance_abs`` → a window around
      that nominal.
    * ``nominal`` alone → judged as stated: a text with ``EQ``, a number with the ``EQ`` or
      ``NE`` that it has to state.
    * ``characteristic:`` (or, for an entry stating none of the above and no
      ``callable:``, the test-wide one) + ``tolerance_*`` → a window around the
      part characteristic's nominal at the active vector params.
    * ``characteristic:`` alone → the characteristic's spec band on the part.
    * ``callable:`` → the :class:`Limit` the callable returns.
    * Without a part loaded, a part-derived entry or an entry with no policy →
      ``None`` so the measurement records unchecked.

    With a part loaded, a ``characteristic:`` the part lacks, a band gap, a band
    without a numeric value, and a tolerance with nothing to apply to are each a
    :class:`ConfigError` of their own.

    The entry's own ``guardband_pct`` or ``guardband_abs`` tightens whatever it resolves to.
    """
    states_edge = cfg.low is not None or cfg.high is not None
    states_tolerance = cfg.tolerance_pct is not None or cfg.tolerance_abs is not None
    char_id = _named_characteristic(cfg, test_char)

    # An entry under a characteristic that states no unit is in the characteristic's (Y306).
    own_numbers = states_edge or isinstance(cfg.nominal, (int, float))
    if own_numbers and cfg.characteristic and not cfg.unit and spec_ctx is not None:
        char = spec_ctx.part.characteristics.get(cfg.characteristic)
        if char is not None:
            cfg = cfg.model_copy(update={"unit": part_unit(char, char.get_spec_at(dict(params)))})

    if states_edge or (cfg.nominal is not None and not states_tolerance):
        limit = cfg.to_limit()
    elif isinstance(cfg.nominal, (int, float)):
        return _window_limit(
            cfg,
            cfg.nominal,
            unit=cfg.unit or "",
            characteristic=cfg.characteristic,
            spec_ref=cfg.spec_ref,
        )
    elif char_id is not None and states_tolerance:
        if spec_ctx is None:
            return None
        return _tolerance_limit(cfg, char_id, spec_ctx=spec_ctx, params=params)
    elif char_id is not None:
        if spec_ctx is None:
            return None
        # The vector's params are passed as one mapping, so no argument of the test can be
        # read as a field of the limit.
        char = _part_characteristic(spec_ctx, char_id, params)
        cfg = _in_characteristic_unit(cfg, part_unit(char, char.get_spec_at(dict(params))))
        return derive_limit(
            char,
            conditions=dict(params),
            guardband_pct=cfg.guardband_pct or 0.0,
            guardband_abs=cfg.guardband_abs or 0.0,
            comparator=cfg.comparator or Comparator.GELE,
            char_id=char_id,
            part_id=spec_ctx.part.id,
        )
    elif cfg.callable:
        limit = evaluate_callable_limit(cfg.callable, context)
        if limit is not None:
            check_limit_can_judge(limit, f"the limit that `{cfg.callable}` returns")
    elif states_tolerance:
        raise bare_tolerance_error()
    else:
        return None

    if limit is None or not (cfg.guardband_pct or cfg.guardband_abs):
        return limit
    low, high = _apply_guardband(limit.low, limit.high, cfg.guardband_pct, cfg.guardband_abs)
    return limit.model_copy(update={"low": low, "high": high})


def resolve_limit_config(
    cfg: MeasurementLimitConfig,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    test_char: str | None = None,
    context: Any = None,
    name: str | None = None,
) -> Limit | None:
    """Resolve one measurement's limit entry against explicit state.

    The one limit resolver: the pytest ``verify`` / ``measure`` path
    (:func:`resolve_limit`) and :class:`~testerkit.execution.harness.TestHarness`
    both call it.

    The band whose ``when:`` holds ``params`` resolves (:func:`select_band`).
    If none does (or none is declared) the entry's own top-level fields are the
    fallback; with bands declared and no fallback the step errors.

    Returns ``None`` when the resolved policy can't produce a Limit (no part,
    no policy declared), so the measurement records unchecked.
    """
    _check_band_names(name, cfg, params)
    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is not None:
        state: dict[str, Any] = {
            "spec_ctx": spec_ctx,
            "params": params,
            "test_char": test_char,
            "context": context,
        }
        row = _with_ends_from_above(inherit_band(cfg, band), cfg, band, **state)
        return None if row is None else _resolve_single(row, **state)

    fallback = _resolve_single(
        cfg, spec_ctx=spec_ctx, params=params, test_char=test_char, context=context
    )
    if fallback is None and cfg.bands and not cfg.has_direct_policy():
        applies = ", ".join(describe_when(row.when) for row in cfg.bands)
        raise ConfigError(
            field=f"limits.{name}.bands" if name else "bands",
            problem=(
                f"{'measurement ' + repr(name) + ': ' if name else ''}no limit band holds "
                f"{describe_values(params)}; the bands apply when: {applies}"
            ),
            fix="add a band whose `when:` covers these values, or give the limit its own low/high",
        )
    return fallback


def resolve_limit(
    cfg: MeasurementLimitConfig,
    *,
    test_char: str | None = None,
    name: str | None = None,
) -> Limit | None:
    """Resolve one measurement's limit against the active pytest state.

    Reads the active part context, vector params and harness context from the
    ContextVars and calls :func:`resolve_limit_config`.
    """
    return resolve_limit_config(
        cfg,
        spec_ctx=get_active_part_context(),
        params=get_active_vector_params(),
        test_char=test_char,
        context=get_current_context(),
        name=name,
    )

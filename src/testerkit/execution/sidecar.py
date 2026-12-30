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

from collections.abc import Collection, Iterable, Mapping
from typing import Any

from testerkit.config_errors import ConfigError, did_you_mean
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
    band_limit,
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


def bare_tolerance(limit: MeasurementLimitConfig) -> bool:
    """Whether the limit states a tolerance and nothing to be a tolerance of."""
    stated = (limit.low, limit.high, limit.nominal, limit.callable, limit.characteristic)
    tolerance = limit.tolerance_pct is not None or limit.tolerance_abs is not None
    return tolerance and all(value is None for value in stated)


def bare_tolerance_error(field: str | None = None) -> ConfigError:
    """A tolerance with nothing to be a tolerance of, as a run and the check say it."""
    return ConfigError(
        field=field,
        problem="the limit states a tolerance but no `nominal` and no `characteristic:`",
        fix="state `nominal`, name a `characteristic:`, name the measurement after the "
        "characteristic, or list the one characteristic in the step's `characteristics:` "
        "(on a test, `testerkit_characteristics`)",
    )


def unknown_characteristic_error(part: Any, char_id: str, field: str | None = None) -> ConfigError:
    """A characteristic that *part* does not have, as a run and the check say it."""
    available = ", ".join(sorted(part.characteristics)) or "none"
    hint = did_you_mean(char_id, part.characteristics)
    near = f" (did you mean {hint!r}?)" if hint else ""
    return ConfigError(
        field=field,
        problem=f"characteristic {char_id!r} is not on part {part.id!r}{near}",
        fix=f"use one of the part's characteristics: {available}",
    )


def unknown_characteristics(cfg: MeasurementLimitConfig, parts: Iterable[Any]) -> list[str]:
    """The characteristics that a limit entry or a band of it names and none of *parts* has."""
    named = {row.characteristic for row in (cfg, *cfg.bands) if row.characteristic}
    known = {char_id for part in parts for char_id in part.characteristics}
    return sorted(named - known)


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
    if bare_tolerance(band_limit(cfg, band)):
        return {name}
    found = _band_characteristic(band)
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
    single = cfg if band is None else band_limit(cfg, band)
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
    rows = [cfg, *(band_limit(cfg, band) for band in cfg.bands)]
    named = {row.characteristic for row in rows if isinstance(row.characteristic, str)}
    for char_id in sorted(named | limit_characteristics(name, cfg)):
        char = part.characteristics.get(char_id)
        if char is None:
            continue
        for row in rows:
            from_part = row.low is None and row.high is None and row.nominal is None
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
    return [entry, *(band_limit(entry, band) for band in entry.bands)]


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
    values takes under a name that is not a characteristic.
    """
    characteristics = {} if part is None else part.characteristics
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
                else _named_characteristic(row, test_char, name, characteristics)
            )
            if isinstance(char_id, str):
                named.add(char_id)
    names = project_names_and_units()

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
        return ""
    char_id = (
        name
        if cfg is None
        else _named_characteristic(
            cfg, get_active_characteristic(), name, spec_ctx.part.characteristics
        )
    )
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


def _named_characteristic(
    cfg: MeasurementLimitConfig,
    test_char: str | None,
    name: str | None,
    on_part: Collection[str],
) -> str | None:
    """The characteristic an entry is about: the one it names; else, when it states no values,
    the one of the part (*on_part*) its measurement is named after, or the test's."""
    if cfg.characteristic or _states_values(cfg) or cfg.callable:
        return cfg.characteristic
    return name if name is not None and name in on_part else test_char


def _states_values(cfg: MeasurementLimitConfig) -> bool:
    return any(value is not None for value in (cfg.low, cfg.high, cfg.nominal))


def _band_characteristic(band: MeasurementLimitConfig) -> str | None:
    """The characteristic that a band reads; ``None`` when it has its own values."""
    return None if _states_values(band) else band.characteristic


def limit_characteristics(name: str, cfg: MeasurementLimitConfig) -> set[str]:
    """The part characteristics whose bands the limit entry of measurement *name* reads, as far
    as the entry alone says: the ones it or its bands name (unless they state their own
    values), and *name* itself for an entry that states nothing to judge by."""
    read = [_band_characteristic(band) for band in cfg.bands]
    if (not cfg.bands or cfg.has_direct_policy()) and not _states_values(cfg):
        read.append(cfg.characteristic)
    found = {char_id for char_id in read if char_id is not None}
    rows = [band_limit(cfg, band) for band in cfg.bands]
    if not cfg.bands or cfg.has_direct_policy():
        rows.append(cfg)
    if (not cfg.bands and not cfg.has_direct_policy()) or any(map(bare_tolerance, rows)):
        found.add(name)
    return found


def _resolve_single(
    cfg: MeasurementLimitConfig,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    test_char: str | None,
    context: Any,
    name: str | None,
) -> Limit | None:
    """Resolve one :class:`MeasurementLimitConfig` (no band recursion) to a concrete :class:`Limit`.

    What the entry states wins (Y22, Y79):

    * ``low`` / ``high`` → exactly those values (with the comparator); the
      test-wide characteristic is not consulted.
    * ``nominal`` + ``tolerance_pct`` / ``tolerance_abs`` → a window around
      that nominal.
    * ``nominal`` alone → judged as stated: a text with ``EQ``, a number with the ``EQ`` or
      ``NE`` that it has to state.
    * ``characteristic:`` + ``tolerance_*`` → a window around the part
      characteristic's nominal at the active vector params. An entry stating none
      of the above and no ``callable:`` takes the characteristic of its own name,
      else the test-wide one.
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
    on_part = spec_ctx.part.characteristics if spec_ctx is not None else ()
    char_id = _named_characteristic(cfg, test_char, name, on_part)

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
            limit = _in_shared_unit(limit, cfg.unit, cfg.callable)
    elif states_tolerance:
        raise bare_tolerance_error()
    else:
        return None

    if limit is None or not (cfg.guardband_pct or cfg.guardband_abs):
        return limit
    low, high = _apply_guardband(limit.low, limit.high, cfg.guardband_pct, cfg.guardband_abs)
    return limit.model_copy(update={"low": low, "high": high})


def _in_shared_unit(limit: Limit, unit: str | None, function: str) -> Limit:
    """What a function returns, in the `unit` written beside `bands:` (Y347): without a unit
    of its own it is in that one, and another prefix is converted.

    Raises:
        ConfigError: its unit does not convert.
    """
    try:
        return limit_in_unit(limit, unit)
    except ConfigError as error:
        raise ConfigError(
            field="unit",
            problem=f"`{function}` returns a limit in {limit.unit} and the limit is in {unit}, "
            "which do not convert",
            fix=f"return the limit in {unit}, or a unit that differs from it only in the prefix",
        ) from error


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
        return _resolve_single(
            band_limit(cfg, band),
            spec_ctx=spec_ctx,
            params=params,
            test_char=test_char,
            context=context,
            name=name,
        )

    fallback = _resolve_single(
        cfg, spec_ctx=spec_ctx, params=params, test_char=test_char, context=context, name=name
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

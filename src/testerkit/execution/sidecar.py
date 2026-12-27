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

from collections.abc import Mapping
from typing import Any

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_part_context,
    get_active_vector_params,
    get_current_context,
)
from testerkit.execution.limits import (
    _apply_guardband,
    band_gap_error,
    check_condition_names,
    evaluate_callable_limit,
    unsupplied_name_error,
)
from testerkit.models.capability import (
    describe_values,
    describe_when,
    select_band,
    unsupplied_when_name,
)
from testerkit.models.enums import Comparator
from testerkit.models.test_config import (
    Limit,
    MeasurementLimitConfig,
)


def _window_limit(
    cfg: MeasurementLimitConfig,
    nominal: float,
    *,
    unit: str,
    characteristic: str | None,
    spec_ref: str | None,
) -> Limit:
    """``nominal`` +/- the entry's tolerance, guardbanded by the entry's own ``guardband_pct``.

    A one-sided comparator keeps only its own edge of the window.
    """
    if cfg.tolerance_pct is not None:
        delta = abs(nominal) * cfg.tolerance_pct / 100.0
    else:
        assert cfg.tolerance_abs is not None
        delta = float(cfg.tolerance_abs)
    comparator = cfg.comparator or Comparator.GELE
    low: float | None = nominal - delta
    high: float | None = nominal + delta
    if comparator in (Comparator.LT, Comparator.LE):
        low = None
    elif comparator in (Comparator.GT, Comparator.GE):
        high = None
    low, high = _apply_guardband(low, high, cfg.guardband_pct or 0.0, comparator.value)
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
    single = cfg if band is None else _inherit(cfg, band)
    return limit_characteristics(name, single.model_copy(update={"bands": []}))


def callable_read(cfg: MeasurementLimitConfig, params: Mapping[str, Any]) -> str | None:
    """The ``callable:`` that a run calls for the entry at *params*; ``None`` when it calls
    none, or when *params* does not say which band holds."""
    wanted = {name for band in cfg.bands for name in band.when}
    if not wanted <= params.keys():
        return None
    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is None and cfg.bands and not cfg.has_direct_policy():
        return None
    single = cfg if band is None else _inherit(cfg, band)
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
    if not isinstance(band.value, (int, float)):
        raise ConfigError(
            problem=f"the spec band of characteristic {char_id!r} states no numeric `value`, "
            "so a tolerance has nothing to apply to",
            fix="give the band a `value:`, or state `nominal` on the limit",
        )
    return _window_limit(
        cfg,
        float(band.value),
        unit=cfg.unit or char.unit or "",
        characteristic=char_id,
        spec_ref=char_id,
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
    return spec_ctx.get_limit(name, **dict(params))


def _inherit(parent: MeasurementLimitConfig, row: MeasurementLimitConfig) -> MeasurementLimitConfig:
    """A band row states only what differs: it inherits the entry's fields it leaves out.

    ``characteristic``, ``unit``, ``comparator`` and the tolerance come from the
    entry. A row that states its own ``low`` / ``high`` or ``callable`` is a
    different shape and does not inherit the tolerance.
    """
    update: dict[str, Any] = {}
    for field in ("characteristic", "unit", "comparator"):
        if getattr(row, field) is None and getattr(parent, field) is not None:
            update[field] = getattr(parent, field)
    states_other_shape = any(value is not None for value in (row.low, row.high, row.callable))
    states_tolerance = row.tolerance_pct is not None or row.tolerance_abs is not None
    if not states_other_shape and not states_tolerance:
        update["tolerance_pct"] = parent.tolerance_pct
        update["tolerance_abs"] = parent.tolerance_abs
    return row.model_copy(update=update) if update else row


def _named_characteristic(cfg: MeasurementLimitConfig, test_char: str | None) -> str | None:
    """The characteristic an entry names, or takes from the test when it states no values."""
    states_own = any(v is not None for v in (cfg.low, cfg.high, cfg.nominal))
    return cfg.characteristic or (None if states_own or cfg.callable else test_char)


def limit_characteristics(name: str, cfg: MeasurementLimitConfig) -> set[str]:
    """The part characteristics whose bands the limit entry of measurement *name* reads, as far
    as the entry alone says: the ones it or its bands name (unless they state their own
    values), and *name* itself for an entry that states nothing to judge by."""
    rows = [_inherit(cfg, band) for band in cfg.bands]
    if not cfg.bands or cfg.has_direct_policy():
        rows.append(cfg)
    found: set[str] = set()
    for row in rows:
        char_id = _named_characteristic(row, None)
        states_values = row.low is not None or row.high is not None or row.nominal is not None
        if char_id is not None and not states_values:
            found.add(char_id)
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
    * ``nominal`` alone → judged as stated (``EQ``).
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

    The entry's own ``guardband_pct`` tightens whatever it resolves to.
    """
    states_edge = cfg.low is not None or cfg.high is not None
    states_tolerance = cfg.tolerance_pct is not None or cfg.tolerance_abs is not None
    char_id = _named_characteristic(cfg, test_char)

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
        _part_characteristic(spec_ctx, char_id, params)
        return spec_ctx.get_limit(
            char_id,
            guardband_pct=cfg.guardband_pct or 0.0,
            comparator=cfg.comparator,
            **dict(params),
        )
    elif cfg.callable:
        limit = evaluate_callable_limit(cfg.callable, context)
    elif states_tolerance and spec_ctx is not None:
        raise bare_tolerance_error()
    else:
        return None

    if limit is None or not cfg.guardband_pct:
        return limit
    low, high = _apply_guardband(limit.low, limit.high, cfg.guardband_pct, limit.comparator.value)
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
        return _resolve_single(
            _inherit(cfg, band),
            spec_ctx=spec_ctx,
            params=params,
            test_char=test_char,
            context=context,
        )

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

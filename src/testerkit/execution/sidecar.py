"""Sidecar YAML loading + ``limits`` resolution.

Two responsibilities live here:

* **Sidecar loading** (:func:`load_sidecar`, :func:`merged_test_entry`).
  Parse the ``<module>.yaml`` sitting next to a test module and merge
  its file-level / class / per-test fields into a single typed
  :class:`TestEntry` for the pytest plugin to attach during collection.
* **Limit resolution** (:func:`resolve_limit_config`, :func:`resolve_limit`).
  Turn a typed :class:`MeasurementLimitConfig` into a concrete
  :class:`Limit` against a part context + vector params, including
  condition-indexed ``bands:`` with sibling-as-catch-all fallback. The one
  resolver: the pytest path and ``TestHarness`` both call it.

The schema is fully Pydantic-validated at YAML load — no hand-rolled
dispatch / parse / coerce layer. The resolver only walks typed objects.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from testerkit.config_errors import ConfigError, check_no_config_usefixtures
from testerkit.execution._state import (
    get_active_part_context,
    get_active_vector_params,
    get_current_context,
)
from testerkit.execution.limits import _apply_guardband, evaluate_callable_limit
from testerkit.models.capability import select_band
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.enums import Comparator
from testerkit.models.test_config import (
    Limit,
    MeasurementLimitConfig,
    SidecarConfig,
    TestEntry,
)
from testerkit.store import read_yaml

if TYPE_CHECKING:
    from testerkit.models.project import ProfileConfig


@functools.cache
def load_sidecar(module_file: Path) -> SidecarConfig | None:
    """Return parsed ``<module>.yaml`` next to ``module_file`` or ``None``.

    Cached on ``module_file`` so a module with many parametrize cases
    parses its YAML once per session instead of once per test. The
    returned :class:`SidecarConfig` is immutable from the caller's
    perspective — its shape mirrors pytest's node-id structure
    (file-level ``markers`` + recursive ``tests:`` tree).
    """
    yaml_path = module_file.with_suffix(".yaml")
    if not yaml_path.exists():
        return None
    data = read_yaml(yaml_path)
    if not isinstance(data, dict):
        raise ValueError(
            f"{yaml_path} must contain a mapping at the top level; got {type(data).__name__}"
        )
    try:
        sidecar = SidecarConfig.model_validate(data)
    except ValidationError as exc:
        raise config_error_from_validation(exc, yaml_path) from exc
    check_no_config_usefixtures(sidecar, yaml_path)
    return sidecar


def _merge_marker_fields_into(target: TestEntry, src: TestEntry) -> None:
    """In-place merge ``src``'s TesterKit-marker fields into ``target`` (last-wins).

    * ``limits`` / ``prompts`` — dict-key update (later overrides earlier).
    * ``sweeps`` / ``mocks`` — list extend (file-level appears outer; later
      entries with the same target overwrite during marker resolution).
    * ``characteristics`` — last-wins replacement (single iteration scope in v1).
    * ``connections`` / ``retry`` — last-wins replacement (singletons).
    """
    target.limits.update(src.limits)
    target.sweeps.extend(src.sweeps)
    target.mocks.extend(src.mocks)
    if src.characteristics:
        target.characteristics = list(src.characteristics)
    if src.connections is not None:
        # ``connections`` is a list[str] or dict[str, Any] discriminated
        # one-of. The merge is read-then-replace per source; nothing
        # downstream mutates ``target.connections`` (apply_entry_markers
        # passes it to ``pytest.mark.X(...)`` which doesn't mutate marker
        # args), so aliasing the source is safe — no copy needed.
        target.connections = src.connections
    if src.retry is not None:
        target.retry = src.retry.model_copy(deep=True)
    target.prompts.update(src.prompts)


def _merge_runner_into(target: dict[str, Any], src: Mapping[str, Any]) -> None:
    """In-place merge an opaque ``runner:`` block; ``markers`` lists concat, others last-wins."""
    for key, value in src.items():
        if key == "markers" and isinstance(value, list):
            existing = target.get("markers")
            if isinstance(existing, list):
                target["markers"] = existing + list(value)
            else:
                target["markers"] = list(value)
        else:
            target[key] = value


def _merge_entry_into(target: TestEntry, src: TestEntry) -> None:
    """Merge marker fields + runner from ``src`` into ``target`` (last-wins).

    Does not recurse into ``src.tests`` — that walk is the caller's
    responsibility (see :func:`merged_test_entry` and
    :func:`profiles._merge_test_entries`).
    """
    _merge_marker_fields_into(target, src)
    _merge_runner_into(target.runner, src.runner)


def merged_test_entry(
    root: SidecarConfig | ProfileConfig | TestEntry | None,
    cls_name: str | None,
    func_name: str | None,
) -> TestEntry:
    """Walk a sidecar-shaped tree to build a merged :class:`TestEntry` for one test.

    Cascade order (each step extends the prior with last-wins
    semantics): root → class branch → leaf. Leaf lookup precedence
    (most → least specific):

    1. nested ``tests[Class].tests[method]`` (preferred form)
    2. dotted shorthand ``tests["Class.method"]`` at the root
    3. bare ``tests[method]`` shorthand at the root

    The first match wins; class-branch fields still apply when the leaf
    came from a dotted or bare shorthand. Accepts any of
    :class:`SidecarConfig`, :class:`ProfileConfig`, or :class:`TestEntry`
    — they share the same flat shape.
    """
    out = TestEntry()
    if root is None:
        return out
    _merge_entry_into(out, root)
    if cls_name is not None:
        class_branch = root.tests.get(cls_name)
        if class_branch is not None:
            _merge_entry_into(out, class_branch)
            if func_name is not None:
                method_leaf = class_branch.tests.get(func_name)
                if method_leaf is not None:
                    _merge_entry_into(out, method_leaf)
                    return out
    if func_name is None:
        return out
    if cls_name is not None:
        dotted_leaf = root.tests.get(f"{cls_name}.{func_name}")
        if dotted_leaf is not None:
            _merge_entry_into(out, dotted_leaf)
            return out
    bare_leaf = root.tests.get(func_name)
    if bare_leaf is not None:
        _merge_entry_into(out, bare_leaf)
    return out


def _tolerance_limit(
    cfg: MeasurementLimitConfig,
    char_id: str,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    guardband_pct: float,
) -> Limit | None:
    """Derive nominal +/- tolerance from the characteristic's band at ``params``.

    A one-sided comparator keeps only its own edge of the derived window.
    """
    char = spec_ctx.part.characteristics.get(char_id)
    if char is None:
        return None
    band = char.get_spec_at(dict(params))
    if band is None:
        raise ConfigError(
            problem=f"no spec band of characteristic {char_id!r} holds the values {dict(params)}",
            fix="add a band whose `when:` covers them to the part",
        )
    if not isinstance(band.value, (int, float)):
        return None
    nominal = float(band.value)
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
    low, high = _apply_guardband(low, high, guardband_pct, comparator.value)
    return Limit(
        low=low,
        high=high,
        nominal=nominal,
        unit=cfg.unit or char.unit or "",
        characteristic=char_id,
        spec_ref=char_id,
        comparator=comparator,
    )


def _resolve_single(
    cfg: MeasurementLimitConfig,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    test_char: str | None,
    context: Any,
) -> Limit | None:
    """Resolve one :class:`MeasurementLimitConfig` (no band recursion) to a concrete :class:`Limit`.

    What the entry states wins (Y79):

    * Direct ``low`` / ``high`` / ``nominal`` → exactly those values; the
      test-wide characteristic is not consulted.
    * ``characteristic:`` (or, for an entry stating no bound and no
      ``callable:``, the test-wide one) + ``tolerance_pct`` / ``tolerance_abs``
      → a window derived from the part characteristic's nominal at the active
      vector params.
    * ``characteristic:`` alone → the characteristic's spec band on the part.
    * ``callable:`` → the :class:`Limit` the callable returns.
    * Anything else → ``None`` so the measurement records unchecked.

    The entry's own ``guardband_pct`` tightens whatever it resolves to; a derived
    limit without one falls back to the part context's own default.
    """
    states_bound = cfg.low is not None or cfg.high is not None or cfg.nominal is not None
    char_id = cfg.characteristic or (None if states_bound or cfg.callable else test_char)
    derived_guardband = (
        cfg.guardband_pct
        if cfg.guardband_pct is not None
        else (spec_ctx.default_guardband_pct if spec_ctx is not None else 0.0)
    )

    if states_bound:
        limit = cfg.to_limit()
    elif char_id is not None and (cfg.tolerance_pct is not None or cfg.tolerance_abs is not None):
        if spec_ctx is None:
            return None
        return _tolerance_limit(
            cfg, char_id, spec_ctx=spec_ctx, params=params, guardband_pct=derived_guardband
        )
    elif char_id is not None:
        if spec_ctx is None:
            return None
        try:
            return spec_ctx.get_limit(
                char_id,
                guardband_pct=derived_guardband,
                comparator=cfg.comparator,
                **dict(params),
            )
        except KeyError:
            return None
    elif cfg.callable:
        limit = evaluate_callable_limit(cfg.callable, context)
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
    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is not None:
        return _resolve_single(
            band, spec_ctx=spec_ctx, params=params, test_char=test_char, context=context
        )

    fallback = _resolve_single(
        cfg, spec_ctx=spec_ctx, params=params, test_char=test_char, context=context
    )
    if fallback is None and cfg.bands and not cfg.has_direct_policy():
        raise ConfigError(
            problem=f"no limit band holds the values {dict(params)}",
            fix="add a band whose `when:` covers them, or give the limit its own low/high",
        )
    return fallback


def resolve_limit(
    cfg: MeasurementLimitConfig,
    *,
    test_char: str | None = None,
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
    )

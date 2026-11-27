"""Sidecar YAML loading + ``limits`` resolution.

Two responsibilities live here:

* **Sidecar loading** (:func:`load_sidecar`, :func:`merged_test_entry`).
  Parse the ``<module>.yaml`` sitting next to a test module and merge
  its file-level / class / per-test fields into a single typed
  :class:`TestEntry` for the pytest plugin to attach during collection.
* **Limit resolution** (:func:`resolve_limit`).
  Walk a merged ``limits`` mapping (typed :class:`MeasurementLimitConfig`
  per measurement) and turn each entry into a concrete :class:`Limit`
  against the active part context + vector params, including
  condition-indexed ``bands:`` with sibling-as-catch-all fallback.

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
    get_active_profile,
    get_active_vector_params,
)
from testerkit.models.config_problem import config_error_from_validation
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


def _resolve_single(
    cfg: MeasurementLimitConfig,
    *,
    spec_ctx: Any,
    params: Mapping[str, Any],
    guardband_pct: float,
    test_char: str | None,
) -> Limit | None:
    """Resolve one :class:`MeasurementLimitConfig` (no band recursion) to a concrete :class:`Limit`.

    Dispatches on the policy fields the model carries:

    * ``characteristic:`` (or fall back to the test-level binding) +
      ``tolerance_pct`` / ``tolerance_abs`` → derive a band from the
      part characteristic's nominal at the active vector params.
    * ``characteristic:`` alone (no tolerance) → look up the
      characteristic's spec band on the active part context, applying
      ``guardband_pct``.
    * Direct ``low`` / ``high`` / ``nominal`` → return as-is.
    * Anything else (no policy declared) → ``None`` so the measurement
      records unchecked (characterization mode).
    """
    from testerkit.execution.limits import _apply_guardband
    from testerkit.models.enums import Comparator
    from testerkit.models.test_config import Limit as LimitModel

    char_id = cfg.characteristic or test_char
    if char_id is not None and cfg.tolerance_pct is None and cfg.tolerance_abs is None:
        # Characteristic-only path: fetch the spec band straight off the
        # context (used to be the ``ref:`` branch). guardband_pct still
        # applies via the existing context method.
        if spec_ctx is None:
            return None
        try:
            return spec_ctx.get_limit(char_id, guardband_pct=guardband_pct, **dict(params))
        except KeyError:
            return None

    if char_id is not None and (cfg.tolerance_pct is not None or cfg.tolerance_abs is not None):
        if spec_ctx is None:
            return None
        char = spec_ctx.part.characteristics.get(char_id)
        if char is None:
            return None
        band = char.get_spec_at(dict(params))
        if band is None:
            raise ConfigError(
                problem=(
                    f"no spec band of characteristic {char_id!r} holds the values {dict(params)}"
                ),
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
        low, high = nominal - delta, nominal + delta
        low, high = _apply_guardband(low, high, guardband_pct, Comparator.GELE.value)
        return LimitModel(
            low=low,
            high=high,
            nominal=nominal,
            unit=cfg.unit or char.unit or "",
            characteristic=char_id,
            spec_ref=char_id,
            comparator=Comparator.GELE,
        )

    return cfg.to_limit()


def resolve_limit(
    cfg: MeasurementLimitConfig,
    *,
    test_char: str | None = None,
) -> Limit | None:
    """Resolve one measurement's limit against active state.

    Walks ``cfg.bands`` in order; the first band whose ``when:`` matches
    the active vector params resolves. **If no band matches (or no
    bands are declared) the parent config itself is the catch-all** —
    its sibling-to-``bands:`` fields define the fallback limit.

    The catch-all is by design of :class:`MeasurementLimitConfig` —
    every band is itself a :class:`MeasurementLimitConfig` with its
    own ``when:``, and the parent is just an empty-``when:`` band
    sitting outside the list.

    Returns ``None`` when the resolved policy can't produce a Limit
    (missing spec context, characterization mode, etc.) so the
    measurement records unchecked instead of failing.
    """
    from testerkit.models.capability import select_band

    spec_ctx = get_active_part_context()
    profile = get_active_profile()
    guardband_pct = float(getattr(profile, "guardband_pct", 0.0) or 0.0) if profile else 0.0
    params = get_active_vector_params()

    band = select_band(cfg.bands, dict(params)) if cfg.bands else None
    if band is not None:
        return _resolve_single(
            band,
            spec_ctx=spec_ctx,
            params=params,
            guardband_pct=guardband_pct,
            test_char=test_char,
        )

    # No band holds the values — the entry's own top-level bounds are the fallback.
    fallback = _resolve_single(
        cfg,
        spec_ctx=spec_ctx,
        params=params,
        guardband_pct=guardband_pct,
        test_char=test_char,
    )
    if fallback is None and cfg.bands and not cfg.has_direct_policy():
        raise ConfigError(
            problem=f"no limit band holds the values {dict(params)}",
            fix="add a band whose `when:` covers them, or give the limit its own low/high",
        )
    return fallback

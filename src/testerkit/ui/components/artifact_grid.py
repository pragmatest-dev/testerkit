"""The files a run saved, as a grid of cards that each show what is inside.

A card's preview is read when the card scrolls into view, off the UI loop, so a run with
hundreds of captures opens as fast as one with none. Clicking a card opens the full viewer
(:mod:`testerkit.ui.components.artifact_viewer`).
"""

from __future__ import annotations

import html
import io
import zipfile
from collections.abc import Callable
from typing import Any, NamedTuple

import numpy as np
import pyarrow as pa
from nicegui import run, ui

from testerkit.analysis.steps_query import StepRow
from testerkit.api._mime import sniff_mime
from testerkit.data.channels.window import m4_table
from testerkit.data.files import get_filestore
from testerkit.data.ref import parse_channel_uri
from testerkit.data.step_names import with_files
from testerkit.ui.components.artifact_viewer import (
    artifact_url,
    list_artifacts,
    open_viewer,
    viewer_for,
)
from testerkit.ui.shared.components import format_file_size, format_values
from testerkit.ui.shared.services import load_artifact_ref

_SPARK_COLUMNS = 160  # the width of a card's preview, in pixels: M4 keeps 4 points per column
_ICONS = {"pdf": "picture_as_pdf", "html": "html", "channel": "show_chart"}
_NAMES = {"pdf": "PDF", "html": "HTML", "json": "JSON", "iframe": "File", "download": "File"}


class _Preview(NamedTuple):
    """What a card shows of its file: the viewer it opens, its size, and a curve or text."""

    kind: str
    size: int | None = None
    svg: str = ""
    text: str = ""


class SavedFile(NamedTuple):
    """One thing a step saved: its name, its link, the run it belongs to, and that run's site
    where the page shows several."""

    name: str
    uri: str
    run_id: str = ""
    site: str = ""


SavedGroups = dict[str, list[SavedFile]]  # by the step execution that saved them


def files_by_step(rows: list[StepRow]) -> SavedGroups:
    """Every file the run saved, under the step that saved it, whether or
    not the step measured anything. ``rows`` are the run's step rows and its vector rows: a
    step's row holds only its last vector's files. The vectors of a swept step are told apart
    by their inputs, and a retry by its number."""
    return _by_step(rows, lambda uri: uri.startswith("file://"))


def captures_by_step(rows: list[StepRow]) -> SavedGroups:
    """The single captures kept in channels (a waveform a step observed), like
    :func:`files_by_step`. A link to a whole channel is not one capture."""
    return _by_step(
        rows,
        lambda uri: (
            uri.startswith("channel://") and parse_channel_uri(uri).sample_offset is not None
        ),
    )


class SavedBy(NamedTuple):
    """The step execution and condition point that saved a file or took a measurement."""

    step: str
    step_retry: int
    outer: int | None
    vector: int | None
    vector_retry: int
    target: str | None = None  # tells tests of one name in different files apart

    @classmethod
    def of(cls, row: dict[str, Any]) -> SavedBy:
        """From a step, vector or measurement row's fields."""
        return cls(
            row.get("step_path") or row.get("step_name") or "",
            row.get("step_retry") or 0,
            row.get("vector_outer_index"),
            row.get("vector_index"),
            row.get("vector_retry") or 0,
            row.get("step_target"),
        )


def step_names(rows: list[StepRow], by: str = "step_path") -> dict[tuple[str, str | None], str]:
    """Each step's path (or ``by``: its name), by ``(path, step_target)``, with its file where
    two files share it."""
    keys = list(dict.fromkeys((getattr(s, by) or s.step_name or "", s.step_target) for s in rows))
    return dict(zip(keys, with_files(keys), strict=True))


def step_labels(rows: list[StepRow]) -> dict[SavedBy, str]:
    """What the page calls each step execution: its path, with the inputs when the step ran
    several vectors, and the number of a retry. Files and measurements share these names."""
    keys = [SavedBy.of(s.model_dump(include=_KEY_FIELDS)) for s in rows]
    names = step_names(rows)
    vectors: dict[tuple[str, str | None], set[tuple[int | None, int | None]]] = {}
    for key in keys:
        if key.vector is not None:
            vectors.setdefault((key.step, key.target), set()).add((key.outer, key.vector))
    labels: dict[SavedBy, str] = {}
    for key, s in zip(keys, rows, strict=True):
        label = names[key.step, key.target]
        if key.vector is not None and len(vectors[key.step, key.target]) > 1:
            label += f" ({format_values(s.inputs) or f'vector {key.vector}'})"
        if retry := key.step_retry + key.vector_retry:
            label += f", retry {retry}"
        labels[key] = label
    return labels


_KEY_FIELDS = {
    "step_path",
    "step_name",
    "step_target",
    "step_retry",
    "vector_outer_index",
    "vector_index",
    "vector_retry",
}


def _by_step(rows: list[StepRow], wanted: Callable[[str], bool]) -> SavedGroups:
    labels = step_labels(rows)
    listed: set[str] = set()
    groups: SavedGroups = {}
    # A vector's own row names its conditions, so it comes before its step's summary row.
    for s in sorted(rows, key=lambda s: (s.step_index or 0, s.vector_index is None)):
        for name, uri in list_artifacts(s.outputs):
            if uri not in listed and wanted(uri):
                listed.add(uri)
                label = labels[SavedBy.of(s.model_dump(include=_KEY_FIELDS))]
                groups.setdefault(label, []).append(SavedFile(name, uri, s.run_id or ""))
    return groups


def render_artifact_grid(groups: SavedGroups) -> None:
    """One card per file, under the step that saved it."""
    for step, found in groups.items():
        with ui.column().classes("gap-2 w-full"):
            ui.label(step).classes("text-sm font-medium text-text")
            with ui.row().classes("gap-3 flex-wrap"):
                for f in found:
                    _render_card(f.run_id, f"{f.site}: {f.name}" if f.site else f.name, f.uri)


def _render_card(run_id: str, name: str, uri: str) -> None:
    kind = viewer_for(uri)

    def opened() -> None:
        if kind == "download":
            ui.navigate.to(artifact_url(run_id, uri), new_tab=True)
        else:
            open_viewer(run_id, name, uri)

    with (
        ui.card()
        .classes("w-44 p-2 gap-1 cursor-pointer hover:shadow-md")
        .props('data-testid="artifact-card" tabindex=0 role=button')
        .on("click", opened)
        .on("keydown.enter", opened)
    ):
        with (
            ui.element("q-intersection")
            .props("once")
            .classes("w-full h-24 flex items-center justify-center overflow-hidden bg-surface")
        ) as seen:
            slot = ui.element("div").classes("w-full h-full flex items-center justify-center")
        ui.label(name).classes("text-sm font-medium truncate w-full").tooltip(name)
        detail = ui.label(_NAMES.get(kind, kind.capitalize())).classes("text-xs text-muted")
    seen.on(
        "visibility", _loader(run_id, uri, slot, detail), js_handler="(shown) => shown && emit()"
    )


def _loader(run_id: str, uri: str, slot: ui.element, detail: ui.label) -> Callable[[], Any]:
    async def load() -> None:
        preview = await run.io_bound(_read_preview, run_id, uri)
        if preview is None or slot.is_deleted:
            return
        size = "" if preview.size is None else f" · {format_file_size(preview.size)}"
        detail.text = f"{_NAMES.get(preview.kind, preview.kind.capitalize())}{size}"
        slot.clear()
        with slot:
            _render_preview(preview, artifact_url(run_id, uri))

    return load


def _render_preview(preview: _Preview, url: str) -> None:
    if preview.kind == "image":
        ui.html(
            f'<img src="{html.escape(url)}" alt="" style="max-width:100%;max-height:6rem">',
            sanitize=False,
        )
    elif preview.kind == "video":
        ui.html(
            f'<video src="{html.escape(url)}" preload="metadata" muted '
            'style="max-width:100%;max-height:6rem"></video>',
            sanitize=False,
        )
    elif preview.svg:
        ui.html(preview.svg, sanitize=False).classes("w-full h-full")
    elif preview.text:
        ui.label(preview.text).classes(
            "text-xs font-mono whitespace-pre overflow-hidden w-full h-full p-1"
        )
    else:
        ui.icon(_ICONS.get(preview.kind, "insert_drive_file"), size="lg").classes("text-muted")


def _read_preview(run_id: str, uri: str) -> _Preview:
    """The preview of *uri*; a file that cannot be read shows as its type alone."""
    kind = viewer_for(uri)
    try:
        if uri.startswith("channel://"):
            return _Preview(kind, svg=_channel_sparkline(run_id, uri))
        store = get_filestore()
        size = store.size(uri)
        if size is None:
            return _Preview(kind)
        if kind == "iframe":  # raw bytes: the store does not know their type
            kind = _kind_of_bytes(store.read_range(uri, length=64) or b"")
        if kind == "waveform":
            return _Preview(kind, size, svg=_file_sparkline(store.read(uri) or b""))
        if kind in ("text", "json"):
            head = (store.read_range(uri, length=1024) or b"").decode("utf-8", errors="replace")
            return _Preview(kind, size, text="\n".join(head.splitlines()[:5]))
        return _Preview(kind, size)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return _Preview(kind)


def _kind_of_bytes(head: bytes) -> str:
    mime = sniff_mime(head)
    family = mime.partition("/")[0]
    if family in ("image", "video"):
        return family
    return {"application/pdf": "pdf", "text/html": "html", "text/plain": "text"}.get(mime, "file")


def _file_sparkline(payload: bytes) -> str:
    """The curve of a stored ``Waveform`` (``Y``) or ``XYData`` (``x``, ``y``)."""
    with np.load(io.BytesIO(payload), allow_pickle=False) as data:
        if "Y" in data:
            return sparkline(data["Y"])
        return sparkline(data["y"], data["x"])


def _channel_sparkline(run_id: str, uri: str) -> str:
    """The curve of the one capture *uri* names; empty for a whole channel, which is never
    read for a preview, and for a sample that is not a capture."""
    if parse_channel_uri(uri).sample_offset is None:
        return ""
    table = load_artifact_ref(run_id, uri)
    if not isinstance(table, pa.Table) or table.num_rows != 1 or "value" not in table.column_names:
        return ""
    value = table.column("value").combine_chunks()
    if not pa.types.is_list(value.type) or not (
        pa.types.is_floating(value.type.value_type) or pa.types.is_integer(value.type.value_type)
    ):
        return ""
    return sparkline(value.flatten().to_numpy(zero_copy_only=False))


def sparkline(y: np.ndarray, x: np.ndarray | None = None) -> str:
    """A small curve without axes, as SVG; empty when there are no two points to join."""
    y = np.asarray(y, dtype=float)
    x = np.arange(len(y), dtype=float) if x is None else np.asarray(x, dtype=float)
    kept = m4_table(pa.table({"x": x, "value": y}), 4 * _SPARK_COLUMNS)
    xs, ys = kept["x"].to_numpy(), kept["value"].to_numpy()
    finite = np.isfinite(xs) & np.isfinite(ys)
    xs, ys = xs[finite], ys[finite]
    if len(xs) < 2:
        return ""

    def scaled(v: np.ndarray, size: float) -> np.ndarray:
        span = float(v.max() - v.min())
        return (v - v.min()) / span * size if span else np.full(len(v), size / 2)

    points = " ".join(
        f"{px:.1f},{py:.1f}" for px, py in zip(scaled(xs, 100), 38 - scaled(ys, 36), strict=True)
    )
    return (
        '<svg viewBox="0 0 100 40" preserveAspectRatio="none" style="width:100%;height:6rem">'
        f'<polyline points="{points}" fill="none" stroke="var(--tk-accent)" stroke-width="1.5" '
        'vector-effect="non-scaling-stroke"/></svg>'
    )

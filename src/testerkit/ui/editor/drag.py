"""Drag an item of the column or a row of the list to a place between rows, with a mouse or a
pen; the keyboard and the phone have buttons for the same.

An element with ``data-drag`` (a token; ``data-ghost`` is its text) is dragged. It is dropped
between the ``data-zone-row`` children of an element with ``data-zone`` (a key). The browser
sends ``tk_drag`` when a drag starts and ``tk_drop`` when it ends over a place. The page
answers the first with the places that refuse, each with its reason, so the rules stay on the
server.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping

from nicegui import ui
from pydantic import BaseModel, ConfigDict


class Drop(BaseModel):
    """What was dropped, and before which row of which zone."""

    model_config = ConfigDict(frozen=True)

    token: str
    zone: str
    index: int


DRAG_SCRIPT = """<script>
(() => {
  let drag = null, swallow = false;
  const clear = () => document.querySelectorAll(".tk-drop").forEach((e) => e.remove());

  // the gap between rows that is nearest to the pointer
  function gapAt(x, y) {
    const list = document.querySelector(".tk-list");
    const box = list?.getBoundingClientRect();
    if (!box || x < box.left || x > box.right || y < box.top || y > box.bottom) return null;
    let best = null;
    for (const zone of list.querySelectorAll("[data-zone]")) {
      const rows = [...zone.querySelectorAll("[data-zone-row]")]
        .map((r) => r.getBoundingClientRect());
      const ys = rows.length
        ? [...rows.map((r) => r.top), rows.at(-1).bottom]
        : [zone.getBoundingClientRect().top];
      ys.forEach((at, index) => {
        const far = Math.abs(y - at);
        if (!best || far < best.far) best = {far, at, index, zone: zone.dataset.zone};
      });
    }
    return best && {...best, top: best.at - box.top + list.scrollTop, list};
  }

  function show(x, y) {
    clear();
    const gap = gapAt(x, y);
    drag.gap = gap;
    if (!gap) return;
    const line = document.createElement("div");
    const why = window.tkRefused?.[gap.zone + "|" + gap.index];
    line.className = why ? "tk-drop tk-bad" : "tk-drop";
    line.style.top = gap.top - 1 + "px";
    if (why) line.appendChild(document.createElement("span")).textContent = why;
    gap.list.appendChild(line);
  }

  addEventListener("pointerdown", (event) => {
    const el = event.target.closest?.("[data-drag]");
    if (!el || event.button) return;
    drag = {x: event.clientX, y: event.clientY, token: el.dataset.drag,
            ghost: el.dataset.ghost || "", on: false};
  });
  addEventListener("pointermove", (event) => {
    if (!drag) return;
    if (!drag.on) {
      if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
      drag.on = true;
      window.tkRefused = {};
      emitEvent("tk_drag", {token: drag.token});
      drag.el = document.createElement("div");
      drag.el.className = "tk-ghost-drag";
      drag.el.textContent = drag.ghost;
      document.querySelector(".tk-frame").appendChild(drag.el);
    }
    event.preventDefault();
    getSelection()?.removeAllRanges();
    drag.el.style.left = event.clientX + 12 + "px";
    drag.el.style.top = event.clientY + 26 + "px";
    show(event.clientX, event.clientY);
  });
  function end(event) {
    if (!drag) return;
    const done = drag;
    drag = null;
    done.el?.remove();
    clear();
    if (!done.on) return;
    swallow = true;
    setTimeout(() => { swallow = false; }, 50);
    if (event.type === "pointerup" && done.gap)
      emitEvent("tk_drop", {token: done.token, zone: done.gap.zone, index: done.gap.index});
  }
  addEventListener("pointerup", end);
  addEventListener("pointercancel", end);
  addEventListener("click", (event) => {
    if (swallow) { event.stopPropagation(); event.preventDefault(); }
  }, true);
})();
</script>"""


def on_drag(start: Callable[[str], Mapping[str, str]], drop: Callable[[Drop], None]) -> None:
    """Listen for drags of this page. ``start`` gives, for a token, the reason of every place
    that refuses it, keyed ``zone|index``."""
    ui.add_body_html(DRAG_SCRIPT)

    def started(token: str) -> None:
        ui.run_javascript(f"window.tkRefused = {json.dumps(dict(start(token)))}")

    ui.on("tk_drag", lambda e: started(str(e.args["token"])))
    ui.on("tk_drop", lambda e: drop(Drop.model_validate(e.args)))


def draggable(element: ui.element, token: str, ghost: str) -> None:
    element.props["data-drag"] = token
    element.props["data-ghost"] = ghost


def zone_row(element: ui.element) -> None:
    element.props["data-zone-row"] = "1"


def zone(element: ui.element, key: str) -> ui.element:
    element.props["data-zone"] = key
    return element

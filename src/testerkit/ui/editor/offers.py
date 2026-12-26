"""A field that offers what can be typed in it while it has the focus.

A tap or a click on a choice fills it in. With keys, the arrows pick one, Enter takes it and
Escape closes the list. Typing narrows the list, and any other text can be typed. The
browser shows and walks the list; the choice reaches the server as a click.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from nicegui import ui

if TYPE_CHECKING:
    from testerkit.ui.editor.controls import Field

OFFERS_SCRIPT = """<script>
(() => {
  let taken = 0;  // when a choice was last taken: its field keeps the focus, closed
  const boxOf = (el) => el.closest?.(".tk-offering");
  const rows = (box) => [...box.querySelectorAll(".tk-offer:not([hidden])")];
  function show(box, typed = "") {
    for (const row of box.querySelectorAll(".tk-offer")) {
      row.hidden = !row.dataset.value.toLowerCase().includes(typed.toLowerCase());
      row.classList.remove("tk-at");
    }
    box.classList.toggle("tk-open", rows(box).length > 0);
    box.querySelector(".tk-offers")?.scrollIntoView({block: "nearest"});
  }
  const close = (box) => box.classList.remove("tk-open");
  document.addEventListener("focusin", (event) => {
    const box = boxOf(event.target);
    if (box && event.target.tagName === "INPUT" && Date.now() - taken > 600) show(box);
  });
  document.addEventListener("focusout", (event) => {
    const box = boxOf(event.target);
    if (box && !box.contains(event.relatedTarget)) close(box);
  });
  document.addEventListener("input", (event) => {
    const box = boxOf(event.target);
    if (box && event.isTrusted) show(box, event.target.value);
  });
  document.addEventListener("click", (event) => {
    const box = boxOf(event.target);
    if (!box) return;
    if (event.target.closest(".tk-offer")) { taken = Date.now(); close(box); }
    else if (event.target.tagName === "INPUT") show(box);
  }, true);
  // the field keeps the focus, so it is not read before the choice is in it
  document.addEventListener("mousedown", (event) => {
    if (event.target.closest?.(".tk-offers")) event.preventDefault();
  });
  document.addEventListener("keydown", (event) => {
    const box = boxOf(event.target);
    if (!box) return;
    const open = box.classList.contains("tk-open");
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (step) {
      event.preventDefault();
      if (!open) show(box);
      const list = rows(box);
      if (!list.length) return;
      const at = list.findIndex((row) => row.classList.contains("tk-at"));
      list[at]?.classList.remove("tk-at");
      const size = list.length;
      const to = at < 0 ? (step > 0 ? 0 : size - 1) : (at + step + size) % size;
      list[to].classList.add("tk-at");
      list[to].scrollIntoView({block: "nearest"});
      return;
    }
    const picked = open && box.querySelector(".tk-offer.tk-at");
    if (event.key === "Enter" && picked) {
      event.preventDefault();
      event.stopPropagation();
      picked.click();
    } else if (event.key === "Enter") {
      close(box);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      close(box);
    }
  }, true);
})();
</script>"""


def offering(field: Field, box: ui.element, offers: Sequence[tuple[str, str]]) -> None:
    """Draw the list of ``field`` inside ``box``, which holds both. Each offer is the text it
    puts in the field and what that is, shown in grey."""
    with box, ui.element("div").classes("tk-offers") as listed:
        listed.props["role"] = "listbox"
        for text, what in offers:
            row = ui.element("button").classes("tk-offer")
            row.props["type"] = "button"
            row.props["role"] = "option"
            row.props["tabindex"] = "-1"
            row.props["data-value"] = text
            row.on("click", lambda _, text=text: field.take(text))
            with row:
                ui.label(text).classes("inline")
                if what:
                    ui.label(what).classes("tk-mute")

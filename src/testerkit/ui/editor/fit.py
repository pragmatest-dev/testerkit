"""A line of chips that shows each one whole.

An element with the class ``tk-fit`` holds chips, the most important first, and ends with
:func:`more_chip`. Where they do not fit, the last ones are hidden and that chip says how
many, with their text in its title. A first chip that is wider than the line shows its
``data-short`` words instead, and is cut only when there are none. The browser does this, since
only it knows the widths.
"""

from __future__ import annotations

from testerkit.ui.editor.elements import el

FIT_SCRIPT = """<script>
(() => {
  function fit(box) {
    const more = box.querySelector(":scope > .tk-more");
    if (!more) return;
    const chips = [...box.children].filter((chip) => chip !== more);
    chips.forEach((chip) => { chip.hidden = false; chip.classList.remove("tk-cut", "tk-short"); });
    more.hidden = true;
    const over = () => box.scrollWidth > box.clientWidth;
    let shown = chips.length;
    while (shown > 1 && over()) {
      chips[--shown].hidden = true;
      const rest = chips.slice(shown);
      more.hidden = false;
      more.dataset.more = "+" + rest.length;
      more.title = rest.map((chip) => chip.title || chip.textContent).join("; ");
    }
    if (shown && over() && chips[0].dataset.short) chips[0].classList.add("tk-short");
    if (shown && over()) chips[0].classList.add("tk-cut");
  }
  let waiting = false;
  function all() {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      document.querySelectorAll(".tk-fit").forEach(fit);
    });
  }
  const watched = {childList: true, subtree: true, characterData: true};
  new MutationObserver(all).observe(document, watched);
  addEventListener("resize", all);
  document.fonts?.ready.then(all);
})();
</script>"""


def more_chip() -> None:
    """The last chip of a ``tk-fit`` line, which counts those that do not fit."""
    el("span", "tk-chip tk-more").props["hidden"] = True

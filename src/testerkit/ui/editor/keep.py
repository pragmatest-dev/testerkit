"""The browser's part of keeping typed text and the cursor when a list or panel is redrawn.

A redraw makes new fields. Text the server has not taken yet, and the cursor, go to the
field of the same name, or at the same place, of the same item. The server says which text
it has in the frame's ``data-seen``.
"""

KEEP_SCRIPT = """<script>
(() => {
  const BOXES = [".tk-panel", ".tk-list"];
  const CONTROLS = "input, textarea, button, a[href]";
  const typed = new Map();  // by element: what was typed into it
  let focus = null;

  // data-keep where a row's label changes with what it holds
  const nameOf = (el) =>
    el.dataset.keep || el.getAttribute("aria-label") || el.textContent.trim();
  const controls = (box) => [...document.querySelector(box)?.querySelectorAll(CONTROLS) ?? []];

  function placeOf(el) {
    const box = BOXES.find((selector) => el.closest?.(selector));
    if (!box || !el.matches(CONTROLS)) return null;
    const all = controls(box);
    const name = nameOf(el);
    return {
      el, box, name,
      item: document.querySelector(box).dataset.item,
      nth: all.filter((other) => nameOf(other) === name).indexOf(el),
      at: all.indexOf(el),
    };
  }

  function find(place) {
    const box = document.querySelector(place.box);
    if (!box || box.dataset.item !== place.item) return null;
    const all = controls(place.box);
    const named = all.filter((other) => nameOf(other) === place.name)[place.nth];
    if (named) return named;
    // only in the panel, and only a field: another row or button must not take its place
    const there = place.box === ".tk-panel" && place.el.matches("input") ? all[place.at] : null;
    return there?.matches("input") ? there : null;
  }

  function put(el, text) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    setter.call(el, text);
    el.tkTyped = text;  // still what was typed, for Save
    el.dispatchEvent(new Event("input", {bubbles: true}));
  }

  document.addEventListener("focusin", (event) => { focus = placeOf(event.target); });
  document.addEventListener("focusout", (event) => {
    const el = event.target;
    setTimeout(() => {
      if (focus?.el === el && el.isConnected && document.activeElement !== el) focus = null;
    });
  });
  document.addEventListener("input", (event) => {
    const el = event.target;
    if (!event.isTrusted || el.tagName !== "INPUT" || el.closest(".q-select")) return;
    const place = placeOf(el);
    if (place) typed.set(el, {...place, text: el.value});
  }, true);

  function restore() {
    const seen = JSON.parse(document.querySelector(".tk-frame")?.dataset.seen || "{}");
    const focused = focus && !focus.el.isConnected ? focus : null;
    for (const [el, entry] of typed) {
      if (el.isConnected) {
        // the server has the text, or has written something else over it: nothing to keep
        if (seen[el.id] === entry.text || el.value !== entry.text) typed.delete(el);
        continue;
      }
      typed.delete(el);
      if (seen[el.id] === entry.text) continue;
      const found = find(entry);
      if (!found) continue;
      put(found, entry.text);
      typed.set(found, {...placeOf(found), text: entry.text});
      // left before the server had it: leave the new field too, so that the server takes it,
      // in a later turn, because the field sends its value first
      const leave = () => found.dispatchEvent(new FocusEvent("focusout", {bubbles: true}));
      if (el !== focused?.el) setTimeout(leave);
    }
    if (!focused) return;
    const found = find(focused);
    if (!found) return;
    const text = typed.get(found)?.text;
    found.focus({preventScroll: true});
    if (found.matches("input")) {
      // as after Tab: what is there is selected, and typing replaces it
      if (text === undefined) found.select();
      else if (found.type === "text") found.setSelectionRange(text.length, text.length);
    }
  }

  new MutationObserver(restore).observe(document, {childList: true, subtree: true});
})();
</script>"""

# the arrow keys move along a row of tabs and open the one they reach
TAB_KEYS_SCRIPT = """<script>
document.addEventListener("keydown", (event) => {
  const step = {ArrowLeft: -1, ArrowRight: 1}[event.key];
  const tab = step && event.target.closest?.('[role="tablist"] [role="tab"]');
  if (!tab) return;
  event.preventDefault();
  const tabs = [...tab.parentElement.querySelectorAll('[role="tab"]')];
  const next = tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length];
  next.focus();
  next.click();
});
</script>"""

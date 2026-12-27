"""The colour of each outcome, for the operator UI and the run report (Y326).

A filled chip ran, an outline did not. The word always stays beside the colour.
"""

from typing import Any

# Display word of an outcome or status → colour family.
_HUES = {
    "passed": "emerald",
    "done": "grey",
    "failed": "red",
    "errored": "amber",
    "terminated": "amber",
    "aborted": "red",
    "running": "blue",
    "skipped": "outline",
    "waiting": "outline",
    "never ran": "outline",
}

# Colour family → (Tailwind classes of the chip, class of a number, background, text, border,
# timeline bar). The hex values are the Tailwind shades of the classes; each text has a contrast
# above 4.5:1 on its background.
_LOOKS = {
    "emerald": ("bg-emerald-100 text-emerald-800", "text-emerald-600")
    + ("#d1fae5", "#065f46", "#d1fae5", "#10b981"),
    "grey": ("bg-slate-200 text-slate-700", "text-slate-700")
    + ("#e2e8f0", "#334155", "#e2e8f0", "#64748b"),
    "red": ("bg-red-100 text-red-800", "text-red-600")
    + ("#fee2e2", "#991b1b", "#fee2e2", "#ef4444"),
    "amber": ("bg-amber-100 text-amber-800", "text-amber-600")
    + ("#fef3c7", "#92400e", "#fef3c7", "#f59e0b"),
    "blue": ("bg-blue-100 text-blue-800", "text-blue-600")
    + ("#dbeafe", "#1e40af", "#dbeafe", "#3b82f6"),
    "outline": ("bg-white text-slate-700 ring-1 ring-inset ring-slate-500", "text-slate-500")
    + ("#ffffff", "#334155", "#64748b", "#ffffff"),
}


def _look(word: str | None) -> tuple[str, str, str, str, str, str]:
    return _LOOKS[_HUES.get((word or "").lower().replace("_", " "), "outline")]


def outcome_classes(word: str) -> str:
    """Tailwind classes of the chip for an outcome or status."""
    return _look(word)[0]


def outcome_number_class(word: str) -> str:
    """Tailwind class of a number that counts an outcome."""
    return _look(word)[1]


def outcome_css(word: str) -> str:
    """The chip as a style, for a page without Tailwind."""
    _, _, background, text, border, _ = _look(word)
    return f"background:{background};color:{text};border:1px solid {border}"


def outcome_bar(word: str | None) -> tuple[dict[str, Any], str]:
    """The ECharts style of a timeline bar, and the colour of its label."""
    _, _, _, text, border, fill = _look(word)
    if fill == "#ffffff":
        return {"color": fill, "borderColor": border, "borderWidth": 1}, text
    return {"color": fill}, "#fff"

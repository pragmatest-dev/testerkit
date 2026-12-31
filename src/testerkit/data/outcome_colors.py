"""The colour of each outcome, for the operator UI and the run report (Y326).

Which outcome has which name is here; what a name looks like is in theme.css.

A filled chip ran, an outline did not. The word always stays beside the colour.
"""

from typing import Any

from testerkit.data.theme_values import six_digits, theme_values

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
    "not started": "outline",
}

# Colour family → (classes of the chip, class of a number, and the theme's names for the chip's
# background, text and border and for the timeline bar). The values are in theme.css.
_LOOKS = {
    "emerald": ("bg-pass-soft text-pass", "text-pass", "pass-soft", "pass", "pass-soft", "pass"),
    "grey": ("bg-skip-soft text-text", "text-text", "skip-soft", "text", "skip-soft", "skip"),
    "red": ("bg-fail-soft text-fail", "text-fail", "fail-soft", "fail", "fail-soft", "fail"),
    "amber": ("bg-warn-soft text-warn", "text-warn", "warn-soft", "warn", "warn-soft", "warn"),
    "blue": ("bg-run-soft text-run", "text-run", "run-soft", "run", "run-soft", "run"),
    "outline": ("bg-raised text-text ring-1 ring-inset ring-skip", "text-muted")
    + ("surface-raised", "text", "skip", ""),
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
    """The chip as a style, for a page without the stylesheet: the light values."""
    values = theme_values()
    _, _, background, text, border, _ = _look(word)
    return f"background:{values[background]};color:{values[text]};border:1px solid {values[border]}"


def outcome_bar(word: str | None) -> tuple[dict[str, Any], str]:
    """The ECharts style of a timeline bar, and the colour of its label."""
    values = {name: six_digits(value) for name, value in theme_values().items()}
    _, _, _, text, border, fill = _look(word)
    if not fill:  # did not run: an outline
        style = {"color": values["surface-raised"], "borderColor": values[border], "borderWidth": 1}
        return style, values[text]
    return {"color": values[fill]}, values["on-accent"]

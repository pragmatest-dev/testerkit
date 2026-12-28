"""A prompt of a step, as the Prompt tab shows it. No UI code here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.values import as_list, as_map, plain, unit_text, words_text

if TYPE_CHECKING:
    from testerkit.ui.pages.sequences.editor_data import Sequence

KINDS = {"confirm": "Confirm", "choice": "Choose", "number": "Number", "text": "Text"}
"""The kinds of a question, as the file writes them and as the page calls them."""


class Question(BaseModel):
    model_config = ConfigDict(frozen=True)

    message: str = ""
    kind: str = "confirm"
    choices: list[str] = []
    choices_text: str = ""
    right: str = ""
    """The right answer of a choice."""
    unit: str = ""
    low: float | None = None
    high: float | None = None
    judged: bool = False
    """Whether the file states a limit."""
    editable: bool = True
    """Whether the tab can set the limit; not one that states more than it has fields for."""
    judged_text: str = ""
    """What the tab says of a limit it does not set."""


def written(held: dict[str, Any]) -> dict[str, Any]:
    """A step's question as a mapping; the one-line form is its text."""
    found = held.get("prompt")
    return {"message": found} if isinstance(found, str) else as_map(found)


def _number(value: Any) -> bool:
    return value is None or (isinstance(value, int | float) and not isinstance(value, bool))


def _editable(kind: str, limit: dict[str, Any], unit: str) -> bool:
    if unit and limit.get("unit", unit) != unit:
        return False
    keys = set(limit) - {"unit"}
    if kind == "number":
        return keys <= {"low", "high"} and all(_number(limit.get(k)) for k in keys)
    if kind == "choice":
        return (
            keys <= {"nominal", "comparator"}
            and limit.get("comparator", "EQ") == "EQ"
            and isinstance(limit.get("nominal", ""), str)
        )
    return False


def _judged_text(kind: str, limit: dict[str, Any], editable: bool) -> str:
    if editable:
        return ""
    nominal = limit.get("nominal")
    comparator = limit.get("comparator", "EQ")
    if kind == "text" and isinstance(nominal, str) and comparator in ("EQ", "NE"):
        said = "Right answer" if comparator == "EQ" else "Judged: any answer but"
        return f"{said}{':' if comparator == 'EQ' else ''} {nominal}. Set in the file."
    if kind == "number" and (ends := _ends(limit)):
        return f"Judged by the limit in the file, {ends}."
    return "Judged by the limit in the file."


def _ends(limit: dict[str, Any]) -> str:
    """A limit that is its ends and their unit, in words: "3.2 to 3.4 V"."""
    low, high, unit = limit.get("low"), limit.get("high"), limit.get("unit")
    if set(limit) - {"low", "high", "unit"} or not unit or not (_number(low) and _number(high)):
        return ""
    if low is not None and high is not None:
        said = f"{plain(low)} to {plain(high)}"
    elif low is not None:
        said = f"from {plain(low)}"
    elif high is not None:
        said = f"up to {plain(high)}"
    else:
        return ""
    return f"{said} {unit_text(unit)}"


def question_of(sequence: Sequence, step: str) -> Question:
    found = written(sequence.steps[step])
    kind = str(found.get("prompt_type") or "confirm")
    limit = as_map(found.get("limit"))
    judged = "limit" in found
    unit = str(found.get("unit") or limit.get("unit") or "")
    choices = [plain(choice) for choice in as_list(found.get("choices"))]
    editable = kind in ("number", "choice") and (not judged or _editable(kind, limit, unit))
    low, high = limit.get("low"), limit.get("high")
    return Question(
        message=str(found.get("message") or ""),
        kind=kind,
        choices=choices,
        choices_text=words_text(choices),
        right=str(limit.get("nominal", "")) if editable and kind == "choice" else "",
        unit=unit,
        low=low if editable and kind == "number" else None,
        high=high if editable and kind == "number" else None,
        judged=judged,
        editable=editable,
        judged_text=_judged_text(kind, limit, editable) if judged else "",
    )


def kind_change(found: dict[str, Any], kind: str) -> tuple[dict[str, Any], list[str]]:
    """``found`` as a question of ``kind``, and what that kind cannot have and was dropped."""
    now = {**found, "prompt_type": kind}
    dropped = []
    if kind != "choice" and now.pop("choices", None) is not None:
        dropped.append("choices")
    if kind != "number" and now.pop("unit", None) is not None:
        dropped.append("unit")
    if "limit" in now:
        limit = as_map(now["limit"])
        answer = isinstance(limit.get("nominal"), str)
        keeps = {
            "confirm": False,
            "number": bool(set(limit) - {"unit", "comparator"}) and not answer,
            "choice": answer or not set(limit) - {"unit", "comparator"},
            "text": answer,
        }.get(kind, True)
        if not keeps:
            del now["limit"]
            dropped.append("right answer" if answer else "limit")
    return now, dropped

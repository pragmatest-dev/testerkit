"""The parts the config editors are built from.

Each part takes plain values and calls back; none of them reads or writes a file.
"""

from testerkit.ui.editor.controls import (
    Field,
    Segmented,
    button,
    chip,
    choice,
    number_field,
    segmented,
    text_field,
)
from testerkit.ui.editor.dialogs import FileDiff, Problem, problem_list, save_dialog
from testerkit.ui.editor.frame import ChangeNote, EditorFrame, PanelTab, SidePanel, Tab
from testerkit.ui.editor.marks import (
    Mark,
    calibration_timeline,
    limit_strip,
    limit_strip_svg,
    range_ruler,
    timeline_axis,
)

__all__ = [
    "ChangeNote",
    "EditorFrame",
    "Field",
    "FileDiff",
    "Mark",
    "PanelTab",
    "Problem",
    "Segmented",
    "SidePanel",
    "Tab",
    "button",
    "calibration_timeline",
    "chip",
    "choice",
    "limit_strip",
    "limit_strip_svg",
    "number_field",
    "problem_list",
    "range_ruler",
    "save_dialog",
    "segmented",
    "text_field",
    "timeline_axis",
]

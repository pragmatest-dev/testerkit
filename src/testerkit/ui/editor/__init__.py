"""What the config editors are built from.

A new editor is a subclass of :class:`~testerkit.ui.editor.page.EditorPage` and a page
function that awaits ``open_page(page, created=bool(new))``:

- state ``kind``, ``folder``, ``route``, ``title``, ``hint``, ``phone_hint``, ``new_stem``,
  ``new_content``, ``new_note``; ``one_file = False`` lists every file of the kind as a row
  (no file picker) at ``{route}/edit``, else one file is edited at ``{route}/{id}/edit``;
- ``disk_ids``, ``broken``: the files there are, and why one does not load;
- ``read``, ``tabs``, ``first``, ``list_key``, ``draw_list``: rows made with ``row``, cells with
  ``cell``, kept current with ``on_list``;
- ``selection``, ``panel_key``, ``draw_panel``: ``show``, ``delete_button``, ``yaml_view``,
  ``on_panel``;
- ``editor``: a :class:`~testerkit.ui.editor.changes.FileEditor`, through which ``apply``
  makes every change; ``named_by`` for a rename, ``place`` for a problem.

Keys are ``"settings"`` for the file itself and anything else for a row. Saving, undo,
New, the problem list, notes and conflicts need nothing more. Plain elements, values and
reading other files are in ``elements``, ``values`` and ``project``.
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

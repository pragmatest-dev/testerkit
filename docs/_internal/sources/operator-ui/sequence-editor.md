# operator-ui/sequence-editor
Checked: 222d109c
Code:
- src/testerkit/ui/pages/sequences/editor.py
- src/testerkit/ui/pages/sequences/editor_data.py
- src/testerkit/ui/pages/sequences/library.py
- src/testerkit/ui/pages/sequences/profile_layer.py
- src/testerkit/ui/pages/sequences/profile_ui.py
- src/testerkit/ui/pages/sequences/question.py
- src/testerkit/ui/pages/sequences/references.py
Decisions: none
Claims:
- the list, adding, ordering, the Prompt tab, properties: sequences/editor.py, editor_data.py, question.py
- the Profiles section: sequences/profile_layer.py, profile_ui.py, editor_data.py (changes, own_line, layer_chips)
- the page is carried over from the reference page of the editor branch
Runs:
- tests/test_ui/test_editor_sequences.py, test_editor_sequence_steps.py, test_editor_sequence_questions.py, test_editor_sequence_profile_layer.py

# reference/files-schema
Checked: d3a8a21b
Code:
- src/testerkit/data/files/models.py
- src/testerkit/data/files/store.py
- src/testerkit/data/files/serializers.py
- src/testerkit/files.py
Decisions: none
Claims:
- role and address stay empty: files.write and files.stream do not pass them on
- endings and media types: data/files/serializers.py
- numbered names: data/files/store.py
- `_content`, files kept once: data/files/store.py, FileStore._keep_content
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- the record on the page, of a file saved with files.write

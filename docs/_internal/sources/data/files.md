# data/files
Checked: 9edc7f8b
Code:
- src/testerkit/data/files/store.py
- src/testerkit/data/_catalog_keys.py
- src/testerkit/data/files/serializers.py
- src/testerkit/data/files/streaming.py
- src/testerkit/data/files/models.py
- src/testerkit/data/ref.py
- src/testerkit/data/retention.py
- src/testerkit/files.py
- src/testerkit/execution/harness.py
Decisions: none (no recorded reason for the files store; asked of the owner)
Claims:
- "once pruning has removed the events", "removes after a day": src/testerkit/ui/pages/results/prompt_pictures.py; src/testerkit/data/retention.py, _prune_part_files
- "Files kept once": src/testerkit/data/files/store.py, FileStore._keep_content; src/testerkit/data/_catalog_keys.py, CONTENT_FOLDER; src/testerkit/data/retention.py, _prune_files_ref_aware (date folders only); src/testerkit/replication.py, read_new_file_records; Y218 (110)
- "`_` for a character that isn't possible in a file name": src/testerkit/data/_catalog_keys.py, file_name_part; src/testerkit/data/files/store.py, FileStore._claim_key
- "The type of the value decides the format of the file": src/testerkit/data/files/serializers.py, _register_builtins; src/testerkit/data/ref.py, classify_value; src/testerkit/execution/harness.py, Context.observe
- "saved with Python's `pickle`", "a warning that names the type": src/testerkit/data/files/serializers.py, find_serializer
- "A saved file is not overwritten": src/testerkit/data/files/store.py, FileStore._unique_filename
- "The link has the date, the session and the name", "stays valid when the whole data directory moves": src/testerkit/data/files/store.py, FileStore._resolve_key
- "no step links to it": src/testerkit/files.py, write, stream (neither records an output)
- "deletes a file that no saved run links to": src/testerkit/data/retention.py, _prune_files_ref_aware
- the format table: src/testerkit/data/files/streaming.py, register_format calls
- "The link is known as soon as the stream is open": src/testerkit/data/files/streaming.py, _BaseSink.uri
- a curve and a waveform: src/testerkit/data/models.py, XYData, Waveform; src/testerkit/execution/harness.py, Context.observe
Runs:
- pytest --uut-serial SN001 (copy of examples/10-artifacts-and-byte-streams): the file tree and the link
- the same project with tests that save one name twice, an unknown type, a Path, a growing file without observe, a growing file whose test raises, and format="mp4": names, warning, links and error as on the page
- testerkit data prune --older-than 90d --store files --dry-run with the clock 100 days ahead: names the unlinked files only
- a test that observes `shot` twice, an XYData and a Waveform: the output links shot_2.bin; the curve is a .npz file, the waveform a channel

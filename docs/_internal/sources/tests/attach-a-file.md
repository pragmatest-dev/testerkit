# tests/attach-a-file
Checked: 9edc7f8b
Code:
- examples/10-artifacts-and-byte-streams/drivers/scene.py
- examples/10-artifacts-and-byte-streams/drivers/psu.py
- src/testerkit/files.py
- src/testerkit/execution/harness.py
- src/testerkit/data/ref.py
- src/testerkit/data/files/store.py
- src/testerkit/data/files/serializers.py
- src/testerkit/data/files/streaming.py
- src/testerkit/ui/components/artifact_viewer.py
- src/testerkit/ui/components/artifact_grid.py
Decisions: none
Claims:
- "copies the file and keeps its ending": src/testerkit/data/files/store.py, FileStore.write; src/testerkit/data/files/serializers.py, _write_path; run below
- "A path written as text saves only the text": src/testerkit/data/ref.py, classify_value; run below
- "both files are kept, but the run's Files tab shows only the last", "but not on the run's Files tab": src/testerkit/data/files/store.py, _unique_filename; src/testerkit/ui/components/artifact_grid.py, files_by_step; run below
- "adds bytes as they are", "Text must be encoded first": src/testerkit/data/files/streaming.py, _RawByteSink.write; run below
- the table of values, "saved as a Python pickle, .pkl, and a warning names its class": src/testerkit/data/files/serializers.py, _register_builtins, find_serializer
- "TesterKit calls testerkit_serialize with the Path": src/testerkit/data/files/serializers.py, _write_protocol; run below
- "open on the page", "open in a new browser tab or are downloaded": src/testerkit/ui/components/artifact_viewer.py, viewer_for; src/testerkit/ui/components/artifact_grid.py, opened
Runs (copy of examples/10-artifacts-and-byte-streams):
- the test files of the page, extracted from it: passed; the CSV file has the two lines
- the original deleted after observe: the copy is saved
- observe("screen", "/tmp/screen.png"): the text is the output
- observe with a missing Path: errored; the message on the page
- one name for two files: same.txt and same_2.txt saved, the test refers to same_2.txt
- an error inside files.stream after one write: the bytes are saved and the test refers to the file
- files.stream without observe: the file is saved, not listed under a test
- a text chunk with format="raw": TypeError
- an object without a format: .pkl and a RuntimeWarning
- testerkit serve and a headless browser: Files tab, a card for each file under its test; the image, the raw text log and the JSON report opened on the page
- the page's conftest.py, PSU functions and tests: passed; supply_log.jsonl has five lines

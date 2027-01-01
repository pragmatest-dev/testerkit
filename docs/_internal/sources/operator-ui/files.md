# operator-ui/files
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/files/list.py
- src/testerkit/ui/pages/files/detail.py
Decisions: none
Claims:
- "kept once ... no session": src/testerkit/data/files/store.py, FileStore._keep_content; src/testerkit/ui/pages/files/detail.py
- "newest 1000", "up to 200": files/list.py, _LIST_LIMIT, _PAGE_LIMIT
- "● live": files/list.py, _on_stream_started (subscribes from the time the page opens), _row_for_open_stream (read, not run)
- "over 2 MB, which have no preview" and the types with a preview: files/detail.py, _render_viewer
- empty states: files/list.py, _show_empty_state
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- /files with 5 files: name=burn kept in the address after a reload, 2 of 5
- since=2026-12-25T22:57:30 is compared in the time zone of the server, 2 of 5
- .json, .jsonl, .png and .bin opened
- name=zzz, and a project without files: the two empty states
- since=2026-12-25T23:16:00 and 23:18:00 around a file saved at 23:17:02 local time (UTC-7): 1 file, 0 files

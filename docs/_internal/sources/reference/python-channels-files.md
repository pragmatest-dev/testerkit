# reference/python-channels-files
Checked: 644d438b
Code:
- src/testerkit/channels.py
- src/testerkit/files.py
- src/testerkit/data/channels/index.py
- src/testerkit/data/files/serializers.py
- src/testerkit/data/files/streaming.py
- src/testerkit/execution/_state.py
Claims:
- "last_n can return the wrong samples": src/testerkit/data/channels/index.py, ORDER BY received_at (seen in a run)
- "In a connect block, give session_id": src/testerkit/files.py, _resolve_session_id; src/testerkit/execution/_state.py, resolve_session_id
- file formats: src/testerkit/data/files/serializers.py; src/testerkit/data/files/streaming.py, registered_formats

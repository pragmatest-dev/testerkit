"""UI test isolation: no page spawns the process-wide event-log subscription."""

from __future__ import annotations

import pytest

from testerkit.prompts.relay import OpenDialogs
from testerkit.ui.shared import dialogs as dialogs_module


@pytest.fixture(autouse=True)
def _no_event_log_subscription(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pages read the open questions through one process-wide subscription, opened on first
    read against the working directory's project; a test project with a bad definition would
    fail there (and a tmp project would start a daemon). Start every test with none open."""
    monkeypatch.setattr(dialogs_module, "_watched", OpenDialogs())

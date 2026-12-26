"""The operator UI's open questions come from the event log of the project the server serves
(Y218 (107)). A project that cannot be read is an honest error, never another folder."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.data_dir import project_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogOpened, DialogResponded
from testerkit.prompts.relay import OpenDialog
from testerkit.ui.shared import dialogs as dialogs_module
from testerkit.ui.shared.dialogs import PromptsUnavailableError, get_open_dialogs
from tests.polling import wait_until

_MAIN = Path(__file__).parent / "prompts_bell_main.py"
REPO_ROOT = Path(__file__).resolve().parents[2]


pytestmark = pytest.mark.real_event_log


@pytest.fixture(autouse=True)
def _no_connect_attempt_outlives_the_test() -> Any:
    """A background ``prompts-connect`` attempt must not write the failure or the connecting
    flag after its test is over: join every one, then drop the subscription state."""
    yield
    for thread in threading.enumerate():
        if thread.name == "prompts-connect":
            thread.join(30)
            assert not thread.is_alive(), "a prompts-connect attempt is still running"
    dialogs_module.reset_open_dialogs()


@pytest.fixture
def broken_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The served project is one whose ``testerkit.yaml`` does not load."""
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: [\n")
    monkeypatch.setattr(dialogs_module, "served_project_root", lambda: tmp_path)
    return tmp_path


def _failure_message() -> str:
    """The reason the subscription could not open, once its background attempt has failed (the
    read itself never waits for the attempt)."""

    def probe() -> str | None:
        try:
            get_open_dialogs()
        except PromptsUnavailableError as exc:
            return str(exc)
        return None

    return wait_until(probe, timeout=60, what="the failed attempt to be reported")


def test_a_project_that_cannot_be_read_is_an_error_not_another_data_folder(
    broken_project: Path,
) -> None:
    assert _failure_message(), "the message says why"
    assert dialogs_module._watched is None, "nothing was cached"


def test_a_failed_attempt_is_tried_again_so_a_fixed_project_recovers(
    broken_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failure_message()
    # Within the pause the failure is answered without reading the project again.
    monkeypatch.setattr(dialogs_module, "served_project_root", lambda: Path("/nowhere"))
    with pytest.raises(PromptsUnavailableError):
        get_open_dialogs()
    # After the pause, and with the project readable, the subscription opens.
    monkeypatch.setattr(dialogs_module, "_RETRY_SECONDS", 0.0)
    monkeypatch.setattr(dialogs_module, "served_project_root", lambda: REPO_ROOT)

    def opened() -> bool | None:
        try:
            get_open_dialogs()
        except PromptsUnavailableError:
            pass  # the last failure stands while the retry runs
        return dialogs_module.prompts_ready() or None

    wait_until(opened, timeout=60, what="the subscription to open")


def test_opening_the_subscription_never_blocks_the_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bell reads on the UI's event loop: the daemon start and the open-questions query
    run in the background, and the read answers at once with no questions."""
    release = threading.Event()
    real = dialogs_module.watch_open_dialogs

    def slow(store: EventStore) -> Any:
        release.wait(30)
        return real(store)

    monkeypatch.setattr(dialogs_module, "watch_open_dialogs", slow)
    started = time.monotonic()
    assert get_open_dialogs() == []
    assert get_open_dialogs() == []  # a second read does not start a second attempt
    assert time.monotonic() - started < 1.0
    release.set()
    wait_until(
        lambda: dialogs_module._watched is not None or None,
        timeout=60,
        what="the subscription to open",
    )


def test_an_interrupted_attempt_is_marked_over_so_the_next_read_tries_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts: list[int] = []

    def interrupted(store: EventStore) -> Any:
        attempts.append(1)
        if len(attempts) == 1:
            raise KeyboardInterrupt
        raise OSError("still broken")  # the retry, on its own thread

    monkeypatch.setattr(dialogs_module, "watch_open_dialogs", interrupted)
    monkeypatch.setattr(dialogs_module, "_RETRY_SECONDS", 0.0)
    with dialogs_module._watch_lock:
        dialogs_module._connecting = True
        generation = dialogs_module._generation
    with pytest.raises(KeyboardInterrupt):
        dialogs_module._connect(generation)
    # Behaviour: the next read says why (the failure stands) and starts another attempt.
    with pytest.raises(PromptsUnavailableError):
        get_open_dialogs()
    wait_until(lambda: len(attempts) >= 2 or None, what="the next read to try again")


def test_the_failure_keeps_showing_while_a_retry_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bell must not flicker to "connecting" each time a retry begins on a broken project."""
    release = threading.Event()

    def failing(store: EventStore) -> Any:
        release.wait(30)
        raise OSError("the event log cannot be opened")

    monkeypatch.setattr(dialogs_module, "watch_open_dialogs", failing)
    monkeypatch.setattr(dialogs_module, "_RETRY_SECONDS", 0.0)
    with dialogs_module._watch_lock:
        dialogs_module._failure = (time.monotonic() - 10, "an earlier failure")
    try:
        with pytest.raises(PromptsUnavailableError, match="an earlier failure"):
            get_open_dialogs()  # starts the retry, still says unavailable
        with pytest.raises(PromptsUnavailableError, match="an earlier failure"):
            get_open_dialogs()  # while it runs
    finally:
        release.set()


def test_until_the_subscription_opens_the_prompts_are_not_ready_not_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()
    real = dialogs_module.watch_open_dialogs

    def slow(store: EventStore) -> Any:
        release.wait(30)
        return real(store)

    monkeypatch.setattr(dialogs_module, "watch_open_dialogs", slow)
    assert get_open_dialogs() == [] and not dialogs_module.prompts_ready()
    release.set()
    wait_until(lambda: dialogs_module.prompts_ready() or None, timeout=60, what="it to open")


async def test_the_bell_says_it_is_connecting_while_the_prompts_are_not_known_yet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not "No dialogs waiting": the bell does not know yet."""
    release = threading.Event()
    real = dialogs_module.watch_open_dialogs

    def slow(store: EventStore) -> Any:
        release.wait(30)
        return real(store)

    monkeypatch.setattr(dialogs_module, "watch_open_dialogs", slow)
    try:
        async with user_simulation(main_file=_MAIN) as user:
            await user.open("/")
            await user.should_see(kind=ui.label, content="Connecting to prompts", retries=50)
            await user.should_not_see(kind=ui.label, content="No dialogs waiting")
            release.set()
            wait_until(lambda: dialogs_module.prompts_ready() or None, timeout=60, what="open")
            await user.should_not_see(kind=ui.label, content="Connecting to prompts", retries=50)
    finally:
        release.set()


def test_a_broken_profile_does_not_move_the_data_folder(tmp_path: Path) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndata_dir: bench-data\n")
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "broken.yaml").write_text("not_a_key: [\n")
    assert project_data_dir(tmp_path) == tmp_path / "bench-data"


async def test_the_bell_says_prompts_are_unavailable_when_the_project_cannot_be_read(
    broken_project: Path,
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/")
        await user.should_see(kind=ui.label, content="Prompts unavailable", retries=50)


async def test_a_prompt_with_several_lines_shows_them_as_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One prompt can list everything to connect: the browser must not run the lines together."""
    message = "Connect these leads:\n1. Supply + to VIN\n2. Load + to VOUT"
    question = OpenDialog(
        id=uuid.uuid4(), type="confirm", title="Confirm", message=message, session_id="s"
    )
    monkeypatch.setattr(dialogs_module, "get_open_dialogs", lambda **_: [question])
    async with user_simulation(root=dialogs_module.create_dialog_container) as user:
        await user.open("/")
        await user.should_see(kind=ui.label, content="Supply + to VIN", retries=50)
        (label,) = user.find(kind=ui.label, content="Supply + to VIN").elements
        assert "whitespace-pre-wrap" in label.classes


def test_the_open_questions_of_the_project_reach_the_ui_through_its_real_subscription() -> None:
    """The real path, against the canonical data dir: a question emitted into the project's
    event log shows in what the pages read."""
    store = EventStore.get_shared()
    session, dialog_id = uuid.uuid4(), uuid.uuid4()
    store.emit(
        DialogOpened(
            session_id=session,
            dialog_id=dialog_id,
            dialog_type="confirm",
            title="Confirm",
            message="Cover closed?",
        )
    )
    store.flush()
    try:
        shown = wait_until(
            lambda: get_open_dialogs(session_id=str(session)) or None,
            timeout=30,
            what="the question to reach the subscription",
        )
        assert [d.id for d in shown] == [dialog_id]
    finally:
        # Answered, so it does not stay open in the project's real event log (the developer's
        # own bell, every later read).
        store.emit(
            DialogResponded(
                session_id=session,
                dialog_id=dialog_id,
                dialog_type="confirm",
                response_type="answered",
                duration_seconds=0.0,
            )
        )
        store.flush()
    wait_until(
        lambda: not get_open_dialogs(session_id=str(session)) or None,
        timeout=30,
        what="the question to close",
    )

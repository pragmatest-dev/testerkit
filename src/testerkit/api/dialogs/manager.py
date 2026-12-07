"""Dialog manager for coordinating operator interactions."""

import asyncio
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from typing import Any
from uuid import UUID

from testerkit.api.dialogs.models import (
    ChoiceDialog,
    ConfirmDialog,
    Dialog,
    DialogResponse,
    DialogType,
    ImageDialog,
    InputDialog,
)
from testerkit.api.models import DialogCreate
from testerkit.execution._state import (
    get_current_run_scope,
    get_current_site_name,
    get_current_step,
)
from testerkit.execution.dialog_events import emit_dialog_opened, emit_dialog_responded
from testerkit.execution.run_scope import launched_run_id, launched_session_id
from testerkit.prompts.core import (
    PromptCancelledError,
    PromptUnavailableError,
    auto_answer,
    auto_confirm_mode,
    current_stand_in,
    current_suggestions,
    mark_agent_answer,
    mark_stand_in_answer,
    select_value,
)

_logger = logging.getLogger(__name__)


def _queue_answer(response: Any, queue: str) -> dict[str, Any]:
    """The JSON body of a prompt queue's answer; a refusal or error is the run's
    ``PromptUnavailableError`` saying what the queue said, never an answer."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400:
        detail = body.get("detail") if isinstance(body, dict) else None
        raise PromptUnavailableError(
            f"{queue} refused the prompt (HTTP {response.status_code}): "
            f"{detail or response.text or 'no reason given'}"
        )
    return body


class DialogManager:
    """Manages operator dialogs across test runs.

    The dialog manager coordinates between test code requesting dialogs
    and the UI displaying them. It supports two modes:

    1. In-process mode (default): Uses asyncio events for local coordination
    2. HTTP mode: For test subprocesses to communicate with the server

    Usage from test code (in-process):
        manager = get_dialog_manager()
        response = await manager.confirm("Is UUT connected?")
        if response.confirmed:
            # proceed with test

    Usage from test subprocess (HTTP mode):
        manager = get_dialog_manager()  # auto-detects TESTERKIT_API_URL
        response = await manager.confirm("Is UUT connected?")
        # This POSTs to server and polls for response

    Usage from UI:
        manager = get_dialog_manager()
        dialog = manager.get_pending_dialog(run_id)
        if dialog:
            # display dialog
            manager.respond(dialog.id, DialogResponse(...))
    """

    def __init__(self, server_url: str | None = None, auto_respond: str | None = None):
        """Initialize dialog manager.

        Args:
            server_url: If provided, use HTTP mode to communicate with server.
                       If None, uses in-process mode with asyncio events.
            auto_respond: Auto-respond mode. Values:
                - "confirm": Auto-confirm confirm dialogs (others are shown)
                - "cancel": Auto-cancel all dialogs
                - None: Check TESTERKIT_AUTO_CONFIRM env var, then use normal behavior
        """
        self.server_url = server_url
        self._auto_respond = auto_respond
        self._pending: dict[UUID, Dialog] = {}
        self._responses: dict[UUID, DialogResponse] = {}
        self._events: dict[UUID, asyncio.Event] = {}
        self._listeners: list[Callable[[Dialog], None]] = []
        self._preset_responses: deque[tuple[DialogResponse, bool]] = deque()
        self._open_times: dict[UUID, float] = {}

    def add_listener(self, callback: Callable[[Dialog], None]) -> None:
        """Add a listener for new dialogs."""
        self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[Dialog], None]) -> None:
        """Remove a dialog listener."""
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify_listeners(self, dialog: Dialog) -> None:
        """Notify all listeners of a new dialog."""
        for listener in self._listeners:
            try:
                listener(dialog)
            except Exception:
                # Don't let listener errors break dialog flow, but
                # surface them to debug logs so silent UI-callback
                # failures aren't invisible.
                _logger.debug("Dialog listener raised", exc_info=True)

    def preset_response(
        self,
        confirmed: bool = True,
        choice: int | None = 0,
        choices: list[int] | None = None,
        value: str = "",
        cancelled: bool = False,
        automatic: bool = False,
    ) -> None:
        """Queue a preset response for the next dialog.

        Preset responses are consumed in FIFO order. Use this in tests
        to avoid waiting for operator input.

        Args:
            confirmed: Whether to confirm the dialog
            choice: Selected choice index (for choice dialogs)
            choices: Selected choice indices (for multi-select)
            value: Input value (for input dialogs)
            cancelled: Whether the dialog was cancelled
            automatic: Whether the auto-confirm switch gave this answer (its ``DialogResponded``
                is then ``auto_answered``)

        Example:
            manager.preset_response(confirmed=True)
            response = await manager.confirm("Ready?")  # Returns immediately
            assert response.confirmed
        """
        # dialog_id will be set when consumed
        response = DialogResponse(
            dialog_id=UUID("00000000-0000-0000-0000-000000000000"),
            confirmed=confirmed,
            choice=choice,
            choices=choices,
            value=value,
            cancelled=cancelled,
            timed_out=False,
        )
        self._preset_responses.append((response, automatic))

    def clear_preset_responses(self) -> None:
        """Clear all queued preset responses."""
        self._preset_responses.clear()

    def _get_auto_response(self, dialog: Dialog) -> tuple[DialogResponse, bool] | None:
        """Check for auto-respond mode and return immediate response if enabled.

        Checks in order:
        1. Preset responses queue
        2. Instance auto_respond setting
        3. TESTERKIT_AUTO_CONFIRM environment variable

        Returns:
            ``(response, automatic)`` if a response is ready, None otherwise; *automatic* is
            True when the auto-confirm switch (or the instance setting) gave the answer.
        """
        # Check preset responses first
        if self._preset_responses:
            response, automatic = self._preset_responses.popleft()
            # Update dialog_id to match actual dialog
            return (
                DialogResponse(
                    dialog_id=dialog.id,
                    confirmed=response.confirmed,
                    choice=response.choice,
                    choices=response.choices,
                    value=response.value,
                    cancelled=response.cancelled,
                    timed_out=False,
                ),
                automatic,
            )

        # Check instance setting, then environment variable
        auto_mode = (self._auto_respond or "").lower() or auto_confirm_mode()
        if not auto_mode:
            return None

        # Generate appropriate auto-response based on mode

        if auto_mode == "cancel":
            return DialogResponse(dialog_id=dialog.id, cancelled=True), True

        # Auto-confirm presses Continue on a confirm and nothing else: a choice or input
        # dialog has no answer to give here (its stand-in is resolved by
        # :func:`testerkit.prompts.auto_answer` before a dialog is built), so it is shown.
        if dialog.type != DialogType.CONFIRM:
            return None
        return DialogResponse(dialog_id=dialog.id, confirmed=True), True

    def _emit_dialog_opened(self, dialog: Dialog) -> None:
        """Emit a DialogOpened event: into the run's log inside a test run, else (a prompt
        at session start) into the session's log. Standalone UI / API contexts with neither
        silently no-op the event side; the dialog itself still fires."""
        emit_dialog_opened(
            get_current_run_scope(),
            dialog_id=dialog.id,
            dialog_type=dialog.type.value,
            title=dialog.title,
            message=dialog.message,
            step_name=dialog.step_name,
            blocking=dialog.blocking,
        )

    def _emit_dialog_responded(
        self,
        dialog: Dialog,
        response: DialogResponse,
        duration: float,
        *,
        auto_answered: bool = False,
    ) -> None:
        """Emit a DialogResponded event (into the same log as its DialogOpened)."""
        if response.timed_out:
            response_type = "timed_out"
        elif response.cancelled:
            response_type = "cancelled"
        elif auto_answered:
            # The auto-confirm switch gave the answer: no operator did.
            response_type = "auto_answered"
        elif response.answered_by == "agent":
            # An agent chose the answer itself (Y218 (83)); a relayed answer is the operator's.
            response_type = "agent_answered"
        else:
            # "answered" covers all non-cancelled, non-timeout responses:
            # confirm-clicked, choice-selected, input-entered. The dialog
            # type is already on the event for downstream filtering.
            response_type = "answered"

        emit_dialog_responded(
            get_current_run_scope(),
            dialog_id=dialog.id,
            dialog_type=dialog.type.value,
            response_type=response_type,
            duration_seconds=duration,
            value=response.value,
            choice=response.choice,
        )

    async def show(self, dialog: Dialog) -> DialogResponse:
        """Show a dialog and wait for response.

        Args:
            dialog: The dialog to display.

        Returns:
            The operator's response.
        """
        t0 = time.monotonic()
        self._emit_dialog_opened(dialog)

        # Check for auto-respond mode first
        auto = self._get_auto_response(dialog)
        if auto is not None:
            auto_response, automatic = auto
            self._emit_dialog_responded(
                dialog, auto_response, time.monotonic() - t0, auto_answered=automatic
            )
            return auto_response

        if self.server_url:
            response = await self._show_http(dialog)
        else:
            response = await self._show_local(dialog)

        self._emit_dialog_responded(dialog, response, time.monotonic() - t0)
        return response

    async def _show_http(self, dialog: Dialog) -> DialogResponse:
        """Show dialog via HTTP (for test subprocesses).

        Raises:
            PromptUnavailableError: the queue cannot be reached, or refuses the dialog.
        """
        import httpx

        # No timeout unless the prompt sets one: the operator UI waits like the terminal.
        timeout = dialog.timeout_seconds
        queue = f"the prompt queue at {self.server_url}"

        try:
            async with httpx.AsyncClient(
                timeout=None if timeout is None else timeout + 10
            ) as client:
                # Send only the fields the create endpoint takes; it refuses any other (Y218 (40)).
                create_resp = await client.post(
                    f"{self.server_url}/api/dialogs",
                    json={
                        **dialog.model_dump(mode="json", include=set(DialogCreate.model_fields)),
                        "launch_session": launched_session_id(),
                    },
                )
                create_data = _queue_answer(create_resp, queue)
                dialog_id = create_data.get("dialog_id", str(dialog.id))

                # Wait for response
                wait_resp = await client.get(
                    f"{self.server_url}/api/dialogs/{dialog_id}/wait",
                    params=None if timeout is None else {"timeout": timeout},
                )
                resp_data = _queue_answer(wait_resp, queue)
        except httpx.TimeoutException:
            # Normalise transport-level timeout into the same response
            # shape the local path produces, so callers (and the
            # prompt-handler bridge) see one timeout contract.
            return DialogResponse(dialog_id=dialog.id, timed_out=True)
        except httpx.TransportError as exc:
            raise PromptUnavailableError(
                f"Cannot ask {dialog.message!r}: {queue} did not answer ({exc!r}). "
                "The launcher that started this run may have ended."
            ) from exc

        return DialogResponse(
            dialog_id=UUID(dialog_id),
            confirmed=resp_data.get("confirmed", False),
            choice=resp_data.get("choice"),
            choices=resp_data.get("choices"),
            value=resp_data.get("value"),
            timed_out=resp_data.get("timed_out", False),
            cancelled=resp_data.get("cancelled", False),
            answered_by=resp_data.get("answered_by", "operator"),
        )

    def _register_pending(self, dialog: Dialog) -> None:
        """Add a dialog to pending state and notify listeners.

        Shared by :meth:`_show_local` (which then awaits an asyncio
        event) and :meth:`register_dialog` (which expects API-side
        polling). DialogOpened emission is the caller's responsibility:
        :meth:`show` already emits before dispatching to ``_show_local``;
        ``register_dialog`` emits explicitly because it has no
        ``show()`` parent.
        """
        self._pending[dialog.id] = dialog
        self._open_times[dialog.id] = time.monotonic()
        self._notify_listeners(dialog)

    async def _show_local(self, dialog: Dialog) -> DialogResponse:
        """Show dialog locally (in-process mode)."""
        event = asyncio.Event()
        self._register_pending(dialog)
        self._events[dialog.id] = event

        # Wait for response or timeout
        if dialog.timeout_seconds:
            try:
                await asyncio.wait_for(event.wait(), timeout=dialog.timeout_seconds)
            except TimeoutError:
                response = DialogResponse(dialog_id=dialog.id, timed_out=True)
                self._responses[dialog.id] = response
        else:
            await event.wait()

        # Clean up and return response
        self._pending.pop(dialog.id, None)
        self._events.pop(dialog.id, None)
        self._open_times.pop(dialog.id, None)
        return self._responses.pop(dialog.id, DialogResponse(dialog_id=dialog.id, cancelled=True))

    def register_dialog(self, dialog: Dialog) -> None:
        """Register a dialog created externally (e.g., from API).

        This adds the dialog to pending without creating an asyncio event,
        since the caller will poll for response via API.
        """
        self._register_pending(dialog)
        self._emit_dialog_opened(dialog)

    def get_response(self, dialog_id: UUID) -> DialogResponse | None:
        """Get a response for a dialog if available.

        Used by API to check if dialog has been responded to.
        """
        return self._responses.get(dialog_id)

    def respond(self, dialog_id: UUID, response: DialogResponse) -> bool:
        """Submit a response to a pending dialog.

        Args:
            dialog_id: The dialog ID to respond to.
            response: The operator's response.

        Returns:
            True if dialog was found and response recorded.
        """
        if dialog_id not in self._pending:
            return False

        dialog = self._pending[dialog_id]

        # Emit responded event only for externally-registered dialogs
        # (in-process dialogs have events emitted by show())
        if dialog_id not in self._events:
            t0 = self._open_times.pop(dialog_id, None)
            duration = time.monotonic() - t0 if t0 is not None else 0.0
            self._emit_dialog_responded(dialog, response, duration)

        self._responses[dialog_id] = response

        # Signal event if exists (in-process mode)
        event = self._events.get(dialog_id)
        if event:
            event.set()

        # Clean up pending for external dialogs (no event)
        # Keep in _responses for polling
        if dialog_id not in self._events:
            self._pending.pop(dialog_id, None)

        return True

    def get_pending_dialogs(self, run_id: str | None = None) -> list[Dialog]:
        """Get all pending dialogs, optionally filtered by run ID."""
        if run_id is None:
            return list(self._pending.values())
        return [d for d in self._pending.values() if d.run_id == run_id]

    def get_pending_dialog_by_id(self, dialog_id: UUID) -> Dialog | None:
        """The pending dialog with this id, or ``None``."""
        return self._pending.get(dialog_id)

    def get_pending_dialog(self, run_id: str | None = None) -> Dialog | None:
        """Get the first pending dialog for a run."""
        dialogs = self.get_pending_dialogs(run_id)
        return dialogs[0] if dialogs else None

    # Convenience methods for common dialog types

    async def confirm(
        self,
        message: str,
        title: str = "Confirm",
        run_id: str | None = None,
        launch_session: str | None = None,
        step_name: str | None = None,
        timeout: float | None = None,
        agent_answers_allowed: bool = False,
    ) -> DialogResponse:
        """Show a confirmation dialog."""
        dialog = ConfirmDialog(
            agent_answers_allowed=agent_answers_allowed,
            title=title,
            message=message,
            run_id=run_id,
            launch_session=launch_session,
            step_name=step_name,
            timeout_seconds=timeout,
        )
        return await self.show(dialog)

    async def choose(
        self,
        message: str,
        choices: list[str],
        title: str = "Select",
        run_id: str | None = None,
        launch_session: str | None = None,
        step_name: str | None = None,
        allow_multiple: bool = False,
        timeout: float | None = None,
        agent_answers_allowed: bool = False,
    ) -> DialogResponse:
        """Show a choice selection dialog."""
        dialog = ChoiceDialog(
            agent_answers_allowed=agent_answers_allowed,
            title=title,
            message=message,
            choices=choices,
            allow_multiple=allow_multiple,
            run_id=run_id,
            launch_session=launch_session,
            step_name=step_name,
            timeout_seconds=timeout,
        )
        return await self.show(dialog)

    async def input(
        self,
        message: str,
        title: str = "Input",
        placeholder: str = "",
        default_value: str = "",
        run_id: str | None = None,
        launch_session: str | None = None,
        step_name: str | None = None,
        timeout: float | None = None,
        suggestions: list[str] | None = None,
        input_type: str = "text",
        agent_answers_allowed: bool = False,
    ) -> DialogResponse:
        """Show a text input dialog; *suggestions* (recent values) make it an editable dropdown.

        *input_type* is how the value is entered (``text`` or ``number``)."""
        dialog = InputDialog(
            title=title,
            message=message,
            placeholder=placeholder,
            default_value=default_value,
            suggestions=suggestions or [],
            input_type=input_type,
            agent_answers_allowed=agent_answers_allowed,
            run_id=run_id,
            launch_session=launch_session,
            step_name=step_name,
            timeout_seconds=timeout,
        )
        return await self.show(dialog)

    async def show_image(
        self,
        message: str,
        image_url: str | None = None,
        image_path: str | None = None,
        title: str = "Image",
        run_id: str | None = None,
        launch_session: str | None = None,
        step_name: str | None = None,
        timeout: float | None = None,
    ) -> DialogResponse:
        """Show an image dialog."""
        dialog = ImageDialog(
            title=title,
            message=message,
            image_url=image_url,
            image_path=image_path,
            run_id=run_id,
            launch_session=launch_session,
            step_name=step_name,
            timeout_seconds=timeout,
        )
        return await self.show(dialog)


# Global dialog manager instance
_manager: DialogManager | None = None


def get_dialog_manager(
    server_url: str | None = None,
    *,
    auto_respond: str | None = None,
) -> DialogManager:
    """Get or create the global dialog manager.

    Args:
        server_url: Optional server URL for HTTP mode. If not provided,
            checks TESTERKIT_API_URL environment variable. If neither
            is set, uses in-process mode.
        auto_respond: Auto-respond mode (``"confirm"`` / ``"cancel"``).
            Falls back to ``TESTERKIT_AUTO_CONFIRM`` env var per
            :meth:`DialogManager._get_auto_response`. Only honored on
            first call — subsequent calls return the cached manager.

    Environment variables:
        TESTERKIT_API_URL: Server URL for HTTP mode
        TESTERKIT_AUTO_CONFIRM: Truthy → auto-confirm confirm dialogs ("confirm" by
            default; "cancel" cancels every dialog)
    """
    global _manager
    if _manager is None:
        url = server_url or os.environ.get("TESTERKIT_API_URL")
        _manager = DialogManager(server_url=url, auto_respond=auto_respond)
    return _manager


# ---------------------------------------------------------------------------
# Prompt-handler bridge
# ---------------------------------------------------------------------------
#
# A test runner sees one entry point — :func:`testerkit.prompts.ask`. When the
# UI / API server is running, that entry point should route through the
# dialog surface instead of the default TTY/auto-confirm chain.
# ``register_as_prompt_handler`` installs the bridge: ``prompts.ask`` from
# the test process becomes a synchronous call that drives the DialogManager
# under a private event loop and translates ``DialogResponse`` back into the
# value :func:`prompts.ask` is expected to return.
#
# Cancellation / timeout surface as :class:`PromptCancelledError` (a
# :class:`PromptUnavailableError`), which terminates the run.


def register_as_prompt_handler(
    server_url: str | None = None,
    agent_answers_allowed: Callable[[], bool] | None = None,
) -> None:
    """Install :class:`DialogManager` as the active prompt handler.

    Call this from UI / API startup once the manager is wired up. After
    registration, :func:`testerkit.prompts.ask` from the test process
    dispatches through dialogs instead of the TTY / auto-confirm chain.

    Mode requirements:

    * **In-process mode** — caller and DialogManager live in the same
      process (e.g., NiceGUI app driving its own tests). ``server_url``
      can be ``None``; the manager's pending-dialog dict is shared
      directly.
    * **HTTP mode** — caller is a test subprocess and the UI server is a
      separate process. Pass ``server_url`` (or set
      ``TESTERKIT_API_URL``) so the bridge can POST dialogs to the
      server and poll for the response. Without ``server_url``, the
      test subprocess will silently never resolve its prompts because
      its in-process manager has no UI listener attached.

    Caller is responsible for picking the right mode for its
    deployment; the bridge does not auto-detect.

    *agent_answers_allowed* tells, when a prompt is asked, whether the run lets an agent
    answer for the operator (the development phase or mock instruments, Y218 (86)); each
    dialog carries the answer. Without it no dialog allows an agent's own answer.
    """
    from testerkit.prompts import set_prompt_handler

    set_prompt_handler(lambda cfg: _dispatch_prompt(cfg, server_url, agent_answers_allowed))


def _dispatch_prompt(
    config: Any,
    server_url: str | None,
    agent_answers_allowed: Callable[[], bool] | None = None,
) -> Any:
    """Sync bridge that runs an async dialog show and unwraps the response."""
    manager = get_dialog_manager(server_url)
    if auto_confirm_mode() == "confirm":
        # CI: nobody is asked. A confirm is pressed Continue, anything else gets its stand-in;
        # the answer goes through the manager as a preset response, so the dialog's events
        # are still recorded.
        answer = auto_answer(config, current_stand_in())
        mark_stand_in_answer()
        if config.prompt_type == "choice":
            manager.preset_response(choice=(config.choices or []).index(answer), automatic=True)
        elif config.prompt_type == "confirm":
            manager.preset_response(confirmed=True, automatic=True)
        else:
            manager.preset_response(value=str(answer), automatic=True)
    # A multi-site run asks once per site; the dialog says which site it is for.
    site = get_current_site_name()
    title = f"Site {site}" if site else None
    # The dialog belongs to the run asking, so /live/<run_id> and the sidebar count find it.
    # Prompts asked at session start come before the run exists; a launched run already
    # knows its id (the launch page redirects to /live/<that id>), so they carry it too.
    run_scope = get_current_run_scope()
    if run_scope is not None:
        run_id: str | None = str(run_scope.test_run.id)
    else:
        planned = launched_run_id()
        run_id = str(planned) if planned is not None else None
    step = get_current_step()
    step_name = getattr(step, "name", None) if step is not None else None
    agent_ok = bool(agent_answers_allowed()) if agent_answers_allowed is not None else False
    while True:
        if config.prompt_type == "confirm":
            coro = manager.confirm(
                config.message,
                title or "Confirm",
                run_id=run_id,
                launch_session=launched_session_id(),
                step_name=step_name,
                timeout=config.timeout_seconds,
                agent_answers_allowed=agent_ok,
            )
        elif config.prompt_type == "choice":
            choices = config.choices or []
            if not choices:
                raise ValueError("choice prompt requires non-empty choices")
            coro = manager.choose(
                config.message,
                choices,
                title or "Select",
                run_id=run_id,
                launch_session=launched_session_id(),
                step_name=step_name,
                timeout=config.timeout_seconds,
                agent_answers_allowed=agent_ok,
            )
        elif config.prompt_type in ("text", "number"):
            coro = manager.input(
                config.message,
                title or "Input",
                run_id=run_id,
                launch_session=launched_session_id(),
                step_name=step_name,
                timeout=config.timeout_seconds,
                suggestions=current_suggestions(),
                input_type="number" if config.prompt_type == "number" else "text",
                agent_answers_allowed=agent_ok,
            )
        else:
            raise ValueError(f"unknown prompt_type: {config.prompt_type!r}")

        response = _run_sync(coro)
        if response.answered_by == "agent" and not (response.cancelled or response.timed_out):
            mark_agent_answer()  # recorded with source_method "agent" (Y218 (83))
        if response.cancelled or response.timed_out:
            raise PromptCancelledError(
                f"Dialog for {config.message!r} "
                f"{'timed out' if response.timed_out else 'cancelled'}."
            )
        try:
            return select_value(
                config,
                confirmed=response.confirmed,
                choice=response.choice,
                value=response.value,
            )
        except ValueError:
            # A mistyped number is asked again, as at the terminal.
            if config.prompt_type != "number":
                raise


def _run_sync(coro: Any) -> Any:
    """Run *coro* to completion from a synchronous context.

    ``asyncio.run`` raises if a loop is already running — a real concern
    if a caller invokes :func:`prompts.ask` from inside an async fixture
    or test. Detect a running loop and surface a clearer error than
    pytest's default ``RuntimeError`` so the caller knows to switch to
    awaiting the manager directly.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No loop in this thread — safe to run.
        return asyncio.run(coro)

    raise RuntimeError(
        "prompts.ask() was invoked from inside a running event loop. "
        "Async callers should await DialogManager methods directly "
        "(get_dialog_manager().confirm(...) etc.) rather than going "
        "through the sync prompts.ask() bridge."
    )

"""Tests for signal/atexit cleanup registry."""

import signal
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from testerkit import signals
from testerkit.signals import _callbacks, _run_all, deregister_cleanup, register_cleanup

_KILLS = [s for s in signals.STOP_SIGNALS if s != signal.SIGINT]


def _install(monkeypatch: pytest.MonkeyPatch, previous: Any) -> dict[int, Any]:
    """The handlers installed over *previous*, without touching this process's own."""
    installed: dict[int, Any] = {}
    monkeypatch.setattr(signals, "_installed", False)
    monkeypatch.setattr(signals.atexit, "register", lambda callback: None)
    monkeypatch.setattr(signal, "getsignal", lambda signum: previous)
    monkeypatch.setattr(signal, "signal", installed.__setitem__)
    signals._install_handlers()
    return installed


class TestHandlers:
    def test_each_interrupts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        installed = _install(monkeypatch, signal.SIG_DFL)
        assert sorted(installed) == sorted(_KILLS)
        for signum, handler in installed.items():
            with pytest.raises(KeyboardInterrupt):
                handler(signum, None)

    @pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="Windows has no SIGHUP")
    def test_only_the_first_sighup_interrupts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        installed = _install(monkeypatch, signal.SIG_DFL)
        with pytest.raises(KeyboardInterrupt):
            installed[signal.SIGHUP](signal.SIGHUP, None)
        installed[signal.SIGHUP](signal.SIGHUP, None)  # the cleanup goes on
        with pytest.raises(KeyboardInterrupt):
            installed[signal.SIGTERM](signal.SIGTERM, None)

    def test_a_hangup_interrupts_a_script_once(self) -> None:
        assert signals._hangup_action(False) == "interrupt"
        assert signals._hangup_action(True) == "ignore"

    @pytest.mark.parametrize("handled", [KeyboardInterrupt, EOFError])
    def test_a_hangup_leaves_a_running_cleanup_alone(self, handled: type[BaseException]) -> None:
        try:
            raise handled
        except handled:
            assert signals._hangup_action(False) == "ignore"

    def test_a_hangup_keeps_its_default_at_a_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "ps1", ">>> ", raising=False)
        assert signals._hangup_action(False) == "default"

    def test_a_hangup_keeps_its_default_under_python_i(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "flags", SimpleNamespace(interactive=1))
        assert signals._hangup_action(False) == "default"

    def test_an_ignored_signal_stays_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert _install(monkeypatch, signal.SIG_IGN) == {}

    def test_the_scripts_own_handler_goes_first(self, monkeypatch: pytest.MonkeyPatch) -> None:
        got: list[int] = []
        installed = _install(monkeypatch, lambda signum, frame: got.append(signum))
        for signum, handler in installed.items():
            handler(signum, None)
        assert sorted(got) == sorted(_KILLS)


class TestSignalRegistry:
    def setup_method(self):
        _callbacks.clear()

    def test_register_and_run(self):
        called = []
        register_cleanup("test1", lambda: called.append("a"))
        register_cleanup("test2", lambda: called.append("b"))

        _run_all()
        assert sorted(called) == ["a", "b"]
        assert len(_callbacks) == 0

    def test_deregister(self):
        called = []
        register_cleanup("test1", lambda: called.append("a"))
        deregister_cleanup("test1")

        _run_all()
        assert called == []

    def test_deregister_nonexistent_noop(self):
        deregister_cleanup("does-not-exist")  # Should not raise

    def test_callback_error_continues(self):
        called = []

        def _raise() -> None:
            raise ZeroDivisionError

        register_cleanup("bad", _raise)
        register_cleanup("good", lambda: called.append("ok"))

        _run_all()
        assert called == ["ok"]

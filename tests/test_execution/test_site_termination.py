"""Termination chain — orchestrator forwarding (a single process's SIGTERM is covered in
``test_stop_waits_for_cleanup.py``).

* :class:`TestSiteRunnerPropagateTermination` — the orchestrator's
  ``SiteRunner._propagate_termination`` sends a stop down the pipe of live
  children only. Pure logic test, no real subprocesses.
"""

from __future__ import annotations

import subprocess
from unittest import mock

import pytest

from testerkit.execution import site_runner
from testerkit.execution.site_runner import SiteRunner


class TestSiteRunnerPropagateTermination:
    """``SiteRunner._propagate_termination`` forwards SIGTERM correctly.

    Pure-logic test: the live ``_processes`` map is set with mock
    ``Popen`` objects, then ``_propagate_termination`` is invoked and
    we assert which children's pipes got a stop.
    """

    @staticmethod
    def _make_runner() -> SiteRunner:
        from testerkit.data.models import UUT
        from testerkit.execution.sites import ResolvedSite

        sites = [
            ResolvedSite(site_index=0),
            ResolvedSite(site_index=1),
        ]
        uuts = {
            0: UUT(uut_serial_number="A"),
            1: UUT(uut_serial_number="B"),
        }
        return SiteRunner(sites=sites, uuts=uuts)

    @pytest.mark.skipif(site_runner._ENDS_SITES_AT_ONCE, reason="Windows ends its sites")
    def test_stops_only_live_children_with_the_reason(self):
        runner = self._make_runner()
        live = mock.Mock(spec=subprocess.Popen)
        live.poll.return_value = None  # still running
        dead = mock.Mock(spec=subprocess.Popen)
        dead.poll.return_value = 0  # already exited
        runner._processes = {0: live, 1: dead}
        pipes = mock.Mock(), mock.Mock()
        runner._lifelines = dict(enumerate(pipes))

        runner._propagate_termination("stopped with Ctrl-C")

        pipes[0].stop.assert_called_once_with("stopped with Ctrl-C")
        pipes[1].stop.assert_not_called()

    def test_windows_ends_the_site(self, monkeypatch: pytest.MonkeyPatch):
        """A stop down the pipe does not reach a call a site is blocked in there."""
        monkeypatch.setattr(site_runner, "_ENDS_SITES_AT_ONCE", True)
        runner = self._make_runner()
        proc = mock.Mock(spec=subprocess.Popen)
        proc.poll.return_value = None
        runner._processes = {0: proc}
        pipe = mock.Mock()
        runner._lifelines = {0: pipe}

        runner._propagate_termination("stopped with Ctrl-C")

        proc.terminate.assert_called_once_with()
        pipe.stop.assert_not_called()

    def test_idempotent_when_called_repeatedly(self):
        """A second call after the first stop is a no-op for already-exited children.

        After a stop, the child eventually exits — ``poll()``
        returns a code instead of None. A second
        ``_propagate_termination`` then skips it.
        """
        runner = self._make_runner()
        proc = mock.Mock(spec=subprocess.Popen)
        proc.poll.side_effect = [None, 0]  # alive then dead
        runner._processes = {0: proc}
        pipe = mock.Mock()
        runner._lifelines = {0: pipe}

        runner._propagate_termination()
        runner._propagate_termination()

        pipe.stop.assert_called_once()

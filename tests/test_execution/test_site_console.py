"""A multi-site run at a terminal: live per-site rows and the parent taking the sites'
questions (Y218 (148), (149))."""

import io
import os
import subprocess
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest
from rich.console import Console

from testerkit.data.events import PromptAnswer
from testerkit.execution.site_console import (
    ProgressBoard,
    PromptDesk,
    SiteProgress,
    failure_section,
)
from testerkit.execution.site_runner import SiteResult, SiteRunner, _pieces
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import _tty_handler
from testerkit.prompts.relay import OpenPrompt
from tests.high_fds import descriptors_past_1024


class TestSiteProgress:
    def test_counts_each_mark_once_as_it_is_written(self):
        site = SiteProgress("left", total=5)
        for char in "sequences/a.yaml .F":
            site.feed(char)
        assert (site.marks, site.done, site.failed) == (".F", 2, 1)
        site.feed("s.   [100%]\n")
        assert (site.marks, site.done, site.failed) == (".Fs.", 4, 1)

    def test_continuation_lines_and_noise(self):
        site = SiteProgress("1", total=4)
        site.feed("collected 4 items\nfixture:  dual (--fixture-definition)\ntests/a.py ..\n")
        site.feed("E.   [100%]\n\n====== 1 failed ======\n")
        assert site.marks == "..E."
        assert site.failed == 1

    def test_ansi_colours_are_ignored(self):
        site = SiteProgress("1", total=2)
        site.feed("\x1b[32m.\x1b[0m\x1b[31mF\x1b[0m\n")
        assert site.marks == ".F"

    def test_verbose_lines_count_at_the_end_of_the_line(self):
        site = SiteProgress("1", total=3)
        site.feed("tests/a.py::test_a PASSED  [ 33%]\ntests/a.py::test_b ")
        assert site.marks == "."
        site.feed("FAILED [ 66%]\nFAILED tests/a.py::test_b - boom\n")
        assert site.marks == ".F"


class TestProgressBoard:
    def test_one_row_per_site_with_marks_counts_and_failures(self):
        out = io.StringIO()
        board = ProgressBoard([(0, "left"), (1, "right")], 3, Console(file=out, width=80))
        board.feed(0, "a.py ..F")
        board.feed(1, "a.py .")
        board.stop({0: "failed", 1: "passed"})  # never started: nothing drawn
        out.seek(0)
        out.truncate()
        Console(file=out, width=80, color_system=None).print(board)
        left, right = out.getvalue().splitlines()
        assert left.startswith("left ") and "..F" in left and "3/3" in left
        assert "1 failed" in left and left.rstrip().endswith("failed")
        assert right.startswith("right") and "1/3" in right and "0 failed" in right


def _prompt(title: str, message: str) -> OpenPrompt:
    return OpenPrompt(id=uuid4(), type="confirm", title=title, message=message, session_id="s")


class TestPromptDesk:
    def _desk(self, prompts, answers):
        asked: list[tuple[str, str]] = []
        offered: list[tuple[OpenPrompt, PromptAnswer]] = []
        events: list[str] = []

        def ask(prompt, label, is_open):
            asked.append((label, prompt.message))
            events.append("ask")
            return answers.pop(0)

        def offer(prompt, answer):
            offered.append((prompt, answer))
            prompts.remove(prompt)  # the worker takes it and records the response

        desk = PromptDesk(
            {"Site left": "left", "Site 1": "1"},
            lambda: list(prompts),
            ask,
            offer,
            pause=lambda: events.append("pause"),
            resume=lambda: events.append("resume"),
            poll_seconds=0.01,
        )
        return desk, asked, offered, events

    def _run(self, desk, prompts, until):
        desk.start()
        deadline = 200
        while not until() and deadline:
            threading.Event().wait(0.01)
            deadline -= 1
        desk.stop()

    def test_questions_queue_oldest_first_each_labelled_with_its_site(self):
        prompts = [
            _prompt("Site 1", "Connect the probe?"),
            _prompt("Site left", "Clamp the board?"),
            _prompt("Something else", "Not a site's"),
        ]
        desk, asked, offered, events = self._desk(
            prompts, [PromptAnswer(confirmed=True), PromptAnswer(confirmed=True)]
        )
        self._run(desk, prompts, lambda: len(offered) == 2)
        assert asked == [("1", "Connect the probe?"), ("left", "Clamp the board?")]
        assert [d.message for d, _ in offered] == ["Connect the probe?", "Clamp the board?"]
        # One pause for the queue, one resume once it is empty.
        assert events == ["pause", "ask", "ask", "resume"]

    def test_a_question_another_answerer_took_is_dropped_not_offered(self):
        prompts = [_prompt("Site left", "Connect?")]
        desk, asked, offered, _ = self._desk(prompts, [None])
        self._run(desk, prompts, lambda: bool(asked))
        assert asked and offered == []

    def test_an_answer_that_does_not_answer_the_question_is_not_offered(self):
        prompts = [_prompt("Site left", "Connect?")]
        desk, asked, offered, _ = self._desk(prompts, [PromptAnswer(value="x")])
        self._run(desk, prompts, lambda: bool(asked))
        assert offered == []


def test_a_prompt_shows_under_its_label(capsys):
    config = PromptConfig(message="Connect the probe?")
    _tty_handler(config, None, lambda prompt="": "", "left")
    assert "[left] Connect the probe?" in capsys.readouterr().out


class TestWorkerOutputPieces:
    def test_pieces_arrive_before_a_line_is_complete_and_lines_stay_whole(self):
        code = (
            "import sys,time;"
            "sys.stdout.write('a.py .');sys.stdout.flush();time.sleep(0.3);"
            "sys.stdout.write('F\\nnext\\n');sys.stdout.flush()"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        result = SiteResult(site_index=0, outcome="errored")
        pieces: list[str] = []
        lines: list[str] = []
        SiteRunner._monitor_site(
            proc, result, lambda _i, line: lines.append(line), lambda _i, p: pieces.append(p)
        )
        assert pieces[0] == "a.py ."  # seen before the line ended
        assert lines == ["a.py .F\n", "next\n"]
        assert result.output_lines == ["a.py .F", "next"]
        assert result.outcome == "passed"


class TestFailureSection:
    OUTPUT = [
        "collected 2 items",
        "..F",
        "=================== FAILURES ===================",
        "___ test_x ___",
        "E   assert 1 == 2",
        "=========== short test summary info ===========",
        "FAILED a.py::test_x - assert 1 == 2",
        "=========== 1 failed, 1 passed in 0.05s ===========",
    ]

    def test_runs_from_the_header_through_the_short_summary(self):
        section = failure_section(self.OUTPUT)
        assert section[0].endswith("FAILURES ===================")
        assert section[-1].startswith("FAILED a.py::test_x")
        assert not any("1 passed" in line for line in section)

    def test_no_failure_header_is_no_section(self):
        assert failure_section(["..", "=== 2 passed in 0.1s ==="]) == []

    def test_only_failed_sites_print_under_their_name(self):
        out = io.StringIO()
        board = ProgressBoard([(0, "left"), (1, "right")], 2, Console(file=out, width=80))
        board.stop({0: "failed", 1: "passed"})
        out.seek(0)
        out.truncate()
        board.failure_report({0: self.OUTPUT, 1: ["=== FAILURES ===", "x"]})
        text = out.getvalue()
        assert text.splitlines()[1] == "left" and "assert 1 == 2" in text
        assert "right" not in text


def test_an_answered_question_is_logged_one_line():
    prompts = [_prompt("Site left", "Connect the probe?")]
    logged: list[str] = []

    def offer(prompt, answer):
        prompts.remove(prompt)

    desk = PromptDesk(
        {"Site left": "left"},
        lambda: list(prompts),
        lambda d, label, is_open: PromptAnswer(confirmed=True),
        offer,
        log=logged.append,
        poll_seconds=0.01,
    )
    desk.start()
    for _ in range(200):
        if logged:
            break
        threading.Event().wait(0.01)
    desk.stop()
    assert logged == ["[left] Connect the probe? → Continue"]


def test_the_live_block_is_transient_and_the_final_block_stays():
    out = io.StringIO()
    console = Console(file=out, width=80, force_terminal=True, color_system=None)
    board = ProgressBoard([(0, "left")], 2, console)
    board.start()
    board.feed(0, "a.py .")
    board.pause()
    board.log("[left] Q? → Continue")
    board.stop({0: "passed"})
    lines = [line for line in out.getvalue().splitlines() if "left" in line]
    assert any("Q?" in line for line in lines)
    assert lines[-1].rstrip().endswith("passed")


def test_an_ask_that_raises_is_logged_the_block_resumes_and_the_desk_goes_on():
    prompts = [_prompt("Site left", "First?"), _prompt("Site left", "Second?")]
    logged: list[str] = []
    events: list[str] = []
    offered: list[str] = []

    def ask(prompt, label, is_open):
        if prompt.message == "First?":
            raise EOFError("stdin closed")
        return PromptAnswer(confirmed=True)

    def offer(prompt, answer):
        offered.append(prompt.message)
        prompts.remove(prompt)

    desk = PromptDesk(
        {"Site left": "left"},
        lambda: list(prompts),
        ask,
        offer,
        pause=lambda: events.append("pause"),
        resume=lambda: events.append("resume"),
        log=logged.append,
        poll_seconds=0.01,
    )
    desk.start()
    for _ in range(200):
        if offered:
            break
        threading.Event().wait(0.01)
    desk.stop()
    assert offered == ["Second?"]
    assert any("EOFError" in line and "testerkit prompts" in line for line in logged)
    assert events[:3] == ["pause", "resume", "pause"]
    assert [d.message for d in prompts] == ["First?"]  # still open for the UI / CLI


@pytest.mark.skipif(os.name != "posix", reason="POSIX only waits on the pipe")
def test_worker_output_is_read_from_a_pipe_numbered_past_1024():
    with descriptors_past_1024():
        read, write = os.pipe()
        os.write(write, b"line\n")
        os.close(write)
        with os.fdopen(read, encoding="utf-8") as pipe:
            exited = SimpleNamespace(poll=lambda: 0)
            assert "".join(_pieces(pipe, exited)) == "line\n"  # type: ignore[arg-type]

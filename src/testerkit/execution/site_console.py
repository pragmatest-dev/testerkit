"""What a multi-site run shows at a terminal while its sites run (Y218 (148), (149), (151), (152)).

The parent process owns the terminal: it redraws one live row per site (:class:`ProgressBoard`)
and asks each site's operator question there (:class:`PromptDesk`). Workers have no keyboard.
Not at a terminal, the parent keeps the line-at-a-time ``[site:N]`` output and uses neither.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from uuid import UUID

from rich.console import Console, ConsoleOptions, Group, RenderResult
from rich.live import Live
from rich.text import Text

from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.execution.sites import ResolvedSite, site_label
from testerkit.prompts.core import ask_open_dialog
from testerkit.prompts.relay import OpenDialog, answer_problem, offer_answer, watch_open_dialogs

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
# A pytest progress line: an optional file name, the marks of the tests that finished, an
# optional ``[ 50%]``. Marks: . passed, F failed, E errored, s skipped, x xfailed, X xpassed.
_PROGRESS_LINE = re.compile(r"^(?:(?![.FEsxX]+\s)\S+\s+)?([.FEsxX]*)(?:\s+\[\s*\d+%\])?\s*$")
# A verbose line ends with the test's outcome word.
_VERBOSE_LINE = re.compile(
    r"^\S.*\b(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b(?:\s+\[\s*\d+%\])?\s*$"
)
_VERBOSE_MARK = {
    "PASSED": ".",
    "FAILED": "F",
    "ERROR": "E",
    "SKIPPED": "s",
    "XFAIL": "x",
    "XPASS": "X",
}
_SECTION_HEADER = re.compile(r"^=+ (FAILURES|ERRORS) =+$")
_FINAL_LINE = re.compile(r"^=+ .*\bin \d[\d.:]*s?\b.* =+$")
_FAIL_MARKS = "FE"
_FIXED_WIDTH = 30  # columns a row uses besides its name and marks


def failure_section(lines: list[str]) -> list[str]:
    """The part of a pytest run's output from its first ``FAILURES`` / ``ERRORS`` header through
    the short test summary: everything before the closing ``=== N failed in Xs ===`` line."""
    clean = [_ANSI.sub("", line).rstrip("\r") for line in lines]
    start = next((i for i, line in enumerate(clean) if _SECTION_HEADER.match(line)), None)
    if start is None:
        return []
    end = len(clean)
    while end > start and (not clean[end - 1].strip() or _FINAL_LINE.match(clean[end - 1])):
        end -= 1
    return clean[start:end]


@dataclass
class SiteProgress:
    """One site's tests as they finish, read from its worker's pytest output."""

    name: str
    total: int
    outcome: str | None = None  # set when the worker has exited
    _settled: str = field(default="", repr=False)  # marks of the lines already complete
    _writing: str = field(default="", repr=False)  # marks of the line being written
    _tail: str = field(default="", repr=False)

    @property
    def marks(self) -> str:
        return self._settled + self._writing

    @property
    def done(self) -> int:
        return len(self.marks)

    @property
    def failed(self) -> int:
        return sum(self.marks.count(mark) for mark in _FAIL_MARKS)

    def feed(self, chunk: str) -> None:
        """Take what the worker wrote (any piece of its output); a mark shows as soon as it is
        written. The line being written is read again as it grows, since its first
        characters (a file name starting with ``s``) may look like marks until it ends."""
        *whole, tail = (self._tail + chunk).split("\n")
        for line in whole:
            self._settled += self._marks(_ANSI.sub("", line).rstrip("\r"), complete=True)
        self._tail = tail
        self._writing = self._marks(_ANSI.sub("", tail).rstrip("\r"), complete=False)

    @staticmethod
    def _marks(line: str, *, complete: bool) -> str:
        verbose = _VERBOSE_LINE.match(line) if complete else None
        if verbose:
            return _VERBOSE_MARK[verbose.group(1)]
        found = _PROGRESS_LINE.match(line)
        return found.group(1) if found else ""


class ProgressBoard:
    """One live row per site, redrawn in place: its name, a mark per finished test, done/total
    and the failed count. :meth:`pause` freezes the block so a question can show below it;
    :meth:`resume` draws it again after the answer."""

    def __init__(self, rows: Iterable[tuple[int, str]], total: int, console: Console) -> None:
        self._rows = {index: SiteProgress(name, total) for index, name in rows}
        self._console = console
        self._lock = threading.Lock()
        self._live: Live | None = None

    def feed(self, site_index: int, chunk: str) -> None:
        with self._lock:
            self._rows[site_index].feed(chunk)

    def start(self) -> None:
        with self._lock:
            if self._live is None:
                self._live = Live(
                    self,
                    console=self._console,
                    refresh_per_second=8,
                    redirect_stdout=False,
                    redirect_stderr=False,
                    transient=True,  # a stale copy is erased, the block stays at the bottom
                )
                self._live.start()

    def log(self, line: str) -> None:
        """Print one plain line above the block (it stays in the scrollback)."""
        self._console.print(Text(line))

    def pause(self) -> None:
        """Erase the block so a question can show (no-op when it is not drawing)."""
        with self._lock:
            live, self._live = self._live, None
        if live is not None:
            live.stop()

    resume = start

    def stop(self, outcomes: dict[int, str]) -> None:
        """Leave one final block on screen, each row with its site's outcome."""
        with self._lock:
            for index, outcome in outcomes.items():
                self._rows[index].outcome = outcome
        self.pause()
        self._console.print(self)

    def failure_report(self, output: dict[int, list[str]]) -> None:
        """Print each failed site's failure section under its name (Y218 (151)); passing sites
        print nothing."""
        with self._lock:
            failed = [
                (i, r.name) for i, r in self._rows.items() if r.outcome not in (None, "passed")
            ]
        for index, name in failed:
            section = failure_section(output.get(index, []))
            if section:
                self._console.print(Text(f"\n{name}", style="bold red"))
                for line in section:
                    self._console.print(Text(line), highlight=False)

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        with self._lock:
            rows = list(self._rows.values())
        name_width = max(len(row.name) for row in rows)
        room = max(options.max_width - name_width - _FIXED_WIDTH, 8)
        yield Group(*(self._row(row, name_width, room) for row in rows))

    @staticmethod
    def _row(row: SiteProgress, name_width: int, room: int) -> Text:
        text = Text()
        text.append(f"{row.name:<{name_width}}  ", style="bold")
        shown = row.marks[-room:]
        for mark in shown:
            text.append(mark, style="green" if mark == "." else "red" if mark in "FE" else "yellow")
        text.append(" " * (room - len(shown)))
        text.append(f"  {row.done}/{row.total}")
        text.append(f"  {row.failed} failed", style="red" if row.failed else "dim")
        if row.outcome is not None:
            text.append(f"  {row.outcome}", style="green" if row.outcome == "passed" else "red")
        return text


def _answer_text(dialog: OpenDialog, answer: DialogAnswer) -> str:
    if answer.cancelled:
        return "Cancelled"
    if dialog.type == "choice" and answer.choice is not None:
        return (dialog.choices or [])[answer.choice]
    if dialog.type == "input":
        return answer.value or ""
    return "Continue"


class PromptDesk:
    """Asks, at the parent's terminal, each site's open question, one at a time, oldest first,
    labelled with the site's name (Y218 (148)). An answer is offered as ``testerkit dialogs
    answer`` offers it (``answered_by`` operator); the worker's run stays the sole judge, and
    a question another answerer takes first is dropped.

    *titles* maps the title a site's dialog carries to that site's label. *open_dialogs* is the
    session's open questions, oldest first (the one the bell reads); *ask* shows one and
    returns the typed answer, or ``None`` when it closed first; *offer* sends the answer;
    *pause* and *resume* stop and restart the progress block around a question.
    """

    def __init__(
        self,
        titles: dict[str, str],
        open_dialogs: Callable[[], list[OpenDialog]],
        ask: Callable[[OpenDialog, str, Callable[[], bool]], DialogAnswer | None],
        offer: Callable[[OpenDialog, DialogAnswer], None],
        *,
        pause: Callable[[], None] = lambda: None,
        resume: Callable[[], None] = lambda: None,
        log: Callable[[str], None] = lambda line: None,
        poll_seconds: float = 0.1,
    ) -> None:
        self._titles = titles
        self._open_dialogs = open_dialogs
        self._ask = ask
        self._offer = offer
        self._pause = pause
        self._resume = resume
        self._log = log
        self._poll = poll_seconds
        self._asked: set[object] = set()
        self._paused = False
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="site-prompt-desk")
        self._thread.start()

    def stop(self) -> None:
        self._stopped.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _pending(self) -> list[OpenDialog]:
        return [
            d for d in self._open_dialogs() if d.title in self._titles and d.id not in self._asked
        ]

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                self._step()
            except Exception as exc:  # noqa: BLE001 - the desk must outlive one bad question
                self._log(
                    f"prompt desk: {type(exc).__name__}: {exc}; "
                    "answer the question with `testerkit dialogs`"
                )
                self._unpause()
                self._stopped.wait(self._poll)
        self._unpause()

    def _unpause(self) -> None:
        if self._paused:
            self._paused = False
            self._resume()

    def _step(self) -> None:
        """One pass: ask the oldest pending question, or resume the block when none is left."""
        pending = self._pending()
        if not pending:
            self._unpause()
            self._stopped.wait(self._poll)
            return
        dialog = pending[0]
        self._asked.add(dialog.id)
        if not self._paused:
            self._paused = True
            self._pause()
        answer = self._ask(
            dialog,
            self._titles[dialog.title],
            lambda: not self._stopped.is_set()
            and any(d.id == dialog.id for d in self._open_dialogs()),
        )
        if answer is not None and (
            answer_problem(
                dialog.type, answer, choices=dialog.choices, input_type=dialog.input_type
            )
            is None
        ):
            self._offer(dialog, answer)
            label = self._titles[dialog.title]
            self._log(f"[{label}] {dialog.message} \u2192 {_answer_text(dialog, answer)}")


class SiteConsole:
    """What the parent shows and asks while its sites run: a progress row per site when stdout
    is a terminal, and each site's questions at the keyboard when stdin is one. Neither: it
    does nothing and the caller keeps the ``[site:N]`` lines. Use as a context manager around
    the run; call :meth:`finish` with the sites' outcomes before leaving it."""

    def __init__(
        self,
        sites: list[ResolvedSite],
        total: int,
        *,
        screen: bool,
        keyboard: bool,
        store: EventStore,
        session_id: UUID,
        console: Console | None = None,
    ) -> None:
        self.board = (
            ProgressBoard(
                [(s.site_index, site_label(s.site_name, s.site_index)) for s in sites],
                total,
                console or Console(),
            )
            if screen
            else None
        )
        self._desk: PromptDesk | None = None
        self._unfollow: Callable[[], None] | None = None
        self._keyboard = keyboard
        self._store = store
        self._session_id = session_id
        self._titles = {
            f"Site {site_label(s.site_name, s.site_index)}": site_label(s.site_name, s.site_index)
            for s in sites
        }

    @property
    def owns_keyboard(self) -> bool:
        """Whether the parent asks the sites' questions (so the workers get no stdin)."""
        return self._keyboard

    def say(self, text: str) -> None:
        """Print *text* above the progress rows (or plainly when there are none)."""
        if self.board is not None:
            self.board.log(text)
        else:
            print(text, flush=True)

    def on_chars(self, site_index: int, text: str) -> None:
        if self.board is not None:
            self.board.feed(site_index, text)

    def __enter__(self) -> SiteConsole:
        if self.board is not None:
            self.board.start()
        if self._keyboard:
            reduced, self._unfollow = watch_open_dialogs(self._store)
            session = str(self._session_id)
            self._desk = PromptDesk(
                self._titles,
                lambda: reduced.open(session_id=session),
                ask_open_dialog,
                lambda dialog, answer: offer_answer(self._store, dialog, answer),
                pause=self.board.pause if self.board else lambda: None,
                resume=self.board.resume if self.board else lambda: None,
                log=self.board.log if self.board else print,
            )
            self._desk.start()
        return self

    def finish(self, outcomes: dict[int, str], output: dict[int, list[str]] | None = None) -> None:
        """The sites are done: leave the final block with each row's outcome, then each failed
        site's failure section from its *output* lines."""
        if self._desk is not None:
            self._desk.stop()
            self._desk = None
        if self.board is not None:
            self.board.stop(outcomes)
            self.board.failure_report(output or {})

    def __exit__(self, *_: object) -> None:
        if self._desk is not None:
            self._desk.stop()
        if self._unfollow is not None:
            self._unfollow()
        if self.board is not None:
            self.board.pause()

"""What a multi-site run shows at a terminal while its sites run (Y218 (148), (149)).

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
_FAIL_MARKS = "FE"
_FIXED_WIDTH = 30  # columns a row uses besides its name and marks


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
                )
                self._live.start()

    def pause(self) -> None:
        """Freeze the block where it is (no-op when it is not drawing)."""
        with self._lock:
            live, self._live = self._live, None
        if live is not None:
            live.stop()

    resume = start

    def stop(self, outcomes: dict[int, str]) -> None:
        """Draw the block a last time with each site's outcome and leave it on screen."""
        with self._lock:
            for index, outcome in outcomes.items():
                self._rows[index].outcome = outcome
        self.pause()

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
        poll_seconds: float = 0.1,
    ) -> None:
        self._titles = titles
        self._open_dialogs = open_dialogs
        self._ask = ask
        self._offer = offer
        self._pause = pause
        self._resume = resume
        self._poll = poll_seconds
        self._asked: set[object] = set()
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
        paused = False
        while not self._stopped.is_set():
            pending = self._pending()
            if not pending:
                if paused:
                    self._resume()
                    paused = False
                self._stopped.wait(self._poll)
                continue
            dialog = pending[0]
            self._asked.add(dialog.id)
            if not paused:
                self._pause()
                paused = True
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
        if paused:
            self._resume()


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
            )
            self._desk.start()
        return self

    def finish(self, outcomes: dict[int, str]) -> None:
        """The sites are done: draw each row a last time with its outcome."""
        if self._desk is not None:
            self._desk.stop()
            self._desk = None
        if self.board is not None:
            self.board.stop(outcomes)

    def __exit__(self, *_: object) -> None:
        if self._desk is not None:
            self._desk.stop()
        if self._unfollow is not None:
            self._unfollow()
        if self.board is not None:
            self.board.pause()

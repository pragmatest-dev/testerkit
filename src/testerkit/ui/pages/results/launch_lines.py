"""The runs of one launch with several sites, under one line of the Results table."""

from collections import Counter
from functools import reduce
from typing import Any

from nicegui import ui

from testerkit.data.models import Outcome, escalate_outcome
from testerkit.ui.shared.components import display_status, format_datetime, status_chip_classes
from testerkit.ui.shared.services import get_runs_of_launches, site_label

# The order in which the line counts its sites.
_WORST = ("Running", "Waiting", "Errored", "Failed", "Aborted", "Terminated", "Passed")


class LaunchLines:
    """Groups a page's rows by launch and remembers which lines the viewer folded."""

    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._launches: dict[str, list[Any]] = {}
        self._opened: dict[str, bool] = {}
        self._table: ui.table | None = None
        self.filtered = False  # what a filter found is shown, not folded away

    def group(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The table rows for a page of run rows.

        A launch's line stands where its first run does, with that launch's runs of this
        page under it. The line counts all of the launch's sites, on this page or not.
        """
        self._rows = rows
        self._launches = {}
        for run in get_runs_of_launches(sorted({r["session_id"] for r in rows if r["session_id"]})):
            self._launches.setdefault(run.session_id or "", []).append(run)
        return self._shown()

    def _shown(self) -> list[dict[str, Any]]:
        shown: list[dict[str, Any]] = []
        done: set[str] = set()
        for row in self._rows:
            launch = row["session_id"] or ""
            runs = self._launches.get(launch, [])
            if len({r.site_index for r in runs}) < 2:
                shown.append(row)
                continue
            if launch in done:
                continue
            done.add(launch)
            line = self._line(launch, runs)
            shown.append(line)
            if line["opened"]:
                boards = [r for r in self._rows if r["session_id"] == launch]
                shown.extend(
                    {**r, "board": True} for r in sorted(boards, key=lambda r: r["site_index"])
                )
        return shown

    def _line(self, launch: str, runs: list[Any]) -> dict[str, Any]:
        statuses = Counter(
            display_status(started_at=r.started_at, ended_at=r.ended_at, outcome=r.outcome)
            for r in runs
        )
        order = [s for s in _WORST if s in statuses] + [s for s in statuses if s not in _WORST]
        going = next((s for s in ("Running", "Waiting") if s in statuses), None)
        worst = reduce(escalate_outcome, (Outcome(r.outcome) for r in runs if r.outcome), None)
        status = going or (worst.value.title() if worst else order[0])
        first = min(runs, key=lambda r: r.site_index or 0)
        started = min((r.started_at for r in runs if r.started_at), default=None)
        return {
            "full_run_id": f"launch:{launch}",
            "session_id": launch,
            "launch_line": True,
            "open_id": first.run_id,
            "sites": len({r.site_index for r in runs}),
            "summary": ", ".join(f"{statuses[s]} {s.lower()}" for s in order),
            "opened": self._opened.get(
                launch, self.filtered or not set(statuses) <= {"Passed", "Done"}
            ),
            "outcome": status,
            "outcome_class": status_chip_classes(status),
            "serial": "",
            "started": format_datetime(started),
            "ended": "",
            "steps": "",
            "measurements": "",
            "prompt_count": 0,
        }

    def toggle(self, launch: str) -> None:
        if self._table is None:
            return
        line = next(r for r in self._table.rows if r["full_run_id"] == f"launch:{launch}")
        self._opened[launch] = not line["opened"]
        self._table.update_rows(self._shown())

    def attach(self, table: ui.table) -> None:
        """Draw the launch line, and the site name beside each board's serial number."""
        self._table = table
        names = [c["name"] for c in table.columns]
        # The line's text runs from the serial number to the start time.
        covered = names[names.index("serial") + 1 : names.index("started")]
        table.add_slot("body-cell", _cell_template(covered))
        table.on("toggle_launch", lambda e: self.toggle(e.args))


def site_fields(run: Any) -> dict[str, Any]:
    """What a run's row needs to be grouped."""
    return {
        "session_id": run.session_id,
        "site_index": run.site_index or 0,
        "site": site_label(run.site_name, run.site_index),
    }


def _cell_template(covered: list[str]) -> str:
    hidden = ", ".join(f"'{name}'" for name in covered)
    return f"""
<q-td v-if="props.row.launch_line && props.col.name === 'serial'" :props="props"
      colspan="{len(covered) + 1}">
  <span class="testerkit-launch-line row items-center no-wrap q-gutter-x-sm">
    <q-btn flat dense round size="sm"
           :icon="props.row.opened ? 'expand_more' : 'chevron_right'"
           :aria-label="props.row.opened ? 'Fold the sites' : 'Show the sites'"
           @click.stop="() => $parent.$emit('toggle_launch', props.row.session_id)" />
    <b>{{{{ props.row.sites }}}} sites</b>
    <span class="text-muted">{{{{ props.row.summary }}}}</span>
    <span class="text-accent">Open all {{{{ props.row.sites }}}} sites →</span>
  </span>
</q-td>
<q-td v-else-if="!(props.row.launch_line && [{hidden}].includes(props.col.name))" :props="props">
  <span v-if="props.row.board && props.col.name === 'serial'"
        class="testerkit-launch-board text-muted q-mr-sm">{{{{ props.row.site }}}}</span>
  {{{{ props.value }}}}
</q-td>
"""

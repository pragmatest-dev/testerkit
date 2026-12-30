"""Unit tests for ``testerkit.pytest_plugin.helpers`` pure functions."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from testerkit import copies
from testerkit.config_errors import ConfigError
from testerkit.execution._state import add_selection_line, clear_selection_lines
from testerkit.pytest_plugin import helpers
from testerkit.pytest_plugin.helpers import (
    find_station_file,
    join_marker_names,
    resolve_station_id,
    select_station,
)
from testerkit.pytest_plugin.hooks import pytest_report_header


def _marker(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


class TestJoinMarkerNames:
    def test_empty_or_none_returns_none(self) -> None:
        assert join_marker_names(None) is None
        assert join_marker_names([]) is None

    def test_joins_distinct_names_preserving_source_order(self) -> None:
        markers = [_marker("testerkit_sweeps"), _marker("testerkit_limits")]
        assert join_marker_names(markers) == "testerkit_sweeps,testerkit_limits"

    def test_sort_true_sorts_the_joined_names(self) -> None:
        markers = [_marker("zeta"), _marker("alpha")]
        assert join_marker_names(markers, sort=True) == "alpha,zeta"

    def test_dedups_a_marker_yielded_more_than_once_by_iter_markers(self) -> None:
        """docs/36 P4 — the bug this guards: `item.iter_markers()` walks the
        marker chain and yields the SAME name twice when a marker is applied
        at more than one level (e.g. directly on the function and again via
        a fixture/plugin that re-applies it) — it does not de-dupe itself.
        Two marker objects sharing a name are one semantic tag, so the
        rendered string must not repeat it (`testerkit_limits,testerkit_limits`
        was the observed symptom on the run-detail Steps table)."""
        markers = [_marker("testerkit_limits"), _marker("testerkit_limits")]
        assert join_marker_names(markers) == "testerkit_limits"

    def test_dedup_keeps_first_occurrence_position(self) -> None:
        markers = [_marker("a"), _marker("b"), _marker("a"), _marker("c"), _marker("b")]
        assert join_marker_names(markers) == "a,b,c"

    def test_dedup_and_sort_compose(self) -> None:
        markers = [_marker("zeta"), _marker("alpha"), _marker("zeta")]
        assert join_marker_names(markers, sort=True) == "alpha,zeta"


class TestSelectionLinesInHeader:
    """The lines print once per session: the orchestrator prints them, site workers do not."""

    @staticmethod
    def _header(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, worker: bool) -> list[str]:
        monkeypatch.chdir(tmp_path)
        if worker:
            monkeypatch.setenv("_TESTERKIT_SITE_INDEX", "0")
        else:
            monkeypatch.delenv("_TESTERKIT_SITE_INDEX", raising=False)
        clear_selection_lines()
        add_selection_line("station", "bench_01", "--station-definition")
        config = SimpleNamespace(
            stash=pytest.Stash(),
            getoption=lambda name, default=None: default,
            rootpath=tmp_path,
            invocation_params=SimpleNamespace(dir=tmp_path),
        )
        try:
            return pytest_report_header(config)
        finally:
            clear_selection_lines()

    def test_orchestrator_prints_the_line(self, tmp_path: Path, monkeypatch) -> None:
        lines = self._header(monkeypatch, tmp_path, worker=False)

        assert "station:  bench_01   (--station-definition)" in lines

    def test_site_worker_does_not_print_the_line(self, tmp_path: Path, monkeypatch) -> None:
        lines = self._header(monkeypatch, tmp_path, worker=True)

        assert "station:  bench_01   (--station-definition)" not in lines


class TestSelectStation:
    """Station order (Y96): the option, hostname, default_station, the only one, error, none."""

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(copies.socket, "gethostname", lambda: "this-host")
        return tmp_path

    @staticmethod
    def _config(root: Path, station_definition: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(
            stash=pytest.Stash(),
            getoption=lambda name, default=None: station_definition
            if name == "--station-definition"
            else default,
            rootpath=root,
            invocation_params=SimpleNamespace(dir=root),
        )

    @staticmethod
    def _station(root: Path, name: str, text: str = "name: Bench\n") -> Path:
        path = root / "stations" / f"{name}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_station_flag_wins_over_everything(self, project: Path) -> None:
        self._station(project, "a", "name: A\nhostname: this-host\n")
        wanted = self._station(project, "b")
        (project / "testerkit.yaml").write_text("name: p\ndefault_station: a\n")

        choice = select_station(self._config(project, station_definition="b"))

        assert choice == (wanted, "--station-definition")

    def test_hostname_match_beats_default_station(self, project: Path) -> None:
        matched = self._station(project, "a", "name: A\nhostname: this-host\n")
        self._station(project, "b")
        (project / "testerkit.yaml").write_text("name: p\ndefault_station: b\n")

        choice = select_station(self._config(project))

        assert choice == (matched, "hostname this-host")

    def test_default_station_beats_the_only_one_rule(self, project: Path) -> None:
        self._station(project, "a")
        wanted = self._station(project, "b")
        (project / "testerkit.yaml").write_text("name: p\ndefault_station: b\n")

        choice = select_station(self._config(project))

        assert choice == (wanted, "default_station")

    def test_the_only_station_definition_is_chosen(self, project: Path) -> None:
        only = self._station(project, "starter")

        choice = select_station(self._config(project))

        assert choice == (only, "the only station definition")

    def test_two_files_and_no_selector_is_an_error_listing_both(self, project: Path) -> None:
        self._station(project, "a")
        self._station(project, "b")

        with pytest.raises(ConfigError) as info:
            select_station(self._config(project))

        text = str(info.value)
        assert "a, b" in text
        assert "pass --station-definition <id>, or set default_station in testerkit.yaml" in text

    def test_no_station_files_means_no_station(self, project: Path) -> None:
        assert select_station(self._config(project)) is None
        assert find_station_file(self._config(project)) is None
        assert resolve_station_id(self._config(project)) is None

    def test_find_station_file_and_id_follow_the_choice(self, project: Path) -> None:
        only = self._station(project, "starter")
        config = self._config(project)

        assert find_station_file(config) == only
        assert resolve_station_id(config) == "starter"

    def test_a_hostname_on_a_base_selects_the_one_child_that_inherits_it(
        self, project: Path
    ) -> None:
        self._station(project, "family", "name: Family\nhostname: this-host\n")
        child = self._station(project, "bench_a", "name: A\nbase: family\n")
        self._station(project, "other")

        choice = select_station(self._config(project))

        assert choice == (child, "hostname this-host")

    def test_a_hostname_on_a_base_with_two_children_selects_none_of_them(
        self, project: Path
    ) -> None:
        self._station(project, "family", "name: Family\nhostname: this-host\n")
        self._station(project, "bench_a", "name: A\nbase: family\n")
        self._station(project, "bench_b", "name: B\nbase: family\n")

        with pytest.raises(ConfigError, match=r"hostname 'this-host'.*bench_a.*bench_b"):
            select_station(self._config(project))

    def test_two_station_files_naming_one_hostname_is_an_error(self, project: Path) -> None:
        self._station(project, "a", "name: A\nhostname: this-host\n")
        self._station(project, "b", "name: B\nhostname: this-host\n")

        with pytest.raises(ConfigError, match="more than one station file: a, b"):
            select_station(self._config(project))

    def test_an_id_key_is_a_load_error_not_a_hostname_match(self, project: Path) -> None:
        self._station(project, "a", "id: other\nname: A\nhostname: this-host\n")

        with pytest.raises(ConfigError, match="no id key"):
            select_station(self._config(project))

    def test_the_choice_is_made_once_per_session(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._station(project, "starter")
        config = self._config(project)
        reads: list[object] = []
        original = helpers._station_files
        monkeypatch.setattr(
            helpers, "_station_files", lambda cfg: reads.append(cfg) or original(cfg)
        )

        first = select_station(config)
        after_first = len(reads)
        assert find_station_file(config) == first[0]  # type: ignore[index]
        assert resolve_station_id(config) == "starter"

        assert after_first > 0
        assert len(reads) == after_first

    def test_a_station_flag_naming_no_file_is_an_error_listing_the_stations(
        self, project: Path
    ) -> None:
        self._station(project, "starter")

        with pytest.raises(ConfigError) as info:
            select_station(self._config(project, station_definition="nope"))

        assert "nope" in str(info.value)
        assert "starter" in str(info.value)

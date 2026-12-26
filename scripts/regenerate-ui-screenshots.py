"""Regenerate the cropped screenshots used by ``docs/reference/operator-ui/``.

Usage::

    uv run python scripts/regenerate-ui-screenshots.py           # the older pages
    uv run python scripts/regenerate-ui-screenshots.py --pages   # the pages in docs/operator-ui/

What it does:

1. Starts a local ``testerkit serve`` instance on a non-default port (so the
   developer's own running server, if any, isn't disturbed).
2. Waits for the server to respond at ``/``.
3. Walks :data:`MANIFEST`. For each :class:`Shot`, navigates to the
   page, waits for the target element, and writes a cropped PNG to
   ``docs/_assets/operator-ui/<output_path>``.
4. Tears the server down.

The manifest is the source of truth. Adding a screenshot to a docs page
means appending a row here and re-running the script. The PNGs are
committed; this script regenerates them in-place when the UI changes.

Each ``selector`` must resolve to exactly one element via a stable
``data-testid`` attribute. If the page doesn't already have a testid
on the target element, add one to the relevant ``src/testerkit/ui/pages/``
module first — that's part of writing the matching docs page (see
``scripts/SCREENSHOTS.md``).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

from playwright.sync_api import Page, ViewportSize, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSET_ROOT = REPO_ROOT / "docs" / "_assets" / "operator-ui"

# Screenshots run against examples/07-profiles — the canonical fully-
# featured example (catalog + stations + parts + fixtures + profiles +
# real test history). Running against the repo root means CONFIGURATION
# entity pages (/stations, /parts, /fixtures, /instruments, /tests)
# all render empty because the testerkit repo doesn't ship those YAMLs.
#
# To re-seed history data: ``cd examples/07-profiles && pytest`` then
# wait ~3 s for the runs daemon to materialise parquet.
SCREENSHOT_PROJECT = REPO_ROOT / "examples" / "07-profiles"
# Feature-specific examples: 07-profiles streams channels but writes no
# FileStore artifacts; the artifacts example writes blobs but no channels.
# Shots that need artifacts (``/files``) set ``project`` to this one.
ARTIFACTS_PROJECT = REPO_ROOT / "examples" / "10-artifacts-and-byte-streams"
SERVE_HOST = "127.0.0.1"
SERVE_PORT = 8765
SERVE_URL = f"http://{SERVE_HOST}:{SERVE_PORT}"
VIEWPORT: ViewportSize = {"width": 1440, "height": 900}
SERVER_READY_TIMEOUT_S = 45.0
ELEMENT_WAIT_TIMEOUT_MS = 10_000


@dataclass(frozen=True)
class Shot:
    """One cropped screenshot the docs depend on.

    ``url`` is appended to :data:`SERVE_URL` (so use a leading slash:
    ``/results``, ``/metrics``, ...). ``selector`` is a CSS selector
    that must resolve to a single element; the resulting PNG is cropped
    to that element's bounding box. ``output_path`` is relative to
    :data:`ASSET_ROOT` and ends in ``.png``.

    ``viewport_width`` overrides the default capture width for shots
    where a wide element (e.g. a results table) would otherwise render
    far beyond the docs content column. The shot's height tracks the
    default. ``None`` (the default) uses :data:`VIEWPORT`'s width.

    All shots are captured at ``device_scale_factor=2``; the source PNG
    is twice the displayed dimensions so retina downsampling stays crisp.
    """

    url: str
    selector: str
    output_path: str
    viewport_width: int | None = None
    # Which example project to render against. ``None`` → the default
    # SCREENSHOT_PROJECT (07-profiles). Shots needing feature-specific
    # data (e.g. ``/files`` artifacts) point at another example.
    project: Path | None = None
    # Click the tab with this name first, for a tab the address doesn't open.
    tab: str | None = None


# Manifest grows as ``docs/reference/operator-ui/`` pages land. Group
# by screen subdirectory so the file stays scannable.
#
# Example row (kept commented so the first run is a no-op):
#
#   Shot(
#       url="/results",
#       selector="[data-testid='results-table']",
#       output_path="results/table.png",
#   ),
MANIFEST: list[Shot] = [
    # /results — run history
    Shot(
        url="/results",
        selector="[data-testid='results-table']",
        output_path="results/table.png",
    ),
    Shot(
        url="/results",
        selector="[data-testid='results-stats']",
        output_path="results/stats.png",
    ),
    # /results/{run_id} — single-run detail. {LATEST_RUN} resolves at
    # script-start from ``testerkit runs --json --limit 1`` so the shots
    # always point at an existing run.
    Shot(
        url="/results/{LATEST_RUN}",
        selector="[data-testid='result-header']",
        output_path="results/detail-header.png",
    ),
    Shot(
        url="/results/{LATEST_RUN}",
        selector="[data-testid='result-overview']",
        output_path="results/detail-overview.png",
    ),
    Shot(
        url="/results/{LATEST_RUN}?tab=Steps",
        selector="[data-testid='result-steps']",
        output_path="results/detail-steps.png",
    ),
    Shot(
        url="/results/{LATEST_RUN}?tab=Measurements",
        selector="[data-testid='result-measurements']",
        output_path="results/detail-measurements.png",
    ),
    # /metrics — yield / pareto / ppk / retest / time-loss / assets
    Shot(
        url="/metrics?phase=development",
        selector="[data-testid='metrics-filters']",
        output_path="metrics/filters.png",
    ),
    Shot(
        url="/metrics?phase=development",
        selector="[data-testid='metrics-yield']",
        output_path="metrics/yield.png",
    ),
    Shot(
        url="/metrics?tab=Pareto&phase=development&pareto_group=measurement",
        selector="[data-testid='metrics-pareto']",
        output_path="metrics/pareto.png",
    ),
    Shot(
        url="/metrics?tab=Ppk&phase=development",
        selector="[data-testid='metrics-ppk']",
        output_path="metrics/ppk.png",
    ),
    # /explore — Measurements (parametric viewer)
    Shot(
        url="/explore",
        selector="[data-testid='explore-filters']",
        output_path="explore/filters.png",
    ),
    Shot(
        url="/explore",
        selector="[data-testid='explore-presets']",
        output_path="explore/presets.png",
    ),
    Shot(
        url="/explore",
        selector="[data-testid='explore-chart']",
        output_path="explore/chart.png",
    ),
    # /events — event log browser
    Shot(
        url="/events",
        selector="[data-testid='events-filters']",
        output_path="events/filters.png",
    ),
    Shot(
        url="/events",
        selector="[data-testid='events-table']",
        output_path="events/table.png",
    ),
    # /channels — streaming-signal browser
    Shot(
        url="/channels",
        selector="[data-testid='channels-table']",
        output_path="channels/table.png",
    ),
    # /files — FileStore artifact browser. 07-profiles writes no
    # artifacts, so this shot renders against the artifacts example.
    Shot(
        url="/files",
        selector="[data-testid='files-table']",
        output_path="files/table.png",
        project=ARTIFACTS_PROJECT,
    ),
    # / — Dashboard landing
    Shot(
        url="/",
        selector="[data-testid='dashboard-stations']",
        output_path="dashboard/stations.png",
    ),
    Shot(
        url="/",
        selector="[data-testid='dashboard-runs']",
        output_path="dashboard/runs.png",
    ),
    # /launch — start a test session
    Shot(
        url="/launch",
        selector="[data-testid='launch-form']",
        output_path="launch/form.png",
    ),
    # /docs — documentation landing (always present, no seed data needed)
    Shot(
        url="/docs",
        selector="[data-testid='docs-cards']",
        output_path="tour/docs.png",
    ),
    # Tour-bridge hero shots for the CONFIGURATION sidebar entries.
    # The screenshot project (examples/07-profiles) ships YAMLs for all
    # of these so the data-table containers actually render.
    Shot(
        url="/stations",
        selector="[data-testid='stations-table']",
        output_path="tour/stations.png",
    ),
    Shot(
        url="/parts",
        selector="[data-testid='parts-table']",
        output_path="tour/parts.png",
    ),
    Shot(
        url="/fixtures",
        selector="[data-testid='fixtures-table']",
        output_path="tour/fixtures.png",
    ),
    Shot(
        url="/instruments",
        selector="[data-testid='instruments-catalog-table']",
        output_path="tour/instruments.png",
    ),
    # Note: the Inventory tab on /instruments gained the merged-with-
    # badge Status column but isn't captured here because the script
    # doesn't yet support a pre-shot tab-click. Tracked in
    # project_followup_entity_observed_view.md.
    Shot(
        url="/uuts",
        selector="[data-testid='uuts-table']",
        output_path="tour/uuts.png",
    ),
    Shot(
        url="/tests",
        selector="[data-testid='tests-table']",
        output_path="tour/tests.png",
    ),
    Shot(
        url="/profiles",
        selector="[data-testid='profiles-table']",
        output_path="tour/profiles.png",
    ),
    Shot(
        url="/designer",
        selector="[data-testid='designer-surface']",
        output_path="tour/designer.png",
    ),
    Shot(
        url="/files",
        selector="[data-testid='files-table'] .q-table",
        output_path="files.png",
        viewport_width=1080,
        project=ARTIFACTS_PROJECT,
    ),
]

# One picture for each page under ``docs/operator-ui/``, taken with ``--pages`` from a project
# that :func:`_build_page_project` puts together, so all of them show the same runs.
PAGE_SHOTS: list[Shot] = [
    Shot("/", ".nicegui-content", "dashboard.png", 980),
    Shot("/launch?test_profile=development", "[data-testid='launch-form']", "launch.png"),
    Shot("/results", ".nicegui-content", "results.png", 1640),
    Shot("/results/{FAILED_RUN}?tab=Measurements", ".nicegui-content", "run-page.png", 1240),
    Shot(
        "/metrics?tab=Pareto&phase=development&pareto_group=step",
        "[data-testid='metrics-pareto']",
        "metrics.png",
        1000,
    ),
    Shot(
        "/explore?measurement=v_rail&step=holds_across_input&characteristic=rail_3v3"
        "&pin=TP_VOUT&preset=conditions",
        "[data-testid='explore-chart']",
        "measurements.png",
        1000,
    ),
    Shot("/events?event_type=test.measurement", "[data-testid='events-table']", "events.png", 1000),
    Shot("/channels?name=voltage", "[data-testid='channels-table']", "channels.png", 1180),
    Shot(
        "/stations/bench_01#recent-runs",
        ".q-table:has(th:has-text('Outcome'))",
        "stations.png",
        940,
    ),
    Shot("/parts/buck_3v3#stations", ".q-tab-panels", "parts.png", 940),
    Shot("/fixtures/buck_3v3_bench#pin-mappings", ".q-tab-panels", "fixtures.png", 1060),
    Shot(
        "/instruments",
        ".q-table__container:has(th:has-text('Cal Due'))",
        "instruments.png",
        1480,
        tab="Inventory",
    ),
    Shot("/uuts", "[data-testid='uuts-table'] .q-table", "uuts.png", 1080),
    Shot("/tests", "[data-testid='tests-table']", "tests.png", 940),
    Shot("/sequences", "[data-testid='sequences-table'] .q-table", "sequences.png", 940),
    Shot(
        "/profiles/production",
        ".q-table__container:has(th:has-text('Limits'))",
        "profiles.png",
        1760,
    ),
    Shot(
        "/designer?part=buck_3v3&station=bench_01&fixture=buck_3v3_bench",
        "[data-testid='designer-surface'] .nicegui-echart",
        "designer.png",
        1180,
    ),
]
# The project of the page shots: examples/07-profiles plus these files (an operator prompt, a
# fixture for two boards, asset records and a custom page).
PAGE_OVERLAY = REPO_ROOT / "scripts" / "ui-screenshots"
# The runs it is seeded with, oldest first: serial number, nominal reading of the simulated
# multimeter, profile.
PAGE_RUNS = [
    *((f"PB-{n:04d}", 3.30, "development") for n in range(101, 107)),
    ("PB-0107", 3.47, "development"),
    ("PB-0107", 3.31, "development"),
    ("PB-0108", 3.32, "development"),
    ("PB-0110", 3.47, "development"),
]
PAGE_LIVE_UNITS = {"left": "PB-0111", "right": "PB-0112"}
TESTERKIT = str(Path(sys.executable).with_name("testerkit"))


def _wait_for_server(timeout_s: float = SERVER_READY_TIMEOUT_S) -> None:
    """Poll :data:`SERVE_URL` until it returns 200 or the deadline passes."""
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(SERVE_URL, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001 — connection refused / timeout are expected during startup
            last_err = exc
        time.sleep(0.5)
    raise RuntimeError(
        f"testerkit serve did not respond at {SERVE_URL} within {timeout_s}s; "
        f"last error: {last_err!r}"
    )


def _capture(shots: list[Shot]) -> int:
    """Drive Playwright through ``shots`` and write the cropped PNGs.

    Returns the number of shots written.
    """
    if not shots:
        print("regenerate-ui-screenshots: manifest is empty, nothing to capture.")
        return 0
    ASSET_ROOT.mkdir(parents=True, exist_ok=True)
    written = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # 2x device pixel ratio so PNGs stay crisp when the browser
        # downsamples them to the docs content column on a retina
        # display. Source dimensions are twice the displayed dimensions.
        ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=2)
        page = ctx.new_page()
        try:
            for shot in shots:
                target = ASSET_ROOT / shot.output_path
                target.parent.mkdir(parents=True, exist_ok=True)
                # Per-shot viewport override: wide elements like results
                # tables render past the docs column at the default 1440;
                # narrowing the viewport for that shot lets them render
                # at a column-appropriate width before cropping.
                width = (
                    shot.viewport_width if shot.viewport_width is not None else VIEWPORT["width"]
                )
                page.set_viewport_size({"width": width, "height": VIEWPORT["height"]})
                page.goto(SERVE_URL + shot.url, wait_until="networkidle")
                if shot.tab:
                    page.get_by_role("tab", name=shot.tab).click()
                element = page.wait_for_selector(shot.selector, timeout=ELEMENT_WAIT_TIMEOUT_MS)
                if element is None:
                    raise RuntimeError(
                        f"selector {shot.selector!r} did not resolve on {shot.url!r}"
                    )
                page.wait_for_timeout(1500)  # a chart draws itself in after its data arrives
                element.screenshot(path=str(target))
                print(f"regenerate-ui-screenshots: wrote {target.relative_to(REPO_ROOT)}")
                written += 1
        finally:
            browser.close()
    return written


def _resolve_placeholders(shots: list[Shot], project: Path) -> list[Shot]:
    """Substitute dynamic placeholders in shot URLs.

    Currently supports ``{LATEST_RUN}`` — resolved to the most recent
    run id from ``testerkit runs --json --limit 1`` (run in ``project``) so
    detail-page shots don't go stale every time the seed data churns.
    """
    needs_latest = any("{LATEST_RUN}" in s.url for s in shots)
    if not needs_latest:
        return shots
    raw = subprocess.check_output(
        ["uv", "run", "testerkit", "runs", "--json", "--limit", "1"],
        cwd=project,
        text=True,
    )
    rows = json.loads(raw)
    if not rows:
        raise RuntimeError(
            "{LATEST_RUN} placeholder used but ``testerkit runs`` returned no rows; "
            "run a test (e.g. ``cd examples/02-verify && uv run pytest``) and retry."
        )
    latest = rows[0].get("test_run_id") or rows[0].get("run_id")
    if not latest:
        raise RuntimeError(f"{{LATEST_RUN}} resolver: no run_id in row {rows[0]!r}")
    resolved = [
        Shot(
            url=s.url.replace("{LATEST_RUN}", latest),
            selector=s.selector,
            output_path=s.output_path,
            viewport_width=s.viewport_width,
            project=s.project,
        )
        for s in shots
    ]
    print(f"regenerate-ui-screenshots: resolved {{LATEST_RUN}} -> {latest[:8]}")
    return resolved


def _group_by_project(shots: list[Shot]) -> dict[Path, list[Shot]]:
    """Bucket shots by their resolved project, preserving manifest order."""
    groups: dict[Path, list[Shot]] = {}
    for shot in shots:
        groups.setdefault(shot.project or SCREENSHOT_PROJECT, []).append(shot)
    return groups


def _serve(project: Path) -> subprocess.Popen[bytes]:
    """Start ``testerkit serve`` for ``project`` and wait until it responds."""
    proc = subprocess.Popen(
        [TESTERKIT, "serve", "--host", SERVE_HOST, "--port", str(SERVE_PORT)],
        cwd=project,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _wait_for_server()
    return proc


def _teardown(proc: subprocess.Popen[bytes]) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _build_page_project(project: Path) -> None:
    """Copy examples/07-profiles, add :data:`PAGE_OVERLAY` and record :data:`PAGE_RUNS`."""
    ignore = shutil.ignore_patterns("data", "__pycache__", ".pytest_cache")
    shutil.copytree(SCREENSHOT_PROJECT, project, ignore=ignore)
    shutil.copytree(PAGE_OVERLAY, project, ignore=ignore, dirs_exist_ok=True)
    for serial, nominal, profile in PAGE_RUNS:
        _run_page_test(project, serial, nominal, profile)


def _run_page_test(project: Path, serial: str, nominal: float, profile: str) -> None:
    """One run whose simulated multimeter reads about ``nominal`` volts."""
    station = project / "stations" / "bench_01.yaml"
    original = station.read_text()
    reading = "measure_dc_voltage: {nominal: 3.30,"
    if reading not in original:
        raise RuntimeError(f"{station} no longer has {reading!r}: adapt _run_page_test")
    station.write_text(original.replace(reading, f"measure_dc_voltage: {{nominal: {nominal},"))
    try:
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"--uut-serial={serial}"]
            + [f"--test-profile={profile}"],
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
    finally:
        station.write_text(original)


def _shoot(page: Page, selector: str, name: str) -> None:
    page.wait_for_timeout(1500)
    page.locator(selector).first.screenshot(path=str(ASSET_ROOT / name))
    print(f"regenerate-ui-screenshots: wrote {name}")


def _launch(**request: object) -> str:
    """Start a run in the server, with simulated instruments, and return its launch id."""
    body = json.dumps({**request, "mock_instruments": True}).encode()
    headers = {"Content-Type": "application/json"}
    post = urllib.request.Request(f"{SERVE_URL}/api/runs", body, headers)
    with urllib.request.urlopen(post, timeout=30) as response:
        return json.load(response)["run_id"]


def _capture_live(project: Path) -> None:
    """The shots that need a launch in progress: a question, the live page, the sidebar, a gauge."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=2)
        page = ctx.new_page()
        try:
            page.set_viewport_size({"width": 1240, "height": VIEWPORT["height"]})
            one = _launch(uut_serial_number="PB-0109", test_profile="bench_check")
            page.goto(f"{SERVE_URL}/live/{one}")
            dialog = page.locator(".q-dialog .q-card")
            dialog.first.wait_for(timeout=60_000)
            # Nothing of the page behind may show at the dialog's rounded corners.
            page.add_style_tag(
                content=".q-layout{visibility:hidden}.q-dialog__backdrop{background:#fff!important}"
            )
            _shoot(page, ".q-dialog .q-card", "operator-guide.png")
            dialog.get_by_role("button", name="Cancel").click()  # ends the run as terminated
            page.get_by_text("TERMINATED", exact=True).wait_for(state="attached", timeout=60_000)
            both = _launch(uut_serial_numbers=PAGE_LIVE_UNITS, test_profile="two_boards")
            page.goto(f"{SERVE_URL}/live/{both}")
            dialog.first.wait_for(timeout=60_000)
            # Answer the left board, close the right one's question: the table then shows both.
            dialog.last.get_by_role("button", name="Confirm").click()
            page.wait_for_timeout(4000)
            while dialog.count():
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)
            _shoot(page, "[data-testid='live-sites']", "live.png")
            page.goto(f"{SERVE_URL}/", wait_until="networkidle")
            page.wait_for_timeout(1500)
            while dialog.count():
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)
            page.screenshot(path=str(ASSET_ROOT / "tour.png"))
            page.set_viewport_size({"width": 1000, "height": 640})
            page.goto(f"{SERVE_URL}/bringup", wait_until="networkidle")
            _run_page_test(project, "PB-0113", 3.30, "development")
            _shoot(page, ".nicegui-content .q-card", "custom-pages.png")
        finally:
            browser.close()


def _stop_services(project: Path) -> None:
    """End the TesterKit services of the temporary project (their command line names it)."""
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            command = (proc / "cmdline").read_bytes().decode(errors="replace")
            if str(project) in command and "testerkit" in command:
                os.kill(int(proc.name), signal.SIGTERM)
        except OSError:
            continue


def _main_pages() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        os.environ["TESTERKIT_HOME"] = str(root / "home")
        project = root / "project"
        proc = None
        try:
            _build_page_project(project)
            proc = _serve(project)
            runs = json.loads(
                subprocess.check_output(
                    [TESTERKIT, "runs", "--json", "--outcome", "failed", "--limit", "1"],
                    cwd=project,
                )
            )
            shots = [
                replace(s, url=s.url.replace("{FAILED_RUN}", runs[0]["run_id"])) for s in PAGE_SHOTS
            ]
            _capture_live(project)
            _capture(shots)
        finally:
            if proc is not None:
                _teardown(proc)
            _stop_services(project)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate the operator UI screenshots.")
    parser.add_argument(
        "--pages", action="store_true", help="the pictures of docs/operator-ui/, from seeded runs"
    )
    if parser.parse_args().pages:
        return _main_pages()
    total = 0
    # One server per project, in turn (same port — sequential, never
    # concurrent). Most shots render against 07-profiles; feature-
    # specific shots (e.g. /files) name their own example.
    for project, shots in _group_by_project(MANIFEST).items():
        print(f"regenerate-ui-screenshots: serving {project.name} ({len(shots)} shot(s))")
        proc = _serve(project)
        try:
            total += _capture(_resolve_placeholders(shots, project))
        finally:
            _teardown(proc)
    print(f"regenerate-ui-screenshots: done, {total} shot(s) written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

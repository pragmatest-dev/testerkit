"""Open the operator pages of a running ``testerkit serve`` in a browser.

Used by ``check-fresh-install.sh``, in an environment with only the built wheel and Playwright.
A page passes when it answers, shows the text that only its own content has, and raises
nothing in the browser. The editors build their page after the browser connects, so a status
code alone says nothing about them.

    python -I scripts/check_pages.py http://127.0.0.1:8000 SERIAL
"""

from __future__ import annotations

import sys

from playwright.sync_api import Error, sync_playwright

# The starter project's files, so each editor has something to build.
EDITORS = {
    "/sequences/example/edit": "Whole sequence",
    "/parts/example_part/edit": "Allowed, and past readings",
    "/stations/starter/edit": "Compare stations",
    "/fixtures/example_fixture/edit": "Pick a pin, then the terminal",
    "/instruments/generic_dmm/edit": "Range, and what your parts need",
    "/project/edit": "When a run does not say",
}
_WAIT_MS = 30_000


def main(base: str, serial: str, paths: list[str]) -> int:
    pages = {
        "/": "Recent Runs",
        "/results": serial,
        "/launch": "Launch Test",
        "/metrics": "Yield",
        "/explore": "Measurements",
        "/parts": "Example Part",
        "/stations": "Starter Station",
        "/fixtures": "Example Fixture",
        "/sequences": "example",
        **EDITORS,
    }
    failed: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for path, text in pages.items():
            if paths and path not in paths:
                continue
            page = browser.new_page()
            raised: list[str] = []
            page.on("pageerror", lambda error, into=raised: into.append(str(error)))
            try:
                response = page.goto(base + path, timeout=_WAIT_MS)
                if response is None or response.status >= 400:
                    raised.append(f"answered {response and response.status}")
                else:
                    # In the page's content, not in the side menu, which names every page.
                    page.locator(".q-page-container").get_by_text(text).first.wait_for(
                        timeout=_WAIT_MS
                    )
                    # A page closed while it still loads leaves an error in the server's log.
                    page.wait_for_load_state("networkidle", timeout=_WAIT_MS)
            except Error as error:
                raised.append(str(error).splitlines()[0])
            print(f"  {'FAIL' if raised else 'ok'}  {path}", flush=True)
            failed += [f"{path}: {line}" for line in raised]
            page.close()
        browser.close()
    for line in failed:
        print(f"FAIL: {line}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3:]))

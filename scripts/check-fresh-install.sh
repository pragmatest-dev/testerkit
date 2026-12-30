#!/usr/bin/env bash
# Check that a fresh install of the built package works, with the newest dependency versions.
#
#     scripts/check-fresh-install.sh            # Python 3.13
#     scripts/check-fresh-install.sh 3.11       # another Python
#
# Builds the wheel, installs it into a new virtual environment (no lock file, so every
# dependency resolves to the newest version the package allows), then, from an empty folder
# with the repo nowhere on the path, runs `testerkit --help` and one tiny pytest run with a
# station, so TesterKit's own instrument fixtures are built. The run also checks what only an
# installed package can get wrong: pytest rewrites an installed plugin's own asserts, which
# must not judge a step. A step that only records is done, a passed assert is passed and a
# missed assert is failed.
#
# Then it runs the tests of the project `testerkit init --starter` writes, and opens the operator
# pages of `testerkit serve` on it in a browser, the editors among them. Set PLAYWRIGHT_DEPS=1
# to also install the browser's system packages, as a new CI machine needs. Takes a few minutes.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_VERSION="${1:-3.13}"

# Nothing of the caller's environment may reach the new one.
unset VIRTUAL_ENV PYTHONPATH PYTHONHOME UV_PROJECT_ENVIRONMENT PYTEST_ADDOPTS PYTEST_PLUGINS
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE

work="$(mktemp -d "${TMPDIR:-/tmp}/testerkit-fresh-install.XXXXXX")"
project="${work}/project"
starter="${work}/starter"
server=""
python="${work}/venv/bin/python"
export TESTERKIT_HOME="${work}/home"

stop_server() {
  if [[ -n "${server}" ]]; then
    kill "${server}" 2>/dev/null || true
    wait "${server}" 2>/dev/null || true
    server=""
  fi
}

cleanup() {
  stop_server
  # The runs start TesterKit's background services for these folders only; stop them first.
  for folder in "${project}" "${starter}"; do
    if [[ -x "${work}/venv/bin/testerkit" && -d "${folder}" ]]; then
      (cd "${folder}" && timeout 30 "${work}/venv/bin/testerkit" service stop --all >/dev/null) ||
        echo "check-fresh-install: could not stop the services of ${folder}" >&2
    fi
  done
  rm -rf "${work}"
}
trap cleanup EXIT

echo "== build the wheel"
timeout 60 uv build --quiet --wheel --out-dir "${work}/dist" "${REPO_ROOT}"

echo "== install it into a new environment (Python ${PYTHON_VERSION})"
timeout 30 uv venv --quiet --no-project --python "${PYTHON_VERSION}" "${work}/venv"
timeout 90 uv pip install --quiet --no-config --python "${python}" "${work}"/dist/testerkit-*.whl
timeout 30 uv pip freeze --python "${python}" |
  grep -iE "^(testerkit|pytest|fastapi|fastmcp|starlette|pydantic|nicegui|duckdb|filelock|pyarrow|numpy)\b" || true

mkdir -p "${project}/tests" "${project}/stations"
cat >"${project}/testerkit.yaml" <<'EOF'
name: fresh-install-check
data_dir: data
default_station: bench
mock_instruments: true
EOF
cat >"${project}/stations/bench.yaml" <<'EOF'
name: Bench
instruments:
  dmm:
    type: dmm
    driver: builtins.object
    resource_name: TCPIP::192.0.2.1::INSTR
    mock_config:
      measure_dc_voltage: 3.3
EOF
# `testerkit init` writes this setting, so most projects have it.
cat >"${project}/pytest.ini" <<'EOF'
[pytest]
enable_assertion_pass_hook = true
EOF
cat >"${project}/tests/test_fresh_install.py" <<'EOF'
def test_reading(dmm, measure):
    measure("rail", dmm.measure_dc_voltage())


def test_verify_without_limit(dmm, verify):
    verify("rail", dmm.measure_dc_voltage())


def test_assert(dmm):
    assert dmm.measure_dc_voltage() == 3.3


def test_missed_assert(dmm):
    assert dmm.measure_dc_voltage() > 5
EOF

cd "${project}"

echo "== testerkit --help"
timeout 30 "${work}/venv/bin/testerkit" --help >/dev/null

echo "== one pytest run"
status=0
timeout 90 "${python}" -m pytest -q -p no:cacheprovider tests || status=$?
if [[ ${status} -ne 1 ]]; then
  echo "FAIL: expected pytest to exit 1 (one missed assert), got ${status}" >&2
  exit 1
fi

echo "== what was recorded"
runs="$(timeout 30 "${work}/venv/bin/testerkit" runs)"
run_id="$(awk '/fresh-install-check/ {print $1}' <<<"${runs}")"
shown="$(timeout 30 "${work}/venv/bin/testerkit" show "${run_id}")"
for expected in "test_reading: done" "test_verify_without_limit: done" \
  "test_assert: passed" "test_missed_assert: failed"; do
  if ! grep -qF "${expected}" <<<"${shown}"; then
    printf 'FAIL: no step "%s" in:\n%s\n' "${expected}" "${shown}" >&2
    exit 1
  fi
done

echo "== testerkit --version"
timeout 30 "${work}/venv/bin/testerkit" --version

echo "== the starter project's tests"
timeout 60 "${work}/venv/bin/testerkit" init "${starter}" --starter --no-git --no-input >/dev/null 2>&1 ||
  { echo "FAIL: testerkit init --starter" >&2; exit 1; }
cd "${starter}"
timeout 120 "${python}" -m pytest -q -p no:cacheprovider tests \
  --station-definition=starter --mock-instruments --uut-serial-number=PAGES001

echo "== the operator pages"
timeout 90 uv pip install --quiet --no-config --python "${python}" playwright
timeout 600 "${python}" -m playwright install ${PLAYWRIGHT_DEPS:+--with-deps} chromium

# `serve`, and then `serve --reload`, which configures NiceGUI on its own.
open_pages() {
  local flags=$1 port url log
  shift
  port="$("${python}" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
  url="http://127.0.0.1:${port}"
  log="${work}/serve${flags}.log"
  # shellcheck disable=SC2086 # no flag, or one
  "${work}/venv/bin/testerkit" serve --host 127.0.0.1 --port "${port}" ${flags} >"${log}" 2>&1 &
  server=$!
  for _ in $(seq 120); do
    curl --silent --fail --output /dev/null "${url}/api/runs" && break
    kill -0 "${server}" 2>/dev/null || break
    sleep 1
  done
  local result=0
  timeout 600 "${python}" -I "${REPO_ROOT}/scripts/check_pages.py" "${url}" PAGES001 "$@" || result=$?
  stop_server
  if [[ ${result} -ne 0 ]] || grep -q "^Traceback" "${log}"; then
    echo "FAIL: testerkit serve ${flags}; its output:" >&2
    cat "${log}" >&2
    exit 1
  fi
}

open_pages ""
open_pages --reload /project/edit /sequences/example/edit

echo "fresh install: OK"

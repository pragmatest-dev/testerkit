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
# missed assert is failed. Takes under 2 minutes.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_VERSION="${1:-3.13}"

# Nothing of the caller's environment may reach the new one.
unset VIRTUAL_ENV PYTHONPATH PYTHONHOME UV_PROJECT_ENVIRONMENT PYTEST_ADDOPTS PYTEST_PLUGINS
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE

work="$(mktemp -d "${TMPDIR:-/tmp}/testerkit-fresh-install.XXXXXX")"
project="${work}/project"
python="${work}/venv/bin/python"
export TESTERKIT_HOME="${work}/home"

cleanup() {
  # The run starts TesterKit's background services for this folder only; stop them first.
  if [[ -x "${work}/venv/bin/testerkit" && -d "${project}" ]]; then
    (cd "${project}" && timeout 30 "${work}/venv/bin/testerkit" service stop --all >/dev/null) || true
  fi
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

echo "fresh install: OK"

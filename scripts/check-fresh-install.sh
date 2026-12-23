#!/usr/bin/env bash
# Check that a fresh install of the built package works, with the newest dependency versions.
#
#     scripts/check-fresh-install.sh            # Python 3.13
#     scripts/check-fresh-install.sh 3.11       # another Python
#
# Builds the wheel, installs it into a new virtual environment (no lock file, so every
# dependency resolves to the newest version the package allows), then, from an empty folder
# with the repo nowhere on the path, runs `testerkit --help` and one tiny pytest run with a
# station, so TesterKit's own instrument fixtures are built. Takes under 2 minutes.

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
    (cd "${project}" && timeout 30 "${work}/venv/bin/testerkit" daemon stop --all >/dev/null) || true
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
cat >"${project}/tests/test_fresh_install.py" <<'EOF'
def test_reading(dmm, measure):
    measure("rail", dmm.measure_dc_voltage())
EOF

cd "${project}"

echo "== testerkit --help"
timeout 30 "${work}/venv/bin/testerkit" --help >/dev/null

echo "== one pytest run"
timeout 90 "${python}" -m pytest -q -p no:cacheprovider tests

echo "fresh install: OK"

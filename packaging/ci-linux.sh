#!/usr/bin/env bash
# Run with the pinned release tags in tests/upgrade29.py and an isolated Python 3.12 installation.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. QT_QPA_PLATFORM=offscreen
python="${PYTHON:-python3}"
case "${1:-test}" in
  test)
    "${RUFF:-ruff}" check --no-cache .
    for script in ui/*.js; do node --check "$script"; done
    "$python" -B -m unittest discover -s tests -q
    "$python" -B tests/cloud_transport50.py
    "$python" -B tests/calendar_workers66.py
    "$python" -B tests/scale52.py
    "$python" -B tests/upgrade29.py --source --baseline
    ;;
  desktop|desktop-small|desktop-wide)
    sizes=(1024x720 1440x960)
    if [[ "$1" == desktop-small ]]; then sizes=(1024x720); fi
    if [[ "$1" == desktop-wide ]]; then sizes=(1440x960); fi
    if [[ "$1" != desktop-wide ]]; then
      "$python" -B tests/desktop_deb603.py
      "$python" -B tests/desktop_fit41.py
    fi
    for resolution in "${sizes[@]}"; do
      export SR_TEST_WIDTH="${resolution%x*}" SR_TEST_HEIGHT="${resolution#*x}"
      for script in tests/desktop*.py tests/{chart,upgrade}_smoke.py; do
        case "$script" in
          tests/desktop_kit.py|tests/desktop_deb603.py|tests/desktop_fit41.py) continue ;;
        esac
        printf 'Desktop %s %s\n' "$resolution" "$script"
        "$python" -B "$script"
      done
      SR_TEST_STAGE50=1 "$python" -B tests/desktop_cloud50.py
    done
    if [[ "$1" == desktop-small ]]; then exit 0; fi
    # Smallest desktop with a scaled display and a manually narrowed assistant.
    QT_SCALE_FACTOR=1.5 SR_TEST_WIDTH=760 SR_TEST_HEIGHT=500 "$python" -B tests/desktop_agent662.py
    SR_TEST_WIDTH=1440 SR_TEST_HEIGHT=960 "$python" -B tests/capture_showcase60.py --check
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 "$python" -B tests/desktop_density65.py
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 SR_DAILY_ROUNDS=20 "$python" -B tests/daily_performance65.py
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 "$python" -B tests/window_scale64.py --quick --trace
    SR_TEST_WIDTH=1024 SR_TEST_HEIGHT=720 "$python" -B tests/input_performance471.py
    SR_TEST_WIDTH=1024 SR_TEST_HEIGHT=720 "$python" -B tests/assistant_performance662.py
    SR_TEST_SCALE=1 "$python" -B tests/chart_performance451.py
    SR_TEST_SCALE=1.5 "$python" -B tests/chart_performance451.py --profile
    ;;
  build)
    out=$(mktemp -d "${TMPDIR:-/tmp}/stockradar-ci.XXXXXXXX")
    echo "Build directory $out"
    PYTHON="$python" bash packaging/build-linux.sh "$out"
    "$python" -B tests/verify_release.py "$out" --smoke
    "$python" -B tests/package_flow41.py "$out"
    "$python" -B tests/package_workers41.py "$out"
    "$python" -B tests/upgrade29.py --baseline --deb-dir "$out"
    ;;
  *) echo 'Expected test, desktop or build' >&2; exit 2 ;;
esac

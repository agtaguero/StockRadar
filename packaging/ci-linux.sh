#!/usr/bin/env bash
# Run with the pinned release tags in tests/upgrade/upgrade29.py and an isolated Python 3.12 installation.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. QT_QPA_PLATFORM=offscreen
python="${PYTHON:-python3}"
case "${1:-test}" in
  test)
    "${RUFF:-ruff}" check --no-cache .
    "${RUFF:-ruff}" format --no-cache --check .
    shopt -s globstar
    for script in ui/**/*.js; do node --check "$script"; done
    "$python" -B -m tests.release.check_suite
    "$python" -B -m unittest discover -s tests/unit -t . -q
    "$python" -B -m tests.integration.cloud_transport50
    "$python" -B -m tests.integration.calendar_workers66
    "$python" -B -m tools.scale52
    "$python" -B -m tests.upgrade.upgrade29 --source --baseline
    ;;
  desktop|desktop-small|desktop-wide)
    sizes=(1024x720 1440x960)
    if [[ "$1" == desktop-small ]]; then sizes=(1024x720); fi
    if [[ "$1" == desktop-wide ]]; then sizes=(1440x960); fi
    if [[ "$1" != desktop-wide ]]; then
      "$python" -B -m tests.desktop.desktop_deb603
      "$python" -B -m tests.desktop.desktop_fit41
    fi
    # Preserve the desktop* tour order, followed by the standalone smoke scripts.
    scripts=(tests/desktop/desktop*.py)
    for script in tests/desktop/*.py; do
      case "${script##*/}" in
        __init__.py|capture_guide41.py|capture_showcase60.py|desktop*.py) continue ;;
      esac
      scripts+=("$script")
    done
    for resolution in "${sizes[@]}"; do
      export SR_TEST_WIDTH="${resolution%x*}" SR_TEST_HEIGHT="${resolution#*x}"
      for script in "${scripts[@]}"; do
        module=${script##*/}
        case "$module" in
          desktop_deb603.py|desktop_fit41.py) continue ;;
        esac
        printf 'Desktop %s %s\n' "$resolution" "$script"
        "$python" -B -m "tests.desktop.${module%.py}"
      done
      SR_TEST_STAGE50=1 "$python" -B -m tests.desktop.desktop_cloud50
    done
    if [[ "$1" == desktop-small ]]; then exit 0; fi
    # Smallest desktop with a scaled display and a manually narrowed assistant.
    QT_SCALE_FACTOR=1.5 SR_TEST_WIDTH=760 SR_TEST_HEIGHT=500 "$python" -B -m tests.desktop.desktop_agent662
    SR_TEST_WIDTH=1440 SR_TEST_HEIGHT=960 "$python" -B -m tests.desktop.capture_showcase60 --check
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 "$python" -B -m tests.desktop.desktop_density65
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 SR_DAILY_ROUNDS=20 "$python" -B -m tools.daily_performance65
    SR_TEST_WIDTH=1366 SR_TEST_HEIGHT=768 "$python" -B -m tools.window_scale64 --quick --trace
    SR_TEST_WIDTH=1024 SR_TEST_HEIGHT=720 "$python" -B -m tools.input_performance471
    SR_TEST_WIDTH=1024 SR_TEST_HEIGHT=720 "$python" -B -m tools.assistant_performance662
    SR_TEST_SCALE=1 "$python" -B -m tools.chart_performance451
    SR_TEST_SCALE=1.5 "$python" -B -m tools.chart_performance451 --profile
    ;;
  build)
    out=$(mktemp -d "${TMPDIR:-/tmp}/stockradar-ci.XXXXXXXX")
    echo "Build directory $out"
    PYTHON="$python" bash packaging/build-linux.sh "$out"
    "$python" -B -m tests.release.verify_release "$out" --smoke
    "$python" -B -m tests.release.package_flow41 "$out"
    "$python" -B -m tests.release.package_workers41 "$out"
    "$python" -B -m tests.upgrade.upgrade29 --baseline --deb-dir "$out"
    ;;
  *) echo 'Expected test, desktop or build' >&2; exit 2 ;;
esac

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
  desktop)
    "$python" -B tests/desktop_deb603.py
    for resolution in 1024x720 1440x960; do
      export SR_TEST_WIDTH="${resolution%x*}" SR_TEST_HEIGHT="${resolution#*x}"
      for page in chart451 tour41 quality44 focus34 collector41 vault41 release45 update46 exit41 \
          manual41 opening461 quant47 input471 work50 ticks50 board50 cloud50 planning50 pool50 example50 picklesson50 repeat50 dailysetup50 plan662 agent662 \
          history50 ideas50 faults50 ratings50 dense50 practice50 basket50 press50 return50 runtime50 preview50 expand50 personal50 \
          marks50 switch50 listprices50 entries50 replay23 language29 workspace51 research52 factors53 strategy54 lab55 arena56 learn57 evidence58 study59 runtime60 navigation60 clock606 menu61 firstlive61 \
          rules21 formula26 tester26 joint30 replay32 lab39 tasks62 backtest62 quality30 schedule31 repair63 intraday631 options63 startup63 assessment64 density65 cockpit35 holidays66; do
        "$python" -B "tests/desktop_${page}.py"
      done
      SR_TEST_STAGE50=1 "$python" -B tests/desktop_cloud50.py
    done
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

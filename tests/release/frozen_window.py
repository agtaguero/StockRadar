"""Instrument temporary Linux package copies after verifying the original files."""

import os
import subprocess
import time


def disable_update_checks(home):
    """The first automatic update timer may expire during a long tour."""
    from radar.app.releases import PREFS
    from radar.base.channels import write

    write(home / PREFS, {"enabled": False})


def run_window(program, home, script, label, timeout=150):
    """Run the bundled executable, with no checkout on its Python path."""
    disable_update_checks(home)
    (home / "runtime").mkdir(mode=0o700)
    env = dict(os.environ, HOME=str(home), STOCKRADAR_HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("PYTHONPATH", None)
    for key in ("CONFIG_HOME", "DATA_HOME", "CACHE_HOME", "STATE_HOME", "RUNTIME_DIR"):
        env["XDG_" + key] = str(home / key.split("_")[0].lower())
    entry = program / "_internal/ui/shared/app.js"
    original = entry.read_bytes()
    log = home / "console.log"
    try:
        entry.write_bytes(original + b"\n;" + script.encode("utf-8"))
        with (
            log.open("w") as output,
            subprocess.Popen(
                [program / "StockRadar"], cwd=home, env=env, stdout=output, stderr=subprocess.STDOUT
            ) as proc,
        ):
            try:
                deadline = time.monotonic() + timeout
                while proc.poll() is None and time.monotonic() < deadline:
                    if label + " " in log.read_text(errors="replace"):
                        break
                    time.sleep(0.25)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
    finally:
        entry.write_bytes(original)
    text = log.read_text(errors="replace")
    if label + " OK" not in text or label + " FAIL" in text:
        raise RuntimeError(f"{program.name} {label}\n{text[-1800:]}")
    print(program.name, next(row for row in text.splitlines() if label + " OK" in row), flush=True)


def tour(program, home):
    from tests.support.desktop_kit import PRELUDE, offline_libraries
    from tests.support.page_tour import TOUR

    home.mkdir(mode=0o700)
    offline_libraries(home)
    # A packaged process has no external Qt driver to acknowledge screenshots.
    # Run the same layout checks and signal completion through its console.
    script = (
        PRELUDE
        + "const ack=setInterval(()=>{if(window.capture) window.capture=''},80);\n"
        + TOUR
        + r"""
clearInterval(ack);
console.error('TOUR41 OK '+routes.length+' public pages in demo and live, '+nested.size+' nested demo views, all with F1');
})().catch(e=>console.error('TOUR41 FAIL '+String(e)+' '+e.stack));
"""
    )
    run_window(program, home, script, "TOUR41", timeout=180)

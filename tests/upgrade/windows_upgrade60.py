"""Run with the installed runtime on a throwaway upgrade profile."""

import os
import stat
import sys
from pathlib import Path


def _directory_id(path):
    info = path.stat(follow_symlinks=False)
    if (
        not stat.S_ISDIR(info.st_mode)
        or not info.st_ino
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return None
    return f"{info.st_dev}/{info.st_ino}"


def check_cleanup(step, program, profile):
    """The installer moves the old directory to a generated sibling name."""
    marker = profile / "old-directory.txt"
    if step == "seed":
        owner = (program / "StockRadar.install").read_text()
        identity = _directory_id(program)
    else:
        owner, identity = marker.read_text(encoding="ascii").splitlines()
    plan = "app/docs/plan-6.6.2.md"
    owned = ("app/radar/core.py", "app/ui/app.js", "runtime/python.exe", "StockRadar.install")
    if owner == "StockRadar 6.6.2":
        owned += (plan, "app/radar/agent662.py", "app/ui/plan662.js")
        foreign = ("app/radar/app/core.py", "app/ui/shared/app.js")
    else:
        assert owner == "StockRadar 6.0.0"
        foreign = (plan, "app/ui/shared/app.js")
    if step == "seed":
        assert identity and all((program / path).is_file() for path in owned)
        marker.write_text(f"{owner}\n{identity}", encoding="ascii")
        # Later versions ship these names. This installer must preserve both files.
        for path in foreign:
            probe = program / path
            probe.parent.mkdir(exist_ok=True)
            with probe.open("x", encoding="ascii") as stream:
                stream.write(identity)
        return
    assert identity != _directory_id(program)
    (old,) = [entry for entry in program.parent.iterdir() if _directory_id(entry) == identity]
    for path in foreign:
        assert (old / path).read_text(encoding="ascii") == identity, path
    for path in owned:
        assert not (old / path).exists(), path


def main():
    import launch

    launch.prepare()
    installed = Path(sys.executable).resolve().parents[1] / "app"
    # The same script is run inside both the old installation and its replacement.
    if (installed / "radar/core.py").is_file():
        from radar import core, safety41, strategy54
    else:
        from radar.app import core
        from radar.app import diagnostics as safety41
        from radar.strategy import versions as strategy54
    assert all(
        Path(m.__file__).resolve().is_relative_to(installed) for m in (core, safety41, strategy54)
    )
    step, version, folder = sys.argv[1:]
    assert safety41.VERSION == version and step in ("seed", "verify")
    root = Path(folder)
    marker = root / "upgrade60.fixture"
    if step == "seed":
        root.mkdir(mode=0o700, exist_ok=False)
        marker.write_text("synthetic only", encoding="ascii")
        (root / "mode").write_text("live", encoding="ascii")
    assert marker.read_text(encoding="ascii") == "synthetic only"
    assert (root / "mode").read_text(encoding="ascii") == "live"
    app = core.Core(root)
    try:
        db = app.db.connection
        if step == "seed":
            app.db.watch("600036", "重点观察", "升级核对")
            app.db.position("600036", 42.51, 300)
            spec = strategy54.build()
            first = strategy54.save(db, spec)
            strategy54.save(db, dict(spec, name="升级验证第二版"), first["id"])
        assert db.execute("SELECT note FROM watch WHERE code='600036'").fetchone()[0] == "升级核对"
        assert tuple(db.execute("SELECT cost,qty FROM positions WHERE code='600036'").fetchone()) == (
            42.51,
            300,
        )
        second, first = strategy54.saved(db)
        assert second["name"] == "升级验证第二版" and second["revision"] == 2
        assert second["parent"] == first["id"] and second["family"] == first["family"]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchone()
        print("Windows profile", version, step, "OK", flush=True)
    finally:
        app.db.close()
    # Never add probes to a locally installed application. The release job
    # creates a disposable 6.x installation after checking the path is free.
    if (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("GITHUB_REPOSITORY") == "agtaguero/StockRadar"
    ):
        assert root.parent.resolve() == Path(os.environ["STOCKRADAR_HOME"]).resolve()
        assert installed.parent == Path(os.environ["LOCALAPPDATA"]).resolve() / "Programs/StockRadar"
        check_cleanup(step, installed.parent, root)
        print("Windows upgrade cleanup", step, "OK")


if __name__ == "__main__":
    main()

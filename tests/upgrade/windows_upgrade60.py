"""Run with the installed runtime on a throwaway upgrade profile."""

import sys
from pathlib import Path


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
    assert all(Path(m.__file__).resolve().is_relative_to(installed) for m in (core, safety41, strategy54))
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
        assert tuple(db.execute("SELECT cost,qty FROM positions WHERE code='600036'").fetchone()) == (42.51, 300)
        second, first = strategy54.saved(db)
        assert second["name"] == "升级验证第二版" and second["revision"] == 2
        assert second["parent"] == first["id"] and second["family"] == first["family"]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchone()
        print("Windows profile", version, step, "OK", flush=True)
    finally:
        app.db.close()


if __name__ == "__main__":
    main()

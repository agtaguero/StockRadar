"""Start the desktop, an independent worker or a command-line check."""

import os
import sys
import threading
from pathlib import Path

from radar.app import diagnostics as safety41
from radar.base import database as sql41
from radar.base import error_log as errorlog
from radar.base import host as host45

HOME = host45.profile()


def run():
    global HOME
    if host45.WINDOWS and sys.argv[1:3] == ["--login", "--profile"]:
        if len(sys.argv) != 4 or not Path(sys.argv[3]).is_absolute():
            return 1
        os.environ["STOCKRADAR_HOME"] = sys.argv[3]
        HOME = host45.profile()
    if sys.argv[1:] == ["--check-updates"]:
        from radar.app import releases as update46

        try:
            raw = update46.latest(host45.WINDOWS, threading.Event())
            signed = update46.read_manifest(raw, host45.WINDOWS)
            print(
                "StockRadar",
                safety41.VERSION,
                "GitHub",
                signed["version"],
                signed["commit"],
                "Ed25519 OK",
                "有新版本" if update46.newer(signed["version"]) else "无更高版本",
            )
            return 0
        except (ValueError, OSError) as err:
            print("检查未完成", err, file=sys.stderr)
            return 1
    if sys.argv[1:2] == ["--verify-release"]:
        from radar.base import release_signature as signature45

        try:
            if len(sys.argv) != 3:
                raise ValueError("用法　stockradar --verify-release 安装包或版本清单")
            result = safety41.local(sys.argv[2])
            if not result["signed"]:
                raise ValueError("未找到受信任的签名，不能确认发布者")
            print("StockRadar", result["version"], result["artifact"], "Ed25519 OK", result["result"])
            print("SPKI SHA-256", signature45.fingerprint())
            return 0
        except (ValueError, OSError) as err:
            print("核验未通过", err, file=sys.stderr)
            return 1
    if sys.argv[1:] == ["--check-initials"]:
        from radar.app import package_checks as check41

        print("INITIALS OK", check41.initials())
        return 0
    if sys.argv[1:] in (["--check-security"], ["--check-guide"]):
        from radar.app import package_checks as check41

        if sys.argv[1] == "--check-guide":
            check41.guide()
        else:
            check41.security()
        return 0
    if sys.argv[1:] in (["--archive"], ["--monitor"]) and not sql41.child_unlock(HOME):
        return 1
    if sys.argv[1:] in (["--archive"], ["--monitor"]):
        errorlog.install(HOME, sys.argv[1][2:], safety41.VERSION)
    if sys.argv[1:] == ["--archive"]:
        from radar.workers.collector import serve

        return serve(HOME)
    if sys.argv[1:] == ["--monitor"]:
        from radar.workers.monitor_worker import serve

        return serve(HOME)
    if sys.argv[1:] == ["--check-https"]:
        # Exercise the packaged HTTPS stack without contacting a provider or opening a database.
        import ssl
        from urllib.request import HTTPSHandler, build_opener

        ctx = ssl.create_default_context()
        if not ctx.check_hostname or ctx.verify_mode != ssl.CERT_REQUIRED:
            raise RuntimeError("HTTPS 证书或主机名校验未开启")
        build_opener(HTTPSHandler(context=ctx))
        print("HTTPS OK")
        return 0
    # Leave Qt and the web engine unloaded for the independent workers and checks.
    from radar.app.desktop_window import start

    return start(HOME, sys.argv)


if __name__ == "__main__":
    sys.exit(run())

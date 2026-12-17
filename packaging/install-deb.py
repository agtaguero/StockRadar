#!/usr/bin/python3 -IB
"""DEB-only PolicyKit target. No user filenames, executable options or GUI.

The desktop sends a signed manifest followed by a bounded stream, never a
pathname. Only after its window and profile have closed may dpkg run.
"""

import errno
import fcntl
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = "/usr/libexec/stockradar"
ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/root",
    "LC_ALL": "C",
    "DEBIAN_FRONTEND": "noninteractive",
}
LIMIT = 512 * 1024**2
INVALID, BUSY, VERSION, DEPENDENCIES, SPACE, INTERRUPTED, INSTALL, SYSTEM = range(20, 28)


def require(ok, code=INVALID):
    if not ok:
        raise SystemExit(code)


def command(*args, code=SYSTEM, timeout=30):
    result = subprocess.run(
        args, env=ENV, cwd="/", stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout
    )
    require(result.returncode == 0, code)
    return result.stdout.decode("utf-8", errors="replace").strip()


def installed():
    fields = command(
        "/usr/bin/dpkg-query",
        "-W",
        "-f=${Status}\\t${Architecture}\\t${Version}",
        "stockradar",
        code=VERSION,
    ).split("\t")
    require(len(fields) == 3 and fields[:2] == ["install ok installed", "amd64"], VERSION)
    return fields[2]


def unlocked():
    # Probe only. Never remove lock files or keep a competing lock during dpkg.
    for name in ("/var/lib/dpkg/lock-frontend", "/var/lib/dpkg/lock"):
        try:
            with open(name, "r+b") as lock:
                fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except FileNotFoundError:
            continue
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise SystemExit(BUSY) from None
            raise


def receive(source, folder, signatures, version):
    size = int.from_bytes(source.read(4), "big")
    require(0 < size <= 65536)
    raw = source.read(size)
    require(len(raw) == size)
    doc = signatures.validate(raw)
    require("platform" not in doc and doc["version"] == version)
    name = signatures.filenames(version)[0]
    expected = doc["files"][name]
    left = expected["bytes"]
    require(0 < left <= LIMIT)
    require(shutil.disk_usage(folder).free >= left + 16 * 1024**2, SPACE)
    path = folder / name
    digest = hashlib.sha256()
    with path.open("xb") as dest:
        while left:
            block = source.read(min(left, 256 * 1024))
            require(block)
            dest.write(block)
            digest.update(block)
            left -= len(block)
        dest.flush()
        os.fsync(dest.fileno())
    require(digest.hexdigest() == expected["sha256"])
    return path


def preflight(path, version):
    fields = command(
        "/usr/bin/dpkg-deb",
        "--show",
        "--showformat=${Package}\\n${Version}\\n${Architecture}\\n${Installed-Size}",
        path,
        code=INVALID,
    ).splitlines()
    require(len(fields) == 4 and fields[:3] == ["stockradar", version, "amd64"])
    require(fields[3].isascii() and fields[3].isdecimal() and 0 < int(fields[3]) < 2**31)
    require(shutil.disk_usage("/opt").free >= int(fields[3]) * 1024 + 64 * 1024**2, SPACE)
    # Reject changes to any other package. APT is only asked for a simulation.
    plan = command(
        "/usr/bin/apt-get",
        "--simulate",
        "--no-remove",
        "--no-download",
        "--only-upgrade",
        "--no-install-recommends",
        "install",
        path,
        code=DEPENDENCIES,
    )
    actions = re.findall(r"^(Inst|Conf|Remv|Purg) (\S+)", plan, re.MULTILINE)
    require(actions == [("Inst", "stockradar"), ("Conf", "stockradar")], DEPENDENCIES)


def transaction(source, output, signatures, version, folder):
    require(signatures.VERSION.fullmatch(version))
    current = installed()
    require(signatures.VERSION.fullmatch(current), VERSION)
    require(tuple(map(int, version.split("."))) > tuple(map(int, current.split("."))), VERSION)
    unlocked()
    output.write(b"SEND\n")
    output.flush()
    path = receive(source, folder, signatures, version)
    preflight(path, version)
    unlocked()
    output.write(b"READY\n")
    output.flush()
    # EOF (including a crash), a partial command or a timeout never commits.
    require(source.read(8) == b"INSTALL\n" and source.read(1) == b"", INTERRUPTED)
    require(installed() == current, VERSION)
    unlocked()
    signal.alarm(0)
    # An in-flight installation must be allowed to complete even on desktop exit.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    command("/usr/bin/dpkg", "--refuse-downgrade", "--install", path, code=INSTALL, timeout=None)
    require(installed() == version, INSTALL)


def expired(*_):
    raise SystemExit(INTERRUPTED)


def main():
    caller = os.getenv("PKEXEC_UID", "")
    require(
        sys.flags.isolated
        and os.geteuid() == 0
        and caller.isdecimal()
        and int(caller) > 0
        and len(sys.argv) == 2
        and sys.argv[0] == LIB + "/install-update",
        SYSTEM,
    )
    os.environ.clear()
    os.environ.update(ENV)
    os.chdir("/")
    os.umask(0o022)
    sys.path.insert(0, LIB)
    import signature45

    signal.signal(signal.SIGALRM, expired)
    signal.alarm(180)
    try:
        with tempfile.TemporaryDirectory(prefix="stockradar-", dir="/var/tmp") as temp:
            transaction(sys.stdin.buffer, sys.stdout.buffer, signature45, sys.argv[1], Path(temp))
    except ValueError:
        return INVALID
    except OSError as exc:
        return SPACE if exc.errno in (errno.ENOSPC, errno.EDQUOT) else SYSTEM
    except subprocess.TimeoutExpired:
        return INTERRUPTED
    finally:
        signal.alarm(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())

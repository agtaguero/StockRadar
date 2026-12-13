"""Cross-check the Git index and the builder's allowlist without printing any file contents."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    rb"|\b(?:gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_[a-zA-Z0-9_]{40,}|AKIA[A-Z0-9]{16})\b"
    rb"|\bsk-(?:proj-)?[a-zA-Z0-9_-]{26,}\b"
    rb"|https?://[^\s/:@]+:[^\s/@]{8,}@"
)
MAX = 1024 * 1024


def policy(name, raw):
    if not 0 <= len(raw) <= MAX or raw.startswith(b"version https://git-lfs.github.com/spec/"):
        return "文件过大或包含 LFS 指针"
    if name.endswith(".png"):
        if not raw.startswith(b"\x89PNG\r\n\x1a\n") or b"eXIf" in raw:
            return "请检查演示图片格式和元数据"
        return ""
    if b"\0" in raw:
        return "意外的二进制文件"
    try:
        raw.decode("utf-8")
    except UnicodeError:
        return "请使用 UTF-8 源文件"
    if SECRETS.search(raw):
        return "疑似凭据或私钥，请移出索引并按需轮换"
    return ""


def audit():
    def output(*args):
        return subprocess.check_output(args, cwd=ROOT).rstrip(b"\0").split(b"\0")

    expected = set(output("bash", "packaging/build-linux.sh", "--files"))
    tracked = {}
    for entry in output("git", "ls-files", "--stage", "-z"):
        mode, oid, stage = entry.partition(b"\t")[0].split()
        name = entry.partition(b"\t")[2]
        if mode not in (b"100644", b"100755") or stage != b"0" or name in tracked:
            raise ValueError(f"不允许符号链接、子模块或未合并条目 {name!r}")
        tracked[name] = oid
    mismatch = expected.symmetric_difference(tracked)
    if mismatch:
        raise ValueError(f"暂存区与构建白名单不一致，请检查 {sorted(mismatch)[:10]!r}")
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            for name, oid in tracked.items():
                proc.stdin.write(oid + b"\n")
                proc.stdin.flush()
                hash_id, kind, size = proc.stdout.readline().split()
                if hash_id != oid or kind != b"blob" or int(size) > MAX:
                    raise ValueError(f"请检查类型与体积 {name!r}")
                data = proc.stdout.read(int(size))
                if len(data) != int(size) or proc.stdout.read(1) != b"\n":
                    raise ValueError("Git 对象读取不完整")
                finding = policy(name.decode("utf-8"), data)
                if finding:
                    raise ValueError(f"{finding} {name!r}")
        finally:
            proc.stdin.close()
        if proc.wait():
            raise ValueError("Git 索引检查失败")
    print(f"Git index and distribution allowlist OK ({len(tracked)} files)")


if __name__ == "__main__":
    audit()

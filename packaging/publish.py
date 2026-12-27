"""Attach signed files to an existing GitHub draft. Never sign, replace an asset or publish."""

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radar.base import release_signature as sig

REPO = "agtaguero/StockRadar"
ROOT = Path(__file__).resolve().parents[1]
PUBLIC = "StockRadar-release.pem"
ALIASES = ("StockRadar-linux-amd64.json", "StockRadar-windows-x64.json")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def command(*args, **options):
    return subprocess.check_output(args, cwd=ROOT, **options)


def manifests(version):
    sig.filenames(version)
    return f"StockRadar-{version}.json", f"StockRadar-{version}-windows-x64.json"


def tables(version, docs):
    deb = sig.filenames(version)[0]
    windows = sig.filenames(version, windows=True)
    names = ("SHA256SUMS", f"StockRadar-{version}-windows-x64-SHA256SUMS.txt")
    texts = {
        name: "".join(f"{files[f]['sha256']}  {f}\n" for f in sorted(files)).encode()
        for name, files in zip(names, (doc["files"] for doc in docs))
    }
    signatures = [name + ".sig" for name in (*names, deb, *windows)]
    return texts, signatures


def proofs(version, linux, windows):
    roots = (linux, windows)
    raw = [sig.read_small(p / name) for p, name in zip(roots, manifests(version))]
    docs = [sig.validate(value) for value in raw]
    texts, signatures = tables(version, docs)
    for root, (name, text) in zip(roots, texts.items()):
        check(sig.read_small(root / name) == text, f"摘要表错误 {name}")
        check(sig.read_small(root / PUBLIC) == sig.read_small(ROOT / "packaging" / PUBLIC), "公钥不符")
    return {
        "version": version,
        "manifests": [value.decode("ascii") for value in raw],
        "signatures": {
            name: base64.b64encode(
                sig.read_small((windows if "windows" in name else linux) / name, 64)
            ).decode()
            for name in signatures
        },
    }


def validate(proof, folder):
    version = proof["version"]
    expected = manifests(version)
    check(len(proof["manifests"]) == 2, "需要双端清单")
    commit = command("git", "rev-parse", "--verify", f"refs/tags/v{version}^{{commit}}").decode().strip()
    checks = {PUBLIC: sig.read_small(ROOT / "packaging" / PUBLIC)}
    docs = []
    for index, (name, raw) in enumerate(zip(expected, proof["manifests"])):
        data = sig.validate(raw)
        check(
            data["version"] == version
            and data["commit"] == commit
            and (data.get("platform") == "windows") == bool(index),
            "平台、版本或 Git 标签不符",
        )
        checks[name] = raw.encode("ascii")
        (folder / ALIASES[index]).write_bytes(checks[name])
        docs.append(data)
    texts, signatures = tables(version, docs)
    checks.update(texts)
    for name in signatures:
        value = base64.b64decode(proof["signatures"][name], validate=True)
        check(len(value) == 64, "签名长度无效")
        checks[name] = value
    for name, raw in texts.items():
        sig.verify_bytes(raw, checks[name + ".sig"])
    for name, raw in checks.items():
        (folder / name).write_bytes(raw)
    return docs, checks


def pointer(item):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{item['sha256']}\nsize {item['bytes']}\n".encode()


def assets(proof, folder, roots=None):
    version = proof["version"]
    docs, checks = validate(proof, folder)
    paths = [folder / name for name in ALIASES]
    for index, doc in enumerate(docs):
        for name, item in doc["files"].items():
            path = folder / name
            if roots:
                source = roots[index] / name
                check(source.is_file() and not source.is_symlink(), f"缺少文件 {name}")
                path.symlink_to(source.resolve())
            else:
                with path.open("xb") as f:
                    subprocess.run(
                        ["git", "lfs", "smudge", "--", name],
                        cwd=ROOT,
                        input=pointer(item),
                        stdout=f,
                        check=True,
                    )
            check(
                path.stat().st_size == item["bytes"] and sig.digest(path) == item["sha256"],
                f"摘要不一致 {name}",
            )
            if name + ".sig" in checks:
                sig.verify_bytes(path.read_bytes(), checks[name + ".sig"])
            paths.append(path)
    # Derive the second manual directly from the signed Windows archive.
    guide = folder / f"StockRadar-{version}-windows-x64-Guide.pdf"
    with zipfile.ZipFile(folder / sig.filenames(version, windows=True)[0]) as archive:
        pdf = archive.getinfo("StockRadar/StockRadar-Guide.pdf")
        check(pdf.file_size < 64 * 1024**2, "手册过大")
        guide.write_bytes(archive.read(pdf))
    bundle = folder / f"StockRadar-{version}-checks.zip"
    with zipfile.ZipFile(bundle, "x") as archive:
        for name, raw in sorted(checks.items()):
            archive.writestr(zipfile.ZipInfo(name), raw)
    return [*paths, guide, bundle]


def relay(proof, paths):
    # Transport only. No LFS pointers, downloads branch or installer objects in the Git history.
    remote = (
        command("git", "remote", "get-url", "--push", "origin").decode().strip().removesuffix(".git")
    )
    check(remote in {f"https://github.com/{REPO}", f"git@github.com:{REPO}"}, "请检查 origin 仓库")
    files = {p.name: p for p in paths}
    ids = []
    for raw in proof["manifests"]:
        for name, item in sig.validate(raw)["files"].items():
            with files[name].open("rb") as f:
                check(
                    command("git", "lfs", "clean", "--", name, stdin=f) == pointer(item), "LFS 摘要不符"
                )
            ids.append(item["sha256"])
    subprocess.run(["git", "lfs", "push", "--object-id", "origin", *ids], cwd=ROOT, check=True)
    request = {"event_type": "stockradar-attach", "client_payload": proof}
    command("gh", "api", f"repos/{REPO}/dispatches", "--input", "-", input=json.dumps(request).encode())
    print("已提交附件核验请求，请等待 Actions 完成后再次核对草稿。")


def missing(paths, release, tag, *, allow_published=False):
    check(release["tag_name"] == tag and not release["prerelease"], "发布标签或渠道错误")
    check(release["draft"] or allow_published, "只允许向草稿上传")
    expected = {p.name: p for p in paths}
    for asset in release["assets"]:
        name = asset["name"]
        check(name in expected, f"意外或重复的发布附件 {name}")
        path = expected.pop(name)
        check(
            asset["state"] == "uploaded"
            and asset["size"] == path.stat().st_size
            and asset["digest"] == "sha256:" + sig.digest(path),
            f"GitHub 附件与本地不一致 {name}",
        )
    return list(expected.values())


def run(mode, proof, paths):
    tag = "v" + proof["version"]
    if mode == "local":
        for path in paths:
            print(sig.digest(path), path.name)
        return
    url = json.loads(command("gh", "release", "view", tag, "--repo", REPO, "--json", "apiUrl"))["apiUrl"]
    rid = url.rsplit("/", 1)[-1]
    check(
        rid.isdecimal() and url == f"https://api.github.com/repos/{REPO}/releases/{rid}", "草稿地址异常"
    )

    def outstanding():
        release = json.loads(command("gh", "api", f"repos/{REPO}/releases/{rid}"))
        return missing(paths, release, tag, allow_published=mode == "verify")

    todo = outstanding()
    if todo and mode == "relay":
        return relay(proof, paths)
    if todo and mode in {"attach", "receive"}:
        subprocess.run(["gh", "release", "upload", tag, "--repo", REPO, *todo], check=True)
        todo = outstanding()
    check(not todo, f"缺少 {len(todo)} 个附件")
    print(f"GitHub {REPO} {tag} 全部 {len(paths)} 个附件名称、长度、SHA-256 一致。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["local", "attach", "relay", "receive", "verify"])
    parser.add_argument("version", nargs="?")
    parser.add_argument("linux", nargs="?", type=Path)
    parser.add_argument("windows", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "receive":
        check(os.environ.get("GITHUB_REPOSITORY") == REPO, "仅用于官方仓库的发布工作流")
        proof = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["client_payload"]
        roots = None
    else:
        if not (args.version and args.linux and args.windows):
            parser.error("需要版本号、Linux 与 Windows 两个已签名目录")
        roots = (args.linux, args.windows)
        proof = proofs(args.version, *roots)
    with tempfile.TemporaryDirectory(prefix="stockradar-publish-") as tmp:
        run(args.mode, proof, assets(proof, Path(tmp), roots))


if __name__ == "__main__":
    main()

#!/usr/bin/env bash
set -euo pipefail
umask 022
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$here/.."
# One explicit list for source auditing, packaging and signature checks.
sources=(
    .gitattributes .gitignore AGENTS.md README.md CHANGELOG.md CONTRIBUTING.md SECURITY.md PRIVACY.md
    .github/workflows/{ci,release,windows}.yml .github/PULL_REQUEST_TEMPLATE.md
    .github/ISSUE_TEMPLATE/{config,bug,feature}.yml
    pyproject.toml requirements.txt main.py radar/*.py tests/*.py ui/*.{html,js,css,svg}
    docs/*.md docs/images/{overview,chart,screener,picker,week,curve,ideas,practice,assistant,tools,review,scorecard}.png
    docs/images/plan60-{Workbench-Market,Workbench-Settings,Workbench-Floating,Workbench-Explain,Design-Tools,Design-Strategy,Design-Privacy}.png
    packaging/{build-linux.sh,ci-linux.sh,release.py,publish.py,check_tree.py,StockRadar-release.pem}
    packaging/windows/{build.py,distribute.py,launch.py,runtime.py,wincheck.py,launcher.c,setup.nsi}
    packaging/windows/{StockRadar.manifest,StockRadar.rc,lock.json,NOTICE.txt,README.txt,system.txt}
    packaging/{StockRadar.spec,requirements-build.txt,requirements-test.txt,dependencies.txt,stockradar.desktop,print-guide.py}
    packaging/{install-deb.py,com.github.agtaguero.stockradar.policy}
    packaging/{README,LINUX,THIRD-PARTY}.md packaging/licenses/{Chromium,ICU-73.2,SQLCipher}.txt
)
if [[ ${1:-} == --files ]]; then printf "%s\0" "${sources[@]}"; exit 0; fi
python=$("${PYTHON:-python3}" -c 'import sys; print(sys.executable)')
version=$("$python" -B -c 'from radar.safety41 import VERSION; from radar.signature45 import filenames; filenames(VERSION); print(VERSION)')
grep -Fq "v$version</span>" ui/app.js || { echo '界面与发行版本不一致' >&2; exit 1; }
if [[ ${1:-} == --version ]]; then printf "%s\n" "$version"; exit 0; fi
out=${1:-"$PWD/../releases/$version"}
archive="StockRadar-$version-linux-x86_64.tar.gz"
debian="stockradar_${version}_amd64.deb"
source_archive="StockRadar-$version-source.tar.gz"
outputs=("$archive" "$debian" "$source_archive" SHA256SUMS)
for file in "${outputs[@]}"; do
    if [[ -e "$out/$file" || -L "$out/$file" ]]; then
        echo "保留已有文件 $out/$file，请指定新的输出目录。" >&2
        exit 1
    fi
done
for file in main.py ui/index.html ui/icon.svg ui/app.js README.md tests/verify_release.py; do
    [[ -s "$file" ]] || { echo "缺少 $file" >&2; exit 1; }
done
[[ $(uname -sm) == "Linux x86_64" ]] || { echo '请使用 x86-64 Linux 构建。' >&2; exit 1; }
command -v dpkg-deb >/dev/null
stage=$(mktemp -d "$(realpath "${TMPDIR:-/tmp}")/stockradar.XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT
export PYINSTALLER_CONFIG_DIR="$stage/cache" PYTHONDONTWRITEBYTECODE=1
app="$stage/dist/StockRadar"
internal="$app/_internal"

# Freeze the exact source distributed to the user. Never recursively copy the
# checkout, which may contain local settings, databases, caches or old builds.
src="$stage/source/StockRadar"
for file in "${sources[@]}"; do
    [[ -f "$file" && ! -L "$file" && ! -L "${file%/*}" ]] || { echo "无效源码 $file" >&2; exit 1; }
    install -Dm644 "$file" "$src/$file"
done
here="$src/packaging"
chmod 755 "$here/build-linux.sh" "$here/ci-linux.sh"
tar --owner=0 --group=0 --numeric-owner -C "$stage/source" -cf - StockRadar | gzip -n -6 > "$stage/$source_archive"

(
cd "$src"
"$python" - "$stage/licenses" "$version" <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import platform, shutil, sys, sysconfig

if sys.version_info[:2] != (3, 12):
    raise SystemExit("请使用 Python 3.12。")
licenses = Path(sys.argv[1])
shutil.copytree("packaging/licenses", licenses)
versions = ["StockRadar " + sys.argv[2], "CPython " + platform.python_version()]
requirements = Path("requirements.txt").read_text() + "\n" + Path("packaging/requirements-build.txt").read_text()
for line in requirements.splitlines():
    if "==" not in line:
        continue
    name, expected = line.strip().split("==")
    pkg = distribution(name)
    if pkg.version != expected:
        raise SystemExit(f"请先安装 {name}=={expected}")
    versions.append(f"{name} {pkg.version}")
    if name in {"pypinyin", "pyinstaller", "pyinstaller-hooks-contrib","openpyxl","et-xmlfile","xlrd","defusedxml",
                "cryptography","cffi","pycparser","sqlcipher3-binary"}:
        notices = [p for p in pkg.files if p.name in {"LICENSE", "LICENSE.txt", "COPYING.txt","LICENCE.rst","LICENCE.python",
                   "LICENSE.APACHE","LICENSE.BSD"}]
        if not notices:
            raise SystemExit("缺少组件授权说明 "+name)
        (licenses / (name + ".txt")).write_bytes(b"\n\n".join(pkg.locate_file(p).read_bytes() for p in notices))
for name in ["GPL-2", "GPL-3", "LGPL-3", "LGPL-2.1", "Apache-2.0"]:
    shutil.copyfile(Path("/usr/share/common-licenses") / name, licenses / (name + ".txt"))
psf = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
if not psf.is_file():
    psf = Path("/usr/share/doc/python3.12/copyright")
shutil.copyfile(psf, licenses / "Python.txt")
(licenses / "VERSIONS.txt").write_text("\n".join(versions) + "\n")
PY

"$python" -m PyInstaller --log-level WARN --workpath "$stage/build" --distpath "$stage/dist" "$here/StockRadar.spec"
"$python" -B -m radar.initials50 "$internal/pypinyin"
)
mv "$stage/licenses" "$app/"
cp "$here/"{THIRD-PARTY.md,LINUX.md,dependencies.txt} "$app/"
cp -R "$src/"{README,CHANGELOG,CONTRIBUTING,SECURITY,PRIVACY}.md "$src/docs" "$app/"
install -d "$app/packaging"
cp "$here/"{README.md,LINUX.md,THIRD-PARTY.md,StockRadar-release.pem} "$app/packaging/"
chmod -R a+rX "$app"
qt="$internal/PySide6/Qt"
# Chromium otherwise tries to create this directory on first launch under /opt.
install -d "$qt/resources/locales"
[[ -x "$app/StockRadar" && -x "$qt/libexec/QtWebEngineProcess" ]]
for file in "$internal"/ui/{index.html,icon.svg} "$internal"/pypinyin/{phrases,pinyin}_dict.json "$internal/pypinyin/stockradar-initials.json" \
    "$qt"/resources/{icudtl.dat,qtwebengine_resources.pak} "$qt"/translations/qtwebengine_locales/zh-CN.pak; do
    [[ -s "$file" ]] || { echo "打包缺少 $file" >&2; exit 1; }
done
[[ -z "$(find "$app" -xtype l -print)" ]] || { echo '应用中存在失效的符号链接。' >&2; exit 1; }
for bin in "$qt/libexec/QtWebEngineProcess" "$qt/plugins/platforms/libqxcb.so" \
        "$qt/plugins/platforminputcontexts/libibusplatforminputcontextplugin.so"; do
    [[ -f "$bin" ]] || { echo "打包缺少 $bin" >&2; exit 1; }
    LC_ALL=C LD_LIBRARY_PATH="$internal" ldd "$bin" > "$stage/ldd"
    if grep 'not found' "$stage/ldd"; then exit 1; fi
done

# Exercise TLS in the frozen program. A source-only check can miss runtime data.
"$app/StockRadar" --check-https
"$app/StockRadar" --check-initials
"$app/StockRadar" --check-guide
"$app/StockRadar" --check-security

tar --owner=0 --group=0 --numeric-owner -C "$stage/dist" -cf - StockRadar | gzip -6 > "$stage/$archive"
deb="$stage/pkg"
install -d "$deb/DEBIAN" "$deb/opt" "$deb/usr/bin"
install -Dm644 "$here/stockradar.desktop" "$deb/usr/share/applications/stockradar.desktop"
install -Dm644 "$src/ui/icon.svg" "$deb/usr/share/icons/hicolor/scalable/apps/stockradar.svg"
install -Dm644 "$here/THIRD-PARTY.md" "$deb/usr/share/doc/stockradar/copyright"
install -Dm755 "$here/install-deb.py" "$deb/usr/libexec/stockradar/install-update"
install -Dm644 "$src/radar/signature45.py" "$deb/usr/libexec/stockradar/signature45.py"
policy=com.github.agtaguero.stockradar.policy
install -Dm644 "$here/$policy" "$deb/usr/share/polkit-1/actions/$policy"
ln -s /opt/stockradar/StockRadar "$deb/usr/bin/stockradar"
mv "$app" "$deb/opt/stockradar"
cat > "$deb/DEBIAN/control" <<EOF
Package: stockradar
Version: $version
Section: office
Priority: optional
Architecture: amd64
Maintainer: StockRadar <agtaguero@users.noreply.github.com>
Homepage: https://github.com/agtaguero/StockRadar
Bugs: https://github.com/agtaguero/StockRadar/issues
Installed-Size: $(du -sk "$deb" | cut -f1)
Depends: $(paste -sd ' ' "$here/dependencies.txt"), apt, python3 (>= 3.10), python3-cryptography, pkexec | policykit-1
Recommends: fonts-noto-cjk
Suggests: libgtk-3-0t64 | libgtk-3-0, libcups2t64 | libcups2
Description: StockRadar desktop stock monitor
 Local watchlists, stock charts and monitoring rules.
EOF
# xz is supported by pre-zstd APT/dpkg. Older dpkg-deb lacks --threads-max.
DPKG_DEB_THREADS_MAX=2 dpkg-deb --build --root-owner-group -Zxz -z2 "$deb" "$stage/$debian"
(cd "$stage" && sha256sum "$archive" "$debian" "$source_archive" > SHA256SUMS)
mkdir -p "$out"
for file in "${outputs[@]}"; do
    mv -n -- "$stage/$file" "$out/"
    [[ ! -e "$stage/$file" ]] || { echo "输出文件已存在 $out/$file" >&2; exit 1; }
done
(cd "$out" && sha256sum -c SHA256SUMS)

"""Optional print companion for a release. Not imported or required by the desktop app."""

import argparse
import io
import os
import re
import struct
import subprocess
import sys
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as pdf
from fontTools import subset
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radar.manual41 import guide

ROOT = Path(__file__).resolve().parents[1]

W, H = 595, 842
M = 40
SPAN = W - 2 * M
BLUE = (0.08, 0.34, 0.79)
DARK = (0.05, 0.12, 0.22)
INK = (0.12, 0.20, 0.31)
SOFT = (0.31, 0.39, 0.50)
FAINT = (0.84, 0.88, 0.94)
TINT = (0.93, 0.96, 1.0)
NAMES = ("NSC", "NSCB")
BIND = "观潮 StockRadar"
VERSION = "4.6.1"
BOOK = "观潮 StockRadar 用户手册"
TOC = "手册目录"
END_MARKS = "、。，；：！？）」】》”’％.,!%?"
CHAPTERS = guide()["chapters"]


def load_face(path):
    font = TTFont(path, fontNumber=2)
    if " SC" not in font["name"].getDebugName(1):
        raise ValueError("请使用 Noto Sans CJK 字体集的简体中文字体")
    glyphs = (
        (ROOT / "docs/USER-GUIDE.md").read_text()
        + Path(__file__).read_text()
        + "".join(chr(i) for i in range(32, 127))
    )
    options = subset.Options()
    # Preserve CID-to-glyph mappings for PDF readers that do not remap a CFF subset.
    options.retain_gids = True
    options.name_IDs = ["*"]
    pipeline = subset.Subsetter(options=options)
    pipeline.populate(text=glyphs)
    pipeline.subset(font)
    data = io.BytesIO()
    font.save(data)
    return pdf.Font(fontbuffer=data.getvalue())


class Book:
    def __init__(self, folder, fonts, platform="Linux"):
        self.folder = folder
        self.platform = platform
        self.faces = [load_face(fonts / f"NotoSansCJK-{weight}.ttc") for weight in ("Regular", "Bold")]
        self.document = pdf.open()
        self.document.set_metadata(
            dict(title=BOOK + " " + VERSION, author=BIND, subject=platform + " 桌面版操作指南")
        )
        self.urls = []
        self.toc = [[1, "封面", 1], [1, TOC, 2]]
        self.pictures = {}
        for _ in range(len(CHAPTERS) + 2):
            self.document.new_page(width=W, height=H)
        # Preserve the application mark's vector gradient in the print document.
        with TemporaryDirectory() as profile:
            raw = subprocess.check_output(
                ["inkscape", "--export-type=pdf", "--export-filename=-", ROOT / "ui/icon.svg"],
                env=dict(
                    os.environ,
                    HOME=profile,
                    XDG_CONFIG_HOME=profile,
                    XDG_CACHE_HOME=profile,
                    INKSCAPE_PROFILE_DIR=profile,
                ),
            )
        self.icon = pdf.open("pdf", raw)

    def begin(self, n):
        self.p = self.document[n]
        for key, face in zip(NAMES, self.faces):
            self.p.insert_font(fontname=key, fontbuffer=face.buffer)

    def width(self, text, size, bold=False):
        return self.faces[bold].text_length(text, fontsize=size)

    def text(self, x, y, s, size=11, ink=INK, bold=False, right=False):
        w = self.width(s, size, bold)
        x = x - w if right else x
        if x < 0 or x + w > W or y > H or y < size:
            raise ValueError((self.p.number + 1, s, x, y, w))
        self.p.insert_text((x, y), s, fontname=NAMES[bold], fontsize=size, color=ink)

    def link(self, x, y, w, h, page):
        self.urls.append((self.p.number, pdf.Rect(x, y, x + w, y + h), page))

    def box(self, x, y, w, h, color):
        self.p.draw_rect((x, y, x + w, y + h), color=None, fill=color)

    def screen(self, number, y, w):
        name = self.folder / f"guide-{number:02}.png"
        with name.open("rb") as stream:
            header = stream.read(24)
        if not header.startswith(b"\x89PNG\r\n\x1a\n") or struct.unpack(">II", header[16:24]) != (
            1024,
            720,
        ):
            raise ValueError("请使用 1024 x 720 PNG 截图")
        h = w * 720 / 1024
        rect = pdf.Rect((W - w) / 2, y, (W + w) / 2, y + h)
        self.pictures[number] = self.p.insert_image(
            rect, filename=str(name), xref=self.pictures.get(number, 0)
        )
        return h

    def furniture(self, where):
        self.p.show_pdf_page(pdf.Rect(M, 23, M + 18, 41), self.icon, 0)
        self.text(M + 26, 36, BIND, 10, DARK, True)
        self.text(W - M, 36, where, 9, SOFT, right=True)
        self.box(M, 53, SPAN, 0.8, FAINT)
        self.box(M, 798, SPAN, 0.8, FAINT)
        self.text(M, 818, "观潮  /  " + self.platform + " 桌面版 " + VERSION, 9, SOFT)
        if self.p.number > 1:
            self.text(276, 818, "返回目录", 9.5, BLUE, True)
            self.link(261, 803, 65, 25, 1)
            for dx, caption, dest in (
                (206, "上一章", self.p.number - 1),
                (354, "下一章", self.p.number + 1),
            ):
                if 2 <= dest < len(self.document):
                    self.text(dx, 818, caption, 9.5, BLUE)
                    self.link(dx - 7, 803, 52, 25, dest)
        self.text(W - M, 818, f"{self.p.number + 1:02}   /   {len(CHAPTERS) + 2}", 9, SOFT, right=True)

    def cover(self):
        self.begin(0)
        self.box(0, 0, W, 404, TINT)
        self.p.show_pdf_page(pdf.Rect(M, 45, M + 41, 86), self.icon, 0)
        self.text(M + 53, 72, BIND, 19, DARK, True)
        self.text(W - M, 70, self.platform + "   /   " + VERSION, 12, BLUE, True, right=True)
        self.text(M, 155, "用户手册", 39, DARK, True)
        self.text(M, 189, "沪深 A 股短线与波段研究", 17, BLUE)
        self.screen(1, 225, SPAN)
        self.text(M, 637, "第一次使用", 16, DARK, True)
        for i, (caption, target) in enumerate(
            [
                ("用模拟行情熟悉选股、账本与复盘", 1),
                ("切换联网行情，核对上次收盘时间", 3),
                ("备份、设置密码与跨电脑迁移", 42),
            ]
        ):
            y = 666 + i * 28
            self.text(M, y, f"0{i + 1}", 11, BLUE, True)
            self.text(M + 29, y, caption, 11.5)
            self.text(W - M, y, "第 " + str(target + 2) + " 页", 10, BLUE, right=True)
            self.link(M, y - 15, SPAN, 24, target + 1)
        self.box(M, 747, SPAN, 0.8, FAINT)
        self.text(M, 770, "本册界面使用演示或隔离测试资料。软件不连接券商下单。", 9.7, SOFT)
        self.text(M, 799, "打开全部章节目录", 11, BLUE, True)
        self.link(M, 781, 170, 30, 1)

    def contents(self):
        self.begin(1)
        self.furniture(TOC)
        self.text(M, 95, TOC, 25, DARK, True)
        self.text(W - M, 94, "点击章节跳转  /  每页底部可返回", 10, SOFT, right=True)
        groups = [
            (name, list(rows))
            for name, rows in groupby(enumerate(CHAPTERS, 1), lambda pair: pair[1]["group"])
        ]
        for col, part in enumerate((groups[:4], groups[4:])):
            left = M + col * 269
            y = 125
            for group, rows in part:
                self.box(left, y, 3, 14, BLUE)
                self.text(left + 10, y + 12, group, 12, BLUE, True)
                y += 33
                for index, c in rows:
                    title = c["title"]
                    size = min(10.3, 212 / self.width(title, 1))
                    self.text(left, y, title, size)
                    self.text(left + 242, y, f"{index + 2:02}", 9, SOFT, right=True)
                    self.link(left, y - 13, 246, 19, index + 1)
                    y += 18.8
                y += 8
            if y > 808:
                raise ValueError("目录超出页面")
        self.box(309, 692, 246, 83, TINT)
        self.text(322, 715, "在软件中查找", 11, DARK, True)
        self.text(322, 738, "F1    查看当前页说明", 10, INK)
        self.text(322, 757, "Ctrl + K    按名称或关键词找功能", 10, INK)

    @lru_cache(maxsize=8192)
    def advance(self, c):
        return self.width(c, 1)

    def wrap(self, text, size, width):
        lines = []
        current = ""
        for token in re.findall(r"[a-zA-Z0-9_.%/+~-]+|.", text):
            if not current and token == " ":
                continue
            candidate = current + token
            if sum(map(self.advance, candidate)) * size <= width:
                current = candidate
                continue
            if token in END_MARKS and len(current) > 1:
                lines.append(current[:-1].rstrip())
                current = current[-1] + token
            elif current and current[-1] in "「“（《":
                lines.append(current[:-1].rstrip())
                current = current[-1] + token
            else:
                lines.append(current.rstrip())
                current = token.lstrip()
        if current:
            lines.append(current.rstrip())
        return lines

    def prose(self, c, size, paint=False):
        y = 137
        for item in c["lines"]:
            code = item.startswith("    ")
            quote = item.startswith("> ")
            m = re.match(r"^(\d+)\. ", item)
            indent = bool(m) or item.startswith("- ")
            if code:
                if paint:
                    self.box(M, y, SPAN, 15, TINT)
                    self.text(M + 11, y + 11, item.strip(), 8.7)
                y += 15
                continue
            w = SPAN - (32 if quote else 24 if indent else 0)
            prose = item[m.end() :] if m else item[2:] if quote or indent else item
            lines = self.wrap(prose, size, w)
            step = size * 1.55
            if quote:
                if paint:
                    self.box(M, y, SPAN, len(lines) * step + 13, TINT)
                    self.box(M, y, 2, len(lines) * step + 13, BLUE)
                y += 6
            if indent and paint:
                self.text(M + 2, y + size, m[1] if m else "•", size, BLUE, True)
            for row in lines:
                if paint:
                    self.text(
                        M + (16 if quote else 24 if indent else 0),
                        y + size,
                        row,
                        size,
                        DARK if quote else INK,
                    )
                y += step
            y += 6 + (7 if quote else 0)
        return y

    def topic(self, i, c):
        self.begin(i + 1)
        self.furniture(c["group"])
        if i == 1 or c["group"] != CHAPTERS[i - 2]["group"]:
            self.toc.append([1, c["group"], i + 2])
        self.toc.append([2, c["title"], i + 2])
        self.text(M, 89, f"{i:02}", 18, BLUE, True)
        self.text(M + 39, 89, c["title"], 20, DARK, True)
        route = "入口    " + "   /   ".join(c["pages"])
        self.text(M, 115, route, min(9.8, SPAN / self.width(route, 1)), SOFT)
        size = 13
        while self.prose(c, size) > 489 and size > 10:
            size -= 0.2
        y = self.prose(c, size, True) + 12
        w = min(SPAN, (774 - y) * 1024 / 720)
        if w < 310 or size < 9.8:
            raise ValueError((i, size, w))
        top = y + max(0, 774 - w * 720 / 1024 - y) * 0.32
        bottom = top + self.screen(i, top, w)
        self.text((W - w) / 2, bottom + 14, "界面示例  /  " + c["title"], 8.5, SOFT)
        self.text((W + w) / 2, bottom + 14, "演示与隔离测试资料", 8.5, SOFT, right=True)
        if bottom < 724:
            scores = [
                (len(set(c["pages"]).intersection(t["pages"])), j)
                for j, t in enumerate(CHAPTERS, 1)
                if j != i
            ]
            score, target = max(scores, key=lambda s: (s[0], -abs(s[1] - i)))
            if score:
                self.box(M, 745, SPAN, 36, TINT)
                self.text(M + 12, 767, "相关章节    " + CHAPTERS[target - 1]["title"], 10.2, BLUE, True)
                self.text(W - M - 12, 767, "第 " + str(target + 2) + " 页", 10, BLUE, right=True)
                self.link(M, 745, SPAN, 36, target + 1)

    def save(self, out):
        self.cover()
        self.contents()
        for i, c in enumerate(CHAPTERS, 1):
            self.topic(i, c)
        for source, area, target in self.urls:
            self.document[source].insert_link(
                dict(kind=pdf.LINK_GOTO, **{"from": area}, page=target, to=pdf.Point(0, 0))
            )
        self.document.set_toc(self.toc)
        self.document.save(out, garbage=4, deflate=True)
        self.document.close()
        self.verify(out)
        print(
            out, len(CHAPTERS) + 2, "pages", len(self.urls), "links", len(self.toc), "bookmarks verified"
        )

    def verify(self, out):
        def compact(line):
            return re.sub(r"\s+", "", line)

        with pdf.open(out) as doc:
            if len(doc) != len(CHAPTERS) + 2 or doc.get_toc() != self.toc:
                raise ValueError("书签或页数不一致")
            illustrations = {}
            for page in doc:
                links = page.get_links()
                expected = sorted(dest for n, _, dest in self.urls if n == page.number)
                if sorted(link.get("page", -1) for link in links) != expected or any(
                    link["kind"] != pdf.LINK_GOTO or link["from"] not in page.rect for link in links
                ):
                    raise ValueError(("页面跳转异常", page.number + 1))
                if page.number == 1 and expected != list(range(2, len(doc))):
                    raise ValueError("目录跳转缺项")
                if page.number < 2:
                    continue
                chapter = CHAPTERS[page.number - 2]
                body = compact(page.get_text())
                for item in [chapter["title"], *chapter["pages"], *chapter["lines"]]:
                    if compact(re.sub(r"^(?:\d+\. |- |> )", "", item)) not in body:
                        raise ValueError(("正文或字体缺失", page.number + 1, item))
                images = [img for img in page.get_image_info(hashes=True) if img["bbox"][1] > 55]
                if len(images) != 1 or (images[0]["width"], images[0]["height"]) != (1024, 720):
                    raise ValueError(("插图缺失", page.number + 1))
                pixels = pdf.Pixmap(self.folder / f"guide-{page.number - 1:02}.png")
                if (pdf.Pixmap(pixels, 0) if pixels.alpha else pixels).digest != images[0]["digest"]:
                    raise ValueError(("插图与原图不符", page.number + 1))
                digest = images[0]["digest"]
                if digest in illustrations:
                    raise ValueError(("章节插图重复，请检查页面加载", illustrations[digest], page.number + 1))
                illustrations[digest] = page.number + 1
                rect = pdf.Rect(images[0]["bbox"])
                if rect not in page.rect or any(
                    rect.intersects(pdf.Rect(*block[:4]))
                    for block in page.get_text("blocks")
                    if block[6] == 0
                ):
                    raise ValueError(("图文重叠", page.number + 1))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pictures", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--fonts", type=Path, default=Path("/usr/share/fonts/opentype/noto"))
    p.add_argument("--platform", choices=("Linux", "Windows"), default="Linux")
    args = p.parse_args()
    if args.output.exists():
        raise SystemExit("请选择新的输出文件")
    Book(args.pictures, args.fonts, args.platform).save(args.output)

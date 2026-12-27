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
from radar.app.manual import guide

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
VERSION = "7.0.0"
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
        self.parts = {}
        self.start = {}
        self.count = 2
        for i, chapter in enumerate(CHAPTERS, 1):
            self.start[i] = self.count
            self.parts[i] = self.paginate(chapter)
            self.count += len(self.parts[i][1])
        for _ in range(self.count):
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
                (206, "上一页", self.p.number - 1),
                (354, "下一页", self.p.number + 1),
            ):
                if 2 <= dest < len(self.document):
                    self.text(dx, 818, caption, 9.5, BLUE)
                    self.link(dx - 7, 803, 52, 25, dest)
        self.text(W - M, 818, f"{self.p.number + 1:02}   /   {self.count}", 9, SOFT, right=True)

    def cover(self):
        self.begin(0)
        self.box(0, 0, W, 404, TINT)
        self.p.show_pdf_page(pdf.Rect(M, 45, M + 41, 86), self.icon, 0)
        self.text(M + 53, 72, BIND, 19, DARK, True)
        self.text(W - M, 70, self.platform + "   /   " + VERSION, 12, BLUE, True, right=True)
        self.text(M, 155, "用户手册", 39, DARK, True)
        self.text(M, 189, "沪深行情、每日复盘、自主研究与 AI 模拟操盘", 17, BLUE)
        self.screen(1, 225, SPAN)
        self.text(M, 625, "从这里开始", 16, DARK, True)
        numbers = {c["title"]: i for i, c in enumerate(CHAPTERS, 1)}
        for i, (caption, target) in enumerate(
            [
                ("第一次打开，切换联网行情", numbers["第一次打开"]),
                ("设置自动复盘，查看每日推荐", numbers["收盘复盘与自动更新"]),
                ("连接 ChatGPT 订阅，试用自主研究", numbers["连接 ChatGPT 订阅"]),
                ("让云端模型管理 10 万元虚拟资金", numbers["云端 AI 操盘与五日报告"]),
                ("用历史行情练习交易", numbers["模拟交易与盲盘训练"]),
            ]
        ):
            y = 646 + i * 21.5
            self.text(M, y, f"0{i + 1}", 11, BLUE, True)
            self.text(M + 29, y, caption, 11.5)
            self.text(W - M, y, "第 " + str(self.start[target] + 1) + " 页", 10, BLUE, right=True)
            self.link(M, y - 15, SPAN, 21, self.start[target])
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
        group_header = 26

        def height(column):
            return sum(group_header + 4 + 15 * len(rows) for _, rows in column)

        cut = min(range(1, len(groups)), key=lambda i: max(height(groups[:i]), height(groups[i:])))
        for col, part in enumerate((groups[:cut], groups[cut:])):
            left = M + col * 269
            y = 113
            # Keep related chapters together, with enough space above the footer.
            available = 800 - y - (group_header + 4) * len(part)
            leading = min(16, available / sum(len(rows) for _, rows in part))
            if leading < 13.5:
                raise ValueError("目录超出页面，请分页或重新分组")
            for group, rows in part:
                self.box(left, y, 3, 14, BLUE)
                self.text(left + 10, y + 12, group, 12, BLUE, True)
                y += group_header
                for index, c in rows:
                    title = c["title"]
                    size = min(10.3, 212 / self.width(title, 1))
                    self.text(left, y, title, size)
                    self.text(left + 242, y, f"{self.start[index] + 1:02}", 9, SOFT, right=True)
                    self.link(left, y - 11, 246, leading, self.start[index])
                    y += leading
                y += 4
            if y > 801:
                raise ValueError("目录超出页面")

    @lru_cache(maxsize=8192)
    def advance(self, c):
        return self.width(c, 1)

    def wrap(self, text, size, width):
        # Keep an opening quote with the following word, and an entire string
        # of closing marks with its preceding character (e.g. 「周报」。).
        runs = re.findall(r"[「“（《【]*(?:[a-zA-Z0-9_.%/+~-]+|.)[" + re.escape(END_MARKS) + r"]*", text)
        spans = [sum(map(self.advance, token)) * size for token in runs]
        starts, length = [], 0
        for i, (token, span) in enumerate(zip(runs, spans, strict=True)):
            if span > width:
                raise ValueError(("正文单词过宽", token))
            if length + span > width:
                length = 0
            if not length:
                if token.isspace():
                    continue
                starts.append(i)
            length += span
        # Avoid an isolated word at the end of a paragraph. Move the break, not
        # the text. Prefer a complete clause and keep both lines on this page.
        if len(starts) >= 2 and 0 < length < 6 * size:
            choices = []
            for cut in range(starts[-1] - 1, starts[-2], -1):
                length += spans[cut]
                if length > width / 2:
                    break
                if length < 6 * size or runs[cut].isspace():
                    continue
                clause = runs[cut - 1][-1] in "。，；！？：、"
                choices.append((not clause, abs(length - 11 * size), cut))
            if choices:
                starts[-1] = min(choices)[-1]
        return [
            "".join(runs[a:b]).strip() for a, b in zip(starts, starts[1:] + [len(runs)], strict=True)
        ]

    def prose(self, c, size, paint=False):
        y = 137
        for item in c["lines"]:
            code = item.startswith("    ")
            if item.startswith("   - "):
                item = item.lstrip()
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
                # Noto CJK maps U+2022 to the same CID as U+00B7. Subset just
                # the latter so copying a button name preserves its middle dot.
                self.text(M + 2, y + size, m[1] if m else "·", size, BLUE, True)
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

    def paginate(self, c):
        """Keep instructions intact. Reserve a legible illustration on the last page."""
        rows = c["lines"]
        choices = []
        for size in (12.5, 12, 11.5, 11, 10.75):
            heights = [self.prose(dict(lines=[r]), size) - 137 for r in rows]
            # Minimum page count, then balanced amounts of white space. A whole
            # instruction takes precedence over perfect column fill.
            ways = {len(rows): (0, 0, [])}
            for start in reversed(range(len(rows))):
                h = 0
                for end in range(start + 1, len(rows) + 1):
                    h += heights[end - 1]
                    last = end == len(rows)
                    room = 365 if last else 637
                    if h > room:
                        break
                    if end not in ways or not last and rows[end].startswith(("    ", "   - ")):
                        continue
                    n, cost, rest = ways[end]
                    alt = (n + 1, cost + (room - h) ** 2, [rows[start:end], *rest])
                    if start not in ways or alt[:2] < ways[start][:2]:
                        ways[start] = alt
            if 0 in ways:
                n, cost, parts = ways[0]
                choices.append((n, -size, cost, parts))
                if n == 1:
                    break
        if not choices:
            raise ValueError(("不能拆分的段落过长", c["title"]))
        _, negative, _, parts = min(choices)
        return -negative, parts

    def topic(self, i, c):
        index = self.start[i]
        if i == 1 or c["group"] != CHAPTERS[i - 2]["group"]:
            self.toc.append([1, c["group"], index + 1])
        self.toc.append([2, c["title"], index + 1])
        size, parts = self.parts[i]
        for part, rows in enumerate(parts):
            self.begin(index + part)
            suffix = f"    ·    本章第 {part + 1} 页，共 {len(parts)} 页" if len(parts) > 1 else ""
            self.furniture(c["group"] + suffix)
            self.text(M, 89, f"{i:02}", 18, BLUE, True)
            self.text(
                M + 39,
                89,
                c["title"],
                min(20, (SPAN - 40) / self.width(c["title"], 1, True)),
                DARK,
                True,
            )
            route = "入口    " + "   /   ".join(c["pages"])
            self.text(M, 115, route, min(9.8, SPAN / self.width(route, 1)), SOFT)
            y = self.prose(dict(lines=rows), size, True) + 12
            if part < len(parts) - 1 and y < 742:
                self.box(M, 750, SPAN, 31, TINT)
                self.text(M + 12, 770, "下一页继续    /    " + c["title"], 10, BLUE, True)
                self.text(W - M - 12, 770, "第 " + str(index + part + 2) + " 页", 10, BLUE, right=True)
                self.link(M, 750, SPAN, 31, index + part + 1)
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
                self.text(
                    W - M - 12, 767, "第 " + str(self.start[target] + 1) + " 页", 10, BLUE, right=True
                )
                self.link(M, 745, SPAN, 36, self.start[target])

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
        print(out, self.count, "pages", len(self.urls), "links", len(self.toc), "bookmarks verified")

    def verify(self, out):
        def compact(line):
            return re.sub(r"\s+", "", line)

        with pdf.open(out) as doc:
            if len(doc) != self.count or doc.get_toc() != self.toc:
                raise ValueError("书签或页数不一致")
            illustrations = {}
            chapter_pages = {
                self.start[i] + part: (i, part, items)
                for i, (_, parts) in self.parts.items()
                for part, items in enumerate(parts)
            }
            for page in doc:
                links = page.get_links()
                expected = sorted(dest for n, _, dest in self.urls if n == page.number)
                if sorted(link.get("page", -1) for link in links) != expected or any(
                    link["kind"] != pdf.LINK_GOTO or link["from"] not in page.rect for link in links
                ):
                    raise ValueError(("页面跳转异常", page.number + 1))
                if page.number == 1 and expected != list(self.start.values()):
                    raise ValueError("目录跳转缺项")
                if page.number < 2:
                    continue
                i, part, items = chapter_pages[page.number]
                chapter = CHAPTERS[i - 1]
                body = compact(page.get_text())
                for item in [chapter["title"], *chapter["pages"], *items]:
                    if compact(re.sub(r"^(?:\d+\. |- |> )", "", item.strip())) not in body:
                        raise ValueError(("正文或字体缺失", page.number + 1, item))
                images = [img for img in page.get_image_info(hashes=True) if img["bbox"][1] > 55]
                if part + 1 < len(self.parts[i][1]):
                    if images:
                        raise ValueError(("章节配图位置错误", page.number + 1))
                    continue
                if len(images) != 1 or (images[0]["width"], images[0]["height"]) != (1024, 720):
                    raise ValueError(("插图缺失", page.number + 1))
                pixels = pdf.Pixmap(self.folder / f"guide-{i:02}.png")
                if (pdf.Pixmap(pixels, 0) if pixels.alpha else pixels).digest != images[0]["digest"]:
                    raise ValueError(("插图与原图不符", page.number + 1))
                digest = images[0]["digest"]
                if digest in illustrations:
                    raise ValueError(
                        ("章节插图重复，请检查页面加载", illustrations[digest], page.number + 1)
                    )
                illustrations[digest] = page.number + 1
                rect = pdf.Rect(images[0]["bbox"])
                if rect not in page.rect or any(
                    rect.intersects(pdf.Rect(*block[:4]))
                    for block in page.get_text("blocks")
                    if block[6] == 0
                ):
                    raise ValueError(("图文重叠", page.number + 1))
            for i, (_, parts) in self.parts.items():
                if [r for rows in parts for r in rows] != CHAPTERS[i - 1]["lines"]:
                    raise ValueError(("分页遗漏", i))
            if len(illustrations) != len(CHAPTERS):
                raise ValueError("图文手册插图缺失")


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

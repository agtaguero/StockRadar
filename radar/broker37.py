"""Bounded, local broker-statement readers. No formula evaluation, macros or external links."""

import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from . import trading
from .symbols import STOCK

MAX_ROWS = 10000
MAX_COLS = 90
MAX_FILE = 12 * 1024**2
SIDES = dict(
    deposit="入金",
    withdraw="出金",
    buy="买入",
    sell="卖出",
    dividend="现金分红",
    bonus="送转入股",
    tax="补扣红利税",
    interest="利息",
    charge="其他扣费",
    opening="期初持仓",
)
HEADERS = {
    "date": "成交日期 发生日期 交易日期 交割日期 清算日期 业务日期 日期 资金发生日期 date",
    "time": "成交时间 发生时间 交易时间 时间 委托时间 业务时间 time",
    "code": "证券代码 股票代码 代码 证券代号 股东证券代码 code",
    "name": "证券名称 股票名称 名称 证券简称 股票简称 name",
    "side": "买卖标志 买卖方向 业务名称 操作 方向 买卖类别 交易类别 发生业务 业务类型 摘要 操作类型 成交方向 交易方向 交易类型 side",
    "qty": "成交数量 发生数量 证券数量 成交股数 成交股数股 数量 交易数量 股份余额变动 股数 qty",
    "price": "成交均价 成交价格 成交价 价格 交易价格 均价 成本价 price",
    "gross": "成交金额 成交额 成交总额 交易金额 gross",
    "amount": "发生金额 变动金额 资金发生数 资金发生额 发生额 收付金额 清算金额 金额 交收金额 资金变动 amount",
    "commission": "佣金 交易佣金 手续费 经手佣金 commission",
    "stamp": "印花税 印花税额 stamp",
    "transfer": "过户费 证券过户费 transfer",
    "other": "其他费 其他费用 其它费 other",
    "fee": "总费用 费用合计 总手续费 交易费用 杂费合计 税费合计 fee",
    "ref": "成交编号 成交序号 成交流水号 流水号 业务流水号 发生序号 交易流水号 交割编号 成交号码 ref",
    "strategy": "策略 策略名称 strategy",
}
ALIASES = {v: k for k, s in HEADERS.items() for v in s.split()}
BUSINESS = {
    "buy": "证券买入 股票买入 买入 买入成交 普通买入 担保品买入 证券买进 B BUY",
    "sell": "证券卖出 股票卖出 卖出 卖出成交 普通卖出 担保品卖出 S SELL",
    "deposit": "入金 资金转入 银行转证券 银行转入 银证转入 转入 存入 期初资金",
    "withdraw": "出金 资金转出 证券转银行 银行转出 银证转出 转出 取出",
    "dividend": "现金分红 红利入账 红利发放 股息入账 红利到账 派息 股息红利 股息入帐 红利入帐",
    "bonus": "送转入股 送股入账 红股入账 送股 转增 转增股本 送股入帐",
    "tax": "补扣红利税 股息红利差别税 红利税 股息红利税 差异化红利税 补扣税",
    "interest": "利息 利息入账 利息归本 结息",
    "charge": "其他扣费 费用扣款 扣费",
    "opening": "期初持仓 初始持仓 转入持仓",
}
DIRECTIONS = {s: k for k, words in BUSINESS.items() for s in words.split()}


def header(s):
    s = (
        re.sub(r"\s+|[（(](?:元|股|人民币|元/股|人民币元|股/份)[)）]", "", str(s))
        .lower()
        .strip("\ufeff")
    )
    return ALIASES.get(s)


def _xlsx(raw):
    import openpyxl

    if not openpyxl.DEFUSEDXML:
        raise ValueError("缺少安全的 XML 读取组件，请修复软件安装")
    with ZipFile(io.BytesIO(raw)) as z:
        files = z.infolist()
        if (
            len(files) > 512
            or sum(r.file_size for r in files) > 48 * 1024**2
            or any(r.flag_bits & 1 or "vbaproject" in r.filename.lower() for r in files)
        ):
            raise ValueError("Excel 压缩内容过大、加密或包含宏，请转存为 CSV")
    book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, keep_links=False, data_only=False)
    try:
        if len(book.worksheets) != 1:
            raise ValueError("请将要导入的单张工作表另存为新文件")
        sheet = book.worksheets[0]
        if (sheet.max_row or 0) > MAX_ROWS + 25 or (sheet.max_column or 0) > MAX_COLS:
            raise ValueError("Excel 范围超过限制，请仅保留交割单正文")
        for idx, row in enumerate(sheet.iter_rows(max_col=MAX_COLS + 1), 1):
            if any(c.data_type in ("f", "e") for c in row):
                raise ValueError(f"第 {idx} 行包含公式或错误，须复制并粘贴为数值")
            if row[-1].value is not None:
                raise ValueError("Excel 列数超限")
            yield [cell.value for cell in row[:-1]]
    finally:
        book.close()


def _xls(raw):
    import xlrd

    book = xlrd.open_workbook(file_contents=raw, on_demand=True)
    try:
        if book.nsheets != 1:
            raise ValueError("请仅保留一张工作表")
        sheet = book.sheet_by_index(0)
        if sheet.nrows > MAX_ROWS + 25 or sheet.ncols > MAX_COLS:
            raise ValueError("Excel 范围超过限制")
        for idx in range(sheet.nrows):
            yield [
                xlrd.xldate_as_datetime(cell.value, book.datemode)
                if cell.ctype == xlrd.XL_CELL_DATE
                else cell.value
                for cell in sheet.row(idx)
            ]
    finally:
        book.release_resources()


def _text(raw):
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("gb18030")
    if "\x00" in s:
        raise ValueError("请使用 UTF-8 或 GB18030 编码的 CSV")
    sep = max(
        (",", "\t", ";"),
        key=lambda sep: max((line.count(sep) for line in s.splitlines()[:25]), default=0),
    )
    yield from csv.reader(io.StringIO(s), delimiter=sep, strict=True)


def file_rows(path):
    p = Path(path)
    kind = p.suffix.lower()
    if (
        kind not in (".csv", ".txt", ".xlsx", ".xls")
        or p.is_symlink()
        or not p.is_file()
        or p.stat().st_size > MAX_FILE
    ):
        raise ValueError("请选择小于 12 MiB 的本地 CSV、XLS 或 XLSX 文件")
    try:
        with p.open("rb") as f:
            raw = f.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError("文件超过 12 MiB")
        reader = {".xls": _xls, ".xlsx": _xlsx}.get(kind, _text)
        data = []
        for idx, row in enumerate(reader(raw), 1):
            if (
                idx > MAX_ROWS + 25
                or len(row) > MAX_COLS
                or any(len(str(value)) > 1024 for value in row)
            ):
                raise ValueError(f"第 {idx} 行超限，单次最多一万条、90 列")
            data.append(row)
        return mapped(data)
    except (UnicodeError, BadZipFile, csv.Error):
        raise ValueError("文件无法读取，请检查编码和工作簿格式") from None
    except ValueError:
        raise
    except Exception:
        raise ValueError("工作簿损坏、加密或含不支持的内容，请另存 CSV 后导入") from None


def mapped(rows):
    for start, row in enumerate(rows[:25]):
        labels = [header(c) for c in row]
        if {"date", "side"} <= set(labels):
            duplicates = [k for k, n in Counter(labels).items() if k and n > 1]
            if duplicates:
                raise ValueError(
                    "多个列名对应同一字段，请只保留一列："
                    + ", ".join(HEADERS[k].split()[0] for k in duplicates)
                )
            mapping = {k: str(row[i]).strip() for i, k in enumerate(labels) if k}
            items = [
                (i, {k: c for k, c in zip(labels, row) if k})
                for i, row in enumerate(rows[start + 1 :], start + 2)
                if any(text(v) for v in row)
            ]
            if not items or len(items) > MAX_ROWS:
                raise ValueError("请提供 1 至 10000 条交割记录")
            return mapping, items
    raise ValueError("未识别到成交日期和业务类型，请参考样例列名")


def text(v):
    if v is None:
        return ""
    if type(v) is float and v.is_integer():
        return str(int(v))
    return str(v).strip().lstrip("'").strip()


def dec(raw, title, *, abs_ok=True):
    try:
        s = text(raw).replace(",", "").replace("￥", "")
        if not re.fullmatch(r"[+-]?\d{1,16}(?:\.\d{1,8})?", s):
            raise ValueError
        v = Decimal(s)
        if abs_ok:
            v = abs(v)
        if v < 0 or v > 10**13:
            raise ValueError
        return v
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError(title + " 无效或超出范围") from None


def fen(v):
    return int((v * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def when(x):
    raw = x.get("date")
    tm = x.get("time")
    if isinstance(raw, datetime):
        if not text(tm) and raw.time() != time(0):
            tm = raw.time()
        day = raw.date()
    elif isinstance(raw, date):
        day = raw
    else:
        try:
            s = text(raw).replace("/", "-").replace(".", "-")
            day = datetime.strptime(s, "%Y-%m-%d" if "-" in s else "%Y%m%d").date()
        except ValueError:
            raise ValueError("请检查成交日期") from None
    if isinstance(tm, datetime):
        tm = tm.time()
    if isinstance(tm, time):
        tm = tm.strftime("%H:%M:%S")
    ts = text(tm)
    if not ts:
        return day, "00:00:00", False
    # Spreadsheets lose the initial zero. 930 and 0930 mean 09:30, 93000 means 09:30:00.
    if ts.isdigit():
        if len(ts) in (3, 4):
            ts = ts.zfill(4) + "00"
        elif len(ts) in (5, 6):
            ts = ts.zfill(6)
        elif ts == "0":
            ts = "000000"
        else:
            raise ValueError("请按 HH:MM 或 HH:MM:SS 核对成交时间")
    if re.fullmatch(r"\d{6}", ts):
        ts = ts[:2] + ":" + ts[2:4] + ":" + ts[4:]
    if re.fullmatch(r"\d{1,2}:\d\d", ts):
        ts += ":00"
    try:
        ts = datetime.strptime(ts, "%H:%M:%S").strftime("%H:%M:%S")
    except ValueError:
        raise ValueError("请检查成交时间") from None
    return day, ts, True


def normalize(x, t):
    day, tm, hasTime = when(x)
    if not date(1990, 12, 19) <= day <= t.date() or (day == t.date() and tm > t.strftime("%H:%M:%S")):
        raise ValueError("成交时间不在可登记的历史范围内")
    raw = text(x.get("side"))
    side = raw if raw in SIDES else DIRECTIONS.get(raw.upper())
    if not side:
        raise ValueError("未识别业务类型，请核对买卖标志或业务名称")
    trade = side in ("buy", "sell")
    asset = trade or side in ("opening", "bonus", "dividend", "tax")
    code = (
        text(x.get("code"))
        .upper()
        .removesuffix(".SH")
        .removesuffix(".SZ")
        .removeprefix("SH")
        .removeprefix("SZ")
    )
    if code.isdigit():
        code = code.zfill(6)
    if asset and not STOCK.fullmatch(code):
        raise ValueError("需提供沪深 A 股六位代码")
    if not asset:
        code = ""
    if trade and not trading.is_session(day):
        raise ValueError("成交日为休市日")
    units = trade or side in ("opening", "bonus")
    qty = dec(x.get("qty"), "成交数量") if units else Decimal(0)
    if units and (qty < 1 or qty > 10**9 or qty != int(qty)):
        raise ValueError("股数须为 1 至 10 亿的整数")
    price = dec(x.get("price"), "成交价格", abs_ok=False) if trade or side == "opening" else Decimal(0)
    val = text(x.get("amount"))
    gross = text(x.get("gross"))
    money = 0
    if trade or side == "opening":
        if price <= 0 or price > 10**6:
            raise ValueError("价格必须大于零")
        money = fen(price * qty)
        if gross:
            actual = fen(dec(gross, "成交金额"))
            if abs(actual - money) > max(2, int(qty) * 0.5):
                raise ValueError("成交金额与股数乘单价不符，请确认金额列未含税费")
            money = actual
    elif side != "bonus":
        money = fen(dec(val or gross, "发生金额"))
    if side != "bonus" and not 0 < money <= 10**15:
        raise ValueError("金额须大于零且不超过 10 万亿元")
    fields = ("commission", "stamp", "transfer", "other")
    parts = {k: fen(dec(x.get(k), HEADERS[k].split()[0])) for k in fields if text(x.get(k))}
    total = text(x.get("fee"))
    fee = fen(dec(total, "总费用")) if total else sum(parts.values())
    if fee < sum(parts.values()) or (fee >= money and side != "bonus"):
        raise ValueError("费用合计小于分项或不应超过金额")
    unknown = trade and not total and not parts
    if trade and val:
        net = fen(dec(val, "发生金额"))
        implied = net - money if side == "buy" else money - net
        if unknown and 0 <= implied < money:
            fee = implied
            parts["implied"] = implied
            unknown = False
        elif abs(implied - fee) > 1:
            raise ValueError("发生金额与成交额、费用不符，请检查列名或补齐费用")
    if not trade and fee:
        raise ValueError("非买卖业务请填写净发生金额，单独登记扣费")
    ref = text(x.get("ref"))
    name = text(x.get("name"))
    strategy = text(x.get("strategy"))
    if not all(len(a) <= 80 and all(c.isprintable() for c in a) for a in (name, ref, strategy)):
        raise ValueError("简称、流水号或策略字段无效")
    return dict(
        date=str(day),
        time=tm,
        hasTime=hasTime,
        side=side,
        code=code,
        name=name,
        qty=int(qty),
        price=float(price),
        gross=money,
        fee=fee,
        parts=parts,
        unknown=unknown,
        ref=ref,
        strategy=strategy,
    )


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def fingerprint(row, counters):
    facts = [row[k] for k in ("date", "time", "side", "code", "qty", "gross", "fee")]
    identity = [row["date"], row["ref"]] if row["ref"] else facts
    value = digest(identity)
    counters[value] += 1
    return value + ("/" + str(counters[value]) if not row["ref"] else ""), digest(facts)

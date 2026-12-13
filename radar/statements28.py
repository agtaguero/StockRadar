"""Public Eastmoney data center and matching, typed CSV snapshots. No database access."""

import csv
import io
import json
import re
from datetime import date
from urllib.parse import urlencode

from . import feeds, timing, trading

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get?"
STOCK = re.compile(r"(?:00[0123]|30[01]|60[0135]|68[89])[0-9]{3}")
KINDS = dict(
    report="财报", value="估值", holders="股东户数", institution="机构持仓", forecast="业绩预告"
)
# Percent values are percentage numbers, not fractions. Cash flows are in yuan.
FIELDS = {
    "report": {
        "roe": ("加权ROE(%)", "ROEJQ"),
        "revenueGrowth": ("营业总收入同比(%)", "TOTALOPERATEREVETZ"),
        "profitGrowth": ("归母净利润同比(%)", "PARENTNETPROFITTZ"),
        "debt": ("资产负债率(%)", "ZCFZL"),
        "cashflow": ("经营现金流净额(元)", "NETCASH_OPERATE_PK"),
        "margin": ("毛利率(%)", "XSMLL"),
    },
    "value": {
        "pe": ("PE(TTM)", "PE_TTM"),
        "pb": ("PB(MRQ)", "PB_MRQ"),
        "industry": ("行业", "BOARD_NAME"),
    },
    "holders": {"holders": ("股东人数(户)", "HOLDER_NUM")},
    "institution": {"institution": ("机构合计占流通股(%)", "FREESHARES_RATIO")},
    "forecast": {"forecast": ("预告内容", "PREDICT_CONTENT")},
}
REPORTS = {
    "report": ("RPT_F10_FINANCE_MAINFINADATA", "REPORT_DATE"),
    "value": ("RPT_VALUEANALYSIS_DET", "TRADE_DATE"),
    "holders": ("RPT_HOLDERNUM_DET", "END_DATE"),
    "institution": ("RPT_MAIN_ORGHOLD", "REPORT_DATE"),
    "forecast": ("RPT_PUBLIC_OP_NEWPREDICT", "REPORT_DATE"),
}
PERIOD_ENDS = ("03-31", "06-30", "09-30", "12-31")


def code_of(code):
    if not isinstance(code, str) or not STOCK.fullmatch(code.strip()):
        raise ValueError("请输入沪深 A 股的六位数字代码")
    return code.strip()


def _text(val, limit):
    if not isinstance(val, str) or not 1 <= len(val.strip()) <= limit or not val.strip().isprintable():
        raise ValueError(f"文字须为 1 至 {limit} 个可打印字符")
    return val.strip()


def _day(value):
    try:
        day = date.fromisoformat(value)
        if str(day) == value and day.year >= 1990:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("日期须为 YYYY-MM-DD")


def _number(key, value):
    if value is None or value in ("", "-", "--"):
        return None
    if key in ("forecast", "industry"):
        return _text(value, 600 if key == "forecast" else 40)
    if isinstance(value, bool) or (
        isinstance(value, str) and not re.fullmatch(r"[+-]?[0-9]{1,18}(?:\.[0-9]{1,16})?", value)
    ):
        raise ValueError("请输入十进制数字，百分比无需 %")
    n = float(value)
    if not -1e17 <= n <= 1e17:
        raise ValueError("数值无效")
    if key == "holders":
        if not n.is_integer() or not 1 <= n <= 2e9:
            raise ValueError("股东人数须为正整数")
        return int(n)
    if key == "institution" and not 0 <= n <= 100:
        raise ValueError("机构占比应在 0 至 100 之间")
    if key == "debt" and n < 0:
        raise ValueError("资产负债率不能为负")
    if key != "cashflow" and abs(n) > 1e9:
        raise ValueError("比例或倍数超出范围")
    return n


def _record(kind, code, name, period, notice, source, observed, fields):
    period = _day(period)
    today = observed[:10]
    if kind != "forecast" and period > today:
        raise ValueError("数据日期不能在未来")
    if kind in ("report", "institution", "forecast") and period[5:] not in PERIOD_ENDS:
        raise ValueError("请选择季末报告期")
    if kind == "forecast" and int(period[:4]) > int(today[:4]) + 1:
        raise ValueError("预告报告期过远")
    if kind == "value":
        if not trading.is_session(date.fromisoformat(period)) or (
            period == today and observed[11:13] < "15"
        ):
            raise ValueError("估值日须为已收盘的交易日")
    elif kind != "institution" or notice:
        if _day(notice) > today or (kind != "forecast" and notice < period):
            raise ValueError("请检查公告日与统计日期")
    values = {k: _number(k, v) for k, v in fields.items()}
    if not any(v is not None for k, v in values.items() if k != "industry"):
        raise ValueError("至少提供一项有效数据")
    return dict(
        code=code_of(code),
        name=_text(name, 32),
        kind=kind,
        period=period,
        notice=notice or None,
        source=source,
        observed=observed,
        **values,
    )


def header(kind):
    cols = ["代码", "简称"]
    if kind == "value":
        cols.append("估值日")
    else:
        cols.extend(["统计日" if kind == "holders" else "报告期", "公告日"])
    return [*cols, "来源", *(f[0] for f in FIELDS[kind].values())]


def parse_csv(kind, raw):
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("请选择导入类别")
    if not isinstance(raw, str) or len(raw) > 512000:
        raise ValueError("CSV 最多 512000 个字符")
    reader = csv.reader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
    observed = timing.now().isoformat(" ", timespec="seconds")
    rows = {}
    try:
        if next(reader, []) != header(kind):
            raise ValueError("CSV 表头与所选类别不一致，请使用页面模板")
        for row in reader:
            if not row:
                continue
            if len(row) != len(header(kind)) or len(rows) >= 1000:
                raise ValueError("请检查列数，单次最多 1000 行")
            code, name, day, *tail = (s.strip() for s in row)
            notice = "" if kind == "value" else tail.pop(0)
            source = "CSV · " + _text(tail.pop(0), 64)
            if (code, day) in rows:
                raise ValueError("同一股票的日期重复")
            rows[code, day] = _record(
                kind,
                code,
                name,
                day,
                notice,
                source,
                observed,
                dict(zip(FIELDS[kind], tail, strict=True)),
            )
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"第 {reader.line_num} 行 · {exc}") from exc
    if not rows:
        raise ValueError("请在表头下粘贴记录")
    return list(rows.values())


def _read(kind, query, size):
    report, period = REPORTS[kind]
    params = dict(
        reportName=report,
        sortColumns="NOTICE_DATE" if kind == "forecast" else period,
        columns="ALL",
        pageSize=size,
        pageNumber=1,
        sortTypes=-1,
        filter=query,
        source="WEB",
        client="WEB",
    )
    data = json.loads(feeds._get(URL + urlencode(params)))
    if not data.get("success") or not data.get("result"):
        return []
    rows = data["result"]["data"]
    if not isinstance(rows, list) or len(rows) > size:
        raise ValueError("数据格式异常")
    return rows


def _public(kind, row, observed):
    if kind == "report" and row.get("CURRENCY") != "CNY":
        raise ValueError("缺少人民币口径")
    if kind == "institution" and row.get("ORG_TYPE") != "00":
        raise ValueError("仅采用机构汇总")
    notice = None
    if kind in ("forecast", "report", "holders"):
        notice = row["HOLD_NOTICE_DATE" if kind == "holders" else "NOTICE_DATE"][:10]
    fields = {k: row.get(v[1]) for k, v in FIELDS[kind].items()}
    if kind == "forecast" and fields["forecast"]:
        fields["forecast"] = " ".join(fields["forecast"].split())[:600]
    return _record(
        kind,
        row["SECURITY_CODE"],
        row["SECURITY_NAME_ABBR"],
        row[REPORTS[kind][1]][:10],
        notice,
        "东方财富",
        observed,
        fields,
    )


def fetch(code, token, post):
    code = code_of(code)
    base = f'(SECURITY_CODE="{code}")'
    observed = timing.now().isoformat(" ", timespec="seconds")
    partial = []
    result = []
    board, target = "", {}
    for i, kind in enumerate((*KINDS, "peers")):
        peers = kind == "peers"
        if peers and not board:
            continue
        if token.is_set() or (i and token.wait(0.35)):
            return {}
        label = "同行估值" if peers else KINDS[kind]
        post("progress", f"{code} · 东方财富 · {label}  {i + 1}/6")
        query, size = base, 12
        if peers:
            kind = "value"
            query = f"""(BOARD_CODE="{board}")(TRADE_DATE='{target["period"]}')"""
            size = 300
        elif kind == "institution":
            query += '(ORG_TYPE="00")'
        elif kind == "value":
            size = 2
        found = {}
        try:
            for raw in _read(kind, query, size):
                try:
                    if peers:
                        if raw.get("BOARD_CODE") != board or raw.get("SECURITY_CODE") == code:
                            continue
                    elif raw.get("SECURITY_CODE") != code:
                        continue
                    row = _public(kind, raw, observed)
                    if peers and (
                        row["period"] != target["period"] or row["industry"] != target["industry"]
                    ):
                        continue
                    if kind == "value" and not peers:
                        target = row
                        if row["industry"] and re.fullmatch(r"[0-9]{1,12}", str(raw.get("BOARD_CODE"))):
                            board = str(raw["BOARD_CODE"])
                        found[code, row["period"]] = row
                        break
                    key = row["code"], row["period"]
                    previous = found.get(key)
                    if not previous or (row["notice"] or "") > (previous["notice"] or ""):
                        found[key] = row
                    elif kind == "forecast" and row["notice"] == previous["notice"]:
                        previous["forecast"] = (previous["forecast"] + " " + row["forecast"])[:600]
                except feeds._BAD_DATA:
                    continue
        except feeds.FeedError as exc:
            partial.append(f"{label} · {exc}")
            if any(status in str(exc) for status in ("403", "429", "503")) or isinstance(
                exc.__cause__, OSError
            ):
                partial.append("已停止后续请求")
                break
            continue
        except feeds._BAD_DATA:
            partial.append(f"{label}响应异常")
            continue
        if not found:
            partial.append(f"{label}无有效记录")
        result.extend(found.values())
    if not result:
        raise feeds.FeedError("未更新，已保留缓存。" + " · ".join(partial))
    return dict(rows=result, partial=partial)

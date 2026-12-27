"""按股票和策略跟踪一次确认及其失效。数据时效与收盘判定由调用方负责。"""

import json

from radar.base import database as sqlite3
from radar.market import alert_records
from radar.market.store import _dump, _positive, _time, _trade_price

_STATES = ("持续观察", "等待确认", "条件满足", "风险升高")


def record_alert(db, code, stamp, message, evidence):
    """Both subscription types record evidence in the transaction advancing their cursor."""
    alert = alert_records.append(db, code, stamp, message)
    db.execute(
        "INSERT INTO lifecycle_evidence(alert_id, data) VALUES (?, ?)", (alert["id"], _dump(evidence))
    )
    return alert


class Lifecycle:
    """与 Store 共用主线程的连接，由 Store 负责关闭。"""

    def __init__(self, connection: sqlite3.Connection):
        self._db = connection
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS lifecycle_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL, style TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1, close_only INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT '等待数据',
                last_seen TEXT, last_final INTEGER NOT NULL DEFAULT 0, price REAL,
                stop REAL, confirmed_at TEXT, UNIQUE(code, style)
            )"""
        )
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS lifecycle_evidence (
                alert_id INTEGER PRIMARY KEY REFERENCES alerts(id) ON DELETE CASCADE,
                data TEXT NOT NULL
            )"""
        )

    def subscribe(self, code, style, close_only=False):
        if not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
            raise ValueError("请输入六位股票代码")
        if style not in ("短线", "波段"):
            raise ValueError("请选择短线或波段策略")
        with self._db:
            self._db.execute(
                """INSERT INTO lifecycle_subscriptions(code, style, close_only) VALUES (?, ?, ?)
                   ON CONFLICT(code, style) DO UPDATE SET
                       enabled=1, close_only=excluded.close_only, status='等待数据',
                       price=NULL, stop=NULL, confirmed_at=NULL
                   WHERE enabled=0 OR close_only<>excluded.close_only""",
                (code, style, bool(close_only)),
            )
            return self._db.execute(
                "SELECT id FROM lifecycle_subscriptions WHERE code=? AND style=?", (code, style)
            ).fetchone()[0]

    def remove(self, id):
        with self._db:
            self._db.execute("DELETE FROM lifecycle_subscriptions WHERE id=?", (id,))

    def toggle(self, id, enabled):
        # 重开时以新数据为基线，保留时间游标以免旧报价重放。
        with self._db:
            self._db.execute(
                """UPDATE lifecycle_subscriptions SET enabled=?, status='等待数据',
                   price=NULL, stop=NULL, confirmed_at=NULL WHERE id=? AND enabled<>?""",
                (bool(enabled), id, bool(enabled)),
            )

    def subscriptions(self):
        rows = self._db.execute(
            """SELECT id, code, style, enabled, close_only AS closeOnly, status,
                      CASE WHEN price IS NOT NULL THEN last_seen END AS time, stop, price
               FROM lifecycle_subscriptions ORDER BY id"""
        )
        return [
            dict(row, enabled=bool(row["enabled"]), closeOnly=bool(row["closeOnly"])) for row in rows
        ]

    def evidence(self, ids):
        ids = tuple(ids)
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = self._db.execute(
            f"SELECT alert_id, data FROM lifecycle_evidence WHERE alert_id IN ({placeholders})", ids
        )
        return {key: json.loads(data) for key, data in rows}

    def observe(self, quote, signals, *, final=False):
        """只处理有效的新观察。缺少日线时保留进度，允许补齐后用同一报价重试。"""
        price = _trade_price(quote)
        if price is None or _time(quote) is None or not signals:
            return []
        code, stamp = quote.get("code"), quote["time"]
        by_style = {s["style"]: s for s in signals if s.get("code", code) == code}
        rows = self._db.execute(
            """SELECT * FROM lifecycle_subscriptions
               WHERE code=? AND enabled=1 AND (close_only=0 OR ?)
                 AND (last_seen IS NULL OR last_seen<?)
                 AND (last_final=0 OR substr(last_seen,1,10)<?)
               ORDER BY id""",
            (code, bool(final), stamp, stamp[:10]),
        ).fetchall()
        alerts = []
        with self._db:
            for row in rows:
                signal = by_style.get(row["style"])
                if not signal or signal.get("status") not in _STATES:
                    continue
                status = signal["status"]
                stop, confirmed = row["stop"], row["confirmed_at"]
                reason = None
                if stop is not None:
                    # 观察中的评分和参考价都可能变化。只按确认时锁定的原价判断跌破。
                    if price < stop:
                        reason = f"跌破原失效参考 {stop:.2f} 元"
                    elif status == "风险升高":
                        reason = "风险升高"
                    if reason:
                        status = "原条件失效"
                elif status == "条件满足" and row["status"] in ("等待数据", "等待确认"):
                    stop = _positive(signal.get("stop"))
                    if stop is None:
                        continue
                    confirmed = stamp
                    if row["status"] == "等待确认":
                        reason = "等待确认 → 条件满足"

                if reason:
                    evidence = dict(
                        signal=signal,
                        price=price,
                        volume=quote["volume"],
                        style=row["style"],
                        final=bool(final),
                        stop=stop,
                        event=status,
                        reason=reason,
                        confirmedAt=confirmed,
                    )
                    alerts.append(self._alert(quote, evidence))
                    if status == "原条件失效":
                        stop = confirmed = None
                self._db.execute(
                    """UPDATE lifecycle_subscriptions SET status=?, last_seen=?, last_final=?,
                       price=?, stop=?, confirmed_at=? WHERE id=?""",
                    (status, stamp, bool(final), price, stop, confirmed, row["id"]),
                )
        return alerts

    def _alert(self, quote, evidence):
        code, stamp = quote["code"], quote["time"]
        detail = evidence["reason"]
        if evidence["event"] == "原条件失效":
            detail = f"原条件失效（{detail}）"
        message = (
            f"{quote.get('name') or code} · {evidence['style']}{detail}，现价 {evidence['price']:.2f} 元"
        )
        return record_alert(self._db, code, stamp, message, evidence)

"""Data source health and data freshness summary for the admin panel."""
from __future__ import annotations

import datetime as dt
import logging
import sqlite3

from database import DB_PATH
from services import http_client, metrics

logger = logging.getLogger(__name__)


def _parse_dt(value) -> dt.datetime | None:
    if not value:
        return None
    s = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s[:26], fmt)
        except Exception:
            continue
    return None


def _age_days(value) -> float | None:
    d = _parse_dt(value)
    if not d:
        return None
    now = dt.datetime.now()
    return round(max(0.0, (now - d).total_seconds() / 86400), 1)


def _query(conn: sqlite3.Connection, sql: str, params=()):
    try:
        return conn.execute(sql, params).fetchone()
    except Exception:
        return None


def _item(label: str, value, updated_at, extra: dict | None = None, warn_days: float | None = None):
    age = _age_days(value or updated_at)
    status = "ok"
    if value is None and not updated_at:
        status = "empty"
    elif warn_days is not None and age is not None and age > warn_days:
        status = "warning"
    out = {
        "label": label,
        "value": value,
        "updated_at": updated_at,
        "age_days": age,
        "status": status,
    }
    if extra:
        out.update(extra)
    return out


def collect_source_health() -> dict:
    freshness = []
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            row = _query(conn, "SELECT MAX(trade_date) AS d, COUNT(*) AS n FROM quan_daily_scores")
            freshness.append(_item("量化评分", row and row["d"], row and row["d"],
                                   {"rows": row["n"] if row else 0}, warn_days=7))

            row = _query(conn, "SELECT MAX(trade_date) AS d, COUNT(*) AS n FROM watchlist_hmm_signal")
            freshness.append(_item("HMM 信号", row and row["d"], row and row["d"],
                                   {"rows": row["n"] if row else 0}, warn_days=7))

            row = _query(conn, "SELECT MAX(updated_at) AS t, COUNT(*) AS n FROM quan_tech_levels")
            freshness.append(_item("技术指标", row and row["t"], row and row["t"],
                                   {"rows": row["n"] if row else 0}, warn_days=7))

            row = _query(conn, "SELECT MAX(updated_at) AS t, COUNT(*) AS n FROM macro_cache")
            freshness.append(_item("宏观缓存", row and row["t"], row and row["t"],
                                   {"rows": row["n"] if row else 0}, warn_days=30))

            row = _query(conn,
                         "SELECT status, report_date, created_at FROM premarket_reports "
                         "ORDER BY id DESC LIMIT 1")
            if row:
                freshness.append(_item("盘前报告", row["report_date"], row["created_at"] or row["report_date"],
                                       {"status": row["status"]}, warn_days=2))
            else:
                freshness.append(_item("盘前报告", None, None))

            row = _query(conn, "SELECT COUNT(*) AS n FROM watchlist WHERE hidden=0")
            freshness.append(_item("自选股", row["n"] if row else 0, None))

            row = _query(conn, "SELECT COUNT(*) AS n FROM alert_rules WHERE enabled=1")
            unread = _query(conn, "SELECT COUNT(*) AS n FROM alert_events WHERE read_at IS NULL")
            freshness.append(_item("提醒规则", row["n"] if row else 0, None, {
                "enabled_rules": row["n"] if row else 0,
                "unread_events": unread["n"] if unread else 0,
            }))
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("source health DB summary failed: %s", exc)

    req = metrics.snapshot()
    return {
        "upstream": http_client.stats_snapshot(),
        "freshness": freshness,
        "requests": {
            "uptime_s": req.get("uptime_s", 0),
            "endpoints": req.get("endpoints", {}),
        },
    }

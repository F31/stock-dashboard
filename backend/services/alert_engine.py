"""Alert rule evaluation engine (price / technical / quant / HMM / risk)."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import sqlite3
from typing import Any, Optional

from database import DB_PATH, SessionLocal
from models import AlertEvent, AlertRule
from services.notification_service import dispatch_alert

logger = logging.getLogger(__name__)

RULE_TYPES = {
    "price_above", "price_below",
    "change_pct_above", "change_pct_below",
    "price_vs_ma", "rsi_above", "rsi_below",
    "score_above", "hmm_signal", "risk_score_above",
}
THRESHOLD_RULES = {
    "price_above", "price_below", "change_pct_above", "change_pct_below",
    "rsi_above", "rsi_below", "score_above", "risk_score_above",
}


def _params(rule) -> dict:
    raw = getattr(rule, "params_json", None)
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except Exception:
        return {}


def decide_transition(last_state: int, is_true: bool,
                      last_triggered_at: Optional[dt.datetime], now: dt.datetime,
                      cooldown_secs: int) -> tuple[int, bool]:
    """Rising-edge detection + cooldown. Returns (new_state, should_trigger)."""
    if not is_true:
        return 0, False
    if last_state:
        return 1, False
    in_cooldown = bool(
        last_triggered_at and
        (now - last_triggered_at).total_seconds() < max(0, cooldown_secs or 0)
    )
    return 1, not in_cooldown


def _fmt(v: Optional[float]) -> str:
    if v is None:
        return "-"
    return f"{v:.2f}"


def evaluate_rule(rule, ctx: dict[str, Any]) -> tuple[bool, Optional[float], str]:
    """Pure rule evaluation. Returns (is_true, current_value, message)."""
    rt = getattr(rule, "rule_type", "")
    threshold = getattr(rule, "threshold", None)
    params = _params(rule)
    name = ctx.get("name") or getattr(rule, "stock_code", "")
    code = getattr(rule, "stock_code", "")

    price = ctx.get("price")
    if rt in ("price_above", "price_below"):
        if price is None or threshold is None:
            return False, price, ""
        ok = price >= threshold if rt == "price_above" else price <= threshold
        word = "突破" if rt == "price_above" else "跌破"
        return ok, price, f"{name}({code}) 价格 {_fmt(price)} {word}阈值 {_fmt(threshold)}"

    if rt in ("change_pct_above", "change_pct_below"):
        chg = ctx.get("change_pct")
        if chg is None or threshold is None:
            return False, chg, ""
        ok = chg >= threshold if rt == "change_pct_above" else chg <= threshold
        word = "涨幅达到" if rt == "change_pct_above" else "跌幅达到"
        return ok, chg, f"{name}({code}) 涨跌幅 {chg:+.2f}% {word}阈值 {_fmt(threshold)}%"

    if rt == "price_vs_ma":
        ma_key = params.get("ma", "ma20")
        direction = params.get("direction", "above")
        tech = ctx.get("tech") or {}
        ma = tech.get(ma_key)
        if price is None or ma is None:
            return False, price, ""
        ok = price >= ma if direction == "above" else price <= ma
        word = "站上" if direction == "above" else "跌破"
        return ok, price, f"{name}({code}) 价格 {_fmt(price)} {word} {ma_key.upper()} {_fmt(ma)}"

    if rt in ("rsi_above", "rsi_below"):
        tech = ctx.get("tech") or {}
        rsi = tech.get("rsi14")
        if rsi is None or threshold is None:
            return False, rsi, ""
        ok = rsi >= threshold if rt == "rsi_above" else rsi <= threshold
        word = "RSI 超买" if rt == "rsi_above" else "RSI 超卖"
        return ok, rsi, f"{name}({code}) {word}：RSI14={rsi:.1f}（阈值 {_fmt(threshold)}）"

    if rt == "score_above":
        score = ctx.get("score")
        if score is None or threshold is None:
            return False, score, ""
        ok = score >= threshold
        model = params.get("model", "factor")
        return ok, score, f"{name}({code}) 量化评分 {score:.1f} 达到阈值 {_fmt(threshold)}（{model}）"

    if rt == "hmm_signal":
        expected = params.get("signal", "buy")
        actual = ctx.get("hmm_signal")
        ok = bool(actual) and actual == expected
        return ok, None, f"{name}({code}) HMM 信号变为 {actual}" if ok else ""

    if rt == "risk_score_above":
        rs = ctx.get("risk_score")
        if rs is None or threshold is None:
            return False, rs, ""
        ok = rs >= threshold
        return ok, rs, f"市场风险综合分 {rs:.1f} 达到阈值 {_fmt(threshold)}"

    return False, None, ""


def _load_tech(conn: sqlite3.Connection, code: str) -> dict:
    try:
        row = conn.execute(
            """SELECT ma5, ma20, ma60, ma120, atr14, rsi14
               FROM quan_tech_levels WHERE stock_code=?
               ORDER BY trade_date DESC LIMIT 1""", (code,)).fetchone()
        return dict(row) if row else {}
    except Exception:
        return {}


def _load_score(conn: sqlite3.Connection, code: str, model: str) -> Optional[float]:
    try:
        row = conn.execute(
            """SELECT percentile_score FROM quan_daily_scores
               WHERE stock_code=? AND model_name=?
               ORDER BY trade_date DESC LIMIT 1""", (code, model)).fetchone()
        return float(row["percentile_score"]) if row and row["percentile_score"] is not None else None
    except Exception:
        return None


def _load_hmm(conn: sqlite3.Connection, code: str) -> Optional[str]:
    try:
        row = conn.execute(
            """SELECT signal FROM watchlist_hmm_signal
               WHERE stock_code=? ORDER BY trade_date DESC LIMIT 1""", (code,)).fetchone()
        return row["signal"] if row else None
    except Exception:
        return None


def _is_trading_time() -> bool:
    now = dt.datetime.now()
    if now.weekday() >= 5:
        return False
    return dt.time(9, 0) <= now.time() <= dt.time(15, 30)


async def run_alert_scan(user_id: Optional[int] = None) -> dict:
    """Evaluate all enabled rules once. Safe to call from scheduler or tests."""
    from services.stock_service import fetch_stocks_batch

    db = SessionLocal()
    stats = {"rules": 0, "triggered": 0, "errors": 0}
    try:
        q = db.query(AlertRule).filter(AlertRule.enabled == 1)
        if user_id is not None:
            q = q.filter(AlertRule.user_id == user_id)
        rules = q.all()
        stats["rules"] = len(rules)
        if not rules:
            return stats

        unique = {(r.stock_code, r.market or "A") for r in rules}
        quotes = []
        try:
            quotes = await fetch_stocks_batch(
                [{"code": c, "market": m} for c, m in unique])
        except Exception as exc:
            logger.warning("alert scan quote fetch failed: %s", exc)
        quote_map = {}
        for qrow in quotes:
            quote_map[(qrow.get("code"), qrow.get("market"))] = qrow
            quote_map[qrow.get("code")] = qrow

        risk_score = None
        if any(r.rule_type == "risk_score_above" for r in rules):
            try:
                from services.risk_radar_service import fetch_risk_radar
                radar = await fetch_risk_radar()
                risk_score = radar.get("composite")
            except Exception as exc:
                logger.warning("alert scan risk fetch failed: %s", exc)

        conn = sqlite3.connect(DB_PATH, timeout=5)
        conn.row_factory = sqlite3.Row
        triggered: list[tuple[int, AlertRule, str]] = []
        try:
            for rule in rules:
                try:
                    key = (rule.stock_code, rule.market or "A")
                    qrow = quote_map.get(key) or quote_map.get(rule.stock_code) or {}
                    params = _params(rule)
                    tech = _load_tech(conn, rule.stock_code)
                    model = params.get("model", "factor")
                    score = None
                    if rule.rule_type == "score_above":
                        score = _load_score(conn, rule.stock_code, model)
                    hmm = None
                    if rule.rule_type == "hmm_signal":
                        hmm = _load_hmm(conn, rule.stock_code)
                    ctx = {
                        "name": qrow.get("stock_name") or rule.stock_code,
                        "price": qrow.get("price"),
                        "change_pct": qrow.get("change_pct"),
                        "tech": tech,
                        "score": score,
                        "hmm_signal": hmm,
                        "risk_score": risk_score,
                    }
                    is_true, value, msg = evaluate_rule(rule, ctx)
                    if is_true:
                        now = dt.datetime.utcnow()
                        new_state, should_trigger = decide_transition(
                            rule.last_state, is_true, rule.last_triggered_at, now,
                            rule.cooldown_secs if rule.cooldown_secs is not None else 1800,
                        )
                        rule.last_state = new_state
                        if should_trigger and msg:
                            rule.last_triggered_at = now
                            ev = AlertEvent(
                                rule_id=rule.id, user_id=rule.user_id,
                                stock_code=rule.stock_code, market=rule.market or "A",
                                triggered_at=now, trigger_value=value,
                                message=msg,
                            )
                            db.add(ev)
                            db.flush()
                            triggered.append((ev.id, rule, msg))
                            stats["triggered"] += 1
                    else:
                        rule.last_state = 0
                except Exception as exc:
                    stats["errors"] += 1
                    logger.warning("alert rule %s eval failed: %s", rule.id, exc)
        finally:
            conn.close()

        db.commit()

        for event_id, rule, msg in triggered:
            content = f"### 股票提醒\n> {msg}\n\n时间：{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
            try:
                status = await dispatch_alert(db, rule, content)
            except Exception as exc:
                status = [{"ok": False, "error": str(exc)}]
            ev = db.query(AlertEvent).filter(AlertEvent.id == event_id).first()
            if ev:
                ev.channel_status = json.dumps(status, ensure_ascii=False)
                db.commit()
        return stats
    finally:
        db.close()


async def alert_engine_loop():
    """Background loop started by FastAPI lifespan."""
    await asyncio.sleep(30)
    while True:
        try:
            await run_alert_scan()
        except Exception as exc:
            logger.warning("alert engine loop error: %s", exc)
        await asyncio.sleep(60 if _is_trading_time() else 300)

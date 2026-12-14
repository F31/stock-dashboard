"""Portfolio transaction ledger, average-cost positions and CNY valuation."""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Iterable

from sqlalchemy.orm import Session

from models import FxRate, Portfolio, PortfolioTransaction

logger = logging.getLogger(__name__)

DEFAULT_FX_RATES = {"CNY": 1.0, "USD": 7.2, "HKD": 0.92}
_MARKET_CURRENCY = {"A": "CNY", "HK": "HKD", "US": "USD"}


def market_currency(market: str) -> str:
    return _MARKET_CURRENCY.get((market or "A").upper(), "CNY")


def get_fx_rates(db: Session) -> dict[str, float]:
    rates = dict(DEFAULT_FX_RATES)
    try:
        for row in db.query(FxRate).all():
            if row.currency and row.rate:
                rates[row.currency.upper()] = float(row.rate)
    except Exception as exc:
        logger.warning("fx rate read failed: %s", exc)
    return rates


def set_fx_rate(db: Session, currency: str, rate: float) -> FxRate:
    currency = currency.upper().strip()
    if currency not in ("USD", "HKD", "CNY"):
        raise ValueError("仅支持 USD / HKD / CNY")
    if rate <= 0:
        raise ValueError("汇率必须大于 0")
    row = db.query(FxRate).filter(FxRate.currency == currency).first()
    if row:
        row.rate = rate
    else:
        row = FxRate(currency=currency, rate=rate)
        db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_or_create_portfolio(db: Session, user_id: int) -> Portfolio:
    p = db.query(Portfolio).filter(Portfolio.user_id == user_id).order_by(Portfolio.id).first()
    if not p:
        p = Portfolio(user_id=user_id, name="默认组合", base_currency="CNY")
        db.add(p)
        db.commit()
        db.refresh(p)
    return p


def compute_positions(transactions: Iterable[PortfolioTransaction]) -> dict[str, dict[str, Any]]:
    """Average-cost position calculation. Raises ValueError on oversell."""
    positions: dict[str, dict[str, Any]] = {}
    ordered = sorted(transactions, key=lambda t: (t.trade_date or "", t.id or 0))
    for t in ordered:
        key = t.stock_code
        pos = positions.setdefault(key, {
            "stock_code": key,
            "market": t.market or "A",
            "quantity": 0.0,
            "avg_cost": 0.0,
            "realized_pnl": 0.0,
        })
        qty = float(t.quantity)
        price = float(t.price)
        fee = float(t.fee or 0.0)
        if qty <= 0 or price < 0:
            raise ValueError(f"{key}: 数量必须大于 0，价格不能为负")
        if t.side == "buy":
            new_qty = pos["quantity"] + qty
            pos["avg_cost"] = (pos["quantity"] * pos["avg_cost"] + qty * price + fee) / new_qty
            pos["quantity"] = new_qty
        elif t.side == "sell":
            if qty > pos["quantity"] + 1e-8:
                raise ValueError(f"{key}: 卖出数量超过持仓")
            pos["realized_pnl"] += (price - pos["avg_cost"]) * qty - fee
            pos["quantity"] = max(0.0, pos["quantity"] - qty)
            if pos["quantity"] <= 1e-8:
                pos["quantity"] = 0.0
                pos["avg_cost"] = 0.0
        else:
            raise ValueError(f"{key}: 未知交易方向 {t.side}")
    return positions


async def build_portfolio_view(db: Session, user_id: int) -> dict[str, Any]:
    from services.stock_service import fetch_stocks_batch

    portfolio = get_or_create_portfolio(db, user_id)
    txs = (db.query(PortfolioTransaction)
           .filter(PortfolioTransaction.portfolio_id == portfolio.id)
           .order_by(PortfolioTransaction.trade_date, PortfolioTransaction.id)
           .all())
    computed = compute_positions(txs)
    active = [p for p in computed.values() if p["quantity"] > 0]
    fx = get_fx_rates(db)

    name_map: dict[str, str] = {}
    if active:
        batch = [{"code": p["stock_code"], "market": p["market"]} for p in active]
        try:
            quotes = await fetch_stocks_batch(batch)
        except Exception as exc:
            logger.warning("portfolio quote fetch failed: %s", exc)
            quotes = []
        quote_map = {(q.get("code"), q.get("market")): q for q in quotes}
        for p in active:
            q = quote_map.get((p["stock_code"], p["market"]), {})
            if q.get("stock_name"):
                name_map[(p["stock_code"], p["market"])] = q["stock_name"]
            p["price"] = q.get("price")
            p["change"] = q.get("change")
            p["change_pct"] = q.get("change_pct")
    else:
        quote_map = {}

    # Fallback names from watchlist
    try:
        from models import WatchlistItem
        for w in db.query(WatchlistItem).filter(WatchlistItem.user_id == user_id).all():
            if w.stock_name:
                name_map.setdefault((w.stock_code, w.market), w.stock_name)
    except Exception:
        pass

    positions = []
    total_mv = total_cost = total_unrealized = total_realized = total_day = 0.0
    for p in computed.values():
        cur = market_currency(p["market"])
        rate = fx.get(cur, 1.0)
        realized_cny = p["realized_pnl"] * rate
        total_realized += realized_cny
        if p["quantity"] <= 0:
            continue
        q = quote_map.get((p["stock_code"], p["market"]), {})
        price = p.get("price")
        cost_value = p["quantity"] * p["avg_cost"]
        if price is None:
            mv = None
            unrealized = None
            unrealized_pct = None
            day_pnl = None
        else:
            mv = p["quantity"] * price
            unrealized = mv - cost_value
            unrealized_pct = (unrealized / cost_value * 100) if cost_value else None
            day_pnl = (p.get("change") or 0.0) * p["quantity"]
        mv_cny = (mv * rate) if mv is not None else None
        cost_cny = cost_value * rate
        unreal_cny = (unrealized * rate) if unrealized is not None else None
        day_cny = (day_pnl * rate) if day_pnl is not None else None
        total_mv += mv_cny or 0.0
        total_cost += cost_cny
        total_unrealized += unreal_cny or 0.0
        total_day += day_cny or 0.0
        positions.append({
            "stock_code": p["stock_code"],
            "market": p["market"],
            "name": name_map.get((p["stock_code"], p["market"]), p["stock_code"]),
            "currency": cur,
            "quantity": round(p["quantity"], 4),
            "avg_cost": round(p["avg_cost"], 4),
            "cost_value": round(cost_value, 2),
            "cost_value_cny": round(cost_cny, 2),
            "price": price,
            "change_pct": p.get("change_pct"),
            "market_value": round(mv, 2) if mv is not None else None,
            "market_value_cny": round(mv_cny, 2) if mv_cny is not None else None,
            "unrealized_pnl": round(unrealized, 2) if unrealized is not None else None,
            "unrealized_pnl_cny": round(unreal_cny, 2) if unreal_cny is not None else None,
            "unrealized_pct": round(unrealized_pct, 2) if unrealized_pct is not None else None,
            "realized_pnl": round(p["realized_pnl"], 2),
            "realized_pnl_cny": round(realized_cny, 2),
            "day_pnl_cny": round(day_cny, 2) if day_cny is not None else None,
            "_mv_cny": mv_cny or 0.0,
        })

    for pos in positions:
        pos["weight"] = round(pos["_mv_cny"] / total_mv * 100, 2) if total_mv else 0.0
        pos.pop("_mv_cny", None)
    positions.sort(key=lambda x: x["market_value_cny"] or 0, reverse=True)

    return {
        "portfolio": {"id": portfolio.id, "name": portfolio.name, "base_currency": portfolio.base_currency},
        "summary": {
            "total_market_value_cny": round(total_mv, 2),
            "total_cost_cny": round(total_cost, 2),
            "unrealized_pnl_cny": round(total_unrealized, 2),
            "unrealized_pct": round(total_unrealized / total_cost * 100, 2) if total_cost else 0.0,
            "realized_pnl_cny": round(total_realized, 2),
            "day_pnl_cny": round(total_day, 2),
            "position_count": len(positions),
        },
        "positions": positions,
        "fx_rates": fx,
        "transactions_count": len(txs),
    }

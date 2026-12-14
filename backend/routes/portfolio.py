"""Portfolio ledger and valuation routes."""
from __future__ import annotations

import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import PortfolioTransaction, User
from routes.admin import log_action, require_admin
from routes.auth import get_current_user
from schemas import (
    FxRateUpdate, PortfolioTransactionCreate, PortfolioTransactionResponse,
    PortfolioTransactionUpdate,
)
from services.portfolio_service import (
    build_portfolio_view, compute_positions, get_or_create_portfolio,
    get_fx_rates, set_fx_rate,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/portfolio", tags=["portfolio"])


def _tx_resp(t: PortfolioTransaction) -> PortfolioTransactionResponse:
    return PortfolioTransactionResponse(
        id=t.id, stock_code=t.stock_code, market=t.market, side=t.side,
        quantity=t.quantity, price=t.price, fee=t.fee or 0.0,
        trade_date=t.trade_date, note=t.note or "",
        created_at=t.created_at.strftime("%Y-%m-%d %H:%M:%S") if t.created_at else "",
    )


def _validate_date(s: str) -> str:
    try:
        dt.datetime.strptime(s, "%Y-%m-%d")
    except Exception:
        raise HTTPException(400, "交易日期格式应为 YYYY-MM-DD")
    return s


def _validate_tx_fields(side: str, quantity: float, price: float, fee: float):
    if side not in ("buy", "sell"):
        raise HTTPException(400, "side 只能是 buy 或 sell")
    if quantity <= 0:
        raise HTTPException(400, "数量必须大于 0")
    if price <= 0:
        raise HTTPException(400, "价格必须大于 0")
    if fee < 0:
        raise HTTPException(400, "费用不能为负")


@router.get("/overview")
async def portfolio_overview(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return await build_portfolio_view(db, user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/summary")
async def portfolio_summary(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    view = await build_portfolio_view(db, user.id)
    return {**view["summary"], "fx_rates": view["fx_rates"]}


@router.get("/positions")
async def portfolio_positions(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return (await build_portfolio_view(db, user.id))["positions"]


@router.get("/transactions", response_model=list[PortfolioTransactionResponse])
def list_transactions(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    p = get_or_create_portfolio(db, user.id)
    rows = (db.query(PortfolioTransaction)
            .filter(PortfolioTransaction.portfolio_id == p.id)
            .order_by(PortfolioTransaction.trade_date.desc(), PortfolioTransaction.id.desc())
            .all())
    return [_tx_resp(t) for t in rows]


@router.post("/transactions", response_model=PortfolioTransactionResponse)
def create_transaction(
    req: PortfolioTransactionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _validate_tx_fields(req.side, req.quantity, req.price, req.fee)
    _validate_date(req.trade_date)
    p = get_or_create_portfolio(db, user.id)
    tx = PortfolioTransaction(
        portfolio_id=p.id, user_id=user.id,
        stock_code=req.stock_code.strip(), market=req.market.upper(),
        side=req.side, quantity=req.quantity, price=req.price,
        fee=req.fee, trade_date=req.trade_date, note=req.note,
    )
    existing = db.query(PortfolioTransaction).filter(
        PortfolioTransaction.portfolio_id == p.id).all()
    try:
        compute_positions(existing + [tx])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.add(tx)
    db.commit()
    db.refresh(tx)
    log_action(db, user.id, user.username, "portfolio_add_tx", tx.stock_code,
               f"{tx.side} {tx.quantity} @ {tx.price}")
    return _tx_resp(tx)


@router.put("/transactions/{tx_id}", response_model=PortfolioTransactionResponse)
def update_transaction(
    tx_id: int,
    req: PortfolioTransactionUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    tx = (db.query(PortfolioTransaction)
          .filter(PortfolioTransaction.id == tx_id, PortfolioTransaction.user_id == user.id)
          .first())
    if not tx:
        raise HTTPException(404, "交易记录不存在")
    if req.quantity is not None:
        tx.quantity = req.quantity
    if req.price is not None:
        tx.price = req.price
    if req.fee is not None:
        tx.fee = req.fee
    if req.trade_date is not None:
        tx.trade_date = _validate_date(req.trade_date)
    if req.note is not None:
        tx.note = req.note
    _validate_tx_fields(tx.side, tx.quantity, tx.price, tx.fee or 0.0)
    existing = db.query(PortfolioTransaction).filter(
        PortfolioTransaction.portfolio_id == tx.portfolio_id).all()
    try:
        compute_positions(existing)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(tx)
    log_action(db, user.id, user.username, "portfolio_update_tx", tx.stock_code, f"id={tx.id}")
    return _tx_resp(tx)


@router.delete("/transactions/{tx_id}")
def delete_transaction(
    tx_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    tx = (db.query(PortfolioTransaction)
          .filter(PortfolioTransaction.id == tx_id, PortfolioTransaction.user_id == user.id)
          .first())
    if not tx:
        raise HTTPException(404, "交易记录不存在")
    try:
        rest = db.query(PortfolioTransaction).filter(
            PortfolioTransaction.portfolio_id == tx.portfolio_id,
            PortfolioTransaction.id != tx_id,
        ).all()
        compute_positions(rest)
    except ValueError as exc:
        raise HTTPException(400, f"删除后持仓不合法: {exc}")
    db.delete(tx)
    db.commit()
    log_action(db, user.id, user.username, "portfolio_delete_tx", tx.stock_code, f"id={tx_id}")
    return {"msg": "deleted"}


@router.get("/fx-rates")
def get_fx(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return get_fx_rates(db)


@router.put("/fx-rates")
def update_fx(
    req: FxRateUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        row = set_fx_rate(db, req.currency, req.rate)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    log_action(db, admin.id, admin.username, "update_fx", row.currency, f"rate={row.rate}")
    return {"currency": row.currency, "rate": row.rate}

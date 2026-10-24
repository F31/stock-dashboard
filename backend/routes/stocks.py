"""Stock API routes."""
import logging
import asyncio
import time
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from typing import List, Optional
from pydantic import BaseModel

logger = logging.getLogger(__name__)
from services.stock_service import (
    fetch_stock_realtime,
    fetch_stocks_batch,
    fetch_stock_news,
    fetch_chart_data,
    get_tech_giants_intel,
    get_stock_performance_intel,
    get_aindex_intel,
    search_stock as search_stock_service,
    fetch_profit_growth_rate,
    fetch_financial_snapshot,
    batch_fetch_financial_snapshots,
    compute_peg,
    compute_signal,
    get_cached_realtime,
)
from services.sector_service import (
    is_board_code,
    fetch_sector_realtime,
    search_board,
    lookup_board_name,
    get_cached_sector,
)
from services.capex_service import get_capex_record_from_db, refresh_all_capex
from database import get_db
from models import WatchlistItem, StockReport
from schemas import AddStockRequest, UpdateNotesRequest, UpdateNameRequest, StockDataResponse
from routes.auth import get_current_user
from routes.admin import log_action, get_client_ip
from sqlalchemy.orm import Session
from sqlalchemy import func

router = APIRouter(tags=["stocks"])


class BatchStockItem(BaseModel):
    code: str
    market: str


class BatchRequest(BaseModel):
    stocks: List[BatchStockItem]


class BatchStockData(BaseModel):
    code: str = ""
    market: str = ""
    stock_name: str = ""
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    prev_close: Optional[float] = None
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    volume: Optional[float] = None
    amount: Optional[float] = None
    turnover_rate: Optional[float] = None
    pe: Optional[float] = None
    market_cap: Optional[float] = None
    float_market_cap: Optional[float] = None
    amplitude: Optional[float] = None
    profit_growth_rate: Optional[float] = None
    peg: Optional[float] = None
    signal: Optional[str] = None
    capex: Optional[float] = None
    error: str = ""


@router.get("/stocks/list")
def list_stocks(
    with_prices: bool = Query(False, description="Attach cached realtime prices to each item"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    stocks = (
        db.query(WatchlistItem)
        .filter(WatchlistItem.user_id == user.id)
        .order_by(WatchlistItem.sort_order)
        .all()
    )
    result = []
    for s in stocks:
        item = {
            "id": s.id, "stock_code": s.stock_code, "market": s.market,
            "stock_name": s.stock_name, "notes": s.notes, "sort_order": s.sort_order,
            "item_type": s.item_type or "stock",
            "hidden": s.hidden or 0,
        }
        if with_prices:
            is_sector = (s.item_type or "stock") == "sector"
            cached = (
                get_cached_sector(s.stock_code)
                if is_sector
                else get_cached_realtime(s.market, s.stock_code)
            )
            if cached:
                item["data"] = cached   # includes price, change_pct, pe, etc.
        result.append(item)
    return result


@router.get("/stocks/preview/{code}")
async def preview_stock(code: str, market: str = "A", db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Full stock data for any code without requiring watchlist membership."""
    realtime, news, snap = await asyncio.gather(
        fetch_stock_realtime(code, market),
        fetch_stock_news(code, market),
        fetch_financial_snapshot(code, market),
    )
    pe = realtime.get("pe")
    growth = snap.get("profit_growth_rate")
    peg = compute_peg(pe, growth)
    signal = compute_signal(pe, peg, growth, market)
    capex, capex_period = get_capex_record_from_db(code, market, db)
    return {
        "stock_code": code,
        "market": market,
        "stock_name": realtime.get("stock_name", code),
        "item_type": "stock",
        **realtime,
        "news": news,
        "profit_growth_rate": growth,
        "roe": snap.get("roe"),
        "debt_ratio": snap.get("debt_ratio"),
        "cash_profit_ratio": snap.get("cash_profit_ratio"),
        "peg": peg,
        "signal": signal,
        "capex": capex,
        "capex_period": capex_period,
        "chart_data": [],
    }


@router.get("/stocks/financials/{code}")
async def get_stock_financials(
    code: str,
    market: str = "A",
    user=Depends(get_current_user),
):
    """Full financial snapshot (EM + THS) for one stock. Cached 24 h.
    Called lazily when the detail modal opens — not on every watchlist refresh."""
    snap = await fetch_financial_snapshot(code, market)
    return snap


@router.get("/stocks/news/{code}")
async def get_stock_news(code: str, market: str = "A", user=Depends(get_current_user)):
    """Fetch news for a single stock. Only called when the news tab in the detail modal is opened.
    Backend caches for 1 hour; frontend Map-caches for the same duration."""
    news = await fetch_stock_news(code, market)
    return news


@router.get("/stocks/stream")
async def stream_prices(request: Request, user=Depends(get_current_user)):
    """SSE 行情推送：仅在价格数据变化时推送 data 帧，其余时间发心跳注释。

    注意：必须声明在 /stocks/{stock_id} 之前，否则 "stream" 会被当 int 解析。

    - 变化检测：整个 payload 的 md5；未变化 → `: hb` 心跳（防 nginx 读超时断连）。
    - 上游节奏：每 10s 一次 tick（多数命中 35s 报价缓存，不产生上游请求）；
      连续 30 次未变化（约 5 分钟，如午休/收盘后）退避为每 60s 拉取一次上游，
      心跳仍每 10s 一次。
    """
    from fastapi.responses import StreamingResponse
    from database import SessionLocal
    user_id = user.id

    async def gen():
        import hashlib
        import json as _json
        last_hash = None
        unchanged = 0
        tick = 0
        while True:
            if await request.is_disconnected():
                break
            tick += 1
            backed_off = unchanged >= 30
            do_fetch = last_hash is None or (tick % (6 if backed_off else 1)) == 1
            if not do_fetch:
                yield ": hb\n\n"
                await asyncio.sleep(10)
                continue
            try:
                db = SessionLocal()
                try:
                    stocks = (db.query(WatchlistItem)
                              .filter(WatchlistItem.user_id == user_id)
                              .order_by(WatchlistItem.sort_order)
                              .all())
                    stock_items = [s for s in stocks if (s.item_type or "stock") != "sector"]
                    sector_items = [s for s in stocks if (s.item_type or "stock") == "sector"]
                    data = await _build_price_result(stocks, stock_items, sector_items)
                finally:
                    db.close()
                blob = _json.dumps([r.model_dump() for r in data],
                                   ensure_ascii=False, default=str)
                h = hashlib.md5(blob.encode()).hexdigest()
                if h != last_hash:
                    last_hash = h
                    unchanged = 0
                    yield f"data: {blob}\n\n"
                else:
                    unchanged += 1
                    yield ": hb\n\n"
            except Exception as e:
                logger.debug("SSE price tick error: %s", e)
                yield ": err\n\n"
            await asyncio.sleep(10)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # 禁用 nginx 代理缓冲，SSE 帧即时下发
        },
    )


@router.get("/stocks/{stock_id}")
async def get_stock_detail(stock_id: int, db: Session = Depends(get_db),
                            user=Depends(get_current_user)):
    stock = (db.query(WatchlistItem)
             .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
             .first())
    if not stock:
        raise HTTPException(404, "Stock not found")

    realtime = await fetch_stock_realtime(stock.stock_code, stock.market)
    news = await fetch_stock_news(stock.stock_code, stock.market)
    snap = await fetch_financial_snapshot(stock.stock_code, stock.market)
    pe = realtime.get("pe")
    growth = snap.get("profit_growth_rate")
    peg = compute_peg(pe, growth)
    signal = compute_signal(pe, peg, growth, stock.market)

    capex, capex_period = get_capex_record_from_db(stock.stock_code, stock.market, db)
    return StockDataResponse(
        id=stock.id, stock_code=stock.stock_code, market=stock.market,
        stock_name=stock.stock_name, notes=stock.notes,
        **realtime, news=news,
        profit_growth_rate=growth,
        roe=snap.get("roe"),
        debt_ratio=snap.get("debt_ratio"),
        cash_profit_ratio=snap.get("cash_profit_ratio"),
        peg=peg, signal=signal,
        capex=capex, capex_period=capex_period,
    )


@router.post("/stocks/batch", response_model=List[BatchStockData])
async def batch_stocks(req: BatchRequest, user=Depends(get_current_user)):
    """Fetch realtime data for multiple stocks in ONE request."""
    raw = await fetch_stocks_batch([s.dict() for s in req.stocks])
    return [BatchStockData(**r) for r in raw]


@router.post("/stocks/add")
async def add_stock(req: AddStockRequest, request: Request,
                    db: Session = Depends(get_db),
                    user=Depends(get_current_user)):
    existing = (db.query(WatchlistItem)
                .filter(WatchlistItem.user_id == user.id,
                        WatchlistItem.stock_code == req.stock_code,
                        WatchlistItem.market == req.market)
                .first())
    if existing:
        raise HTTPException(400, "Stock already in watchlist")

    # Detect if it's a board/sector code
    item_type = "sector" if is_board_code(req.stock_code) else "stock"
    market = req.market
    stock_name = req.stock_name or ""

    # Auto-fetch name (for sectors, always try to get real name)
    try:
        if item_type == "sector":
            market = "SECTOR"
            rt = await fetch_sector_realtime(req.stock_code)
            real_name = rt.get("stock_name", "")
            if real_name:
                stock_name = real_name
        elif not stock_name:
            rt = await fetch_stock_realtime(req.stock_code, market)
            stock_name = rt.get("stock_name", "")
    except Exception:
        pass

    min_sort = (db.query(func.min(WatchlistItem.sort_order))
                .filter(WatchlistItem.user_id == user.id)
                .scalar())

    stock = WatchlistItem(
        user_id=user.id, stock_code=req.stock_code,
        market=market, stock_name=stock_name,
        item_type=item_type,
        sort_order=(min_sort or 0) - 1,
    )
    db.add(stock)
    db.commit()
    db.refresh(stock)

    log_action(db, user.id, user.username, "add_stock",
               target=f"{req.stock_code} ({market})",
               detail=f"type={item_type}, name={stock_name}",
               ip_address=get_client_ip(request))

    return {"id": stock.id, "msg": "Stock added"}


@router.delete("/stocks/{stock_id}")
def remove_stock(stock_id: int, request: Request,
                 db: Session = Depends(get_db),
                 user=Depends(get_current_user)):
    stock = (db.query(WatchlistItem)
             .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
             .first())
    if not stock:
        raise HTTPException(404, "Stock not found")

    # Always soft-delete so the stock remains recoverable from the stock list
    stock.hidden = 1
    db.commit()
    log_action(db, user.id, user.username, "hide_stock",
               target=f"{stock.stock_code} ({stock.market})",
               detail=f"name={stock.stock_name}",
               ip_address=get_client_ip(request))
    return {"action": "hidden", "id": stock_id}


@router.patch("/stocks/{stock_id}/show")
def show_stock(stock_id: int, request: Request,
               db: Session = Depends(get_db),
               user=Depends(get_current_user)):
    """Unhide a previously hidden stock."""
    stock = (db.query(WatchlistItem)
             .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
             .first())
    if not stock:
        raise HTTPException(404, "Stock not found")
    stock.hidden = 0
    db.commit()
    log_action(db, user.id, user.username, "show_stock",
               target=f"{stock.stock_code} ({stock.market})",
               ip_address=get_client_ip(request))
    return {"action": "shown", "id": stock_id}


@router.patch("/stocks/{stock_id}/notes")
def update_notes(stock_id: int, req: UpdateNotesRequest,
                 db: Session = Depends(get_db), user=Depends(get_current_user)):
    stock = (db.query(WatchlistItem)
             .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
             .first())
    if not stock:
        raise HTTPException(404, "Stock not found")
    stock.notes = req.notes
    db.commit()
    return {"msg": "Notes updated"}


@router.patch("/stocks/{stock_id}/name")
def update_name(stock_id: int, req: UpdateNameRequest,
                db: Session = Depends(get_db), user=Depends(get_current_user)):
    stock = (db.query(WatchlistItem)
             .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
             .first())
    if not stock:
        raise HTTPException(404, "Stock not found")
    stock.stock_name = req.stock_name.strip()
    db.commit()
    if stock.item_type == 'sector' and stock.stock_name:
        from services.sector_service import save_board_name
        save_board_name(stock.stock_code, stock.stock_name)
    return {"msg": "Name updated"}


@router.post("/stocks/reorder")
def reorder_stocks(order: List[int], request: Request, db: Session = Depends(get_db),
                   user=Depends(get_current_user)):
    for idx, stock_id in enumerate(order):
        stock = (db.query(WatchlistItem)
                 .filter(WatchlistItem.id == stock_id, WatchlistItem.user_id == user.id)
                 .first())
        if stock:
            stock.sort_order = idx
    db.commit()

    log_action(db, user.id, user.username, "reorder",
               target=f"{len(order)} stocks",
               ip_address=get_client_ip(request))

    return {"msg": "Reordered"}


@router.get("/stocks/search/{keyword}")
async def search_stocks(keyword: str):
    kw = keyword.strip()
    if not kw:
        return []

    # ── Board code (BK+4 digits): return immediately, try akshare for real name ──
    import re
    if re.match(r'^BK\d{4}$', kw, re.IGNORECASE):
        code = kw.upper()
        name = await lookup_board_name(code)
        if not name:
            name = f"板块{code}"
        return [{"code": code, "market": "SECTOR", "name": name, "item_type": "sector"}]

    # ── Stock search ──
    results = await search_stock_service(kw)
    board_results = await search_board(kw) if not results else []
    seen = set()
    combined = []
    for r in results:
        seen.add(r.get("code", ""))
        combined.append(r)
    for r in board_results:
        if r.get("code") not in seen:
            seen.add(r.get("code", ""))
            combined.append(r)
    return combined


# ── Per-user SWR cache for price-only refreshes ──
# user_id → {"ts": float, "data": List[StockDataResponse], "refreshing": bool}
_price_swr: dict = {}
_SWR_MAX_AGE = 35  # seconds — serve stale within this window


async def _fetch_sector_safe(code: str) -> tuple:
    try:
        sr = await asyncio.wait_for(fetch_sector_realtime(code), timeout=6)
        return code, sr
    except Exception as e:
        logger.debug(f"sector refresh error {code}: {e}")
        return code, {}


async def _build_price_result(stocks, stock_items, sector_items) -> list:
    """Compute the price-only response (no news, no financial snapshots)."""
    data_map: dict = {}
    if stock_items:
        batch_items = [{"code": s.stock_code, "market": s.market} for s in stock_items]
        for r in await fetch_stocks_batch(batch_items):
            data_map[(r.get("code"), r.get("market"))] = r

    sector_data: dict = {}
    if sector_items:
        sector_results = await asyncio.gather(
            *[_fetch_sector_safe(s.stock_code) for s in sector_items]
        )
        for code, sr in sector_results:
            if sr:
                sector_data[code] = sr

    result = []
    for s in stocks:
        is_sector = (s.item_type or "stock") == "sector"
        if is_sector:
            sr = sector_data.get(s.stock_code, {})
            name = sr.get("stock_name") or s.stock_name or ""
            result.append(StockDataResponse(
                id=s.id, stock_code=s.stock_code, market="SECTOR",
                stock_name=name, notes=s.notes, item_type="sector",
                board_type=sr.get("board_type", ""),
                up_count=sr.get("up_count"),
                down_count=sr.get("down_count"),
                **{k: sr.get(k) for k in [
                    "price", "change", "change_pct", "prev_close",
                    "open", "high", "low", "volume", "amount",
                    "turnover_rate", "amplitude", "market_cap",
                ]},
            ))
        else:
            rt = data_map.get((s.stock_code, s.market), {})
            name = rt.get("stock_name") or s.stock_name or ""
            pe = rt.get("pe")
            peg = compute_peg(pe, None)
            signal = compute_signal(pe, peg, None, s.market)
            result.append(StockDataResponse(
                id=s.id, stock_code=s.stock_code, market=s.market,
                stock_name=name, notes=s.notes, item_type="stock",
                **{k: rt.get(k) for k in [
                    "price", "change", "change_pct", "prev_close",
                    "open", "high", "low", "volume", "amount",
                    "turnover_rate", "pe", "pe_ttm", "market_cap", "float_market_cap",
                    "amplitude",
                ]},
                news=[], profit_growth_rate=None, roe=None, debt_ratio=None,
                cash_profit_ratio=None, peg=peg, signal=signal,
                capex=None, capex_period="",
            ))
    return result


async def _bg_swr_refresh(user_id: int, stocks, stock_items, sector_items):
    """Background: re-fetch prices and update SWR cache so next request is instant."""
    try:
        data = await _build_price_result(stocks, stock_items, sector_items)
        _price_swr[user_id] = {"ts": time.time(), "data": data, "refreshing": False}
    except Exception as e:
        logger.debug("bg_swr_refresh user %s: %s", user_id, e)
        entry = _price_swr.get(user_id)
        if entry:
            entry["refreshing"] = False


@router.post("/stocks/refresh")
async def refresh_stocks(
    mode: str = Query(default="full"),  # "full" or "price" (price skips news + financials)
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    stocks = (db.query(WatchlistItem)
              .filter(WatchlistItem.user_id == user.id)
              .order_by(WatchlistItem.sort_order)
              .all())
    if not stocks:
        return []

    stock_items = [s for s in stocks if (s.item_type or "stock") != "sector"]
    sector_items = [s for s in stocks if (s.item_type or "stock") == "sector"]

    # ── Price-only path with SWR ──
    if mode == "price":
        swr = _price_swr.get(user.id)
        if swr and not swr.get("refreshing") and (time.time() - swr["ts"]) < _SWR_MAX_AGE:
            # Serve stale immediately; background task updates cache for next call
            swr["refreshing"] = True
            asyncio.create_task(_bg_swr_refresh(user.id, stocks, stock_items, sector_items))
            return swr["data"]
        # No warm cache — fetch now, then populate SWR cache
        result = await _build_price_result(stocks, stock_items, sector_items)
        _price_swr[user.id] = {"ts": time.time(), "data": result, "refreshing": False}
        return result

    # ── Full path (realtime + news + financial snapshots) ──
    data_map: dict = {}
    if stock_items:
        batch_items = [{"code": s.stock_code, "market": s.market} for s in stock_items]
        for r in await fetch_stocks_batch(batch_items):
            data_map[(r.get("code"), r.get("market"))] = r

    sector_data: dict = {}
    if sector_items:
        sector_results = await asyncio.gather(
            *[_fetch_sector_safe(s.stock_code) for s in sector_items]
        )
        for code, sr in sector_results:
            if sr:
                sector_data[code] = sr

    # News is now lazy-loaded per-stock when the detail modal opens.
    # Fetching it here for N stocks in parallel was the biggest latency source.
    all_news = [[] for _ in stock_items]

    try:
        all_snaps = await asyncio.wait_for(
            batch_fetch_financial_snapshots([(s.stock_code, s.market) for s in stock_items]),
            timeout=10,
        ) if stock_items else []
    except (asyncio.TimeoutError, Exception):
        all_snaps = [{} for _ in stock_items]

    result = []
    stock_idx = 0
    for s in stocks:
        is_sector = (s.item_type or "stock") == "sector"
        if is_sector:
            sr = sector_data.get(s.stock_code, {})
            name = sr.get("stock_name") or s.stock_name or ""
            result.append(StockDataResponse(
                id=s.id, stock_code=s.stock_code, market="SECTOR",
                stock_name=name, notes=s.notes, item_type="sector",
                board_type=sr.get("board_type", ""),
                up_count=sr.get("up_count"),
                down_count=sr.get("down_count"),
                **{k: sr.get(k) for k in [
                    "price", "change", "change_pct", "prev_close",
                    "open", "high", "low", "volume", "amount",
                    "turnover_rate", "amplitude", "market_cap",
                ]},
            ))
        else:
            rt = data_map.get((s.stock_code, s.market), {})
            name = rt.get("stock_name") or s.stock_name or ""
            snap = all_snaps[stock_idx] if stock_idx < len(all_snaps) else {}
            growth = snap.get("profit_growth_rate")
            pe = rt.get("pe")
            peg = compute_peg(pe, growth)
            signal = compute_signal(pe, peg, growth, s.market)
            _cx, _cxp = get_capex_record_from_db(s.stock_code, s.market, db)
            result.append(StockDataResponse(
                id=s.id, stock_code=s.stock_code, market=s.market,
                stock_name=name, notes=s.notes, item_type="stock",
                **{k: rt.get(k) for k in [
                    "price", "change", "change_pct", "prev_close",
                    "open", "high", "low", "volume", "amount",
                    "turnover_rate", "pe", "pe_ttm", "market_cap", "float_market_cap",
                    "amplitude",
                ]},
                news=all_news[stock_idx] if stock_idx < len(all_news) else [],
                profit_growth_rate=growth,
                roe=snap.get("roe"),
                debt_ratio=snap.get("debt_ratio"),
                cash_profit_ratio=snap.get("cash_profit_ratio"),
                peg=peg,
                signal=signal,
                capex=_cx, capex_period=_cxp,
            ))
            stock_idx += 1

    return result


@router.get("/market-intel")
async def get_market_intel():
    """Return market intelligence data:
    - A-share indices (Shanghai / Shenzhen / ChiNext) — real-time via Sina
    - Hyperscaler CapEx + US tech giants market cap
    - Tracked stock YTD performance
    """
    items = []

    # A-share indices first
    try:
        indices = await get_aindex_intel()
        items.extend(indices)
    except Exception as e:
        logger.warning(f"aindex intel error: {e}")

    # Tech giants market cap data
    try:
        tech = await get_tech_giants_intel()
        items.extend(tech)
    except Exception as e:
        logger.warning(f"tech giants intel error: {e}")

    # Tracked stock performance
    try:
        perf = await get_stock_performance_intel()
        items.extend(perf)
    except Exception as e:
        logger.warning(f"stock perf intel error: {e}")

    return items


@router.get("/sector-congestion")
async def get_sector_congestion():
    """Return real-time metrics for all tracked AI sectors (from bk_names.json)."""
    from services.sector_service import get_sector_congestion_data
    return await get_sector_congestion_data()


@router.get("/sectors/{code}/top5")
async def get_sector_top5(code: str, db: Session = Depends(get_db),
                          user=Depends(get_current_user)):
    """Top-5 constituent stocks of a sector (by total market cap)."""
    from services.sector_service import fetch_sector_top5
    top5 = await fetch_sector_top5(code)
    return top5


@router.get("/sectors/{code}/top5-by-change")
async def get_sector_top5_by_change(code: str, db: Session = Depends(get_db),
                                    user=Depends(get_current_user)):
    """Top-5 constituent stocks of a sector (by change percentage)."""
    from services.sector_service import fetch_sector_top5_by_change
    items = await fetch_sector_top5_by_change(code)
    return items


@router.get("/sector/fund-flow/top10")
async def get_sector_fund_flow_top10(db: Session = Depends(get_db),
                                     user=Depends(get_current_user)):
    """Top-10 sectors by fund flow."""
    from services.sector_service import fetch_sector_fund_flow_top10
    items = await fetch_sector_fund_flow_top10()
    return items


@router.get("/sector/heatmap")
async def get_sector_heatmap(db: Session = Depends(get_db),
                             user=Depends(get_current_user)):
    """Sector heatmap data (all boards with change_pct + fund_flow)."""
    from services.sector_service import fetch_heatmap_data
    data = await fetch_heatmap_data()
    return {"boards": data, "total": len(data), "update_time": None}


@router.post("/stocks/capex/refresh")
async def refresh_capex(db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Trigger a Capex refresh for all of this user's watchlist items (runs in background)."""
    from database import SessionLocal
    stocks = (db.query(WatchlistItem)
              .filter(WatchlistItem.user_id == user.id)
              .all())
    # Snapshot the items so we don't depend on the request-scoped session
    items_snapshot = list(stocks)
    count = len(items_snapshot)

    async def _run():
        bg_db = SessionLocal()
        try:
            # Re-query with background session to get fresh ORM objects
            bg_items = (bg_db.query(WatchlistItem)
                        .filter(WatchlistItem.user_id == user.id)
                        .all())
            await refresh_all_capex(bg_items, bg_db)
        finally:
            bg_db.close()

    asyncio.create_task(_run())
    return {"msg": f"Capex refresh started for {count} items"}
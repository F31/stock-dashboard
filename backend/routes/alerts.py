"""Alert rules, events and notification channels."""
from __future__ import annotations

import datetime as dt
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import get_db
from models import AlertEvent, AlertRule, NotificationChannel, User
from routes.admin import log_action, require_admin
from routes.auth import get_current_user
from schemas import (
    AlertEventResponse, AlertRuleCreate, AlertRuleResponse, AlertRuleUpdate,
    NotificationChannelCreate, NotificationChannelResponse, NotificationChannelUpdate,
)
from services.alert_engine import RULE_TYPES, THRESHOLD_RULES, run_alert_scan
from services.notification_service import mask_webhook, send_wecom, validate_webhook

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/alerts", tags=["alerts"])


def _fmt(dtval) -> str:
    return dtval.strftime("%Y-%m-%d %H:%M:%S") if dtval else ""


def _rule_resp(r: AlertRule) -> AlertRuleResponse:
    try:
        params = json.loads(r.params_json or "{}")
    except Exception:
        params = {}
    return AlertRuleResponse(
        id=r.id, name=r.name, stock_code=r.stock_code, market=r.market,
        rule_type=r.rule_type, operator=r.operator or ">",
        threshold=r.threshold, params=params, enabled=bool(r.enabled),
        cooldown_secs=r.cooldown_secs or 1800,
        last_triggered_at=_fmt(r.last_triggered_at),
        created_at=_fmt(r.created_at),
    )


def _validate_rule(rule_type: str, threshold, params: dict):
    if rule_type not in RULE_TYPES:
        raise HTTPException(400, f"不支持的提醒类型: {rule_type}")
    if rule_type in THRESHOLD_RULES and threshold is None:
        raise HTTPException(400, "该提醒类型需要阈值")
    if rule_type == "price_vs_ma":
        if params.get("ma", "ma20") not in ("ma5", "ma20", "ma60", "ma120"):
            raise HTTPException(400, "ma 只能是 ma5/ma20/ma60/ma120")
        if params.get("direction", "above") not in ("above", "below"):
            raise HTTPException(400, "direction 只能是 above/below")
    if rule_type == "hmm_signal":
        if params.get("signal", "buy") not in ("buy", "sell", "hold"):
            raise HTTPException(400, "signal 只能是 buy/sell/hold")


def _event_resp(e: AlertEvent, names: dict[int, str]) -> AlertEventResponse:
    return AlertEventResponse(
        id=e.id, rule_id=e.rule_id, rule_name=names.get(e.rule_id, ""),
        stock_code=e.stock_code, market=e.market,
        triggered_at=_fmt(e.triggered_at), trigger_value=e.trigger_value,
        message=e.message or "", read=e.read_at is not None,
        channel_status=e.channel_status or "",
    )


@router.get("/rules", response_model=list[AlertRuleResponse])
def list_rules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (db.query(AlertRule).filter(AlertRule.user_id == user.id)
            .order_by(AlertRule.id.desc()).all())
    return [_rule_resp(r) for r in rows]


@router.post("/rules", response_model=AlertRuleResponse)
def create_rule(
    req: AlertRuleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not req.stock_code.strip():
        raise HTTPException(400, "股票代码不能为空")
    _validate_rule(req.rule_type, req.threshold, req.params or {})
    if req.cooldown_secs < 0:
        raise HTTPException(400, "冷却时间不能为负")
    r = AlertRule(
        user_id=user.id, name=req.name.strip() or f"{req.stock_code} {req.rule_type}",
        stock_code=req.stock_code.strip(), market=(req.market or "A").upper(),
        rule_type=req.rule_type, operator=req.operator or ">",
        threshold=req.threshold, params_json=json.dumps(req.params or {}, ensure_ascii=False),
        enabled=1 if req.enabled else 0, cooldown_secs=req.cooldown_secs,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    log_action(db, user.id, user.username, "alert_create_rule", r.stock_code, r.rule_type)
    return _rule_resp(r)


@router.put("/rules/{rule_id}", response_model=AlertRuleResponse)
def update_rule(
    rule_id: int,
    req: AlertRuleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    r = (db.query(AlertRule)
         .filter(AlertRule.id == rule_id, AlertRule.user_id == user.id).first())
    if not r:
        raise HTTPException(404, "提醒规则不存在")
    new_type = req.rule_type if req.rule_type is not None else r.rule_type
    new_threshold = req.threshold if req.threshold is not None else r.threshold
    try:
        new_params = req.params if req.params is not None else json.loads(r.params_json or "{}")
    except Exception:
        new_params = {}
    _validate_rule(new_type, new_threshold, new_params)
    if req.name is not None:
        r.name = req.name.strip() or r.name
    if req.rule_type is not None:
        r.rule_type = req.rule_type
    if req.operator is not None:
        r.operator = req.operator
    if req.threshold is not None:
        r.threshold = req.threshold
    if req.params is not None:
        r.params_json = json.dumps(req.params, ensure_ascii=False)
    if req.enabled is not None:
        r.enabled = 1 if req.enabled else 0
        if not req.enabled:
            r.last_state = 0
    if req.cooldown_secs is not None:
        if req.cooldown_secs < 0:
            raise HTTPException(400, "冷却时间不能为负")
        r.cooldown_secs = req.cooldown_secs
    db.commit()
    db.refresh(r)
    return _rule_resp(r)


@router.delete("/rules/{rule_id}")
def delete_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    r = (db.query(AlertRule)
         .filter(AlertRule.id == rule_id, AlertRule.user_id == user.id).first())
    if not r:
        raise HTTPException(404, "提醒规则不存在")
    db.delete(r)
    db.commit()
    log_action(db, user.id, user.username, "alert_delete_rule", r.stock_code, f"id={rule_id}")
    return {"msg": "deleted"}


@router.get("/events", response_model=list[AlertEventResponse])
def list_events(
    limit: int = Query(50, ge=1, le=200),
    unread_only: bool = Query(False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(AlertEvent).filter(AlertEvent.user_id == user.id)
    if unread_only:
        q = q.filter(AlertEvent.read_at.is_(None))
    events = q.order_by(AlertEvent.triggered_at.desc(), AlertEvent.id.desc()).limit(limit).all()
    rule_ids = {e.rule_id for e in events}
    names = {}
    if rule_ids:
        for r in db.query(AlertRule).filter(AlertRule.id.in_(rule_ids)).all():
            names[r.id] = r.name
    return [_event_resp(e, names) for e in events]


@router.get("/summary")
def alert_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    unread = (db.query(AlertEvent)
              .filter(AlertEvent.user_id == user.id, AlertEvent.read_at.is_(None)).count())
    enabled = (db.query(AlertRule)
               .filter(AlertRule.user_id == user.id, AlertRule.enabled == 1).count())
    return {"unread": unread, "enabled_rules": enabled}


@router.post("/events/{event_id}/read")
def mark_read(event_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ev = (db.query(AlertEvent)
          .filter(AlertEvent.id == event_id, AlertEvent.user_id == user.id).first())
    if not ev:
        raise HTTPException(404, "提醒事件不存在")
    ev.read_at = dt.datetime.utcnow()
    db.commit()
    return {"msg": "ok"}


@router.post("/events/read-all")
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    (db.query(AlertEvent)
     .filter(AlertEvent.user_id == user.id, AlertEvent.read_at.is_(None))
     .update({AlertEvent.read_at: dt.datetime.utcnow()}))
    db.commit()
    return {"msg": "ok"}


@router.post("/scan")
async def scan_now(admin: User = Depends(require_admin)):
    return await run_alert_scan()


# ── Notification channels (admin only) ──

def _channel_resp(ch: NotificationChannel) -> NotificationChannelResponse:
    try:
        cfg = json.loads(ch.config_json or "{}")
    except Exception:
        cfg = {}
    return NotificationChannelResponse(
        id=ch.id, name=ch.name, channel_type=ch.channel_type,
        webhook_url_masked=mask_webhook(cfg.get("webhook_url", "")),
        enabled=bool(ch.enabled), created_at=_fmt(ch.created_at),
    )


@router.get("/channels", response_model=list[NotificationChannelResponse])
def list_channels(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    rows = db.query(NotificationChannel).order_by(NotificationChannel.id).all()
    return [_channel_resp(c) for c in rows]


@router.post("/channels", response_model=NotificationChannelResponse)
def create_channel(
    req: NotificationChannelCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        url = validate_webhook(req.channel_type, req.webhook_url)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    ch = NotificationChannel(
        user_id=None, name=req.name.strip() or "企业微信", channel_type=req.channel_type,
        config_json=json.dumps({"webhook_url": url}, ensure_ascii=False),
        enabled=1 if req.enabled else 0,
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)
    log_action(db, admin.id, admin.username, "alert_create_channel", ch.name, ch.channel_type)
    return _channel_resp(ch)


@router.put("/channels/{channel_id}", response_model=NotificationChannelResponse)
def update_channel(
    channel_id: int,
    req: NotificationChannelUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    ch = db.query(NotificationChannel).filter(NotificationChannel.id == channel_id).first()
    if not ch:
        raise HTTPException(404, "通知渠道不存在")
    if req.name is not None:
        ch.name = req.name.strip() or ch.name
    if req.enabled is not None:
        ch.enabled = 1 if req.enabled else 0
    if req.webhook_url is not None:
        try:
            url = validate_webhook(ch.channel_type, req.webhook_url)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        ch.config_json = json.dumps({"webhook_url": url}, ensure_ascii=False)
    db.commit()
    db.refresh(ch)
    return _channel_resp(ch)


@router.delete("/channels/{channel_id}")
def delete_channel(
    channel_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    ch = db.query(NotificationChannel).filter(NotificationChannel.id == channel_id).first()
    if not ch:
        raise HTTPException(404, "通知渠道不存在")
    db.delete(ch)
    db.commit()
    log_action(db, admin.id, admin.username, "alert_delete_channel", ch.name, f"id={channel_id}")
    return {"msg": "deleted"}


@router.post("/channels/{channel_id}/test")
async def test_channel(
    channel_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    ch = db.query(NotificationChannel).filter(NotificationChannel.id == channel_id).first()
    if not ch:
        raise HTTPException(404, "通知渠道不存在")
    try:
        cfg = json.loads(ch.config_json or "{}")
    except Exception:
        cfg = {}
    res = await send_wecom(cfg.get("webhook_url", ""), "### 股票仪表盘\n> 企业微信通知测试成功")
    if not res.get("ok"):
        raise HTTPException(400, f"发送失败: {res.get('error', 'unknown')}")
    return {"ok": True}

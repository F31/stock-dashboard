"""Notification channel delivery (WeCom webhook for P0)."""
from __future__ import annotations

import logging
import re
from typing import Any

from services import http_client

logger = logging.getLogger(__name__)

_WECOM_PREFIX = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key="


def validate_webhook(channel_type: str, url: str) -> str:
    url = (url or "").strip()
    if channel_type != "wecom":
        raise ValueError("当前仅支持企业微信 webhook")
    if not url.startswith(_WECOM_PREFIX) or len(url) <= len(_WECOM_PREFIX) + 4:
        raise ValueError("企业微信 webhook 地址格式不正确")
    return url


def mask_webhook(url: str) -> str:
    if not url:
        return ""
    m = re.search(r"key=([^&]+)", url)
    if m:
        key = m.group(1)
        tail = key[-4:] if len(key) >= 4 else key
        return url.split("key=")[0] + "key=****" + tail
    return url[:30] + "****"


async def send_wecom(webhook_url: str, content: str) -> dict[str, Any]:
    """Send a markdown message to a WeCom group robot."""
    try:
        validate_webhook("wecom", webhook_url)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    # WeCom markdown limit is 4096 bytes; keep a safety margin.
    text = (content or "")[:3500]
    payload = {"msgtype": "markdown", "markdown": {"content": text}}
    try:
        client = await http_client.get_client()
        r = await client.post(webhook_url, json=payload, timeout=10)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code == 200 and data.get("errcode", 0) == 0:
            return {"ok": True}
        return {"ok": False, "error": f"HTTP {r.status_code} errcode={data.get('errcode')} {data.get('errmsg', '')}".strip()}
    except Exception as exc:
        logger.warning("WeCom notification failed: %s", exc)
        return {"ok": False, "error": str(exc)[:200]}


async def dispatch_alert(db, rule, message: str) -> list[dict[str, Any]]:
    """Send an alert to all enabled channels visible to the rule owner."""
    from models import NotificationChannel
    import json as _json

    channels = (db.query(NotificationChannel)
                .filter(NotificationChannel.enabled == 1)
                .filter((NotificationChannel.user_id.is_(None)) |
                        (NotificationChannel.user_id == rule.user_id))
                .all())
    if not channels:
        return []
    results = []
    for ch in channels:
        cfg = {}
        try:
            cfg = _json.loads(ch.config_json or "{}")
        except Exception:
            pass
        url = cfg.get("webhook_url", "")
        if ch.channel_type == "wecom":
            res = await send_wecom(url, message)
        else:
            res = {"ok": False, "error": f"unsupported channel {ch.channel_type}"}
        results.append({"channel_id": ch.id, "name": ch.name, **res})
    return results

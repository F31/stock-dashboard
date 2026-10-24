"""进程内请求指标：端点耗时/错误计数。

单 worker 部署下的轻量实现；多实例部署时应迁移到 Prometheus/Redis。
"""
import re
import time
import threading
from collections import defaultdict

_started_at = time.time()
_lock = threading.Lock()
_stats: dict = defaultdict(lambda: {"count": 0, "err": 0, "total_ms": 0.0})

_DIGITS = re.compile(r"\d+")


def normalize_path(path: str) -> str:
    """归一化路径中的数字 ID，避免指标 key 基数爆炸。"""
    return _DIGITS.sub(":n", path)


def record(path: str, status: int, duration_ms: float) -> None:
    with _lock:
        s = _stats[normalize_path(path)]
        s["count"] += 1
        if status >= 500:
            s["err"] += 1
        s["total_ms"] += duration_ms


def uptime() -> float:
    return time.time() - _started_at


def snapshot() -> dict:
    with _lock:
        endpoints = {
            p: {
                "count": s["count"],
                "errors": s["err"],
                "avg_ms": round(s["total_ms"] / s["count"], 1) if s["count"] else 0.0,
            }
            for p, s in sorted(_stats.items(), key=lambda kv: kv[1]["count"], reverse=True)
        }
    return {"uptime_s": round(uptime(), 1), "endpoints": endpoints}

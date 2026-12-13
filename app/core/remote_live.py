# -*- coding: utf-8 -*-
"""本站热价桥：从 SelfAiStation Serve（默认 :8765）读内存行情，不启面板 TdxClient。

环境变量：
  PANEL_V2_REMOTE_LIVE=http://127.0.0.1:8765
  PANEL_V2_LIVE_QUOTES=0   # 必须关，避免双客户端
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

logger = logging.getLogger("panel_v2.core.remote_live")
SH = ZoneInfo("Asia/Shanghai")


def remote_base() -> str | None:
    raw = (os.environ.get("PANEL_V2_REMOTE_LIVE") or "").strip()
    return raw.rstrip("/") if raw else None


def _http_json(url: str, timeout: float = 2.5) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _map_row(code: str, row: dict[str, Any]) -> dict[str, Any]:
    last = row.get("last")
    pre = row.get("pre_close")
    pct = row.get("pct")
    if pct is None and last is not None and pre not in (None, 0):
        pct = round((float(last) - float(pre)) / float(pre) * 100.0, 2)
    return {
        "code": code,
        "price": last,
        "pre_close": pre,
        "pct": pct,
        "change_pct": pct,
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "volume": row.get("volume_lots"),
        "amount": row.get("amount"),
        "quote_time": None,
        "asof": row.get("pulled_at"),
        "source": row.get("source") or "selfai:remote",
    }


def fetch_quotes_map(codes: Iterable[str] | None) -> dict[str, dict[str, Any]]:
    base = remote_base()
    if not base:
        return {}
    want = [str(c).strip().upper() for c in (codes or []) if str(c).strip()]
    if not want:
        return {}
    q = urllib.parse.urlencode({"codes": ",".join(want)})
    url = f"{base}/v1/quotes?{q}"
    try:
        body = _http_json(url)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
        logger.warning("remote_live fetch failed: %s", e)
        return {}
    raw = body.get("quotes") or {}
    out: dict[str, dict[str, Any]] = {}
    for code, row in raw.items():
        if isinstance(row, dict):
            out[str(code).upper()] = _map_row(str(code).upper(), row)
    return out


def live_snapshot_remote(
    codes: Iterable[str] | None = None,
    *,
    include_etf: bool = False,
    allow_fetch: bool = True,
    wait_s: float = 0.0,
    now: datetime | None = None,
    for_date: str | None = None,
) -> dict[str, Any]:
    del include_etf, allow_fetch, wait_s, for_date  # 热读本站内存；无历史 for_date
    cur = now or datetime.now(tz=SH)
    qmap = fetch_quotes_map(codes)
    return {
        "trade_date": cur.strftime("%Y%m%d"),
        "asof": cur.strftime("%Y-%m-%d %H:%M:%S"),
        "phase": "remote",
        "frozen_close": False,
        "source": "selfai:remote",
        "count": len(qmap),
        "quotes": qmap,
    }


def live_quotes_map_remote(
    codes: Iterable[str] | None = None,
    *,
    include_etf: bool = False,
    allow_fetch: bool = True,
    wait_s: float = 0.0,
    now: datetime | None = None,
    for_date: str | None = None,
) -> dict[str, dict[str, Any]]:
    del include_etf, allow_fetch, wait_s, now, for_date
    return fetch_quotes_map(codes)

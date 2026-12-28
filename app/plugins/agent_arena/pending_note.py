# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/pending_note.py · 单槽盘中顺路「捎句话」状态管理（零额外唤醒，零 import tools.*）。"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import secrets
from pathlib import Path
from typing import Any, Collection

from fastapi import APIRouter, HTTPException

from app.core import paths as _paths
from app.core.contract import atomic_write_json_file, exclusive_lock

MAX_PENDING_NOTE_LEN = 140
CLAIM_LEASE_SEC = 90
CLOSE_EXPIRE_HM = "15:05"
TZ_SH = _dt.timezone(_dt.timedelta(hours=8))
ACTIVE_NOTE_STATUSES: frozenset[str] = frozenset({"PENDING", "CLAIMED"})


def _to_sh_dt(now: _dt.datetime | None = None) -> _dt.datetime:
    if now is None:
        return _dt.datetime.now(TZ_SH)
    return now.astimezone(TZ_SH) if now.tzinfo is not None else now.replace(tzinfo=TZ_SH)


def _load_holidays_d8() -> frozenset[str]:
    p = Path(_paths.WS) / "engine" / "common" / "market_holidays.json"
    if not p.is_file():
        return frozenset()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    items: list[Any] = []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        for k in ("holidays", "dates", "market_holidays"):
            if isinstance(raw.get(k), list):
                items.extend(raw[k])
        if not items:
            items = list(raw.keys())
    return frozenset(s for it in items if len(s := "".join(c for c in str(it or "") if c.isdigit())[:8]) == 8)


def _is_trading_day(day: _dt.date, holidays: Collection[str]) -> bool:
    return day.weekday() < 5 and day.strftime("%Y%m%d") not in holidays


def _next_trading_day_d8(day: _dt.date, holidays: Collection[str]) -> str:
    for offset in range(1, 32):
        cand = day + _dt.timedelta(days=offset)
        if _is_trading_day(cand, holidays):
            return cand.strftime("%Y%m%d")
    cand = day + _dt.timedelta(days=1)
    while cand.weekday() >= 5:
        cand += _dt.timedelta(days=1)
    return cand.strftime("%Y%m%d")


def _parse_ts(raw: Any) -> _dt.datetime | None:
    s = str(raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return _dt.datetime.strptime(s[:19], fmt).replace(tzinfo=TZ_SH)
        except ValueError:
            continue
    try:
        dt = _dt.datetime.fromisoformat(s)
        return dt.astimezone(TZ_SH) if dt.tzinfo is not None else dt.replace(tzinfo=TZ_SH)
    except ValueError:
        return None


def is_pending_note_expired(
    doc: dict[str, Any],
    now_dt: _dt.datetime | None = None,
    *,
    holidays: Collection[str] | None = None,
) -> bool:
    """跨交易日收盘过期判定：前序交易日 15:05 前留下的盘中话在新交易日自动标 EXPIRED；盘后/周末留话顺延至下一交易日收盘。"""
    now_sh = _to_sh_dt(now_dt)
    now_d8 = now_sh.strftime("%Y%m%d")
    created_dt = _parse_ts(doc.get("created_at"))
    if created_dt is None:
        td = "".join(c for c in str(doc.get("trade_date") or "") if c.isdigit())[:8]
        return bool(td and now_d8 > td)
    c_d8 = created_dt.strftime("%Y%m%d")
    if now_d8 <= c_d8:
        return False
    hset = frozenset(holidays) if holidays is not None else _load_holidays_d8()
    if _is_trading_day(created_dt.date(), hset) and created_dt.strftime("%H:%M") < CLOSE_EXPIRE_HM:
        return True
    target_d8 = _next_trading_day_d8(created_dt.date(), hset)
    return now_d8 > target_d8


def pending_note_path(store: Any, agent_id: str) -> Path:
    return store.agent_dir(agent_id) / "pending_note.json"


def get_pending_note(
    store: Any,
    agent_id: str,
    *,
    now_dt: _dt.datetime | None = None,
    holidays: Collection[str] | None = None,
) -> dict[str, Any] | None:
    if not str(agent_id or "").strip():
        return None
    path = pending_note_path(store, agent_id)
    if not path.is_file():
        return None
    now_sh = _to_sh_dt(now_dt)
    doc = store.read_json_fn(path, None)
    if not isinstance(doc, dict) or not str(doc.get("text") or "").strip():
        return None
    status = str(doc.get("status") or "").upper()
    if status in ACTIVE_NOTE_STATUSES and is_pending_note_expired(doc, now_sh, holidays=holidays):
        with exclusive_lock(path):
            fresh = store.read_json_fn(path, None)
            if isinstance(fresh, dict) and str(fresh.get("status") or "").upper() in ACTIVE_NOTE_STATUSES:
                if is_pending_note_expired(fresh, now_sh, holidays=holidays):
                    fresh["status"] = "EXPIRED"
                    fresh["claimed_wake_id"] = None
                    fresh["claim_lease_until"] = None
                    atomic_write_json_file(path, fresh, indent=2)
                    return copy.deepcopy(fresh)
            return copy.deepcopy(fresh) if isinstance(fresh, dict) else None
    return copy.deepcopy(doc)


def set_pending_note(
    store: Any,
    agent_id: str,
    text: str,
    *,
    redact_fn: Any = None,
    now_dt: _dt.datetime | None = None,
) -> dict[str, Any]:
    seat = store.get_seat(agent_id)
    if seat is None:
        raise KeyError(f"席位不存在: {agent_id}")
    aid = seat["agent_id"]
    clean = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    if callable(redact_fn):
        clean = str(redact_fn(clean)).strip()
    if not clean:
        raise ValueError("捎话内容不能为空")
    if len(clean) > MAX_PENDING_NOTE_LEN:
        raise ValueError(f"捎话内容最多 {MAX_PENDING_NOTE_LEN} 字")
    now_sh = _to_sh_dt(now_dt)
    doc: dict[str, Any] = {
        "note_id": f"pn_{int(now_sh.timestamp() * 1000)}_{secrets.token_hex(3)}",
        "agent_id": aid,
        "text": clean,
        "created_at": now_sh.strftime("%Y-%m-%d %H:%M:%S"),
        "trade_date": now_sh.strftime("%Y%m%d"),
        "status": "PENDING",
        "claimed_wake_id": None,
        "claim_lease_until": None,
    }
    path = pending_note_path(store, aid)
    with exclusive_lock(path):
        atomic_write_json_file(path, doc, indent=2)
    return copy.deepcopy(doc)


def revoke_pending_note(store: Any, agent_id: str) -> bool:
    seat = store.get_seat(agent_id)
    if seat is None:
        raise KeyError(f"席位不存在: {agent_id}")
    path = pending_note_path(store, seat["agent_id"])
    with exclusive_lock(path):
        if not path.is_file():
            return False
        path.unlink(missing_ok=True)
        return True


def register_pending_note_routes(router: APIRouter, store: Any) -> None:
    @router.delete("/seats/{agent_id}/pending_note")
    def delete_pending_note(agent_id: str) -> dict[str, Any]:
        try:
            revoked = revoke_pending_note(store, agent_id)
            return {"ok": True, "agent_id": store.validate_id(agent_id), "revoked": revoked, "pending_note": None}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

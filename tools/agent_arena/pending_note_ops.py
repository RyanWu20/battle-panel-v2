# -*- coding: utf-8 -*-
"""tools/agent_arena/pending_note_ops.py · 网关侧单槽「捎句话」90s 租约回执、跨日过期与鱼干木鱼零泄漏过滤。"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import os
from pathlib import Path
from typing import Any, Collection

from tools.agent_arena.panel_client import normalize_ts_code
from tools.agent_arena.storage import (
    ArenaStorage,
    TZ_SH,
    atomic_write_json,
    exclusive_lock,
    now_sh,
    now_str,
    read_json_safe,
    read_jsonl_safe,
)
from tools.agent_arena.trade_calendar import is_trading_day, next_trading_day_d8

CLAIM_LEASE_SEC = 90
CLOSE_EXPIRE_HM = "15:05"
ACTIVE_NOTE_STATUSES: frozenset[str] = frozenset({"PENDING", "CLAIMED"})
TOY_COACH_KINDS: frozenset[str] = frozenset({"gem", "mistake"})
TOY_COACH_STAMPS: frozenset[str] = frozenset({"fish_gem", "woodfish_mistake"})


def _to_sh_dt(now: _dt.datetime | None = None) -> _dt.datetime:
    if now is None:
        return now_sh()
    return now.astimezone(TZ_SH) if now.tzinfo is not None else now.replace(tzinfo=TZ_SH)


def _parse_sh_ts(raw: Any) -> _dt.datetime | None:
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


def pending_note_path(storage: ArenaStorage, agent_id: str) -> Path:
    return storage.agent_dir(agent_id) / "pending_note.json"


def has_active_replay_campaign(storage: ArenaStorage, seat: dict[str, Any]) -> bool:
    rid = str(seat.get("active_replay_uid") or "").strip()
    if not rid:
        return False
    aid = str(seat.get("agent_id") or "").strip()
    if not aid:
        return False
    rc = storage.get_replay_campaign(aid, rid)
    return isinstance(rc, dict) and str(rc.get("status") or "ACTIVE").upper() == "ACTIVE"


def is_pending_note_expired(
    doc: dict[str, Any],
    now_dt: _dt.datetime | None = None,
    *,
    holidays: Collection[str] | None = None,
) -> bool:
    dt = _to_sh_dt(now_dt)
    now_d8 = dt.strftime("%Y%m%d")
    created_dt = _parse_sh_ts(doc.get("created_at"))
    if created_dt is None:
        td = "".join(c for c in str(doc.get("trade_date") or "") if c.isdigit())[:8]
        return bool(td and now_d8 > td)
    c_d8 = created_dt.strftime("%Y%m%d")
    if now_d8 <= c_d8:
        return False
    if is_trading_day(created_dt.date(), holidays=holidays, today_override=dt.date()) and created_dt.strftime("%H:%M") < CLOSE_EXPIRE_HM:
        return True
    target_d8 = next_trading_day_d8(created_dt.date(), holidays=holidays)
    return now_d8 > target_d8


def claim_pending_note(
    storage: ArenaStorage,
    agent_id: str,
    wake_id: str,
    now_dt: _dt.datetime | None = None,
    *,
    lease_sec: int = CLAIM_LEASE_SEC,
    holidays: Collection[str] | None = None,
) -> dict[str, Any] | None:
    """实盘唤醒包构建前认领单槽捎话（90s 租约 + 跨日收盘自动过期）。"""
    path = pending_note_path(storage, agent_id)
    if not path.is_file():
        return None
    dt = _to_sh_dt(now_dt)
    with exclusive_lock(path):
        doc = read_json_safe(path, None)
        if not isinstance(doc, dict) or not str(doc.get("text") or "").strip():
            return None
        status = str(doc.get("status") or "").upper()
        if status not in ACTIVE_NOTE_STATUSES:
            return None
        if is_pending_note_expired(doc, dt, holidays=holidays):
            doc["status"] = "EXPIRED"
            doc["claimed_wake_id"] = None
            doc["claim_lease_until"] = None
            atomic_write_json(path, doc)
            return None
        if status == "CLAIMED":
            lease_dt = _parse_sh_ts(doc.get("claim_lease_until"))
            if lease_dt is not None and dt < lease_dt:
                return None
        lease_until = (dt + _dt.timedelta(seconds=max(1, int(lease_sec)))).strftime("%Y-%m-%d %H:%M:%S")
        doc["status"] = "CLAIMED"
        doc["claimed_wake_id"] = str(wake_id or "")
        doc["claim_lease_until"] = lease_until
        atomic_write_json(path, doc)
        return copy.deepcopy(doc)


def ack_pending_note(
    storage: ArenaStorage,
    agent_id: str,
    *,
    note_id: str,
    wake_id: str,
    now_dt: _dt.datetime | None = None,
) -> bool:
    """仅当唤醒真实送达后，按 (note_id, wake_id) 精确确认 DELIVERED（绝不误覆盖唤醒期间新捎话）。"""
    if not note_id or not wake_id:
        return False
    path = pending_note_path(storage, agent_id)
    if not path.is_file():
        return False
    dt = _to_sh_dt(now_dt)
    with exclusive_lock(path):
        doc = read_json_safe(path, None)
        if not isinstance(doc, dict):
            return False
        if (
            str(doc.get("status") or "").upper() != "CLAIMED"
            or str(doc.get("note_id") or "") != str(note_id)
            or str(doc.get("claimed_wake_id") or "") != str(wake_id)
        ):
            return False
        doc["status"] = "DELIVERED"
        doc["delivered_at"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        doc["claim_lease_until"] = None
        atomic_write_json(path, doc)
        return True


def is_toy_reaction_coaching(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    kind = str(row.get("kind") or row.get("type") or "").strip().lower()
    stamp = str(row.get("stamp") or "").strip().lower()
    return kind in TOY_COACH_KINDS or stamp in TOY_COACH_STAMPS


def read_agent_coaching_filtered(
    storage: ArenaStorage,
    agent_id: str,
    *,
    unread_only: bool = True,
    mark_read: bool = False,
    limit: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """智能体侧读取 coaching 队列：100% 物理剥离所有 gem/mistake 鱼干木鱼记录，零 Token 污染。"""
    path = storage.coaching_path(agent_id)
    if not path.is_file():
        return [], 0
    with storage._tlock, exclusive_lock(path):
        rows = read_jsonl_safe(path)
        visible_rows = [r for r in rows if not is_toy_reaction_coaching(r)]
        unread_cnt = sum(1 for r in visible_rows if not r.get("read"))
        selected = [r for r in visible_rows if (not unread_only or not r.get("read"))]
        if limit > 0:
            selected = selected[-int(limit):]
        if mark_read and selected:
            sel_ids = {str(r.get("id") or "") for r in selected if r.get("id")}
            changed = False
            for r in rows:
                if is_toy_reaction_coaching(r):
                    continue
                if not r.get("read") and (not sel_ids or str(r.get("id") or "") in sel_ids):
                    r["read"] = True
                    r["read_at"] = now_str()
                    changed = True
            if changed:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.parent / f"{path.name}.{os.getpid()}.tmp"
                tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
                os.replace(tmp, path)
            unread_cnt = sum(1 for r in rows if not is_toy_reaction_coaching(r) and not r.get("read"))
        return copy.deepcopy(selected), unread_cnt


def collect_wake_focus_codes(storage: ArenaStorage, aid: str, positions: list[dict[str, Any]]) -> list[str]:
    codes: list[str] = []
    for p in positions:
        if isinstance(p, dict) and (c := normalize_ts_code(str(p.get("ts_code") or ""))):
            codes.append(c)
    for row in read_jsonl_safe(storage.agent_dir(aid) / "journal.jsonl")[-2:]:
        for call in (row.get("tomorrow_calls") or []):
            if isinstance(call, dict) and (c := normalize_ts_code(str(call.get("symbol") or call.get("ts_code") or ""))):
                codes.append(c)
    deb = read_json_safe(storage.agent_dir(aid) / "latest_debrief.json", None)
    if isinstance(deb, dict):
        for fs in (deb.get("focus_stocks") or []):
            tok = str(fs.get("ts_code") or fs.get("code") or "") if isinstance(fs, dict) else str(fs or "").split()[0]
            if c := normalize_ts_code(tok):
                codes.append(c)
    return list(dict.fromkeys(codes))[:6]


def extract_wake_attach_extras(brief: dict[str, Any], sections: set[str]) -> dict[str, str]:
    extras: dict[str, str] = {}
    if "news" in sections:
        n_items = ((brief.get("news") or {}).get("items") or []) if isinstance(brief.get("news"), dict) else []
        titles = [str(x.get("title") or x.get("title_show") or "")[:36] for x in n_items[-3:] if isinstance(x, dict)]
        if titles:
            extras["news"] = " | ".join(titles)
    if "chips" in sections and isinstance(brief.get("chips"), dict) and brief["chips"].get("asof"):
        ch = brief["chips"]
        extras["chips"] = f"asof={ch.get('asof')} total_v={ch.get('total_v')} max_v={ch.get('max_v')}"
    if "f10" in sections and isinstance(brief.get("f10"), dict):
        f10 = brief["f10"]
        extras["f10"] = f"PE={f10.get('pe_ttm')} PB={f10.get('pb_mrq')} ROE={f10.get('roe')} 板块={f10.get('sector')}"
    return extras

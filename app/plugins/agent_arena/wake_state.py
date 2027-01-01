# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/wake_state.py · 面板侧重发密钥原子五连清场、本地唤醒端口人工批准与 5 态零黑话连接摘要（零 import tools.*）。"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.contract import atomic_write_json_file, exclusive_lock

BLOCKED_WAKE_PORTS: frozenset[int] = frozenset({8810, 8819, 8787, 10808, 10809})


def compute_approval_fingerprint(agent_id: str, token_hash: str, url_origin: str) -> str:
    raw = f"{str(agent_id or '').strip().lower()}|{str(token_hash or '').strip()}|{str(url_origin or '').strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def derive_connection_summary(seat: dict[str, Any] | None) -> dict[str, Any]:
    """派生 5 态零工程黑话连接摘要（实时直连 / 自动巡检中 / 留言模式 / 等待新家报到 / 连接中断）。"""
    s = seat if isinstance(seat, dict) else {}
    status = str(s.get("status") or "PENDING_CHECKIN").upper()
    bs = s.get("bound_session") if isinstance(s.get("bound_session"), dict) else {}
    wc = s.get("wake_contract") if isinstance(s.get("wake_contract"), dict) else {}
    bs_state = str(bs.get("state") or "").upper()
    wc_state = str(wc.get("state") or "").upper()
    approval = str(wc.get("approval_state") or "APPROVED").upper()
    eff_mode = str(wc.get("effective_mode") or wc.get("mode") or ("http" if bs.get("session_id") else "inbox")).lower()
    rot_ep = int(s.get("last_rotated_epoch") or 0)
    cur_ep = int(s.get("session_epoch") or 0)

    if bs_state == "LOST" or wc_state == "LOST":
        return {
            "state": "LOST", "conn_mode": "lost", "short_label": "连接中断",
            "host": str(bs.get("host") or wc.get("host") or ""), "host_label": str(bs.get("host_label") or wc.get("host_label") or ""),
            "agent_name": str(bs.get("agent_name") or bs.get("agent_id") or wc.get("agent_name") or ""),
            "session_id": str(bs.get("session_id") or wc.get("session_id") or ""),
            "approval_pending": False, "label": "⚠️ 连接中断 · 和刚才的对话失联啦，点我复制接续指令重连",
        }
    if status == "PENDING_CHECKIN":
        is_mig = rot_ep >= 1 or cur_ep >= 1
        lbl = "⏳ 等待新家报到" if is_mig else "⏳ 等待首次报到"
        return {
            "state": "PENDING_CHECKIN", "conn_mode": "pending_checkin", "short_label": "等待新家报到" if is_mig else "等待首次报到",
            "host": "", "host_label": "", "agent_name": "", "session_id": "",
            "approval_pending": False, "label": lbl,
        }
    if approval == "PENDING_APPROVAL":
        return {
            "state": "INBOX", "conn_mode": "inbox", "short_label": "留言模式",
            "host": str(wc.get("host") or ""), "host_label": str(wc.get("host_label") or "自定义本机助手"),
            "agent_name": str(wc.get("agent_name") or ""), "session_id": "",
            "approval_pending": True,
            "approval_prompt": "检测到自定义本地唤醒通道，当前已保护为留言模式；确认安全后可一键批准开启实时直连。",
            "label": "💬 留言模式（待批准本地唤醒通道）",
        }
    if bs.get("session_id") and eff_mode in ("http", "cli"):
        h_lbl = str(bs.get("host_label") or wc.get("host_label") or bs.get("host") or "本机助手")
        a_lbl = str(bs.get("agent_name") or bs.get("agent_id") or "").strip()
        who = f"{h_lbl} · {a_lbl}" if a_lbl and a_lbl != h_lbl else h_lbl
        return {
            "state": "BOUND", "conn_mode": "push", "short_label": "实时直连",
            "host": str(bs.get("host") or wc.get("host") or ""), "host_label": h_lbl, "agent_name": a_lbl,
            "session_id": str(bs.get("session_id") or ""), "session_title": str(bs.get("session_title") or ""),
            "approval_pending": False, "label": f"🟢 实时直连（{who}）",
        }
    if eff_mode == "poll":
        h_lbl = str(wc.get("host_label") or wc.get("host") or "巡检助手")
        return {
            "state": "POLLING", "conn_mode": "poll", "short_label": "自动巡检中",
            "host": str(wc.get("host") or "poll"), "host_label": h_lbl, "agent_name": str(wc.get("agent_name") or ""),
            "session_id": str(wc.get("session_id") or ""), "approval_pending": False,
            "label": f"🔵 自动巡检中（{h_lbl}）" if h_lbl else "🔵 自动巡检中",
        }
    return {
        "state": "INBOX", "conn_mode": "inbox", "short_label": "留言模式",
        "host": "", "host_label": "", "agent_name": "", "session_id": "",
        "approval_pending": False, "label": "💬 留言模式",
    }


def scrub_seat_artifacts_on_token_change(store: Any, agent_id: str, new_epoch: int, ts_now: str) -> None:
    """防线 4：取消 companion_queue 旧代次排队项并回收 pending_note 未完成 CLAIMED 租约回 PENDING。"""
    aid = store.validate_id(agent_id)
    q_path = Path(store.base_dir) / "companion_queue.jsonl"
    if q_path.is_file():
        with store._tlock, exclusive_lock(q_path):
            rows = store.read_jsonl_fn(q_path) if hasattr(store, "read_jsonl_fn") else []
            changed = False
            for r in rows:
                if str(r.get("agent_id") or "").lower() == aid and str(r.get("status") or "").upper() in ("QUEUED", "BUSY_RETRY", "LEASED"):
                    r["status"] = "CANCELLED"
                    r["reason"] = "token_rotated"
                    r["cancelled_epoch"] = new_epoch
                    r["updated_at"] = ts_now
                    r["feedback"] = "密钥已重发，旧对话排队请求已自动取消"
                    changed = True
            if changed:
                text = "".join(json.dumps(store.redact_fn(r), ensure_ascii=False) + "\n" for r in rows)
                atomic_write_json_file(q_path, text)

    st_path = store.agent_dir(aid) / "companion_status.json"
    if st_path.is_file():
        with store._tlock, exclusive_lock(st_path):
            st_doc = store.read_json_fn(st_path, None)
            if isinstance(st_doc, dict) and str(st_doc.get("status") or "").upper() in ("QUEUED", "BUSY_RETRY", "LEASED", "DELIVERED"):
                st_doc["status"] = "CANCELLED"
                st_doc["reason"] = "token_rotated"
                st_doc["updated_at"] = ts_now
                st_doc["feedback"] = "已重发密钥切换新家，旧请求已自动取消"
                atomic_write_json_file(st_path, store.redact_fn(st_doc), indent=2)

    pn_path = store.pending_note_path(aid)
    if pn_path.is_file():
        with store._tlock, exclusive_lock(pn_path):
            pdoc = store.read_json_fn(pn_path, None)
            if isinstance(pdoc, dict) and str(pdoc.get("status") or "").upper() == "CLAIMED":
                pdoc["status"] = "PENDING"
                pdoc["claimed_at"] = ""
                pdoc["claim_wake_id"] = ""
                pdoc["updated_at"] = ts_now
                atomic_write_json_file(pn_path, store.redact_fn(pdoc), indent=2)


def revoke_or_rotate_seat_token(
    store: Any, agent_id: str, *, rotate: bool = False, extra_skins_fn: Any = None,
) -> tuple[dict[str, Any], str | None, str | None]:
    """防线 4 & 防线 7：原子五连清场（代次+1、清绑定/唤醒契约、取消旧队列、回收留言租约），老席位走换家专版指令。"""
    aid = store.validate_id(agent_id)
    new_tok = store.gen_token_fn() if rotate else None
    new_hash = store.hash_token_fn(new_tok) if new_tok else ""
    ts = store.now_ts()
    is_veteran = False
    new_ep = 1

    with store._tlock, exclusive_lock(store.registry_path):
        reg = store._load_registry_unlocked()
        seat = reg["agents"].get(aid)
        if not isinstance(seat, dict):
            raise KeyError(f"席位不存在: {aid}")
        prev_ep = int(seat.get("session_epoch") or 0)
        prev_rot = int(seat.get("last_rotated_epoch") or 0)
        is_veteran = bool(seat.get("client_type")) or bool(seat.get("last_seen_at")) or (prev_ep >= 1 and prev_rot == 0)
        new_ep = prev_ep + 1
        seat["session_epoch"] = new_ep
        seat["last_rotated_epoch"] = new_ep
        seat["token_hash"] = new_hash
        seat["revoked_at"] = ts
        seat["status"] = "PENDING_CHECKIN" if rotate else "PAUSED"
        seat["bound_session"] = None
        seat["wake_contract"] = None
        seat["wake_target"] = None
        seat["wake_transport"] = "inbox_only"
        seat.pop("approved_wake_fingerprint", None)
        seat.pop("approved_wake_origin", None)
        reg["updated_at"] = ts
        atomic_write_json_file(store.registry_path, reg, indent=2)

    scrub_seat_artifacts_on_token_change(store, aid, new_ep, ts)
    all_seats = store.list_seats()
    pub = next((s for s in all_seats if s["agent_id"] == aid), None)
    assert pub is not None
    prompt = None
    if new_tok:
        if is_veteran:
            prompt = store.render_migration_fn(pub, new_tok, mcp_port=store.mcp_port, base_dir=store.base_dir)
        else:
            extra_skins = (extra_skins_fn(store).get("skins") or []) if callable(extra_skins_fn) else []
            prompt = store.render_invite_fn(pub, new_tok, mcp_port=store.mcp_port, existing_seats=all_seats, extra_skins=extra_skins, base_dir=store.base_dir)
    return pub, new_tok, prompt


def approve_seat_wake_target(store: Any, agent_id: str) -> dict[str, Any]:
    """防线 2：人工批准自定义 127.0.0.1 陌生唤醒端口（绑定 agent_id + token_hash + url_origin）。"""
    aid = store.validate_id(agent_id)
    ts = store.now_ts()
    with store._tlock, exclusive_lock(store.registry_path):
        reg = store._load_registry_unlocked()
        seat = reg["agents"].get(aid)
        if not isinstance(seat, dict):
            raise KeyError(f"席位不存在: {aid}")
        wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else None
        if not isinstance(wc, dict) or str(wc.get("mode") or "").lower() not in ("http", "cli"):
            raise ValueError("当前席位没有待批准的本地唤醒通道")
        mode = str(wc.get("mode") or "").lower()
        ep, sid = int(seat.get("session_epoch") or 1), str(wc.get("session_id") or "").strip()
        wc.update({"approval_state": "APPROVED", "pending_origin": "", "effective_mode": mode, "state": "BOUND", "binding_source": "manual", "auto_wake_enabled": True, "updated_at": ts})
        if mode == "http":
            origin = str(wc.get("pending_origin") or wc.get("url_origin") or wc.get("base_url") or "").strip()
            parsed = urlparse(origin)
            port = parsed.port
            if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or port is None or not (1024 <= int(port) <= 65535) or int(port) in BLOCKED_WAKE_PORTS:
                raise ValueError("该唤醒通道不符合本机安全规范，无法批准")
            clean_origin = f"http://127.0.0.1:{int(port)}"
            wc["url_origin"], wc["base_url"] = clean_origin, clean_origin
            sid = sid or f"http_{int(port)}"
            seat["approved_wake_fingerprint"] = compute_approval_fingerprint(aid, str(seat.get("token_hash") or ""), clean_origin)
            seat["approved_wake_origin"] = clean_origin
        seat["wake_contract"] = wc
        seat["bound_session"] = {
            "host": str(wc.get("host") or mode), "host_label": str(wc.get("host_label") or "本机助手"),
            "agent_id": str(wc.get("agent_id") or aid), "agent_name": str(wc.get("agent_name") or seat.get("name") or aid),
            "session_id": sid, "session_path": str(wc.get("session_path") or ""), "session_title": str(wc.get("session_title") or ""),
            "cwd": str(wc.get("cwd") or ""), "state": "BOUND", "binding_source": "manual",
            "auto_wake_enabled": True, "epoch": ep, "mode": mode, "bound_at": ts,
        }
        seat["wake_transport"] = "bound_session"
        reg["updated_at"] = ts
        atomic_write_json_file(store.registry_path, reg, indent=2)
    pub = store.get_seat(aid)
    return {"ok": True, "agent_id": aid, "approved": True, "seat": pub}


def dispatch_campaign_notice(store: Any, agent_id: str, summary: str, wake_prompt: str) -> dict[str, Any]:
    aid = store.validate_id(agent_id)
    return store._append_jsonl_locked(store.wake_inbox_path(aid), {
        "id": f"wk_camp_{int(time.time() * 1000)}", "ts": store.now_ts(), "read": False,
        "rule_id": "campaign_exam_assign", "rule_type": "campaign_exam", "ts_code": "",
        "summary": str(summary or "主人已下发全景模拟战役开考指令")[:240], "wake_prompt": str(wake_prompt or ""),
    })

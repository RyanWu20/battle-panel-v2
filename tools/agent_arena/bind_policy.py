# -*- coding: utf-8 -*-
"""tools/agent_arena/bind_policy.py · 默认拒绝、按会话 ARENA-BIND/通用契约握手授权、代次校验与 1:1 防撞锁策略。"""
from __future__ import annotations

from typing import Any

from tools.agent_arena.storage import ArenaStorage

EMERGENCY_BLOCKED_HANA_AGENTS: frozenset[str] = frozenset()
VERIFIED_BIND_SOURCES: frozenset[str] = frozenset({"bind_tag", "manual", "provisioned", "probe_env"})


def is_binding_eligible(seat: dict[str, Any], bound: dict[str, Any] | None = None) -> tuple[bool, str]:
    wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else None
    if isinstance(wc, dict) and str(wc.get("approval_state") or "").upper() == "PENDING_APPROVAL":
        return False, "pending_port_approval"

    bs = bound if isinstance(bound, dict) else (seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {})
    if not isinstance(bs, dict) or not str(bs.get("session_id") or "").strip():
        return False, "no_bound_session"
    if str(bs.get("state") or "BOUND").upper() == "LOST":
        return False, "bound_session_lost"

    rot_ep = int(seat.get("last_rotated_epoch") or 0)
    bs_ep = int(bs.get("epoch") or (wc.get("epoch") if isinstance(wc, dict) else 0) or 0)
    if rot_ep > 0 and bs_ep > 0 and bs_ep < rot_ep:
        return False, "epoch_superseded"

    src = str(bs.get("binding_source") or "legacy_unverified").strip().lower()
    raw_enabled = bs.get("auto_wake_enabled")
    enabled = raw_enabled if isinstance(raw_enabled, bool) else (src in VERIFIED_BIND_SOURCES)
    if src not in VERIFIED_BIND_SOURCES:
        return False, "binding_unverified"
    if not enabled:
        return False, "wake_disabled"
    haid = str(bs.get("agent_id") or "").strip().lower()
    if haid and haid in EMERGENCY_BLOCKED_HANA_AGENTS:
        return False, f"blocked_hana_agent:{haid}"
    return True, "ok"


def is_contract_deliverable(seat: dict[str, Any], contract: dict[str, Any] | None = None) -> tuple[bool, str]:
    wc = contract if isinstance(contract, dict) else (seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else None)
    if isinstance(wc, dict):
        if str(wc.get("approval_state") or "").upper() == "PENDING_APPROVAL":
            return False, "pending_port_approval"
        eff_m = str(wc.get("effective_mode") or wc.get("mode") or "inbox").lower()
        if eff_m == "inbox":
            return True, "inbox"
        if eff_m == "poll":
            return True, "poll"
        if str(wc.get("state") or "").upper() == "LOST":
            return False, "bound_session_lost"
    return is_binding_eligible(seat, seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else None)


def check_session_collision(
    storage: ArenaStorage,
    agent_id: str,
    session_id: str,
    *,
    host: str = "",
) -> str | None:
    aid = str(agent_id or "").strip().lower()
    sid = str(session_id or "").strip()
    h_norm = str(host or "").strip().lower()
    if not sid:
        return None
    for s in storage.list_seats() or []:
        if not isinstance(s, dict):
            continue
        other = str(s.get("agent_id") or "").strip().lower()
        if not other or other == aid or str(s.get("status") or "") == "PAUSED":
            continue
        obs = s.get("bound_session") if isinstance(s.get("bound_session"), dict) else {}
        if str(obs.get("state") or "BOUND").upper() == "LOST":
            continue
        other_sid = str(obs.get("session_id") or "").strip()
        other_host = str(obs.get("host") or "").strip().lower()
        if other_sid == sid and (not h_norm or not other_host or other_host == h_norm):
            return other
    return None


def record_wake_result(storage: ArenaStorage, agent_id: str, status: str, reason_code: str, now_s: str) -> None:
    def _mut(s: dict[str, Any]) -> None:
        rec = {"status": status, "reason_code": reason_code, "at": now_s}
        bs = s.get("bound_session")
        if isinstance(bs, dict):
            bs["last_wake_result"] = rec
        wc = s.get("wake_contract")
        if isinstance(wc, dict):
            wc["last_wake_result"] = rec

    storage.mutate_seat(agent_id, _mut)

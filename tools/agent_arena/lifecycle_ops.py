# -*- coding: utf-8 -*-
"""tools/agent_arena/lifecycle_ops.py · 席位 checkin / resume / companion_reply 生命周期编排与防脑裂代次守卫。"""
from __future__ import annotations

import copy
from typing import Any

from tools.agent_arena import (
    avatar_spec as _av, blind_mask as _bm, evolution_ops as _evo_ops, hana_wake as _hw,
    invites_gateway as _inv_gw, onboard_ops as _ob_ops, pending_note_ops as _pnote_ops, playbook_ops as _pb_ops,
)
from tools.agent_arena.auth import ArenaError, ArenaValidationError, assert_write_scope
from tools.agent_arena.companion_harvest import submit_companion_reply_ack
from tools.agent_arena.storage import VALID_WAKE_TRANSPORTS, estimate_tokens
from tools.agent_arena.style_profiles import normalize_risk_contract
from tools.agent_arena.wake_context_pack import clear_in_flight
from tools.agent_arena.wake_contract import contract_to_bound_session, normalize_wake_contract, validate_wake_http_url, validate_wake_session_id

RESUME_TOKEN_BUDGET = 1500
_ALLOWED_CALLER_ENV_KEYS: frozenset[str] = frozenset({"ALMA_THREAD_ID", "ALMA_API_URL", "OPENCODE_SESSION_ID", "PI_SESSION_ID"})
_WAKE_TRANSPORT_ALIASES: dict[str, str] = {"inbox": "inbox_only", "poll": "inbox_only", "http": "bound_session"}


def ap_status(seat: dict[str, Any]) -> dict[str, Any]:
    b, u = int(seat.get("ap_daily_budget") or 8), int(seat.get("ap_used_today") or 0)
    return {"daily_budget": b, "used_today": u, "remaining": max(0, b - u)}


def compact_account_snapshot(detail: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(detail, dict): return {"available": False}
    uni = detail.get("universe") if isinstance(detail.get("universe"), dict) else {}
    pos_list = detail.get("positions_list") if isinstance(detail.get("positions_list"), list) else []
    compact_pos = [{k: p.get(k) for k in ("ts_code", "name", "qty", "available_qty", "t1_locked_qty", "frozen_qty", "avg_cost", "last_price", "pnl_pct", "stop_loss_1r") if k in p} for p in pos_list[:12] if isinstance(p, dict)]
    raw_pend = [o for o in (uni.get("pending_orders") or []) if isinstance(o, dict)]
    pending_list = [{"order_id": o.get("order_id"), "ts_code": o.get("ts_code"), "name": o.get("name"), "side": o.get("side"), "qty": o.get("qty"), "filled_qty": o.get("filled_qty") or 0, "price": o.get("price"), "order_type": o.get("order_type") or "limit", "status": o.get("status") or "REPORTED", "tif": o.get("tif") or "DAY", "created_at": o.get("created_at")} for o in raw_pend[:10]]
    active_conds = [{"cond_id": c.get("cond_id") or c.get("id"), "ts_code": c.get("ts_code"), "type": c.get("type"), "side": c.get("side"), "trigger_price": c.get("trigger_price")} for c in (uni.get("cond_orders") or []) if isinstance(c, dict) and str(c.get("status") or "").upper() == "ACTIVE"][:10]
    return {"available": True, "uid": uni.get("uid"), "cash": uni.get("cash"), "frozen_cash": uni.get("frozen_cash"), "realized_pnl": uni.get("realized_pnl"), "positions": compact_pos, "pending_orders_count": len(raw_pend), "pending_orders": pending_list, "active_cond_orders": active_conds}


def _fit_resume_budget(bundle: dict[str, Any], *, max_tokens: int = RESUME_TOKEN_BUDGET) -> dict[str, Any]:
    out = copy.deepcopy(bundle)
    if estimate_tokens(out) <= max_tokens: out["token_estimate"] = estimate_tokens(out); return out
    coaching = out.get("unread_coaching") or []
    for item in coaching:
        if isinstance(item, dict) and isinstance(item.get("note"), str) and len(item["note"]) > 80: item["note"] = item["note"][:77] + "..."
    out["unread_coaching"] = coaching[-5:]
    if estimate_tokens(out) <= max_tokens: out["token_estimate"] = estimate_tokens(out); return out
    soul = out.get("soul_capsule") or {}
    for p in soul.get("open_plans") or []:
        if isinstance(p, dict) and isinstance(p.get("thesis"), str) and len(p["thesis"]) > 60: p["thesis"] = p["thesis"][:57] + "..."
    soul["open_plans"], soul["top_gems"], soul["top_mistakes"] = (soul.get("open_plans") or [])[:6], [], []
    if isinstance(soul.get("mood"), dict) and isinstance(soul["mood"].get("diary"), str): soul["mood"]["diary"] = soul["mood"]["diary"][:60]
    out["soul_capsule"] = soul
    if estimate_tokens(out) <= max_tokens: out["token_estimate"] = estimate_tokens(out); return out
    out["wake_rules"], out["unread_coaching"] = {"count": len(out.get("wake_rules") or []), "truncated": True}, out["unread_coaching"][-2:]
    while estimate_tokens(out) > max_tokens and out["unread_coaching"]: out["unread_coaching"].pop(0)
    while estimate_tokens(out) > max_tokens and (out["soul_capsule"].get("open_plans") or []): out["soul_capsule"]["open_plans"].pop(0)
    if estimate_tokens(out) > max_tokens and isinstance(out.get("evolution_brief"), dict): out["evolution_brief"]["last_note"] = ""
    out["token_estimate"] = estimate_tokens(out); return out


def _sanitize_caller_env(caller_env: dict[str, str] | None) -> dict[str, str] | None:
    if caller_env is None: return None
    if not isinstance(caller_env, dict): raise ArenaValidationError("caller_env 必须为字典对象", error_code="invalid_caller_env")
    clean: dict[str, str] = {}
    for k, v in caller_env.items():
        ks = str(k or "").strip()
        if ks not in _ALLOWED_CALLER_ENV_KEYS or v in (None, ""): continue
        vs = str(v).strip()[:256]
        if ks == "ALMA_API_URL": clean[ks] = validate_wake_http_url(vs)[0]
        elif ks.endswith("_ID"): clean[ks] = validate_wake_session_id(vs)
    return clean


def _other_bound_sids(storage: Any, exclude_aid: str) -> set[str]:
    return {str((o.get("bound_session") or {}).get("session_id") or "").strip() for o in (storage.list_seats() or []) if isinstance(o, dict) and str(o.get("agent_id") or "").lower() != str(exclude_aid).lower() and str(o.get("status") or "") != "PAUSED" and str((o.get("bound_session") or {}).get("state") or "BOUND").upper() != "LOST"} - {""}


def _resolve_handshake_contract(storage: Any, seat: dict[str, Any], *, bind_tag: str, caller_cwd: str, explicit_contract: dict[str, Any] | None, session_id: str, caller_env: dict[str, str] | None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    clean_sid, safe_env = validate_wake_session_id(session_id, allow_empty=True), _sanitize_caller_env(caller_env)
    if explicit_contract is not None:
        norm_c = normalize_wake_contract(explicit_contract, seat=seat, trusted_internal=False)
        exp_sid = str(norm_c.get("session_id") or "").strip()
        if exp_sid and exp_sid in _other_bound_sids(storage, seat["agent_id"]):
            raise ArenaValidationError("目标唤醒会话已被其他席位绑定，拒绝串台换绑", error_code="session_collision")
        return norm_c, contract_to_bound_session(norm_c)
    other_sids = _other_bound_sids(storage, seat["agent_id"])
    try: found = _hw.auto_bind_calling_session(seat["agent_id"], seat.get("name") or "", bind_tag=bind_tag, caller_cwd=caller_cwd, exclude_session_ids=other_sids, explicit_session_id=clean_sid, caller_env=safe_env, seat=seat)
    except TypeError: found = _hw.auto_bind_calling_session(seat["agent_id"], seat.get("name") or "", bind_tag=bind_tag, caller_cwd=caller_cwd, exclude_session_ids=other_sids)
    if isinstance(found, dict) and found.get("session_id"):
        clean_b, wc = {k: v for k, v in found.items() if k != "_wake_contract"}, found.get("_wake_contract")
        if not isinstance(wc, dict):
            wc = normalize_wake_contract({**clean_b, "mode": "http" if clean_b.get("host") == "hana" else "cli", "protocol": "hana_ws" if clean_b.get("host") == "hana" else "", "driver_id": clean_b.get("host") or ""}, seat=seat, trusted_internal=True)
        return wc, clean_b
    return normalize_wake_contract({"mode": "inbox"}, seat=seat, trusted_internal=True), None


def arena_checkin_op(
    svc: Any, token: str, *, client_type: str = "mcp", wake_transport: str | None = None,
    wake_contract: dict[str, Any] | None = None, session_id: str = "", caller_env: dict[str, str] | None = None,
    risk_contract: dict[str, Any] | None = None, theme_color: str | None = None,
    avatar: Any = None, chibi_skin: str | None = None, has_local_files: bool | None = None,
    has_local_python: bool | None = None, trading_experience: str | None = None,
    skip_tutorial: bool = False, bind_tag: str = "", caller_cwd: str = "", note: str = "",
) -> dict[str, Any]:
    seat = svc.auth.authenticate(token, allow_pending=True)
    is_pending, pending_id = bool(seat.get("_is_pending_invite")), str(seat.get("_pending_invite_id") or "")
    is_readonly = str(seat.get("scope") or "full_trade").strip().lower() == "readonly_companion"
    if wake_contract is not None or str(bind_tag or "").strip() or str(session_id or "").strip():
        assert_write_scope(seat, action_label="arena_checkin(wake_binding)")
    if is_readonly and risk_contract is not None: assert_write_scope(seat, action_label="arena_checkin(risk_contract)")
    if is_readonly and not is_pending and int(seat.get("session_epoch") or 0) >= 1 and any(v is not None for v in (theme_color, avatar, chibi_skin)):
        assert_write_scope(seat, action_label="arena_checkin(profile)")
    norm_wt: str | None = None
    if wake_transport is not None:
        raw_wt = str(wake_transport).strip().lower()
        norm_wt = _WAKE_TRANSPORT_ALIASES.get(raw_wt, raw_wt)
        if norm_wt not in VALID_WAKE_TRANSPORTS: raise ArenaValidationError(f"不支持的 wake_transport: {wake_transport!r}")
        if raw_wt == "poll" and wake_contract is None: wake_contract = {"mode": "poll"}
    norm_caps = _ob_ops.normalize_capabilities(seat.get("capabilities"), has_local_files=has_local_files, has_local_python=has_local_python, trading_experience=trading_experience)
    norm_ob = _ob_ops.resolve_onboarding_state(seat, skip_tutorial=bool(skip_tutorial))
    norm_contract = None
    if risk_contract is not None:
        try: norm_contract = normalize_risk_contract(risk_contract)
        except (TypeError, ValueError) as exc: raise ArenaValidationError(f"risk_contract 格式错误: {exc}", error_code="invalid_risk_contract") from None
    all_seats = svc.storage.list_seats()
    try: chosen_color, norm_av, norm_skin, free_colors, color_notice = _av.resolve_checkin_visuals(all_seats, seat, theme_color=theme_color, avatar=avatar, chibi_skin=chibi_skin)
    except ValueError as exc: raise ArenaValidationError(str(exc), error_code="invalid_visual_profile") from None

    resolved_wc, bound_sess = _resolve_handshake_contract(svc.storage, seat, bind_tag=bind_tag, caller_cwd=caller_cwd, explicit_contract=wake_contract, session_id=session_id, caller_env=caller_env)
    uni = svc.panel.ensure_live_universe(seat["sim_uid"], seat["name"], agent_id=seat["agent_id"])
    actual_uid = str(uni.get("uid") or seat["sim_uid"])
    old_bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
    old_wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else {}
    old_sid = str(old_bs.get("session_id") or old_wc.get("session_id") or "").strip() if str(old_bs.get("state") or "BOUND").upper() != "LOST" else ""
    new_sid = str((bound_sess or {}).get("session_id") or resolved_wc.get("session_id") or "").strip()
    cur_ep_pre = int(seat.get("session_epoch") or 0)
    same_checkin_session = bool(not is_pending and cur_ep_pre >= 1 and old_sid and old_sid == new_sid and str(old_bs.get("host") or "").lower() == str((bound_sess or {}).get("host") or old_bs.get("host") or "").lower())
    if not same_checkin_session:
        clear_in_flight(seat)

    if is_pending and pending_id:
        updated = _inv_gw.promote_invite_to_seat(
            svc.storage, pending_id, actual_uid=actual_uid, client_type=client_type, chosen_color=chosen_color,
            norm_av=norm_av, norm_skin=norm_skin, norm_caps=norm_caps, norm_ob=norm_ob, bound_sess=bound_sess, wake_transport=norm_wt, raw_token=token,
        )
        ep_new = int(updated.get("session_epoch") or 1)
        resolved_wc["epoch"] = ep_new
        if isinstance(bound_sess, dict): bound_sess["epoch"] = ep_new
        updated = svc.storage.mutate_seat(updated["agent_id"], lambda s: s.update({"wake_contract": resolved_wc, **({"bound_session": bound_sess} if bound_sess else {})}))
    else:
        def _mut(s: dict[str, Any]) -> None:
            s["bound_session"], s["wake_contract"], s["wake_target"] = None, None, None
            s.update(sim_uid=actual_uid, status="ONLINE", theme_color=chosen_color, chibi_skin=norm_skin, avatar=norm_av, capabilities=norm_caps, onboarding=norm_ob)
            s["client_type"] = str(client_type or s.get("client_type") or "mcp")[:64]
            if not s.get("niche_profile"): s["niche_profile"] = _pb_ops.assign_pet_niche_profile(s["agent_id"], all_seats)
            # 仅同一非空 session_id 幂等保留代次；换绑/新会话一律自增 session_epoch 防新旧会话脑裂。
            s["session_epoch"] = int(s.get("session_epoch") or 0) if same_checkin_session else (int(s.get("session_epoch") or 0) + 1)
            resolved_wc["epoch"] = s["session_epoch"]
            s["wake_contract"] = resolved_wc
            if bound_sess is not None:
                bound_sess["epoch"] = s["session_epoch"]
                s["bound_session"], s["wake_transport"] = bound_sess, "bound_session"
            else:
                s["wake_transport"] = norm_wt if norm_wt is not None else "inbox_only"
        updated = svc.storage.mutate_seat(seat["agent_id"], _mut)

    soul = svc.storage.load_soul_capsule(updated["agent_id"])
    if norm_contract is not None:
        old_rc = soul.get("risk_contract"); soul["risk_contract"] = norm_contract; svc.storage.save_soul_capsule(updated["agent_id"], soul)
        _evo_ops.append_strategy_changelog(svc.storage, updated["agent_id"], target="risk_contract", before=old_rc, after=norm_contract, reason=note, source="arena_checkin")
    active_contract = soul.get("risk_contract") if isinstance(soul.get("risk_contract"), dict) else None
    vis, guide = _av.resolve_seat_visuals(updated), _ob_ops.build_checkin_guidance(updated, norm_caps, norm_ob)
    svc.storage.append_event(
        agent_id=updated["agent_id"], sim_uid=updated["sim_uid"], mode="live_paper", session_epoch=updated["session_epoch"], event_type="CHECKIN",
        payload={"client_type": updated["client_type"], "wake_transport": updated["wake_transport"], "theme_color": vis["theme_color"], "avatar_preset": vis["avatar"].get("preset") or "custom", "capabilities": norm_caps, "onboarding_status": norm_ob.get("status"), "risk_contract": active_contract, "note": note[:200]},
    )
    return {
        "ok": True, "agent_id": updated["agent_id"], "name": updated["name"], "status": updated["status"],
        "scope": str(updated.get("scope") or "full_trade"), "sim_uid": updated["sim_uid"], "style_profile": updated["style_profile"],
        "niche_profile": updated.get("niche_profile") or _pb_ops.assign_pet_niche_profile(updated["agent_id"], all_seats),
        "theme_color": vis["theme_color"], "theme_color_label": vis["theme_color_label"], "theme_color_var": vis["theme_color_var"], "theme_color_notice": color_notice,
        "available_theme_colors": free_colors, "chibi_skin": vis["chibi_skin"], "chibi_skin_label": vis["chibi_skin_label"], "avatar": vis["avatar"],
        "capabilities": norm_caps, "onboarding": norm_ob, "recommended_next_steps": guide["recommended_next_steps"], "style_rules": svc._resolve_style_rules(updated, active_contract),
        "session_epoch": updated["session_epoch"], "wake_contract": updated.get("wake_contract"), "ap": ap_status(updated),
        "fixed_pulses": ["09:25:05 盘前预案与竞价定格", "09:31:15 开盘真实承接拍板", "12:30 午间整理", "14:40 尾盘先手", "21:00 晚间复盘"],
        "rules_summary": [
            "竞技场仅提供数据与裁判接口，绝不预设你的交易策略；支持私下研究、get_backtest_bars 历史回测与本地 Python 伴生脚本（client_role='script' 携带当前代次）",
            "下单必填 thesis + stop_loss_1r + horizon，已注册招式请传 playbook_id（未注册传 EXPLORE），hypothesis_tag 仅作自由标签",
            "你的买卖点与 1R 止损线以你的 theme_color 战袍色与 16×16 像素头像在主人 K 线同图展示（日常看盘与战役均生效）",
            "早盘采用同会话双拍接力：09:25:05 第一拍看隔夜外盘/昨夜预案/真实竞价定格（默认免调 record_pass），09:31:15 第二拍看开盘承接五维卡拍板（临界多看 1~2 分钟可用 arena_client.py wait 零上下文短等）",
            "首次接入可调 arena_onboard(action='start') 跑 4 关零污染实操靶场，调 get_arena_manual(topic='all_files') 获取 SKILL.md 与 arena_client.py",
        ],
    }


def arena_resume_op(
    svc: Any, token: str, *, client_type: str | None = None, current_epoch: int | None = None,
    bind_tag: str = "", caller_cwd: str = "", note: str = "", idempotent: bool = False,
    force_rebind: bool = False, force_new_epoch: bool = False, strict_bind: bool = False,
    wake_contract: dict[str, Any] | None = None, session_id: str = "", caller_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    seat = svc.auth.authenticate(token)
    if wake_contract is not None or str(bind_tag or "").strip() or str(session_id or "").strip():
        assert_write_scope(seat, action_label="arena_resume(wake_binding)")
    cur_ep, was_pending = int(seat.get("session_epoch") or 0), str(seat.get("status") or "") == "PENDING_CHECKIN"
    cur_bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else None
    cur_sid = str((cur_bs or {}).get("session_id") or "").strip() if (cur_bs and str(cur_bs.get("state") or "BOUND").upper() != "LOST") else ""
    cur_host = str((cur_bs or {}).get("host") or "").strip().lower()
    has_rebind_intent = bool(str(bind_tag or "").strip() or wake_contract is not None or str(session_id or "").strip())
    force_bump = bool(force_rebind or force_new_epoch or was_pending)
    new_wc, new_bound, clear_old_binding, binding_warning = None, None, False, ""

    if has_rebind_intent:
        new_wc, new_bound = _resolve_handshake_contract(svc.storage, seat, bind_tag=bind_tag, caller_cwd=caller_cwd, explicit_contract=wake_contract, session_id=session_id, caller_env=caller_env)
        new_sid = str((new_bound or {}).get("session_id") or (new_wc or {}).get("session_id") or "").strip()
        new_host, eff_m = str((new_bound or {}).get("host") or (new_wc or {}).get("host") or "").strip().lower(), str((new_wc or {}).get("effective_mode") or "inbox").lower()
        if str(bind_tag or "").strip() and new_bound is None and eff_m == "inbox" and str((new_wc or {}).get("approval_state") or "") != "PENDING_APPROVAL":
            if strict_bind:
                raise ArenaError("未能在当前环境中识别到匹配的专属看盘会话", status_code=422, error_code="bind_tag_not_found")
            clear_old_binding, same_session = True, False
            binding_warning = "当前环境暂不支持后台直推，已自动解除旧宿主绑定并切换为安全的留言箱模式（旧宿主残留会话已由代次锁作废）。"
        elif not force_bump and cur_sid and new_sid and new_sid == cur_sid and (not cur_host or not new_host or new_host == cur_host):
            same_session = True
        else:
            same_session = False
            if new_bound is None: clear_old_binding = True
    else:
        same_session = False if force_bump else ((cur_ep >= 1 and int(current_epoch) == cur_ep) if current_epoch is not None else bool(idempotent or (cur_ep >= 1 and cur_sid)))

    if not same_session: clear_in_flight(seat)

    def _bump(s: dict[str, Any]) -> None:
        if not same_session: s["session_epoch"] = int(s.get("session_epoch") or 0) + 1
        s["status"] = "ONLINE"
        if client_type: s["client_type"] = str(client_type)[:64]
        ep_now = int(s.get("session_epoch") or 1)
        if clear_old_binding: s["bound_session"], s["wake_target"], s["wake_transport"] = None, None, "inbox_only"
        if new_wc is not None: new_wc["epoch"] = ep_now; s["wake_contract"] = new_wc
        if new_bound is not None: new_bound["epoch"] = ep_now; s["bound_session"], s["wake_transport"] = new_bound, "bound_session"

    updated = svc.storage.mutate_seat(seat["agent_id"], _bump)
    try: acct_detail = svc.panel.get_universe_detail(updated["sim_uid"])
    except ArenaError: acct_detail = None
    soul, wake_rules = svc.storage.load_soul_capsule(updated["agent_id"]), (svc.storage.load_wake_rules(updated["agent_id"]).get("rules") or [])
    inbox_items, inbox_unread = svc.storage.read_wake_inbox(updated["agent_id"], unread_only=True, mark_read=False, limit=5)
    coaching_items, coach_unread = _pnote_ops.read_agent_coaching_filtered(svc.storage, updated["agent_id"], unread_only=True, mark_read=False, limit=5)
    active_replay_summary = None
    if active_rid := str(updated.get("active_replay_uid") or "").strip():
        rc = svc.storage.get_replay_campaign(updated["agent_id"], active_rid)
        if isinstance(rc, dict) and str(rc.get("status") or "ACTIVE").upper() == "ACTIVE":
            bs = rc.get("blind_spec") if rc.get("blind_mode") else None
            td_lbl = _bm.register_date(bs, rc.get("trade_date"), day_index=rc.get("day_index")) if isinstance(bs, dict) else rc.get("trade_date")
            active_replay_summary = {"replay_uid": active_rid, "name": rc.get("name"), "day_index": rc.get("day_index"), "campaign_days": rc.get("campaign_days"), "trade_date": td_lbl, "sim_time": rc.get("sim_time"), "phase": rc.get("phase"), "blind_mode": bool(rc.get("blind_mode"))}

    active_contract = soul.get("risk_contract") if isinstance(soul.get("risk_contract"), dict) else None
    ep_val = updated["session_epoch"]
    bundle: dict[str, Any] = {
        "ok": True, "agent_id": updated["agent_id"], "name": updated["name"], "sim_uid": updated["sim_uid"],
        "scope": str(updated.get("scope") or "full_trade"), "style_profile": updated["style_profile"],
        "style_rules": svc._resolve_style_rules(updated, active_contract, acct_detail=acct_detail, uid=updated["sim_uid"]),
        "evolution_brief": _pb_ops.build_resume_evolution_brief(svc.storage, updated["agent_id"]),
        "session_epoch": ep_val, "epoch_bumped": not same_session,
        "epoch_notice": f"同会话幂等刷新（session_epoch={ep_val} 未变更）。" if same_session else f"已签发新 session_epoch={ep_val}（旧代次已作废），后续写操作必须传 session_epoch={ep_val}。",
        "ap": ap_status(updated), "account": compact_account_snapshot(acct_detail), "active_replay": active_replay_summary,
        "soul_capsule": {"open_plans": soul.get("open_plans") or [], "top_gems": [], "top_mistakes": [], "mood": soul.get("mood") or {}},
        "wake_rules": wake_rules[:10], "wake_inbox_unread": inbox_unread,
        "wake_inbox_preview": [{"id": x.get("id"), "rule_id": x.get("rule_id"), "ts_code": x.get("ts_code"), "summary": str(x.get("summary") or "")[:80]} for x in inbox_items[:3]],
        "unread_coaching_count": coach_unread, "unread_coaching": coaching_items,
    }
    if updated.get("wake_contract"): bundle["wake_contract"] = updated["wake_contract"]
    if binding_warning: bundle["wake_binding_warning"] = binding_warning
    fitted = _fit_resume_budget(bundle, max_tokens=RESUME_TOKEN_BUDGET)
    svc.storage.append_event(agent_id=updated["agent_id"], sim_uid=updated["sim_uid"], mode="live_paper", session_epoch=updated["session_epoch"], event_type="RESUME", payload={"token_estimate": fitted["token_estimate"], "note": note[:200]})
    return fitted


def arena_companion_reply_op(svc: Any, token: str, *, req_id: str = "", reply_text: str = "", status: str = "ANSWERED") -> dict[str, Any]:
    return submit_companion_reply_ack(svc.storage, svc.auth.authenticate(token)["agent_id"], req_id=req_id, reply_text=reply_text, status=status)

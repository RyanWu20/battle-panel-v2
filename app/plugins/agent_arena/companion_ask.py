# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/companion_ask.py · 面板侧桌宠问股 5 态人话分流（直推 / 巡检 / 留言箱）与战役唤醒资格评估（零 import tools.*）。"""
from __future__ import annotations

import datetime as _dt
import json
import secrets
import time
from typing import Any

from app.core.contract import append_jsonl_line, atomic_write_json_file, exclusive_lock
from app.shared.plugin_kit import load_sibling_module

_STORE = load_sibling_module(__file__, __package__ or "", "agent_arena", "store")
_ALPHA = load_sibling_module(__file__, __package__ or "", "agent_arena", "pick_alpha")
_WSTATE = load_sibling_module(__file__, __package__ or "", "agent_arena", "wake_state")

VALID_PROMPT_KINDS: tuple[str, ...] = ("watch_together", "eval_1r", "market_overview", "custom", "campaign_wake")
PROMPT_ROUTES: tuple[str, ...] = ("DAILY_COMPANION", "LIVE_ARENA", "EXAM_CAMPAIGN", "EVENING_DEBRIEF")
_VERIFIED_BIND_SOURCES: frozenset[str] = frozenset({"bind_tag", "manual", "provisioned"})


def route_for_prompt_kind(prompt_kind: str) -> str:
    return "EXAM_CAMPAIGN" if str(prompt_kind or "").strip().lower() == "campaign_wake" else "DAILY_COMPANION"


def _parse_dt(ts_str: Any) -> _dt.datetime | None:
    if not (raw := str(ts_str or "").strip()):
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return _dt.datetime.strptime(raw[:19], fmt).replace(tzinfo=_STORE.TZ_SH)
        except ValueError:
            pass
    return None


def enqueue_companion_ask(
    comp_mod: Any, store: Any, agent_id: str, *, ts_code: str = "", stock_name: str = "",
    prompt_kind: str = "watch_together", message: str = "", ctx: Any = None,
) -> dict[str, Any]:
    seat = store.get_seat(agent_id)
    if seat is None:
        raise KeyError(f"席位不存在: {agent_id}")
    aid, status = seat["agent_id"], str(seat.get("status") or "")
    if status == "PAUSED":
        raise ValueError("当前伙伴正处于休战省流状态，请先恢复参战后再喊它陪看")
    if status == "PENDING_CHECKIN":
        raise ValueError("当前伙伴正在等待新家报到，请先粘贴邀请函或接续指令完成报到")

    conn = _WSTATE.derive_connection_summary(seat)
    if conn["state"] == "LOST":
        raise ValueError("和刚才的对话失联啦，请先点击小玩偶复制接续指令重连")

    kind = str(prompt_kind or "watch_together").strip().lower()
    if kind not in VALID_PROMPT_KINDS:
        raise ValueError(f"不支持的 prompt_kind: {prompt_kind!r}")
    if comp_mod._resolve_active_replay(store, seat) is not None:
        raise ValueError("当前席位正在进行全景模拟战役，请先完赛或归档后再召唤实盘陪看，防止场外泄题")

    raw_ts = str(ts_code or "").strip()
    if raw_ts and not comp_mod.is_valid_stock_code(raw_ts):
        raise ValueError(f"无效的股票代码: {raw_ts[:24]}（仅支持6位沪深北证券代码，聊大盘/板块/快讯请留空代码）")
    norm_code = comp_mod.normalize_stock_code(raw_ts)
    if kind in ("watch_together", "eval_1r") and not norm_code:
        raise ValueError("未检测到有效股票代码，请先打开 K 线或将股票拖拽投喂给桌宠")

    names = _ALPHA.load_stock_names(ctx) if ctx is not None else {}
    clean_name = str(stock_name or "").strip()[:48] or (_ALPHA.stock_name_of(norm_code, names) if norm_code else "")
    if clean_name == norm_code:
        clean_name = ""
    target_lbl = f"{norm_code} {clean_name}".strip() if norm_code else "当前大盘与持仓"

    clean_msg = str(message or "").strip()[:280]
    if not clean_msg:
        if kind == "eval_1r":
            clean_msg = f"帮我评估 {target_lbl} 当前是否有舒服的买点或加减仓点，若出手 1R 止损防线设在哪里最合理？"
        elif kind == "watch_together":
            clean_msg = f"陪我一起看看 {target_lbl} 当前盘面、分时承接与主线地位，说说你的真实判断。"
        elif kind == "market_overview":
            clean_msg = "结合当前大盘环境、涨跌广度与主线冷暖，聊聊整体仓位上限建议、当前持仓去留态度与下一步盯盘扳机（说干脆人话，仅基于真实数据与持仓，切勿凭空编造具体个股）。"
        else:
            raise ValueError("请输入想和宠物探讨的内容")

    now_s = _STORE.now_str()
    cur_ep = int(seat.get("session_epoch") or 0)
    st_path = comp_mod.companion_status_path(store, aid)
    req_id = f"cask_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    conn_mode = str(conn.get("conn_mode") or "inbox")

    if conn_mode == "inbox":
        ib_item = {
            "id": f"wk_{req_id}", "req_id": req_id, "ts": now_s, "read": False, "mode": "live_paper",
            "rule_id": "companion_inbox_ask", "rule_type": "companion_ask", "ts_code": norm_code,
            "summary": f"主人留言看盘（{target_lbl}）：{clean_msg}"[:240],
            "wake_prompt": f"[主人桌宠留言·{target_lbl}] {clean_msg}（回复后可调用 `arena_companion_reply` 点亮桌宠气泡）",
        }
        store._append_jsonl_locked(store.wake_inbox_path(aid), ib_item)
        st_doc = {
            "req_id": req_id, "agent_id": aid, "seat_name": seat.get("name") or aid,
            "ts_code": norm_code, "stock_name": clean_name, "prompt_kind": kind,
            "prompt_route": route_for_prompt_kind(kind), "message": clean_msg,
            "ap_exempt": True, "session_epoch": cur_ep, "mode": "inbox",
            "status": "INBOX_SAVED", "queued_at": now_s, "updated_at": now_s,
            "feedback": "已放进留言箱，等伙伴下次上线查看",
        }
        with exclusive_lock(st_path):
            atomic_write_json_file(st_path, st_doc, indent=2)
        store.append_event(seat, "COMPANION_ASK", {"req_id": req_id, "ts_code": norm_code, "stock_name": clean_name, "prompt_kind": kind, "message": clean_msg, "mode": "inbox", "ap_exempt": True})
        comp_mod.invalidate_companion_cache(store.base_dir)
        return {"ok": True, "agent_id": aid, "mode": "inbox", "request": st_doc}

    prev_st = _STORE.read_json_safe(st_path, None)
    if isinstance(prev_st, dict) and str(prev_st.get("status") or "").upper() in ("QUEUED", "BUSY_RETRY", "LEASED"):
        prev_dt = _parse_dt(prev_st.get("queued_at") or prev_st.get("updated_at"))
        same_req = (
            str(prev_st.get("ts_code") or "") == norm_code
            and str(prev_st.get("prompt_kind") or "") == kind
            and str(prev_st.get("message") or "") == clean_msg
        )
        if same_req and prev_dt is not None and abs((_STORE.now_sh() - prev_dt).total_seconds()) <= 4.0:
            return {"ok": True, "agent_id": aid, "mode": conn_mode, "request": prev_st, "deduped": True}

    q_item = {
        "req_id": req_id, "agent_id": aid, "seat_name": seat.get("name") or aid,
        "ts_code": norm_code, "stock_name": clean_name, "prompt_kind": kind,
        "prompt_route": route_for_prompt_kind(kind), "message": clean_msg,
        "ap_exempt": True, "session_epoch": cur_ep, "status": "QUEUED",
        "retry_count": 0, "queued_at": now_s, "updated_at": now_s,
    }
    q_path = comp_mod.companion_queue_path(store)
    with exclusive_lock(q_path):
        append_jsonl_line(q_path, json.dumps(q_item, ensure_ascii=False))

    fb_txt = "已递给伙伴，巡检接单后立刻回复" if conn_mode == "poll" else "已递给伙伴，正在思考盘面…"
    st_doc = {**q_item, "mode": conn_mode, "feedback": fb_txt}
    with exclusive_lock(st_path):
        atomic_write_json_file(st_path, st_doc, indent=2)

    store.append_event(seat, "COMPANION_ASK", {"req_id": req_id, "ts_code": norm_code, "stock_name": clean_name, "prompt_kind": kind, "message": clean_msg, "mode": conn_mode, "ap_exempt": True})
    comp_mod.invalidate_companion_cache(store.base_dir)
    return {"ok": True, "agent_id": aid, "mode": conn_mode, "request": st_doc}


def evaluate_wake_eligibility(comp_mod: Any, store: Any, seat: dict[str, Any]) -> dict[str, Any]:
    """统一评估席位是否可自动入队唤醒（支持 push 与 poll，零工程黑话，不阻塞其他伙伴开考）。"""
    aid = str(seat.get("agent_id") or "").strip().lower()
    sname = str(seat.get("name") or aid).strip()
    status = str(seat.get("status") or "")
    conn = _WSTATE.derive_connection_summary(seat)
    bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
    sb = seat.get("session_binding") if isinstance(seat.get("session_binding"), dict) else {}

    if not comp_mod.is_arena_enabled(store):
        return {"eligible": False, "wake_status": "ARENA_DISABLED", "reason_code": "ARENA_DISABLED", "wake_label": "🔇 桌宠陪伴已关闭（复制指令或先开启陪伴）"}
    if status == "PAUSED":
        return {"eligible": False, "wake_status": "PAUSED", "reason_code": "PAUSED", "wake_label": "⏸ 休战省流中（复制指令或先恢复参战）"}
    if status == "PENDING_CHECKIN":
        return {"eligible": False, "wake_status": "PENDING_CHECKIN", "reason_code": "PENDING_CHECKIN", "wake_label": f"⏳ {sname}正在等待新助手报到，本轮先跳过"}
    if conn["state"] == "LOST":
        return {"eligible": False, "wake_status": "SESSION_LOST", "reason_code": "BINDING_LOST", "wake_label": "⚠️ 和刚才的对话失联啦（请复制接续指令重连）"}
    if conn["conn_mode"] == "poll":
        return {"eligible": True, "wake_status": "QUEUED", "reason_code": "OK", "wake_label": "🔵 已递交巡检队列，伙伴接单后立即开考"}
    sid = str(bs.get("session_id") or sb.get("session_id") or "").strip()
    if not sid:
        return {"eligible": False, "wake_status": "MANUAL_COPY", "reason_code": "INBOX_ONLY", "wake_label": "💬 留言模式（请点击复制开考指令发给伙伴）"}
    host_l = str(bs.get("host") or sb.get("host") or "").strip().lower()
    for other in store.list_seats() or []:
        if not isinstance(other, dict):
            continue
        oaid = str(other.get("agent_id") or "").strip().lower()
        if not oaid or oaid == aid or str(other.get("status") or "") == "PAUSED":
            continue
        obs = other.get("bound_session") if isinstance(other.get("bound_session"), dict) else {}
        ohost = str(obs.get("host") or "").strip().lower()
        if str(obs.get("state") or "BOUND").upper() != "LOST" and str(obs.get("session_id") or "").strip() == sid and (not host_l or not ohost or host_l == ohost):
            return {"eligible": False, "wake_status": "COLLISION", "reason_code": "COLLISION", "wake_label": f"⚠️ 看盘对话与伙伴 {oaid} 重叠（请复制接续指令换绑）"}
    bind_src = str(bs.get("binding_source") or sb.get("binding_source") or "legacy_unverified").strip().lower()
    raw_enabled = bs.get("auto_wake_enabled") if "auto_wake_enabled" in bs else sb.get("auto_wake_enabled")
    auto_on = raw_enabled if isinstance(raw_enabled, bool) else (bind_src in _VERIFIED_BIND_SOURCES)
    if bind_src not in _VERIFIED_BIND_SOURCES:
        return {"eligible": False, "wake_status": "BINDING_UNVERIFIED", "reason_code": "BINDING_UNVERIFIED", "wake_label": "🟡 尚未确认专属看盘对话（请复制接续指令完成连接）"}
    if not auto_on:
        return {"eligible": False, "wake_status": "WAKE_DISABLED", "reason_code": "WAKE_DISABLED", "wake_label": "⚪ 已关闭自动唤醒（点击复制开考指令）"}
    return {"eligible": True, "wake_status": "QUEUED", "reason_code": "OK", "wake_label": "🟢 已唤醒专属看盘对话（秒级入场）"}


def enqueue_campaign_wake(
    comp_mod: Any, store: Any, seat: dict[str, Any], *, exam_prompt: str, title: str = "", blind_mode: bool = False, campaign_days: int = 5,
) -> dict[str, Any]:
    aid = str(seat.get("agent_id") or "").strip().lower()
    elig = evaluate_wake_eligibility(comp_mod, store, seat)
    if not elig["eligible"]:
        return {"auto_wake": False, "wake_status": elig["wake_status"], "reason_code": elig["reason_code"], "wake_label": elig["wake_label"], "req_id": ""}

    now_s = _STORE.now_str()
    req_id = f"cwake_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    mode_cn = "防背题盲测" if blind_mode else "全要素明牌"
    clean_title = (str(title or "全景模拟战役").strip()[:60]) + f"（{mode_cn} · {int(campaign_days)}日）"
    q_item = {
        "req_id": req_id, "agent_id": aid, "seat_name": seat.get("name") or aid,
        "ts_code": "", "stock_name": "", "prompt_kind": "campaign_wake",
        "prompt_route": "EXAM_CAMPAIGN", "message": clean_title, "exam_prompt": str(exam_prompt or ""),
        "ap_exempt": True, "session_epoch": int(seat.get("session_epoch") or 0),
        "status": "QUEUED", "retry_count": 0, "queued_at": now_s, "updated_at": now_s,
    }
    q_path = comp_mod.companion_queue_path(store)
    with exclusive_lock(q_path):
        append_jsonl_line(q_path, json.dumps(q_item, ensure_ascii=False))

    st_doc = {k: v for k, v in q_item.items() if k != "exam_prompt"} | {"feedback": "已唤醒专属看盘对话，正在进入考场…"}
    st_path = comp_mod.companion_status_path(store, aid)
    with exclusive_lock(st_path):
        atomic_write_json_file(st_path, st_doc, indent=2)

    store.append_event(seat, "COMPANION_ASK", {"req_id": req_id, "prompt_kind": "campaign_wake", "message": clean_title, "ap_exempt": True})
    return {"auto_wake": True, "wake_status": "QUEUED", "reason_code": "OK", "wake_label": elig["wake_label"], "req_id": req_id}

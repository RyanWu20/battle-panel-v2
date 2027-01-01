# -*- coding: utf-8 -*-
"""tools/agent_arena/wake_loop.py · 盘中哨兵调度器（统一经 WakeDispatcher 单飞派发与留言槽位合并）。"""
from __future__ import annotations

import argparse, copy, datetime as _dt, json, logging, os, sys, time
from typing import Any

from tools.agent_arena import hana_wake as _hw
from tools.agent_arena.auction_ops import evaluate_sector_move_rule, evaluate_stock_wake_rule
from tools.agent_arena.auth import ArenaError, TokenRedactingFilter
from tools.agent_arena.morning_pack_ops import build_morning_wake_context
from tools.agent_arena.nightly_review import is_evening_pulse_window, run_evening_reviews, update_wake_state_atomic
from tools.agent_arena.panel_client import DEFAULT_PANEL_URL, PanelClient, normalize_ts_code
from tools.agent_arena.pending_note_ops import ack_pending_note, claim_pending_note, collect_wake_focus_codes, extract_wake_attach_extras, has_active_replay_campaign
from tools.agent_arena.seat_paths import build_arena_cli_cmd
from tools.agent_arena.skill_sync import prepare_seat_skill_before_wake
from tools.agent_arena.storage import ArenaStorage, TZ_SH, now_sh, read_json_safe, redact_tokens
from tools.agent_arena.style_profiles import MIN_GLOBAL_COOLDOWN_MIN
from tools.agent_arena.trade_calendar import is_trading_day as _is_trading_day
from tools.agent_arena.wake_context_pack import WAKE_TOKEN_BUDGET, build_tiered_wake_packet, extract_bars_vols, normalize_wake_state
from tools.agent_arena.wake_dispatcher import append_inbox_with_pulse_coalesce, deliver_wake_packet
from tools.agent_arena.wake_heartbeat import mark_wake_stopped, record_wake_heartbeat

LOGGER = logging.getLogger("agent_arena.wake_loop")
MORNING_GUARD_START_HMS = "09:29:30"
MORNING_GUARD_END_HMS = "09:31:14"
MORNING_EXPIRE_HMS = "09:40:00"
FIXED_PULSES_V2: tuple[tuple[str, str, str, str], ...] = (
    ("pulse_0925", "09:25:05", "09:29:29", "盘前晨读、昨夜预案对齐与集合竞价真开盘定格预审（本拍免调 record_pass）"),
    ("pulse_0931", "09:31:15", "09:40:00", "开盘真实量价/均线/主力资金承接确认与早盘拍板"),
    ("pulse_1230", "12:30", "", "午间休市整理（复盘上午盘主线结构与午间公告，微调下午哨兵）"),
    ("pulse_1440", "14:40", "", "尾盘先手终审（T+1 尾盘先手与隔夜仓位风控核查）"),
    ("pulse_2115", "21:15", "", "晚间深度复盘（已合并至 21:00 日度/周度复盘）"),
)
FIXED_PULSES_LEGACY: tuple[tuple[str, str, str, str], ...] = (
    ("pulse_0900", "09:00", "", "盘前晨读备战（读隔夜美股/昨晚复盘/早间消息，快模型可调 wait_until_market_time 卡点等 09:25 竞价）"),
    ("pulse_0925", "09:25", "", "竞价开奖快决（09:25 集合竞价定格，开盘前最后一次短思考拍板）"),
    ("pulse_1230", "12:30", "", "午间休市整理（复盘上午盘主线结构与午间公告，微调下午哨兵）"),
    ("pulse_1440", "14:40", "", "尾盘先手终审（T+1 尾盘先手与隔夜仓位风控核查）"),
    ("pulse_2115", "21:15", "", "晚间深度复盘（结合 21 点后复盘信息/龙虎榜/盘后消息面做全天自省）"),
)
FIXED_PULSES: tuple[tuple[str, str, str], ...] = tuple((pid, at, lbl) for pid, at, _, lbl in FIXED_PULSES_V2)
FIXED_PULSE_ID_SET: frozenset[str] = frozenset(
    {"pulse_0900", "pulse_0925", "pulse_0931", "pulse_1230", "pulse_1440", "pulse_2115", "pulse_2100_nightly", "pulse_2100_weekly"}
)


def get_morning_pulse_mode() -> str:
    return "legacy" if str(os.environ.get("ARENA_MORNING_PULSE_MODE", "v2") or "").strip().lower() == "legacy" else "v2"


def _norm_sched_hms(raw: Any, *, is_until: bool = False) -> str:
    s = str(raw or "").strip()
    if len(s) == 5 and s[2] == ":": return f"{s}:{'59' if is_until else '00'}"
    return s[:8] if (len(s) >= 8 and s[2] == ":" and s[5] == ":") else ""


def _now_dt(now: _dt.datetime | None = None) -> _dt.datetime:
    return now_sh() if now is None else (now.astimezone(TZ_SH) if now.tzinfo is not None else now.replace(tzinfo=TZ_SH))


def is_trading_window(now: _dt.datetime | None = None) -> bool:
    dt = _now_dt(now)
    return _is_trading_day(dt.date()) and (("09:15" <= (hm := dt.strftime("%H:%M")) <= "11:32") or ("12:58" <= hm <= "15:10"))


def is_pulse_window(now: _dt.datetime | None = None) -> bool:
    dt = _now_dt(now)
    return _is_trading_day(dt.date()) and ("08:55" <= dt.strftime("%H:%M") <= "23:35")


def _load_wake_state(storage: ArenaStorage, agent_id: str, trade_date: str) -> dict[str, Any]:
    return normalize_wake_state(read_json_safe(storage.agent_dir(agent_id) / "wake_state.json", None), trade_date)


def _is_rule_cooled_down(rule: dict[str, Any], state: dict[str, Any], now_dt: _dt.datetime, *, min_cooldown_min: float = 0.0) -> bool:
    last_ts = state.get("fired", {}).get(str(rule.get("rule_id") or ""))
    if not last_ts: return True
    rtype, raw_cd = str(rule.get("type") or "").strip().lower(), float(rule.get("cooldown_min") or 0)
    cd_min = raw_cd if rtype == "schedule_time" else max(raw_cd, float(min_cooldown_min or 0))
    if cd_min <= 0: return False
    try:
        prev = _dt.datetime.fromisoformat(str(last_ts))
        return (now_dt - (prev if prev.tzinfo is not None else prev.replace(tzinfo=TZ_SH))).total_seconds() >= cd_min * 60.0
    except ValueError:
        return False


def _is_sell_side_rule(rule: dict[str, Any]) -> bool:
    rtype = str(rule.get("type") or "").strip().lower()
    if str(rule.get("side") or "").strip().upper() == "SELL" or rtype in ("price_below", "auction_price_below"):
        return True
    if rtype == "pct_change":
        try: return float(rule.get("threshold")) < 0
        except (TypeError, ValueError): return False
    return False


def _is_t1_locked(positions: list[dict[str, Any]], ts_code: str) -> bool:
    ts = normalize_ts_code(ts_code)
    return any(isinstance(p, dict) and normalize_ts_code(str(p.get("ts_code") or "")) == ts and int(p.get("qty") or 0) > 0 and int(p.get("available_qty") or 0) == 0 for p in positions)


def _extract_vol_ratio(brief: dict[str, Any]) -> float | None:
    stats = (brief.get("quote") or {}).get("stats") if isinstance(brief.get("quote"), dict) else {}
    if isinstance(stats, dict):
        for k in ("vol_ratio", "volume_ratio", "lb"):
            if stats.get(k) not in (None, ""):
                try: return float(stats[k])
                except (TypeError, ValueError): pass
    vols = extract_bars_vols(brief.get("daily_bars"))
    if len(vols) >= 2 and (avg_prev := sum(vols[:-1]) / len(vols[:-1])) > 0:
        return round(vols[-1] / avg_prev, 3)
    return None


def evaluate_rule(
    rule: dict[str, Any], *, now_dt: _dt.datetime, stock_brief: dict[str, Any] | None = None,
    sector_doc: dict[str, Any] | None = None, prev_raw_close: float | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    if not rule.get("enabled", True): return False, "", {}
    rtype, rid, note = str(rule.get("type") or "").strip().lower(), str(rule.get("rule_id") or ""), str(rule.get("note") or "").strip()
    if rtype == "schedule_time":
        at = str(rule.get("at") or "").strip()
        at_hms, until_hms = _norm_sched_hms(at, is_until=False), _norm_sched_hms(rule.get("until"), is_until=True)
        now_hms = now_dt.strftime("%H:%M:%S")
        ok = bool(at_hms and now_hms >= at_hms and (not until_hms or now_hms <= until_hms))
        return (True, f"定时脉冲 {at} 到达（{note or rid or rtype}）", {"schedule_at": at, "now": now_hms}) if ok else (False, "", {})
    try: thr = float(rule.get("threshold"))
    except (TypeError, ValueError): return False, "", {}
    if rtype == "sector_move": return evaluate_sector_move_rule(rule, thr, sector_doc)
    ts = normalize_ts_code(str(rule.get("ts_code") or ""))
    if not ts or not isinstance(stock_brief, dict): return False, "", {}
    return evaluate_stock_wake_rule(rule, ts=ts, rtype=rtype, thr=thr, now_dt=now_dt, stock_brief=stock_brief, vol_ratio_fn=_extract_vol_ratio, prev_raw_close=prev_raw_close)


def build_wake_packet(
    *, seat: dict[str, Any], rule: dict[str, Any], summary: str, target_snapshot: dict[str, Any],
    market_overview: dict[str, Any] | None, acct_detail: dict[str, Any] | None, now_dt: _dt.datetime,
    sector_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return build_tiered_wake_packet(
        seat=seat, rules=[rule], summaries=[summary], target_snapshots=[target_snapshot],
        market_overview=market_overview, sector_doc=sector_doc, acct_detail=acct_detail, now_dt=now_dt,
        is_tier_a=(str(rule.get("rule_id") or "") in FIXED_PULSE_ID_SET), max_tokens=WAKE_TOKEN_BUDGET,
    )


def deliver_wake(
    seat: dict[str, Any], packet: dict[str, Any], *, storage: ArenaStorage | None = None,
    allow_cli_transport: bool = False, http_post: Any = None, bound_deliver_fn: Any = None,
) -> dict[str, Any]:
    eff_bound_fn = bound_deliver_fn or (lambda s, p: _hw.deliver_bound_session_wake(s, p, storage=storage))
    return deliver_wake_packet(seat, packet, storage=storage, allow_cli_transport=allow_cli_transport, http_post=http_post, bound_deliver_fn=eff_bound_fn)


def _prepare_seat_for_day(storage: ArenaStorage, seat: dict[str, Any], trade_date: str) -> dict[str, Any]:
    if str(seat.get("ap_date") or "") == trade_date: return seat
    def _reset(s: dict[str, Any]) -> None:
        s["ap_date"], s["ap_used_today"] = trade_date, 0
        if s.get("status") == "SLEEPING": s["status"] = "ONLINE"
    return storage.mutate_seat(seat["agent_id"], _reset)


def _consume_ap(storage: ArenaStorage, agent_id: str, trade_date: str) -> dict[str, Any]:
    def _dec(s: dict[str, Any]) -> None:
        if str(s.get("ap_date") or "") != trade_date: s["ap_date"], s["ap_used_today"] = trade_date, 0
        s["ap_used_today"] = int(s.get("ap_used_today") or 0) + 1
        if s["ap_used_today"] >= int(s.get("ap_daily_budget") or 8): s["status"] = "SLEEPING"
    return storage.mutate_seat(agent_id, _dec)


def run_once(
    storage: ArenaStorage, panel: PanelClient, *, now: _dt.datetime | None = None,
    force: bool = False, include_fixed_pulses: bool = True, fixed_pulses_cost_ap: bool = False,
    allow_cli_transport: bool = False, http_post: Any = None, bound_deliver_fn: Any = None,
    mode: str = "once", interval_s: float | None = None, persist_heartbeat: bool = True,
) -> dict[str, Any]:
    now_dt, trade_date = _now_dt(now), _now_dt(now).strftime("%Y%m%d")
    in_window, in_pulse_win, in_evening_win = is_trading_window(now_dt), is_pulse_window(now_dt), is_evening_pulse_window(now_dt)
    if not force and not storage.is_arena_enabled():
        res = {"ok": True, "skipped": "arena_disabled", "checked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "hits": [], "t1_muted": [], "ap_exhausted": []}
        if persist_heartbeat: record_wake_heartbeat(storage, now_dt=now_dt, result=res, mode=mode, interval_s=interval_s, trading_window=False)
        return res
    if not force and not in_window and not in_pulse_win and not in_evening_win:
        res = {"ok": True, "skipped": "off_trading_hours", "checked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "hits": [], "t1_muted": [], "ap_exhausted": []}
        if persist_heartbeat: record_wake_heartbeat(storage, now_dt=now_dt, result=res, mode=mode, interval_s=interval_s, trading_window=in_window)
        return res

    active_seats = [s for s in storage.list_seats() if str(s.get("status") or "") in ("ONLINE", "SLEEPING") and s.get("arena_enabled") is not False]
    if not active_seats:
        res = {"ok": True, "checked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "seats_checked": 0, "hits": [], "t1_muted": [], "ap_exhausted": []}
        if persist_heartbeat: record_wake_heartbeat(storage, now_dt=now_dt, result=res, mode=mode, interval_s=interval_s, trading_window=in_window or in_pulse_win)
        return res

    if callable(clr := getattr(panel, "clear_cache", None)):
        clr()
    pulse_mode = get_morning_pulse_mode()
    active_pulses = FIXED_PULSES_LEGACY if pulse_mode == "legacy" else FIXED_PULSES_V2
    now_hms = now_dt.strftime("%H:%M:%S")
    market_cache: dict[str, Any] | None = None
    sector_cache: dict[str, Any] | None = None
    stock_cache: dict[str, dict[str, Any]] = {}
    prev_raw_cache: dict[str, float | None] = {}
    morning_shared_cache: dict[str, Any] = {
        "all_focus_codes": list(dict.fromkeys(c for s in active_seats for c in collect_wake_focus_codes(storage, str(s.get("agent_id") or ""), [])))[:20]
    }
    hits, t1_muted, ap_exhausted = [], [], []

    def _get_prev_raw(ts: str) -> float | None:
        if ts not in prev_raw_cache:
            fn = getattr(panel, "_get_optional", None)
            doc = fn(f"/api/p/kline/bars/{ts}", params={"limit": 3, "adjust": "raw"}, use_cache=True) if callable(fn) else {}
            bars = [b for b in (doc.get("bars") or []) if isinstance(b, dict) and str(b.get("date") or b.get("trade_date") or "").replace("-", "")[:8] < trade_date]
            prev_raw_cache[ts] = float(bars[-1]["close"]) if (bars and bars[-1].get("close") is not None) else None
        return prev_raw_cache[ts]

    def _get_market() -> dict[str, Any]:
        nonlocal market_cache
        if market_cache is None:
            try: market_cache = panel.get_market_overview()
            except ArenaError: market_cache = {}
        return market_cache

    def _get_sector() -> dict[str, Any]:
        nonlocal sector_cache
        if sector_cache is None:
            try: sector_cache = panel.get_sector_leaders(top_n=30)
            except ArenaError: sector_cache = {}
        return sector_cache

    def _get_stock(ts: str) -> dict[str, Any]:
        if ts not in stock_cache:
            try: stock_cache[ts] = panel.get_stock_brief(ts, daily_limit=10, include_news=False)
            except ArenaError: stock_cache[ts] = {}
        return stock_cache[ts]

    for raw_seat in active_seats:
        try: acct_detail = panel.get_universe_detail(raw_seat["sim_uid"])
        except ArenaError: acct_detail = None
        if isinstance(raw_seat.get("bound_session"), dict) and str(raw_seat["bound_session"].get("state") or "").upper() == "LOST":
            continue
        seat = _prepare_seat_for_day(storage, raw_seat, trade_date)
        aid = seat["agent_id"]
        if int(seat.get("ap_used_today") or 0) >= int(seat.get("ap_daily_budget") or 8):
            if seat.get("status") != "SLEEPING": storage.mutate_seat(aid, lambda s: s.__setitem__("status", "SLEEPING"))
            ap_exhausted.append(aid)
            if not include_fixed_pulses or fixed_pulses_cost_ap: continue

        positions = acct_detail.get("positions_list") if isinstance(acct_detail, dict) and isinstance(acct_detail.get("positions_list"), list) else []
        custom_rules = list(storage.load_wake_rules(aid).get("rules") or [])
        custom_by_id = {str(r.get("rule_id") or ""): r for r in custom_rules if isinstance(r, dict)}
        rules = list(custom_rules)
        if include_fixed_pulses and (in_window or in_pulse_win or force):
            rules.extend(
                {"rule_id": pid, "type": "schedule_time", "at": at, **({"until": ut} if ut else {}), "note": lbl, "enabled": True}
                for pid, at, ut, lbl in active_pulses if pid not in custom_by_id and pid != "pulse_2115"
            )

        wstate = _load_wake_state(storage, aid, trade_date)
        matched_items: list[tuple[dict[str, Any], str, dict[str, Any], dict[str, Any] | None, bool, bool]] = []
        for rule in rules:
            rid, rtype = str(rule.get("rule_id") or ""), str(rule.get("type") or "").strip().lower()
            if (pulse_mode == "v2" and rid == "pulse_0900") or (pulse_mode == "legacy" and rid == "pulse_0931"): continue
            if pulse_mode == "v2" and ((rid == "pulse_0925" and MORNING_GUARD_START_HMS <= now_hms <= MORNING_GUARD_END_HMS) or (rid in ("pulse_0925", "pulse_0931") and now_hms > MORNING_EXPIRE_HMS)):
                continue
            is_fixed, costs_ap = rid in FIXED_PULSE_ID_SET, (rid not in FIXED_PULSE_ID_SET) or bool(fixed_pulses_cost_ap)
            if rtype != "schedule_time" and not (in_window or force): continue
            if costs_ap and int(seat.get("ap_used_today") or 0) >= int(seat.get("ap_daily_budget") or 8):
                ap_exhausted.append(aid); continue
            if not rule.get("enabled", True) or not _is_rule_cooled_down(rule, wstate, now_dt, min_cooldown_min=float(MIN_GLOBAL_COOLDOWN_MIN)):
                continue
            ts_code = normalize_ts_code(str(rule.get("ts_code") or ""))
            if ts_code and _is_sell_side_rule(rule) and _is_t1_locked(positions, ts_code):
                t1_muted.append({"agent_id": aid, "rule_id": rid, "ts_code": ts_code}); continue
            brief = _get_stock(ts_code) if ts_code and rtype in ("price_above", "price_below", "auction_price_above", "auction_price_below", "pct_change", "volume_spike") else None
            prc_v = None
            if rtype == "price_below" and isinstance(brief, dict):
                q_b = brief.get("quote") if isinstance(brief.get("quote"), dict) else {}
                try:
                    if q_b.get("pre_close") and float(rule.get("threshold")) > float(q_b["pre_close"]): prc_v = _get_prev_raw(ts_code)
                except (TypeError, ValueError): prc_v = None
            matched, summary, snap = evaluate_rule(rule, now_dt=now_dt, stock_brief=brief, sector_doc=_get_sector() if rtype == "sector_move" else None, prev_raw_close=prc_v)
            if matched:
                if snap.get("corporate_action_suspected"):
                    if (wstate.get("fired") or {}).get(f"corp_{rid}"): continue
                    costs_ap = False
                matched_items.append((rule, summary, snap, brief, is_fixed, costs_ap))

        if pulse_mode == "v2" and any(str(x[0].get("rule_id") or "") == "pulse_0931" for x in matched_items):
            p925_disabled = isinstance(custom_by_id.get("pulse_0925"), dict) and not custom_by_id["pulse_0925"].get("enabled", True)
            if include_fixed_pulses and not p925_disabled and "pulse_0925" not in (wstate.get("fired") or {}) and not any(str(x[0].get("rule_id") or "") == "pulse_0925" for x in matched_items):
                c_rule = {"rule_id": "pulse_0925", "type": "schedule_time", "at": "09:25:05", "until": "09:29:29", "note": "盘前预案与真竞价定格（晚到自动合包）", "enabled": True}
                matched_items.insert(0, (c_rule, "定时脉冲 09:25:05 晚到合包", {"schedule_at": "09:25:05", "coalesced_into": "pulse_0931", "now": now_hms}, None, True, bool(fixed_pulses_cost_ap)))
        if not matched_items: continue
        any_fixed, tick_costs_ap = any(x[4] for x in matched_items), any(x[5] for x in matched_items)
        m_rules, m_sums, m_snaps = [x[0] for x in matched_items], [x[1] for x in matched_items], [x[2] for x in matched_items]
        m_rids = [str(r.get("rule_id") or "") for r in m_rules]
        stock_briefs_map, attach_quotes, attach_extras = {}, [], {}
        for r, _, _, br, _, _ in matched_items:
            ts_r = normalize_ts_code(str(r.get("ts_code") or ""))
            if ts_r and isinstance(br, dict) and br: stock_briefs_map[ts_r] = br
            for ac in (r.get("attach_codes") or [])[:3]:
                if (ac_n := normalize_ts_code(str(ac))) and (ab := _get_stock(ac_n)):
                    aq = ab.get("quote") if isinstance(ab.get("quote"), dict) else {}
                    ap_s = f"{float(aq['change_pct']):+.2f}%" if isinstance(aq.get("change_pct"), (int, float)) else "-"
                    attach_quotes.append(f"{ac_n} {aq.get('last')}({ap_s})")
            a_secs = {str(x).lower() for x in (r.get("attach_sections") or [])}
            if ts_r and a_secs:
                try: ext_b = panel.get_stock_brief(ts_r, daily_limit=5, include_news=("news" in a_secs), compact=True, sections=sorted(a_secs | {"quote"}))
                except (ArenaError, TypeError): ext_b = stock_briefs_map.get(ts_r) or {}
                if ex_d := extract_wake_attach_extras(ext_b, a_secs): attach_extras[ts_r] = ex_d
        bs_sid = str((seat.get("bound_session") or {}).get("session_id") or "").strip() if isinstance(seat.get("bound_session"), dict) else ""
        r_tag = "EVENING_DEBRIEF" if "pulse_2115" in m_rids else "LIVE_ARENA"
        skill_note, skill_reloaded = prepare_seat_skill_before_wake(storage, seat, trade_date=trade_date)
        route_loaded = False if skill_reloaded else bool(bs_sid and r_tag in (wstate.get("loaded_routes_for_session") or {}).get(bs_sid, []))
        preview_seat = copy.deepcopy(seat)
        if tick_costs_ap: preview_seat["ap_used_today"] = int(preview_seat.get("ap_used_today") or 0) + 1
        mkt_ov, sec_ov = _get_market(), (_get_sector() if any_fixed else None)
        primary_rid = "pulse_0931" if "pulse_0931" in m_rids else (m_rids[0] or "hit")
        wake_id = f"wk_{int(now_dt.timestamp() * 1000)}_{primary_rid}"
        claimed_note = None if has_active_replay_campaign(storage, seat) else claim_pending_note(storage, aid, wake_id, now_dt)
        morning_ctx = build_morning_wake_context(
            storage, panel, seat=preview_seat, rule_ids=m_rids, positions=positions,
            now_dt=now_dt, cli_base=build_arena_cli_cmd(preview_seat), shared_cache=morning_shared_cache,
        ) if (pulse_mode == "v2" and any_fixed) else None
        focus_quotes = []
        if any_fixed and not (morning_ctx and morning_ctx.get("suppress_focus_quotes")):
            for fc in collect_wake_focus_codes(storage, aid, positions):
                fq = (_get_stock(fc).get("quote") or {}) if isinstance(_get_stock(fc).get("quote"), dict) else {}
                if fq.get("last") not in (None, ""):
                    cp = fq.get("change_pct"); focus_quotes.append(f"{fc}:{fq.get('last')}({f'{float(cp):+.2f}%' if isinstance(cp, (int, float)) else '-'})")
        packet = build_tiered_wake_packet(
            seat=preview_seat, rules=m_rules, summaries=m_sums, target_snapshots=m_snaps,
            market_overview=mkt_ov, sector_doc=sec_ov, acct_detail=acct_detail, now_dt=now_dt,
            stock_briefs=stock_briefs_map, focus_quotes=focus_quotes, attach_quotes=list(dict.fromkeys(attach_quotes)),
            attach_extras=attach_extras, prev_market_snap=wstate.get("last_market_snap") or {},
            route_already_loaded=route_loaded, is_tier_a=any_fixed, max_tokens=WAKE_TOKEN_BUDGET,
            skill_sync_note=skill_note, wake_id=wake_id, pending_note=claimed_note, morning_context=morning_ctx,
        )
        if primary_rid == "pulse_0931" and packet.get("rule_id") != "pulse_0931":
            packet["rule_id"] = "pulse_0931"
        packet["ap_exempt"] = not tick_costs_ap
        delivery = deliver_wake(seat, packet, storage=storage, allow_cli_transport=allow_cli_transport, http_post=http_post, bound_deliver_fn=bound_deliver_fn)
        if delivery.get("busy"): continue
        if delivery.get("session_lost"):
            rec_lost = redact_tokens({"ts": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "rule_id": m_rids[0], "transport": delivery.get("transport"), "delivered": False, "session_id": delivery.get("session_id") or "", "reason": delivery.get("reason") or "bound_session_deleted"})
            def _mark_lost(s: dict[str, Any], r: dict[str, Any] = rec_lost) -> None:
                s["last_wake_delivery"] = r
                if isinstance(s.get("bound_session"), dict): s["bound_session"]["state"] = "LOST"
                if isinstance(s.get("wake_contract"), dict): s["wake_contract"]["state"] = "LOST"
            storage.mutate_seat(aid, _mark_lost)
            hits.append({"agent_id": aid, "wake_id": packet["id"], "rule_id": packet["rule_id"], "rule_ids": m_rids, "ap_exempt": True, "summary": packet["summary"], "delivery": delivery})
            continue
        delivered_ok = bool(delivery.get("delivered"))
        if delivery.get("transport") != "inbox_only":
            rec = redact_tokens({"ts": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "rule_id": m_rids[0], "transport": delivery.get("transport"), "delivered": delivered_ok, "session_id": delivery.get("session_id") or "", "reason": delivery.get("reason") or ""})
            storage.mutate_seat(aid, lambda s, r=rec: s.__setitem__("last_wake_delivery", r))
        if delivered_ok or delivery.get("transport") == "inbox_only" or bool(delivery.get("degraded")):
            append_inbox_with_pulse_coalesce(storage, aid, packet, coalesce_slot=(delivery.get("transport") == "inbox_only"), slot_ids=FIXED_PULSE_ID_SET)
        if not delivered_ok:
            hits.append({"agent_id": aid, "wake_id": packet["id"], "rule_id": packet["rule_id"], "rule_ids": m_rids, "coalesced_count": len(m_rids), "ap_exempt": not tick_costs_ap, "summary": packet["summary"], "delivery": delivery})
            continue
        if tick_costs_ap: seat = _consume_ap(storage, aid, trade_date)
        storage.append_event(
            agent_id=aid, sim_uid=seat["sim_uid"], mode="live_paper", session_epoch=int(seat.get("session_epoch") or 0),
            event_type="WAKE_HIT", trade_date=trade_date, sim_time=now_dt.strftime("%H:%M:%S"),
            payload={"wake_id": packet["id"], "rule_id": packet["rule_id"], "rule_ids": m_rids, "coalesced_count": len(m_rids), "rule_type": packet["rule_type"], "ts_code": packet["ts_code"], "sector_code": packet["sector_code"], "summary": packet["summary"], "token_estimate": packet["token_estimate"], "ap_remaining": packet["ap"]["remaining"], "ap_exempt": not tick_costs_ap},
        )
        fired_now = {(f"corp_{r.get('rule_id')}" if sn.get("corporate_action_suspected") else str(r.get("rule_id") or "")): now_dt.isoformat() for r, _, sn, *_ in matched_items}
        if any(sn.get("corporate_action_suspected") for _, _, sn, *_ in matched_items): packet["corporate_action_suspected"] = True
        in_push, ml_now = dict(packet.get("inline_pushed") or {}), ((mkt_ov or {}).get("latest") if isinstance(mkt_ov, dict) else {})
        mkt_snap = {"emotion_score": ml_now.get("emotion_score"), "breadth": ml_now.get("breadth") or {}}
        if isinstance(claimed_note, dict) and claimed_note.get("note_id"):
            ack_pending_note(storage, aid, note_id=str(claimed_note["note_id"]), wake_id=packet["id"], now_dt=now_dt)
        eff_sid = str(delivery.get("session_id") or bs_sid)
        def _upd_ws(st: dict[str, Any], fp=fired_now, ip=in_push, sid=eff_sid, rt=r_tag, ms=mkt_snap) -> None:
            st["fired"].update(fp)
            cur_ip = st.setdefault("inline_pushed", {})
            for kc, secs in ip.items(): cur_ip[kc] = sorted(set(cur_ip.get(kc, []) + list(secs)))
            st["last_market_snap"] = ms
            if sid:
                cur_lr = st.setdefault("loaded_routes_for_session", {})
                cur_lr[sid] = sorted(set(cur_lr.get(sid, []) + [rt]))
            st["skill_synced_notice"] = ""
        update_wake_state_atomic(storage, aid, trade_date, _upd_ws)
        if one_shot_ids := {str(r.get("rule_id") or "") for r in m_rules if r.get("one_shot") and str(r.get("rule_id") or "") not in FIXED_PULSE_ID_SET}:
            saved_rules = list(storage.load_wake_rules(aid).get("rules") or [])
            for sr in saved_rules:
                if isinstance(sr, dict) and str(sr.get("rule_id") or "") in one_shot_ids: sr["enabled"] = False
            storage.save_wake_rules(aid, saved_rules)
        hits.append({"agent_id": aid, "wake_id": packet["id"], "rule_id": packet["rule_id"], "rule_ids": m_rids, "coalesced_count": len(m_rids), "ap_exempt": not tick_costs_ap, "summary": packet["summary"], "delivery": delivery})

    if include_fixed_pulses and in_evening_win:
        hits.extend(run_evening_reviews(storage, now=now_dt, market_overview=market_cache, bound_deliver_fn=bound_deliver_fn, panel=panel).get("hits") or [])
    res = {"ok": True, "checked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"), "seats_checked": len(active_seats), "hits": hits, "t1_muted": t1_muted, "ap_exhausted": sorted(set(ap_exhausted))}
    if persist_heartbeat: record_wake_heartbeat(storage, now_dt=now_dt, result=res, mode=mode, interval_s=interval_s, trading_window=in_window or in_pulse_win)
    return res


def run_loop(
    storage: ArenaStorage, panel: PanelClient, *, interval_s: float = 15.0,
    force: bool = False, include_fixed_pulses: bool = True, allow_cli_transport: bool = False, max_cycles: int = 0,
) -> int:
    sleep_s, cycles = max(2.0, float(interval_s)), 0
    try:
        while True:
            res = run_once(storage, panel, force=force, include_fixed_pulses=include_fixed_pulses, allow_cli_transport=allow_cli_transport, mode="loop", interval_s=sleep_s)
            cycles += 1
            if res.get("hits"): LOGGER.info("wake_loop hits=%d cycle=%d", len(res["hits"]), cycles)
            if max_cycles > 0 and cycles >= max_cycles: break
            time.sleep(sleep_s)
    except KeyboardInterrupt:
        LOGGER.info("wake_loop stopped by user after %d cycles", cycles)
    finally:
        mark_wake_stopped(storage, now_dt=_now_dt(None))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m tools.agent_arena.wake_loop", description="Agent Arena 外置盘中哨兵调度器")
    for flag, kw in (("--data-dir", {"default": ""}), ("--panel-url", {"default": DEFAULT_PANEL_URL}), ("--loop", {"action": "store_true"}), ("--once", {"action": "store_true"}), ("--interval", {"type": float, "default": 15.0}), ("--force", {"action": "store_true"}), ("--no-fixed-pulses", {"action": "store_true"}), ("--allow-cli-transport", {"action": "store_true"})):
        p.add_argument(flag, **kw)
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logging.getLogger().addFilter(TokenRedactingFilter())
    args = _build_parser().parse_args(argv)
    storage, panel = ArenaStorage(base_dir=args.data_dir or None), PanelClient(base_url=args.panel_url)
    try:
        if args.loop and not args.once:
            return run_loop(storage, panel, interval_s=args.interval, force=bool(args.force), include_fixed_pulses=not args.no_fixed_pulses, allow_cli_transport=bool(args.allow_cli_transport))
        print(json.dumps(redact_tokens(run_once(storage, panel, force=bool(args.force), include_fixed_pulses=not args.no_fixed_pulses, allow_cli_transport=bool(args.allow_cli_transport))), ensure_ascii=False, indent=2))
        return 0
    finally:
        panel.close()


if __name__ == "__main__":
    sys.exit(main())

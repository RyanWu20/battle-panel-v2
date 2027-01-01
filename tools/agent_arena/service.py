# -*- coding: utf-8 -*-
"""tools/agent_arena/service.py · 传输无关的 Agent Arena 核心编排服务（委托 lifecycle_ops 与领域子模块）。"""
from __future__ import annotations

import datetime as _dt
import time
from typing import Any, Callable

from tools.agent_arena import (
    backtest_ops as _bt_ops,
    blind_mask as _bm,
    dojo_ops as _dojo_ops,
    evolution_ops as _evo_ops,
    lifecycle_ops as _life_ops,
    nightly_review as _nightly,
    onboard_ops as _ob_ops,
    pending_note_ops as _pnote_ops,
    playbook_ops as _pb_ops,
    profile_wait_ops as _pw_ops,
    replay_ops as _replay_ops,
    sdk_templates as _sdk,
    spectate_pacing as _pacing,
    trade_ops as _trade_ops,
)
from tools.agent_arena.auth import ArenaValidationError, AuthManager, assert_write_scope
from tools.agent_arena.panel_client import PanelClient, normalize_ts_code
from tools.agent_arena.storage import ArenaStorage, now_sh
from tools.agent_arena.style_profiles import (
    persist_novice_graduation_if_eligible,
    resolve_novice_qualified_fills,
    style_summary_for_agent,
)
from tools.agent_arena.validators import ToolTraceRecorder

RESUME_TOKEN_BUDGET = _life_ops.RESUME_TOKEN_BUDGET
_ap_status = _life_ops.ap_status
_compact_account_snapshot = _life_ops.compact_account_snapshot


def _replay_cutoff_ts(trade_date: str, sim_time: str) -> int:
    d8 = str(trade_date or "").replace("-", "")[:8]
    hms = str(sim_time or "").strip()[:8] or "00:00:00"
    if len(hms) == 5:
        hms += ":00"
    if len(d8) != 8 or not d8.isdigit():
        return -1
    try:
        tz8 = _dt.timezone(_dt.timedelta(hours=8))
        return int(_dt.datetime.strptime(f"{d8} {hms}", "%Y%m%d %H:%M:%S").replace(tzinfo=tz8).timestamp())
    except ValueError:
        return -1


class ArenaService:
    """Agent Arena 全量标准工具编排实现。"""

    TOOL_DELEGATES: dict[str, Any] = {
        "get_arena_manual": _sdk.get_arena_manual_op, "arena_onboard": _ob_ops.arena_onboard_op,
        "get_backtest_bars": _bt_ops.get_backtest_bars_op, "place_order": _trade_ops.place_order_op,
        "cancel_order": _trade_ops.cancel_order_op, "record_pass": _trade_ops.record_pass_op,
        "manage_cond_order": _trade_ops.manage_cond_order_op, "set_wake_rules": _trade_ops.set_wake_rules_op,
        "dojo_start_blind": _dojo_ops.dojo_start_blind, "dojo_step": _dojo_ops.dojo_step,
        "dojo_order": _dojo_ops.dojo_order, "dojo_reveal": _dojo_ops.dojo_reveal,
        "replay_list_presets": _replay_ops.replay_list_presets, "replay_start": _replay_ops.replay_start,
        "replay_step": _replay_ops.replay_step, "replay_jump_anomaly": _replay_ops.replay_jump_anomaly,
        "replay_reveal": _replay_ops.replay_reveal, "replay_next_day": _replay_ops.replay_next_day,
        "replay_stop": _replay_ops.replay_stop, "arena_save_debrief": _nightly.save_debrief_op,
        "get_my_evolution_report": _evo_ops.get_my_evolution_report_op, "manage_playbooks": _pb_ops.manage_playbooks_op,
    }

    def __init__(
        self,
        storage: ArenaStorage,
        auth: AuthManager,
        panel: PanelClient,
        *,
        tracer: ToolTraceRecorder | None = None,
        now_fn: Callable[[], _dt.datetime] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.storage = storage
        self.auth = auth
        self.panel = panel
        self.tracer = tracer or ToolTraceRecorder()
        self._now_fn = now_fn or now_sh
        self._sleep_fn = sleep_fn or time.sleep

    def _resolve_style_rules(self, seat: dict[str, Any], active_contract: dict[str, Any] | None, *, acct_detail: dict[str, Any] | None = None, uid: str = "", mode: str = "live_paper") -> dict[str, Any]:
        extra_ex = {uid: acct_detail["executions"]} if (uid and isinstance(acct_detail, dict) and isinstance(acct_detail.get("executions"), list) and mode != "dojo") else None
        nov_fills = resolve_novice_qualified_fills(self.storage, seat, panel=self.panel, extra_executions=extra_ex)
        act_pbs = _pb_ops.count_active_live_playbooks(self.storage, seat["agent_id"])
        seat = persist_novice_graduation_if_eligible(self.storage, seat, self_contract=active_contract, fill_count=nov_fills, active_playbook_count=act_pbs)
        return style_summary_for_agent(seat["style_profile"], active_contract, seat=seat, fill_count=nov_fills, active_playbook_count=act_pbs)

    # ============================================================ A. 生命周期与灵魂

    def arena_checkin(
        self, token: str, *, client_type: str = "mcp", wake_transport: str | None = None,
        wake_contract: dict[str, Any] | None = None, session_id: str = "", caller_env: dict[str, str] | None = None,
        risk_contract: dict[str, Any] | None = None, theme_color: str | None = None,
        avatar: Any = None, chibi_skin: str | None = None, has_local_files: bool | None = None,
        has_local_python: bool | None = None, trading_experience: str | None = None,
        skip_tutorial: bool = False, bind_tag: str = "", caller_cwd: str = "", note: str = "",
    ) -> dict[str, Any]:
        return _life_ops.arena_checkin_op(
            self, token, client_type=client_type, wake_transport=wake_transport,
            wake_contract=wake_contract, session_id=session_id, caller_env=caller_env,
            risk_contract=risk_contract, theme_color=theme_color, avatar=avatar, chibi_skin=chibi_skin,
            has_local_files=has_local_files, has_local_python=has_local_python,
            trading_experience=trading_experience, skip_tutorial=skip_tutorial,
            bind_tag=bind_tag, caller_cwd=caller_cwd, note=note,
        )

    def arena_resume(
        self, token: str, *, client_type: str | None = None, current_epoch: int | None = None,
        bind_tag: str = "", caller_cwd: str = "", note: str = "",
        idempotent: bool = False, force_rebind: bool = False, force_new_epoch: bool = False,
        strict_bind: bool = False, wake_contract: dict[str, Any] | None = None,
        session_id: str = "", caller_env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return _life_ops.arena_resume_op(
            self, token, client_type=client_type, current_epoch=current_epoch,
            bind_tag=bind_tag, caller_cwd=caller_cwd, note=note,
            idempotent=idempotent, force_rebind=force_rebind, force_new_epoch=force_new_epoch,
            strict_bind=strict_bind, wake_contract=wake_contract,
            session_id=session_id, caller_env=caller_env,
        )

    def arena_companion_reply(
        self, token: str, *, req_id: str = "", reply_text: str = "", status: str = "ANSWERED",
    ) -> dict[str, Any]:
        return _life_ops.arena_companion_reply_op(self, token, req_id=req_id, reply_text=reply_text, status=status)

    def get_arena_manual(self, token: str, **kwargs: Any) -> dict[str, Any]:
        return _sdk.get_arena_manual_op(self.auth.authenticate(token), **kwargs)

    def arena_onboard(self, token: str, **kwargs: Any) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        if str(kwargs.get("action") or "status").strip().lower() != "status":
            assert_write_scope(seat, action_label="arena_onboard")
        return _ob_ops.arena_onboard_op(self.storage, seat, **kwargs)

    def get_backtest_bars(self, token: str, **kwargs: Any) -> dict[str, Any]:
        return _bt_ops.get_backtest_bars_op(self.storage, self.panel, self.tracer, self.auth.authenticate(token), **kwargs)

    def update_pet_profile(
        self, token: str, *, theme_color: str | None = None,
        avatar: Any = None, chibi_skin: str | None = None, name: str | None = None,
    ) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        if any(v not in (None, "") for v in (theme_color, avatar, chibi_skin, name)):
            assert_write_scope(seat, action_label="update_pet_profile")
        return _pw_ops.update_pet_profile_op(self.storage, seat, theme_color=theme_color, avatar=avatar, chibi_skin=chibi_skin, name=name)

    def wait_until_market_time(
        self, token: str, *, target_time: str = "09:25",
        max_wait_sec: float = 25.0, watch_codes: list[str] | None = None, thought: str = "",
    ) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        return _pw_ops.wait_until_market_time_op(
            self.storage, self.panel, seat, now_fn=self._now_fn, sleep_fn=self._sleep_fn,
            target_time=target_time, max_wait_sec=max_wait_sec, watch_codes=watch_codes, thought=thought, tracer=self.tracer,
        )

    def get_wake_inbox(self, token: str, *, mark_read: bool = True, limit: int = 10) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        eff_mark = False if str(seat.get("scope") or "full_trade").strip().lower() == "readonly_companion" else bool(mark_read)
        items, rem = self.storage.read_wake_inbox(seat["agent_id"], unread_only=True, mark_read=eff_mark, limit=max(1, min(50, int(limit))))
        return {"ok": True, "agent_id": seat["agent_id"], "items": items, "count": len(items), "unread_remaining": rem, "ap": _ap_status(seat)}

    def get_coaching_feedback(self, token: str, *, unread_only: bool = True, mark_read: bool = True, limit: int = 20) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        _, _, _, camp = _replay_ops.resolve_replay_context(self.storage, seat, None)
        eff_mark = False if str(seat.get("scope") or "full_trade").strip().lower() == "readonly_companion" else bool(mark_read)
        items, rem = _pnote_ops.read_agent_coaching_filtered(self.storage, seat["agent_id"], unread_only=bool(unread_only), mark_read=eff_mark, limit=max(1, min(50, int(limit))))
        out = {"ok": True, "agent_id": seat["agent_id"], "items": items, "count": len(items), "unread_remaining": rem, "top_gems": [], "top_mistakes": []}
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, out)

    # ============================================================ B. 只读情报侦查

    def get_market_overview(
        self, token: str, *, compact: bool = True, sections: list[str] | None = None,
        replay_uid: str | None = None, thought: str = "",
    ) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
        ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
        day_tag = f"{ev_td}#{camp.get('day_index') or ''}" if (isinstance(camp, dict) and sim_session) else ""
        res = self.panel.get_market_overview(sim_session=sim_session, compact=bool(compact), sections=sections, **({"sim_day": day_tag} if day_tag else {}))
        res["mode"] = mode
        self.tracer.record(seat["agent_id"], seat["session_epoch"], tool="get_market_overview", sections=["market"])
        self.storage.append_event(
            agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
            session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
            trade_date=ev_td, sim_time=ev_tm,
            payload={"tool": "get_market_overview", "amv_regime": (res.get("latest") or {}).get("amv_regime"), "thought": _pacing.clean_thought(thought)},
        )
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, res)

    def get_sector_leaders(self, token: str, *, level: str = "L2", top_n: int = 8, sector_code: str | None = None, compact: bool = True, replay_uid: str | None = None, thought: str = "") -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        blind_spec = (camp.get("blind_spec") if isinstance(camp, dict) and camp.get("blind_mode") else None)
        ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
        ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
        real_sec = _bm.resolve_input_sector(blind_spec, sector_code) if blind_spec else sector_code
        res = self.panel.get_sector_leaders(level=level, top_n=top_n, sector_code=real_sec, style_profile=seat["style_profile"], sim_session=sim_session, compact=bool(compact))
        res["mode"] = mode
        self.tracer.record(seat["agent_id"], seat["session_epoch"], tool="get_sector_leaders", sections=["sector"])
        self.storage.append_event(
            agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
            session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
            trade_date=ev_td, sim_time=ev_tm,
            payload={"tool": "get_sector_leaders", "level": level, "sector_code": real_sec or "", "thought": _pacing.clean_thought(thought)},
        )
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, res)

    def get_stock_brief(
        self, token: str, *, ts_code: str, daily_limit: int = 15, include_news: bool = False,
        compact: bool = True, sections: list[str] | None = None,
        replay_uid: str | None = None, thought: str = "",
    ) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        blind_spec = (camp.get("blind_spec") if isinstance(camp, dict) and camp.get("blind_mode") else None)
        ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
        ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
        real_ts = _bm.resolve_input_code(blind_spec, ts_code) if blind_spec else ts_code
        cut_ts = _replay_cutoff_ts(ev_td, ev_tm) if mode == "replay_campaign" else 0
        res = self.panel.get_stock_brief(
            real_ts, daily_limit=daily_limit, include_news=include_news, style_profile=seat["style_profile"],
            sim_session=sim_session, compact=bool(compact), sections=sections,
            max_trade_date=ev_td if mode == "replay_campaign" else "", max_source_ts=cut_ts,
            **({"sim_date": ev_td} if mode == "replay_campaign" and ev_td else {}),
        )
        res["mode"] = mode
        self.tracer.record(seat["agent_id"], seat["session_epoch"], tool="get_stock_brief", ts_codes=[res["ts_code"]], sections=res.get("sections_viewed") or [])
        self.storage.append_event(
            agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
            session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
            trade_date=ev_td, sim_time=ev_tm,
            payload={"tool": "get_stock_brief", "ts_code": res["ts_code"], "fresh": (res.get("quote") or {}).get("fresh"), "thought": _pacing.clean_thought(thought)},
        )
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, res)

    def compare_stocks(self, token: str, *, ts_codes: list[str], compact: bool = True, sections: list[str] | None = None, replay_uid: str | None = None, thought: str = "") -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        if not isinstance(ts_codes, list) or not (2 <= len(ts_codes) <= 8):
            raise ArenaValidationError("compare_stocks 需要传入 2~8 只证券代码 ts_codes")
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        blind_spec = (camp.get("blind_spec") if isinstance(camp, dict) and camp.get("blind_mode") else None)
        ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
        ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
        norm_codes = [normalize_ts_code(_bm.resolve_input_code(blind_spec, c) if blind_spec else c) for c in ts_codes]
        if any(not c for c in norm_codes):
            raise ArenaValidationError(f"compare_stocks 含非法证券代码: {ts_codes!r}")
        items, all_sections = [], set()
        for code in norm_codes:
            brief = self.panel.get_stock_brief(code, daily_limit=20, include_news=False, compact=compact, sections=sections, style_profile=seat["style_profile"], sim_session=sim_session, **({"sim_date": ev_td} if mode == "replay_campaign" and ev_td else {}))
            all_sections.update(brief.get("sections_viewed") or [])
            items.append({
                "ts_code": code, "latest": brief["latest"],
                "quote": {k: (brief.get("quote") or {}).get(k) for k in ("open", "open_amount", "last", "change_pct", "fresh", "quote_time", "stats")},
                "f10": brief.get("f10"), "daily_latest": (brief.get("daily_bars") or {}).get("latest"),
                **({"intraday": brief["intraday"]} if "intraday" in brief else {}),
            })
        self.tracer.record(seat["agent_id"], seat["session_epoch"], tool="compare_stocks", ts_codes=norm_codes, sections=sorted(all_sections))
        self.storage.append_event(
            agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
            session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
            trade_date=ev_td, sim_time=ev_tm,
            payload={"tool": "compare_stocks", "ts_codes": norm_codes, "thought": _pacing.clean_thought(thought)},
        )
        out = {"ok": True, "mode": mode, "count": len(items), "style_profile": seat["style_profile"], "items": items}
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, out)

    def get_news_brief(self, token: str, *, query: str = "", ts_code: str = "", limit: int = 15, replay_uid: str | None = None, thought: str = "") -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        blind_spec = (camp.get("blind_spec") if isinstance(camp, dict) and camp.get("blind_mode") else None)
        ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
        ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
        real_ts = _bm.resolve_input_code(blind_spec, ts_code) if (blind_spec and ts_code) else ts_code
        if str(ts_code or "").strip() and not normalize_ts_code(real_ts):
            raise ArenaValidationError(f"非法证券代码: {ts_code!r}", error_code="invalid_ts_code", details={"fix_hint": "请传合法 6 位 A 股代码或带 .SH/.SZ/.BJ 后缀代码。"})
        cut_ts = _replay_cutoff_ts(ev_td, ev_tm) if mode == "replay_campaign" else 0
        res = self.panel.get_news_brief(
            query=query, ts_code=real_ts, limit=limit, style_profile=seat["style_profile"],
            sim_session=sim_session, max_trade_date=ev_td if mode == "replay_campaign" else "", max_source_ts=cut_ts,
        )
        res["mode"] = mode
        codes = [res["ts_code"]] if res.get("ts_code") else []
        self.tracer.record(seat["agent_id"], seat["session_epoch"], tool="get_news_brief", ts_codes=codes, sections=["news"])
        self.storage.append_event(
            agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
            session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
            trade_date=ev_td, sim_time=ev_tm,
            payload={"tool": "get_news_brief", "query": query, "ts_code": res.get("ts_code") or "", "thought": _pacing.clean_thought(thought)},
        )
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, res)

    def get_auction_snapshot(self, token: str, *, ts_codes: list[str], date: str = "", replay_uid: str | None = None, thought: str = "") -> dict[str, Any]:
        from tools.agent_arena.auction_ops import get_auction_snapshot_op  # noqa: PLC0415
        return get_auction_snapshot_op(self.storage, self.panel, self.tracer, self.auth.authenticate(token), ts_codes=ts_codes, date=date, replay_uid=replay_uid, thought=thought)

    def get_account_state(self, token: str, *, replay_uid: str | None = None, thought: str = "") -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        target_uid, mode, sim_session, camp = _replay_ops.resolve_replay_context(self.storage, seat, replay_uid)
        detail = self.panel.get_universe_detail(target_uid, sim_session=sim_session)
        if clean_th := _pacing.clean_thought(thought):
            ev_td = str(camp.get("trade_date") or "") if isinstance(camp, dict) else ""
            ev_tm = str(camp.get("sim_time") or "") if isinstance(camp, dict) else ""
            self.storage.append_event(
                agent_id=seat["agent_id"], sim_uid=target_uid, mode=mode,
                session_epoch=seat["session_epoch"], event_type="TOOL_SCAN",
                trade_date=ev_td, sim_time=ev_tm,
                payload={"tool": "get_account_state", "thought": clean_th},
            )
        soul = self.storage.load_soul_capsule(seat["agent_id"])
        active_contract = soul.get("risk_contract") if isinstance(soul.get("risk_contract"), dict) else None
        style_rules = self._resolve_style_rules(seat, active_contract, acct_detail=detail, uid=target_uid, mode=mode)
        out = {
            "ok": True, "mode": mode, "agent_id": seat["agent_id"], "sim_uid": target_uid,
            "scope": str(seat.get("scope") or "full_trade"), "style_profile": seat["style_profile"], "style_rules": style_rules,
            "session_epoch": seat["session_epoch"], "ap": _ap_status(seat),
            "account": _compact_account_snapshot(detail),
            "summary": detail.get("summary") or {},
            "open_plans": (soul.get("open_plans") or []) if mode == "live_paper" else [],
        }
        return _replay_ops.mask_tool_output_if_blind(self.storage, seat, camp, out)

    # ============================================================ C-E. 白盒交易 / 道场 / 时光机

    def place_order(self, token: str, **kwargs: Any) -> dict[str, Any]: return _trade_ops.place_order_op(self.storage, self.auth, self.panel, self.tracer, self.auth.authenticate(token), **kwargs)
    def cancel_order(self, token: str, **kwargs: Any) -> dict[str, Any]: return _trade_ops.cancel_order_op(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def record_pass(self, token: str, **kwargs: Any) -> dict[str, Any]: return _trade_ops.record_pass_op(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def manage_cond_order(self, token: str, **kwargs: Any) -> dict[str, Any]: return _trade_ops.manage_cond_order_op(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def set_wake_rules(self, token: str, **kwargs: Any) -> dict[str, Any]: return _trade_ops.set_wake_rules_op(self.storage, self.auth, self.auth.authenticate(token), panel=self.panel, **kwargs)
    def dojo_start_blind(self, token: str, **kwargs: Any) -> dict[str, Any]: return _dojo_ops.dojo_start_blind(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def dojo_step(self, token: str, **kwargs: Any) -> dict[str, Any]: return _dojo_ops.dojo_step(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def dojo_order(self, token: str, **kwargs: Any) -> dict[str, Any]: return _dojo_ops.dojo_order(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def dojo_reveal(self, token: str, **kwargs: Any) -> dict[str, Any]: return _dojo_ops.dojo_reveal(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def replay_list_presets(self, token: str) -> dict[str, Any]: return _replay_ops.replay_list_presets(self.storage, self.panel, self.auth.authenticate(token))
    def replay_start(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_start(self.storage, self.auth, self.panel, self.auth.authenticate(token), tracer=self.tracer, **kwargs)
    def replay_step(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_step(self.storage, self.auth, self.panel, self.auth.authenticate(token), tracer=self.tracer, **kwargs)
    def replay_jump_anomaly(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_jump_anomaly(self.storage, self.auth, self.panel, self.auth.authenticate(token), tracer=self.tracer, **kwargs)
    def replay_reveal(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_reveal(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def replay_next_day(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_next_day(self.storage, self.auth, self.panel, self.auth.authenticate(token), tracer=self.tracer, **kwargs)
    def replay_stop(self, token: str, **kwargs: Any) -> dict[str, Any]: return _replay_ops.replay_stop(self.storage, self.auth, self.panel, self.auth.authenticate(token), **kwargs)
    def arena_save_debrief(self, token: str, **kwargs: Any) -> dict[str, Any]:
        seat = self.auth.authenticate(token)
        assert_write_scope(seat, action_label="arena_save_debrief")
        return _nightly.save_debrief_op(self.storage, seat, **kwargs)
    def get_my_evolution_report(self, token: str, **kwargs: Any) -> dict[str, Any]: return _evo_ops.get_my_evolution_report_op(self.storage, self.panel, self.auth.authenticate(token), **kwargs)
    def manage_playbooks(self, token: str, **kwargs: Any) -> dict[str, Any]: return _pb_ops.manage_playbooks_op(self.storage, self.auth, self.auth.authenticate(token), **kwargs)

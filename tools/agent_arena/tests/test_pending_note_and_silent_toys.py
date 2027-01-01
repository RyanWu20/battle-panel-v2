# -*- coding: utf-8 -*-
"""tools/agent_arena/tests/test_pending_note_and_silent_toys.py · Package A 单槽捎话 90s 租约回执、跨日过期、副本隔离与鱼干木鱼零泄漏单测。"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any

from app.plugins.agent_arena import pending_note as _plugin_pnote
from app.plugins.agent_arena.store import ArenaPluginStore
from tools.agent_arena.auth import AuthManager
from tools.agent_arena.pending_note_ops import (
    ack_pending_note,
    claim_pending_note,
    pending_note_path,
)
from tools.agent_arena.service import ArenaService
from tools.agent_arena.storage import ArenaStorage, TZ_SH, read_json_safe
from tools.agent_arena.wake_loop import run_once


class _FakeWakePanel:
    def get_market_overview(self, **_kw: Any) -> dict[str, Any]:
        return {"latest": {"trade_date": "20261228", "amv_regime": "BULL", "position_cap_pct": 80, "emotion_score": 66, "panic_state": "CALM"}}

    def get_sector_leaders(self, **_kw: Any) -> dict[str, Any]:
        return {"mainline_top": [], "rank_top": []}

    def get_stock_brief(self, ts_code: str, **_kw: Any) -> dict[str, Any]:
        return {"ts_code": ts_code, "quote": {"last": 13.2, "change_pct": 3.5, "fresh": True}, "latest": {"last": 13.2, "change_pct": 3.5}}

    def get_universe_detail(self, sim_uid: str, **_kw: Any) -> dict[str, Any]:
        return {"universe": {"uid": sim_uid, "cash": 500000.0, "realized_pnl": 0.0}, "summary": {"equity": 500000.0}, "positions_list": []}

    def ensure_live_universe(self, sim_uid: str, name: str, **_kw: Any) -> dict[str, Any]:
        return {"uid": sim_uid, "name": name}


def _setup_online_seat(arena_dir: Path, aid: str = "cat_note") -> tuple[ArenaPluginStore, ArenaStorage, str]:
    pstore = ArenaPluginStore(base_dir=arena_dir)
    storage = ArenaStorage(base_dir=arena_dir)
    auth = AuthManager(storage)
    _, tok = auth.create_seat(aid, "捎话测试猫", wake_transport="webhook")
    storage.mutate_seat(aid, lambda s: s.update({
        "status": "ONLINE",
        "session_epoch": 1,
        "ap_date": "20261228",
        "ap_used_today": 0,
        "wake_transport": "webhook",
        "wake_target": "http://127.0.0.1:19999/wake",
    }))
    storage.save_wake_rules(aid, [
        {"rule_id": "r_px", "type": "price_above", "ts_code": "000001.SZ", "threshold": 12.5, "cooldown_min": 0.5, "enabled": True},
    ])
    return pstore, storage, tok


def test_pending_note_90s_claim_lease_retry_on_429_and_exact_ack(tmp_path: Path) -> None:
    pstore, storage, _ = _setup_online_seat(tmp_path / "arena", "cat_lease")
    panel = _FakeWakePanel()
    t0 = _dt.datetime(2026, 12, 28, 10, 15, 0, tzinfo=TZ_SH)
    written = _plugin_pnote.set_pending_note(pstore, "cat_lease", "早盘若冲高缩量先别急着追后排", now_dt=t0)
    assert written["status"] == "PENDING"

    # 第 1 次自然唤醒遭遇 429 投递失败：进入 CLAIMED 90s 租约，绝不提前标 DELIVERED 静默丢话
    delivered_prompts: list[str] = []

    def _post_429(_url: str, *, json: dict[str, Any], timeout: float) -> Any:
        _ = (json, timeout)
        return type("Resp", (), {"status_code": 429})()

    r1 = run_once(storage, panel, now=t0 + _dt.timedelta(seconds=10), include_fixed_pulses=False, http_post=_post_429)
    assert len(r1["hits"]) == 1 and r1["hits"][0]["delivery"]["delivered"] is False
    doc_claimed = read_json_safe(pending_note_path(storage, "cat_lease"), {})
    assert doc_claimed["status"] == "CLAIMED"
    assert doc_claimed["claimed_wake_id"] == r1["hits"][0]["wake_id"]

    # 90s 租约未到期内（+40s）并发认领返回 None，防重复双发
    assert claim_pending_note(storage, "cat_lease", "wk_concurrent", t0 + _dt.timedelta(seconds=50)) is None

    # 超过 90s 租约后（+110s），下一次自然唤醒自动重领并注入 wake_prompt 末尾，200 送达后精确标 DELIVERED
    def _post_200(_url: str, *, json: dict[str, Any], timeout: float) -> Any:
        _ = timeout
        delivered_prompts.append(str(json.get("wake_prompt") or ""))
        return type("Resp", (), {"status_code": 200})()

    r2 = run_once(storage, panel, now=t0 + _dt.timedelta(seconds=115), include_fixed_pulses=False, http_post=_post_200)
    assert len(r2["hits"]) == 1 and r2["hits"][0]["delivery"]["delivered"] is True
    assert len(delivered_prompts) == 1
    assert delivered_prompts[0].splitlines()[-1] == "- 💌 主人顺路捎话（留于 10:15）：早盘若冲高缩量先别急着追后排"

    doc_done = read_json_safe(pending_note_path(storage, "cat_lease"), {})
    assert doc_done["status"] == "DELIVERED"
    # 后续自然唤醒不再重复注入已送达的旧话
    r3 = run_once(storage, panel, now=t0 + _dt.timedelta(seconds=180), include_fixed_pulses=False, http_post=_post_200)
    assert len(r3["hits"]) == 1
    assert "主人顺路捎话" not in delivered_prompts[-1]


def test_ack_pending_note_never_clobbers_newer_overwritten_note(tmp_path: Path) -> None:
    pstore, storage, _ = _setup_online_seat(tmp_path / "arena", "cat_race")
    t0 = _dt.datetime(2026, 12, 28, 10, 20, 0, tzinfo=TZ_SH)
    old_note = _plugin_pnote.set_pending_note(pstore, "cat_race", "第一句旧话", now_dt=t0)
    claimed = claim_pending_note(storage, "cat_race", "wk_in_flight", t0 + _dt.timedelta(seconds=2))
    assert claimed is not None and claimed["note_id"] == old_note["note_id"]

    # 唤醒飞行途中主人刚覆盖写了一句新话
    new_note = _plugin_pnote.set_pending_note(pstore, "cat_race", "唤醒途中主人新改的话", now_dt=t0 + _dt.timedelta(seconds=5))
    assert new_note["note_id"] != old_note["note_id"]

    # 旧唤醒回执按 (old_note_id, wk_in_flight) 校验不匹配，绝不误标新话为 DELIVERED
    acked = ack_pending_note(storage, "cat_race", note_id=old_note["note_id"], wake_id="wk_in_flight", now_dt=t0 + _dt.timedelta(seconds=8))
    assert acked is False
    cur = read_json_safe(pending_note_path(storage, "cat_race"), {})
    assert cur["note_id"] == new_note["note_id"] and cur["status"] == "PENDING" and cur["text"] == "唤醒途中主人新改的话"


def test_pending_note_cross_day_close_expiry_and_replay_isolation(tmp_path: Path) -> None:
    pstore, storage, _ = _setup_online_seat(tmp_path / "arena", "cat_exp")
    # 1) 前序交易日（周五 2026-12-25 14:30 < 15:05）留下的盘中话 -> 周一 2026-12-28 09:25 自动标 EXPIRED 不再注入
    fri_intraday = _dt.datetime(2026, 12, 25, 14, 30, 0, tzinfo=TZ_SH)
    _plugin_pnote.set_pending_note(pstore, "cat_exp", "周五尾盘别追高", now_dt=fri_intraday)
    mon_open = _dt.datetime(2026, 12, 28, 9, 25, 0, tzinfo=TZ_SH)
    assert claim_pending_note(storage, "cat_exp", "wk_mon1", mon_open, holidays=set()) is None
    assert read_json_safe(pending_note_path(storage, "cat_exp"), {})["status"] == "EXPIRED"

    # 2) 周五收盘后（15:30 >= 15:05）留给下周的话 -> 周一 09:25 正常有效并认领
    fri_post = _dt.datetime(2026, 12, 25, 15, 30, 0, tzinfo=TZ_SH)
    _plugin_pnote.set_pending_note(pstore, "cat_exp", "周一早盘观察算力前排竞价", now_dt=fri_post)
    claimed_mon = claim_pending_note(storage, "cat_exp", "wk_mon2", mon_open, holidays=set())
    assert claimed_mon is not None and claimed_mon["text"] == "周一早盘观察算力前排竞价"

    # 3) 处于 ACTIVE replay_campaign 期间，wake_loop 绝不认领实盘捎话（严防实盘信息混入盲测副本）
    _plugin_pnote.set_pending_note(pstore, "cat_exp", "实盘专属提醒，禁入副本", now_dt=mon_open)
    storage.upsert_replay_campaign("cat_exp", {
        "replay_uid": "tm_blind_1", "agent_id": "cat_exp", "name": "盲测副本", "status": "ACTIVE",
        "blind_mode": True, "start_date": "20261101", "trade_date": "20261102", "sim_time": "10:00:00",
        "day_index": 2, "campaign_days": 5,
    })
    storage.mutate_seat("cat_exp", lambda s: s.update({"active_replay_uid": "tm_blind_1", "wake_transport": "inbox_only"}))
    r_rep = run_once(storage, _FakeWakePanel(), now=_dt.datetime(2026, 12, 28, 10, 0, 0, tzinfo=TZ_SH), include_fixed_pulses=False)
    assert len(r_rep["hits"]) == 1
    inbox_items, _ = storage.read_wake_inbox("cat_exp", unread_only=False, limit=5)
    assert "实盘专属提醒" not in str(inbox_items[-1].get("wake_prompt") or "")
    assert read_json_safe(pending_note_path(storage, "cat_exp"), {})["status"] == "PENDING"


def test_fish_and_woodfish_zero_agent_leakage_in_resume_and_coaching_feedback(tmp_path: Path) -> None:
    _, storage, tok = _setup_online_seat(tmp_path / "arena", "cat_silent")
    panel = _FakeWakePanel()
    svc = ArenaService(storage, AuthManager(storage), panel)

    # 模拟磁盘上残留历史旧版 top_gems / top_mistakes 与未读 gem / mistake 记录，外加 1 条合法师父锦囊
    cap = storage.load_soul_capsule("cat_silent")
    cap["top_gems"] = ["历史残留绝学不应被AI看见"]
    cap["top_mistakes"] = ["历史残留错题不应被AI看见"]
    cap["fish_count"] = 18
    cap["woodfish_count"] = 7
    storage.save_soul_capsule("cat_silent", cap)

    storage.append_coaching("cat_silent", {"id": "c_gem", "kind": "gem", "stamp": "fish_gem", "note": "赏鱼干密语"})
    storage.append_coaching("cat_silent", {"id": "c_mis", "kind": "mistake", "stamp": "woodfish_mistake", "note": "敲木鱼密语"})
    storage.append_coaching("cat_silent", {"id": "c_lf", "kind": "lifeline", "note": "[拦单风控提示] 注意仓位上限"})

    resumed = svc.arena_resume(tok)
    assert resumed["soul_capsule"]["top_gems"] == []
    assert resumed["soul_capsule"]["top_mistakes"] == []
    assert resumed["unread_coaching_count"] == 1
    assert [x["id"] for x in resumed["unread_coaching"]] == ["c_lf"]
    assert "赏鱼干密语" not in str(resumed) and "敲木鱼密语" not in str(resumed)

    fb = svc.get_coaching_feedback(tok, unread_only=True, mark_read=True)
    assert fb["top_gems"] == [] and fb["top_mistakes"] == []
    assert fb["count"] == 1 and [x["id"] for x in fb["items"]] == ["c_lf"]
    assert fb["unread_remaining"] == 0

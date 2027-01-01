# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/tests/test_package_b_v093.py · Package B 一键随机副本、120日预热、防连抽降级、双层超额 Alpha 与同票交锋皇冠/银盾单测（零 create_app）。"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.plugins.agent_arena import crossfire as _cf, random_dungeon as _rdun
from app.plugins.agent_arena.backend import register
from app.plugins.agent_arena.store import ArenaPluginStore, atomic_write_json_file


class _FakeCtx:
    def __init__(self, data_dir: Path, db_path: Path) -> None:
        self.id = "agent_arena"
        self.data_dir = data_dir
        self.config = {"mcp_port": 8819}
        self._db_path = db_path
        self.quotes = None

    def db_read(self, name: str) -> sqlite3.Connection:
        if name != "track_pool.db":
            raise FileNotFoundError(name)
        return sqlite3.connect(str(self._db_path))

    def json_read(self, name: str) -> Any:
        assert name == "stock_names"
        return {"names": {"000938": "紫光股份", "300308": "中际旭创", "600519": "贵州茅台"}}


def _build_weekday_calendar(start: _dt.date, count: int) -> list[str]:
    out: list[str] = []
    cur = start
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.strftime("%Y%m%d"))
        cur += _dt.timedelta(days=1)
    return out


def _seed_regime_db(db_path: Path) -> list[str]:
    """构造 165 个工作日基准日线（前 120 日预热，后 45 日完整覆盖顺风主升/震荡轮动/急跌逆风/冰点修复四桶 + 今日未封板日）。"""
    dates = _build_weekday_calendar(_dt.date(2026, 3, 2), 166)
    closes: list[float] = [3000.0]
    for i in range(1, len(dates)):
        prev = closes[-1]
        if i < 122:
            # 平稳微幅震荡预热区
            closes.append(round(prev * (1.001 if i % 2 == 0 else 0.999), 2))
        elif 122 <= i <= 128:
            # 顺风主升：单日稳步 +0.9%，5日累计 > +3.5% 且回撤 0
            closes.append(round(prev * 1.009, 2))
        elif 129 <= i <= 135:
            # 急跌逆风：连续下跌 -1.4%，5日累计 < -5% -> 同时为后续制造 R_pre5 <= -4%
            closes.append(round(prev * 0.986, 2))
        elif 136 <= i <= 141:
            # 冰点修复：在急跌后快速反弹 +0.8%/日 -> R_pre5 <= -4% 且 R >= +1.5%
            closes.append(round(prev * 1.008, 2))
        else:
            # 震荡轮动
            closes.append(round(prev * (1.002 if i % 2 == 0 else 0.998), 2))

    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, low REAL, close REAL)")
    rows = [("000001.SH", d, c * 0.995, c) for d, c in zip(dates, closes)]
    for d in dates[-30:]:
        rows.append(("000938.SZ", d, 25.0, 26.36))
        rows.append(("300308.SZ", d, 390.0, 400.0))
        rows.append(("600519.SH", d, 1490.0, 1500.0))
    conn.executemany("INSERT INTO kline (ts_code, trade_date, low, close) VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    return dates


def test_random_dungeon_120d_warmup_four_regimes_blind_secrecy_and_cohort_idempotency(tmp_path: Path) -> None:
    arena_dir = tmp_path / "arena"
    sim_dir = tmp_path / "sim"
    db_path = tmp_path / "track_pool.db"
    dates = _seed_regime_db(db_path)
    today_unsealed = dates[-1]
    ctx = _FakeCtx(arena_dir, db_path)
    app = FastAPI()
    app.include_router(register(ctx, sim_base_dir=sim_dir), prefix="/api/p/agent_arena")
    client = TestClient(app)

    client.post("/api/p/agent_arena/seats", json={"agent_id": "cat_a", "name": "游资猫A"})
    client.post("/api/p/agent_arena/seats", json={"agent_id": "cat_b", "name": "趋势猫B"})
    store = ArenaPluginStore(base_dir=arena_dir)
    # 未报到席位拒绝开考，报到上线后放行
    bad_pending = client.post("/api/p/agent_arena/derby/random_launch", json={"agent_ids": ["cat_a"], "campaign_days": 5})
    assert bad_pending.status_code == 400 and "报到" in bad_pending.json()["detail"]
    reg = json.loads(store.registry_path.read_text(encoding="utf-8"))
    reg["agents"]["cat_a"]["status"] = "ONLINE"
    reg["agents"]["cat_b"]["status"] = "ONLINE"
    atomic_write_json_file(store.registry_path, reg, indent=2)

    # 1) 四桶体制分类器均能精准采样，且严格满足 >=120 日指标预热与剔除今日未封板日期
    for bucket in ("tailwind_rally", "headwind_drop", "ice_recovery", "range_rotation"):
        win = _rdun.sample_random_dungeon_window(
            ctx, store, seat_ids=["cat_a", "cat_b"], campaign_days=5,
            regime_filter=bucket, today_d8=today_unsealed, minute_bounds=False, seed=42,
        )
        assert win["regime_tag"] == bucket
        assert win["warmup_days_before"] >= 120
        assert win["start_date"] >= dates[120]
        assert today_unsealed not in win["dates"]

    # 2) 多宠原子 cohort_id 一键随机开考 + 盲测期对宠物与响应 100% 隐藏真实日期与体制标签 + client_request_id 防重入
    res = _rdun.launch_random_dungeon(
        ctx, store,
        {
            "agent_ids": ["cat_a", "cat_b"],
            "campaign_days": 5,
            "regime_filter": "random",
            "blind_mode": True,
            "client_request_id": "req_click_once_01",
        },
        today_d8=today_unsealed,
        minute_bounds=False,
        seed=7,
    )
    assert res["ok"] is True and res["deduplicated"] is False
    assert res["cohort_id"].startswith("coh_")
    assert res["title"].startswith("神秘随机副本 #")
    assert res["start_date"] == "" and res["regime_tag"] == "sealed" and res["regime_label"] == "完赛揭晓"
    assert res["count"] == 2

    # 检查发给两只猫的提示词：同卷锁定同一 sealed preset_id，绝不泄漏任何真实 YYYYMMDD 日期或四桶体制名！
    rnd_saved = _rdun.load_random_dungeons(store)["dungeons"][res["cohort_id"]]
    real_sd = rnd_saved["start_date"]
    real_reg_lbl = rnd_saved["regime_label"]
    for item in res["items"]:
        prompt = item["exam_prompt"]
        assert real_sd not in prompt
        assert real_reg_lbl not in prompt
        assert f'preset_id="rnd_{res["dungeon_code"]}"' in prompt

    # 连点同一 client_request_id 幂等防重入
    dup = _rdun.launch_random_dungeon(
        ctx, store,
        {"agent_ids": ["cat_a", "cat_b"], "campaign_days": 5, "client_request_id": "req_click_once_01"},
        today_d8=today_unsealed, minute_bounds=False,
    )
    assert dup["deduplicated"] is True
    assert dup["cohort_id"] == res["cohort_id"]

    # HTTP 路由验证 + 休战席位拦截 + 分钟线缺失 fail-closed 护栏
    no_min = client.post("/api/p/agent_arena/derby/random_launch", json={"agent_ids": ["cat_a"], "campaign_days": 5})
    assert no_min.status_code == 400 and "分钟线" in no_min.json()["detail"]
    client.post("/api/p/agent_arena/seats/cat_b/pause", json={"paused": True})
    bad_pause = client.post("/api/p/agent_arena/derby/random_launch", json={"agent_ids": ["cat_a", "cat_b"], "campaign_days": 5})
    assert bad_pause.status_code == 400
    assert "休战" in bad_pause.json()["detail"]


def test_anti_repeat_overlap_filter_and_deterministic_degrade_ladder(tmp_path: Path) -> None:
    arena_dir = tmp_path / "arena"
    db_path = tmp_path / "track_pool.db"
    # 构造恰好 120 预热 + 6 个可选日 + 1 个今日 = 127 日（对于 L=5 仅有 idx=120 与 idx=121 两个候选窗口，高度重叠 4 天 >= ceil(0.4*5)=2）
    dates = _build_weekday_calendar(_dt.date(2026, 1, 5), 127)
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, low REAL, close REAL)")
    conn.executemany("INSERT INTO kline VALUES (?, ?, ?, ?)", [("000001.SH", d, 2990.0, 3000.0) for d in dates])
    conn.commit()
    conn.close()

    ctx = _FakeCtx(arena_dir, db_path)
    store = ArenaPluginStore(base_dir=arena_dir)
    store.create_seat("solo_cat", "独闯猫")

    # 先放入最近 1 场 idx=120 (dates[120..124])：strict_k10 下 idx=121 与之重叠 4 天 >= 2 被拦截，自动降级至 exact_exclude_k10 抽中 idx=121！
    atomic_write_json_file(store.replay_campaigns_path("solo_cat"), {
        "schema_version": 1, "agent_id": "solo_cat",
        "campaigns": {
            "u1": {"replay_uid": "u1", "start_date": dates[120], "campaign_days": 5, "status": "FINISHED", "started_at": "2026-12-20 10:00:00"},
        },
    }, indent=2)
    w1 = _rdun.sample_random_dungeon_window(
        ctx, store, seat_ids=["solo_cat"], campaign_days=5, today_d8=dates[-1], minute_bounds=False, seed=1,
    )
    assert w1["degrade_level"] == "exact_exclude_k10"
    assert w1["start_date"] == dates[121]

    # 当两个候选窗口全都在最近 2 场考过时，确定性降级至 oldest_reuse 挑出最久远的 dates[120]
    atomic_write_json_file(store.replay_campaigns_path("solo_cat"), {
        "schema_version": 1, "agent_id": "solo_cat",
        "campaigns": {
            "u1": {"replay_uid": "u1", "start_date": dates[120], "campaign_days": 5, "status": "FINISHED", "started_at": "2026-12-20 10:00:00"},
            "u2": {"replay_uid": "u2", "start_date": dates[121], "campaign_days": 5, "status": "FINISHED", "started_at": "2026-12-25 10:00:00"},
        },
    }, indent=2)
    w2 = _rdun.sample_random_dungeon_window(
        ctx, store, seat_ids=["solo_cat"], campaign_days=5, today_d8=dates[-1], minute_bounds=False, seed=1,
    )
    assert w2["degrade_level"] == "oldest_reuse"
    assert w2["start_date"] == dates[120]


def test_crossfire_zero_fill_filter_100_share_scalp_mtm_and_three_state_badges(tmp_path: Path) -> None:
    arena_dir = tmp_path / "arena"
    sim_dir = tmp_path / "sim"
    db_path = tmp_path / "track_pool.db"
    dates = _seed_regime_db(db_path)
    ctx = _FakeCtx(arena_dir, db_path)

    # 1) 0 成交撤单/拒单（含 qty=1000 但 filled_qty=0 的异常 ORDER_FILL/executions）严禁混入交锋榜，且同日同价分批真成交绝不漏记！
    unfilled_res = _cf.detect_crossfire_alerts(ctx, [
        {"agent_id": "a", "name": "猫A", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [{"event_type": "ORDER_SUBMIT", "trade_date": dates[-5], "sim_time": "09:40", "payload": {"ts_code": "000938.SZ", "side": "BUY", "price": 25.0, "status": "CANCELLED"}}, {"event_type": "ORDER_FILL", "trade_date": dates[-5], "sim_time": "09:41", "payload": {"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "filled_qty": 0, "price": 25.0}}], "executions": [{"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "filled_qty": 0, "price": 25.0, "trade_date": dates[-5]}], "positions": []},
        {"agent_id": "b", "name": "猫B", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [{"event_type": "ORDER_SUBMIT", "trade_date": dates[-5], "sim_time": "09:45", "payload": {"ts_code": "000938.SZ", "side": "SELL", "price": 25.0, "status": "REJECTED"}}], "executions": [], "positions": []},
    ], scope="campaign", ref_end_date=dates[-2])
    assert unfilled_res["summary"]["total"] == 0

    split_res = _cf.detect_crossfire_alerts(ctx, [
        {"agent_id": "split_buyer", "name": "分批建仓猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [], "executions": [
            {"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "price": 22.0, "fee": 0.0, "trade_date": dates[-5], "sim_time": "09:35:05"},
            {"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "price": 22.0, "fee": 0.0, "trade_date": dates[-5], "sim_time": "09:35:45"},
            {"ts_code": "000938.SZ", "side": "SELL", "qty": 2000, "price": 25.0, "fee": 0.0, "trade_date": dates[-4], "sim_time": "10:15:00"},
        ], "positions": []},
        {"agent_id": "single_buyer", "name": "单笔猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [], "executions": [
            {"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "price": 22.0, "fee": 0.0, "trade_date": dates[-5], "sim_time": "09:36:00"},
            {"ts_code": "000938.SZ", "side": "SELL", "qty": 1000, "price": 25.0, "fee": 0.0, "trade_date": dates[-4], "sim_time": "10:15:00"},
        ], "positions": []},
    ], scope="campaign", ref_end_date=dates[-2])
    assert split_res["items"][0]["winner_agent_id"] == "split_buyer"
    assert split_res["items"][0]["sides"][0]["net_pnl"] == 6000.0
    assert split_res["items"][0]["sides"][0]["account_contribution_pct"] == 1.2

    # 2) 防 100 股刷胜率 & 期末锁仓盯市：
    # 猫A 买 100 股 @ 22.00 卖 @ 26.40（单票收益率 +20%，但仅赚 +440 元 = 净值贡献 +0.09%）
    # 猫B 买 4400 股 @ 22.40 一直持仓到期末收盘价 26.36（未平仓期末盯市浮盈 +17413 元 = 净值贡献 +3.48%）
    # 必须判猫B 摘得 👑 大金冠！
    crown_res = _cf.detect_crossfire_alerts(ctx, [
        {
            "agent_id": "scalper", "name": "一手刷子猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [],
            "executions": [
                {"ts_code": "000938.SZ", "side": "BUY", "qty": 100, "price": 22.0, "fee": 0.25, "trade_date": dates[-5], "sim_time": "09:35"},
                {"ts_code": "000938.SZ", "side": "SELL", "qty": 100, "price": 26.4, "fee": 1.60, "trade_date": dates[-4], "sim_time": "10:15"},
            ],
            "positions": [],
        },
        {
            "agent_id": "holder", "name": "重仓锁盈猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [],
            "executions": [
                {"ts_code": "000938.SZ", "side": "BUY", "qty": 4400, "price": 22.40, "fee": 10.85, "trade_date": dates[-5], "sim_time": "10:00"},
            ],
            "positions": [{"ts_code": "000938.SZ", "qty": 4400, "avg_cost": 22.4025, "last_price": 26.36}],
        },
    ], scope="campaign", ref_end_date=dates[-2])
    item_crown = crown_res["items"][0]
    assert item_crown["crown_state"] == "gold_crown"
    assert item_crown["winner_agent_id"] == "holder"
    assert item_crown["sides"][0]["agent_id"] == "holder"
    assert item_crown["sides"][0]["badge_kind"] == "gold_crown"
    assert item_crown["sides"][0]["account_contribution_pct"] == 3.48

    # 3) 双亏止损胜出：双方 net_pnl <= 0，少亏方领先 >= 0.05% -> 授予 🛡️ 铁血避险银盾（绝不戴大金冠）
    shield_res = _cf.detect_crossfire_alerts(ctx, [
        {
            "agent_id": "tight_stop", "name": "果断止损猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [],
            "executions": [
                {"ts_code": "300308.SZ", "side": "BUY", "qty": 200, "price": 420.0, "fee": 9.0, "trade_date": dates[-5], "sim_time": "09:40"},
                {"ts_code": "300308.SZ", "side": "SELL", "qty": 200, "price": 405.0, "fee": 48.0, "trade_date": dates[-4], "sim_time": "10:00"},
            ],
            "positions": [],
        },
        {
            "agent_id": "deep_loss", "name": "死扛深套猫", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [],
            "executions": [
                {"ts_code": "300308.SZ", "side": "BUY", "qty": 200, "price": 495.0, "fee": 11.0, "trade_date": dates[-5], "sim_time": "09:40"},
                {"ts_code": "300308.SZ", "side": "SELL", "qty": 200, "price": 435.0, "fee": 53.0, "trade_date": dates[-4], "sim_time": "14:00"},
            ],
            "positions": [],
        },
    ], scope="campaign", ref_end_date=dates[-2])
    item_shield = shield_res["items"][0]
    assert item_shield["crown_state"] == "silver_shield"
    assert item_shield["winner_agent_id"] == "tight_stop"
    assert item_shield["sides"][0]["badge_kind"] == "silver_shield"
    assert "止损少亏" in item_shield["verdict_badge"]

    # 4) |Δ| < 0.05% 平局 & ACTIVE 进行中不提前发冠
    tie_res = _cf.detect_crossfire_alerts(ctx, [
        {"agent_id": "t1", "name": "甲", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [], "executions": [{"ts_code": "600519.SH", "side": "BUY", "qty": 100, "price": 1500.0, "fee": 5.0, "trade_date": dates[-4]}, {"ts_code": "600519.SH", "side": "SELL", "qty": 100, "price": 1501.0, "fee": 5.0, "trade_date": dates[-3]}], "positions": []},
        {"agent_id": "t2", "name": "乙", "initial_cash": 500000.0, "campaign_status": "FINISHED", "events": [], "executions": [{"ts_code": "600519.SH", "side": "BUY", "qty": 100, "price": 1500.0, "fee": 5.0, "trade_date": dates[-4]}, {"ts_code": "600519.SH", "side": "SELL", "qty": 100, "price": 1500.5, "fee": 5.0, "trade_date": dates[-3]}], "positions": []},
    ], scope="campaign", ref_end_date=dates[-2])
    assert tie_res["items"][0]["crown_state"] == "tie"
    assert all(not s["is_winner"] for s in tie_res["items"][0]["sides"])

    act_res = _cf.detect_crossfire_alerts(ctx, [
        {"agent_id": "t1", "name": "甲", "initial_cash": 500000.0, "campaign_status": "ACTIVE", "events": [], "executions": [{"ts_code": "600519.SH", "side": "BUY", "qty": 100, "price": 1500.0, "fee": 5.0, "trade_date": dates[-4]}], "positions": [{"ts_code": "600519.SH", "qty": 100, "avg_cost": 1500.0, "last_price": 1600.0}]},
        {"agent_id": "t2", "name": "乙", "initial_cash": 500000.0, "campaign_status": "ACTIVE", "events": [], "executions": [{"ts_code": "600519.SH", "side": "BUY", "qty": 100, "price": 1500.0, "fee": 5.0, "trade_date": dates[-4]}], "positions": [{"ts_code": "600519.SH", "qty": 100, "avg_cost": 1500.0, "last_price": 1500.0}]},
    ], scope="campaign", ref_end_date=dates[-2])
    assert act_res["items"][0]["crown_state"] == "in_progress"
    assert "进行中" in act_res["items"][0]["verdict_badge"]

    # 5) Tier A + Tier B /derby?scope=campaign&agent_filter=... 端到端校验（盲测未完赛保密 vs 完赛揭晓）
    app = FastAPI()
    app.include_router(register(ctx, sim_base_dir=sim_dir), prefix="/api/p/agent_arena")
    client = TestClient(app)
    client.post("/api/p/agent_arena/seats", json={"agent_id": "p1", "name": "一号"})
    client.post("/api/p/agent_arena/seats", json={"agent_id": "p2", "name": "二号"})
    store = ArenaPluginStore(base_dir=arena_dir)

    for idx_r, sd in enumerate(dates[122:134]):
        cid = f"coh_hist_{idx_r}"
        ed = dates[122 + idx_r + 2]
        for aid, bonus in (("p1", 0.0 if idx_r == 11 else 4.0), ("p2", -1.5)):
            uid = f"tm_{aid}_{idx_r}"
            udir = sim_dir / "universes" / uid
            udir.mkdir(parents=True, exist_ok=True)
            eq_end = 500000.0 * (1.0 + bonus / 100.0)
            (udir / "state.json").write_text(json.dumps({"uid": uid, "mode": "tm_campaign", "initial_cash": 500000.0, "cash": eq_end, "trade_date": ed}), encoding="utf-8")
            cdoc = store.load_replay_campaigns(aid)
            cdoc.setdefault("campaigns", {})[uid] = {
                "replay_uid": uid, "cohort_id": cid, "name": f"随机试炼#{idx_r}", "is_random_dungeon": True,
                "status": "FINISHED", "blind_mode": True, "start_date": sd, "campaign_days": 3,
                "started_at": f"2026-12-20 10:{idx_r:02d}:00", "ended_at": f"2026-12-20 11:{idx_r:02d}:00",
                "final_summary": {"final_equity": eq_end, "return_pct": bonus, "days_completed": 3, "end_date": ed},
            }
            atomic_write_json_file(store.replay_campaigns_path(aid), cdoc, indent=2)

    d_all = client.get("/api/p/agent_arena/derby?scope=campaign&agent_filter=all").json()
    assert d_all["ok"] is True
    assert d_all["progression"]["summary"]["finished_runs"] == 12
    assert len(d_all["progression"]["pet_ma_lines"]) == 2
    assert d_all["progression"]["runs"][-1]["rolling_alpha_10"] is not None
    # 0.0% 空仓保本必须排在 -1.5% 亏损席位之前（防 Python 0.0 or -9999 误排末尾）
    assert d_all["leaderboard"][0]["agent_id"] == "p1"
    assert d_all["leaderboard"][0]["return_pct"] == 0.0
    assert d_all["leaderboard"][1]["return_pct"] == -1.5

    d_p1 = client.get("/api/p/agent_arena/derby?scope=campaign&agent_filter=p1").json()
    assert d_p1["agent_filter"] == "p1"
    assert len(d_p1["progression"]["pet_ma_lines"]) == 1
    assert d_p1["progression"]["pet_ma_lines"][0]["agent_id"] == "p1"

    # 活跃盲测随机副本在完赛前 /derby、/state、/campaigns 与 /campaigns/{uid}/detail 全链路零真日泄漏（且 /campaigns 与 /detail 连真实股票代码也严格遮罩）！
    secret_sd = dates[150]
    secret_iso = f"{secret_sd[:4]}-{secret_sd[4:6]}-{secret_sd[6:8]}"
    secret_md = f"{secret_sd[4:6]}-{secret_sd[6:8]}"
    for aid in ("p1", "p2"):
        auid = f"tm_act_blind_{aid}"
        udir = sim_dir / "universes" / auid
        udir.mkdir(parents=True, exist_ok=True)
        (udir / "state.json").write_text(json.dumps({
            "uid": auid, "mode": "tm_campaign", "initial_cash": 500000.0, "cash": 480000.0,
            "trade_date": secret_sd, "sim_time": "10:15:00",
            "positions": {"000938.SZ": {"qty": 1000, "name": "紫光股份", "avg_cost": 20.0, "last_price": 20.0}},
            "equity_curve": [
                {"date": secret_sd, "time": "09:30:00", "equity": 500000.0, "cash": 500000.0, "market_value": 0.0},
                {"date": secret_sd, "time": "10:15:00", "equity": 500000.0, "cash": 480000.0, "market_value": 20000.0},
            ],
            "meta": {"blind_mode": True, "replay": {"start_date": secret_sd, "day_index": 1, "campaign_days": 5, "breakpoints": [{"time": "10:05", "kind": "limit_up", "ts_code": "000938.SZ", "name": "紫光股份", "detail": f"{secret_iso} 紫光股份(000938)触及涨停"}], "day_history": [{"day_index": 1, "trade_date": secret_sd, "end_equity": 500000.0, "revealed": False}]}},
        }, ensure_ascii=False), encoding="utf-8")
        (udir / "executions.jsonl").write_text(json.dumps({
            "exec_id": f"ex_{aid}", "order_id": f"ord_{aid}", "ts": f"{secret_iso} 10:00:00",
            "trade_date": secret_sd, "sim_time": "10:00:00", "ts_code": "000938.SZ", "name": "紫光股份",
            "side": "BUY", "qty": 1000, "price": 20.0, "amount": 20000.0, "fee": 5.0,
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        seat_obj = store.get_seat(aid)
        assert seat_obj is not None
        store.append_event(
            seat_obj, "ORDER_SUBMIT",
            {"ts_code": "000938.SZ", "side": "BUY", "qty": 1000, "price": 20.0, "thesis": f"确认 STK-A 在 Day-001 ({secret_iso}) 突破"},
            mode="replay_campaign", sim_uid=auid, trade_date=secret_sd, sim_time="10:00:00",
        )
        cdoc = store.load_replay_campaigns(aid)
        cdoc.setdefault("campaigns", {})[auid] = {
            "replay_uid": auid, "cohort_id": "coh_active_secret", "name": "神秘随机副本 #8899 · 顺风主升",
            "is_random_dungeon": True, "status": "ACTIVE", "blind_mode": True,
            "blind_spec": {"enabled": True, "date_to_alias": {secret_sd: "Day-001"}, "date_map": {secret_sd: "Day-001"}, "alias_to_code": {"STK-A": "000938.SZ"}, "code_to_name": {"000938.SZ": "紫光股份"}},
            "start_date": secret_sd, "trade_date": secret_sd, "campaign_days": 5,
            "started_at": "2026-12-28 09:30:00",
        }
        atomic_write_json_file(store.replay_campaigns_path(aid), cdoc, indent=2)
        reg_doc = json.loads(store.registry_path.read_text(encoding="utf-8"))
        reg_doc["agents"][aid]["active_replay_uid"] = auid
        atomic_write_json_file(store.registry_path, reg_doc, indent=2)

    d_sec_resp = client.get("/api/p/agent_arena/derby?scope=campaign&window_key=coh_active_secret")
    d_sec_raw = d_sec_resp.text
    d_sec_json = d_sec_resp.json()
    for forbidden in (secret_sd, secret_iso, secret_md, "000938", "紫光股份"):
        assert forbidden not in d_sec_raw, f"/derby leaked {forbidden}"
    d_act_slice = json.dumps({k: d_sec_json[k] for k in ("selected_window_meta", "active_campaigns", "leaderboard", "crossfire", "track")}, ensure_ascii=False)
    assert "顺风主升" not in d_act_slice
    assert "blind_spec" not in d_sec_raw or '"blind_spec":null' in d_sec_raw

    st_sec_raw = client.get("/api/p/agent_arena/state?agent_id=p1").text
    for forbidden in (secret_sd, secret_iso, "顺风主升"):
        assert forbidden not in st_sec_raw, f"/state leaked {forbidden}"

    cp_sec = client.get("/api/p/agent_arena/seats/p1/campaigns").json()
    cp_act_raw = json.dumps(cp_sec["active"], ensure_ascii=False)
    for forbidden in (secret_sd, secret_iso, "000938", "紫光股份", "顺风主升"):
        assert forbidden not in cp_act_raw, f"/campaigns.active leaked {forbidden}"
    assert cp_sec["active"]["start_date"] == "" and cp_sec["active"]["trade_date"] == "Day-001"

    det_sec = client.get("/api/p/agent_arena/seats/p1/campaigns/tm_act_blind_p1/detail")
    assert det_sec.status_code == 200
    det_body = det_sec.json()
    det_raw = det_sec.text
    assert det_body["summary"]["sealed_blind"] is True
    assert det_body["summary"]["start_date"] == "" and det_body["summary"]["end_date"] == ""
    assert det_body["kline_by_code"] == {}
    for forbidden in (secret_sd, secret_iso, secret_md, "000938", "紫光股份", "顺风主升"):
        assert forbidden not in det_raw, f"ACTIVE /detail leaked {forbidden}"

    # 同场 p1 先归档、p2 仍在 ACTIVE 时：/campaigns.history、/detail 及 /detail?include_siblings=0 仍须全量保密防同卷剧透！
    client.post("/api/p/agent_arena/seats/p1/campaigns/tm_act_blind_p1/archive")
    cp_half_raw = client.get("/api/p/agent_arena/seats/p1/campaigns").text
    det_half_raw = client.get("/api/p/agent_arena/seats/p1/campaigns/tm_act_blind_p1/detail").text
    det_half_nosib_raw = client.get("/api/p/agent_arena/seats/p1/campaigns/tm_act_blind_p1/detail?include_siblings=0").text
    for forbidden in (secret_sd, secret_iso, "顺风主升"):
        assert forbidden not in cp_half_raw, f"half-archived /campaigns leaked {forbidden}"
    for raw_txt in (det_half_raw, det_half_nosib_raw):
        for forbidden in (secret_sd, secret_iso, secret_md, "000938", "紫光股份", "顺风主升"):
            assert forbidden not in raw_txt, f"half-archived /detail leaked {forbidden}"

    # p2 也归档（全员完赛）后，/campaigns 与 /detail(?include_siblings=0) 正式破壁揭晓真实日期与代码
    client.post("/api/p/agent_arena/seats/p2/campaigns/tm_act_blind_p2/archive")
    cp_rev_raw = client.get("/api/p/agent_arena/seats/p1/campaigns").text
    assert secret_iso in cp_rev_raw
    det_rev = client.get("/api/p/agent_arena/seats/p1/campaigns/tm_act_blind_p1/detail?include_siblings=0").json()
    assert det_rev["summary"].get("sealed_blind") is not True
    assert det_rev["summary"]["start_date"] == secret_iso
    assert any(s["ts_code"] == "000938.SZ" for s in det_rev["stocks"])

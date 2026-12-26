# -*- coding: utf-8 -*-
"""T0 End-to-End & Adversarial PIT Audit for `app/plugins/factor/` (Package B/D, zero create_app)."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import types
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import paths
from app.core.contract import PluginContext, SimContext, load_manifest
from app.core.sim_clock import use_sim_context
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_ANCHOR = Path(__file__).resolve().parents[1] / "backend.py"
_backend = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "backend")
_store = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "tensor_store")
_bridge = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_bridge")


def _build_synthetic_dbs(db_dir: Path, *, break_board_close_20250827: bool = False):
    rng = np.random.default_rng(20261227)
    tp = sqlite3.connect(db_dir / "track_pool.db")
    tp.executescript("""
        CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL, PRIMARY KEY(ts_code, trade_date));
        CREATE TABLE factor (ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL, PRIMARY KEY(ts_code, trade_date));
        CREATE TABLE corp_action (ts_code TEXT, event_date INTEGER, m REAL, c REAL, PRIMARY KEY(ts_code, event_date));
        CREATE TABLE float_shares_events (ts_code TEXT, eff_date TEXT, category INTEGER, float_shares REAL, total_shares REAL, PRIMARY KEY(ts_code, eff_date, category));
        CREATE TABLE fundamental (ts_code TEXT, report_date TEXT, announce_time TEXT, roe REAL, gross_margin REAL, PRIMARY KEY(ts_code, report_date));
        CREATE TABLE sentiment (trade_date TEXT PRIMARY KEY, zt_total REAL, dt_total REAL, up_cnt REAL, down_cnt REAL);
        CREATE TABLE signal (ts_code TEXT, trade_date TEXT, signal_type TEXT);
    """)

    start = datetime(2025, 6, 2)
    dates_d8, dates_iso = [], []
    cur = start
    while len(dates_d8) < 150:
        if cur.weekday() < 5:
            dates_d8.append(cur.strftime("%Y%m%d"))
            dates_iso.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)

    n_stocks = 40
    codes = [f"60{1000 + i:04d}.SH" if i % 2 == 0 else f"00{2000 + i:04d}.SZ" for i in range(n_stocks)]
    k_rows, f_rows, fs_rows, fund_rows = [], [], [], []

    for j, code in enumerate(codes):
        fs_rows.append((code, "20200101", 1, 5e8, 5e8))
        # High ROE group vs low ROE group, with Q2 report announced strictly on dates_d8[95]
        base_roe = 18.0 - 0.35 * j
        late_roe = 5.0 + 0.45 * j
        fund_rows.append((code, "20250331", dates_d8[10], base_roe, 32.0))
        fund_rows.append((code, "20250630", dates_d8[95], late_roe, 36.0))

        px = 12.0 + (j % 7) * 2.0
        # Inject strong monotonic alpha aligned with low volatility & dual-line uptrend for top j<12
        drift = 0.0042 if j < 12 else (-0.0022 if j > 28 else 0.0005)
        vol_scale = 0.006 if j < 12 else (0.028 if j > 28 else 0.014)
        for t, d8 in enumerate(dates_d8):
            r = drift + rng.normal(0.0, vol_scale)
            op = round(px * (1.0 + rng.normal(0.0, 0.002)), 3)
            cl = round(max(2.5, px * (1.0 + r)), 3)
            hi = round(max(op, cl) * (1.0 + abs(rng.normal(0.0, vol_scale * 0.5))), 3)
            lo = round(min(op, cl) * (1.0 - abs(rng.normal(0.0, vol_scale * 0.5))), 3)
            v = float(1.2e7 * (0.7 if j < 12 else 1.4))
            k_rows.append((code, d8, op, hi, lo, cl, v, v * cl))
            f_rows.append((code, d8, 1.0, 0.0))
            px = cl

    tp.executemany("INSERT INTO kline VALUES (?,?,?,?,?,?,?,?)", k_rows)
    tp.executemany("INSERT INTO factor VALUES (?,?,?,?)", f_rows)
    tp.executemany("INSERT INTO float_shares_events VALUES (?,?,?,?,?)", fs_rows)
    tp.executemany("INSERT INTO fundamental VALUES (?,?,?,?,?)", fund_rows)
    sent_rows = [
        (d8, 65.0 if i % 3 else 12.0, 4.0, 3200.0 if i % 3 else 800.0, 1500.0 if i % 3 else 3900.0)
        for i, d8 in enumerate(dates_d8)
    ]
    tp.executemany("INSERT INTO sentiment VALUES (?,?,?,?,?)", sent_rows)
    tp.commit()
    tp.close()

    ab = sqlite3.connect(db_dir / "amv_board.db")
    ab.executescript("""
        CREATE TABLE daily_total (date TEXT PRIMARY KEY, total REAL);
        CREATE TABLE sector_daily (date TEXT, level TEXT, code TEXT, name TEXT, amv REAL, share REAL, rank INTEGER, d1 REAL, d5 REAL, d20 REAL, PRIMARY KEY(date, level, code));
        CREATE TABLE board_flow (date TEXT, board_code TEXT, close REAL, pct REAL, PRIMARY KEY(date, board_code));
    """)
    boards = [f"8811{10 + b:02d}.TI" for b in range(5)]
    dt_rows, sd_rows, bf_rows = [], [], []
    for t, iso in enumerate(dates_iso):
        dt_rows.append((iso, 9e11 * (1.0 + 0.05 * np.sin(t / 9.0))))
        for b_idx, bc in enumerate(boards):
            amv_v = (5 - b_idx) * 2e10 + t * 1e8
            sd_rows.append((iso, "L2", bc, f"测试行业{b_idx}", amv_v, 0.2, b_idx + 1, 0.5, 2.1, 5.0))
            pct_v = 0.8 - 0.3 * b_idx
            # Simulate 2025-08-27 board_flow.close discontinuity trap!
            fake_close = (10000.0 if (break_board_close_20250827 and iso >= "2025-08-27") else 100.0) * (1.0 + 0.01 * t)
            bf_rows.append((iso, bc, fake_close, pct_v))
    ab.executemany("INSERT INTO daily_total VALUES (?,?)", dt_rows)
    ab.executemany("INSERT INTO sector_daily VALUES (?,?,?,?,?,?,?,?,?,?)", sd_rows)
    ab.executemany("INSERT INTO board_flow VALUES (?,?,?,?)", bf_rows)
    ab.commit()
    ab.close()

    tb = sqlite3.connect(db_dir / "ths_board.db")
    tb.executescript("""
        CREATE TABLE board (code TEXT PRIMARY KEY, name TEXT, sw_level INTEGER);
        CREATE TABLE board_member (board_code TEXT, stock TEXT);
    """)
    tb.executemany("INSERT INTO board VALUES (?,?,?)", [(bc, f"测试行业{i}", 2) for i, bc in enumerate(boards)])
    tb.executemany("INSERT INTO board_member VALUES (?,?)", [(boards[j % 5], c[:6]) for j, c in enumerate(codes)])
    tb.commit()
    tb.close()

    bs = sqlite3.connect(db_dir / "buy_signal.db")
    bs.execute("CREATE TABLE stock_signal (stock TEXT PRIMARY KEY, daily_date TEXT, daily_sigs TEXT, weekly_date TEXT, weekly_sigs TEXT)")
    bs.commit()
    bs.close()
    return dates_d8, codes


def _make_fake_trade_clock(now_dt: datetime, *, trading_day: bool = True, phase: str = "post_close", continuous: bool = False):
    return types.SimpleNamespace(
        _effective_now=lambda: now_dt,
        is_trading_day=lambda d=None: trading_day,
        market_phase=lambda now=None: phase,
        in_continuous_session=lambda now=None: continuous,
    )


def _make_isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, break_close: bool = False):
    db_dir = tmp_path / "dbs"
    out_dir = tmp_path / "out"
    db_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    dates_d8, codes = _build_synthetic_dbs(db_dir, break_board_close_20250827=break_close)
    stock_names_fp = db_dir / "stock_names.json"
    stock_names_fp.write_text('{"601000.SH": "测试龙头甲", "002001.SZ": "测试成长乙"}', encoding="utf-8")

    monkeypatch.setattr(paths, "OUT_DIR", out_dir)
    for dbn in ("track_pool.db", "amv_board.db", "ths_board.db", "buy_signal.db"):
        monkeypatch.setitem(paths.READABLE_DB, dbn, db_dir / dbn)
    monkeypatch.setitem(paths.READABLE_JSON, "stock_names", stock_names_fp)

    manifest = load_manifest(paths.PLUGINS_DIR / "factor")
    ctx = PluginContext(manifest)
    last_dt = datetime.strptime(dates_d8[-1] + "210500", "%Y%m%d%H%M%S")
    monkeypatch.setattr(
        PluginContext,
        "trade_clock",
        property(lambda self: _make_fake_trade_clock(last_dt, trading_day=True, phase="post_close")),
    )
    app = FastAPI()
    app.include_router(_backend.register(ctx), prefix="/api/p/factor")
    return TestClient(app), ctx, dates_d8, codes


def test_board_flow_pct_ignores_20250827_close_discontinuity_and_ann_date_plus_1d(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _, ctx_clean, dates_d8, _ = _make_isolated_client(tmp_path / "clean", monkeypatch, break_close=False)
    cube_clean = _store.get_or_build_cube(ctx_clean, eval_days=110, force_rebuild=True)

    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _, ctx_broken, _, _ = _make_isolated_client(tmp_path / "broken", monkeypatch, break_close=True)
    cube_broken = _store.get_or_build_cube(ctx_broken, eval_days=110, force_rebuild=True)

    idx_vel = cube_clean["factor_idx"]["sec_0amv_vel5"]
    idx_stl = cube_clean["factor_idx"]["sec_stealth_accum"]
    np.testing.assert_allclose(cube_clean["tensor"][:, :, idx_vel], cube_broken["tensor"][:, :, idx_vel], rtol=0, atol=1e-6)
    np.testing.assert_allclose(cube_clean["tensor"][:, :, idx_stl], cube_broken["tensor"][:, :, idx_stl], rtol=0, atol=1e-6)

    # Verify ann_date + 1d strict causality on fund_roe_ttm: announce_time is dates_d8[95]
    ann_d8 = dates_d8[95]
    roe_idx = cube_clean["factor_idx"]["fund_roe_ttm"]
    ev_dates = cube_clean["dates"]
    t_on_ann = ev_dates.index(ann_d8)
    j_target = cube_clean["codes"].index("601000.SH")
    # 601000.SH (j=0) had base_roe=18.0 from Q1, and late_roe=5.0 announced on ann_d8 -> MUST still be 18.0 ON ann_d8, and 5.0 at t_on_ann + 1!
    assert float(cube_clean["tensor"][t_on_ann, j_target, roe_idx]) == pytest.approx(18.0)
    assert float(cube_clean["tensor"][t_on_ann + 1, j_target, roe_idx]) == pytest.approx(5.0)


def test_router_eval_fpack_sim_replay_truncation_and_pet_human_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    client, ctx, dates_d8, _ = _make_isolated_client(tmp_path / "live", monkeypatch)

    cat = client.get("/api/p/factor/catalog").json()
    assert cat["ok"] is True
    assert len(cat["factors"]) == 32
    assert len(cat["pets"]) == 8
    avail_ids = {f["factor_id"] for f in cat["factors"] if f["available"]}
    assert {"dl_quadrant_score", "vol_atr_norm_14", "sec_0amv_vel5", "fund_roe_ttm"}.issubset(avail_ids)
    # Missing offline files degrade gracefully without 500
    twin_f = next(f for f in cat["factors"] if f["factor_id"] == "twin_exp_ret5")
    assert twin_f["available"] is False and "twin_mae_ref.npz" in twin_f["unavailable_reason"]

    ev = client.post("/api/p/factor/eval_fast", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "horizon_days": 5,
        "neutralize_mode": "default",
        "combine_mode": "equal",
        "enabled_regimes": ["STATE_RECOVERY", "STATE_TREND", "STATE_DIVERGE"],
        "owner_pet": "鲸鱼娘",
    }).json()
    assert ev["ok"] is True
    assert len(ev["curves"]["q_navs"]) == 5

    # Create .fpack on latest date
    fp_res = client.post("/api/p/factor/fpacks", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "horizon_days": 5,
        "owner_pet": "鲸鱼娘",
    }).json()
    assert fp_res["ok"] is True
    latest_pack_id = fp_res["pack_id"]
    assert len(client.get("/api/p/factor/fpacks").json()["items"]) == 1

    # Intraday pet mining is strictly 403 forbidden
    r_intra = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "owner_pet": "鲸鱼娘",
        "hypothesis": "盘中违规偷挖因子",
        "trigger_source": "intraday",
    })
    assert r_intra.status_code == 403

    # Off-hours / post_dojo submission -> runs fast gate + 3 Blind Dojo campaigns -> stops at AWAITING_HUMAN_APPROVAL!
    prop = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "horizon_days": 5,
        "enabled_regimes": ["STATE_RECOVERY", "STATE_TREND", "STATE_DIVERGE"],
        "owner_pet": "鲸鱼娘",
        "hypothesis": "双线多头叠加低波在顺风与分歧期具备稳健T+1正超额",
        "trigger_source": "post_dojo",
    }).json()
    assert prop["ok"] is True
    card = prop["card"]
    cid = card["card_id"]
    assert card["status"] in ("AWAITING_HUMAN_APPROVAL", "DOJO_FAILED", "REJECTED_FAST")
    # Regardless of Dojo score, pet MUST NEVER auto-equip to EQUIPPED_LIVE without human approval!
    assert card["status"] != "EQUIPPED_LIVE"
    assert _bridge.get_equipped_pet_cards_markdown("鲸鱼娘", ctx=ctx) == ""

    if card["status"] == "AWAITING_HUMAN_APPROVAL":
        assert len(card["dojo_records"]) == 3
        app_res = client.post(f"/api/p/factor/pet_cards/{cid}/approve", json={"approved": True}).json()
        assert app_res["card"]["status"] == "EQUIPPED_LIVE"
        md_live = _bridge.get_equipped_pet_cards_markdown("鲸鱼娘", ctx=ctx)
        assert cid in md_live and len(md_live.encode("utf-8")) < 3000

    # SimReplay at an earlier watermark date MUST truncate asof, hide future .fpack & pet cards, and block writes!
    mid_d8 = dates_d8[110]
    mid_iso = f"{mid_d8[:4]}-{mid_d8[4:6]}-{mid_d8[6:8]}"
    with use_sim_context(SimContext(mode="replay", session_id="s1", as_of_date=mid_d8, as_of_time="15:00:00", daily_watermark=mid_d8)):
        rep_cat = client.get(f"/api/p/factor/catalog?asof={dates_d8[-1]}").json()
        assert rep_cat["is_replay"] is True
        assert rep_cat["asof"] == mid_iso  # Clamped to watermark, ignores future requested asof!
        rep_fps = client.get("/api/p/factor/fpacks").json()
        assert all(it["pack_id"] != latest_pack_id for it in rep_fps["items"])
        rep_pcs = client.get("/api/p/factor/pet_cards").json()
        assert len(rep_pcs["cards"]) == 0
        assert _bridge.get_equipped_pet_cards_markdown("鲸鱼娘", ctx=ctx) == ""
        assert client.post("/api/p/factor/fpacks", json={"factors": ["dl_quadrant_score"]}).status_code == 403


def test_adversarial_replay_no_disk_write_no_future_approval_leak_and_clock_quota_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _backend._CATALOG_IC_CACHE.clear()
    client, ctx, dates_d8, _ = _make_isolated_client(tmp_path / "adv", monkeypatch)

    # 1. Replay GET/eval_fast on empty cache dir MUST NOT write .npz, catalog_ic60.json, or workbench_trials.json to disk
    mid_d8 = dates_d8[115]
    with use_sim_context(SimContext(mode="replay", session_id="s_ro", as_of_date=mid_d8, as_of_time="15:00:00", daily_watermark=mid_d8)):
        assert client.get("/api/p/factor/catalog").status_code == 200
        assert client.post("/api/p/factor/eval_fast", json={"factors": ["dl_quadrant_score"]}).status_code == 200
    written_files = list(Path(ctx.data_dir).rglob("*")) if Path(ctx.data_dir).exists() else []
    assert [p for p in written_files if p.is_file()] == []

    # 2. Intraday wall-clock MUST block pet mining even when client spoofs trigger_source="post_dojo"
    monkeypatch.setattr(
        PluginContext,
        "trade_clock",
        property(lambda self: _make_fake_trade_clock(datetime(2025, 12, 26, 10, 30), trading_day=True, phase="intraday", continuous=True)),
    )
    r_spoof_clock = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": ["dl_quadrant_score"],
        "owner_pet": "鲸鱼娘",
        "hypothesis": "盘中伪装post_dojo偷跑",
        "trigger_source": "post_dojo",
    })
    assert r_spoof_clock.status_code == 403

    # Restore post-close clock; verify historical asof cherry-picking is rejected (400) and iso_week spoofing cannot bypass 3/week cap (403)
    r_bad_asof = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": ["dl_quadrant_score"],
        "owner_pet": "鲸鱼娘",
        "hypothesis": "挑历史牛市窗口偷过门禁",
        "asof": dates_d8[90],
    })
    assert r_bad_asof.status_code == 400
    assert client.post("/api/p/factor/fpacks", json={"factors": ["dl_quadrant_score"], "asof": dates_d8[90]}).status_code == 400

    # Evening 21:15 .fpack MUST NOT leak into same-day 15:00 replay!
    last_d8 = dates_d8[-1]
    monkeypatch.setattr(
        PluginContext,
        "trade_clock",
        property(lambda self: _make_fake_trade_clock(datetime.strptime(last_d8 + "211500", "%Y%m%d%H%M%S"), trading_day=True, phase="post_close")),
    )
    fp_eve = client.post("/api/p/factor/fpacks", json={"factors": ["dl_quadrant_score"]}).json()
    assert fp_eve["ok"] is True
    with use_sim_context(SimContext(mode="replay", session_id="s_same15", as_of_date=last_d8, as_of_time="15:00:00", daily_watermark=last_d8)):
        assert client.get("/api/p/factor/fpacks").json()["items"] == []
    with use_sim_context(SimContext(mode="replay", session_id="s_same22", as_of_date=last_d8, as_of_time="22:00:00", daily_watermark=last_d8)):
        assert len(client.get("/api/p/factor/fpacks").json()["items"]) == 1

    combos = [["dl_quadrant_score"], ["vol_atr_norm_14"], ["chip_waterline_bias"], ["dl_quadrant_score", "vol_atr_norm_14"]]
    for idx in range(3):
        r_ok = client.post("/api/p/factor/pet_cards/propose", json={
            "factors": combos[idx],
            "owner_pet": "鲸鱼娘",
            "hypothesis": f"周配额测试提案{idx + 1}",
            "iso_week": f"2099-W0{idx + 1}",
        })
        assert r_ok.status_code == 200
    r_cap = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": combos[3],
        "owner_pet": "鲸鱼娘",
        "hypothesis": "伪造iso_week试图突破每周3次上限",
        "iso_week": "2099-W09",
    })
    assert r_cap.status_code == 403

    # 3. Causal PIT timeline projection: proposal @ T105 -> human approval @ T130 -> live decay suspension @ T145
    t_early, t_prop, t_mid, t_app, t_post_app, t_susp = dates_d8[95], dates_d8[105], dates_d8[115], dates_d8[130], dates_d8[135], dates_d8[145]
    ledger, card_meta = _bridge.load_pet_ledger(ctx)
    c_tl = ledger.submit_hypothesis(
        "gene_pit_tl", "Gemini娘", "2025-W44", "sentinel_2100",
        "主线加速突破T+1顺风正超额", ["sec_0amv_vel5"], ["sector_0amv"], ["STATE_TREND"], "fp_pit_tl",
    )
    c_tl.status = "AWAITING_HUMAN_APPROVAL"
    c_tl.val_ic_mean = 0.045
    _bridge.record_card_proposal_meta(card_meta, c_tl, cutoff_d8=t_prop, proposed_d8=t_prop)
    ledger.approve_for_live("gene_pit_tl", human_approved=True)
    _bridge.record_card_approval_meta(card_meta, c_tl, approved_d8=t_app)
    ledger.update_live_health("gene_pit_tl", rolling_60d_ic=-0.02, consecutive_regime_stops=3)
    _bridge.record_card_health_meta(card_meta, c_tl, effective_d8=t_susp)
    _bridge.save_pet_ledger(ctx, ledger, card_meta)

    # Before proposal (T95): 0 trials, 0 cards, 0 negative memories
    with use_sim_context(SimContext(mode="replay", session_id="s_t95", as_of_date=t_early, as_of_time="15:00:00", daily_watermark=t_early)):
        pc95 = client.get("/api/p/factor/pet_cards").json()
        assert all(c["card_id"] != "gene_pit_tl" for c in pc95["cards"])
        assert pc95["cumulative_trials"]["Gemini娘"] == 0
        assert pc95["negative_memories"]["Gemini娘"] == []
        assert _bridge.get_equipped_pet_cards_markdown("Gemini娘", ctx=ctx) == ""

    # Between proposal and future approval (T115): visible ONLY as AWAITING_HUMAN_APPROVAL, NOT EQUIPPED_LIVE, zero prompt leak!
    with use_sim_context(SimContext(mode="replay", session_id="s_t115", as_of_date=t_mid, as_of_time="15:00:00", daily_watermark=t_mid)):
        pc115 = client.get("/api/p/factor/pet_cards").json()
        g115 = next(c for c in pc115["cards"] if c["card_id"] == "gene_pit_tl")
        assert g115["status"] == "AWAITING_HUMAN_APPROVAL"
        assert g115["approved_d8"] == ""
        assert pc115["cumulative_trials"]["Gemini娘"] == 1
        assert pc115["negative_memories"]["Gemini娘"] == []
        assert _bridge.get_equipped_pet_cards_markdown("Gemini娘", ctx=ctx) == ""

    # Between approval and future suspension (T135): EQUIPPED_LIVE, injected in prompt, zero future negative memory leak!
    with use_sim_context(SimContext(mode="replay", session_id="s_t135", as_of_date=t_post_app, as_of_time="15:00:00", daily_watermark=t_post_app)):
        pc135 = client.get("/api/p/factor/pet_cards").json()
        g135 = next(c for c in pc135["cards"] if c["card_id"] == "gene_pit_tl")
        assert g135["status"] == "EQUIPPED_LIVE"
        assert pc135["negative_memories"]["Gemini娘"] == []
        assert "gene_pit_tl" in _bridge.get_equipped_pet_cards_markdown("Gemini娘", ctx=ctx)

    # After suspension (T148): SUSPENDED, negative memory visible, removed from equipped prompt!
    with use_sim_context(SimContext(mode="replay", session_id="s_t148", as_of_date=dates_d8[148], as_of_time="15:00:00", daily_watermark=dates_d8[148])):
        pc148 = client.get("/api/p/factor/pet_cards").json()
        g148 = next(c for c in pc148["cards"] if c["card_id"] == "gene_pit_tl")
        assert g148["status"] == "SUSPENDED"
        assert len(pc148["negative_memories"]["Gemini娘"]) == 1
        assert _bridge.get_equipped_pet_cards_markdown("Gemini娘", ctx=ctx) == ""

    # 4. Same-day 21:00 proposal & 21:30 approval vs same-day 15:00 replay + out-of-order health recovery clearing neg_note
    c_sd = ledger.submit_hypothesis(
        "gene_sameday_eve", "GPT娘", "2025-W52", "sentinel_2100",
        "同日晚间提案与审批防15:00穿越", ["fund_roe_ttm"], ["pit_fundamental"], ["STATE_TREND"], "fp_sameday",
    )
    c_sd.status = "AWAITING_HUMAN_APPROVAL"
    c_sd.val_ic_mean = 0.041
    _bridge.record_card_proposal_meta(card_meta, c_sd, cutoff_d8=last_d8, proposed_ts=f"{last_d8}210000")
    ledger.approve_for_live("gene_sameday_eve", human_approved=True)
    _bridge.record_card_approval_meta(card_meta, c_sd, approved_ts=f"{last_d8}213000")
    # Insert out-of-order health events: recovery at 23:00 placed BEFORE suspension at 22:00 in raw list
    card_meta["gene_sameday_eve"]["health_events"] = [
        {"ts": f"{last_d8}230000", "d8": last_d8, "status": "EQUIPPED_LIVE", "scale": 1.0, "neg_note": None},
        {"ts": f"{last_d8}220000", "d8": last_d8, "status": "SUSPENDED", "scale": 0.0, "neg_note": "22:00临时摘牌"},
    ]
    _bridge.save_pet_ledger(ctx, ledger, card_meta)

    with use_sim_context(SimContext(mode="replay", session_id="s_sd15", as_of_date=last_d8, as_of_time="15:00:00", daily_watermark=last_d8)):
        assert all(c["card_id"] != "gene_sameday_eve" for c in client.get("/api/p/factor/pet_cards").json()["cards"])
        assert _bridge.get_equipped_pet_cards_markdown("GPT娘", ctx=ctx) == ""
    with use_sim_context(SimContext(mode="replay", session_id="s_sd2110", as_of_date=last_d8, as_of_time="21:10:00", daily_watermark=last_d8)):
        csd2110 = next(c for c in client.get("/api/p/factor/pet_cards").json()["cards"] if c["card_id"] == "gene_sameday_eve")
        assert csd2110["status"] == "AWAITING_HUMAN_APPROVAL"
        assert _bridge.get_equipped_pet_cards_markdown("GPT娘", ctx=ctx) == ""
    with use_sim_context(SimContext(mode="replay", session_id="s_sd2210", as_of_date=last_d8, as_of_time="22:10:00", daily_watermark=last_d8)):
        pc2210 = client.get("/api/p/factor/pet_cards").json()
        csd2210 = next(c for c in pc2210["cards"] if c["card_id"] == "gene_sameday_eve")
        assert csd2210["status"] == "SUSPENDED" and pc2210["negative_memories"]["GPT娘"] == ["22:00临时摘牌"]
    with use_sim_context(SimContext(mode="replay", session_id="s_sd2330", as_of_date=last_d8, as_of_time="23:30:00", daily_watermark=last_d8)):
        pc2330 = client.get("/api/p/factor/pet_cards").json()
        csd2330 = next(c for c in pc2330["cards"] if c["card_id"] == "gene_sameday_eve")
        assert csd2330["status"] == "EQUIPPED_LIVE" and pc2330["negative_memories"]["GPT娘"] == []
        assert "gene_sameday_eve" in _bridge.get_equipped_pet_cards_markdown("GPT娘", ctx=ctx)

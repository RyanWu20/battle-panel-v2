# -*- coding: utf-8 -*-
"""Unit, PIT & E2E Tests: Factor Workbench V1.8–V1.9 Left-Shelf Playbooks, 4-Step Waterfall & Deep Verify (`<= 560` lines)."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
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
from tools.data_sources.build_inst_holdings import SCHEMA_SQL

_ANCHOR = Path(__file__).resolve().parents[1] / "backend.py"
_backend = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "backend")
_store = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "tensor_store")
_reg = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "factor_registry")
_spatial = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "spatial_factors")
_playbooks = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "selection_playbooks")
_io = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "fpack_io")

BARE_CODE6_RE = re.compile(r"(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?!\.(?:SZ|SH)\b|\d)")
ANY_TICKER_RE = re.compile(r"(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)")


def _make_fake_trade_clock(now_dt: datetime):
    return types.SimpleNamespace(
        _effective_now=lambda: now_dt,
        is_trading_day=lambda d=None: True,
        market_phase=lambda now=None: "post_close",
        in_continuous_session=lambda now=None: False,
    )


def _build_v19_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    rng = np.random.default_rng(2026122919)
    db_dir, out_dir, panel_dir = tmp_path / "dbs", tmp_path / "out", tmp_path / "panel"
    for d in (db_dir, out_dir, panel_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Span across canonical 2025-04-01 OOS split (2024-09-02 .. 2025-08-29 -> 240 trading days)
    start = datetime(2024, 9, 2)
    dates_d8, dates_iso = [], []
    cur = start
    while len(dates_d8) < 240:
        if cur.weekday() < 5:
            dates_d8.append(cur.strftime("%Y%m%d"))
            dates_iso.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)

    n_stocks = 28
    codes = [f"60{1000 + i:04d}.SH" if i % 2 == 0 else f"00{2000 + i:04d}.SZ" for i in range(n_stocks)]
    names_dict = {c: f"测试股{chr(ord('A') + (i % 20))}{i}" for i, c in enumerate(codes)}

    tp = sqlite3.connect(db_dir / "track_pool.db")
    tp.executescript(
        """
        CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL, PRIMARY KEY(ts_code, trade_date));
        CREATE TABLE factor (ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL, PRIMARY KEY(ts_code, trade_date));
        CREATE TABLE corp_action (ts_code TEXT, event_date INTEGER, m REAL, c REAL, PRIMARY KEY(ts_code, event_date));
        CREATE TABLE float_shares_events (ts_code TEXT, eff_date TEXT, category INTEGER, float_shares REAL, total_shares REAL, PRIMARY KEY(ts_code, eff_date, category));
        CREATE TABLE fundamental (ts_code TEXT, report_date TEXT, announce_time TEXT, roe REAL, gross_margin REAL, PRIMARY KEY(ts_code, report_date));
        CREATE TABLE sentiment (trade_date TEXT PRIMARY KEY, zt_total REAL, dt_total REAL, up_cnt REAL, down_cnt REAL);
        CREATE TABLE signal (ts_code TEXT, trade_date TEXT, signal_type TEXT);
        """
        + SCHEMA_SQL
    )

    k_rows, f_rows, fs_rows, fund_rows, pit_rows = [], [], [], [], []
    for j, code in enumerate(codes):
        fs_rows.append((code, "20200101", 1, 5e8, 5e8))
        roe_v = 20.0 if j < 8 else (12.0 if j < 18 else 6.0)
        fund_rows.append((code, "20240930", "20241025", roe_v, 35.0))
        if j < 7:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 1.4e8, 0, 0, 28.0, 4.0, 86.0, 19.0, 12.0, 14.0, 8e8, 7e8, 5e9, 25.0))
        elif j < 14:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 1.5e8, 0, 0, 30.0, 0.0, 90.0, 14.0, 35.0, 42.0, 5e8, 6e8, 4e9, 10.0))
        elif j < 20:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 9.0e7, 0, 0, 18.0, 18.0, 62.0, 9.5, 8.0, 9.0, 7e8, 6e8, 6e9, 60.0))
        else:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 8.0e6, 0, 0, 1.6, 0.0, 14.0, 6.5, 5.0, 4.0, -5e7, 5e7, 1e9, 0.0))

        px = 16.0 + (j % 5) * 2.0
        drift = 0.0038 if j < 10 else (-0.0028 if j >= 21 else 0.0005)
        vol_scale = 0.007 if j < 10 else (0.029 if j >= 21 else 0.015)
        for t, d8 in enumerate(dates_d8):
            if j == n_stocks - 1 and t == len(dates_d8) - 1:
                op, cl = round(px * 0.99, 3), round(px * 0.92, 3)
                hi, lo, v = round(op * 1.005, 3), round(cl * 0.995, 3), 4.2e7
            elif t > 40 and (t + j) % 14 == 0:
                # Periodic breakout + next-day shrink pattern so B2/B3/P35/B1 trigger naturally across all 4 pools
                op = round(px * 0.998, 3)
                cl = round(px * 1.045, 3)
                hi, lo = round(cl * 1.004, 3), round(op * 0.995, 3)
                v = float(2.4e7 * (0.7 if j < 20 else 1.8))
            elif t > 41 and (t + j - 1) % 14 == 0:
                op = round(px * 1.001, 3)
                cl = round(px * 1.004, 3)
                hi, lo = round(cl * 1.005, 3), round(px * 0.985, 3)
                v = float(0.65 * 2.4e7 * (0.7 if j < 20 else 1.8))
            else:
                r = drift + rng.normal(0.0, vol_scale)
                op = round(px * (1.0 + rng.normal(0.0, 0.003)), 3)
                cl = round(max(2.5, px * (1.0 + r)), 3)
                hi = round(max(op, cl) * (1.0 + abs(rng.normal(0.0, vol_scale * 0.6))), 3)
                lo = round(min(op, cl) * (1.0 - abs(rng.normal(0.0, vol_scale * 0.6))), 3)
                v = float(1.1e7 * (0.65 if j < 20 else 2.2) * (1.35 if (t % 9 == j % 9) else 0.92))
            k_rows.append((code, d8, op, hi, lo, cl, v, v * cl))
            f_rows.append((code, d8, 1.0, 0.0))
            px = cl

    tp.executemany("INSERT INTO kline VALUES (?,?,?,?,?,?,?,?)", k_rows)
    tp.executemany("INSERT INTO factor VALUES (?,?,?,?)", f_rows)
    tp.executemany("INSERT INTO float_shares_events VALUES (?,?,?,?,?)", fs_rows)
    tp.executemany("INSERT INTO fundamental VALUES (?,?,?,?,?)", fund_rows)
    tp.executemany("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", pit_rows)
    tp.executemany(
        "INSERT INTO sentiment VALUES (?,?,?,?,?)",
        [(d8, 62.0 if i % 4 else 14.0, 4.0, 3300.0 if i % 4 else 850.0, 1400.0 if i % 4 else 3800.0) for i, d8 in enumerate(dates_d8)],
    )
    tp.commit()
    tp.close()

    ab = sqlite3.connect(db_dir / "amv_board.db")
    ab.executescript(
        """
        CREATE TABLE daily_total (date TEXT PRIMARY KEY, total REAL);
        CREATE TABLE sector_daily (date TEXT, level TEXT, code TEXT, name TEXT, amv REAL, share REAL, rank INTEGER, d1 REAL, d5 REAL, d20 REAL, PRIMARY KEY(date, level, code));
        CREATE TABLE board_flow (date TEXT, board_code TEXT, close REAL, pct REAL, PRIMARY KEY(date, board_code));
        """
    )
    boards = [f"8811{10 + b:02d}.TI" for b in range(4)]
    dt_rows, sd_rows, bf_rows = [], [], []
    for t, iso in enumerate(dates_iso):
        dt_rows.append((iso, 9e11 * (1.0 + 0.18 * np.sin(t / 11.0))))
        for b_idx, bc in enumerate(boards):
            sd_rows.append((iso, "L2", bc, f"测试行业{b_idx}", (4 - b_idx) * 2e10 + t * 1e8, 0.25, b_idx + 1, 0.5, 2.0, 4.5))
            bf_rows.append((iso, bc, 100.0 + 0.3 * t, 0.7 - 0.25 * b_idx))
    ab.executemany("INSERT INTO daily_total VALUES (?,?)", dt_rows)
    ab.executemany("INSERT INTO sector_daily VALUES (?,?,?,?,?,?,?,?,?,?)", sd_rows)
    ab.executemany("INSERT INTO board_flow VALUES (?,?,?,?)", bf_rows)
    ab.commit()
    ab.close()

    tb = sqlite3.connect(db_dir / "ths_board.db")
    tb.executescript("CREATE TABLE board (code TEXT PRIMARY KEY, name TEXT, sw_level INTEGER); CREATE TABLE board_member (board_code TEXT, stock TEXT);")
    tb.executemany("INSERT INTO board VALUES (?,?,?)", [(bc, f"测试行业{i}", 2) for i, bc in enumerate(boards)])
    tb.executemany("INSERT INTO board_member VALUES (?,?)", [(boards[j % 4], c[:6]) for j, c in enumerate(codes)])
    tb.commit()
    tb.close()

    # Seed polluted single-day `buy_signal.db` & `perfect_chart/latest.json` & `watchlist.json` & `slot_my_alpha.json`
    # to prove V1.9 completely ignores them!
    bs = sqlite3.connect(db_dir / "buy_signal.db")
    bs.execute("CREATE TABLE stock_signal (stock TEXT PRIMARY KEY, daily_date TEXT, daily_sigs TEXT, weekly_date TEXT, weekly_sigs TEXT)")
    bs.executemany("INSERT INTO stock_signal VALUES (?,?,?,?,?)", [(c, dates_d8[-1], "B1,B2,ZHU_P,A_GOLD", dates_d8[-1], "") for c in codes])
    bs.commit()
    bs.close()

    pc_dir = out_dir / "perfect_chart"
    pc_dir.mkdir(parents=True, exist_ok=True)
    (pc_dir / "latest.json").write_text(
        json.dumps({"meta": {"asof": dates_iso[-1]}, "rows": [{"ts_code": c, "best_score": 99.0} for c in codes]}, ensure_ascii=False),
        encoding="utf-8",
    )

    sel_dir = out_dir / "selection"
    sel_dir.mkdir(parents=True, exist_ok=True)
    (sel_dir / "slot_my_alpha.json").write_text(
        json.dumps({"date": dates_iso[-1], "meta": {"slot_name": "单日快照槽位"}, "groups": [{"rows": [{"code": codes[0]}]}]}, ensure_ascii=False),
        encoding="utf-8",
    )

    wl_fp = panel_dir / "watchlist.json"
    wl_fp.write_text(
        json.dumps({
            "version": "0.5.0",
            "groups": [{"id": "grp_ths", "name": "自选观察", "kind": "stock"}],
            "items": [{"kind": "stock", "code": codes[0][:6], "name": names_dict[codes[0]], "groups": ["grp_ths"], "added_at": f"{dates_iso[-1]}T15:30:00"}],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    stock_names_fp = db_dir / "stock_names.json"
    stock_names_fp.write_text(json.dumps(names_dict, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(paths, "OUT_DIR", out_dir)
    monkeypatch.setattr(paths, "PANEL_DIR", panel_dir)
    for dbn in ("track_pool.db", "amv_board.db", "ths_board.db", "buy_signal.db"):
        monkeypatch.setitem(paths.READABLE_DB, dbn, db_dir / dbn)
    monkeypatch.setitem(paths.READABLE_JSON, "stock_names", stock_names_fp)
    monkeypatch.setitem(paths.READABLE_PANEL, "watchlist", wl_fp)
    monkeypatch.setitem(paths.READABLE_PANEL, "selection_pool", panel_dir / "selection_pool.json")

    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _playbooks._PLAYBOOK_MEM_CACHE.clear()
    manifest = load_manifest(paths.PLUGINS_DIR / "factor")
    ctx = PluginContext(manifest)
    last_dt = datetime.strptime(dates_d8[-1] + "211000", "%Y%m%d%H%M%S")
    monkeypatch.setattr(PluginContext, "trade_clock", property(lambda self: _make_fake_trade_clock(last_dt)))
    app = FastAPI()
    app.include_router(_backend.register(ctx), prefix="/api/p/factor")
    return TestClient(app), ctx, dates_d8, dates_iso, codes, names_dict


def test_spatial_factor_cards_registered_and_strictly_causal() -> None:
    fmap = _reg.get_factor_map()
    assert "sp_skel_chip_res" in fmap and fmap["sp_skel_chip_res"].cn_name == "骨架筹码强共振"
    assert "sp_anti_chase_brk" in fmap and fmap["sp_anti_chase_brk"].cn_name == "防半空追高破轨"
    assert _reg.DEFAULT_FACTOR_ROLES["sp_anti_chase_brk"] == "veto"

    rng = np.random.default_rng(42)
    t_full, n_stk = 140, 6
    c_q = np.cumsum(rng.normal(0.03, 0.25, (t_full, n_stk)), axis=0) + 25.0
    o_q, h_q, l_q = c_q - 0.08, c_q + 0.22, c_q - 0.24
    vol_m, flt, trd = rng.uniform(5e6, 2e7, (t_full, n_stk)), np.full((t_full, n_stk), 5e8), np.ones((t_full, n_stk), dtype=bool)

    t_cut = 110
    res_a, grd_a = _spatial.compute_causal_spatial_factor_matrices(
        o_q[:t_cut], h_q[:t_cut], l_q[:t_cut], c_q[:t_cut], vol_m[:t_cut], flt[:t_cut], trd[:t_cut], _store._rolling_mean_2d
    )
    c_corrupt = c_q.copy()
    c_corrupt[t_cut:] *= 0.15
    res_b, grd_b = _spatial.compute_causal_spatial_factor_matrices(
        o_q, h_q, l_q, c_corrupt, vol_m, flt, trd, _store._rolling_mean_2d
    )
    np.testing.assert_allclose(res_a, res_b[:t_cut], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(grd_a, grd_b[:t_cut], rtol=0.0, atol=1e-12)

    c_bi = np.vstack([np.full((90, 1), 10.0), np.full((15, 1), 18.0)])
    v_bi = np.vstack([np.full((90, 1), 2.5e7), np.full((15, 1), 4.0e6)])
    poc_bi = _spatial._causal_chip_peak_2d(c_bi, c_bi * 1.005, c_bi * 0.995, c_bi, v_bi, np.full((105, 1), 5e8), np.ones((105, 1), dtype=bool))
    assert 9.7 <= float(poc_bi[-1, 0]) <= 10.3


def test_spatial_vol_expand_guards_suspended_resumed_stock() -> None:
    t_len, n_stk = 80, 2
    c_q = np.full((t_len, n_stk), 20.0, dtype=np.float64)
    c_q[-1, :] = 19.0
    o_q, h_q, l_q = c_q.copy(), c_q + 0.1, c_q - 0.1
    vol_m, flt = np.full((t_len, n_stk), 1e7, dtype=np.float64), np.full((t_len, n_stk), 5e8, dtype=np.float64)
    traded = np.ones((t_len, n_stk), dtype=bool)
    vol_m[t_len - 11 : t_len - 1, 0] = 0.0
    traded[t_len - 11 : t_len - 1, 0] = False
    vol_m[t_len - 1, 0] = 5e5
    vol_m[t_len - 1, 1] = 1.5e7
    res, _grd = _spatial.compute_causal_spatial_factor_matrices(o_q, h_q, l_q, c_q, vol_m, flt, traded, _store._rolling_mean_2d)
    assert np.isfinite(res[-1, 0]) and np.isfinite(res[-1, 1])
    assert res[-1, 0] > res[-1, 1] + 1.0


def test_selection_playbooks_strictly_causal_and_zero_future_leak() -> None:
    rng = np.random.default_rng(19)
    t_all, n_stk = 180, 16
    c_q = np.maximum(4.0, np.cumsum(rng.normal(0.04, 0.35, (t_all, n_stk)), axis=0) + 20.0)
    o_q, h_q, l_q = c_q * 0.995, c_q * 1.018, c_q * 0.982
    v_m = rng.uniform(4e6, 3e7, (t_all, n_stk))
    um_full = np.ones((t_all, n_stk), dtype=bool)
    q_ev = rng.normal(0.0, 1.0, (t_all, n_stk))
    p_ev = rng.normal(0.0, 1.0, (t_all, n_stk))

    t_cut = 140
    m_cut = _playbooks.compute_playbook_masks_from_ohlcv(
        o_q[:t_cut], h_q[:t_cut], l_q[:t_cut], c_q[:t_cut], v_m[:t_cut], um_full[:t_cut],
        quadrant_ev=q_ev[:t_cut], pv_corr_ev=p_ev[:t_cut],
    )
    c_shock, v_shock = c_q.copy(), v_m.copy()
    c_shock[t_cut:] *= 4.5
    v_shock[t_cut:] *= 10.0
    m_full = _playbooks.compute_playbook_masks_from_ohlcv(
        o_q, h_q, l_q, c_shock, v_shock, um_full, quadrant_ev=q_ev, pv_corr_ev=p_ev
    )
    for k in _playbooks.ALL_MASK_KEYS:
        np.testing.assert_array_equal(m_cut[k], m_full[k][:t_cut], err_msg=f"Future leak in playbook {k}")


def test_v19_purged_sources_unpolluted_waterfall_horizon_and_fpack_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ctx, dates_d8, dates_iso, codes, _ = _build_v19_sandbox(tmp_path, monkeypatch)

    packs_dir = Path(ctx.data_dir) / "packs"
    q_dummy, b_dummy = np.ones((5, 20), dtype=np.float64), np.ones(20, dtype=np.float64)
    _io.write_fpack(
        packs_dir, "fp_25m06d01_legacy", dates_iso[160], 10, "ind_and_size", False,
        {"sp_skel_chip_res": 0.5, "vol_atr_norm_14": 0.5},
        {"valid_days": 90, "ic_mean": 0.045, "icir_ann": 1.1, "dsr": 0.96, "n_trials": 1},
        ["STATE_TREND", "STATE_RECOVERY"], [], q_dummy, b_dummy, b_dummy,
        make_zip=False, created_ts14=dates_d8[160] + "210000",
    )

    # 1) Enumerate base strategies: watchlist (`wl:*`) and single-day `slot:*` MUST be 100% purged!
    res_us = client.get("/api/p/factor/user_strategies").json()
    assert res_us["ok"] is True
    by_id = {s["strategy_id"]: s for s in res_us["strategies"]}
    kinds = {s["source_kind"] for s in res_us["strategies"]}
    assert kinds == {"default", "panel_selection", "saved_fpack", "external_paste"}
    assert not any(sid.startswith(("wl:", "slot:")) for sid in by_id)
    assert {"universe_default", "sel:b1", "sel:b2", "sel:b3", "sel:brick", "sel:needle", "sel:p35_def", "sel:pc_sa", "fpack:fp_25m06d01_legacy", "ext:custom_paste"}.issubset(by_id)
    assert by_id["sel:needle"]["default_horizon"] == 5
    assert by_id["sel:b1"]["default_horizon"] == 10
    assert by_id["sel:b2"]["default_horizon"] == 20
    assert client.post("/api/p/factor/react", json={"base_strategy_id": "wl:grp:grp_ths"}).status_code == 400
    assert client.post("/api/p/factor/react", json={"base_strategy_id": "slot:my_alpha"}).status_code == 400

    # Verify single-day polluted `buy_signal.db` & `perfect_chart/latest.json` did NOT make all 28 stocks fire on asof
    cube_live = _store.get_or_build_cube(ctx, asof="")
    pmasks = _playbooks.get_or_build_playbook_masks(ctx, cube_live)
    assert int(np.sum(pmasks["sel:b2"][-1])) < len(codes)
    assert int(np.sum(pmasks["sel:pc_sa"][-1])) < len(codes)

    # 2) Unpolluted raw baseline + 4-step waterfall + 4 populated orthogonal style pools + horizon parameterization!
    multi_day_paste = "\n".join(
        f"{dates_iso[90 + d * 2]} {codes[d % 7][:6]} {codes[7 + (d % 7)]} {codes[14 + (d % 6)]} {codes[21 + (d % 6)]}"
        for d in range(48)
    )
    rx_all = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "selected_gates": ["gate_amv_non_bear"],
        "style_slice": "all",
        "horizon_days": 10,
    }).json()
    rx_wh = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "selected_gates": ["gate_amv_non_bear"],
        "style_slice": "whitehorse",
        "horizon_days": 10,
    }).json()
    assert rx_all["ok"] is True and rx_wh["ok"] is True
    assert rx_wh["eval_window"]["cost_rt_bps"] == 18.0
    assert rx_wh["horizon_days"] == 10 and rx_wh["eval_window"]["mtm_slots"] == 10
    # Unpolluted raw baseline: switching style_slice to whitehorse MUST NOT mutate baseline.n!
    assert rx_wh["three_col_ledger"]["full"]["baseline"]["n"] == rx_all["three_col_ledger"]["full"]["baseline"]["n"]
    assert rx_wh["three_col_ledger"]["full"]["kept"]["n"] < rx_all["three_col_ledger"]["full"]["kept"]["n"]

    # 4-Step purification waterfall monotonic non-increasing N ending at exact `kept.n`
    wf = rx_wh["purification_waterfall"]["full"]
    assert [s["step_id"] for s in wf] == ["raw_playbook", "after_style_pool", "after_market_gate", "after_factors"]
    assert wf[0]["n"] >= wf[1]["n"] >= wf[2]["n"] >= wf[3]["n"] == rx_wh["three_col_ledger"]["full"]["kept"]["n"]

    # Orthogonal 4 style pools: ALL 4 pools remain populated (`baseline.n > 0`) even when `style_slice="whitehorse"`!
    assert len(rx_wh["orthogonal_slices"]["style_pools"]) == 4
    assert all(sr["baseline"]["n"] > 0 and (sr["kept"]["n"] + sr["dropped"]["n"] == sr["baseline"]["n"]) for sr in rx_wh["orthogonal_slices"]["style_pools"])

    # Horizon 5 vs 20 produces distinct horizon-matched metrics & MTM slots
    rx_h5 = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 5,
    }).json()
    assert rx_h5["horizon_days"] == 5 and rx_h5["eval_window"]["mtm_slots"] == 5
    assert rx_h5["three_col_ledger"]["full"]["kept"]["ex_h_pct"] == rx_h5["three_col_ledger"]["full"]["kept"]["ex5_pct"]

    # 3) Lossless `.fpack` persistence: thin-sample (<30d) blocked, distinct `pinned_signals` hashes, `signals.npz` `kept_bits`, `GET /fpacks/{id}`, and Arena context
    thin_paste = "\n".join(f"{dates_iso[110 + d * 5]} {codes[d % 7][:6]} {codes[22 + (d % 5)]}" for d in range(8))
    assert client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste", "custom_signals_text": thin_paste,
        "factors": ["vol_atr_norm_14"], "factor_roles": {"vol_atr_norm_14": "filter"}, "horizon_days": 10,
    }).status_code == 400

    paste_a = "\n".join(
        f"{dates_iso[105 + d]} {codes[d % 7][:6]} {codes[(d + 3) % 7][:6]} {codes[22 + (d % 5)]} {codes[21 + ((d + 2) % 6)]}"
        for d in range(68)
    )
    paste_b = "\n".join(
        f"{dates_iso[108 + d]} {codes[(d + 1) % 7][:6]} {codes[(d + 4) % 7][:6]} {codes[21 + (d % 6)]} {codes[22 + ((d + 1) % 5)]}"
        for d in range(68)
    )
    h_a = _io.compute_formula_hash({"vol_atr_norm_14": 1.0}, "ind_and_size", 10, {"vol_atr_norm_14": "filter"}, [], "all", "size_neutral", {"strategy_id": "ext:custom_paste", "pinned_signals": [f"{dates_d8[95]}:{codes[0]}"]})
    h_b = _io.compute_formula_hash({"vol_atr_norm_14": 1.0}, "ind_and_size", 10, {"vol_atr_norm_14": "filter"}, [], "all", "size_neutral", {"strategy_id": "ext:custom_paste", "pinned_signals": [f"{dates_d8[96]}:{codes[1]}"]})
    assert h_a != h_b

    fp_a = client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste", "custom_signals_text": paste_a,
        "factors": ["vol_atr_norm_14"], "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 10, "tightness": "loose", "owner_pet": "鲸鱼娘",
    })
    fp_a_std = client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste", "custom_signals_text": paste_a,
        "factors": ["vol_atr_norm_14"], "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 10, "tightness": "standard", "owner_pet": "鲸鱼娘",
    })
    fp_b = client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste", "custom_signals_text": paste_b,
        "factors": ["vol_atr_norm_14"], "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 10, "owner_pet": "鲸鱼娘",
    })
    assert fp_a.status_code == 200 and fp_a_std.status_code == 200 and fp_b.status_code == 200
    pid_a, pid_a_std, pid_b = fp_a.json()["pack_id"], fp_a_std.json()["pack_id"], fp_b.json()["pack_id"]
    assert pid_a != pid_b  # Pre-normalization pinned_signals hash collision FIXED!
    assert pid_a != pid_a_std  # Tightness gear wired into formula_hash & persisted!

    pdir_a = Path(ctx.data_dir) / "fpacks" / f"{pid_a}.fpack"
    assert (pdir_a / "signals.npz").is_file()
    with np.load(pdir_a / "signals.npz", allow_pickle=False) as z:
        assert "kept_bits" in z.files
    det_a = client.get(f"/api/p/factor/fpacks/{pid_a}").json()
    assert det_a["ok"] is True and det_a["item"]["curves"]["curve_kind"] == "purify3col"
    assert det_a["item"]["tightness"] == "loose"
    assert len(det_a["item"]["curves"]["kept_nav"]) >= 10
    assert det_a["item"]["factor_neutralize"]["vol_atr_norm_14"] == "ind_and_size"

    # Secondary layering on `fpack:<pid_a>` replays exact stored `kept_bits` without needing custom_signals_text
    rx_layer2 = client.post("/api/p/factor/react", json={
        "base_strategy_id": f"fpack:{pid_a}",
        "factors": ["sp_anti_chase_brk"],
        "factor_roles": {"sp_anti_chase_brk": "veto"},
        "horizon_days": 10,
    })
    assert rx_layer2.status_code == 200 and rx_layer2.json()["reaction_mode"] == "HISTORICAL_REACTION"

    # Arena carries `base_strategy_id` and `selected_gates` cleanly!
    ar_res = client.post("/api/p/factor/arena", json={
        "strategy_source": "basket",
        "base_strategy_id": "sel:b1",
        "selected_gates": ["gate_amv_non_bear"],
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "veto"},
        "horizon_days": 10,
    }).json()
    assert ar_res["ok"] is True and ar_res["base_strategy_id"] == "sel:b1"
    assert "B1 缩量低吸" in ar_res["strategy_label"] and "1道闸门" in ar_res["strategy_label"]


def test_v19_deep_verify_plateau_stress_yearly_and_sim_replay_readonly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ctx, dates_d8, dates_iso, codes, _ = _build_v19_sandbox(tmp_path, monkeypatch)
    multi_day_paste = "\n".join(f"{dates_iso[90 + d * 2]} {codes[d % 8][:6]} {codes[22 + (d % 5)]}" for d in range(46))

    # 1) Strategy Purification Deep Verify (`3x3` plateau + 36bps + ex_top3 + yearly)
    dv_purify = client.post("/api/p/factor/deep_verify", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "selected_gates": ["gate_amv_non_bear"],
        "horizon_days": 10,
        "tightness": "standard",
    }).json()
    assert dv_purify["ok"] is True and dv_purify["verify_mode"] == "STRATEGY_PURIFICATION"
    assert len(dv_purify["plateau"]["cells"]) == 9
    assert dv_purify["plateau"]["verdict_code"] in ("PLATEAU_ROBUST", "MODERATE_SLOPE", "ISOLATED_SPIKE")
    assert sum(1 for c in dv_purify["plateau"]["cells"] if c["is_recommended"]) == 1
    s18_p = dv_purify["stress_audit"]["standard_18bps"]
    s36_p = dv_purify["stress_audit"]["double_friction_36bps"]
    assert s36_p["ex_pct"] < s18_p["ex_pct"]
    assert s36_p["delta_ex_pct"] < s18_p["delta_ex_pct"]
    assert dv_purify["stress_audit"]["ex_top3_outliers"]["removed_count"] == 3
    assert len(dv_purify["yearly_breakdown"]["rows"]) >= 1

    # 2) Free Synthesis Deep Verify
    dv_free = client.post("/api/p/factor/deep_verify", json={
        "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "veto"},
        "horizon_days": 5,
    }).json()
    assert dv_free["ok"] is True and dv_free["verify_mode"] == "FREE_SYNTHESIS"
    assert len(dv_free["plateau"]["cells"]) == 9

    # 3) SimReplay zero-disk-write invariant on `/react` and `/deep_verify`
    before_files = sorted(str(p.relative_to(ctx.data_dir)) for p in Path(ctx.data_dir).rglob("*") if p.is_file())
    mid_d8 = dates_d8[180]
    with use_sim_context(SimContext(mode="replay", session_id="sim_v19", as_of_date=mid_d8, as_of_time="15:00:00", daily_watermark=mid_d8)):
        r1 = client.post("/api/p/factor/react", json={"base_strategy_id": "sel:b1", "factors": ["vol_atr_norm_14"], "horizon_days": 10}).json()
        r2 = client.post("/api/p/factor/deep_verify", json={"base_strategy_id": "sel:b1", "factors": ["vol_atr_norm_14"], "horizon_days": 10}).json()
        assert r1["ok"] is True and r1["is_replay"] is True
        assert r2["ok"] is True and r2["is_replay"] is True
    after_files = sorted(str(p.relative_to(ctx.data_dir)) for p in Path(ctx.data_dir).rglob("*") if p.is_file())
    assert after_files == before_files


def test_mode_b_snapshot_reaction_enforces_zero_hindsight_and_zero_bare_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _, _, codes, _ = _build_v19_sandbox(tmp_path, monkeypatch)

    # Single-day / undated external paste -> MUST route to Mode B SNAPSHOT_REACTION with zero bare 6-digit codes & G4 breakdown warning!
    snap = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": f"{codes[0][:6]}, {codes[8][:6]}, {codes[15][:6]}, {codes[-1][:6]}",
        "factors": ["sp_skel_chip_res", "sp_anti_chase_brk"],
        "factor_roles": {"sp_skel_chip_res": "filter", "sp_anti_chase_brk": "veto"},
        "selected_gates": ["gate_amv_non_bear"],
    }).json()
    assert snap["ok"] is True and snap["reaction_mode"] == "SNAPSHOT_REACTION"
    assert "curves" not in snap and "three_col_ledger" not in snap
    assert "严禁拿今日股池倒推过去一年的伪造历史净值" in snap["anti_hindsight_note"]
    assert snap["total_stocks"] == 4 and snap["hit_count"] + snap["missed_count"] == 4
    for c_item in [*snap["hit_capsules"], *snap["missed_capsules"], *snap["warning_capsules"]]:
        assert c_item["code"].endswith((".SZ", ".SH"))
        assert c_item["code"] in c_item["capsule"] and c_item["name"] in c_item["capsule"]
    assert BARE_CODE6_RE.search(json.dumps(snap, ensure_ascii=False)) is None
    assert codes[-1] in {w["code"] for w in snap["warning_capsules"]}

    # Mixed dated + undated paste lines -> explicit HTTP 400 validation error instead of silent drop
    mixed = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": f"2025-05-06 {codes[0]}\n2025-05-07 {codes[1]}\n{codes[2]}",
        "factors": ["vol_atr_norm_14"],
    })
    assert mixed.status_code == 400 and "混合粘贴" in mixed.text


def test_playbook_brick_and_p35_align_with_selection_public_math() -> None:
    from app.shared import selection_public_math as pub
    from app.shared.plugin_kit import load_sibling_module

    pb = load_sibling_module(__file__, "", "factor", "selection_playbooks")
    rng = np.random.default_rng(20261230)
    t_all, n_len = 240, 16
    steps = rng.normal(0.002, 0.022, size=(t_all, n_len))
    c_q = 20.0 * np.exp(np.cumsum(steps, axis=0))
    o_q = c_q * (1.0 + rng.normal(0.0, 0.008, size=(t_all, n_len)))
    h_q = np.maximum(o_q, c_q) * (1.0 + np.abs(rng.normal(0.0, 0.012, size=(t_all, n_len))))
    l_q = np.minimum(o_q, c_q) * (1.0 - np.abs(rng.normal(0.0, 0.012, size=(t_all, n_len))))
    v_m = rng.uniform(5e5, 2.5e6, size=(t_all, n_len))
    um = np.ones((t_all, n_len), dtype=bool)
    masks = pb.compute_playbook_masks_from_ohlcv(o_q, h_q, l_q, c_q, v_m, um)

    for j in range(n_len):
        o_l, h_l, l_l, c_l, v_l = o_q[:, j].tolist(), h_q[:, j].tolist(), l_q[:, j].tolist(), c_q[:, j].tolist(), v_m[:, j].tolist()
        bv = pub.base_vars(o_l, h_l, l_l, c_l, v_l)
        br = pub.compute_brick(o_l, h_l, l_l, c_l, v_l, bv)
        nd = pub.compute_needle(o_l, h_l, l_l, c_l, v_l, bv)
        exp_brick = np.array([bool(p or o_b) for p, o_b in zip(br["ZHU_P"], br["ZHU_O"])], dtype=bool)
        exp_needle = np.array([bool(a or b) for a, b in zip(nd["A_GOLD"], nd["B_WHITE"])], dtype=bool)
        assert np.array_equal(masks["sel:brick"][:, j], exp_brick)
        assert np.array_equal(masks["sel:needle"][:, j], exp_needle)

    # Constant flat volume (zero double-volume yang pillars) -> sel:p35_def must NEVER fire even if peer_defense fires
    v_flat = np.full((t_all, n_len), 1.0e6, dtype=np.float64)
    v_flat[-1, :] = 6.0e5  # <= 0.78x VM20 shrink on last bar
    l_low = np.minimum(o_q, c_q) * 0.96
    masks_flat = pb.compute_playbook_masks_from_ohlcv(o_q, h_q, l_low, c_q, v_flat, um)
    assert int(np.sum(masks_flat["sel:p35_def"])) == 0

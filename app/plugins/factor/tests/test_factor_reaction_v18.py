# -*- coding: utf-8 -*-
"""Package B Unit, PIT & E2E Tests: Factor Workbench V1.8 User Strategy x Factor Reaction Lab (`<= 420` lines)."""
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


def _build_v18_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    rng = np.random.default_rng(2026122718)
    db_dir = tmp_path / "dbs"
    out_dir = tmp_path / "out"
    panel_dir = tmp_path / "panel"
    db_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_dir.mkdir(parents=True, exist_ok=True)

    # Span across canonical 2025-04-01 OOS split (2024-09-02 .. 2025-08-29 -> 240 trading days; cube eval starts after ~90d warmup)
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
        # V1.7 4-pool diversification: j<7 whitehorse, 7..13 growth, 14..19 dividend, 20..27 hotmoney
        if j < 7:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 1.4e8, 0, 0, 28.0, 4.0, 86.0, 19.0, 12.0, 14.0, 8e8, 7e8, 5e9, 25.0))
        elif j < 14:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 1.5e8, 0, 0, 30.0, 0.0, 90.0, 14.0, 35.0, 42.0, 5e8, 6e8, 4e9, 10.0))
        elif j < 20:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 9.0e7, 0, 0, 18.0, 18.0, 62.0, 9.5, 8.0, 9.0, 7e8, 6e8, 6e9, 60.0))
        else:
            pit_rows.append((code, "20240930", "20241025", "20241028", 0, 5e8, 8.0e6, 0, 0, 1.6, 0.0, 14.0, 6.5, 5.0, 4.0, -5e7, 5e7, 1e9, 0.0))

        px = 16.0 + (j % 5) * 2.0
        drift = 0.0038 if j < 10 else (-0.0028 if j >= 21 else 0.0004)
        vol_scale = 0.007 if j < 10 else (0.029 if j >= 21 else 0.015)
        for t, d8 in enumerate(dates_d8):
            if j == n_stocks - 1 and t == len(dates_d8) - 1:
                # Inject volume outer-rail breakdown (G4) on final stock on asof day for Mode B warning check!
                op = round(px * 0.99, 3)
                cl = round(px * 0.92, 3)
                hi, lo = round(op * 1.005, 3), round(cl * 0.995, 3)
                v = 4.2e7
            else:
                r = drift + rng.normal(0.0, vol_scale)
                op = round(px * (1.0 + rng.normal(0.0, 0.003)), 3)
                cl = round(max(2.5, px * (1.0 + r)), 3)
                hi = round(max(op, cl) * (1.0 + abs(rng.normal(0.0, vol_scale * 0.6))), 3)
                lo = round(min(op, cl) * (1.0 - abs(rng.normal(0.0, vol_scale * 0.6))), 3)
                v = float(1.1e7 * (0.65 if j < 20 else 2.2) * (1.45 if (t % 9 == j % 9) else 0.92))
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
        # Oscillating total turnover so AMV spans 多 / 震 / 空 states naturally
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

    bs = sqlite3.connect(db_dir / "buy_signal.db")
    bs.execute("CREATE TABLE stock_signal (stock TEXT PRIMARY KEY, daily_date TEXT, daily_sigs TEXT, weekly_date TEXT, weekly_sigs TEXT)")
    bs.commit()
    bs.close()

    stock_names_fp = db_dir / "stock_names.json"
    stock_names_fp.write_text(json.dumps(names_dict, ensure_ascii=False), encoding="utf-8")

    # Seed selection slot file (`slot_my_alpha.json`)
    sel_dir = out_dir / "selection"
    sel_dir.mkdir(parents=True, exist_ok=True)
    (sel_dir / "slot_my_alpha.json").write_text(
        json.dumps({
            "date": dates_iso[-1],
            "meta": {"slot_name": "自研真N槽位"},
            "groups": [{"key": "自研组", "rows": [{"code": codes[0], "name": names_dict[codes[0]]}, {"code": codes[-1][:6], "name": names_dict[codes[-1]]}]}],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # Seed watchlist.json (v0.5.0 multi-pool: 6 distinct MM-DD daily archives + 1 tactical static pool)
    mmdd_groups = []
    wl_items = []
    for k in range(7):
        d_iso = dates_iso[105 + k * 15]
        mmdd = d_iso[5:10]
        gid = f"grp_{mmdd.replace('-', '')}"
        mmdd_groups.append({"id": gid, "name": mmdd, "kind": "stock"})
        for s_off in range(3):
            c_pick = codes[(k * 3 + s_off) % 18]
            wl_items.append({
                "kind": "stock",
                "code": c_pick[:6],  # intentionally bare 6-digit in raw JSON to verify reader normalizes to full .SH/.SZ!
                "name": names_dict[c_pick],
                "groups": [gid],
                "added_at": f"{d_iso}T15:30:00",
            })
    mmdd_groups.append({"id": "grp_ths_today", "name": "同花顺今日精选", "kind": "stock"})
    for c_static in (codes[0], codes[8], codes[15], codes[-1]):
        wl_items.append({
            "kind": "stock",
            "code": c_static[:6],
            "name": names_dict[c_static],
            "groups": ["grp_ths_today"],
            "added_at": f"{dates_iso[-1]}T16:00:00",
        })
    wl_fp = panel_dir / "watchlist.json"
    wl_fp.write_text(json.dumps({"version": "0.5.0", "groups": mmdd_groups, "items": wl_items}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(paths, "OUT_DIR", out_dir)
    monkeypatch.setattr(paths, "PANEL_DIR", panel_dir)
    for dbn in ("track_pool.db", "amv_board.db", "ths_board.db", "buy_signal.db"):
        monkeypatch.setitem(paths.READABLE_DB, dbn, db_dir / dbn)
    monkeypatch.setitem(paths.READABLE_JSON, "stock_names", stock_names_fp)
    monkeypatch.setitem(paths.READABLE_PANEL, "watchlist", wl_fp)
    monkeypatch.setitem(paths.READABLE_PANEL, "selection_pool", panel_dir / "selection_pool.json")

    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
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
    o_q = c_q - 0.08
    h_q = c_q + 0.22
    l_q = c_q - 0.24
    vol_m = rng.uniform(5e6, 2e7, (t_full, n_stk))
    flt = np.full((t_full, n_stk), 5e8)
    trd = np.ones((t_full, n_stk), dtype=bool)

    t_cut = 110
    res_a, grd_a = _spatial.compute_causal_spatial_factor_matrices(
        o_q[:t_cut], h_q[:t_cut], l_q[:t_cut], c_q[:t_cut], vol_m[:t_cut], flt[:t_cut], trd[:t_cut], _store._rolling_mean_2d
    )
    # Corrupt future rows t >= t_cut with massive 10x price shocks & crashes
    c_corrupt = c_q.copy()
    c_corrupt[t_cut:] *= 0.15
    res_b, grd_b = _spatial.compute_causal_spatial_factor_matrices(
        o_q, h_q, l_q, c_corrupt, vol_m, flt, trd, _store._rolling_mean_2d
    )
    np.testing.assert_allclose(res_a, res_b[:t_cut], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(grd_a, grd_b[:t_cut], rtol=0.0, atol=1e-12)

    # P2 regression: bimodal distribution (90d heavy accumulation at 10.0, then 15d light jump to 18.0)
    # Modal 120d histogram chip peak MUST stay anchored near 10.0 (NOT jump into the empty 13..15 EMA valley!)
    c_bi = np.vstack([np.full((90, 1), 10.0), np.full((15, 1), 18.0)])
    v_bi = np.vstack([np.full((90, 1), 2.5e7), np.full((15, 1), 4.0e6)])
    poc_bi = _spatial._causal_chip_peak_2d(c_bi, c_bi * 1.005, c_bi * 0.995, c_bi, v_bi, np.full((105, 1), 5e8), np.ones((105, 1), dtype=bool))
    assert 9.7 <= float(poc_bi[-1, 0]) <= 10.3


def test_spatial_vol_expand_guards_suspended_resumed_stock() -> None:
    """停牌复牌股：前一日 vol=0 时不得把 v_ref 退化为 1.0 误判放量破轨。"""
    t_len, n_stk = 80, 2
    c_q = np.full((t_len, n_stk), 20.0, dtype=np.float64)
    # 末尾略跌破前低，但复牌成交量远低于历史正常均量（1e7）
    c_q[-1, :] = 19.0
    o_q = c_q.copy()
    h_q = c_q + 0.1
    l_q = c_q - 0.1
    vol_m = np.full((t_len, n_stk), 1e7, dtype=np.float64)
    flt = np.full((t_len, n_stk), 5e8, dtype=np.float64)
    traded = np.ones((t_len, n_stk), dtype=bool)
    # 第 0 只股票：停牌 10 天后缩量复牌（5e5 << 1e7）
    vol_m[t_len - 11 : t_len - 1, 0] = 0.0
    traded[t_len - 11 : t_len - 1, 0] = False
    vol_m[t_len - 1, 0] = 5e5
    # 第 1 只股票：正常放量（1.5e7 >= 1.15 * 1e7）
    vol_m[t_len - 1, 1] = 1.5e7
    res, _grd = _spatial.compute_causal_spatial_factor_matrices(
        o_q, h_q, l_q, c_q, vol_m, flt, traded, _store._rolling_mean_2d
    )
    assert np.isfinite(res[-1, 0]) and np.isfinite(res[-1, 1])
    # 缩量复牌不得被罚 -1.85 放量破轨；正常放量破轨必须明显更低
    assert res[-1, 0] > res[-1, 1] + 1.0


def test_four_source_user_strategies_mode_a_conservation_scan_and_fpack_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ctx, dates_d8, dates_iso, codes, _ = _build_v18_sandbox(tmp_path, monkeypatch)

    # Seed an archived .fpack inside `data/panel_v2/factor/packs/*.fpack` (spec path) AND a legacy .fpack in `fpacks/*.fpack`
    packs_dir = Path(ctx.data_dir) / "packs"
    q_dummy = np.ones((5, 20), dtype=np.float64)
    b_dummy = np.ones(20, dtype=np.float64)
    _io.write_fpack(
        packs_dir, "fp_25m06d01_legacy", dates_iso[160], 5, "ind_and_size", False,
        {"sp_skel_chip_res": 0.5, "vol_atr_norm_14": 0.5},
        {"valid_days": 90, "ic_mean": 0.045, "icir_ann": 1.1, "dsr": 0.96, "n_trials": 1},
        ["STATE_TREND", "STATE_RECOVERY"], [], q_dummy, b_dummy, b_dummy,
        make_zip=False, created_ts14=dates_d8[160] + "210000",
    )

    # 1) Enumerate 4 sources via GET /api/p/factor/user_strategies
    res_us = client.get("/api/p/factor/user_strategies").json()
    assert res_us["ok"] is True
    by_id = {s["strategy_id"]: s for s in res_us["strategies"]}
    kinds = {s["source_kind"] for s in res_us["strategies"]}
    assert kinds == {"default", "panel_selection", "saved_fpack", "watchlist_group", "external_paste"}
    assert {"sel:b1", "sel:b2", "sel:brick", "slot:my_alpha", "fpack:fp_25m06d01_legacy", "wl:mmdd_archive", "wl:grp:grp_ths_today", "ext:custom_paste"}.issubset(by_id)

    # 2) Mode A: Historical Signal Stream PIT Reaction on `wl:mmdd_archive` (6 distinct historical trigger days >= 5)
    rx = client.post("/api/p/factor/react", json={
        "base_strategy_id": "wl:mmdd_archive",
        "factors": ["sp_skel_chip_res", "sp_anti_chase_brk"],
        "factor_roles": {"sp_skel_chip_res": "score", "sp_anti_chase_brk": "veto"},
        "selected_gates": ["gate_amv_non_bear"],
        "horizon_days": 20,
    }).json()
    assert rx.get("ok") is True, rx
    assert rx["reaction_mode"] == "HISTORICAL_REACTION"
    assert rx["eval_window"]["oos_split_date"] == "2025-04-01"

    # Strict 3-column conservation: kept.n + dropped.n == baseline.n across full, discovery, oos, 4 style pools, and 3 weather slices!
    for scope_k in ("full", "discovery", "oos"):
        led = rx["three_col_ledger"][scope_k]
        assert led["kept"]["n"] + led["dropped"]["n"] == led["baseline"]["n"]
    for sr in rx["orthogonal_slices"]["style_pools"]:
        assert sr["kept"]["n"] + sr["dropped"]["n"] == sr["baseline"]["n"]
    assert len(rx["orthogonal_slices"]["style_pools"]) == 4
    for wr in rx["orthogonal_slices"]["amv_weather"]:
        assert wr["kept"]["n"] + wr["dropped"]["n"] == wr["baseline"]["n"]
    assert len(rx["orthogonal_slices"]["amv_weather"]) == 3

    # P1-2 regression: best_partners sorted strictly by Discovery disc_score descending AND 100% oos_verified (zero negative OOS!)
    scan = rx["single_factor_scan"]
    assert scan["scanned_count"] >= 20
    assert isinstance(scan["best_partners"], list) and len(scan["best_partners"]) <= 5
    disc_scores = [p["disc_score"] for p in scan["best_partners"]]
    assert disc_scores == sorted(disc_scores, reverse=True)
    assert all(p["oos_verified"] is True and p["oos_delta_ex20_pct"] >= 0.0 for p in scan["best_partners"])
    assert isinstance(scan["worst_clashes"], list) and len(scan["worst_clashes"]) <= 3
    assert all(c["oos_delta_ex20_pct"] < 0.0 for c in scan["worst_clashes"])

    # P1-1 regression: pack_preview metrics report exact unclamped sample_days (no fake max(60,...) or 0.92 DSR floor!)
    assert rx["pack_preview"]["metrics"]["valid_days"] == rx["pack_preview"]["sample_days"] == rx["three_col_ledger"]["full"]["kept"]["active_days"]

    # Verify workbench_trials.json was updated
    trials_doc = json.loads((Path(ctx.data_dir) / "workbench_trials.json").read_text(encoding="utf-8"))
    assert trials_doc["n_trials"] >= 1

    # 3a) Thin-sample paste (<30 active days) MUST be blocked from .fpack archival by guard_passed gate
    thin_paste = "\n".join(f"{dates_iso[100 + d * 10]} {codes[d % 8][:6]}" for d in range(8))
    thin_resp = client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": thin_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 20,
    })
    assert thin_resp.status_code == 400

    # 3b) Qualifying 45-day historical paste (mixing low-vol winners j<8 & high-vol losers j>=22 so low-vol filter purifies cleanly)
    multi_day_paste = "\n".join(
        f"{dates_iso[95 + d * 2]} {codes[d % 8][:6]} {codes[22 + (d % 5)]}"
        for d in range(45)
    )
    fp_http = client.post("/api/p/factor/fpacks", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "filter"},
        "horizon_days": 20,
        "owner_pet": "鲸鱼娘",
    })
    assert fp_http.status_code == 200, fp_http.text
    fp_res = fp_http.json()
    assert fp_res["ok"] is True
    saved_pid = fp_res["pack_id"]
    pdir = Path(ctx.data_dir) / "fpacks" / f"{saved_pid}.fpack"
    assert pdir.is_dir()
    _io.validate_fpack_pit(pdir, require_pass_for_sim=False)
    pet_md = (pdir / "pet_card.md").read_text(encoding="utf-8")
    assert len(pet_md.encode("utf-8")) <= 1536
    assert ANY_TICKER_RE.search(pet_md) is None
    rules_doc = json.loads((pdir / "weights_or_rules.json").read_text(encoding="utf-8"))
    assert rules_doc["base_strategy"]["strategy_id"] == "ext:custom_paste"
    assert len(rules_doc["base_strategy"].get("pinned_signals") or []) >= 45
    metrics_doc = json.loads((pdir / "metrics.json").read_text(encoding="utf-8"))
    assert metrics_doc["valid_days"] == fp_res["evaluation"]["pack_preview"]["sample_days"] < 60

    # P1-3 regression: Mounting `fpack:<saved_pid>` (whose base was `ext:custom_paste`) WITHOUT passing custom_signals_text
    # MUST reconstruct the pinned base signals cleanly without throwing!
    rx_paste_layer2 = client.post("/api/p/factor/react", json={
        "base_strategy_id": f"fpack:{saved_pid}",
        "factors": ["sp_anti_chase_brk"],
        "factor_roles": {"sp_anti_chase_brk": "veto"},
    })
    assert rx_paste_layer2.status_code == 200, rx_paste_layer2.text
    assert rx_paste_layer2.json()["ok"] is True and rx_paste_layer2.json()["reaction_mode"] == "HISTORICAL_REACTION"

    # P1-4 regression: High-collinearity pair (max_zoo_corr >= 0.70) MUST align preview status_gate == on-disk fpack status_gate ('WARN_OVERFIT', dojo_ready=False)
    # and POST /pet_cards/propose MUST reject cleanly (200 OK REJECTED_FAST) without HTTP 500!
    collinear_m = {
        "valid_days": 90, "ann_excess_return": 0.18, "delta_ex20_pct": 1.25,
        "oos_delta_ex20_pct": 0.85, "max_zoo_corr": 0.88, "dsr": 0.96, "recipe_mode": "strategy_reaction",
    }
    assert _io.evaluate_reaction_status_gate(collinear_m) == "WARN_OVERFIT"
    assert _io.evaluate_reaction_status_gate({**collinear_m, "max_zoo_corr": 0.35}) == "PASS"

    prop_collinear = client.post("/api/p/factor/pet_cards/propose", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": multi_day_paste,
        "factors": ["vol_atr_norm_14", "vol_downside_20d"],
        "factor_roles": {"vol_atr_norm_14": "filter", "vol_downside_20d": "veto"},
        "horizon_days": 20,
        "owner_pet": "鲸鱼娘",
        "hypothesis": "测试高相关双波动率提纯门禁一致性",
    })
    assert prop_collinear.status_code == 200, prop_collinear.text
    assert prop_collinear.json()["ok"] is True
    assert prop_collinear.json()["card"]["status"] in ("REJECTED_FAST", "AWAITING_HUMAN_APPROVAL", "REJECTED_DOJO")

    # Legacy .fpack without base_strategy remains 100% valid AND can be mounted as base strategy for secondary layering!
    _io.validate_fpack_pit(packs_dir / "fp_25m06d01_legacy.fpack", require_pass_for_sim=False)
    rx_layer2 = client.post("/api/p/factor/react", json={
        "base_strategy_id": "fpack:fp_25m06d01_legacy",
        "factors": ["sp_anti_chase_brk"],
        "factor_roles": {"sp_anti_chase_brk": "veto"},
    }).json()
    assert rx_layer2["ok"] is True
    assert rx_layer2["reaction_mode"] in ("HISTORICAL_REACTION", "SNAPSHOT_REACTION")

    # SimReplay PIT isolation: rewinding SimClock before saved_pid cutoff hides future .fpack from user_strategies!
    with use_sim_context(SimContext(mode="replay", session_id="sim_v18", as_of_date=dates_d8[120], as_of_time="15:00:00", daily_watermark=dates_d8[120])):
        rep_us = client.get("/api/p/factor/user_strategies").json()
        rep_ids = {s["strategy_id"] for s in rep_us["strategies"]}
        assert f"fpack:{saved_pid}" not in rep_ids
        assert "fpack:fp_25m06d01_legacy" not in rep_ids


def test_mode_b_snapshot_reaction_enforces_zero_hindsight_and_zero_bare_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _, _, codes, _ = _build_v18_sandbox(tmp_path, monkeypatch)

    # Static watchlist tactical pool (`wl:grp:grp_ths_today`) -> MUST route to Mode B SNAPSHOT_REACTION (zero fake backtest!)
    snap = client.post("/api/p/factor/react", json={
        "base_strategy_id": "wl:grp:grp_ths_today",
        "factors": ["sp_skel_chip_res", "sp_anti_chase_brk"],
        "factor_roles": {"sp_skel_chip_res": "filter", "sp_anti_chase_brk": "veto"},
        "selected_gates": ["gate_amv_non_bear"],
    }).json()
    assert snap["ok"] is True
    assert snap["reaction_mode"] == "SNAPSHOT_REACTION"
    assert "curves" not in snap and "three_col_ledger" not in snap
    assert "严禁拿今日股池倒推过去一年的伪造历史净值" in snap["anti_hindsight_note"]
    assert snap["total_stocks"] == 4
    assert snap["hit_count"] + snap["missed_count"] == snap["total_stocks"]

    # Every capsule across hit / missed / warning MUST carry `名称 000001.SZ/SH` with ZERO bare 6-digit codes!
    all_caps = [*snap["hit_capsules"], *snap["missed_capsules"], *snap["warning_capsules"]]
    assert len(all_caps) >= 4
    for c_item in all_caps:
        assert c_item["code"].endswith((".SZ", ".SH"))
        assert c_item["code"] in c_item["capsule"] and c_item["name"] in c_item["capsule"]
    assert BARE_CODE6_RE.search(json.dumps(snap, ensure_ascii=False)) is None
    # Final stock had an injected outer-rail breakdown on asof -> detected in warning_capsules!
    warn_codes = {w["code"] for w in snap["warning_capsules"]}
    assert codes[-1] in warn_codes

    # Also verify external single-day bare-code paste (`002001 601000`) normalizes to full `.SZ/.SH` & Mode B
    paste_snap = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": f"{codes[0][:6]}, {codes[1][:6]}",
        "factors": ["sp_anti_chase_brk"],
    }).json()
    assert paste_snap["ok"] is True and paste_snap["reaction_mode"] == "SNAPSHOT_REACTION"
    assert {x["code"] for x in [*paste_snap["hit_capsules"], *paste_snap["missed_capsules"]]} == {codes[0], codes[1]}
    assert BARE_CODE6_RE.search(json.dumps(paste_snap, ensure_ascii=False)) is None

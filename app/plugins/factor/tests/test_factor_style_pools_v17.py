# -*- coding: utf-8 -*-
"""Adversarial PIT, Math & E2E Tests for Factor Workbench V1.7 Style Slicing (`<= 600` lines)."""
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
from tools.data_sources.build_inst_holdings import SCHEMA_SQL, fund_statutory_deadline, parse_period_records

_ANCHOR = Path(__file__).resolve().parents[1] / "backend.py"
_backend = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "backend")
_store = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "tensor_store")
_styles = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "style_pools")
_io = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "fpack_io")
_bridge = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_bridge")
_gate = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_evolution_gate")


def _make_tdx_rec(code6: str, *, ann_yymmdd: float, ff_sh: float = 1e8, fund_sh: float = 0.0, north_326: float = 0.0, corp_275: float = 0.0, ssf_sh: float = 0.0, nat_wan: float = 0.0, roe_np: float = 1.5e8, tot_eq: float = 1e9, book_eq: float = 1e9, rev_yoy: float = 10.0, net_yoy: float = 12.0, ded_yoy: float = 12.0, ocf: float = 1.8e8, payout: float = 30.0):
    fl = [0.0] * 340
    fl[71] = tot_eq
    fl[182], fl[183], fl[190] = rev_yoy, net_yoy, ded_yoy
    fl[237], fl[238], fl[265] = ff_sh * 1.5, ff_sh * 1.2, ff_sh
    fl[254], fl[256], fl[274], fl[283], fl[325] = fund_sh, ssf_sh, corp_275, nat_wan, north_326
    fl[270], fl[275], fl[306], fl[313], fl[336] = book_eq, roe_np, ocf, ann_yymmdd, payout
    return types.SimpleNamespace(market_id=0, code=code6, fields=tuple(fl))


def test_parse_period_records_excludes_corp_275_counts_north_326_and_guards_roe_yoy():
    recs_q1 = [
        _make_tdx_rec("600519", ann_yymmdd=260415.0, fund_sh=2.0e7, north_326=5.0e6, corp_275=6.0e7, roe_np=2e8, tot_eq=2e9, book_eq=1e9, net_yoy=80.0, ded_yoy=12.0),
        _make_tdx_rec("300308", ann_yymmdd=260418.0, fund_sh=1.0e7, corp_275=0.0),
        _make_tdx_rec("002001", ann_yymmdd=260420.0, fund_sh=0.0, corp_275=7.5e7),  # 75% general corporate SOE, 0 buy-side!
    ]
    recs_q2 = [
        _make_tdx_rec("600519", ann_yymmdd=260815.0, fund_sh=5.0e7, north_326=1.25e7, corp_275=6.0e7),
        _make_tdx_rec("300308", ann_yymmdd=260725.0, fund_sh=2.5e7, corp_275=0.0),
        _make_tdx_rec("002001", ann_yymmdd=260820.0, fund_sh=0.0, corp_275=7.5e7),
    ]
    rows_q1 = {r[0]: r for r in parse_period_records(recs_q1, "20260331")}
    rows_q2 = {r[0]: r for r in parse_period_records(recs_q2, "20260630")}

    assert set(rows_q1) == {"600519.SH", "300308.SZ", "002001.SZ"}
    # General corporate 275 excluded -> 002001.SZ buyside_ff_pct == 0.0; Northbound 326 included -> 600519 buyside_ff_pct == 25.0%!
    assert rows_q1["002001.SZ"][9] == 0.0 and rows_q1["002001.SZ"][11] == 0.0
    assert rows_q1["600519.SH"][9] == pytest.approx(25.0)
    # Denominator-matched ROE uses tot_eq (2e8 / 2e9 = 10%, not inflated 20% from book_eq) and anti-window-dressing min(net_yoy, ded_yoy)=12%
    assert rows_q1["600519.SH"][12] == pytest.approx(10.0)
    assert rows_q1["600519.SH"][14] == pytest.approx(12.0)
    # Dual-track deadline: 300308 disclosed Q2 on 20260725, but public fund Q2 statutory deadline is 20260831!
    assert rows_q2["300308.SZ"][2] == "20260725"
    assert rows_q2["300308.SZ"][3] == fund_statutory_deadline("20260630") == "20260831"
    # Zero Q1->Q2 sawtooth on inst_q_rank despite 2.5x jump in raw fund_shares
    assert rows_q1["600519.SH"][11] == pytest.approx(rows_q2["600519.SH"][11])
    assert rows_q1["300308.SZ"][11] == pytest.approx(rows_q2["300308.SZ"][11])


def test_dual_track_ann_plus_1d_and_late_annual_monotonic_guard():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_SQL)
    conn.execute("CREATE TABLE corp_action (ts_code TEXT, event_date INTEGER, m REAL, c REAL, PRIMARY KEY(ts_code, event_date))")
    codes = [f"60{1000 + i:04d}.SH" for i in range(12)]
    dates = ["20260417", "20260420", "20260424", "20260427", "20260429", "20260430"]

    for j, c in enumerate(codes):
        # 2025Q3 baseline already active
        conn.execute("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (c, "20250930", "20251025", "20251028", 0, 1e8, 1e7, 0, 0, 10.0, 0.0, 30.0, 10.0, 5.0, 5.0, 1e8, 1e8, 1e9, 20.0))
        # 2026Q1 early stock announcement on 20260417 (statutory fund deadline 20260424)
        conn.execute("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (c, "20260331", "20260417", "20260424", 0, 1e8, 4e7, 0, 0, 40.0 + j, 0.0, 88.0, 24.0, 45.0, 55.0, 2e8, 2.4e8, 1e9, 25.0))
        # Late 2025Q4 annual report announced on 20260429 (AFTER 2026Q1!) with old ROE=7.0 & old inst_q_rank=12.0
        conn.execute("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (c, "20251231", "20260429", "20260429", 1, 1e8, 5e6, 0, 0, 5.0, 0.0, 12.0, 7.0, -10.0, -15.0, 5e7, 7e7, 1e9, 10.0))
    conn.commit()

    raw_close = np.full((len(dates), len(codes)), 20.0)
    log_mc = np.full((len(dates), len(codes)), np.log(80e8))
    ready, mats = _styles._align_dual_track_pit(conn, codes, dates, dates[-1], raw_close, log_mc)
    conn.close()
    assert ready is True

    # 1) On 20260417 (== stock_ann_date), Q1 ROE=24.0 MUST NOT leak yet (still 10.0); takes effect on 20260420 (> 20260417)!
    assert mats["roe_ttm"][0, 0] == pytest.approx(10.0)
    assert mats["roe_ttm"][1, 0] == pytest.approx(24.0)
    # 2) On 20260420 and 20260424 (<= eff_ann_date 20260424), Q1 inst_q_rank=88.0 MUST NOT leak yet (still 30.0); takes effect on 20260427!
    assert mats["inst_q_rank"][1, 0] == pytest.approx(30.0)
    assert mats["inst_q_rank"][2, 0] == pytest.approx(30.0)
    assert mats["inst_q_rank"][3, 0] == pytest.approx(88.0)
    # 3) On 20260430 (day after late 20251231 annual report), monotonic guard MUST preserve 20260331 ROE=24.0 & inst_q_rank=88.0!
    assert mats["roe_ttm"][5, 0] == pytest.approx(24.0)
    assert mats["inst_q_rank"][5, 0] == pytest.approx(88.0)


def test_size_bucket_pct_eliminates_pure_large_cap_correlation():
    rng = np.random.default_rng(77)
    log_mc = np.linspace(np.log(40e8), np.log(8000e8), 250)
    # Raw institutional score strongly driven by market cap (corr > 0.80)
    inst_raw = 20.0 + 12.0 * (log_mc - log_mc.mean()) + rng.normal(0.0, 4.0, 250)
    raw_pct = _styles._pct_rank_1d(inst_raw)
    neut_pct = _styles._size_bucket_pct_1d(inst_raw, log_mc)
    corr_raw = float(np.corrcoef(raw_pct, log_mc)[0, 1])
    corr_neut = float(np.corrcoef(neut_pct, log_mc)[0, 1])
    assert corr_raw > 0.80
    assert abs(corr_neut) < 0.08


def _build_v17_synthetic_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, with_inst_table: bool = True):
    rng = np.random.default_rng(202617)
    db_dir, out_dir = tmp_path / "dbs", tmp_path / "out"
    db_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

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
    if with_inst_table:
        tp.executescript(SCHEMA_SQL)

    cur, dates_d8, dates_iso = datetime(2025, 5, 5), [], []
    while len(dates_d8) < 160:
        if cur.weekday() < 5:
            dates_d8.append(cur.strftime("%Y%m%d"))
            dates_iso.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)

    n_stocks = 60
    codes = [f"60{1000 + i:04d}.SH" if i % 2 == 0 else f"00{2000 + i:04d}.SZ" for i in range(n_stocks)]
    k_rows, f_rows, fs_rows, fund_rows, ca_rows, inst_rows = [], [], [], [], [], []

    for j, code in enumerate(codes):
        tot_sh = float((4 + (j % 6) * 2) * 1e8)
        fs_rows.append((code, "20200101", 1, tot_sh, tot_sh))
        # 5 distinct 12-stock cohorts: 0..11 dividend, 12..23 whitehorse, 24..35 growth, 36..47 hotmoney, 48..59 zombie
        cohort = j // 12
        roe = (11.0, 22.0, 18.0, 6.0, 4.0)[cohort]
        rev_y = (4.0, 9.0, 42.0, 6.0, -5.0)[cohort]
        net_y = (5.0, 11.0, 55.0, -2.0, -12.0)[cohort]
        inst_rk = (62.0, 82.0, 88.0, 18.0, 12.0)[cohort] + (j % 12) * 0.5
        long_ff = 22.0 if cohort == 0 else 1.5
        fund_rows.append((code, "20250331", dates_d8[2], roe, 30.0))
        if cohort == 0:
            ca_rows.append((code, int(dates_d8[3]), 0.0, 0.85))  # ~5.3% cash dividend yield
        if with_inst_table:
            inst_rows.append((code, "20250331", dates_d8[2], dates_d8[2], 0, tot_sh, tot_sh * 0.1, tot_sh * 0.05, 0.0, inst_rk * 0.3, long_ff, inst_rk, roe, rev_y, net_y, 3e8, 4e8, 25e8, 45.0 if cohort == 0 else 15.0))

        px = 16.0
        vol_sc = (0.005, 0.009, 0.014, 0.022, 0.012)[cohort]
        turn_mult = (0.010, 0.015, 0.024, 0.048, 0.003)[cohort]  # cohort 4 has 0.3% zombie turnover!
        drift = 0.0035 if (j % 12) < 4 else -0.001
        for d8 in dates_d8:
            r = drift + rng.normal(0.0, vol_sc)
            op = round(px * (1.0 + rng.normal(0.0, 0.0015)), 3)
            cl = round(max(3.0, px * (1.0 + r)), 3)
            hi = round(max(op, cl) * (1.0 + vol_sc * 0.4), 3)
            lo = round(min(op, cl) * (1.0 - vol_sc * 0.4), 3)
            v = round(tot_sh * turn_mult, 0)
            k_rows.append((code, d8, op, hi, lo, cl, v, v * cl))
            f_rows.append((code, d8, 1.0, 0.0))
            px = cl

    tp.executemany("INSERT INTO kline VALUES (?,?,?,?,?,?,?,?)", k_rows)
    tp.executemany("INSERT INTO factor VALUES (?,?,?,?)", f_rows)
    tp.executemany("INSERT INTO float_shares_events VALUES (?,?,?,?,?)", fs_rows)
    tp.executemany("INSERT INTO fundamental VALUES (?,?,?,?,?)", fund_rows)
    if ca_rows:
        tp.executemany("INSERT INTO corp_action VALUES (?,?,?,?)", ca_rows)
    if inst_rows:
        tp.executemany("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", inst_rows)
    tp.executemany("INSERT INTO sentiment VALUES (?,?,?,?,?)", [(d8, 55.0, 4.0, 3100.0, 1600.0) for d8 in dates_d8])
    tp.commit()
    tp.close()

    ab = sqlite3.connect(db_dir / "amv_board.db")
    ab.executescript("""
        CREATE TABLE daily_total (date TEXT PRIMARY KEY, total REAL);
        CREATE TABLE sector_daily (date TEXT, level TEXT, code TEXT, name TEXT, amv REAL, share REAL, rank INTEGER, d1 REAL, d5 REAL, d20 REAL, PRIMARY KEY(date, level, code));
        CREATE TABLE board_flow (date TEXT, board_code TEXT, close REAL, pct REAL, PRIMARY KEY(date, board_code));
    """)
    boards = [f"8811{10 + b:02d}.TI" for b in range(5)]
    for t, iso in enumerate(dates_iso):
        ab.execute("INSERT INTO daily_total VALUES (?,?)", (iso, 9e11 + t * 1e9))
        for bi, bc in enumerate(boards):
            ab.execute("INSERT INTO sector_daily VALUES (?,?,?,?,?,?,?,?,?,?)", (iso, "L2", bc, f"行业{bi}", (5 - bi) * 2e10, 0.2, bi + 1, 0.5, 1.8, 4.2))
            ab.execute("INSERT INTO board_flow VALUES (?,?,?,?)", (iso, bc, 100.0 + t, 0.4 - 0.1 * bi))
    ab.commit()
    ab.close()

    tb = sqlite3.connect(db_dir / "ths_board.db")
    tb.executescript("CREATE TABLE board (code TEXT PRIMARY KEY, name TEXT, sw_level INTEGER); CREATE TABLE board_member (board_code TEXT, stock TEXT);")
    tb.executemany("INSERT INTO board VALUES (?,?,?)", [(bc, f"行业{i}", 2) for i, bc in enumerate(boards)])
    tb.executemany("INSERT INTO board_member VALUES (?,?)", [(boards[j % 5], c[:6]) for j, c in enumerate(codes)])
    tb.commit()
    tb.close()

    bs = sqlite3.connect(db_dir / "buy_signal.db")
    bs.execute("CREATE TABLE stock_signal (stock TEXT PRIMARY KEY, daily_date TEXT, daily_sigs TEXT, weekly_date TEXT, weekly_sigs TEXT)")
    bs.commit()
    bs.close()

    sn_fp = db_dir / "stock_names.json"
    sn_fp.write_text('{"601000.SH": "红利测试甲", "601012.SH": "白马测试乙"}', encoding="utf-8")
    monkeypatch.setattr(paths, "OUT_DIR", out_dir)
    for dbn in ("track_pool.db", "amv_board.db", "ths_board.db", "buy_signal.db"):
        monkeypatch.setitem(paths.READABLE_DB, dbn, db_dir / dbn)
    monkeypatch.setitem(paths.READABLE_JSON, "stock_names", sn_fp)

    manifest = load_manifest(paths.PLUGINS_DIR / "factor")
    ctx = PluginContext(manifest)
    last_dt = datetime.strptime(dates_d8[-1] + "210500", "%Y%m%d%H%M%S")
    monkeypatch.setattr(PluginContext, "trade_clock", property(lambda self: types.SimpleNamespace(_effective_now=lambda: last_dt, is_trading_day=lambda d=None: True, market_phase=lambda now=None: "post_close", in_continuous_session=lambda now=None: False)))
    app = FastAPI()
    app.include_router(_backend.register(ctx), prefix="/api/p/factor")
    return TestClient(app), ctx, dates_d8, codes, out_dir


def test_v17_e2e_style_slicing_exclusivity_contrast_fpack_dojo_and_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _styles._STYLE_CACHE.clear()
    client, ctx, dates_d8, codes, out_dir = _build_v17_synthetic_env(tmp_path / "full", monkeypatch, with_inst_table=True)

    cat = client.get("/api/p/factor/catalog").json()
    assert cat["ok"] is True and cat["style_ready"] is True
    p_counts = {p["pool_id"]: p["active_on_asof"] for p in cat["style_pools"]}
    for pid in ("dividend", "whitehorse", "growth", "hotmoney"):
        assert p_counts[pid] >= 6
    # Zombie cohort (low turnover + low inst) is excluded from the 4 active buckets -> sum < all
    assert sum(p_counts[pid] for pid in ("dividend", "whitehorse", "growth", "hotmoney")) < p_counts["all"]

    cube = _store.get_or_build_cube(ctx)
    sd = _styles.get_or_build_style_pools(ctx, cube)
    for nm in ("size_neutral", "raw_share"):
        pm = sd["masks"][nm]
        subs = ("dividend", "whitehorse", "growth", "hotmoney")
        for a in range(4):
            assert not np.any(pm[subs[a]] & (~cube["universe_mask"]))
            for b in range(a + 1, 4):
                assert int(np.sum(pm[subs[a]] & pm[subs[b]])) == 0

    # Real unfiltered benchmark invariance proof: blocking T+1 buys on non-selected subpool stocks MUST NOT alter subpool benchmark or strategy excess!
    g_mask = sd["masks"]["size_neutral"]["growth"]
    g_js = np.flatnonzero(g_mask[-10])
    sig_bool = np.zeros_like(g_mask, dtype=bool)
    sig_bool[:, g_js[:2]] = True
    ct_base = _styles.evaluate_style_contrast(sig_bool, cube, sd, is_continuous_sig=False, horizon_days=5)
    cube_lim = {**cube, "can_buy_open": cube["can_buy_open"].copy()}
    cube_lim["can_buy_open"][:, g_js[2:]] = False  # non-picked peers hit limit-up on T+1!
    ct_lim = _styles.evaluate_style_contrast(sig_bool, cube_lim, sd, is_continuous_sig=False, horizon_days=5)
    r_base = next(r for r in ct_base["rows"] if r["pool_id"] == "growth")
    r_lim = next(r for r in ct_lim["rows"] if r["pool_id"] == "growth")
    assert r_base["mean_excess_pct"] == pytest.approx(r_lim["mean_excess_pct"])
    assert r_base["win_rate_pct"] == pytest.approx(r_lim["win_rate_pct"])

    cook = client.post("/api/p/factor/cook", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "style_slice": "growth",
        "style_norm": "size_neutral",
    }).json()
    assert cook["ok"] is True and cook["style_slice"] == "growth"
    ct_rows = {r["pool_id"]: r for r in cook["style_contrast"]["rows"]}
    assert set(ct_rows) == {"all", "dividend", "whitehorse", "growth", "hotmoney"}
    for r in ct_rows.values():
        assert -100.0 <= float(r["max_dd_1x_mtm_pct"]) <= 0.0
    assert "机构成长" in cook["dishes"][0]["pet_card_md"]

    arena = client.post("/api/p/factor/arena", json={
        "strategy_source": "basket",
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "style_slice": "dividend",
        "style_norm": "raw_share",
        "horizon_days": 5,
    }).json()
    assert arena["ok"] is True and arena["style_slice"] == "dividend"
    assert len(arena["style_contrast"]["rows"]) == 5

    # .fpack persistence + Blind Dojo style_slice parity
    fdir = out_dir / "factor" / "fpacks"
    _io.write_fpack(
        fdir, "fp_v17_growth", cube["cutoff_iso"], 5, "ind_and_size", True,
        {"dl_quadrant_score": 0.5, "vol_atr_norm_14": 0.5},
        {"ic_mean": 0.05, "icir_ann": 0.85, "ann_excess_return": 0.12, "max_zoo_corr": 0.35, "dsr": 0.96, "valid_days": 95},
        list(_store.EMOTION_V2_REGIMES), [],
        np.ones((5, 90)), np.ones(90), np.ones(90),
        make_zip=False, style_slice="growth", style_norm="size_neutral",
    )
    mf = _io.validate_fpack_pit(fdir / "fp_v17_growth.fpack", require_pass_for_sim=True)
    assert mf["universe"]["style_slice"] == "growth"

    ledger = _gate.PetEvolutionLedger()
    now_dt = datetime.strptime(dates_d8[-1] + "210500", "%Y%m%d%H%M%S")
    ledger.submit_hypothesis("gene_v17g", "鲸鱼娘", "2025-W49", "post_dojo", "机构成长顺风低波突破", ["dl_quadrant_score", "vol_atr_norm_14"], ["dual_line", "low_vol"], list(_store.EMOTION_V2_REGIMES), "fp_v17_growth", now_dt=now_dt, is_trading_day=True)
    ledger.cards["gene_v17g"].status = "DOJO_CANDIDATE"
    grad = _bridge.run_blind_dojo_graduation(ctx, ledger, "gene_v17g", fdir / "fp_v17_growth.fpack", effective_asof=cube["cutoff_d8"])
    assert len(grad.dojo_records) == 3
    with pytest.raises(ValueError, match="style_slice"):
        bad_dir = fdir / "fp_bad_style.fpack"
        bad_dir.mkdir(parents=True, exist_ok=True)
        (bad_dir / "pet_card.md").write_text("ok\n", encoding="utf-8")
        (bad_dir / "manifest.json").write_text('{"pit_fingerprint":{"price_basis":"arena_qfq","fundamental_align":"ann_date_plus_1d"},"target":{"entry_exec":"open_t+1"},"universe":{"style_slice":"hacked"},"validation":{"status_gate":"PASS"}}', encoding="utf-8")
        _io.validate_fpack_pit(bad_dir, require_pass_for_sim=True)

    # SimReplay isolation: zero disk cache writes & strict daily_watermark truncation
    cache_dir = out_dir / "factor" / "cache"
    for p in cache_dir.glob("*.npz"):
        p.unlink()
    _store._MEM_CUBE_CACHE.clear()
    _styles._STYLE_CACHE.clear()
    wm_d8 = dates_d8[120]
    sim_ctx = SimContext(mode="replay", as_of_date=f"{wm_d8[:4]}-{wm_d8[4:6]}-{wm_d8[6:8]}", as_of_time="15:00:00", daily_watermark=wm_d8)
    with use_sim_context(sim_ctx):
        rep_cook = client.post("/api/p/factor/cook", json={"factors": ["dl_quadrant_score"], "style_slice": "whitehorse"}).json()
        assert rep_cook["ok"] is True and rep_cook["is_replay"] is True
        assert rep_cook["asof"].replace("-", "") == wm_d8
    assert list(cache_dir.glob("*.npz")) == []


def test_graceful_degradation_and_refresh_cache_unlock_when_inst_table_synced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _store._MEM_CUBE_CACHE.clear()
    _styles._STYLE_CACHE.clear()
    client, _, dates_d8, codes, _ = _build_v17_synthetic_env(tmp_path / "empty_inst", monkeypatch, with_inst_table=False)

    cat = client.get("/api/p/factor/catalog").json()
    assert cat["ok"] is True and cat["style_ready"] is False
    assert "build_inst_holdings.py" in cat["style_unlock_guide"]["steps"]
    ok_all = client.post("/api/p/factor/cook", json={"factors": ["dl_quadrant_score"], "style_slice": "all"}).json()
    assert ok_all["ok"] is True
    bad_sub = client.post("/api/p/factor/cook", json={"factors": ["dl_quadrant_score"], "style_slice": "growth"})
    assert bad_sub.status_code == 400 and "build_inst_holdings.py" in bad_sub.json()["detail"]

    # Simulate running build_inst_holdings.py after opening page -> clicking /catalog?refresh=true MUST immediately unlock style_ready=True!
    tp = sqlite3.connect(tmp_path / "empty_inst" / "dbs" / "track_pool.db")
    tp.executescript(SCHEMA_SQL)
    for j, c in enumerate(codes):
        tp.execute("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (c, "20250331", dates_d8[2], dates_d8[2], 0, 5e8, 5e7, 0, 0, 15.0, 2.0, 60.0 + (j % 30), 18.0, 30.0, 35.0, 3e8, 4e8, 25e8, 20.0))
    tp.commit()
    tp.close()
    cat_ref = client.get("/api/p/factor/catalog?refresh=true").json()
    assert cat_ref["ok"] is True and cat_ref["style_ready"] is True

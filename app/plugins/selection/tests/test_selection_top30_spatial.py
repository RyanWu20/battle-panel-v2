# -*- coding: utf-8 -*-
"""Package A Unit & PIT Anti-Lookahead Tests: Spatial Resonance Welded into `精选 Top30` (`<= 350` lines)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Tuple

import pytest

from app.shared.spatial_resonance_pit import (
    build_pit_causal_window,
    classify_spatial_resonance,
    evaluate_top30_spatial_decision,
)
from tools import selection_engine as se
from tools.data_sources.build_inst_holdings import SCHEMA_SQL
from tools.selection_spatial import evaluate_candidate_spatial_for_top30, load_pit_style_pool_map
from tools.selection_top30 import compute_top30_rank_score

BARE_CODE6_RE = re.compile(r"(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?!\.(?:SZ|SH)\b|\d)")


def _make_sp(**kw: Any) -> Dict[str, Any]:
    base = {
        "group": "G2",
        "regime": "BOX_RANGE",
        "pair_state": "BOX_OSCILLATION",
        "direction": "neutral",
        "hit_box_lower": False,
        "hit_chan_lower": False,
        "hit_boll_lower": False,
        "hit_ma_fast": False,
        "hit_ma_slow": False,
        "hit_chip": False,
        "hit_chip_pure": False,
        "hit_skel_static": False,
        "g4_reason": "",
        "chip_peak": 20.0,
        "atr14": 0.6,
        "close_t": 20.5,
        "lower_rail": 19.8,
        "lower_outer": 19.5,
    }
    base.update(kw)
    return base


def _make_raw_bars(n: int = 160, *, mode: str = "uptrend_chip") -> List[Dict[str, Any]]:
    start = dt.date(2025, 4, 1)
    dates: List[str] = []
    cur = start
    while len(dates) < n:
        if cur.weekday() < 5:
            dates.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)

    bars: List[Dict[str, Any]] = []
    px = 20.0
    for i, d8 in enumerate(dates):
        if mode == "uptrend_chip":
            # Long accumulation near 21.0, gentle pull-up & pullback touching chip peak
            if i < n - 35:
                px = 21.0 + (0.18 if i % 2 == 0 else -0.16)
                v = 1.2e7
            elif i < n - 8:
                px = round(px + 0.04, 3)
                v = 9.0e6
            elif i < n - 1:
                px = round(px - 0.11, 3)
                v = 4.5e6
            else:
                px = round(px + 0.14, 3)
                v = 4.2e6
            op = round(px - 0.06, 3)
            hi = round(max(op, px) + 0.12, 3)
            lo = round(min(op, px) - 0.10, 3)
        elif mode == "midair_b2":
            # Consolidation around 15.0 then steep vertical 40% surge away from all lower rails & chip peak -> G2
            if i < n - 18:
                px = 15.0 + (0.12 if i % 2 == 0 else -0.11)
                v = 1.5e7
            elif i < n - 1:
                px = round(px * 1.022, 3)
                v = 1.1e7
            else:
                px = round(px * 1.045, 3)
                v = 2.6e7
            op = round(px * 0.985, 3)
            hi = round(px * 1.008, 3)
            lo = round(op * 0.996, 3)
        else:
            # Bear trend / volume outer-rail breakdown -> G4
            if i < n - 45:
                px = 30.0 - 0.05 * i
                v = 8.0e6
            elif i < n - 1:
                px = round(px * 0.992, 3)
                v = 7.5e6
            else:
                px = round(px * 0.945, 3)
                v = 2.2e7
            op = round(px * 1.025, 3)
            hi = round(op * 1.004, 3)
            lo = round(px * 0.996, 3)

        bars.append({
            "trade_date": d8,
            "raw_open": op,
            "raw_high": hi,
            "raw_low": lo,
            "raw_close": px,
            "vol": v,
            "amount": v * px,
            "qfq_scale": 1.0,
            "qfq_offset": 0.0,
            "float_shares": 5.0e8,
        })
    return bars


def test_four_bonuses_two_vetoes_and_three_banned_cuts_matrix() -> None:
    # GO-1: B2 static channel lower rail OR pure chip peak -> +5 pts (outside growth pool)
    sp_chan = _make_sp(group="G1_SINGLE", regime="SLOPE_CHANNEL", hit_chan_lower=True, hit_skel_static=True)
    d_go1a = evaluate_top30_spatial_decision(sp_chan, eligible_strats=["B2"], style_pool="hotmoney", state3="多")
    assert d_go1a["vetoed"] is False and d_go1a["bonus"] == 5.0
    assert d_go1a["go_rules"] == ["GO-1"] and d_go1a["badges"][0]["label"] == "★通道底起爆"

    sp_chip_pure = _make_sp(group="G1_SINGLE", hit_chip=True, hit_chip_pure=True)
    d_go1b = evaluate_top30_spatial_decision(sp_chip_pure, eligible_strats=["B2"], style_pool="hotmoney", state3="多")
    assert d_go1b["vetoed"] is False and d_go1b["bonus"] == 5.0
    assert d_go1b["badges"][0]["label"] == "★筹码峰起爆"

    # GO-2: Whitehorse resonance home (G3 -> +6, G1 -> +3) + Dividend x chip_peak (+6 / +3)
    sp_g3 = _make_sp(group="G3", hit_box_lower=True, hit_skel_static=True, hit_chip=True)
    d_go2_wh3 = evaluate_top30_spatial_decision(sp_g3, eligible_strats=["B1"], style_pool="whitehorse", state3="震")
    assert d_go2_wh3["bonus"] == 6.0 and "GO-2" in d_go2_wh3["go_rules"]
    assert d_go2_wh3["badges"][0]["label"] == "★白马双共振"

    sp_wh_g1 = _make_sp(group="G1_SINGLE", regime="TREND_MA", hit_ma_slow=True, hit_skel_static=True)
    d_go2_wh1 = evaluate_top30_spatial_decision(sp_wh_g1, eligible_strats=["B1"], style_pool="whitehorse", state3="震")
    assert d_go2_wh1["bonus"] == 3.0 and d_go2_wh1["badges"][0]["label"] == "★白马共振"

    d_go2_div = evaluate_top30_spatial_decision(sp_chip_pure, eligible_strats=["砖形图"], style_pool="dividend", state3="震")
    assert d_go2_div["bonus"] == 3.0 and d_go2_div["badges"][0]["label"] == "★红利筹码峰"

    # GO-3 & CUT-3: Growth pool ONLY awards B2 x chip_peak (+3); growth fast/slow MA MUST get 0.0!
    d_go3_ok = evaluate_top30_spatial_decision(sp_chip_pure, eligible_strats=["B2"], style_pool="growth", state3="多")
    assert d_go3_ok["bonus"] == 3.0 and d_go3_ok["go_rules"] == ["GO-3"]
    assert d_go3_ok["badges"][0]["label"] == "★成长筹码峰"

    sp_gro_fast = _make_sp(group="G1_SINGLE", regime="TREND_MA", hit_ma_fast=True, hit_skel_static=True, hit_chip=False)
    sp_gro_slow = _make_sp(group="G1_SINGLE", regime="TREND_MA", hit_ma_slow=True, hit_skel_static=True, hit_chip=False)
    assert evaluate_top30_spatial_decision(sp_gro_fast, eligible_strats=["B2"], style_pool="growth", state3="多")["bonus"] == 0.0
    assert evaluate_top30_spatial_decision(sp_gro_slow, eligible_strats=["B1"], style_pool="growth", state3="多")["bonus"] == 0.0

    # GO-4 & Controlled Cap <= 6.0: Full-pool Brick x G3 gets +3; Whitehorse Brick x G3 caps at 6.0 (no stacking above 6)
    d_go4 = evaluate_top30_spatial_decision(sp_g3, eligible_strats=["砖形图"], style_pool="hotmoney", state3="震")
    assert d_go4["bonus"] == 3.0 and d_go4["badges"][0]["label"] == "★双轨筹码托底"
    d_wh_brick_g3 = evaluate_top30_spatial_decision(sp_g3, eligible_strats=["砖形图"], style_pool="whitehorse", state3="震")
    assert d_wh_brick_g3["bonus"] == 6.0
    assert compute_top30_rank_score(
        sc_val=80.0, pc_score=75.0, has_pc_snap=True, ml_g="A", state3="多",
        rs_20d=4.0, structure_type="", eligible_strats=["砖形图"], rare_badges=[], spatial_bonus=99.0,
    ) - compute_top30_rank_score(
        sc_val=80.0, pc_score=75.0, has_pc_snap=True, ml_g="A", state3="多",
        rs_20d=4.0, structure_type="", eligible_strats=["砖形图"], rare_badges=[], spatial_bonus=0.0,
    ) == pytest.approx(6.0)

    # CUT-1: B1 or Brick single-dim G1 in hotmoney/growth (box lower dip-buy) MUST get exact 0.0!
    sp_hot_box = _make_sp(group="G1_SINGLE", hit_box_lower=True, hit_skel_static=True, hit_chip=False)
    assert evaluate_top30_spatial_decision(sp_hot_box, eligible_strats=["B1"], style_pool="hotmoney", state3="多")["bonus"] == 0.0
    assert evaluate_top30_spatial_decision(sp_hot_box, eligible_strats=["砖形图"], style_pool="hotmoney", state3="震")["bonus"] == 0.0

    # VETO-1: B2 in hotmoney at G2 mid-air chase -> vetoed!
    sp_g2 = _make_sp(group="G2")
    d_v1 = evaluate_top30_spatial_decision(sp_g2, eligible_strats=["B2"], style_pool="hotmoney", state3="多")
    assert d_v1["vetoed"] is True and d_v1["veto_code"] == "VETO-1"

    # VETO-2: B1 x G4 bear/rail_breakdown OR Brick x hotmoney x G4 -> vetoed; tailwind AMV多 B2 near ceiling NOT false-killed!
    sp_g4_brk = _make_sp(group="G4", g4_reason="rail_breakdown")
    assert evaluate_top30_spatial_decision(sp_g4_brk, eligible_strats=["B1"], style_pool="whitehorse", state3="震")["veto_code"] == "VETO-2"
    assert evaluate_top30_spatial_decision(sp_g4_brk, eligible_strats=["砖形图"], style_pool="hotmoney", state3="震")["veto_code"] == "VETO-2"
    sp_g4_ceil = _make_sp(group="G4", g4_reason="ceiling_block")
    d_b2_ceil = evaluate_top30_spatial_decision(sp_g4_ceil, eligible_strats=["B2"], style_pool="growth", state3="多")
    assert d_b2_ceil["vetoed"] is False


def test_cut2_no_135_atr_chase_and_pit_asof_zero_future_leakage() -> None:
    bars_t = _make_raw_bars(155, mode="uptrend_chip")
    sig_d8 = bars_t[-1]["trade_date"]
    sp_base = classify_spatial_resonance(bars_t, len(bars_t) - 1, code="600519.SH", has_b2=True, is_bull_amv=True)

    # Append 20 future bars with a giant crash AND simulate a future 10-for-10 + cash dividend shifting all historical QFQ factors!
    future_shifted: List[Dict[str, Any]] = []
    for b in bars_t:
        # Latest-anchored scale=0.5, offset=-1.8 on historical bars; re-anchoring to sig_d8 must cancel it to exact 0.0!
        future_shifted.append({**b, "qfq_scale": 0.5, "qfq_offset": -1.8})
    last_dt = dt.datetime.strptime(sig_d8, "%Y%m%d").date()
    for k in range(1, 22):
        fd8 = (last_dt + dt.timedelta(days=k)).strftime("%Y%m%d")
        future_shifted.append({
            "trade_date": fd8, "raw_open": 8.0, "raw_high": 8.5, "raw_low": 7.2, "raw_close": 7.5,
            "vol": 5.0e7, "amount": 3.8e8, "qfq_scale": 1.0, "qfq_offset": 0.0, "float_shares": 5.0e8,
        })

    win_a, _, _, _ = build_pit_causal_window(bars_t, len(bars_t) - 1, code="600519.SH")
    win_b, _, _, _ = build_pit_causal_window(future_shifted, len(bars_t) - 1, code="600519.SH")
    assert win_a == win_b

    dec_a = evaluate_candidate_spatial_for_top30(
        bars_t, signal_date=sig_d8, code="600519.SH", eligible_strats=["B1"], style_pool="whitehorse", state3="多",
    )
    dec_b = evaluate_candidate_spatial_for_top30(
        future_shifted, signal_date=sig_d8, code="600519.SH", eligible_strats=["B1"], style_pool="whitehorse", state3="多",
    )
    assert sp_base["chip_peak"] == dec_b["chip_peak"]
    assert dec_a == dec_b

    # CUT-2 verification: if close & low sit +1.25 ATR above chip_peak (within old falsified 1.35 ATR band, outside static 0.75 ATR), hit_chip MUST be False!
    bars_chase = [dict(b) for b in bars_t]
    atr_t = max(float(sp_base["atr14"]), 0.25)
    cp = float(sp_base["chip_peak"] or 21.0)
    hi_px = round(cp + 1.25 * atr_t, 2)
    bars_chase[-1].update({"raw_open": hi_px - 0.05, "raw_low": hi_px - 0.06, "raw_close": hi_px, "raw_high": hi_px + 0.08})
    sp_chase = classify_spatial_resonance(bars_chase, len(bars_chase) - 1, code="600519.SH", has_b2=True, is_bull_amv=True)
    assert sp_chase["hit_chip"] is False


def test_selection_engine_end_to_end_spatial_veto_downgrade_and_pit_style_pool(tmp_path: Path) -> None:
    # Build 4 stocks on same calendar:
    # 600001.SH (whitehorse clean N-B1) -> kept in Top30
    # 300002.SZ (hotmoney mid-air B2) -> triggered B2 in AMV多 + S mainline, kicked out by VETO-1 to observation (zg_tier=2)
    # 600003.SH & 002004.SZ -> extra universe peers so V1.7 4-pool rank cross-section >= 4 stocks
    n = 150
    start = dt.date(2025, 5, 1)
    dates8: List[str] = []
    cur = start
    while len(dates8) < n:
        if cur.weekday() < 5:
            dates8.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)
    sig_d8 = dates8[-1]

    def _clean_b1_tuples() -> List[Tuple[str, float, float, float, float, float]]:
        out: List[Tuple[str, float, float, float, float, float]] = []
        p = 20.0
        for i, d8 in enumerate(dates8):
            if i < n - 20:
                step = 1.012 if (i % 2 == 0) else 0.991
                p = round(p * step, 4)
                op = p * (0.995 if step > 1.0 else 1.004)
                out.append((d8, op, max(op, p) * 1.004, min(op, p) * 0.996, p, 8.0e6))
            elif i < n - 8:
                p = round(p * 1.014, 4)
                out.append((d8, p * 0.991, p * 1.004, p * 0.989, p, 11.5e6))
            elif i < n - 1:
                p = round(p * 0.987, 4)
                out.append((d8, p * 1.004, p * 1.007, p * 0.995, p, 4.1e6))
            else:
                p = round(p * 1.006, 4)
                out.append((d8, p * 0.996, p * 1.004, p * 0.994, p, 3.6e6))
        return out

    def _midair_b2_tuples() -> List[Tuple[str, float, float, float, float, float]]:
        # Uptrend + steep pull away from chip peak + 8d high-altitude pause + final B2 volume breakout bar (+5.2%)
        out: List[Tuple[str, float, float, float, float, float]] = []
        p = 14.0
        for i, d8 in enumerate(dates8):
            if i < n - 45:
                p = 14.0 + (0.14 if i % 2 == 0 else -0.13)
                out.append((d8, p - 0.05, p + 0.09, p - 0.09, p, 3.0e7))
            elif i < n - 9:
                p = round(p * 1.015, 4)
                out.append((d8, p * 0.990, p * 1.006, p * 0.988, p, 1.2e7))
            elif i < n - 1:
                p = round(p * 0.993, 4)
                out.append((d8, p * 1.003, p * 1.008, p * 0.997, p, 5.5e6))
            else:
                op = round(p * 1.001, 4)
                cl = round(p * 1.052, 4)
                out.append((d8, op, round(cl * 1.002, 4), round(op * 0.998, 4), cl, 1.6e7))
        return out

    data_dir, panel_dir, out_dir = tmp_path / "data", tmp_path / "data" / "panel", tmp_path / "panel_v2"
    panel_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "score").mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(str(data_dir / "track_pool.db"))
    try:
        con.executescript(
            """
            CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL);
            CREATE TABLE float_anchor (code TEXT PRIMARY KEY, float_shares REAL);
            CREATE TABLE corp_action (ts_code TEXT, event_date INTEGER, m REAL, c REAL, PRIMARY KEY(ts_code, event_date));
            """
            + SCHEMA_SQL
        )
        b1_seq = _clean_b1_tuples()
        b2_seq = _midair_b2_tuples()
        for ts, seq in (("600001.SH", b1_seq), ("300002.SZ", b2_seq), ("600003.SH", b1_seq), ("002004.SZ", b1_seq)):
            con.executemany(
                "INSERT INTO kline VALUES(?,?,?,?,?,?,?,?)",
                [(ts, d8, o, h, l, c, v, c * v) for (d8, o, h, l, c, v) in seq],
            )
            con.execute("INSERT INTO float_anchor VALUES(?, 600000000.0)", (ts[:6],))

        # Active PIT institutional records announced well before sig_d8:
        # 600001.SH = whitehorse (high inst_q_rank=88, ROE=18); 300002.SZ = hotmoney (low inst_q_rank=12, high turnover)
        pit_rows = [
            ("600001.SH", "20250630", "20250820", "20250828", 0, 6e8, 1.5e8, 0, 0, 25.0, 5.0, 88.0, 18.5, 14.0, 15.0, 9e8, 8e8, 5e9, 25.0),
            ("300002.SZ", "20250630", "20250820", "20250828", 0, 6e8, 6.0e6, 0, 0, 1.0, 0.0, 12.0, 6.0, 5.0, 4.0, -1e8, 5e7, 1e9, 0.0),
            ("600003.SH", "20250630", "20250820", "20250828", 0, 6e8, 1.8e8, 0, 0, 30.0, 0.0, 92.0, 12.0, 32.0, 38.0, 5e8, 6e8, 4e9, 10.0),
            ("002004.SZ", "20250630", "20250820", "20250828", 0, 6e8, 1.2e8, 0, 0, 20.0, 18.0, 65.0, 9.0, 8.0, 9.0, 7e8, 6e8, 6e9, 55.0),
            # Future disclosure announced ON sig_d8 (must be ignored by strict `ann_date < sig_d8` Fail-Closed rule!)
            ("300002.SZ", "20250930", sig_d8, sig_d8, 0, 6e8, 3.0e8, 0, 0, 50.0, 10.0, 99.0, 26.0, 15.0, 18.0, 12e8, 10e8, 5e9, 30.0),
        ]
        con.executemany("INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", pit_rows)
        con.commit()
    finally:
        con.close()

    (data_dir / "stock_names.json").write_text(
        json.dumps({"600001.SH": "白马真龙", "300002.SZ": "游资悬空", "600003.SH": "成长先锋", "002004.SZ": "红利基石"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel_dir / "amv_regime_latest.json").write_text(json.dumps({"state": "多"}, ensure_ascii=False), encoding="utf-8")
    (out_dir / "score" / "latest.json").write_text(
        json.dumps({
            "meta": {"asof": f"{sig_d8[:4]}-{sig_d8[4:6]}-{sig_d8[6:]}"},
            "rows": [
                {"code6": "600001", "name": "白马真龙", "score": 84.0, "grade": "A", "mainline_grade": "S"},
                {"code6": "300002", "name": "游资悬空", "score": 86.0, "grade": "A", "mainline_grade": "S"},
                {"code6": "600003", "name": "成长先锋", "score": 80.0, "grade": "A", "mainline_grade": "A"},
                {"code6": "002004", "name": "红利基石", "score": 78.0, "grade": "B", "mainline_grade": "B"},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    doc = se.build_selection_snapshot(data_dir, panel_dir, out_dir=out_dir, slot="public_classic", log=lambda _m: None)
    by_g = {g["key"]: g for g in doc["groups"]}
    t30 = by_g["精选Top30"]
    t30_codes = [r["code"] for r in t30["rows"]]

    # Verify future disclosure on sig_d8 did NOT turn 300002.SZ into whitehorse: it stayed hotmoney & got VETO-1!
    assert "300002.SZ" not in t30_codes
    assert "600001.SH" in t30_codes
    meta = t30["top30_meta"]
    assert meta["spatial_vetoed_count"] >= 1
    veto_item = next(w for w in meta["spatial_vetoed_watch"] if w["code"] == "300002.SZ")
    assert veto_item["veto_code"] == "VETO-1"
    assert veto_item["capsule"] == "游资悬空 300002.SZ"
    assert BARE_CODE6_RE.search(json.dumps(meta["spatial_vetoed_watch"], ensure_ascii=False)) is None

    # And in the B2 strategy group, 300002.SZ was downgraded to observation (zg_tier == 2) with veto badge
    b2_row = next(r for r in by_g["B2"]["rows"] if r["code"] == "300002.SZ")
    assert b2_row["zg_tier"] == 2
    assert "【降级观察】VETO-1" in b2_row["zg_buy_hint"]
    assert any(b["label"] == "半空追高禁" for b in b2_row["badges"])

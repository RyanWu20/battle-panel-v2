# -*- coding: utf-8 -*-
"""panel-v2 Quantitative Factor Workbench V1 — PIT Tensor Cube Builder & Cache (<= 420 lines)."""
from __future__ import annotations

import bisect, contextlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from app.core.contract import get_sim_context, is_replay
from app.shared.arena_evolution_math import build_daily_regime_series
from app.shared.arena_qfq import load_qfq_bars_from_track_pool, norm_d8
from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_spatial = _load_sibling(__file__, __package__ or "", "factor", "spatial_factors")
FACTOR_ZOO_CATALOG, EMOTION_V2_REGIMES = _reg.FACTOR_ZOO_CATALOG, _reg.EMOTION_V2_REGIMES
CUBE_SCHEMA_VER, DEFAULT_EVAL_DAYS, WARMUP_BARS, MIN_MKTCAP_RMB = "u40_v5_sp18", 242, 120, 40e8
_MEM_CUBE_CACHE, _CLEAN_FAC_CACHE = TTLCache(max_size=4), TTLCache(max_size=96)


_TZ_CN = timezone(timedelta(hours=8))

def d8_to_iso(d8: str) -> str:
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s := norm_d8(d8)) == 8 else ""

def norm_ts14(raw: Any, default_hms: str = "235959") -> str:
    if isinstance(raw, datetime): return raw.strftime("%Y%m%d%H%M%S")
    dg = "".join(c for c in str(raw or "") if c.isdigit())
    return dg[:14] if (len(dg) >= 14 and norm_d8(dg[:8])) else ((dg + default_hms) if (len(dg) == 8 and norm_d8(dg)) else "")

def now_cn_dt(ctx: Any = None) -> datetime:
    tc = getattr(ctx, "trade_clock", None) if ctx is not None else None
    dt = tc._effective_now() if (tc is not None and hasattr(tc, "_effective_now")) else datetime.now(_TZ_CN)
    return dt.replace(tzinfo=None) if getattr(dt, "tzinfo", None) else dt

def resolve_effective_clock(ctx: Any, requested_asof: str = "") -> Tuple[str, str, bool]:
    req8, sim_mod = norm_d8(requested_asof), getattr(ctx, "sim", None)
    in_rep = bool(sim_mod.is_replay()) if (sim_mod and hasattr(sim_mod, "is_replay")) else is_replay()
    if in_rep:
        sc = (sim_mod.get_sim_context() if (sim_mod and hasattr(sim_mod, "get_sim_context")) else None) or get_sim_context()
        wm_fn = getattr(sim_mod, "daily_watermark", None) if sim_mod else None
        wm8 = norm_d8((wm_fn() if callable(wm_fn) else "") or getattr(sc, "daily_watermark", "") or getattr(sc, "as_of_date", ""))
        if not wm8 or not (ad8 := norm_d8(getattr(sc, "as_of_date", "")) or wm8): raise ValueError("回放态缺少有效 daily_watermark，已阻断因子读取防未来泄露")
        hms = dg[:6] if len(dg := "".join(c for c in str(getattr(sc, "as_of_time", "") or "15:00:00") if c.isdigit())) >= 6 else "150000"
        return (min(wm8, req8) if req8 else wm8), (min(f"{ad8}{hms}", f"{req8}235959") if req8 else f"{ad8}{hms}"), True
    now_ts = now_cn_dt(ctx).strftime("%Y%m%d%H%M%S")
    if req8: return req8, min(now_ts, f"{req8}235959"), False
    conn = ctx.db_read("track_pool.db")
    try:
        for probe in ("000001.SH", "600519.SH", "000001.SZ"):
            if (row := conn.execute("SELECT trade_date FROM kline WHERE ts_code = ? ORDER BY trade_date DESC LIMIT 1", (probe,)).fetchone()) and norm_d8(row[0]): return norm_d8(row[0]), now_ts, False
        row_any = conn.execute("SELECT MAX(trade_date) FROM kline").fetchone()
        return (norm_d8(row_any[0]) if row_any and row_any[0] else now_ts[:8]), now_ts, False
    finally: conn.close()

def resolve_effective_asof(ctx: Any, requested_asof: str = "") -> Tuple[str, bool]:
    d8, _, rep = resolve_effective_clock(ctx, requested_asof); return d8, rep

def _rolling_mean_2d(arr: np.ndarray, win: int) -> np.ndarray:
    t_len, n_len = arr.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    if t_len < win or win < 1: return out
    valid = np.isfinite(arr)
    csum = np.vstack([np.zeros((1, n_len)), np.cumsum(np.where(valid, arr, 0.0), axis=0)])
    ccnt = np.vstack([np.zeros((1, n_len), dtype=np.int32), np.cumsum(valid.astype(np.int32), axis=0)])
    w_sum, w_cnt = csum[win:] - csum[:-win], ccnt[win:] - ccnt[:-win]
    ok, sub = w_cnt >= max(1, int(win * 0.7)), np.full((t_len - win + 1, n_len), np.nan, dtype=np.float64)
    sub[ok] = w_sum[ok] / w_cnt[ok]
    out[win - 1 :] = sub
    return out


def _rolling_std_2d(arr: np.ndarray, win: int) -> np.ndarray:
    mu = _rolling_mean_2d(arr, win)
    return np.sqrt(np.maximum(0.0, _rolling_mean_2d(arr * arr, win) - mu * mu))

def _pct_rank_rows(mat: np.ndarray) -> np.ndarray:
    out = np.full(mat.shape, np.nan, dtype=np.float64)
    for t in range(mat.shape[0]):
        if (cnt := int(np.sum(v := np.isfinite(mat[t])))) >= 2:
            out[t, v] = (_math._avg_ranks_1d(mat[t, v]) - 1.0) / (cnt - 1.0) * 100.0
    return out


def _is_ashare_eq(code: str) -> bool:
    return len(code) >= 9 and code[:2] in ("00", "30", "60", "68") and code.endswith((".SZ", ".SH"))

def _load_pit_shares_and_candidates(conn: Any, min_d8: str, max_d8: str, stock_names: Dict[str, str], min_mktcap: float) -> Tuple[List[str], Dict[str, List[Tuple[str, float, float]]], Dict[str, str]]:
    tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
    ev_map: Dict[str, List[Tuple[str, float, float]]] = {}
    max_sh: Dict[str, float] = {}
    if "float_shares_events" in tables:
        ev_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(float_shares_events)").fetchall()}
        share_col = "total_shares" if "total_shares" in ev_cols else ("float_shares" if "float_shares" in ev_cols else "")
        float_col = "float_shares" if "float_shares" in ev_cols else share_col
        if share_col and "ts_code" in ev_cols and "eff_date" in ev_cols:
            for r in conn.execute(f"SELECT ts_code, eff_date, {float_col}, {share_col} FROM float_shares_events WHERE eff_date <= ? AND {share_col} > 0 ORDER BY ts_code, eff_date ASC", (max_d8,)):
                if _is_ashare_eq(code := str(r[0] or "").strip().upper()):
                    ts_v, fs_v = float(r[3] or 0.0), float(r[2] or r[3] or 0.0)
                    ev_map.setdefault(code, []).append((norm_d8(r[1]), fs_v if fs_v > 0 else ts_v, ts_v))
                    max_sh[code] = max(ts_v, max_sh.get(code, 0.0))
    if not max_sh and "float_anchor" in tables:
        fa_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(float_anchor)").fetchall()}
        code_col = "ts_code" if "ts_code" in fa_cols else ("code" if "code" in fa_cols else "")
        share_col = "total_shares" if "total_shares" in fa_cols else ("float_shares" if "float_shares" in fa_cols else "")
        float_col = "float_shares" if "float_shares" in fa_cols else share_col
        if code_col and share_col:
            for r in conn.execute(f"SELECT {code_col}, {float_col}, {share_col} FROM float_anchor WHERE {share_col} > 0"):
                if _is_ashare_eq(code := str(r[0] or "").strip().upper()):
                    ts_v, fs_v = float(r[2] or 0.0), float(r[1] or r[2] or 0.0)
                    ev_map[code], max_sh[code] = [("19900101", fs_v if fs_v > 0 else ts_v, ts_v)], ts_v
    if not max_sh:
        for r in conn.execute("SELECT DISTINCT ts_code FROM kline"):
            if _is_ashare_eq(code := str(r[0] or "").strip().upper()):
                ev_map[code], max_sh[code] = [("19900101", 5e8, 5e8)], 5e8

    all_a, cands, first_dates = sorted(max_sh.keys()), [], {}
    for i in range(0, len(all_a), 750):
        sub = all_a[i : i + 750]
        ph = ",".join("?" for _ in sub)
        mx = {str(r[0]).upper(): float(r[1] or 0.0) for r in conn.execute(f"SELECT ts_code, MAX(close) FROM kline WHERE ts_code IN ({ph}) AND trade_date >= ? AND trade_date <= ? GROUP BY ts_code", [*sub, min_d8, max_d8])}
        if keep := [c for c in sub if mx.get(c, 0.0) * max_sh.get(c, 0.0) >= min_mktcap]:
            ph2 = ",".join("?" for _ in keep)
            for r in conn.execute(f"SELECT ts_code, MIN(trade_date) FROM kline WHERE ts_code IN ({ph2}) GROUP BY ts_code", keep):
                first_dates[str(r[0]).upper()] = norm_d8(r[1])
            for c in keep:
                nm = str(stock_names.get(c) or stock_names.get(c[:6]) or "")
                if "ST" not in nm.upper() and "退" not in nm: cands.append(c)
    return sorted(cands), ev_map, first_dates

def _load_industry_and_sector_features(ctx: Any, codes: List[str], dates_d8: List[str]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    t_len, n_len = len(dates_d8), len(codes)
    ind_codes = np.zeros(n_len, dtype=np.int32)
    sec_pct, sec_vel5, sec_stealth, sec_crowd = [np.full((t_len, n_len), np.nan, dtype=np.float64) for _ in range(4)]
    mainline_mask = np.zeros((t_len, n_len), dtype=bool)
    if not codes or not dates_d8: return ind_codes, sec_pct, sec_vel5, sec_stealth, sec_crowd, mainline_mask

    s6_board: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        tb = ctx.db_read("ths_board.db")
        try:
            b_lvl = {str(r[0]): int(r[1] or 0) for r in tb.execute("SELECT code, sw_level FROM board")}
            for r in tb.execute("SELECT board_code, stock FROM board_member"):
                bc, s6 = str(r[0] or ""), str(r[1] or "").strip()[:6]
                if len(s6) == 6 and bc in b_lvl and (s6 not in s6_board or b_lvl.get(bc) == 2):
                    s6_board[s6] = bc
        finally:
            tb.close()

    uniq_b = sorted({s6_board.get(c[:6], "UNMAPPED") for c in codes})
    b_idx = {b: i for i, b in enumerate(uniq_b)}
    for j, c in enumerate(codes): ind_codes[j] = b_idx[s6_board.get(c[:6], "UNMAPPED")]
    if not (mapped := [b for b in uniq_b if b != "UNMAPPED"]): return ind_codes, sec_pct, sec_vel5, sec_stealth, sec_crowd, mainline_mask

    d_lo, d_hi = d8_to_iso(dates_d8[0]), d8_to_iso(dates_d8[-1])
    d_map, bm, nb = {d8_to_iso(d): i for i, d in enumerate(dates_d8)}, {b: i for i, b in enumerate(mapped)}, len(mapped)
    b_amv, b_fpct, has_f = np.full((t_len, nb), np.nan), np.zeros((t_len, nb)), np.zeros((t_len, nb), dtype=bool)
    with contextlib.suppress(Exception):
        ab = ctx.db_read("amv_board.db")
        try:
            for r in ab.execute("SELECT date, code, amv FROM sector_daily WHERE date >= ? AND date <= ? AND level IN ('L2', 'L3')", (d_lo, d_hi)):
                if (ti := d_map.get(str(r[0]))) is not None and (bi := bm.get(str(r[1]))) is not None and r[2] is not None:
                    b_amv[ti, bi] = float(r[2])
            for r in ab.execute("SELECT date, board_code, pct FROM board_flow WHERE date >= ? AND date <= ? AND pct IS NOT NULL", (d_lo, d_hi)):
                if (ti := d_map.get(str(r[0]))) is not None and (bi := bm.get(str(r[1]))) is not None:
                    b_fpct[ti, bi], has_f[ti, bi] = float(r[2]) * 0.01, True
        finally:
            ab.close()

    b_amv_pct, comp5, l1p = _pct_rank_rows(b_amv), np.full((t_len, nb), np.nan), np.log1p(np.clip(b_fpct, -0.45, 0.45))
    for t in range(5, t_len):
        ok_f = np.sum(has_f[t - 4 : t + 1], axis=0) >= 3
        comp5[t, ok_f] = np.expm1(np.sum(l1p[t - 4 : t + 1, ok_f], axis=0))
    b_real_pct, b_vel5, b_crowd = _pct_rank_rows(comp5), np.full((t_len, nb), np.nan), np.full((t_len, nb), np.nan)
    b_vel5[5:] = 0.6 * (b_amv_pct[5:] - b_amv_pct[:-5]) + 0.4 * (b_real_pct[5:] - 50.0)
    for t in range(20, t_len):
        win, cur = b_amv[max(0, t - 59) : t + 1], b_amv[t]
        if np.any(ok_c := np.isfinite(cur) & (np.sum(np.isfinite(win), axis=0) >= 15)):
            less = np.sum(np.where(np.isfinite(win[:, ok_c]), win[:, ok_c] <= cur[None, ok_c], False), axis=0)
            b_crowd[t, ok_c] = (less / np.maximum(1, np.sum(np.isfinite(win[:, ok_c]), axis=0))) * 100.0

    b_ml = (b_amv_pct >= 80.0) & np.where(np.isfinite(comp5), comp5 > 0.0, True)
    for j, c in enumerate(codes):
        if (bi := bm.get(s6_board.get(c[:6], ""))) is not None:
            sec_pct[:, j], sec_vel5[:, j], mainline_mask[:, j] = b_amv_pct[:, bi], b_vel5[:, bi], b_ml[:, bi]
            sec_stealth[:, j], sec_crowd[:, j] = (b_amv_pct - b_real_pct)[:, bi], -b_crowd[:, bi]
    return ind_codes, sec_pct, sec_vel5, sec_stealth, sec_crowd, mainline_mask


def _load_pit_fundamentals(conn: Any, codes: List[str], dates_d8: List[str], max_d8: str) -> Tuple[np.ndarray, np.ndarray]:
    """Strict ann_date + 1d alignment (trade_date > announce_time; never report_date ffill)."""
    t_len, n_len = len(dates_d8), len(codes)
    roe_m, gmy_m = np.full((t_len, n_len), np.nan), np.full((t_len, n_len), np.nan)
    tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
    if "fundamental" not in tables or not codes: return roe_m, gmy_m
    c_to_j, recs = {c: j for j, c in enumerate(codes)}, {}
    for i in range(0, len(codes), 750):
        sub = codes[i : i + 750]
        ph = ",".join("?" for _ in sub)
        for r in conn.execute(f"SELECT ts_code, report_date, announce_time, roe, gross_margin FROM fundamental WHERE ts_code IN ({ph}) AND announce_time IS NOT NULL AND announce_time != '' AND announce_time <= ?", [*sub, max_d8]):
            code, rep8, ann8 = str(r[0] or "").upper(), norm_d8(r[1]), norm_d8(r[2])
            if code in c_to_j and len(ann8) == 8 and len(rep8) == 8:
                rv, gv = (float(r[3]) if r[3] is not None else None), (float(r[4]) if (r[4] is not None and float(r[4]) != 0.0) else None)
                recs.setdefault(c_to_j[code], []).append((ann8, rep8, rv, gv))
    for j, rows in recs.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        gm_rep, ev_r, ev_g = {}, [], []
        for ann8, rep8, rv, gv in rows:
            if rv is not None: ev_r.append((ann8, rv))
            if gv is not None:
                if (prev_rep := f"{int(rep8[:4]) - 1:04d}{rep8[4:]}") in gm_rep:
                    ev_g.append((max(ann8, gm_rep[prev_rep][0]), gv - gm_rep[prev_rep][1]))
                gm_rep[rep8] = (ann8, gv)
        for evs, tgt in ((ev_r, roe_m), (ev_g, gmy_m)):
            cur, ptr = np.nan, 0
            for t, d8 in enumerate(dates_d8):
                while ptr < len(evs) and d8 > evs[ptr][0]: cur, ptr = evs[ptr][1], ptr + 1
                tgt[t, j] = cur
    return roe_m, gmy_m


def _build_emotion_v2_regimes(ctx: Any, sent_rows: List[Dict[str, Any]], dates_d8: List[str], close_qfq: np.ndarray, traded: np.ndarray, in_replay: bool) -> List[str]:
    max_d8, amv_doc, panic_rows, amv_bull = dates_d8[-1], None, [], {}
    if not in_replay:
        with contextlib.suppress(Exception):
            if isinstance(raw_a := ctx.panel_json("amv_regime_latest"), dict):
                amv_doc = {"recent_switches": [s for s in (raw_a.get("recent_switches") or []) if isinstance(s, dict) and norm_d8(s.get("date")) <= max_d8]}
                if norm_d8(raw_a.get("date")) <= max_d8: amv_doc.update(date=raw_a.get("date"), state=raw_a.get("state"))
        with contextlib.suppress(Exception):
            if isinstance(raw_p := ctx.panel_json("panic_breadth"), dict):
                panic_rows = [r for r in (raw_p.get("series") or []) if isinstance(r, dict) and norm_d8(r.get("date") or r.get("trade_date")) <= max_d8]
    with contextlib.suppress(Exception):
        ab = ctx.db_read("amv_board.db")
        try:
            dt_rows = ab.execute("SELECT date, total FROM daily_total WHERE date >= ? AND date <= ? ORDER BY date ASC", (d8_to_iso(dates_d8[0]), d8_to_iso(max_d8))).fetchall()
            tots = [float(r[1] or 0.0) for r in dt_rows]
            for i, r in enumerate(dt_rows):
                w = tots[max(0, i - 9) : i + 1]
                amv_bull[norm_d8(r[0])] = tots[i] >= (sum(w) / max(1, len(w)))
        finally: ab.close()

    base = build_daily_regime_series(amv_regime_doc=amv_doc, panic_series=panic_rows, sentiment_rows=sent_rows)
    regimes, prev_b100 = [], 50.0
    for t, d8 in enumerate(dates_d8):
        up_r = float(np.mean(close_qfq[t, vr] > close_qfq[t - 1, vr])) if (t >= 1 and int(np.sum(vr := traded[t] & traded[t - 1] & (close_qfq[t - 1] > 0))) >= 10) else 0.50
        info = base.get(d8) or {}
        mreg, p_sc = str(info.get("macro_regime") or ""), info.get("emotion_score")
        b100 = float(p_sc) if p_sc is not None else (up_r * 100.0)
        bull = (mreg == "TAILWIND") or (amv_bull.get(d8, up_r >= 0.50) and mreg != "HEADWIND")
        regimes.append("STATE_RECOVERY" if (prev_b100 < 24.0 and b100 - prev_b100 >= 10.0) else ("STATE_FREEZE" if b100 < 24.0 else ("STATE_HEAT" if b100 >= 84.0 else ("STATE_TREND" if (bull and b100 >= 50.0) else ("STATE_DIVERGE" if bull else "STATE_CHAOS")))))
        prev_b100 = b100
    return regimes

def _sim_cache_scope(ctx: Any, eff_d8: str, in_rep: bool) -> tuple:
    if not in_rep: return ("live", eff_d8)
    sim_mod = getattr(ctx, "sim", None)
    sc = (sim_mod.get_sim_context() if (sim_mod and hasattr(sim_mod, "get_sim_context")) else None) or get_sim_context()
    return ("replay", eff_d8, norm_d8(getattr(sc, "as_of_date", "")), str(getattr(sc, "as_of_time", "") or ""), bool(getattr(sc, "reveal", False)))

def get_or_build_cube(ctx: Any, *, asof: str = "", eval_days: int = DEFAULT_EVAL_DAYS, force_rebuild: bool = False) -> Dict[str, Any]:
    """Load or build PIT-clean `[T, N, F]` float32 tensor cube (`ctx.data_dir/cache` in live; zero disk I/O in replay)."""
    eff_d8, in_rep = resolve_effective_asof(ctx, asof)
    scope = _sim_cache_scope(ctx, eff_d8, in_rep)
    mem_key = (str(ctx.data_dir), CUBE_SCHEMA_VER, scope, int(eval_days))
    if not force_rebuild and (hit := _MEM_CUBE_CACHE.get(mem_key, ttl=300.0)) is not None: return hit

    cache_dir = Path(ctx.data_dir) / "cache"
    ed_sfx = "" if int(eval_days) == DEFAULT_EVAL_DAYS else f"_{int(eval_days)}d"
    npz_path = cache_dir / (f"factor_cube_u40_{eff_d8}{ed_sfx}.npz" if norm_d8(asof) else f"factor_cube_u40{ed_sfx}.npz")
    if not in_rep and not force_rebuild and npz_path.is_file():
        with contextlib.suppress(Exception), np.load(npz_path, allow_pickle=False) as z:
            if str(z["schema_ver"][0]) == CUBE_SCHEMA_VER and str(z["cutoff_d8"][0]) == eff_d8 and int(z["eval_days"][0]) == int(eval_days):
                av_ids = [str(x) for x in z["available_ids"].tolist()]
                un_map = {p[0]: (p[1] if len(p) > 1 else "暂缺数据源") for s in z["unavailable_reasons"].tolist() if (p := str(s).split("|", 1)) and p[0]}
                cube = {"cache_scope": scope, "cutoff_d8": eff_d8, "cutoff_iso": d8_to_iso(eff_d8), "is_replay": False, "dates": [str(x) for x in z["dates"].tolist()], "codes": [str(x) for x in z["codes"].tolist()], "regimes": [str(x) for x in z["regimes"].tolist()], "open_prices": z["open_prices"].astype(np.float64), "raw_open": z["raw_open"].astype(np.float64), "raw_close": z["raw_close"].astype(np.float64), "qfq_scale": z["qfq_scale"].astype(np.float64), "qfq_offset": z["qfq_offset"].astype(np.float64), "turn_20d": z["turn_20d"].astype(np.float64), "universe_mask": z["universe_mask"].astype(bool), "mainline_mask": z["mainline_mask"].astype(bool), "can_buy_open": z["can_buy_open"].astype(bool), "can_sell_open": z["can_sell_open"].astype(bool), "log_mktcap": z["log_mktcap"].astype(np.float64), "industry_codes": z["industry_codes"].astype(np.int32), "tensor": z["tensor"].astype(np.float32), "factor_idx": {f: i for i, f in enumerate(av_ids)}, "unavailable": un_map}
                _MEM_CUBE_CACHE.set(mem_key, cube)
                return cube

    stock_names: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        if isinstance(raw_nm := ctx.json_read("stock_names"), dict): stock_names = {str(k): str(v) for k, v in raw_nm.items()}
    min_cal_d8 = (datetime.strptime(eff_d8, "%Y%m%d") - timedelta(days=int((eval_days + WARMUP_BARS) * 1.65 + 30))).strftime("%Y%m%d")
    sent_rows, b1_hits, conn = [], {}, ctx.db_read("track_pool.db")
    try:
        codes, ev_map, first_dates = _load_pit_shares_and_candidates(conn, min_cal_d8, eff_d8, stock_names, MIN_MKTCAP_RMB)
        if len(codes) < 35: codes, ev_map, first_dates = _load_pit_shares_and_candidates(conn, min_cal_d8, eff_d8, stock_names, 0.0)
        cal = conn.execute("SELECT DISTINCT trade_date FROM kline WHERE ts_code IN ('000001.SH','000001.SZ','600519.SH') AND trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC", (min_cal_d8, eff_d8)).fetchall()
        if not cal: cal = conn.execute("SELECT DISTINCT trade_date FROM kline WHERE trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC", (min_cal_d8, eff_d8)).fetchall()
        all_dates = [norm_d8(r[0]) for r in cal if norm_d8(r[0])][-(eval_days + WARMUP_BARS) :]
        t_all, n_len = len(all_dates), len(codes)
        if t_all < 20 or n_len == 0: raise RuntimeError(f"因子张量样本不足（T={t_all}, N={n_len}, asof={eff_d8}）")
        roe_all, gmy_all = _load_pit_fundamentals(conn, codes, all_dates, eff_d8)
        tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
        if "sentiment" in tbls: sent_rows = [dict(r) for r in conn.execute("SELECT trade_date, zt_total, dt_total, up_cnt, down_cnt FROM sentiment WHERE trade_date <= ? ORDER BY trade_date ASC", (eff_d8,))]
        if "signal" in tbls:
            for r in conn.execute("SELECT ts_code, trade_date, signal_type FROM signal WHERE trade_date >= ? AND trade_date <= ?", (all_dates[0], eff_d8)):
                if "B1" in str(r[2] or "").upper(): b1_hits[(str(r[0] or "").upper(), norm_d8(r[1]))] = 1.0
    finally: conn.close()

    d_to_t, c_to_j = {d: i for i, d in enumerate(all_dates)}, {c: j for j, c in enumerate(codes)}
    o_q, h_q, l_q, c_q, o_raw, c_raw = [np.full((t_all, n_len), np.nan, dtype=np.float64) for _ in range(6)]
    q_sc, q_off = np.ones((t_all, n_len), dtype=np.float64), np.zeros((t_all, n_len), dtype=np.float64)
    vol_m, amt_m, traded = np.zeros((t_all, n_len)), np.zeros((t_all, n_len)), np.zeros((t_all, n_len), dtype=bool)
    for b0 in range(0, n_len, 800):
        batch = codes[b0 : b0 + 800]
        bmap = load_qfq_bars_from_track_pool(ctx, batch, min_date=all_dates[0], max_date=eff_d8, anchor_date=eff_d8)
        for off, code in enumerate(batch):
            j = b0 + off
            for b in bmap.get(code, ()):
                if (ti := d_to_t.get(b["trade_date"])) is not None:
                    o_q[ti, j], h_q[ti, j], l_q[ti, j], c_q[ti, j], o_raw[ti, j], c_raw[ti, j] = b["open"], b["high"], b["low"], b["close"], b.get("raw_open", b["raw_close"]), b["raw_close"]
                    q_sc[ti, j], q_off[ti, j] = float(b.get("qfq_scale", 1.0) or 1.0), float(b.get("qfq_offset", 0.0) or 0.0)
                    vol_m[ti, j], amt_m[ti, j], traded[ti, j] = b["vol"], b["amount"], ((b["vol"] > 0.0) or (b["amount"] > 0.0))

    for t in range(1, t_all):
        m = ~np.isfinite(c_q[t]) & np.isfinite(c_q[t - 1])
        o_q[t, m], h_q[t, m], l_q[t, m], c_q[t, m], o_raw[t, m], c_raw[t, m] = c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m], c_raw[t - 1, m], c_raw[t - 1, m]
        q_sc[t, m], q_off[t, m] = q_sc[t - 1, m], q_off[t - 1, m]

    tot_sh, flt_sh, listed_ok = np.zeros((t_all, n_len)), np.zeros((t_all, n_len)), np.ones((t_all, n_len), dtype=bool)
    for j, code in enumerate(codes):
        evs = ev_map.get(code) or [("19900101", 5e8, 5e8)]
        ed, fd8 = [e[0] for e in evs], first_dates.get(code, "19900101")
        cut = (datetime.strptime(fd8, "%Y%m%d") + timedelta(days=85)).strftime("%Y%m%d") if len(fd8) == 8 else "19900101"
        for t, d8 in enumerate(all_dates):
            ch = evs[max(0, bisect.bisect_right(ed, d8) - 1)]
            flt_sh[t, j], tot_sh[t, j], listed_ok[t, j] = ch[1], ch[2], (d8 >= cut)

    pit_mc = tot_sh * c_raw
    univ_all = traded & listed_ok & np.isfinite(pit_mc) & (pit_mc >= (MIN_MKTCAP_RMB if n_len >= 120 else 0.0)) & (c_raw > 1.0)
    log_cap = np.where(pit_mc > 1.0, np.log(np.maximum(pit_mc, 1.0)), np.nan)
    lim_v = np.array([0.198 if c[:2] in ("30", "68") else 0.098 for c in codes], dtype=np.float64)[None, :]
    ogap, ok_p = np.zeros((t_all, n_len)), (c_q[:-1] > 0) & (o_q[1:] > 0)
    ogap[1:][ok_p] = o_q[1:][ok_p] / c_q[:-1][ok_p] - 1.0
    can_buy, can_sell = traded & (ogap < lim_v), traded & (ogap > -lim_v)

    def _lag_ret(lag: int, skip: int = 0) -> np.ndarray:
        out = np.full((t_all, n_len), np.nan)
        if t_all > lag:
            end = t_all - skip if skip > 0 else t_all
            ok = (c_q[: t_all - lag] > 0) & (c_q[lag - skip : end] > 0)
            out[lag:][ok] = c_q[lag - skip : end][ok] / c_q[: t_all - lag][ok] - 1.0
        return out

    ret1, ret5, ret20_s5, ret60_s5 = _lag_ret(1), _lag_ret(5), _lag_ret(20, 5), _lag_ret(60, 5)
    mom_slope = np.vstack([np.full((min(10, t_all), n_len), np.nan), ret20_s5[10:] - ret20_s5[:-10]]) if t_all > 10 else np.full((t_all, n_len), np.nan)
    ma10, ma20, ma60 = _rolling_mean_2d(c_q, 10), _rolling_mean_2d(c_q, 20), _rolling_mean_2d(c_q, 60)
    dl_quad = np.where(c_q >= ma10, 1.0, -0.5) + np.where(ma10 >= ma60, 1.2, -1.2) + np.where((ma10 >= ma60) & (c_q < ma10) & (c_q >= ma60), 0.8, 0.0)
    touch, bounced = (ma10 >= ma60) & (l_q <= ma20 * 1.015) & (c_q >= ma20 * 0.985), np.zeros((t_all, n_len))
    if t_all > 5:
        bounced[5:] = np.where(touch[:-5] & np.isfinite(ret5[5:]), ret5[5:], 0.0)
    vol_ma20, turn = _rolling_mean_2d(np.where(traded, vol_m, np.nan), 20), np.where((flt_sh > 0) & traded, vol_m / np.maximum(flt_sh, 1.0), np.nan)
    t_mu, t_sd, r_mu10, v_mu10 = _rolling_mean_2d(turn, 20), _rolling_std_2d(turn, 20), _rolling_mean_2d(ret1, 10), _rolling_mean_2d(turn, 10)
    den_rv, prev_c = _rolling_std_2d(ret1, 10) * _rolling_std_2d(turn, 10), np.vstack([c_q[:1], c_q[:-1]])
    tr, vw_w = np.maximum(h_q - l_q, np.maximum(np.abs(h_q - prev_c), np.abs(l_q - prev_c))), min(180, max(20, t_all - 5))
    vw_px = _rolling_mean_2d(c_q * np.maximum(vol_m, 1.0), vw_w) / np.maximum(_rolling_mean_2d(np.maximum(vol_m, 1.0), vw_w), 1.0)
    b1_b = np.where(ma20 >= ma60, 0.5, -0.5) + np.where(vol_ma20 > 0, np.clip(1.0 - vol_m / np.maximum(vol_ma20, 1.0), -1.0, 1.0), 0.0) - np.abs(np.where(ma20 > 0, (c_q - ma20) / ma20, 0.0)) * 4.0
    for (sc, sd8), bonus in b1_hits.items():
        if sd8 in d_to_t and sc in c_to_j:
            b1_b[d_to_t[sd8], c_to_j[sc]] += bonus

    ind_codes, sec_pct, sec_vel5, sec_st, sec_cr, ml_all = _load_industry_and_sector_features(ctx, codes, all_dates)
    sp_res_all, sp_grd_all = _spatial.compute_causal_spatial_factor_matrices(o_q, h_q, l_q, c_q, vol_m, flt_sh, traded, _rolling_mean_2d)
    regs_all, sl = _build_emotion_v2_regimes(ctx, sent_rows, all_dates, c_q, traded, in_rep), slice(max(0, t_all - eval_days), t_all)
    s_ma60, s_ma10, s_vw, s_cq = np.maximum(ma60, 1e-8), np.maximum(ma10, 1e-8), np.maximum(vw_px, 1e-8), np.maximum(c_q, 1e-8)
    s_tsd, s_drv, s_vma, s_amt = np.maximum(t_sd, 1e-12), np.maximum(den_rv, 1e-12), np.maximum(vol_ma20, 1.0), np.maximum(amt_m * 1e-8, 1e-8)
    feats: Dict[str, np.ndarray] = {
        "dl_quadrant_score": dl_quad[sl], "dl_fast_slow_spread": np.where(ma60 > 0, (ma10 - ma60) / s_ma60, np.nan)[sl],
        "dl_pullback_elasticity": _rolling_mean_2d(bounced, min(60, max(10, t_all // 3)))[sl], "dl_dist_to_fast": np.where(ma10 > 0, -(c_q - ma10) / s_ma10, np.nan)[sl],
        "chip_waterline_bias": np.where(vw_px > 0, (c_q - vw_px) / s_vw, np.nan)[sl], "b1_trigger_strength": b1_b[sl],
        "sp_skel_chip_res": sp_res_all[sl], "sp_anti_chase_brk": sp_grd_all[sl],
        "rev_ret_5d": -ret5[sl], "rev_vol_shrink_5d": -_rolling_mean_2d(np.where((ret1 < 0) & (vol_ma20 > 0), vol_m / s_vma, 1.0), 5)[sl],
        "mom_ret_20_skip5": ret20_s5[sl], "mom_ret_60_skip5": ret60_s5[sl], "mom_slope_20d": mom_slope[sl],
        "pv_turnover_z20": np.where(t_sd > 1e-12, -(turn - t_mu) / s_tsd, np.nan)[sl],
        "pv_corr_10d": np.where(den_rv > 1e-12, _rolling_mean_2d((ret1 - r_mu10) * (turn - v_mu10), 10) / s_drv, 0.0)[sl],
        "pv_amihud_20d": _rolling_mean_2d(np.where((amt_m > 1e5) & np.isfinite(ret1), np.abs(ret1) / s_amt, np.nan), 20)[sl],
        "vol_atr_norm_14": -_rolling_mean_2d(np.where(c_q > 0, tr / s_cq, np.nan), 14)[sl],
        "vol_downside_20d": -np.sqrt(np.maximum(0.0, _rolling_mean_2d(np.where(np.isfinite(ret1), np.minimum(ret1, 0.0) ** 2, np.nan), 20)))[sl],
        "kline_lower_shadow_5d": _rolling_mean_2d(np.where(traded & (c_q > 0), (np.minimum(o_q, c_q) - l_q) / np.maximum(h_q - l_q, s_cq * 1e-4), np.nan), 5)[sl],
    }
    for fid, mat in (("sec_0amv_pct", sec_pct[sl]), ("sec_0amv_vel5", sec_vel5[sl]), ("sec_stealth_accum", sec_st[sl]), ("sec_crowding_60d", sec_cr[sl]), ("fund_roe_ttm", roe_all[sl]), ("fund_gm_yoy", gmy_all[sl])):
        if int(np.sum(np.isfinite(mat))) >= 30: feats[fid] = mat
    unavail, av_ids, mats = {}, [], []
    for sp in FACTOR_ZOO_CATALOG:
        if sp.factor_id in feats:
            av_ids.append(sp.factor_id); mats.append(np.asarray(feats[sp.factor_id], dtype=np.float32))
        else:
            unavail[sp.factor_id] = "待挂载离线特征包 twin_mae_ref.npz（V2 Colab 同步）" if sp.family == "twin_mae" else ("待挂载五分钟微观压缩包 panel_5m_compact.npz" if sp.family == "intraday_5m" else ("当前窗口缺少同花顺 L2/L3 板块映射或 0AMV 样本" if sp.family.startswith("sector") else "本地 track_pool.db 暂缺对应 PIT 财报明细列，已按零造假原则降级"))

    tensor = np.stack(mats, axis=2) if mats else np.zeros((len(all_dates[sl]), n_len, 0), dtype=np.float32)
    keep_c = np.any(univ_all[sl], axis=0)
    if int(np.sum(keep_c)) >= 20 and not np.all(keep_c):
        codes = [c for c, k in zip(codes, keep_c) if k]
        o_ev, ro_ev, rc_ev, qs_ev, qo_ev, tm_ev, u_ev, m_ev = o_q[sl][:, keep_c], o_raw[sl][:, keep_c], c_raw[sl][:, keep_c], q_sc[sl][:, keep_c], q_off[sl][:, keep_c], t_mu[sl][:, keep_c], univ_all[sl][:, keep_c], ml_all[sl][:, keep_c]
        cb_ev, cs_ev, lc_ev, ind_codes, tensor = can_buy[sl][:, keep_c], can_sell[sl][:, keep_c], log_cap[sl][:, keep_c], ind_codes[keep_c], tensor[:, keep_c, :]
    else:
        o_ev, ro_ev, rc_ev, qs_ev, qo_ev, tm_ev, u_ev, m_ev, cb_ev, cs_ev, lc_ev = o_q[sl], o_raw[sl], c_raw[sl], q_sc[sl], q_off[sl], t_mu[sl], univ_all[sl], ml_all[sl], can_buy[sl], can_sell[sl], log_cap[sl]
    cube = {"cache_scope": scope, "cutoff_d8": eff_d8, "cutoff_iso": d8_to_iso(eff_d8), "is_replay": in_rep, "dates": all_dates[sl], "codes": codes, "regimes": regs_all[sl], "open_prices": o_ev, "raw_open": ro_ev, "raw_close": rc_ev, "qfq_scale": qs_ev, "qfq_offset": qo_ev, "turn_20d": tm_ev, "universe_mask": u_ev, "mainline_mask": m_ev, "can_buy_open": cb_ev, "can_sell_open": cs_ev, "log_mktcap": lc_ev, "industry_codes": ind_codes, "tensor": tensor, "factor_idx": {f: i for i, f in enumerate(av_ids)}, "unavailable": unavail}
    if not in_rep:
        with contextlib.suppress(Exception):
            cache_dir.mkdir(parents=True, exist_ok=True)
            np.savez(npz_path, schema_ver=np.array([CUBE_SCHEMA_VER], dtype="U16"), cutoff_d8=np.array([eff_d8], dtype="U8"), eval_days=np.array([int(eval_days)], dtype=np.int32), dates=np.array(cube["dates"], dtype="U8"), codes=np.array(codes, dtype="U12"), regimes=np.array(cube["regimes"], dtype="U24"), open_prices=np.asarray(cube["open_prices"], dtype=np.float32), raw_open=np.asarray(ro_ev, dtype=np.float32), raw_close=np.asarray(rc_ev, dtype=np.float32), qfq_scale=np.asarray(qs_ev, dtype=np.float64), qfq_offset=np.asarray(qo_ev, dtype=np.float64), turn_20d=np.asarray(tm_ev, dtype=np.float32), universe_mask=cube["universe_mask"], mainline_mask=cube["mainline_mask"], can_buy_open=cube["can_buy_open"], can_sell_open=cube["can_sell_open"], log_mktcap=np.asarray(cube["log_mktcap"], dtype=np.float32), industry_codes=ind_codes, tensor=tensor, available_ids=np.array(av_ids, dtype="U32"), unavailable_reasons=np.array([f"{k}|{v}" for k, v in unavail.items()], dtype="U128"))
    _MEM_CUBE_CACHE.set(mem_key, cube)
    return cube


def get_clean_factor_matrix(cube: Dict[str, Any], factor_id: str, neutralize_mode: str, mainline_only: bool = False, *, custom_univ: Optional[np.ndarray] = None, cache_tag: str = "") -> np.ndarray:
    eff_univ = custom_univ if custom_univ is not None else ((cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"])
    min_stks = 15 if (custom_univ is not None or mainline_only or len(cube["codes"]) < 60) else 30
    ckey = (cube.get("cache_scope"), cube["cutoff_d8"], bool(cube.get("is_replay")), len(cube["dates"]), len(cube["codes"]), factor_id, neutralize_mode, bool(mainline_only), cache_tag) if (custom_univ is None or cache_tag) else None
    if ckey is not None and (hit := _CLEAN_FAC_CACHE.get(ckey, ttl=3600.0)) is not None: return hit
    clean = _math.preprocess_cross_section(cube["tensor"][:, :, cube["factor_idx"][factor_id]].astype(np.float64), eff_univ, neutralize_mode, cube["log_mktcap"], cube["industry_codes"], min_stocks=min_stks)
    if ckey is not None: _CLEAN_FAC_CACHE.set(ckey, clean)
    return clean


def compute_forward_open_returns(open_prices: np.ndarray, horizon_days: int) -> np.ndarray:
    t_len, n_len = open_prices.shape
    fwd, h = np.full((t_len, n_len), np.nan, dtype=np.float64), max(1, int(horizon_days))
    if t_len > h + 1:
        p_in, p_out = open_prices[1 : t_len - h], open_prices[1 + h : t_len]
        ok, sub = (p_in > 0) & (p_out > 0) & np.isfinite(p_in) & np.isfinite(p_out), np.full_like(p_in, np.nan, dtype=np.float64)
        sub[ok] = p_out[ok] / p_in[ok] - 1.0
        fwd[: t_len - h - 1] = sub
    return fwd

# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.6 — Strategy Regime & Peer Benchmark Arena (`strategy_arena.py`, <= 600 lines).

Evaluates user-built factor strategies, built-in playbooks, or pasted `(date, code)` historical signals
across AMV 3-state (`多 / 震 / 空`) & Thermometer/Panic slices against authentic causal peer playbooks
(`B2放量突破`, `单针急洗`, `砖形图转强`, `B1缩量低吸`, `关键K缩量防守`) under identical PIT universe,
T+1 limit-up block, limit-down exit delay, and 18bps round-trip friction.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.arena_qfq import load_qfq_bars_from_track_pool, norm_d8
from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")

PEER_SCHEMA_VER = "peer_v16_1"
_PEER_MEM_CACHE = TTLCache(max_size=4)
_CODE6_RE = re.compile(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)", re.IGNORECASE)
_DATE_RE = re.compile(r"(20\d{2}[-/]?\d{2}[-/]?\d{2})")

PEER_SPECS: Tuple[Dict[str, str], ...] = (
    {"id": "peer_b2", "name": "B2 放量突破", "niche": "offensive", "home_zone": "多", "desc": "均线多头+放量阳线突破，顺风增量资金标杆"},
    {"id": "peer_needle", "name": "单针急洗", "niche": "offensive", "home_zone": "多", "desc": "长周期强势+短周期急杀洗盘，强势股分歧标杆"},
    {"id": "peer_brick", "name": "砖形图转强", "niche": "balanced", "home_zone": "震", "desc": "多头趋势下绿砖缩量转红砖反包，震荡底仓标杆"},
    {"id": "peer_b1", "name": "B1 缩量低吸", "niche": "balanced", "home_zone": "震", "desc": "双线多头+缩量回踩支撑且J值低位，回踩低吸标杆"},
    {"id": "peer_defense", "name": "关键K缩量防守", "niche": "defensive", "home_zone": "空", "desc": "低波动+极致缩量下影承接，逆风空头抗跌标杆"},
)
PEER_IDS = tuple(p["id"] for p in PEER_SPECS)


def apply_factor_roles(
    clean_factors: Dict[str, np.ndarray],
    eff_univ: np.ndarray,
    factor_roles: Optional[Dict[str, str]] = None,
    *,
    combine_mode: str = "equal",
    fwd_returns_for_icir: Optional[np.ndarray] = None,
    horizon_days: int = 5,
    custom_weights: Optional[Dict[str, float]] = None,
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Combine factors supporting `score` (rank/Z average), `filter` (top 35% gate), and `veto` (drop worst 20%)."""
    roles = {k: v for k, v in (factor_roles or {}).items() if k in clean_factors and v in ("filter", "veto")}
    if not roles:
        return _math.combine_factors(
            clean_factors, eff_univ, mode=combine_mode,
            fwd_returns_for_icir=fwd_returns_for_icir, horizon_days=horizon_days, custom_weights=custom_weights,
        )
    score_mats = {k: m for k, m in clean_factors.items() if k not in roles}
    if score_mats:
        base_sig, sc_w = _math.combine_factors(
            score_mats, eff_univ, mode=combine_mode,
            fwd_returns_for_icir=fwd_returns_for_icir, horizon_days=horizon_days,
            custom_weights={k: v for k, v in (custom_weights or {}).items() if k in score_mats} or None,
        )
        weights = {k: float(sc_w.get(k, 0.0)) for k in clean_factors}
    else:
        base_sig, weights = _math.combine_factors(clean_factors, eff_univ, mode="equal")
    gated = np.where(np.isfinite(base_sig), np.clip(base_sig, -5.0, 5.0), np.nan)
    for fid, rk in roles.items():
        mat, q_cut, pen = clean_factors[fid], (65.0 if rk == "filter" else 20.0), (12.0 if rk == "filter" else 25.0)
        for t in range(eff_univ.shape[0]):
            valid = eff_univ[t] & np.isfinite(mat[t]) & np.isfinite(gated[t])
            if int(np.sum(valid)) >= 10:
                fail = valid & (mat[t] < float(np.percentile(mat[t, valid], q_cut)))
                if np.any(fail):
                    gated[t, fail] = gated[t, fail] - pen + 0.01 * np.clip(mat[t, fail], -3.0, 3.0)
    return gated, weights


def _sma_cn_2d(mat: np.ndarray, n: int, m: int = 1) -> np.ndarray:
    """Vectorized Tonghuashun `SMA(X, N, M)` across columns."""
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    alpha = float(m) / float(n)
    cur = np.full(n_len, np.nan, dtype=np.float64)
    for t in range(t_len):
        row = mat[t]
        fin = np.isfinite(row)
        init = fin & ~np.isfinite(cur)
        upd = fin & np.isfinite(cur)
        cur[init] = row[init]
        cur[upd] = alpha * row[upd] + (1.0 - alpha) * cur[upd]
        out[t] = cur
    return out


def _ema_2d(mat: np.ndarray, span: int) -> np.ndarray:
    return _sma_cn_2d(mat, span + 1, 2)


def _roll_extrema_2d(mat: np.ndarray, win: int, is_max: bool) -> np.ndarray:
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    fn = np.nanmax if is_max else np.nanmin
    for t in range(t_len):
        seg = mat[max(0, t - win + 1) : t + 1]
        has_v = np.any(np.isfinite(seg), axis=0)
        if np.any(has_v):
            out[t, has_v] = fn(seg[:, has_v], axis=0)
    return out


def get_or_build_peer_signals(ctx: Any, cube: Dict[str, Any]) -> Dict[str, np.ndarray]:
    """Return cached `[T, N]` causal boolean masks for the 5 peer playbooks aligned to `cube['dates']`."""
    eff_d8, in_rep = str(cube["cutoff_d8"]), bool(cube["is_replay"])
    dates_ev, codes = list(cube["dates"]), list(cube["codes"])
    t_ev, n_len = len(dates_ev), len(codes)
    mkey = (str(ctx.data_dir), PEER_SCHEMA_VER, cube.get("cache_scope"), eff_d8, t_ev, n_len)
    if (hit := _PEER_MEM_CACHE.get(mkey, ttl=300.0)) is not None:
        return hit

    npz_fp = Path(ctx.data_dir) / "cache" / f"peer_arena_{eff_d8}_{t_ev}_{n_len}.npz"
    if not in_rep and npz_fp.is_file():
        with contextlib.suppress(Exception), np.load(npz_fp, allow_pickle=False) as z:
            if str(z["schema_ver"][0]) == PEER_SCHEMA_VER and list(z["codes"].tolist()) == codes:
                loaded = {pid: np.unpackbits(z[pid], axis=1)[:, :n_len].astype(bool) for pid in PEER_IDS}
                _PEER_MEM_CACHE.set(mkey, loaded)
                return loaded

    warm_d8 = (datetime.strptime(dates_ev[0], "%Y%m%d") - timedelta(days=190)).strftime("%Y%m%d")
    conn = ctx.db_read("track_pool.db")
    sig_hits: Dict[str, List[Tuple[str, str]]] = {pid: [] for pid in PEER_IDS}
    try:
        cal = conn.execute(
            "SELECT DISTINCT trade_date FROM kline WHERE ts_code IN ('000001.SH','000001.SZ','600519.SH') AND trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC",
            (warm_d8, eff_d8),
        ).fetchall()
        if not cal:
            cal = conn.execute("SELECT DISTINCT trade_date FROM kline WHERE trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC", (warm_d8, eff_d8)).fetchall()
        warm_dates = [norm_d8(r[0]) for r in cal if norm_d8(r[0]) and norm_d8(r[0]) < dates_ev[0]][-120:]
        all_dates = [*warm_dates, *dates_ev]
        tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
        if "signal" in tbls:
            for sc, sd, st in conn.execute("SELECT ts_code, trade_date, signal_type FROM signal WHERE trade_date >= ? AND trade_date <= ?", (dates_ev[0], eff_d8)):
                st_u, c_u, d_u = str(st or "").upper(), str(sc or "").upper(), norm_d8(sd)
                if "B2" in st_u:
                    sig_hits["peer_b2"].append((d_u, c_u))
                elif "B1" in st_u:
                    sig_hits["peer_b1"].append((d_u, c_u))
                elif "砖" in st_u:
                    sig_hits["peer_brick"].append((d_u, c_u))
                elif "针" in st_u:
                    sig_hits["peer_needle"].append((d_u, c_u))
    finally:
        conn.close()

    with contextlib.suppress(Exception):
        bs = ctx.db_read("buy_signal.db")
        try:
            for stk, dd, dsigs in bs.execute("SELECT stock, daily_date, daily_sigs FROM stock_signal WHERE daily_date IS NOT NULL AND daily_sigs IS NOT NULL"):
                d_u = norm_d8(dd)
                if dates_ev[0] <= d_u <= eff_d8:
                    c_u, sg_u = str(stk or "").upper(), str(dsigs or "").upper()
                    if "B2" in sg_u:
                        sig_hits["peer_b2"].append((d_u, c_u))
                    if "B1" in sg_u:
                        sig_hits["peer_b1"].append((d_u, c_u))
                    if "ZHU" in sg_u or "砖" in sg_u:
                        sig_hits["peer_brick"].append((d_u, c_u))
                    if "GOLD" in sg_u or "WHITE" in sg_u or "针" in sg_u:
                        sig_hits["peer_needle"].append((d_u, c_u))
        finally:
            bs.close()

    t_all = len(all_dates)
    d_to_i, c_to_j = {d: i for i, d in enumerate(all_dates)}, {c: j for j, c in enumerate(codes)}
    o_q, h_q, l_q, c_q = [np.full((t_all, n_len), np.nan, dtype=np.float64) for _ in range(4)]
    v_m = np.zeros((t_all, n_len), dtype=np.float64)
    for b0 in range(0, n_len, 800):
        batch = codes[b0 : b0 + 800]
        bmap = load_qfq_bars_from_track_pool(ctx, batch, min_date=all_dates[0], max_date=eff_d8, anchor_date=eff_d8)
        for off, code in enumerate(batch):
            j = b0 + off
            for b in bmap.get(code, ()):
                if (ti := d_to_i.get(b["trade_date"])) is not None:
                    o_q[ti, j], h_q[ti, j], l_q[ti, j], c_q[ti, j], v_m[ti, j] = b["open"], b["high"], b["low"], b["close"], b["vol"]
    for t in range(1, t_all):
        m = ~np.isfinite(c_q[t]) & np.isfinite(c_q[t - 1])
        o_q[t, m], h_q[t, m], l_q[t, m], c_q[t, m] = c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m], c_q[t - 1, m]

    prev_c = np.vstack([c_q[:1], c_q[:-1]])
    prev_v = np.vstack([v_m[:1], v_m[:-1]])
    pct = np.where(prev_c > 0, (c_q / np.maximum(prev_c, 1e-8) - 1.0) * 100.0, 0.0)
    prev_pct = np.vstack([pct[:1], pct[:-1]])

    st_t1 = _ema_2d(_ema_2d(c_q, 10), 10)
    ma14, ma28, ma57 = _store._rolling_mean_2d(c_q, 14), _store._rolling_mean_2d(c_q, 28), _store._rolling_mean_2d(c_q, 57)
    ma114 = _store._rolling_mean_2d(c_q, 114) if t_all >= 114 else _store._rolling_mean_2d(c_q, min(60, max(20, t_all // 2)))
    lt_t1 = np.where(np.isfinite(ma114), (ma14 + ma28 + ma57 + ma114) / 4.0, ma57)

    ll9, hh9 = _roll_extrema_2d(l_q, 9, False), _roll_extrema_2d(h_q, 9, True)
    rsv9 = np.where(np.isfinite(hh9), (c_q - ll9) / np.maximum(hh9 - ll9 + 0.001, 1e-6) * 100.0, 50.0)
    k_kdj = _sma_cn_2d(rsv9, 3, 1)
    d_kdj = _sma_cn_2d(k_kdj, 3, 1)
    j_kdj = 3.0 * k_kdj - 2.0 * d_kdj
    prev_j = np.vstack([j_kdj[:1], j_kdj[:-1]])

    cdiff = c_q - prev_c
    rsi6 = _sma_cn_2d(np.maximum(cdiff, 0.0), 6, 1) / np.maximum(_sma_cn_2d(np.abs(cdiff), 6, 1), 1e-8) * 100.0
    prev_rsi6 = np.vstack([rsi6[:1], rsi6[:-1]])

    vm3 = _store._rolling_mean_2d(np.where(v_m > 0, v_m, np.nan), 3)
    vm10 = _store._rolling_mean_2d(np.where(v_m > 0, v_m, np.nan), 10)
    vm20 = _store._rolling_mean_2d(np.where(v_m > 0, v_m, np.nan), 20)

    # 1. peer_b2 (B2 breakout)
    trend_bull = (st_t1 > lt_t1) & (c_q > lt_t1)
    k_shape = (h_q - np.maximum(c_q, o_q)) <= np.maximum(0.0, c_q - np.minimum(o_q, prev_c))
    m_b2 = trend_bull & (pct >= 3.5) & (v_m > prev_v) & k_shape & (prev_pct < 3.7) & (prev_j < 42.0) & (j_kdj > prev_j)

    # 2. peer_needle (Single needle washout)
    ll3, hhc3 = _roll_extrema_2d(l_q, 3, False), _roll_extrema_2d(c_q, 3, True)
    ll21, hhc21 = _roll_extrema_2d(l_q, 21, False), _roll_extrema_2d(c_q, 21, True)
    short3 = (c_q - ll3) / np.maximum(hhc3 - ll3, 1e-6) * 100.0
    long21 = (c_q - ll21) / np.maximum(hhc21 - ll21, 1e-6) * 100.0
    m_needle = ((long21 >= 78.0) & (short3 <= 32.0)) | ((long21 - short3 > 56.0) & (long21 > 70.0))

    # 3. peer_brick (Brick chart green-to-red reversal in uptrend)
    ll4, hh4 = _roll_extrema_2d(l_q, 4, False), _roll_extrema_2d(h_q, 4, True)
    hl4 = np.maximum(hh4 - ll4 + 0.001, 1e-6)
    var2a = _sma_cn_2d((hh4 - c_q) / hl4 * 100.0 - 90.0, 4, 1)
    var5a = _sma_cn_2d(_sma_cn_2d((c_q - ll4) / hl4 * 100.0, 6, 1), 6, 1)
    brick = np.maximum(0.0, (var5a - var2a) - 4.0)
    b_1 = np.vstack([brick[:1], brick[:-1]])
    b_2 = np.vstack([b_1[:1], b_1[:-1]])
    y_green = (b_1 < b_2) | ((b_1 == 0.0) & (b_2 > 0.0))
    m_brick = (st_t1 > lt_t1) & (c_q >= st_t1 * 0.99) & y_green & (brick > b_1) & ((brick - b_1) >= (b_2 - b_1) * 0.66)

    # 4. peer_b1 (B1 volume-shrunk pullback in uptrend)
    body_abs = np.abs(o_q - c_q) / np.maximum(prev_c, 1e-8) * 100.0
    m_b1 = (st_t1 > lt_t1) & (c_q >= lt_t1 * 0.95) & (vm3 < vm10) & (j_kdj < 18.0) & (pct > -3.2) & (pct <= 4.0) & (((rsi6 > prev_rsi6) & (c_q > o_q)) | (body_abs < 3.5))

    # 5. peer_defense (Defensive shrunk-volume lower-shadow hold)
    ll20, hh20 = _roll_extrema_2d(l_q, 20, False), _roll_extrema_2d(h_q, 20, True)
    lw_sh = (np.minimum(o_q, c_q) - l_q) / np.maximum(h_q - l_q, np.maximum(c_q * 1e-3, 1e-6))
    m_def = (v_m > 0) & (v_m <= vm20 * 0.78) & (lw_sh >= 0.34) & (c_q >= ll20 * 1.005) & (c_q <= hh20 * 0.93) & (pct >= -3.5) & (pct <= 2.6)

    sl_ev = slice(t_all - t_ev, t_all)
    um_ev = cube["universe_mask"]
    peers_out: Dict[str, np.ndarray] = {
        "peer_b2": m_b2[sl_ev] & um_ev,
        "peer_needle": m_needle[sl_ev] & um_ev,
        "peer_brick": m_brick[sl_ev] & um_ev,
        "peer_b1": m_b1[sl_ev] & um_ev,
        "peer_defense": m_def[sl_ev] & um_ev,
    }
    d_ev_map = {d: i for i, d in enumerate(dates_ev)}
    for pid, pairs in sig_hits.items():
        for d_u, c_u in pairs:
            ti, ji = d_ev_map.get(d_u), c_to_j.get(c_u)
            if ti is not None and ji is not None and um_ev[ti, ji]:
                peers_out[pid][ti, ji] = True

    if not in_rep:
        with contextlib.suppress(Exception):
            npz_fp.parent.mkdir(parents=True, exist_ok=True)
            packed = {pid: np.packbits(peers_out[pid].astype(np.uint8), axis=1) for pid in PEER_IDS}
            np.savez_compressed(npz_fp, schema_ver=np.array([PEER_SCHEMA_VER], dtype="U16"), codes=np.array(codes, dtype="U12"), **packed)
    _PEER_MEM_CACHE.set(mkey, peers_out)
    return peers_out


def _build_next_sellable_idx(can_sell_open: np.ndarray) -> np.ndarray:
    """Backward `O(T)` scan returning earliest `u' >= u` with `can_sell_open[u', j] == True`."""
    t_len, n_len = can_sell_open.shape
    nxt = np.empty((t_len, n_len), dtype=np.int32)
    cur = np.full(n_len, t_len - 1, dtype=np.int32)
    for u in range(t_len - 1, -1, -1):
        ok = can_sell_open[u]
        cur = np.where(ok, u, cur)
        nxt[u] = cur
    return nxt


def evaluate_signal_mask_on_regime(
    sig_mask: np.ndarray, day_mask: np.ndarray, cube: Dict[str, Any], horizon_days: int,
    *, mainline_only: bool = False, next_sell: Optional[np.ndarray] = None, custom_univ: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Fair T+1 open execution with limit-up block, limit-down exit delay, 18bps cost, and unfiltered benchmark."""
    op = cube["open_prices"]
    eff_univ = custom_univ if custom_univ is not None else ((cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"])
    cb, cs = cube["can_buy_open"], cube["can_sell_open"]
    t_len, _ = op.shape
    h = max(1, int(horizon_days))
    nxt_s = next_sell if next_sell is not None else _build_next_sellable_idx(cs)
    cost_rt = 0.0018
    valid_t_end = max(0, t_len - h - 1)

    env_days = int(np.sum(day_mask[:valid_t_end]))
    active_days, hit_count, blocked_cnt = 0, 0, 0
    day_excess_list: List[float] = []
    day_net_list: List[float] = []
    win_hits, crash_hits = 0, 0

    for t in range(valid_t_end):
        if not day_mask[t]:
            continue
        u_in, u_nom = t + 1, t + 1 + h
        # Unfiltered signal-day benchmark (`bench_pool_t` without T+1 limit-up filter!)
        b_pool = eff_univ[t] & (op[u_in] > 0) & (op[u_nom] > 0) & np.isfinite(op[u_in]) & np.isfinite(op[u_nom])
        if not np.any(b_pool):
            continue
        bm_ret = float(np.mean(op[u_nom, b_pool] / op[u_in, b_pool] - 1.0))

        raw_cand = sig_mask[t] & eff_univ[t]
        if not np.any(raw_cand):
            continue
        blocked_cnt += int(np.sum(raw_cand & ~cb[u_in]))
        buy_ok = raw_cand & cb[u_in] & (op[u_in] > 0) & np.isfinite(op[u_in])
        js = np.flatnonzero(buy_ok)
        if len(js) == 0:
            continue
        u_acts = nxt_s[u_nom, js]
        p_in, p_out = op[u_in, js], op[u_acts, js]
        ok_px = (p_out > 0) & np.isfinite(p_out)
        if not np.any(ok_px):
            continue
        net_rets = (p_out[ok_px] / p_in[ok_px] - 1.0) - cost_rt
        ex_rets = net_rets - bm_ret
        active_days += 1
        hit_count += int(len(net_rets))
        win_hits += int(np.sum(ex_rets > 0.0))
        crash_hits += int(np.sum(net_rets <= -0.07))
        day_net_list.append(float(np.mean(net_rets)))
        day_excess_list.append(float(np.mean(ex_rets)))

    if active_days == 0 or hit_count == 0:
        return {"env_days": env_days, "active_days": 0, "hit_count": 0, "mean_excess_pct": 0.0, "ann_excess_pct": 0.0, "mean_net_pct": 0.0, "win_rate_pct": 0.0, "crash_rate_pct": 0.0, "max_dd_pct": 0.0, "blocked_buy_pct": 0.0}
    ex_arr = np.asarray(day_excess_list, dtype=np.float64)
    daily_eq = np.clip(ex_arr / float(h), -0.25, 0.25)
    ann_ex = float((1.0 + float(np.mean(daily_eq))) ** 242.0 - 1.0)
    nav = np.cumprod(1.0 + daily_eq)
    peaks = np.maximum.accumulate(np.insert(nav, 0, 1.0))[1:]
    max_dd = float(np.min(nav / peaks - 1.0)) if len(nav) else 0.0
    return {
        "env_days": env_days, "active_days": active_days, "hit_count": hit_count,
        "mean_excess_pct": round(float(np.mean(ex_arr)) * 100.0, 2), "ann_excess_pct": round(ann_ex * 100.0, 1),
        "mean_net_pct": round(float(np.mean(day_net_list)) * 100.0, 2),
        "win_rate_pct": round((win_hits / float(hit_count)) * 100.0, 1),
        "crash_rate_pct": round((crash_hits / float(hit_count)) * 100.0, 1),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "blocked_buy_pct": round((blocked_cnt / float(max(1, hit_count + blocked_cnt))) * 100.0, 2),
    }


def _parse_custom_signals(raw_text: str, codes: List[str], dates_d8: List[str]) -> Tuple[np.ndarray, set[str], List[str]]:
    t_len, n_len = len(dates_d8), len(codes)
    mask = np.zeros((t_len, n_len), dtype=bool)
    d_map = {d: i for i, d in enumerate(dates_d8)}
    c6_map = {c[:6]: j for j, c in enumerate(codes)}
    matched_dates: set[str] = set()
    matched_c6: List[str] = []
    for line in str(raw_text or "").splitlines():
        c_hits = _CODE6_RE.findall(line)
        if not c_hits:
            continue
        d_m = _DATE_RE.search(line)
        d8 = norm_d8(d_m.group(1)) if d_m else ""
        for c6 in c_hits:
            j = c6_map.get(c6[:6])
            if j is None:
                continue
            if c6[:6] not in matched_c6:
                matched_c6.append(c6[:6])
            if d8 in d_map:
                mask[d_map[d8], j] = True
                matched_dates.add(d8)
    return mask, matched_dates, matched_c6


def _diagnose_today_snapshot(ctx: Any, cube: Dict[str, Any], tape: Dict[str, Any], c6_list: List[str], date_cnt: int = 0) -> Dict[str, Any]:
    """Honest non-lookahead factor profile diagnosis when user pastes undated current stock picks."""
    codes = cube["codes"]
    c6_to_j = {c[:6]: j for j, c in enumerate(codes)}
    js = [c6_to_j[c6] for c6 in c6_list if c6 in c6_to_j]
    stock_names: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        if isinstance(nm := ctx.json_read("stock_names"), dict):
            stock_names = {str(k)[:6]: str(v) for k, v in nm.items() if not _CODE6_RE.search(str(v))}
    names_sample = [stock_names[c6] for c6 in c6_list[:6] if c6 in stock_names]

    def _avg_pct(fid: str) -> float:
        if fid not in cube["factor_idx"] or not js:
            return 50.0
        row = cube["tensor"][-1, :, cube["factor_idx"][fid]].astype(np.float64)
        um = cube["universe_mask"][-1] & np.isfinite(row)
        if int(np.sum(um)) < 10:
            return 50.0
        pool_v = row[um]
        vals = [float(np.mean(pool_v <= row[j]) * 100.0) for j in js if np.isfinite(row[j])]
        return round(float(np.mean(vals)), 1) if vals else 50.0

    p_trend = _avg_pct("dl_fast_slow_spread")
    p_lowvol = _avg_pct("vol_atr_norm_14")
    p_sec = _avg_pct("sec_0amv_pct")
    p_safe_turn = _avg_pct("pv_turnover_z20")
    cur = tape["current_summary"]
    amv_st = cur["amv_state"]
    is_aggressive = (p_trend >= 62.0) or (p_lowvol <= 40.0) or (p_safe_turn <= 38.0)

    date_reason = "未提供历史选股日期" if date_cnt == 0 else f"仅识别到 {date_cnt} 个历史选股日（不足 5 个交易日最低统计门槛）"
    if is_aggressive and amv_st == "空":
        verdict = "🔴 体质与当前大盘相冲：高弹性进攻池遇上 AMV 空头区"
        advice = f"这批股票（共匹配 {len(js)} 只{('，含 ' + '、'.join(names_sample[:3])) if names_sample else ''}）整体偏高波动/追涨进攻体质（低波稳健分位仅 {p_lowvol}%），但当前大盘处于【AMV 空头区】（综合温度 {cur['thermo_score']}°），硬上极易遭遇高位补跌闷棍！（注：{date_reason}，按防后视镜铁律仅做截止日截面诊断。）"
    elif not is_aggressive and amv_st == "空":
        verdict = "🟢 防守抗跌体质：契合当前 AMV 空头防守环境"
        advice = f"这批股票（共匹配 {len(js)} 只）低波稳健分位达 {p_lowvol}%、不扎堆爆炒换手（{p_safe_turn}%），属于抗跌防守型底仓体质，贴合当前【AMV 空头区】轻仓避险纪律。（注：{date_reason}，仅做截止日截面诊断。）"
    else:
        verdict = f"🟢 顺风匹配：当前大盘处于 AMV【{amv_st}】区（综合温度 {cur['thermo_score']}°）"
        advice = f"已对这 {len(js)} 只股票做截止日横截面体质扫描（趋势强度分位 {p_trend}% · 主线板块分位 {p_sec}% · 低波抗跌分位 {p_lowvol}%）。注：{date_reason}，按防后视镜铁律严禁倒推历史胜率；如需和同行战法做历史环境 PK，请粘贴 ≥5 个交易日的「日期 股票代码」记录。"
    return {
        "ok": True, "arena_kind": "SNAPSHOT_DIAGNOSIS", "asof": cube["cutoff_iso"], "matched_stocks": len(js),
        "verdict_title": verdict, "advice": advice, "current_market": cur,
        "profile_percentiles": {"趋势进攻度": p_trend, "主线板块度": p_sec, "低波稳健度": p_lowvol, "换手冷静度": p_safe_turn},
    }


def run_strategy_arena(
    ctx: Any, *, strategy_source: str, factors: Sequence[str], factor_roles: Optional[Dict[str, str]],
    builtin_peer_id: str, custom_signals_text: str, peer_benchmark_id: str, horizon_days: int,
    mainline_only: bool, style_slice: str = "all", style_norm: str = "size_neutral", asof: str = "",
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    cube, fmap = _store.get_or_build_cube(ctx, asof=asof), _reg.get_factor_map()
    tape, peers = _gates.get_or_build_market_tape(ctx, cube), get_or_build_peer_signals(ctx, cube)
    style_data = _styles.get_or_build_style_pools(ctx, cube)
    eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=mainline_only, style_slice=style_slice, style_norm=style_norm)
    all_univ = (cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"]
    is_sliced, ctag = (s_slice != "all"), f"{s_slice}:{s_norm}"
    t_len, n_codes = eff_univ.shape

    if strategy_source == "custom_signals":
        my_mask, matched_dates, matched_c6 = _parse_custom_signals(custom_signals_text, cube["codes"], cube["dates"])
        if not matched_c6:
            raise ValueError("未在输入中识别到当前股票池（PIT市值≥40亿非ST）内的有效股票，请粘贴「YYYY-MM-DD 股票代码」格式记录")
        if len(matched_dates) < 5:
            return _diagnose_today_snapshot(ctx, cube, tape, matched_c6, date_cnt=len(matched_dates))
        full_mask, strat_label = my_mask, f"外部导入选股单（{len(matched_dates)}个交易日）"
    elif strategy_source == "builtin_peer":
        pid = builtin_peer_id if builtin_peer_id in peers else "peer_b2"
        my_mask = peers[pid].copy()
        full_mask, strat_label = my_mask, f"面板内置 · {next(p['name'] for p in PEER_SPECS if p['id'] == pid)}"
    else:
        f_list = [f for f in dict.fromkeys(factors or ()) if f in fmap]
        if not f_list:
            raise ValueError("请先在合成篮里挑选至少 1 项选股条件，或切换为测试面板内置战法")
        clean_f, all_cf = {}, {}
        for fid in f_list:
            if fid not in cube["factor_idx"]:
                raise ValueError(f"条件【{fmap[fid].cn_name}】尚未挂载数据，请先点亮解锁或移除")
            bcf = _store.get_clean_factor_matrix(cube, fid, fmap[fid].default_neutralize, mainline_only=mainline_only)
            all_cf[fid] = bcf
            clean_f[fid] = _store.get_clean_factor_matrix(cube, fid, fmap[fid].default_neutralize, mainline_only=mainline_only, custom_univ=eff_univ, cache_tag=ctag) if is_sliced else bcf

        def _top_mask(cf_map: Dict[str, np.ndarray], u_mat: np.ndarray) -> np.ndarray:
            csig, _ = apply_factor_roles(cf_map, u_mat, factor_roles)
            msk, m_pass = np.zeros_like(u_mat, dtype=bool), (3 if n_codes < 100 else 6)
            for ti in range(t_len):
                v = u_mat[ti] & np.isfinite(csig[ti]) & (csig[ti] > -6.0)
                if (cnt := int(np.sum(v))) >= m_pass:
                    k_top = min(cnt, max(3 if n_codes < 100 else 5, min(25, max(1, cnt // 10))))
                    iv = np.flatnonzero(v)
                    msk[ti, iv[np.argpartition(csig[ti, iv], -k_top)[-k_top:]]] = True
            return msk

        my_mask = _top_mask(clean_f, eff_univ)
        full_mask = _top_mask(all_cf, all_univ) if is_sliced else my_mask
        strat_label = f"我的自建合成策略（{len(f_list)}项条件）"

    if is_sliced:
        strat_label = f"{strat_label} · {_styles.STYLE_POOL_LABELS[s_slice]}"
    nxt_s = _build_next_sellable_idx(cube["can_sell_open"])
    focus_peer_id = peer_benchmark_id if peer_benchmark_id in peers else "peer_b2"
    focus_peer_name = next(p["name"] for p in PEER_SPECS if p["id"] == focus_peer_id)
    st3, gm = np.asarray(tape["amv_state3"], dtype="U4"), tape["gate_masks"]
    zone_defs = [
        ("amv_bull", "AMV 多头区（增量进攻场）", st3 == "多", "peer_b2", "gate_amv_bull"),
        ("amv_chop", "AMV 震荡区（存量轮动场）", st3 == "震", "peer_brick", "gate_amv_non_bear"),
        ("amv_bear", "AMV 空头区（抽血防守场）", st3 == "空", "peer_defense", ""),
    ]
    zone_rows: List[Dict[str, Any]] = []
    for zid, ztitle, zmask, role_pid, map_gate in zone_defs:
        my_ev = evaluate_signal_mask_on_regime(my_mask, zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        role_name = next(p["name"] for p in PEER_SPECS if p["id"] == role_pid)
        role_ev = evaluate_signal_mask_on_regime(peers[role_pid], zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        foc_ev = role_ev if focus_peer_id == role_pid else evaluate_signal_mask_on_regime(peers[focus_peer_id], zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        thin = (my_ev["active_days"] < 10) or (my_ev["hit_count"] < 15)
        beat_role, beat_focus = (my_ev["mean_excess_pct"] >= role_ev["mean_excess_pct"]), (my_ev["mean_excess_pct"] >= foc_ev["mean_excess_pct"])
        if thin:
            stamp, tone = "⚪ 样本偏少 · 待观察", "neutral"
        elif my_ev["mean_excess_pct"] <= 0.0 or my_ev["crash_rate_pct"] >= 14.0:
            stamp, tone = "🔴 亏钱禁区 · 必须锁仓", "bad"
        elif beat_role and beat_focus:
            stamp, tone = "🏆 击败同行 · 主场舒适区", "good"
        else:
            stamp, tone = f"🙂 能赚但略逊【{role_name if not beat_role else focus_peer_name}】", "mild"
        zone_rows.append({
            "zone_id": zid, "zone_title": ztitle, "mapped_gate": map_gate, "my": my_ev,
            "role_peer": {"peer_id": role_pid, "peer_name": role_name, **role_ev},
            "focus_peer": {"peer_id": focus_peer_id, "peer_name": focus_peer_name, **foc_ev},
            "stamp": stamp, "tone": tone,
        })

    sent_defs = [
        ("panic_turn", "恐慌杀透右侧拐头", gm["gate_panic_turn"], "peer_b1"),
        ("thermo_comfort", "综合温度适温区 (38~78°)", gm["gate_thermo_comfort"], "peer_b2"),
        ("thermo_overheat", "情绪高潮过热 (温度≥85°或广度≥88)", ~gm["gate_thermo_no_heat"], "peer_needle"),
        ("ice_slump", "极冰缩量未拐头", (tape["thermo_val"] < 28.0) & (~gm["gate_panic_turn"]), "peer_defense"),
    ]
    sent_rows: List[Dict[str, Any]] = []
    for sid, stitle, smask, spid in sent_defs:
        me = evaluate_signal_mask_on_regime(my_mask, smask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        pe = evaluate_signal_mask_on_regime(peers[spid], smask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        pname = next(p["name"] for p in PEER_SPECS if p["id"] == spid)
        sent_rows.append({"slice_id": sid, "title": stitle, "my": me, "peer_name": pname, "peer_mean_excess_pct": pe["mean_excess_pct"]})

    # Strictly causal lock discovery on FIRST half `[0..disc_end)` -> evaluated on unseen `[t_mid..T)`!
    t_mid, disc_end = max(20, t_len // 2), max(12, max(20, t_len // 2) - horizon_days - 1)
    disc_half, oos_half = np.zeros(t_len, dtype=bool), np.zeros(t_len, dtype=bool)
    disc_half[:disc_end], oos_half[t_mid:] = True, True
    disc_good = [
        zid for zid, _, zmask, _, _ in zone_defs
        if (de := evaluate_signal_mask_on_regime(my_mask, disc_half & zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ))["active_days"] >= 4
        and de["mean_excess_pct"] > 0.0 and de["crash_rate_pct"] < 14.0
    ]
    disc_heat = evaluate_signal_mask_on_regime(my_mask, disc_half & (~gm["gate_thermo_no_heat"]), cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    rec_gates: List[str] = []
    if "amv_bull" in disc_good and "amv_chop" not in disc_good and "amv_bear" not in disc_good:
        rec_gates.append("gate_amv_bull")
    elif "amv_bear" not in disc_good and ("amv_bull" in disc_good or "amv_chop" in disc_good):
        rec_gates.append("gate_amv_non_bear")
    if disc_heat["active_days"] >= 2 and disc_heat["mean_excess_pct"] < 0.0:
        rec_gates.append("gate_thermo_no_heat")
    if not rec_gates:
        rec_gates = ["gate_amv_non_bear", "gate_thermo_no_heat"]

    rec_mask = _gates.build_combined_gate_mask(tape, rec_gates)
    uncond = evaluate_signal_mask_on_regime(my_mask, np.ones(t_len, dtype=bool), cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    gated_ev = evaluate_signal_mask_on_regime(my_mask, rec_mask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    oos_uncond = evaluate_signal_mask_on_regime(my_mask, oos_half, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    oos_gated = evaluate_signal_mask_on_regime(my_mask, oos_half & rec_mask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    g_names = [g[1] for g in _gates.MARKET_GATE_SPECS if g[0] in rec_gates]
    oos_ok = (oos_gated["active_days"] >= 5) and (oos_gated["mean_excess_pct"] > 0.0) and (oos_gated["mean_excess_pct"] >= oos_uncond["mean_excess_pct"])
    thin_note = f"（注：全周期加锁有效开仓 N={gated_ev['active_days']} 天，回合成台入库仍须满足 N≥60 与 DSR≥90% 硬门槛）" if gated_ev["active_days"] < 60 else ""
    summary_text = (
        f"后半程纯盲测期对比：全天候出手（N={oos_uncond['active_days']}天）单笔扣费超额 {oos_uncond['mean_excess_pct']:+.2f}%、暴雷率 {oos_uncond['crash_rate_pct']:.1f}% → "
        f"焊上前半程发现的【{' + '.join(g_names)}】环境锁后（盲测 N={oos_gated['active_days']}天），"
        f"盲测单笔超额 {oos_gated['mean_excess_pct']:+.2f}%、暴雷率 {oos_gated['crash_rate_pct']:.1f}%"
        f"（全样本参考：N={uncond['active_days']}→{gated_ev['active_days']}天，超额 {uncond['mean_excess_pct']:+.2f}%→{gated_ev['mean_excess_pct']:+.2f}%）{thin_note}。"
    )
    contrast = _styles.evaluate_style_contrast(full_mask, cube, style_data, is_continuous_sig=False, horizon_days=horizon_days, mainline_only=mainline_only, style_norm=s_norm)
    return {
        "ok": True, "arena_kind": "HISTORICAL_PK", "asof": cube["cutoff_iso"], "is_replay": cube["is_replay"],
        "style_slice": s_slice, "style_norm": s_norm, "style_label": _styles.STYLE_POOL_LABELS[s_slice], "style_contrast": contrast,
        "strategy_label": strat_label, "horizon_days": horizon_days, "focus_peer_id": focus_peer_id, "focus_peer_name": focus_peer_name,
        "peers_catalog": list(PEER_SPECS), "current_market": tape["current_summary"], "amv_zones": zone_rows, "sentiment_slices": sent_rows,
        "discipline_ledger": {
            "recommended_gates": rec_gates, "recommended_gate_names": g_names,
            "unconditional": uncond, "gated": gated_ev,
            "oos_unconditional": oos_uncond, "oos_gated": oos_gated,
            "oos_unconditional_excess_pct": oos_uncond["mean_excess_pct"], "oos_gated_excess_pct": oos_gated["mean_excess_pct"],
            "oos_active_days": oos_gated["active_days"], "oos_verified": oos_ok, "summary_text": summary_text,
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }

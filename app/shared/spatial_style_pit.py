# -*- coding: utf-8 -*-
"""app/shared/spatial_style_pit.py · Unified 1-Day PIT Cross-Sectional V1.7 Style Pool & L2 Breadth SSOT.

Shared 1:1 between `tools/selection_spatial.py`, `tools/selection_top30.py`, and `app/plugins/kline/spatial_badge.py`
so live snapshots, historical K-line `asof` queries, and SimReplay causal fallbacks never diverge.
"""
from __future__ import annotations

import bisect
from collections import defaultdict
import contextlib
import datetime as dt
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.shared.arena_qfq import norm_d8


def _avg_ranks_1d(arr: np.ndarray) -> np.ndarray:
    n = len(arr)
    if n == 0:
        return np.empty(0, dtype=np.float64)
    order = np.argsort(arr, kind="mergesort")
    sv = arr[order]
    diff = np.empty(n + 1, dtype=bool)
    diff[0] = diff[-1] = True
    if n > 1:
        diff[1:-1] = sv[1:] != sv[:-1]
    idx = np.flatnonzero(diff)
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.repeat(0.5 * (idx[:-1] + idx[1:] + 1.0), idx[1:] - idx[:-1])
    return ranks


def _pct_rank_1d(vals: np.ndarray) -> np.ndarray:
    n = len(vals)
    return np.full(n, 50.0, dtype=np.float64) if n <= 1 else (_avg_ranks_1d(vals) - 1.0) / float(n - 1) * 100.0


def _size_bucket_pct_1d(vals: np.ndarray, log_mc: np.ndarray) -> np.ndarray:
    n = len(vals)
    if n < 12:
        return _pct_rank_1d(vals)
    k_bins = 5 if n >= 75 else (3 if n >= 30 else 2)
    order = np.argsort(log_mc, kind="mergesort")
    out = np.empty(n, dtype=np.float64)
    for grp in np.array_split(order, k_bins):
        if len(grp):
            vg, xg = vals[grp], log_mc[grp] - float(np.mean(log_mc[grp]))
            vx = float(np.dot(xg, xg))
            adj = (vg - (float(np.dot(xg, vg - float(np.mean(vg)))) / vx) * xg) if vx > 1e-12 else vg
            out[grp] = _pct_rank_1d(adj)
    return out


def compute_l2_breadth_from_conn(conn: Any, signal_date: str) -> Optional[float]:
    """Strictly causal L2 industry breadth (`AMV >= MA10` ratio in `[0, 1]`) as of `signal_date`."""
    d8 = norm_d8(signal_date)
    if len(d8) != 8 or conn is None:
        return None
    try:
        d_end = dt.date(int(d8[:4]), int(d8[4:6]), int(d8[6:8]))
        d_start_s, d_end_s = (d_end - dt.timedelta(days=65)).strftime("%Y-%m-%d"), d_end.strftime("%Y-%m-%d")
        tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
        if "sector_daily" not in tbls:
            return None
        excl = (
            {str(r[0]) for r in conn.execute("SELECT code FROM sector_meta WHERE COALESCE(exclude, 0)=1")}
            if "sector_meta" in tbls else set()
        )
        rows = conn.execute(
            "SELECT code, date, amv FROM sector_daily WHERE date>=? AND date<=? AND level='L2' AND amv IS NOT NULL ORDER BY code, date",
            (d_start_s, d_end_s),
        ).fetchall()
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    by_code: Dict[str, List[Tuple[str, float]]] = defaultdict(list)
    last_d = ""
    for code, ds, amv_v in rows:
        cs = str(code)
        if cs not in excl:
            ds_s = str(ds)[:10]
            by_code[cs].append((ds_s, float(amv_v)))
            if ds_s > last_d:
                last_d = ds_s
    if not last_d:
        return None
    bull = tot = 0
    for seq in by_code.values():
        if len(seq) >= 10 and seq[-1][0] == last_d:
            tot += 1
            if seq[-1][1] >= sum(x[1] for x in seq[-10:]) / 10.0:
                bull += 1
    return round(bull / float(tot), 4) if tot >= 10 else None


def _align_dual_track_pit_1d(
    conn: Any, tbls: set[str], codes: List[str], sig_d8: str, raw_close_1d: np.ndarray, log_mc_1d: np.ndarray,
) -> Tuple[bool, Dict[str, np.ndarray]]:
    n_len = len(codes)
    keys = ("roe_ttm", "rev_yoy", "net_yoy", "ocf_ttm", "np_ttm", "payout_ratio", "long_ff_pct", "buyside_ff_pct", "inst_q_rank", "div_yield_ttm")
    mats = {k: np.full(n_len, np.nan, dtype=np.float64) for k in keys}
    if "inst_holding_pit" not in tbls or not codes:
        return False, mats

    c_to_j = {c: j for j, c in enumerate(codes)}
    fin_evs: Dict[int, List[Tuple[str, str, float, float, float, float, float, float, float]]] = {}
    inst_evs: Dict[int, List[Tuple[str, str, float, float]]] = {}
    div_evs: Dict[int, List[Tuple[int, float, float]]] = {}

    for b0 in range(0, n_len, 750):
        sub = codes[b0 : b0 + 750]
        ph = ",".join("?" for _ in sub)
        sql = (
            f"SELECT ts_code, report_date, stock_ann_date, eff_ann_date, buyside_ff_pct, long_ff_pct, inst_q_rank, "
            f"roe_ttm, rev_yoy, net_yoy, ocf_ttm, np_ttm, payout_ratio FROM inst_holding_pit "
            f"WHERE ts_code IN ({ph}) AND stock_ann_date < ?"
        )
        for r in conn.execute(sql, [*sub, sig_d8]):
            j = c_to_j.get(str(r[0] or "").upper())
            rep8, s_ann, e_ann = norm_d8(r[1]), norm_d8(r[2]), norm_d8(r[3])
            if j is None or len(rep8) != 8 or len(s_ann) != 8:
                continue
            fin_evs.setdefault(j, []).append((
                s_ann, rep8, float(r[7] or 0.0), float(r[8] or 0.0), float(r[9] or 0.0),
                float(r[10] or 0.0), float(r[11] or 0.0), float(r[12] or 0.0), float(r[5] or 0.0),
            ))
            eff8 = e_ann if len(e_ann) == 8 else s_ann
            if eff8 < sig_d8:
                inst_evs.setdefault(j, []).append((eff8, rep8, float(r[4] or 0.0), float(r[6] or 0.0)))

        if "corp_action" in tbls:
            with contextlib.suppress(Exception):
                for r in conn.execute(f"SELECT ts_code, event_date, m, c FROM corp_action WHERE ts_code IN ({ph}) AND event_date <= ? AND (c > 0 OR m > 0)", [*sub, int(sig_d8)]):
                    j = c_to_j.get(str(r[0] or "").upper())
                    ev_d8 = norm_d8(r[1])
                    if j is not None and len(ev_d8) == 8:
                        div_evs.setdefault(j, []).append((int(ev_d8), max(0.0, float(r[2] or 0.0)), max(0.0, float(r[3] or 0.0))))

    if len(inst_evs) < min(10, max(3, n_len // 4)):
        return False, mats

    for j, rows in fin_evs.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        cur_rep, cur_vals = "", None
        for row in rows:
            if row[1] >= cur_rep:
                cur_rep, cur_vals = row[1], row[2:]
        if cur_vals is not None:
            mats["roe_ttm"][j], mats["rev_yoy"][j], mats["net_yoy"][j] = cur_vals[0], cur_vals[1], cur_vals[2]
            mats["ocf_ttm"][j], mats["np_ttm"][j], mats["payout_ratio"][j], mats["long_ff_pct"][j] = cur_vals[3], cur_vals[4], cur_vals[5], cur_vals[6]

    for j, rows in inst_evs.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        cur_rep, cur_bs, cur_qr = "", np.nan, np.nan
        for row in rows:
            if row[1] >= cur_rep:
                cur_rep, cur_bs, cur_qr = row[1], row[2], row[3]
        mats["buyside_ff_pct"][j], mats["inst_q_rank"][j] = cur_bs, cur_qr

    hi_i = int(sig_d8)
    lo_i = hi_i - 10000
    mats["div_yield_ttm"].fill(0.0)
    for j, evs in div_evs.items():
        rc_j = float(raw_close_1d[j])
        if not (math.isfinite(rc_j) and rc_j > 0.5):
            continue
        evs.sort(key=lambda x: x[0])
        c_adj, split_acc = 0.0, 1.0
        for ev_i, m_v, c_v in reversed(evs):
            if ev_i <= lo_i:
                break
            if ev_i <= hi_i:
                if c_v > 0.0:
                    c_adj += c_v / split_acc
                if m_v > 0.0:
                    split_acc *= (1.0 + m_v)
        if c_adj > 0.0:
            mats["div_yield_ttm"][j] = min(25.0, (c_adj / rc_j) * 100.0)

    fb_mask = (mats["div_yield_ttm"] <= 0.0) & (mats["payout_ratio"] > 0.0) & (mats["np_ttm"] > 0.0) & np.isfinite(log_mc_1d)
    if np.any(fb_mask):
        mc = np.exp(np.clip(log_mc_1d[fb_mask], 15.0, 32.0))
        mats["div_yield_ttm"][fb_mask] = np.clip((mats["payout_ratio"][fb_mask] * 0.01 * mats["np_ttm"][fb_mask]) / mc * 100.0, 0.0, 25.0)
    return True, mats


def compute_pit_style_pool_map_from_conn(
    conn: Any,
    signal_date: str,
    raw_bars_by_ts: Dict[str, List[Dict[str, Any]]],
    float_map: Dict[str, float],
    names_map: Dict[str, str],
    *,
    style_norm: str = "size_neutral",
) -> Tuple[Dict[str, str], bool]:
    """Compute strictly causal `asof <= signal_date` (`ann_date + 1d`, Fail-Closed) V1.7 4-pool cross-sectional map."""
    sig_d8 = norm_d8(signal_date)
    if len(sig_d8) != 8 or conn is None or not raw_bars_by_ts:
        return {}, False
    tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
    if "inst_holding_pit" not in tbls:
        return {}, False

    tot_sh_evs: Dict[str, List[Tuple[str, float, float]]] = {}
    if "float_shares_events" in tbls:
        for r in conn.execute(
            "SELECT ts_code, eff_date, float_shares, total_shares FROM float_shares_events WHERE eff_date <= ? AND total_shares > 0 ORDER BY ts_code, eff_date ASC",
            (sig_d8,),
        ):
            ts_c = str(r[0] or "").strip().upper()
            if ts_c in raw_bars_by_ts:
                ts_v = float(r[3] or 0.0)
                fs_v = float(r[2] or ts_v)
                tot_sh_evs.setdefault(ts_c, []).append((norm_d8(r[1]), fs_v if fs_v > 0 else ts_v, ts_v))

    codes, raw_close_1d, log_mc_1d, lowvol_1d, turn_1d = [], [], [], [], []
    for ts_c, seq in sorted(raw_bars_by_ts.items()):
        if ts_c.endswith(".BJ") or len(seq) < 20:
            continue
        cut_idx = -1
        for k in range(len(seq) - 1, -1, -1):
            if str(seq[k]["trade_date"]) <= sig_d8:
                cut_idx = k
                break
        if cut_idx < 19:
            continue
        c6 = ts_c.split(".")[0].zfill(6)
        nm = str(names_map.get(c6) or names_map.get(ts_c) or "")
        if "ST" in nm.upper() or "退" in nm:
            continue

        sub = seq[max(0, cut_idx - 25) : cut_idx + 1]
        rc = float(sub[-1]["raw_close"])
        if rc <= 1.0 or not math.isfinite(rc):
            continue

        if ts_c in tot_sh_evs:
            evs = tot_sh_evs[ts_c]
            fsh, tsh = evs[max(0, bisect.bisect_right([e[0] for e in evs], sig_d8) - 1)][1:]
        else:
            fsh = float(float_map.get(c6) or float_map.get(ts_c) or 0.0)
            tsh = fsh
        if tsh <= 0.0:
            continue
        pit_mc = rc * tsh
        if pit_mc < 40e8 and len(raw_bars_by_ts) >= 80:
            continue

        trs, turns = [], []
        for idx_b, b in enumerate(sub):
            c_b, h_b, l_b, v_b = float(b["raw_close"]), float(b["raw_high"]), float(b["raw_low"]), float(b["vol"])
            if idx_b > 0 and c_b > 0:
                pc_b = float(sub[idx_b - 1]["raw_close"])
                trs.append(max(h_b - l_b, abs(h_b - pc_b), abs(l_b - pc_b)) / c_b)
            if fsh > 0 and v_b > 0:
                turns.append(v_b / fsh)
        codes.append(ts_c)
        raw_close_1d.append(rc)
        log_mc_1d.append(math.log(max(pit_mc, 1.0)))
        lowvol_1d.append(-(sum(trs[-14:]) / len(trs[-14:])) if trs else -0.025)
        turn_1d.append((sum(turns[-20:]) / len(turns[-20:])) if turns else 0.020)

    n_len = len(codes)
    if n_len < 4:
        return {}, False
    rc_arr = np.asarray(raw_close_1d, dtype=np.float64)
    lm_arr = np.asarray(log_mc_1d, dtype=np.float64)
    ready, mats = _align_dual_track_pit_1d(conn, tbls, codes, sig_d8, rc_arr, lm_arr)
    if not ready:
        return {}, False

    lv_arr, tr_arr = np.asarray(lowvol_1d, dtype=np.float64), np.asarray(turn_1d, dtype=np.float64)
    inst_score = np.where(
        np.isfinite(mats["inst_q_rank"]),
        mats["inst_q_rank"] + 0.15 * np.minimum(np.nan_to_num(mats["long_ff_pct"], nan=0.0), 30.0),
        np.nan,
    )
    vi = np.isfinite(inst_score)
    if int(np.sum(vi)) < min(4, n_len):
        return {}, False

    lv_pct, tr_pct = _pct_rank_1d(lv_arr), _pct_rank_1d(tr_arr)
    dy = mats["div_yield_ttm"]
    dv_pct = np.zeros(n_len, dtype=np.float64)
    if np.any(vd := np.isfinite(dy)):
        dv_pct[vd] = _pct_rank_1d(dy[vd])

    ipct = np.full(n_len, np.nan, dtype=np.float64)
    ipct[vi] = _pct_rank_1d(inst_score[vi]) if style_norm == "raw_share" else _size_bucket_pct_1d(inst_score[vi], lm_arr[vi])

    roe, rev, net = mats["roe_ttm"], mats["rev_yoy"], mats["net_yoy"]
    ocf, npt = mats["ocf_ttm"], mats["np_ttm"]
    lgf = np.nan_to_num(mats["long_ff_pct"], nan=0.0)
    has_fin = np.isfinite(roe) & np.isfinite(rev) & np.isfinite(net)
    hi_ok = np.isfinite(ipct)

    div_cand = has_fin & ((dy >= 3.0) | ((dy >= 2.2) & (dv_pct >= 82.0))) & (roe >= 6.0) & ((ocf > 0.0) | (lgf >= 15.0)) & (lv_pct >= 45.0) & (rev < 25.0) & (net < 30.0)
    m_gro = hi_ok & (ipct >= 52.0) & (((rev >= 20.0) & (net >= 0.0)) | ((net >= 25.0) & (rev >= 8.0))) & (roe >= 5.0)
    rem1 = ~m_gro
    wh_core = rem1 & hi_ok & (ipct >= 52.0) & (roe >= 15.5) & ((ocf > 0.0) | (npt >= 5e8)) & (net > -20.0) & (dy < 5.2) & (lgf < 25.0)
    m_div = rem1 & (~wh_core) & div_cand
    rem2 = rem1 & (~m_div)
    m_wh = wh_core | (rem2 & hi_ok & (ipct >= 50.0) & (roe >= 10.5) & ((ocf > 0.0) | (npt >= 5e8)) & (net > -25.0))
    rem3 = rem2 & (~m_wh)
    m_hot = rem3 & hi_ok & (ipct < 50.0) & ((tr_pct >= 42.0) | (tr_arr >= 0.022))

    out_map: Dict[str, str] = {}
    for j, c in enumerate(codes):
        if m_div[j]:
            out_map[c] = "dividend"
        elif m_wh[j]:
            out_map[c] = "whitehorse"
        elif m_gro[j]:
            out_map[c] = "growth"
        elif m_hot[j]:
            out_map[c] = "hotmoney"
    return out_map, True


def load_pit_universe_style_pool_from_conn(
    conn: Any, signal_date: str, names_map: Dict[str, str], *, style_norm: str = "size_neutral",
) -> Tuple[Dict[str, str], bool]:
    """Load 26-trading-day universe slice up to `signal_date` from `track_pool.db` conn and compute 1:1 V1.7 style map."""
    sig_d8 = norm_d8(signal_date)
    if len(sig_d8) != 8 or conn is None:
        return {}, False
    tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
    if "kline" not in tbls or "inst_holding_pit" not in tbls:
        return {}, False
    float_map: Dict[str, float] = {}
    if "float_anchor" in tbls:
        fa_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(float_anchor)")}
        if (fa_key := ("ts_code" if "ts_code" in fa_cols else ("code" if "code" in fa_cols else None))) and "float_shares" in fa_cols:
            float_map = {str(c).split(".")[0].zfill(6): float(sh) for c, sh in conn.execute(f"SELECT {fa_key}, float_shares FROM float_anchor") if sh is not None and float(sh) > 0}
    d_rows = [str(r[0]) for r in conn.execute("SELECT DISTINCT trade_date FROM kline WHERE trade_date<=? ORDER BY trade_date DESC LIMIT 30", (sig_d8,))]
    if len(d_rows) < 20:
        return {}, False
    d_lo = d_rows[-1]
    uni_bars: Dict[str, List[Dict[str, Any]]] = {}
    for ts, td, o, h, l, c, v in conn.execute(
        "SELECT ts_code, trade_date, open, high, low, close, vol FROM kline WHERE trade_date>=? AND trade_date<=? ORDER BY ts_code, trade_date",
        (d_lo, sig_d8),
    ):
        if c is not None and v is not None:
            cr = float(c)
            uni_bars.setdefault(str(ts).upper(), []).append({
                "trade_date": str(td), "raw_open": float(o if o is not None else cr),
                "raw_high": float(h if h is not None else cr), "raw_low": float(l if l is not None else cr),
                "raw_close": cr, "vol": float(v),
            })
    return compute_pit_style_pool_map_from_conn(conn, sig_d8, uni_bars, float_map, names_map, style_norm=style_norm)

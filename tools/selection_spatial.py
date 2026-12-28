# -*- coding: utf-8 -*-
"""tools/selection_spatial.py · PIT Fail-Closed V1.7 4-Style Pool & Candidate Spatial Resonance Bridge."""
from __future__ import annotations

import bisect
import contextlib
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.plugins.factor import style_pools as _SP
from app.shared.arena_qfq import norm_d8
from app.shared.spatial_resonance_pit import classify_spatial_resonance, evaluate_top30_spatial_decision
from tools._common import ro_connect


def load_pit_style_pool_map(
    data_dir: Path,
    signal_date: str,
    raw_bars_by_ts: Dict[str, List[Dict[str, Any]]],
    float_map: Dict[str, float],
    names_map: Dict[str, str],
    *,
    style_norm: str = "size_neutral",
) -> Tuple[Dict[str, str], bool]:
    """Compute strictly causal `asof <= signal_date` (`ann_date + 1d`, Fail-Closed) V1.7 4-pool map.

    Returns `(code_to_pool_id, style_ready)`. Any disclosure with `stock_ann_date >= sig_d8` or
    `eff_ann_date >= sig_d8` is strictly invisible on `sig_d8` (`trade_date > ann_date`).
    """
    sig_d8 = norm_d8(signal_date)
    track_db = Path(data_dir) / "track_pool.db"
    if not sig_d8 or not track_db.is_file() or not raw_bars_by_ts:
        return {}, False

    codes: List[str] = []
    raw_close_1d: List[float] = []
    log_mc_1d: List[float] = []
    lowvol_1d: List[float] = []
    turn_1d: List[float] = []

    with contextlib.closing(ro_connect(track_db)) as con:
        tbls = {str(r[0]) for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
        if "inst_holding_pit" not in tbls:
            return {}, False

        tot_sh_evs: Dict[str, List[Tuple[str, float, float]]] = {}
        if "float_shares_events" in tbls:
            for r in con.execute(
                "SELECT ts_code, eff_date, float_shares, total_shares FROM float_shares_events WHERE eff_date <= ? AND total_shares > 0 ORDER BY ts_code, eff_date ASC",
                (sig_d8,),
            ):
                ts_c = str(r[0] or "").strip().upper()
                if ts_c in raw_bars_by_ts:
                    ts_v = float(r[3] or 0.0)
                    fs_v = float(r[2] or ts_v)
                    tot_sh_evs.setdefault(ts_c, []).append((norm_d8(r[1]), fs_v if fs_v > 0 else ts_v, ts_v))

        for ts_c, seq in sorted(raw_bars_by_ts.items()):
            if ts_c.endswith(".BJ") or len(seq) < 20:
                continue
            # Strictly truncate bars to `trade_date <= sig_d8`
            cut_idx = -1
            for k in range(len(seq) - 1, -1, -1):
                if str(seq[k]["trade_date"]) <= sig_d8:
                    cut_idx = k
                    break
            if cut_idx < 19:
                continue
            c6 = ts_c.split(".")[0].zfill(6)
            nm = str(names_map.get(c6) or "")
            if "ST" in nm.upper() or "退" in nm:
                continue

            sub = seq[max(0, cut_idx - 25) : cut_idx + 1]
            rc = float(sub[-1]["raw_close"])
            if rc <= 1.0 or not math.isfinite(rc):
                continue

            if ts_c in tot_sh_evs:
                evs = tot_sh_evs[ts_c]
                ed = [e[0] for e in evs]
                fsh, tsh = evs[max(0, bisect.bisect_right(ed, sig_d8) - 1)][1:]
            else:
                fsh = float(float_map.get(c6) or 0.0)
                tsh = fsh
            if tsh <= 0.0:
                continue
            pit_mc = rc * tsh
            if pit_mc < 40e8 and len(raw_bars_by_ts) >= 80:
                continue

            # Causal 14-day normalized ATR (lowvol = -ATR14/close) and 20-day mean turnover
            trs: List[float] = []
            turns: List[float] = []
            for idx_b, b in enumerate(sub):
                c_b = float(b["raw_close"])
                h_b = float(b["raw_high"])
                l_b = float(b["raw_low"])
                v_b = float(b["vol"])
                if idx_b > 0:
                    pc_b = float(sub[idx_b - 1]["raw_close"])
                    tr_v = max(h_b - l_b, abs(h_b - pc_b), abs(l_b - pc_b))
                    if c_b > 0:
                        trs.append(tr_v / c_b)
                if fsh > 0 and v_b > 0:
                    turns.append(v_b / fsh)
            lv_val = -(sum(trs[-14:]) / len(trs[-14:])) if trs else -0.025
            tr_val = (sum(turns[-20:]) / len(turns[-20:])) if turns else 0.020

            codes.append(ts_c)
            raw_close_1d.append(rc)
            log_mc_1d.append(math.log(max(pit_mc, 1.0)))
            lowvol_1d.append(lv_val)
            turn_1d.append(tr_val)

        n_len = len(codes)
        if n_len < 4:
            return {}, False

        rc_mat = np.asarray(raw_close_1d, dtype=np.float64)[None, :]
        lm_mat = np.asarray(log_mc_1d, dtype=np.float64)[None, :]
        ready, mats = _SP._align_dual_track_pit(con, codes, [sig_d8], sig_d8, rc_mat, lm_mat)
        if not ready:
            return {}, False

    lv_arr = np.asarray(lowvol_1d, dtype=np.float64)
    tr_arr = np.asarray(turn_1d, dtype=np.float64)
    lm_arr = lm_mat[0]
    inst_score = np.where(
        np.isfinite(mats["inst_q_rank"][0]),
        mats["inst_q_rank"][0] + 0.15 * np.minimum(np.nan_to_num(mats["long_ff_pct"][0], nan=0.0), 30.0),
        np.nan,
    )
    vi = np.isfinite(inst_score)
    if int(np.sum(vi)) < min(4, n_len):
        return {}, False

    lv_pct = _SP._pct_rank_1d(lv_arr)
    tr_pct = _SP._pct_rank_1d(tr_arr)
    dy = mats["div_yield_ttm"][0]
    dv_pct = np.zeros(n_len, dtype=np.float64)
    if np.any(vd := np.isfinite(dy)):
        dv_pct[vd] = _SP._pct_rank_1d(dy[vd])

    ipct = np.full(n_len, np.nan, dtype=np.float64)
    if style_norm == "raw_share":
        ipct[vi] = _SP._pct_rank_1d(inst_score[vi])
    else:
        ipct[vi] = _SP._size_bucket_pct_1d(inst_score[vi], lm_arr[vi])

    roe, rev, net = mats["roe_ttm"][0], mats["rev_yoy"][0], mats["net_yoy"][0]
    ocf, npt = mats["ocf_ttm"][0], mats["np_ttm"][0]
    lgf = np.nan_to_num(mats["long_ff_pct"][0], nan=0.0)
    has_fin = np.isfinite(roe) & np.isfinite(rev) & np.isfinite(net)
    hi_ok = np.isfinite(ipct)

    div_cand = (
        has_fin & ((dy >= 3.0) | ((dy >= 2.2) & (dv_pct >= 82.0)))
        & (roe >= 6.0) & ((ocf > 0.0) | (lgf >= 15.0)) & (lv_pct >= 45.0) & (rev < 25.0) & (net < 30.0)
    )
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


def evaluate_candidate_spatial_for_top30(
    raw_bars_seq: Sequence[Dict[str, Any]],
    *,
    signal_date: str,
    code: str,
    eligible_strats: Sequence[str],
    style_pool: str = "",
    state3: str = "",
    breadth_l2: Optional[float] = None,
) -> Dict[str, Any]:
    """Fail-closed `asof <= signal_date` spatial resonance classification & Top30 bonus/veto verdict."""
    sig_d8 = norm_d8(signal_date)
    t_idx = len(raw_bars_seq) - 1
    if sig_d8:
        t_idx = -1
        for k in range(len(raw_bars_seq) - 1, -1, -1):
            bd8 = norm_d8(raw_bars_seq[k].get("trade_date") or raw_bars_seq[k].get("date") or raw_bars_seq[k].get("t"))
            if bd8 and bd8 <= sig_d8:
                t_idx = k
                break
    if t_idx < 0:
        return {
            "vetoed": False, "veto_code": "", "veto_badge": "", "veto_reason": "",
            "bonus": 0.0, "go_rules": [], "badges": [], "group": "G2", "style_pool": style_pool,
            "regime": "INSUFFICIENT", "chip_peak": None,
        }

    is_bull = (str(state3 or "").strip() == "多") or (breadth_l2 is not None and float(breadth_l2) >= 0.50)
    sp = classify_spatial_resonance(
        raw_bars_seq, t_idx, code=code, has_b2=("B2" in set(eligible_strats or ())), is_bull_amv=is_bull, chip_win=120,
    )
    dec = evaluate_top30_spatial_decision(
        sp, eligible_strats=eligible_strats, style_pool=style_pool, state3=state3, breadth_l2=breadth_l2,
    )
    return {
        **dec,
        "regime": sp["regime"],
        "pair_state": sp["pair_state"],
        "chip_peak": sp["chip_peak"],
        "lower_rail": sp["lower_rail"],
        "lower_outer": sp["lower_outer"],
        "g4_reason": sp["g4_reason"],
        "hit_chan_lower": sp["hit_chan_lower"],
        "hit_box_lower": sp["hit_box_lower"],
        "hit_ma_fast": sp["hit_ma_fast"],
        "hit_ma_slow": sp["hit_ma_slow"],
        "hit_chip": sp["hit_chip"],
        "hit_chip_pure": sp["hit_chip_pure"],
    }

# -*- coding: utf-8 -*-
"""sector 插件 v3.0 · 双锚鲁棒纵向水位尺 (750d+120d + Log-MAD Z) 与去首位主力净额排雷引擎（纯只读）。

铁律：严禁把拥挤度掺入 0AMV 总分；严禁为 TRUE_COLD 生成左侧抄底提示；严禁读 board_flow.close 算涨跌；严格遵守 asof/SimReplay 时间纱。
"""
from __future__ import annotations

import contextlib, hashlib, math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from app.shared.plugin_kit import load_sibling_module

_store = load_sibling_module(__file__, __package__ or "", "sector", "store")

STATE_TRUE_HOT, STATE_HIGH_COOLING, STATE_TRUE_COLD, STATE_NORMAL = "TRUE_HOT", "HIGH_COOLING", "TRUE_COLD", "NORMAL"
STATE_LABELS: Dict[str, str] = {STATE_TRUE_HOT: "真极热", STATE_HIGH_COOLING: "高位降温", STATE_TRUE_COLD: "真极冷", STATE_NORMAL: "常规"}
STATE_TIPS: Dict[str, str] = {
    STATE_TRUE_HOT: "3年长周期与近期双双极度拥挤（双锚≥82 且 Z_MAD≥+1.5σ），右侧高潮降档防追高",
    STATE_HIGH_COOLING: "3年长周期仍处中高位（P750>20）但短期急剧退潮（P120≤15 或 242d<20），严防高位初崩接飞刀",
    STATE_TRUE_COLD: "3年长周期低位，仅作水位参考，非左侧买点",
    STATE_NORMAL: "长短周期水位均衡，无极端过热或高位急退失真",
}
FEAT_WEIGHTS: Tuple[float, float, float, float] = (0.35, 0.35, 0.20, 0.10)
ZMAD_WEIGHTS: Tuple[float, float, float] = (0.40, 0.40, 0.20)
_V3_DISK_NAME = "crowding_v3"
_V3_SNAP_CACHE: Dict[tuple, Dict[str, Dict[str, Any]]] = {}
_CACHE_MAX = 48


def clear_caches() -> None:
    with _store._CACHE_LOCK: _V3_SNAP_CACHE.clear()

def _table_cols(conn: Any, table: str) -> set[str]:
    with contextlib.suppress(Exception): return {str(r[1]) for r in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}
    return set()

def _raw_rows(conn: Any, sql: str, params: Sequence[Any]) -> List[tuple]:
    old_rf = getattr(conn, "row_factory", None)
    try:
        if old_rf is not None: conn.row_factory = None
        return conn.execute(sql, tuple(params)).fetchall()
    finally:
        if old_rf is not None: conn.row_factory = old_rf


def _rolling_vol20_at_indices(pct_mat: np.ndarray, t_indices: Sequence[int], min_periods: int = 15) -> np.ndarray:
    D, S = pct_mat.shape
    out = np.full((D, S), np.nan, dtype=np.float64)
    if not t_indices:
        return out
    t_lo, t_hi = max(min_periods - 1, min(t_indices) - 755), min(D - 1, max(t_indices))
    fin = np.isfinite(pct_mat)
    x0 = np.where(fin, pct_mat, 0.0)
    cs1 = np.vstack([np.zeros((1, S)), np.cumsum(x0, axis=0)])
    cs2 = np.vstack([np.zeros((1, S)), np.cumsum(x0 * x0, axis=0)])
    csc = np.vstack([np.zeros((1, S), dtype=np.int32), np.cumsum(fin.astype(np.int32), axis=0)])
    hi_idx = np.arange(t_lo + 1, t_hi + 2)
    lo_idx = np.maximum(0, hi_idx - 20)
    cnt, s1, s2 = csc[hi_idx] - csc[lo_idx], cs1[hi_idx] - cs1[lo_idx], cs2[hi_idx] - cs2[lo_idx]
    var = np.where(cnt >= min_periods, np.maximum(0.0, s2 - (s1 * s1) / np.maximum(cnt, 1)) / np.maximum(cnt - 1, 1), np.nan)
    out[t_lo : t_hi + 1] = np.sqrt(var)
    return out


def _pct_at_row(mat: np.ndarray, t: int, window: int, min_periods: int) -> np.ndarray:
    win, cur = mat[max(0, t - window + 1) : t + 1], mat[t]
    fin = np.isfinite(win)
    cnt = fin.sum(axis=0)
    ok = (cnt >= min_periods) & np.isfinite(cur)
    out = np.full(mat.shape[1], np.nan, dtype=np.float64)
    if not ok.any():
        return out
    le, lt = ((win <= cur[None, :]) & fin).sum(axis=0), ((win < cur[None, :]) & fin).sum(axis=0)
    pct = np.where(cnt > 1, (0.5 * (le + lt) - 0.5) / np.maximum(cnt - 1, 1) * 100.0, 50.0)
    out[ok] = np.clip(pct[ok], 0.0, 100.0)
    return out


def _mad_z_at_row(log_mat: np.ndarray, t: int, window: int = 750, min_periods: int = 200) -> np.ndarray:
    win, cur = log_mat[max(0, t - window + 1) : t + 1], log_mat[t]
    ok = (np.isfinite(win).sum(axis=0) >= min_periods) & np.isfinite(cur)
    out = np.full(log_mat.shape[1], np.nan, dtype=np.float64)
    if not ok.any():
        return out
    sub = win[:, ok]
    med = np.nanmedian(sub, axis=0)
    denom = 1.4826 * np.nanmedian(np.abs(sub - med[None, :]), axis=0)
    zero_m = denom < 1e-8
    if zero_m.any():
        denom[zero_m] = np.maximum((np.nanpercentile(sub[:, zero_m], 75, axis=0) - np.nanpercentile(sub[:, zero_m], 25, axis=0)) / 1.349, 1e-6)
    out[ok] = (cur[ok] - med) / np.maximum(denom, 1e-6)
    return out


def _weighted_blend(arrs: Sequence[np.ndarray], weights: Sequence[float]) -> np.ndarray:
    acc, wsum = np.zeros(arrs[0].shape[0], dtype=np.float64), np.zeros(arrs[0].shape[0], dtype=np.float64)
    for a, w in zip(arrs, weights):
        fin = np.isfinite(a)
        acc += np.where(fin, a * w, 0.0)
        wsum += np.where(fin, w, 0.0)
    return np.where(wsum >= 0.45, acc / np.maximum(wsum, 1e-9), np.nan)


def classify_crowding_state(
    p750: Optional[float], p120: Optional[float], s_dual: Optional[float], z_mad: Optional[float], s242: Optional[float] = None
) -> str:
    if z_mad is not None and s_dual is not None and z_mad >= 1.5 and s_dual >= 82.0:
        return STATE_TRUE_HOT
    if z_mad is not None and p750 is not None and z_mad <= -1.5 and p750 <= 20.0:
        return STATE_TRUE_COLD
    if p750 is not None and p750 > 20.0 and ((p120 is not None and p120 <= 15.0) or (s242 is not None and s242 < 20.0)):
        return STATE_HIGH_COOLING
    return STATE_NORMAL


def evaluate_ex_top1_gate(
    *, amv_peer_pct: Optional[float] = None, crowd_state: str = STATE_NORMAL,
    flow_main_1d: Optional[float] = None, flow_main_ex_top1_1d: Optional[float] = None,
    flow_main_inflow_ratio: Optional[float] = None, flow_main_ex_top1_3d: Optional[float] = None,
    top1_flow_wan: Optional[float] = None, flow_calc_1d: Optional[float] = None,
    flow_calc_ex_top1_1d: Optional[float] = None, flow_calc_inflow_ratio: Optional[float] = None,
    flow_calc_ex_top1_3d: Optional[float] = None,
) -> Dict[str, Any]:
    if flow_main_ex_top1_1d is None and flow_main_1d is not None and top1_flow_wan is not None:
        flow_main_ex_top1_1d = float(flow_main_1d) - float(top1_flow_wan)
    if (flow_main_1d is not None and math.isfinite(float(flow_main_1d))
            and flow_main_ex_top1_1d is not None and math.isfinite(float(flow_main_ex_top1_1d))):
        fm1, ex1 = float(flow_main_1d), float(flow_main_ex_top1_1d)
        rat = float(flow_main_inflow_ratio) if (flow_main_inflow_ratio is not None and math.isfinite(float(flow_main_inflow_ratio))) else None
        ex3 = float(flow_main_ex_top1_3d) if (flow_main_ex_top1_3d is not None and math.isfinite(float(flow_main_ex_top1_3d))) else ex1
        tot_pos, top1_w = (fm1 > 0.0), (fm1 - ex1)
        top1_sh = round(top1_w / fm1 * 100.0, 1) if (fm1 > 0.0 and top1_w > 0.0) else None
        ex_pass, trap = bool(ex1 > 0.0 and rat is not None and rat >= 0.40), bool(tot_pos and ex1 <= 0.0)
        src, ex1_yi, ex3_yi, raw_ex1 = "L2", round(ex1 / 10000.0, 2), round(ex3 / 10000.0, 2), round(ex1, 2)
    elif flow_calc_ex_top1_1d is not None and math.isfinite(float(flow_calc_ex_top1_1d)):
        ex1 = float(flow_calc_ex_top1_1d)
        rat = float(flow_calc_inflow_ratio) if (flow_calc_inflow_ratio is not None and math.isfinite(float(flow_calc_inflow_ratio))) else None
        ex3 = float(flow_calc_ex_top1_3d) if (flow_calc_ex_top1_3d is not None and math.isfinite(float(flow_calc_ex_top1_3d))) else ex1
        tot_pos = bool(flow_calc_1d is not None and math.isfinite(float(flow_calc_1d)) and float(flow_calc_1d) > 0.0)
        top1_y = (float(flow_calc_1d) - ex1) if (flow_calc_1d is not None and math.isfinite(float(flow_calc_1d))) else None
        top1_sh = round(top1_y / float(flow_calc_1d) * 100.0, 1) if (top1_y is not None and flow_calc_1d and float(flow_calc_1d) > 0 and top1_y > 0) else None
        ex_pass, trap = bool(ex1 > 0.0 and rat is not None and rat >= 0.45), bool(tot_pos and ex1 <= 0.0)
        src, ex1_yi, ex3_yi, raw_ex1 = "OHLCV代理", round(ex1 / 1e8, 2), round(ex3 / 1e8, 2), round(ex1 / 1e4, 2)
    else:
        return {
            "flow_source": "", "ex_top1_wan": None, "ex_top1_yi": None, "ex_top1_3d_yi": None,
            "inflow_ratio": None, "inflow_breadth_pct": None, "top1_share_pct": None,
            "ex_top1_pass": False, "ex_top1_3d_pass": False,
            "single_leader_trap": False, "is_single_leader_trap": False, "is_golden_zone": False,
        }
    golden = bool(amv_peer_pct is not None and math.isfinite(float(amv_peer_pct)) and float(amv_peer_pct) >= 75.0 and crowd_state != STATE_TRUE_HOT and ex_pass)
    return {
        "flow_source": src, "ex_top1_wan": raw_ex1, "ex_top1_yi": ex1_yi, "ex_top1_3d_yi": ex3_yi,
        "inflow_ratio": round(rat, 4) if rat is not None else None,
        "inflow_breadth_pct": round(rat * 100.0, 1) if rat is not None else None,
        "top1_share_pct": top1_sh, "ex_top1_pass": ex_pass, "ex_top1_3d_pass": bool(ex3 > 0.0),
        "single_leader_trap": trap, "is_single_leader_trap": trap, "is_golden_zone": golden,
    }


def _eval_crowding_at_indices(amt_share: np.ndarray, turnover: np.ndarray, amv_share: np.ndarray, vol20: np.ndarray, t_indices: Sequence[int]) -> Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, List[str]]]:
    eps = 1e-6
    log_amt = np.where(np.isfinite(amt_share) & (amt_share >= 0.0), np.log(np.maximum(amt_share, 0.0) + eps), np.nan)
    log_turn = np.where(np.isfinite(turnover) & (turnover >= 0.0), np.log(np.maximum(turnover, 0.0) + eps), np.nan)
    log_amv = np.where(np.isfinite(amv_share) & (amv_share >= 0.0), np.log(np.maximum(amv_share, 0.0) + eps), np.nan)
    S, out = amt_share.shape[1], {}
    for t in t_indices:
        p750 = _weighted_blend([_pct_at_row(x, t, 750, 200) for x in (amt_share, turnover, amv_share, vol20)], FEAT_WEIGHTS)
        p120 = _weighted_blend([_pct_at_row(x, t, 120, 60) for x in (amt_share, turnover, amv_share, vol20)], FEAT_WEIGHTS)
        s242 = _weighted_blend([_pct_at_row(x, t, 242, 60) for x in (amt_share, turnover, amv_share, vol20)], FEAT_WEIGHTS)
        s_dual = np.where(np.isfinite(p750) & np.isfinite(p120), 0.65 * p750 + 0.35 * p120, np.where(np.isfinite(p120), p120, np.nan))
        z_mad = _weighted_blend([_mad_z_at_row(x, t, 750, 200) for x in (log_amt, log_turn, log_amv)], ZMAD_WEIGHTS)
        states = [
            classify_crowding_state(
                round(float(p750[j]), 1) if np.isfinite(p750[j]) else None,
                round(float(p120[j]), 1) if np.isfinite(p120[j]) else None,
                round(float(s_dual[j]), 1) if np.isfinite(s_dual[j]) else None,
                round(float(z_mad[j]), 2) if np.isfinite(z_mad[j]) else None,
                round(float(s242[j]), 1) if np.isfinite(s242[j]) else None,
            ) for j in range(S)
        ]
        out[t] = (p750, p120, s_dual, z_mad, s242, states)
    return out


def compute_v3_matrices(conn: Any, ds: str, codes: Sequence[str], trail_eval_days: int = 1, owner: Any = None) -> Dict[str, Any]:
    """严格截断 <= ds：长窗 780 日仅拉 5 列极速构建水位矩阵，去首位 6 列仅拉末尾窗口。"""
    dates = list(reversed(_store._window_dates(conn, ds, 780 + max(0, trail_eval_days - 1), owner=owner)))
    if not dates or dates[-1] != ds or not codes:
        return {"dates": dates, "codes": list(codes), "eval": {}, "flow": {}}
    code_list = list(dict.fromkeys(codes))
    c_to_j, d_to_i = {c: j for j, c in enumerate(code_list)}, {d: i for i, d in enumerate(dates)}
    D, S = len(dates), len(code_list)
    small_q = S <= 80

    amv_sh = np.full((D, S), np.nan, dtype=np.float64)
    sd_sql = "SELECT date, code, share FROM sector_daily WHERE date>=? AND date<=? AND level IN ('L2','L3','CONCEPT')"
    sd_params: List[Any] = [dates[0], ds]
    if small_q:
        sd_sql += f" AND code IN ({','.join('?' * S)})"
        sd_params.extend(code_list)
    for dt, cd, sh in _raw_rows(conn, sd_sql, sd_params):
        if sh is not None and (ti := d_to_i.get(dt)) is not None and (sj := c_to_j.get(cd)) is not None:
            amv_sh[ti, sj] = sh * 100.0

    bf_cols = _table_cols(conn, "board_flow")
    c_amt = "amt" if "amt" in bf_cols else "NULL"
    c_trn = "float_turnover" if "float_turnover" in bf_cols else "NULL"
    bf_sql = f"SELECT date, board_code, pct, {c_amt}, {c_trn} FROM board_flow WHERE date>=? AND date<=?"
    bf_params: List[Any] = [dates[0], ds]
    if small_q:
        q_codes = ["ALL", *code_list]
        bf_sql += f" AND board_code IN ({','.join('?' * len(q_codes))})"
        bf_params.extend(q_codes)

    pct_m, amt_m, turn_m = (np.full((D, S), np.nan, dtype=np.float64) for _ in range(3))
    mkt_amt, has_all_amt = np.zeros(D, dtype=np.float64), np.zeros(D, dtype=bool)
    for dt, bc, pct_v, amt_v, turn_v in _raw_rows(conn, bf_sql, bf_params):
        ti = d_to_i.get(dt)
        if ti is None:
            continue
        if bc == "ALL" and amt_v is not None and amt_v > 0:
            mkt_amt[ti], has_all_amt[ti] = amt_v, True
        sj = c_to_j.get(bc)
        if sj is not None:
            if pct_v is not None:
                pct_m[ti, sj] = pct_v
            if amt_v is not None and amt_v > 0:
                amt_m[ti, sj] = amt_v
            if turn_v is not None:
                turn_m[ti, sj] = turn_v

    f_tail_lo = max(0, D - max(5, trail_eval_days + 3))
    flow_rows: Dict[int, Dict[str, Dict[str, Optional[float]]]] = {i: {} for i in range(f_tail_lo, D)}
    fl_want = ("flow_main", "flow_main_ex_top1", "flow_main_inflow_ratio", "flow_calc", "flow_calc_ex_top1", "flow_calc_inflow_ratio")
    fl_sel = ", ".join(c if c in bf_cols else "NULL" for c in fl_want)
    fl_sql = f"SELECT date, board_code, {fl_sel} FROM board_flow WHERE date>=? AND date<=?"
    fl_params: List[Any] = [dates[f_tail_lo], ds]
    if small_q:
        fl_sql += f" AND board_code IN ({','.join('?' * S)})"
        fl_params.extend(code_list)
    for dt, bc, fm_v, fme_v, fmr_v, fc_v, fce_v, fcr_v in _raw_rows(conn, fl_sql, fl_params):
        if (ti := d_to_i.get(dt)) in flow_rows and bc in c_to_j:
            flow_rows[ti][bc] = {
                "flow_main": fm_v, "flow_main_ex_top1": fme_v, "flow_main_inflow_ratio": fmr_v,
                "flow_calc": fc_v, "flow_calc_ex_top1": fce_v, "flow_calc_inflow_ratio": fcr_v,
            }

    fallback_mkt = np.nansum(np.where(np.isfinite(amt_m), amt_m, 0.0), axis=1)
    eff_mkt = np.where(has_all_amt & (mkt_amt > 0), mkt_amt, fallback_mkt)
    amt_share = np.where((eff_mkt[:, None] > 0) & np.isfinite(amt_m), amt_m / eff_mkt[:, None] * 100.0, np.nan)
    t_eval = list(range(max(0, D - trail_eval_days), D))
    vol20 = _rolling_vol20_at_indices(pct_m, t_eval, min_periods=15)
    return {"dates": dates, "codes": code_list, "c_to_j": c_to_j, "eval": _eval_crowding_at_indices(amt_share, turn_m, amv_sh, vol20, t_eval), "flow": flow_rows}


def build_board_v3_map(
    ctx: Any, conn: Any, ds: str, codes: Iterable[str], amv_peer_map: Optional[Dict[str, Optional[float]]] = None, owner: Any = None
) -> Dict[str, Dict[str, Any]]:
    code_list = sorted({str(c) for c in codes if c and c != "ALL"})
    if not ds or not code_list:
        return {}
    lock, stamp, postclose = _store._cache_lock(owner), _store._db_stamp(conn, owner=owner), _store._is_postclose(ctx)
    dk = f"{len(code_list)}_{hashlib.sha1(','.join(code_list).encode('utf-8')).hexdigest()[:16]}"
    ck = _store._cache_key(ctx, ("v3_snap", ds, dk, stamp))
    base = _store._cache_get(_V3_SNAP_CACHE, ck, lock)
    if base is None and postclose and len(code_list) > 80:
        base = _store._disk_cache_get(ctx, _V3_DISK_NAME, dk, ds, stamp)
        if base is not None:
            _store._cache_put(_V3_SNAP_CACHE, ck, base, lock, _CACHE_MAX)
    if base is None:
        mats = compute_v3_matrices(conn, ds, code_list, trail_eval_days=1, owner=owner)
        if not mats["dates"]:
            return {}
        t_last = len(mats["dates"]) - 1
        p750, p120, s_dual, z_mad, s242, states = mats["eval"][t_last]
        fl_map = mats["flow"]
        lo3 = max(min(fl_map.keys(), default=t_last), t_last - 2)
        base = {}
        for j, bc in enumerate(mats["codes"]):
            f_cur = (fl_map.get(t_last) or {}).get(bc) or {}
            fm_ex3 = [v for ti in range(lo3, t_last + 1) if (v := ((fl_map.get(ti) or {}).get(bc) or {}).get("flow_main_ex_top1")) is not None]
            fc_ex3 = [v for ti in range(lo3, t_last + 1) if (v := ((fl_map.get(ti) or {}).get(bc) or {}).get("flow_calc_ex_top1")) is not None]
            st = states[j]
            base[bc] = {
                "p750": round(float(p750[j]), 1) if np.isfinite(p750[j]) else None,
                "p120": round(float(p120[j]), 1) if np.isfinite(p120[j]) else None,
                "s242": round(float(s242[j]), 1) if np.isfinite(s242[j]) else None,
                "s_dual": round(float(s_dual[j]), 1) if np.isfinite(s_dual[j]) else None,
                "z_mad": round(float(z_mad[j]), 2) if np.isfinite(z_mad[j]) else None,
                "crowd_state": st, "crowd_state_cn": STATE_LABELS.get(st, "常规"), "crowd_state_tip": STATE_TIPS.get(st, ""),
                "_f_cur": f_cur, "_fm_ex3": sum(fm_ex3) if fm_ex3 else None, "_fc_ex3": sum(fc_ex3) if fc_ex3 else None,
            }
        _store._cache_put(_V3_SNAP_CACHE, ck, base, lock, _CACHE_MAX)
        if postclose and len(code_list) > 80:
            _store._disk_cache_put(ctx, _V3_DISK_NAME, dk, ds, stamp, base, bool)

    peer, out = amv_peer_map or {}, {}
    for bc in code_list:
        if (item := base.get(bc)) is None: continue
        fc = item["_f_cur"]
        gate = evaluate_ex_top1_gate(
            amv_peer_pct=peer.get(bc), crowd_state=item["crowd_state"],
            flow_main_1d=fc.get("flow_main"), flow_main_ex_top1_1d=fc.get("flow_main_ex_top1"),
            flow_main_inflow_ratio=fc.get("flow_main_inflow_ratio"), flow_main_ex_top1_3d=item["_fm_ex3"],
            flow_calc_1d=fc.get("flow_calc"), flow_calc_ex_top1_1d=fc.get("flow_calc_ex_top1"),
            flow_calc_inflow_ratio=fc.get("flow_calc_inflow_ratio"), flow_calc_ex_top1_3d=item["_fc_ex3"],
        )
        out[bc] = {k: v for k, v in item.items() if not k.startswith("_")}
        out[bc]["amv_peer_pct"] = round(float(peer[bc]), 1) if (bc in peer and peer[bc] is not None) else None
        out[bc].update(gate)
    return out

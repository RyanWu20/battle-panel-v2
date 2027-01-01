# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.10 — Causal T+1 Exit & Risk-Control Rules Engine (`exit_rules.py`, <= 600 lines).

Implements the 6 empirically verified A-share PIT exit & risk-control rules (`2-Group x 3-Rule`, max 1 per group):
- Group A (`shield`, 止损护盾): `stop_atr2`, `stop_struct35`, `trail_atr3`
- Group B (`protect`, 止盈避险): `trend_st2`, `tp_climax`, `circuit_amv_bear`

Execution physics (zero intraday high/low fill hindsight):
- Signal observed at day `t` close -> Buy at `u_in = t + 1` open;
- Hold observation at day `d = u_in + k` (`0 <= k < H`) close -> Sell at `d + 1` open (`nxt_sellable[d + 1]`),
  strictly enforcing A-share `T+1` (`u_out >= u_in + 1`) and limit-down / suspension delay;
- Per-trade excess return uses matched-duration benchmark `bm(u_in -> u_out)` (`tau = 1..25`) to eliminate
  bull/bear benchmark horizon-mismatch mirage.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_playbooks = _load_sibling(__file__, __package__ or "", "factor", "selection_playbooks")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")

EXIT_SCHEMA_VER = "exit_v110_2"
MAX_BM_TAU = 45
_EXIT_CTX_CACHE = TTLCache(max_size=6)
_BM_DUR_CACHE = TTLCache(max_size=6)

EXIT_GROUP_SPECS: Tuple[Dict[str, str], ...] = (
    {"id": "shield", "title": "止损护盾", "cap_hint": "最多选 1 项", "desc": "截断破位深套，守住单笔本金底线"},
    {"id": "protect", "title": "止盈避险", "cap_hint": "最多选 1 项", "desc": "主升顺势护航、高位放量兑现与大盘转空撤退"},
)

EXIT_RULE_SPECS: Tuple[Dict[str, str], ...] = (
    {
        "exit_id": "stop_atr2",
        "group": "shield",
        "name": "2倍ATR硬止损",
        "short_name": "2倍ATR止损",
        "note": "买入后收盘跌破开仓价 2 倍真实波幅，次日开盘止损",
    },
    {
        "exit_id": "stop_struct35",
        "group": "shield",
        "name": "破35日结构底",
        "short_name": "破35日结构底",
        "note": "收盘跌穿前 35 个交易日最低下影支撑位，结构走坏离场",
    },
    {
        "exit_id": "trail_atr3",
        "group": "shield",
        "name": "3倍ATR移动吊灯",
        "short_name": "3倍ATR吊灯",
        "note": "保护线随持仓收盘新高上移，回撤达 3 倍真实波幅落袋",
    },
    {
        "exit_id": "trend_st2",
        "group": "protect",
        "name": "双日破快线护航",
        "short_name": "双日破快线",
        "note": "持仓满 2 天后连续两日收盘跌破双线快线，趋势走弱离场",
    },
    {
        "exit_id": "tp_climax",
        "group": "protect",
        "name": "高位巨量见顶",
        "short_name": "高位巨量见顶",
        "note": "冲高段爆 1.8 倍量长上影、大阴反包或炸板回落，次日兑现",
    },
    {
        "exit_id": "circuit_amv_bear",
        "group": "protect",
        "name": "AMV转空避险",
        "short_name": "AMV转空避险",
        "note": "非空头日进场后遇全市场活跃市值掉入空头区，次日撤退避险",
    },
)

EXIT_RULE_IDS: Tuple[str, ...] = tuple(r["exit_id"] for r in EXIT_RULE_SPECS)
EXIT_RULE_MAP: Dict[str, Dict[str, str]] = {r["exit_id"]: r for r in EXIT_RULE_SPECS}
EXIT_RULE_NAMES: Dict[str, str] = {r["exit_id"]: r["name"] for r in EXIT_RULE_SPECS}


def get_exit_catalog() -> Dict[str, Any]:
    return {"groups": [dict(g) for g in EXIT_GROUP_SPECS], "rules": [dict(r) for r in EXIT_RULE_SPECS]}


def normalize_exit_rules(raw_exits: Optional[Iterable[Any]]) -> List[str]:
    """Canonicalize exit selection enforcing `<= 1 shield` + `<= 1 protect` in deterministic `[shield, protect]` order."""
    if not raw_exits:
        return []
    by_grp: Dict[str, str] = {}
    for item in raw_exits:
        eid = str(item or "").strip()
        spec = EXIT_RULE_MAP.get(eid)
        if spec is not None:
            by_grp[spec["group"]] = eid
    return [by_grp[g["id"]] for g in EXIT_GROUP_SPECS if g["id"] in by_grp]


def precompute_matched_benchmarks(
    cube: Dict[str, Any],
    bench_univ: Optional[np.ndarray] = None,
    *,
    max_tau: int = MAX_BM_TAU,
    data_dir: Optional[Any] = None,
) -> np.ndarray:
    """Precompute `[T, max_tau + 1]` equal-weighted matched-duration benchmark returns `bm(t+1 -> t+1+tau)`."""
    t_len, n_len = cube["open_prices"].shape
    is_custom = bench_univ is not None
    bkey = (cube.get("cache_scope"), cube["cutoff_d8"], bool(cube.get("is_replay")), t_len, n_len, int(max_tau))
    if not is_custom and (hit := _BM_DUR_CACHE.get(bkey, ttl=3600.0)) is not None:
        return hit

    npz_fp = None
    if not is_custom and not cube.get("is_replay") and data_dir is not None:
        npz_fp = Path(data_dir) / "cache" / f"bm_dur_{EXIT_SCHEMA_VER}_{cube['cutoff_d8']}_{t_len}_{n_len}_{int(max_tau)}.npz"
        try:
            if npz_fp.is_file():
                with np.load(npz_fp, allow_pickle=False) as z:
                    bm_arr = z["bm_dur"]
                    if str(z["schema_ver"][0]) == EXIT_SCHEMA_VER and bm_arr.shape == (t_len, int(max_tau) + 1):
                        _BM_DUR_CACHE.set(bkey, bm_arr)
                        return bm_arr
        except Exception:
            pass

    bm_univ = bench_univ if bench_univ is not None else cube["universe_mask"]
    bm_dur = np.zeros((t_len, int(max_tau) + 1), dtype=np.float64)
    j_all = np.arange(n_len)[None, :]
    for tau in range(1, int(max_tau) + 1):
        ve_tau = max(0, t_len - tau - 1)
        if ve_tau <= 0:
            continue
        t_grid = np.arange(ve_tau)[:, None]
        raw_bm = _rm.reanchored_open_return(cube, t_grid + 1, t_grid + 1 + tau, j_all)
        pool = bm_univ[:ve_tau] & np.isfinite(raw_bm)
        cnt = np.sum(pool, axis=1)
        tot = np.sum(np.where(pool, raw_bm, 0.0), axis=1)
        ok = cnt >= 1
        bm_dur[:ve_tau, tau][ok] = tot[ok] / cnt[ok]

    if not is_custom:
        _BM_DUR_CACHE.set(bkey, bm_dur)
        if npz_fp is not None:
            with contextlib.suppress(Exception):
                npz_fp.parent.mkdir(parents=True, exist_ok=True)
                tmp_fp = npz_fp.with_name(f"{npz_fp.stem}.{os.getpid()}.tmp.npz")
                np.savez(tmp_fp, schema_ver=np.array([EXIT_SCHEMA_VER], dtype="U20"), bm_dur=bm_dur)
                os.replace(tmp_fp, npz_fp)
    return bm_dur


def get_or_build_exit_context(ctx: Any, cube: Dict[str, Any], tape: Dict[str, Any]) -> Dict[str, Any]:
    """Build & cache strictly forward-causal `[T_ev, N]` daily close indicator arrays for all 6 exit rules."""
    codes, dates_ev = list(cube["codes"]), list(cube["dates"])
    t_ev, n_len = len(dates_ev), len(codes)
    eff_d8, in_rep = str(cube["cutoff_d8"]), bool(cube.get("is_replay"))
    st3_raw = tape.get("amv_state3")
    st3 = np.asarray(st3_raw, dtype="U4") if (st3_raw is not None and len(st3_raw) == t_ev) else np.full(t_ev, "震", dtype="U4")
    nxt_sell = _rm.build_next_sellable_idx(cube["can_sell_open"])
    ekey = (str(getattr(ctx, "data_dir", "")), EXIT_SCHEMA_VER, cube.get("cache_scope"), eff_d8, t_ev, n_len)
    if (hit := _EXIT_CTX_CACHE.get(ekey, ttl=3600.0)) is not None:
        return {**hit, "amv_state3": st3, "nxt_sellable": nxt_sell}

    data_dir = getattr(ctx, "data_dir", None)
    npz_fp = (Path(data_dir) / "cache" / f"exit_ctx_{eff_d8}_{t_ev}_{n_len}.npz") if (data_dir and not in_rep and n_len >= 500) else None
    if npz_fp is not None and npz_fp.is_file():
        with contextlib.suppress(Exception), np.load(npz_fp, allow_pickle=False) as z:
            if str(z["schema_ver"][0]) == EXIT_SCHEMA_VER and list(z["codes"].tolist()) == codes and list(z["dates"].tolist()) == dates_ev:
                base = {
                    k: z[k]
                    for k in ("o_ev", "h_ev", "l_ev", "c_ev", "atr14_ev", "p35_low_ev", "ll35_incl_last", "llv20_ev", "st_t1_ev")
                }
                base["traded_ev"] = np.unpackbits(z["traded_pk"], axis=1)[:, :n_len].astype(bool)
                base["climax_ev"] = np.unpackbits(z["climax_pk"], axis=1)[:, :n_len].astype(bool)
                _EXIT_CTX_CACHE.set(ekey, base)
                return {**base, "amv_state3": st3, "nxt_sellable": nxt_sell}

    ob = _playbooks.load_eval_ohlcv_with_warmup(ctx, cube, warmup_bars=125)
    o_q, h_q, l_q, c_q, v_m = ob["o_q"], ob["h_q"], ob["l_q"], ob["c_q"], ob["v_m"]
    traded, sl_ev = ob["traded"], ob["sl_ev"]
    t_all = c_q.shape[0]

    prev_c = np.vstack([np.full((1, n_len), np.nan), c_q[:-1]])
    prev_o = np.vstack([np.full((1, n_len), np.nan), o_q[:-1]])
    tr_raw = np.where(
        np.isfinite(prev_c),
        np.maximum(h_q - l_q, np.maximum(np.abs(h_q - prev_c), np.abs(l_q - prev_c))),
        h_q - l_q,
    )
    atr14 = _playbooks._sma_cn_2d(np.where(traded, tr_raw, np.nan), 14, 1)
    atr14 = np.where(np.isfinite(atr14) & (atr14 > 0), atr14, np.maximum(c_q * 0.025, 1e-4))

    l_act = np.where(traded, l_q, np.nan)
    ll35_incl = _playbooks._roll_extrema_2d(l_act, 35, False)
    prior_35d_low = np.vstack([np.full((1, n_len), np.nan), ll35_incl[:-1]])
    llv20 = _playbooks._roll_extrema_2d(l_act, 20, False)

    st_t1 = _playbooks._ema_2d(_playbooks._ema_2d(c_q, 10), 10)
    vm20 = _store._rolling_mean_2d(np.where(traded, v_m, np.nan), 20)

    rng = np.maximum(h_q - l_q, np.maximum(c_q * 1e-3, 1e-6))
    up_wick = (h_q - np.maximum(o_q, c_q)) / rng
    long_upper = (h_q > l_q * 1.015) & (up_wick >= 0.48) & (c_q <= o_q * 1.005)
    pct = np.where(prev_c > 0, c_q / np.maximum(prev_c, 1e-8) - 1.0, 0.0)
    bear_engulf = np.isfinite(prev_o) & np.isfinite(prev_c) & (c_q < prev_o) & (o_q >= prev_c * 0.998) & (pct <= -0.03)
    lim_v = np.array([0.195 if str(c)[:2] in ("30", "68") else 0.096 for c in codes], dtype=np.float64)
    zhaban = (prev_c > 0) & (h_q >= prev_c * (1.0 + lim_v[None, :])) & (c_q <= h_q * 0.968)
    climax_bar = traded & np.isfinite(vm20) & (vm20 > 0) & (v_m >= 1.8 * vm20) & (long_upper | bear_engulf | zhaban)

    base = {
        "o_ev": o_q[sl_ev],
        "h_ev": h_q[sl_ev],
        "l_ev": l_q[sl_ev],
        "c_ev": c_q[sl_ev],
        "traded_ev": traded[sl_ev],
        "atr14_ev": atr14[sl_ev],
        "p35_low_ev": prior_35d_low[sl_ev],
        "ll35_incl_last": ll35_incl[t_all - 1] if t_all > 0 else np.full(n_len, np.nan),
        "llv20_ev": llv20[sl_ev],
        "st_t1_ev": st_t1[sl_ev],
        "climax_ev": climax_bar[sl_ev],
    }
    if npz_fp is not None:
        with contextlib.suppress(Exception):
            npz_fp.parent.mkdir(parents=True, exist_ok=True)
            tmp_fp = npz_fp.with_name(f"{npz_fp.stem}.{os.getpid()}.tmp.npz")
            np.savez(
                tmp_fp,
                schema_ver=np.array([EXIT_SCHEMA_VER], dtype="U20"),
                codes=np.array(codes, dtype="U12"),
                dates=np.array(dates_ev, dtype="U8"),
                o_ev=base["o_ev"], h_ev=base["h_ev"], l_ev=base["l_ev"], c_ev=base["c_ev"],
                atr14_ev=base["atr14_ev"], p35_low_ev=base["p35_low_ev"], ll35_incl_last=base["ll35_incl_last"],
                llv20_ev=base["llv20_ev"], st_t1_ev=base["st_t1_ev"],
                traded_pk=np.packbits(base["traded_ev"].astype(np.uint8), axis=1),
                climax_pk=np.packbits(base["climax_ev"].astype(np.uint8), axis=1),
            )
            os.replace(tmp_fp, npz_fp)
    _EXIT_CTX_CACHE.set(ekey, base)
    return {**base, "amv_state3": st3, "nxt_sellable": nxt_sell}


def build_exit_u_out_matrix(
    exit_ctx: Dict[str, Any],
    candidate_mask: np.ndarray,
    pre: Dict[str, Any],
    horizon_days: int,
    selected_exits: Sequence[str],
    *,
    delay_bars: int = 0,
) -> Tuple[np.ndarray, np.ndarray]:
    """Vectorized H-step causal simulator returning `(u_out_mat, early_trig_mask)` (`u_out >= u_in + 1` strictly)."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    u_out_mat = pre["u_acts"][h].copy()
    early_mask = np.zeros_like(candidate_mask, dtype=bool)
    clean_exits = normalize_exit_rules(selected_exits)
    ve = int(pre["valid_t_end_by_h"][h])
    if not clean_exits or ve <= 0 or not np.any(candidate_mask[:ve]):
        return u_out_mat, early_mask

    eset = set(clean_exits)
    ts_idx, js_idx = np.nonzero(candidate_mask[:ve])
    m_cnt = len(ts_idx)
    u_in = ts_idx + 1

    o_ev, h_ev, c_ev = exit_ctx["o_ev"], exit_ctx["h_ev"], exit_ctx["c_ev"]
    tr_ev, atr_ev = exit_ctx["traded_ev"], exit_ctx["atr14_ev"]
    p35_ev, ll20_ev = exit_ctx["p35_low_ev"], exit_ctx["llv20_ev"]
    st_ev, clx_ev = exit_ctx["st_t1_ev"], exit_ctx["climax_ev"]
    st3, nxt_s = exit_ctx["amv_state3"], exit_ctx["nxt_sellable"]

    o_in = np.where(np.isfinite(o_ev[u_in, js_idx]) & (o_ev[u_in, js_idx] > 0), o_ev[u_in, js_idx], c_ev[ts_idx, js_idx])
    atr_sig = atr_ev[ts_idx, js_idx]
    amv_non_bear_entry = st3[ts_idx] != "空"
    run_max_c = np.where(tr_ev[u_in, js_idx] & np.isfinite(c_ev[u_in, js_idx]), c_ev[u_in, js_idx], -np.inf)
    d_trig = np.full(m_cnt, -1, dtype=np.int32)

    for k in range(h):
        alive = d_trig < 0
        if not np.any(alive):
            break
        d = u_in + k
        c_d = c_ev[d, js_idx]
        tr_d = tr_ev[d, js_idx] & np.isfinite(c_d)
        if k >= 1:
            run_max_c = np.where(tr_d & (c_d > run_max_c), c_d, run_max_c)

        hit = np.zeros(m_cnt, dtype=bool)
        if "stop_atr2" in eset:
            hit |= tr_d & (c_d <= o_in - 2.0 * atr_sig)
        if "stop_struct35" in eset:
            p35_d = p35_ev[d, js_idx]
            hit |= tr_d & np.isfinite(p35_d) & (c_d < p35_d)
        if "trail_atr3" in eset and k >= 1:
            hit |= tr_d & np.isfinite(run_max_c) & (c_d <= run_max_c - 3.0 * atr_ev[d, js_idx])
        if "trend_st2" in eset and k >= 2:
            c_prev = c_ev[d - 1, js_idx]
            st_d, st_prev = st_ev[d, js_idx], st_ev[d - 1, js_idx]
            hit |= (
                tr_d & tr_ev[d - 1, js_idx] & np.isfinite(c_prev)
                & np.isfinite(st_d) & np.isfinite(st_prev)
                & (c_d < st_d) & (c_prev < st_prev)
            )
        if "tp_climax" in eset:
            ll20_d = ll20_ev[d, js_idx]
            high_zone = (
                (np.isfinite(ll20_d) & (ll20_d > 0) & ((c_d / np.maximum(ll20_d, 1e-8) - 1.0) >= 0.12))
                | ((o_in > 0) & ((h_ev[d, js_idx] / np.maximum(o_in, 1e-8) - 1.0) >= 0.08))
            )
            hit |= clx_ev[d, js_idx] & high_zone
        if "circuit_amv_bear" in eset:
            hit |= amv_non_bear_entry & (st3[d] == "空")

        newly = alive & hit
        if np.any(newly):
            d_trig[newly] = d[newly]

    u_fix = pre["u_acts"][h][ts_idx, js_idx]
    trig = d_trig >= 0
    if np.any(trig):
        dly = max(0, int(delay_bars))
        t_max_idx = o_ev.shape[0] - 1
        if dly > 0:
            u_nom = np.minimum(t_max_idx, d_trig + 1 + dly)
            u_dyn = nxt_s[u_nom, js_idx]
            u_eff = np.where(trig, np.maximum(u_in + 1, u_dyn), u_fix)
            u_out_mat[ts_idx, js_idx] = u_eff
            early_mask[ts_idx, js_idx] = trig
        else:
            u_nom = np.minimum(u_in + h, d_trig + 1)
            u_dyn = np.minimum(u_fix, nxt_s[u_nom, js_idx])
            u_eff = np.where(trig, np.maximum(u_in + 1, u_dyn), u_fix)
            u_out_mat[ts_idx, js_idx] = u_eff
            early_mask[ts_idx, js_idx] = u_eff < u_fix
    return u_out_mat, early_mask


def _payoff_ratio(net_arr: np.ndarray) -> float:
    fin = net_arr[np.isfinite(net_arr)]
    wins, losses = fin[fin > 0.0], fin[fin < 0.0]
    if len(wins) == 0 or len(losses) == 0:
        return 2.5 if len(wins) > 0 else 0.0
    return round(float(np.mean(wins) / max(abs(float(np.mean(losses))), 1e-4)), 2)


def compute_exit_ablation(
    cube: Dict[str, Any],
    pre: Dict[str, Any],
    bm_dur: np.ndarray,
    kept_mask: np.ndarray,
    day_mask: np.ndarray,
    horizon_days: int,
    u_out_mat: np.ndarray,
    early_trig_mask: np.ndarray,
    *,
    extra_cost_rt: float = 0.0,
) -> Dict[str, Any]:
    """Side-by-side fixed-H vs dynamic-exit diagnostics on the exact same `N_k` kept entries (`Δn == 0`)."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    t_len = len(cube["dates"])
    ve = int(pre["valid_t_end_by_h"][h])
    eff = kept_mask[:ve] & day_mask[:ve, None]
    n_k = int(np.sum(eff))
    if n_k == 0:
        return {
            "n": 0, "fixed_hold_days": float(h), "avg_hold_days": float(h),
            "early_exit_count": 0, "early_exit_rate_pct": 0.0,
            "fixed_ex_h_pct": 0.0, "exit_ex_h_pct": 0.0, "net_exit_lift_pct": 0.0,
            "fixed_payoff": 0.0, "exit_payoff": 0.0, "fixed_bps_per_day": 0.0, "exit_bps_per_day": 0.0,
            "fixed_mtm_dd_pct": 0.0, "exit_mtm_dd_pct": 0.0, "dd_cut_pct": 0.0, "dd_cut_rel": 0.0,
            "fixed_invested_pct": 0.0, "avg_invested_pct": 0.0, "invested_keep_ratio": 1.0,
            "fixed_calmar_1x": 0.0, "exit_calmar_1x": 0.0, "calmar_delta": 0.0, "cash_dilution_warn": False,
            "save_count": 0, "save3_pct": 0.0, "save3_of_early_pct": 0.0,
            "regret_count": 0, "regret5_pct": 0.0, "regret5_of_early_pct": 0.0,
        }

    ts_idx, js_idx = np.nonzero(eff)
    ext = float(extra_cost_rt)
    u_in = ts_idx + 1
    u_fix = pre["u_acts"][h][ts_idx, js_idx]
    u_dyn = u_out_mat[ts_idx, js_idx]
    hold_fix = np.maximum(1, u_fix - u_in)
    hold_dyn = np.maximum(1, u_dyn - u_in)
    early = early_trig_mask[ts_idx, js_idx] | (u_dyn < u_fix)
    early_cnt = int(np.sum(early))

    net_fix = pre["net_mats"][h][ts_idx, js_idx] - ext
    max_tau = bm_dur.shape[1] - 1
    tau_fix = np.minimum(np.clip(hold_fix, 1, max_tau), np.maximum(1, (t_len - 1) - u_in))
    ex_fix = net_fix - bm_dur[ts_idx, tau_fix]
    net_dyn = _rm.reanchored_open_return(cube, u_in, u_dyn, js_idx) - _rm.COST_RT_REALISTIC - ext
    tau_bm = np.minimum(np.clip(hold_dyn, 1, max_tau), np.maximum(1, (t_len - 1) - u_in))
    ex_dyn = net_dyn - bm_dur[ts_idx, tau_bm]

    fix_ex_pct = _rm._safe_mean_pct(ex_fix)
    dyn_ex_pct = _rm._safe_mean_pct(ex_dyn)
    post_diff = np.where(np.isfinite(net_fix) & np.isfinite(net_dyn), net_fix - net_dyn, 0.0)
    saved_hits = early & (post_diff <= -0.03)
    regret_hits = early & (post_diff >= 0.05)
    save_cnt, reg_cnt = int(np.sum(saved_hits)), int(np.sum(regret_hits))

    dd_fix, _, st_fix = _rm.compute_1x_mtm_max_dd(kept_mask, day_mask, pre, t_len, horizon_days=h, extra_cost_rt=ext, return_stats=True)
    dd_dyn, _, st_dyn = _rm.compute_1x_mtm_max_dd(kept_mask, day_mask, pre, t_len, horizon_days=h, extra_cost_rt=ext, u_out_mat=u_out_mat, return_stats=True)
    dd_fix_pct, dd_dyn_pct = round(dd_fix * 100.0, 2), round(dd_dyn * 100.0, 2)
    dd_cut_pct = round(dd_dyn_pct - dd_fix_pct, 2)
    dd_cut_rel = round(max(0.0, (abs(dd_fix) - abs(dd_dyn)) / max(abs(dd_fix), 1e-4)), 4) if abs(dd_fix) > 1e-4 else 0.0
    inv_ratio = round(st_dyn["avg_invested_pct"] / max(st_fix["avg_invested_pct"], 0.1), 3) if st_fix["avg_invested_pct"] > 0.1 else 1.0
    cal_d = round(st_dyn["calmar_1x"] - st_fix["calmar_1x"], 3)
    cash_warn = bool(inv_ratio < 0.55 and cal_d < 0.0)

    bps_d_fix = round(float(np.nansum(ex_fix) / max(1.0, float(np.sum(hold_fix))) * 1e4), 2)
    bps_d_dyn = round(float(np.nansum(ex_dyn) / max(1.0, float(np.sum(hold_dyn))) * 1e4), 2)
    return {
        "n": n_k,
        "fixed_hold_days": round(float(np.mean(hold_fix)), 2),
        "avg_hold_days": round(float(np.mean(hold_dyn)), 2),
        "early_exit_count": early_cnt,
        "early_exit_rate_pct": round(early_cnt / float(n_k) * 100.0, 1),
        "fixed_ex_h_pct": fix_ex_pct,
        "exit_ex_h_pct": dyn_ex_pct,
        "net_exit_lift_pct": round(dyn_ex_pct - fix_ex_pct, 2),
        "fixed_payoff": _payoff_ratio(net_fix),
        "exit_payoff": _payoff_ratio(net_dyn),
        "fixed_bps_per_day": bps_d_fix,
        "exit_bps_per_day": bps_d_dyn,
        "fixed_mtm_dd_pct": dd_fix_pct,
        "exit_mtm_dd_pct": dd_dyn_pct,
        "dd_cut_pct": dd_cut_pct,
        "dd_cut_rel": dd_cut_rel,
        "fixed_invested_pct": st_fix["avg_invested_pct"],
        "avg_invested_pct": st_dyn["avg_invested_pct"],
        "invested_keep_ratio": inv_ratio,
        "fixed_calmar_1x": st_fix["calmar_1x"],
        "exit_calmar_1x": st_dyn["calmar_1x"],
        "calmar_delta": cal_d,
        "cash_dilution_warn": cash_warn,
        "save_count": save_cnt,
        "save3_pct": round(save_cnt / float(n_k) * 100.0, 1),
        "save3_of_early_pct": round(save_cnt / float(early_cnt) * 100.0, 1) if early_cnt > 0 else 0.0,
        "regret_count": reg_cnt,
        "regret5_pct": round(reg_cnt / float(n_k) * 100.0, 1),
        "regret5_of_early_pct": round(reg_cnt / float(early_cnt) * 100.0, 1) if early_cnt > 0 else 0.0,
    }


def scan_single_exit_rules(
    cube: Dict[str, Any],
    exit_ctx: Dict[str, Any],
    pre: Dict[str, Any],
    bm_dur: np.ndarray,
    kept_scan_mask: np.ndarray,
    disc_days: np.ndarray,
    oos_days: np.ndarray,
    horizon_days: int,
    active_exits: Sequence[str],
    split_iso: str,
) -> Dict[str, Any]:
    """Scan all 6 V1.10 exit rules on `kept_scan_mask` across Discovery & Frozen OOS (`< 5 ms`)."""
    h = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    active_set = set(normalize_exit_rules(active_exits))
    grp_titles = {g["id"]: g["title"] for g in EXIT_GROUP_SPECS}
    items: List[Dict[str, Any]] = []

    for spec in EXIT_RULE_SPECS:
        eid = spec["exit_id"]
        u_m, e_m = build_exit_u_out_matrix(exit_ctx, kept_scan_mask, pre, h, [eid])
        ab_d = compute_exit_ablation(cube, pre, bm_dur, kept_scan_mask, disc_days, h, u_m, e_m)
        ab_o = compute_exit_ablation(cube, pre, bm_dur, kept_scan_mask, oos_days, h, u_m, e_m)
        d_lift, o_lift = ab_d["net_exit_lift_pct"], ab_o["net_exit_lift_pct"]
        d_dd_cut, d_reg = ab_d["dd_cut_pct"], ab_d["regret5_pct"]
        o_dd_cut, o_reg = ab_o["dd_cut_pct"], ab_o["regret5_pct"]
        disc_ok = ab_d["n"] >= 3 and (
            (d_lift > 0.0 and d_reg <= 22.0)
            or (d_lift >= -0.15 and (d_dd_cut >= 1.5 or ab_d["dd_cut_rel"] >= 0.12) and ab_d["calmar_delta"] >= 0.02 and not ab_d["cash_dilution_warn"] and d_reg <= 22.0)
        )
        if ab_o["n"] >= 3 and o_lift > 0.0 and o_reg <= 22.0:
            track, label = "alpha", "⚡ 盲测增厚"
        elif ab_o["n"] >= 3 and o_lift >= -0.15 and (o_dd_cut >= 1.5 or ab_o["dd_cut_rel"] >= 0.12) and ab_o["calmar_delta"] >= 0.02 and not ab_o["cash_dilution_warn"] and o_reg <= 22.0:
            track, label = "shield", "🛡️ 稳压回撤"
        elif ab_o["n"] >= 3 and (o_lift <= -0.12 or o_reg > 22.0):
            track, label = "clash", "⚠️ 易卖飞误砍"
        else:
            track, label = "neutral", "○ 中性观察"
        disc_rank = float(d_lift) + 0.15 * float(d_dd_cut) - 0.06 * float(d_reg)
        items.append({
            "exit_id": eid, "name": spec["name"], "short_name": spec["short_name"],
            "group": spec["group"], "group_title": grp_titles.get(spec["group"], ""),
            "in_basket": eid in active_set, "disc_qualified": bool(disc_ok),
            "fit_track": track, "fit_label": label,
            "disc_score": round(disc_rank, 3),
            "disc_lift_pct": d_lift, "oos_n": ab_o["n"], "oos_lift_pct": o_lift,
            "oos_dd_cut_pct": o_dd_cut, "oos_calmar_delta": ab_o["calmar_delta"],
            "oos_avg_hold_days": ab_o["avg_hold_days"], "oos_early_exit_rate_pct": ab_o["early_exit_rate_pct"],
            "oos_save3_pct": ab_o["save3_pct"], "oos_regret5_pct": o_reg,
        })

    # Rank strictly by Discovery period (`disc_qualified`, `disc_score`) so zero OOS peeking drives recommendation!
    items.sort(key=lambda x: (0 if x["disc_qualified"] else 1, -x["disc_score"]))
    best_id = next((x["exit_id"] for x in items if x["disc_qualified"]), "")
    return {"split_date": split_iso, "horizon_days": h, "best_exit_id": best_id, "items": items}


def build_kept_exit_tau_matrix(kept_mask: np.ndarray, u_out_mat: np.ndarray, ve_h: int) -> np.ndarray:
    """Pack realized holding duration `tau = clip(u_out - (t+1), 1, 255)` as compact `uint8` `[T, N]` for `.fpack`."""
    out = np.zeros(kept_mask.shape, dtype=np.uint8)
    if ve_h <= 0 or not np.any(kept_mask[:ve_h]):
        return out
    ts_idx, js_idx = np.nonzero(kept_mask[:ve_h])
    taus = np.clip(u_out_mat[ts_idx, js_idx] - (ts_idx + 1), 1, 255).astype(np.uint8)
    out[ts_idx, js_idx] = taus
    return out


def build_snapshot_exit_anchors(
    exit_ctx: Dict[str, Any],
    codes_all: Sequence[str],
    snap_codes: Sequence[str],
    selected_exits: Sequence[str],
) -> Dict[str, List[str]]:
    """Compute zero-hindsight `asof` reference exit anchor prices for `SNAPSHOT_REACTION` capsules."""
    rules = normalize_exit_rules(selected_exits) or ["stop_atr2", "stop_struct35", "trend_st2"]
    c_to_j = {c: j for j, c in enumerate(codes_all)}
    c_last = exit_ctx["c_ev"][-1]
    atr_last = exit_ctx["atr14_ev"][-1]
    ll35_now = exit_ctx["ll35_incl_last"]
    st_last = exit_ctx["st_t1_ev"][-1]
    amv_now = str(exit_ctx["amv_state3"][-1]) if len(exit_ctx["amv_state3"]) else "震"

    out: Dict[str, List[str]] = {}
    for fc in snap_codes:
        j = c_to_j.get(fc)
        if j is None or not np.isfinite(c_last[j]) or c_last[j] <= 0:
            continue
        tags: List[str] = []
        cv, av = float(c_last[j]), float(atr_last[j]) if np.isfinite(atr_last[j]) else float(c_last[j] * 0.025)
        for eid in rules:
            if eid == "stop_atr2":
                tags.append(f"2倍ATR止损锚 ¥{max(0.01, cv - 2.0 * av):.2f}")
            elif eid == "stop_struct35" and np.isfinite(ll35_now[j]) and ll35_now[j] > 0:
                tags.append(f"35日结构底 ¥{float(ll35_now[j]):.2f}")
            elif eid == "trail_atr3":
                tags.append(f"3倍ATR吊灯锚 ¥{max(0.01, cv - 3.0 * av):.2f}")
            elif eid == "trend_st2" and np.isfinite(st_last[j]) and st_last[j] > 0:
                tags.append(f"双线快线锚 ¥{float(st_last[j]):.2f}")
            elif eid == "tp_climax":
                tags.append(f"巨量兑现区 ≥¥{cv * 1.08:.2f}")
            elif eid == "circuit_amv_bear":
                tags.append(f"AMV当前:{amv_now}（转空撤）")
        out[fc] = tags
    return out

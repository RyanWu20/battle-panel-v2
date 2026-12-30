# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.9 — Coarse-Gear Plateau & Stress Audit (`deep_verify.py`, <= 380 lines).

Implements `POST /api/p/factor/deep_verify` (`🔬 深度验真`), deliberately replacing overfit-prone continuous
parameter optimization with a causal two-stage institutional robustness audit:
1) `3×3` Coarse Plateau Scan (`5 / 10 / 20日` × `宽松排雷 / 标准提纯 / 严选掐尖`):
   Discovery (`< 2025-04-01`) selects the recommended coarse gear; Frozen OOS (`>= 2025-04-01`) verifies
   all 9 coarse cells and immediate Manhattan neighbors (`稳健高原` / `局部有效` / `孤峰巧合`).
2) Harsh Stress Audit on current gear:
   - `18.0 bps` standard friction vs `36.0 bps` double friction (slippage shock)
   - `ex_top3_outliers` (masking out top 3 highest-return lucky monster trades)
3) Yearly Stability Breakdown (`2024 / 2025 / 2026`).
Works in BOTH Base-Strategy Purification mode AND Free Factor Synthesis mode.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")
_react = _load_sibling(__file__, __package__ or "", "factor", "reaction_lab")
_exits = _load_sibling(__file__, __package__ or "", "factor", "exit_rules")

HORIZON_GEARS: Tuple[int, ...] = (5, 10, 20)
TIGHTNESS_GEARS: Tuple[Tuple[str, str, str], ...] = (
    ("loose", "宽松排雷", "门槛前50% · 排雷剔后12% · 自由态Top30%"),
    ("standard", "标准提纯", "门槛前35% · 排雷剔后20% · 自由态Top20%"),
    ("strict", "严选掐尖", "门槛前25% · 排雷剔后30% · 自由态Top10%"),
)
FREE_TOP_QUANTILES: Dict[str, float] = {"loose": 0.30, "standard": 0.20, "strict": 0.10}


def _build_free_top_mask(
    clean_factors: Dict[str, np.ndarray],
    eff_univ: np.ndarray,
    factor_roles: Dict[str, str],
    gate_day_mask: np.ndarray,
    tightness: str,
) -> np.ndarray:
    """Build daily causal top-quantile selection mask for Free Factor Synthesis mode."""
    csig, _ = _arena.apply_factor_roles(clean_factors, eff_univ, factor_roles, tightness=tightness)
    t_len, n_len = eff_univ.shape
    top_share = FREE_TOP_QUANTILES.get(tightness, 0.20)
    min_stks = 5 if n_len < 60 else 15
    out = np.zeros((t_len, n_len), dtype=bool)
    for t in np.flatnonzero(gate_day_mask):
        v = eff_univ[t] & np.isfinite(csig[t]) & (csig[t] > -6.0)
        cnt = int(np.sum(v))
        if cnt >= min_stks:
            k_top = max(1, int(round(cnt * top_share)))
            iv = np.flatnonzero(v)
            top_j = iv[np.argpartition(csig[t, iv], -k_top)[-k_top:]]
            out[t, top_j] = True
    return out


def _compute_ex_top3_outliers(
    kept_mask: np.ndarray,
    base_mask: np.ndarray,
    has_base: bool,
    pre: Dict[str, Any],
    h_days: int,
    t_len: int,
    *,
    ex_kw: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Mask out the top 3 highest excess-return individual trades across the full window and recompute."""
    ve = int(pre["valid_t_end_by_h"][h_days])
    all_days = np.ones(t_len, dtype=bool)
    eff = kept_mask[:ve]
    ts_idx, js_idx = np.nonzero(eff)
    n_tot = len(ts_idx)
    if n_tot <= 3:
        return {
            "removed_count": 0,
            "n": n_tot,
            "ex_pct": 0.0,
            "delta_ex_pct": 0.0,
            "win_rate_pct": 0.0,
            "passed": False,
        }
    kw = ex_kw or {}
    if kw.get("u_out_mat") is not None and kw.get("cube") is not None:
        net_vals = _rm.reanchored_open_return(kw["cube"], ts_idx + 1, kw["u_out_mat"][ts_idx, js_idx], js_idx) - _rm.COST_RT_REALISTIC
    else:
        net_vals = pre["net_mats"][h_days][ts_idx, js_idx]
    order = np.argsort(np.where(np.isfinite(net_vals), net_vals, -1e9))
    drop_k = min(3, n_tot - 1)
    top_pos = order[-drop_k:]
    trimmed = kept_mask.copy()
    trimmed[ts_idx[top_pos], js_idx[top_pos]] = False

    if has_base:
        base_col = _rm.summarize_mask_column(base_mask, all_days, pre, t_len, horizon_days=h_days)
        trim_col = _rm.summarize_mask_column(
            trimmed, all_days, pre, t_len, horizon_days=h_days,
            base_n=base_col["n"], base_ex_h=base_col["ex_h_pct"], **kw,
        )
        ex_v, d_ex = trim_col["ex_h_pct"], trim_col["delta_ex_h_pct"]
        passed = (ex_v > 0.0) or (bool(kw) and d_ex >= -0.15 and (trim_col["mtm_max_dd_pct"] - base_col["mtm_max_dd_pct"]) >= 2.0)
    else:
        trim_col = _rm.summarize_mask_column(trimmed, all_days, pre, t_len, horizon_days=h_days)
        ex_v = trim_col["ex_h_pct"]
        d_ex = ex_v
        passed = ex_v > 0.0

    return {
        "removed_count": int(drop_k),
        "n": trim_col["n"],
        "ex_pct": ex_v,
        "delta_ex_pct": d_ex,
        "win_rate_pct": trim_col["win_rate_pct"],
        "mtm_max_dd_pct": trim_col["mtm_max_dd_pct"],
        "passed": bool(passed),
    }


def run_deep_verification(
    ctx: Any,
    *,
    base_strategy_id: str = "",
    factors: Sequence[str] = (),
    factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Sequence[str] = (),
    selected_exits: Sequence[str] = (),
    enabled_regimes: Sequence[str] = (),
    custom_signals_text: str = "",
    horizon_days: int = 10,
    tightness: str = "standard",
    mainline_only: bool = False,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
    asof: str = "",
    bump_trials_fn: Optional[Callable[..., int]] = None,
) -> Dict[str, Any]:
    """Run 3x3 Coarse Plateau Scan + 36bps/Ex-Top3 Stress Test + Yearly Stability Breakdown."""
    t0 = time.perf_counter()
    has_base = bool(base_strategy_id and base_strategy_id != "universe_default")
    cur_h = int(horizon_days if horizon_days in HORIZON_GEARS else 10)
    cur_tight = tightness if tightness in _rm.ROLE_TIGHTNESS_CUTOFFS else "standard"
    f_list = [str(f) for f in dict.fromkeys(factors or ()) if f]
    clean_exits = _exits.normalize_exit_rules(selected_exits) if has_base else []
    if not f_list and not clean_exits:
        raise ValueError("请先挑选至少 1 项选股因子条件（或为底盘战法挂载离场风控规则），再启动「🔬 深度验真」")

    eval_d = _react.REACTION_EVAL_DAYS if has_base else max(_store.DEFAULT_EVAL_DAYS, 520)
    cube = _store.get_or_build_cube(ctx, asof=asof, eval_days=eval_d)
    fmap = _reg.get_factor_map()
    tape = _gates.get_or_build_market_tape(ctx, cube)
    style_data = _styles.get_or_build_style_pools(ctx, cube)
    eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(
        cube, style_data, mainline_only=mainline_only, style_slice=style_slice, style_norm=style_norm
    )
    is_sliced, ctag = (s_slice != "all"), f"{s_slice}:{s_norm}:{int(mainline_only)}"
    clean_gates = [str(g) for g in dict.fromkeys(selected_gates or ()) if g in _gates.MARKET_GATE_IDS]
    en_regs = [r for r in (enabled_regimes or _reg.EMOTION_V2_REGIMES) if r in _reg.EMOTION_V2_REGIMES] or list(_reg.EMOTION_V2_REGIMES)

    clean_factors: Dict[str, np.ndarray] = {}
    eff_roles: Dict[str, str] = {}
    for fid in f_list:
        if (sp := fmap.get(fid)) is None:
            raise ValueError(f"未知因子 ID: {fid}")
        if fid not in cube["factor_idx"]:
            raise ValueError(f"因子【{sp.cn_name}】当前尚未挂载数据")
        clean_factors[fid] = _store.get_clean_factor_matrix(
            cube, fid, sp.default_neutralize, mainline_only=mainline_only,
            custom_univ=eff_univ if is_sliced else None, cache_tag=ctag if is_sliced else "",
        )
        rk = (factor_roles or {}).get(fid) or _reg.DEFAULT_FACTOR_ROLES.get(fid, "score")
        eff_roles[fid] = rk if rk in ("score", "filter", "veto") else "score"

    t_len = len(cube["dates"])
    mkt_mask = _gates.build_combined_gate_mask(tape, clean_gates) if clean_gates else np.ones(t_len, dtype=bool)
    reg_mask = np.array([r in set(en_regs) for r in cube["regimes"]], dtype=bool)

    strat_doc: Optional[Dict[str, Any]] = None
    if has_base:
        strat = _usr.resolve_user_strategy(ctx, cube, base_strategy_id, custom_text=custom_signals_text)
        if strat["mode"] == "SNAPSHOT_REACTION":
            raise ValueError("单日静态名单不支持多年期高原回测；请选择 7 大因果战法或导入 ≥5 个历史交易日记录")
        strat_doc = {"strategy_id": strat["strategy_id"], "label": strat["label"], "source_kind": strat["source_kind"]}
        pre = _react.get_cached_raw_pre(cube)
        sig_mask_base = strat["signal_mask"]
        gate_2d = mkt_mask[:, None]
    else:
        pre = _rm.precompute_trade_outcomes(cube, bench_univ=eff_univ)
        sig_mask_base = np.zeros_like(eff_univ, dtype=bool)
        gate_2d = (mkt_mask & reg_mask)[:, None]

    # Bump trials (+2 extra penalty for running the 3x3 coarse sweep, deduplicated by recipe signature)
    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, asof)
    paste_h = hashlib.sha256(custom_signals_text.strip().encode("utf-8")).hexdigest()[:8] if custom_signals_text.strip() else ""
    ex_sig = f"|ex:{','.join(clean_exits)}" if clean_exits else ""
    dv_sig = (
        f"deepv19|{base_strategy_id or 'free'}:{paste_h}|"
        f"{','.join(f'{k}:{eff_roles[k]}' for k in sorted(clean_factors))}|"
        f"{','.join(sorted(clean_gates))}|{s_slice}:{s_norm}|{int(mainline_only)}{ex_sig}"
    )
    raw_trials = bump_trials_fn(ctx, bool(cube["is_replay"]), str(cube["cutoff_d8"]), eff_ts14, dv_sig) if callable(bump_trials_fn) else 1
    n_trials = int(raw_trials) + 2 + len(clean_exits)

    exit_ctx = _exits.get_or_build_exit_context(ctx, cube, tape) if clean_exits else None
    bm_dur = _exits.precompute_matched_benchmarks(cube) if clean_exits else None
    ex_by_h: Dict[int, Dict[str, Any]] = {}

    # Unified non-overlapping Discovery (`< 2025-04-01` with 21d gap) vs Frozen OOS (`>= 2025-04-01`) across all 9 cells
    ve_20 = int(pre["valid_t_end_by_h"][20])
    disc_days, oos_days, split_iso, is_canon_split = _rm.resolve_discovery_oos_masks(cube["dates"], ve_20, gap_days=21)
    all_days = np.ones(t_len, dtype=bool)

    # Prebuild gear selection masks once per tightness (3 masks total -> evaluated across 3 horizons = 9 cells)
    gear_keep_masks: Dict[str, np.ndarray] = {}
    for g_id, _, _ in TIGHTNESS_GEARS:
        if has_base:
            fk = _rm.build_factor_keep_mask(clean_factors, eff_univ, eff_roles, tightness=g_id)
            gear_keep_masks[g_id] = eff_univ & gate_2d & fk
        else:
            gear_keep_masks[g_id] = _build_free_top_mask(clean_factors, eff_univ, eff_roles, mkt_mask & reg_mask, g_id)

    cells: List[Dict[str, Any]] = []
    cell_map: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for hi_idx, h_val in enumerate(HORIZON_GEARS):
        raw_h = (sig_mask_base & pre["tradable_by_h"][h_val]) if has_base else pre["tradable_by_h"][h_val]
        if clean_exits and exit_ctx is not None and bm_dur is not None:
            u_h, e_h = _exits.build_exit_u_out_matrix(exit_ctx, raw_h, pre, h_val, clean_exits)
            ex_by_h[h_val] = {"u_out_mat": u_h, "early_trig_mask": e_h, "bm_dur": bm_dur, "cube": cube}
        h_kw = ex_by_h.get(h_val, {})
        for gi_idx, (g_id, g_lbl, _) in enumerate(TIGHTNESS_GEARS):
            k_mask = gear_keep_masks[g_id]
            if has_base:
                ld = _rm.build_three_column_ledger(raw_h, k_mask, disc_days, pre, t_len, horizon_days=h_val, **h_kw)
                lo = _rm.build_three_column_ledger(raw_h, k_mask, oos_days, pre, t_len, horizon_days=h_val, **h_kw)
                lf = _rm.build_three_column_ledger(raw_h, k_mask, all_days, pre, t_len, horizon_days=h_val, **h_kw)
                disc_n, oos_n, full_n = ld["kept"]["n"], lo["kept"]["n"], lf["kept"]["n"]
                disc_metric, oos_metric, full_metric = ld["delta_ex_h_pct"], lo["delta_ex_h_pct"], lf["delta_ex_h_pct"]
                oos_ex, full_ex = lo["kept"]["ex_h_pct"], lf["kept"]["ex_h_pct"]
                oos_win, oos_dd = lo["kept"]["win_rate_pct"], lo["kept"]["mtm_max_dd_pct"]
                disc_score = float(disc_metric) - 0.20 * float(ld["delta_cr5_pct"]) + 0.10 * float(ld["delta_dd_pct"])
                min_oos = max(1, min(8, lo["baseline"]["n"] // 8))
                shield_ok = bool(clean_exits) and (oos_metric >= -0.15) and (float(lo["delta_dd_pct"]) >= 2.0)
                is_pos = (oos_n >= min_oos) and ((oos_metric > 0.0) or shield_ok)
            else:
                buy_m = raw_h & k_mask
                cd = _rm.summarize_mask_column(buy_m, disc_days, pre, t_len, horizon_days=h_val)
                co = _rm.summarize_mask_column(buy_m, oos_days, pre, t_len, horizon_days=h_val)
                cf = _rm.summarize_mask_column(buy_m, all_days, pre, t_len, horizon_days=h_val)
                disc_n, oos_n, full_n = cd["n"], co["n"], cf["n"]
                disc_metric, oos_metric, full_metric = cd["ex_h_pct"], co["ex_h_pct"], cf["ex_h_pct"]
                oos_ex, full_ex = co["ex_h_pct"], cf["ex_h_pct"]
                oos_win, oos_dd = co["win_rate_pct"], co["mtm_max_dd_pct"]
                disc_score = float(disc_metric) - 0.15 * float(cd["cr5_pct"]) + 0.06 * float(cd["mtm_max_dd_pct"])
                is_pos = (oos_n >= 5) and (oos_metric > 0.0)

            cell_doc = {
                "horizon_days": h_val,
                "tightness": g_id,
                "tightness_label": g_lbl,
                "h_idx": hi_idx,
                "g_idx": gi_idx,
                "is_current": (h_val == cur_h and g_id == cur_tight),
                "disc_n": disc_n,
                "disc_metric_pct": round(float(disc_metric), 2),
                "disc_score": round(float(disc_score), 3),
                "oos_n": oos_n,
                "oos_ex_pct": round(float(oos_ex), 2),
                "oos_metric_pct": round(float(oos_metric), 2),
                "oos_win_rate_pct": oos_win,
                "oos_mtm_dd_pct": oos_dd,
                "full_n": full_n,
                "full_ex_pct": round(float(full_ex), 2),
                "full_metric_pct": round(float(full_metric), 2),
                "oos_positive": bool(is_pos),
            }
            cells.append(cell_doc)
            cell_map[(h_val, g_id)] = cell_doc

    # Discovery-only (`< 2025-04-01`) selection of recommended coarse gear -> zero OOS peeking!
    eligible_disc = [c for c in cells if c["disc_n"] >= 3] or cells
    rec_cell = max(eligible_disc, key=lambda c: (c["disc_score"], c["disc_metric_pct"]))
    rec_cell["is_recommended"] = True
    for c in cells:
        if c is not rec_cell:
            c["is_recommended"] = False

    cur_cell = cell_map[(cur_h, cur_tight)]
    neighbors = [
        c for c in cells
        if (abs(c["h_idx"] - cur_cell["h_idx"]) + abs(c["g_idx"] - cur_cell["g_idx"])) == 1
    ]
    oos_pos_cnt = sum(1 for c in cells if c["oos_positive"])
    nb_pos_cnt = sum(1 for c in neighbors if c["oos_positive"])
    nb_ratio = nb_pos_cnt / float(max(1, len(neighbors)))

    oos_end_d8 = str(cube["dates"][max(0, ve_20 - 1)]) if ve_20 > 0 else str(cube["cutoff_d8"])
    oos_end_iso = _store.d8_to_iso(oos_end_d8)
    edge_phrase = "保持提纯正增厚" if has_base else "保持扣费正超额"
    if oos_pos_cnt >= 6 and cur_cell["oos_positive"] and nb_ratio >= 0.65:
        verdict_code, verdict_label, verdict_tone = "PLATEAU_ROBUST", "🏔️ 稳健高原", "good"
        verdict_summary = f"9 档粗格中有 {oos_pos_cnt}/9 档在冻结盲测期（{split_iso} 至 {oos_end_iso}）{edge_phrase}，当前档及相邻 {nb_pos_cnt}/{len(neighbors)} 档同步有效，并非靠卡死单一参数凑出来的孤峰。"
    elif oos_pos_cnt >= 4 and (cur_cell["oos_positive"] or rec_cell["oos_positive"]):
        verdict_code, verdict_label, verdict_tone = "MODERATE_SLOPE", "⛰️ 局部有效", "mild"
        verdict_summary = f"9 档粗格中有 {oos_pos_cnt}/9 档在盲测期（{split_iso} 至 {oos_end_iso}）{edge_phrase}，策略对持有周期或松紧度有一定敏感性，建议优先采用带高原支撑的粗档（如 {rec_cell['horizon_days']}日·{rec_cell['tightness_label']}）。"
    else:
        verdict_code, verdict_label, verdict_tone = "ISOLATED_SPIKE", "⚠️ 孤峰巧合", "bad"
        verdict_summary = f"9 档粗格仅 {oos_pos_cnt}/9 档在盲测期（{split_iso} 至 {oos_end_iso}）{edge_phrase}，切换周期或门槛即明显衰减，大概率属于历史噪声巧合，不建议重仓实盘。"

    # 2) Stress Audit on Current Gear (`18bps` vs `36bps` double friction on kept portfolio + `ex_top3_outliers`)
    raw_cur = (sig_mask_base & pre["tradable_by_h"][cur_h]) if has_base else pre["tradable_by_h"][cur_h]
    cur_keep = gear_keep_masks[cur_tight]
    buy_cur = raw_cur & cur_keep
    cur_ex_kw = ex_by_h.get(cur_h, {})
    dly1_doc: Optional[Dict[str, Any]] = None
    if has_base:
        base_18 = _rm.summarize_mask_column(raw_cur, all_days, pre, t_len, horizon_days=cur_h, extra_cost_rt=0.0)
        c18 = _rm.summarize_mask_column(buy_cur, all_days, pre, t_len, horizon_days=cur_h, extra_cost_rt=0.0, base_n=base_18["n"], base_ex_h=base_18["ex_h_pct"], **cur_ex_kw)
        c36 = _rm.summarize_mask_column(buy_cur, all_days, pre, t_len, horizon_days=cur_h, extra_cost_rt=0.0018, base_n=base_18["n"], base_ex_h=base_18["ex_h_pct"], **cur_ex_kw)
        sh_18 = bool(clean_exits) and (c18["delta_ex_h_pct"] >= -0.15) and ((c18["mtm_max_dd_pct"] - base_18["mtm_max_dd_pct"]) >= 2.0)
        sh_36 = bool(clean_exits) and (c36["delta_ex_h_pct"] >= -0.35) and ((c36["mtm_max_dd_pct"] - base_18["mtm_max_dd_pct"]) >= 1.5)
        s18_doc = {"n": c18["n"], "ex_pct": c18["ex_h_pct"], "delta_ex_pct": c18["delta_ex_h_pct"], "win_rate_pct": c18["win_rate_pct"], "mtm_max_dd_pct": c18["mtm_max_dd_pct"], "passed": bool(c18["ex_h_pct"] > 0.0 or sh_18)}
        s36_doc = {"n": c36["n"], "ex_pct": c36["ex_h_pct"], "delta_ex_pct": c36["delta_ex_h_pct"], "win_rate_pct": c36["win_rate_pct"], "mtm_max_dd_pct": c36["mtm_max_dd_pct"], "passed": bool(c36["ex_h_pct"] > 0.0 or sh_36)}
        out3_doc = _compute_ex_top3_outliers(buy_cur, raw_cur, True, pre, cur_h, t_len, ex_kw=cur_ex_kw)
        if clean_exits and exit_ctx is not None and bm_dur is not None:
            u_dly, e_dly = _exits.build_exit_u_out_matrix(exit_ctx, buy_cur, pre, cur_h, clean_exits, delay_bars=1)
            cd1 = _rm.summarize_mask_column(
                buy_cur, all_days, pre, t_len, horizon_days=cur_h,
                base_n=base_18["n"], base_ex_h=base_18["ex_h_pct"],
                u_out_mat=u_dly, early_trig_mask=e_dly, bm_dur=bm_dur, cube=cube,
            )
            sh_d1 = (cd1["delta_ex_h_pct"] >= -0.20) and ((cd1["mtm_max_dd_pct"] - base_18["mtm_max_dd_pct"]) >= 1.5)
            dly1_doc = {
                "n": cd1["n"], "ex_pct": cd1["ex_h_pct"], "delta_ex_pct": cd1["delta_ex_h_pct"],
                "win_rate_pct": cd1["win_rate_pct"], "mtm_max_dd_pct": cd1["mtm_max_dd_pct"],
                "avg_hold_days": cd1["avg_hold_days"], "passed": bool(cd1["ex_h_pct"] > 0.0 or sh_d1),
            }
    else:
        c18 = _rm.summarize_mask_column(buy_cur, all_days, pre, t_len, horizon_days=cur_h, extra_cost_rt=0.0)
        c36 = _rm.summarize_mask_column(buy_cur, all_days, pre, t_len, horizon_days=cur_h, extra_cost_rt=0.0018)
        s18_doc = {"n": c18["n"], "ex_pct": c18["ex_h_pct"], "delta_ex_pct": c18["ex_h_pct"], "win_rate_pct": c18["win_rate_pct"], "mtm_max_dd_pct": c18["mtm_max_dd_pct"], "passed": bool(c18["ex_h_pct"] > 0.0)}
        s36_doc = {"n": c36["n"], "ex_pct": c36["ex_h_pct"], "delta_ex_pct": c36["ex_h_pct"], "win_rate_pct": c36["win_rate_pct"], "mtm_max_dd_pct": c36["mtm_max_dd_pct"], "passed": bool(c36["ex_h_pct"] > 0.0)}
        out3_doc = _compute_ex_top3_outliers(buy_cur, raw_cur, False, pre, cur_h, t_len)

    # 3) Yearly Stability Breakdown (`2024 / 2025 / 2026`)
    ve_cur = int(pre["valid_t_end_by_h"][cur_h])
    years_arr = np.array([str(d)[:4] for d in cube["dates"]], dtype="U4")
    uniq_years = sorted({str(y) for y in years_arr[:ve_cur] if len(str(y)) == 4 and str(y).isdigit()})
    yearly_rows: List[Dict[str, Any]] = []
    for yr in uniq_years:
        ymask = years_arr == yr
        td_cnt = int(np.sum(ymask[:ve_cur]))
        if td_cnt < 5:
            continue
        if has_base:
            ly = _rm.build_three_column_ledger(raw_cur, cur_keep, ymask, pre, t_len, horizon_days=cur_h, **cur_ex_kw)
            ky = ly["kept"]
            y_pos = (ky["n"] > 0) and (ly["delta_ex_h_pct"] > 0.0 or ky["ex_h_pct"] > 0.0 or (bool(clean_exits) and ly["delta_dd_pct"] >= 2.0))
            yearly_rows.append({
                "year": yr,
                "trading_days": td_cnt,
                "active_days": ky["active_days"],
                "n": ky["n"],
                "base_ex_pct": ly["baseline"]["ex_h_pct"],
                "ex_pct": ky["ex_h_pct"],
                "delta_ex_pct": ly["delta_ex_h_pct"],
                "win_rate_pct": ky["win_rate_pct"],
                "mtm_max_dd_pct": ky["mtm_max_dd_pct"],
                "is_positive": bool(y_pos),
            })
        else:
            cy = _rm.summarize_mask_column(raw_cur & cur_keep, ymask, pre, t_len, horizon_days=cur_h)
            yearly_rows.append({
                "year": yr,
                "trading_days": td_cnt,
                "active_days": cy["active_days"],
                "n": cy["n"],
                "base_ex_pct": 0.0,
                "ex_pct": cy["ex_h_pct"],
                "delta_ex_pct": cy["ex_h_pct"],
                "win_rate_pct": cy["win_rate_pct"],
                "mtm_max_dd_pct": cy["mtm_max_dd_pct"],
                "is_positive": bool(cy["n"] > 0 and cy["ex_h_pct"] > 0.0),
            })

    pos_years = sum(1 for r in yearly_rows if r["is_positive"])
    return {
        "ok": True,
        "verify_mode": "STRATEGY_PURIFICATION" if has_base else "FREE_SYNTHESIS",
        "metric_label": "提纯净增厚 ΔEx" if has_base else "头组单笔净超额 Ex",
        "asof": cube["cutoff_iso"],
        "is_replay": bool(cube["is_replay"]),
        "base_strategy": strat_doc,
        "selected_exits": clean_exits,
        "horizon_days": cur_h,
        "tightness": cur_tight,
        "oos_split_date": split_iso,
        "oos_end_date": oos_end_iso,
        "canonical_20250401_split": is_canon_split,
        "n_trials": n_trials,
        "plateau": {
            "verdict_code": verdict_code,
            "verdict_label": verdict_label,
            "verdict_tone": verdict_tone,
            "verdict_summary": verdict_summary,
            "oos_positive_cells": oos_pos_cnt,
            "total_cells": len(cells),
            "neighbor_positive_count": nb_pos_cnt,
            "neighbor_total_count": len(neighbors),
            "recommended_horizon_days": rec_cell["horizon_days"],
            "recommended_tightness": rec_cell["tightness"],
            "recommended_tightness_label": rec_cell["tightness_label"],
            "horizons": list(HORIZON_GEARS),
            "tightness_gears": [{"id": a, "label": b, "desc": c} for a, b, c in TIGHTNESS_GEARS],
            "cells": cells,
        },
        "stress_audit": {
            "standard_18bps": s18_doc,
            "double_friction_36bps": s36_doc,
            "ex_top3_outliers": out3_doc,
            **({"delayed_exit_plus1d": dly1_doc} if dly1_doc is not None else {}),
            "all_passed": bool(s18_doc["passed"] and s36_doc["passed"] and out3_doc["passed"] and (dly1_doc is None or dly1_doc["passed"])),
        },
        "yearly_breakdown": {
            "positive_years": pos_years,
            "total_years": len(yearly_rows),
            "rows": yearly_rows,
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }

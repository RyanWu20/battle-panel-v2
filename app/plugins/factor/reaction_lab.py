# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.10 — User Strategy x Factor x Exit Reaction Lab (`reaction_lab.py`, <= 600 lines).

Implements `POST /api/p/factor/react` dual-mode engine:
- Mode A (`HISTORICAL_REACTION`, `>= 5` historical trigger trading days):
  Unpolluted raw baseline (`cube['universe_mask']`), 4-Step Purification Waterfall (`裸战法 -> +股票范围 -> +开仓闸门 -> +因子`),
  3-Column Purification Ledger (`保留组 N + 弃选组 N == 原策略可买 N`) parameterized by `horizon_days` (`5 / 10 / 20`) & `18.0 bps`,
  V1.7 4-pool + AMV weather orthogonal sub-tables, and Discovery (`< 2025-04-01`) -> Frozen OOS (`>= 2025-04-01`) single-factor scan.
- Mode B (`SNAPSHOT_REACTION`, `< 5` trading days external paste):
  Zero-hindsight cross-section collision diagnosis with `名称 代码.SZ/SH` capsules and G4 spatial breakdown warnings.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gate = _load_sibling(__file__, __package__ or "", "factor", "pet_evolution_gate")
_chef = _load_sibling(__file__, __package__ or "", "factor", "kitchen_chef")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_spatial = _load_sibling(__file__, __package__ or "", "factor", "spatial_factors")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")
_exits = _load_sibling(__file__, __package__ or "", "factor", "exit_rules")

REACTION_EVAL_DAYS = 680
_RAW_PRE_CACHE = TTLCache(max_size=6)
_SCAN_MASK_CACHE = TTLCache(max_size=8)


def get_cached_raw_pre(cube: Dict[str, Any], *, cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Cache unpolluted `precompute_trade_outcomes(cube)` keyed strictly by raw PIT cube identity."""
    t_len, n_len = len(cube["dates"]), len(cube["codes"])
    ckey = (cube.get("cache_scope"), cube["cutoff_d8"], bool(cube.get("is_replay")), t_len, n_len)
    if (hit := _RAW_PRE_CACHE.get(ckey, ttl=3600.0)) is not None:
        return hit
    scope_h = hashlib.sha256(str(cube.get("cache_scope")).encode("utf-8")).hexdigest()[:8]
    npz_fp = (cache_dir / f"raw_pre_v1_{scope_h}_{cube['cutoff_d8']}_{t_len}_{n_len}.npz") if (cache_dir is not None and not cube.get("is_replay")) else None
    pre: Optional[Dict[str, Any]] = None
    if npz_fp is not None and npz_fp.is_file():
        try:
            with np.load(npz_fp, allow_pickle=False) as z:
                if z["net20"].shape == (t_len, n_len) and z["u20"].shape == (t_len, n_len):
                    nm = {h: np.array(z[f"net{h}"]) for h in (5, 10, 20)}
                    um = {h: np.array(z[f"u{h}"]) for h in (5, 10, 20)}
                    bv = {h: np.array(z[f"bm{h}"]) for h in (5, 10, 20)}
                    tm = {h: np.unpackbits(z[f"tr{h}"], axis=1)[:, :n_len].astype(bool) for h in (5, 10, 20)}
                    vt = {h: int(z["ve"][i]) for i, h in enumerate((5, 10, 20))}
                    pre = {"valid_t_end": vt[20], "valid_t_end_by_h": vt, "tradable_20": tm[20], "tradable_by_h": tm, "net_mats": nm, "bm_vecs": bv, "u_acts": um, "net5": nm[5], "net10": nm[10], "net20": nm[20], "bm5": bv[5], "bm10": bv[10], "bm20": bv[20], "u_act20": um[20], "step_ret": np.array(z["step"])}
        except Exception:
            pre = None
    if pre is None:
        pre = _rm.precompute_trade_outcomes(cube)
        if npz_fp is not None:
            with contextlib.suppress(Exception):
                npz_fp.parent.mkdir(parents=True, exist_ok=True)
                tmp_fp = npz_fp.with_name(f"{npz_fp.stem}.{os.getpid()}.tmp.npz")
                arrs: Dict[str, np.ndarray] = {"step": pre["step_ret"], "ve": np.array([pre["valid_t_end_by_h"][h] for h in (5, 10, 20)])}
                for h in (5, 10, 20):
                    arrs.update({f"net{h}": pre["net_mats"][h], f"u{h}": pre["u_acts"][h], f"bm{h}": pre["bm_vecs"][h], f"tr{h}": np.packbits(pre["tradable_by_h"][h], axis=1)})
                np.savez(tmp_fp, **arrs)
                os.replace(tmp_fp, npz_fp)
    _RAW_PRE_CACHE.set(ckey, pre)
    return pre


def _default_scan_role(fid: str) -> str:
    if fid in _reg.DEFAULT_FACTOR_ROLES:
        return _reg.DEFAULT_FACTOR_ROLES[fid]
    meta = _chef.INGREDIENT_META.get(fid)
    return "veto" if (meta and meta[0] == "side_shield") else "filter"


def _get_scan_masks(
    cube: Dict[str, Any], eff_univ: np.ndarray, mainline_only: bool, is_sliced: bool, ctag: str, tightness: str,
    cache_dir: Optional[Path] = None,
) -> Dict[str, Tuple[str, np.ndarray]]:
    t_len, n_len = len(cube["dates"]), len(cube["codes"])
    skey = (cube.get("cache_scope"), cube["cutoff_d8"], bool(cube.get("is_replay")), t_len, n_len, ctag, tightness)
    if (hit := _SCAN_MASK_CACHE.get(skey, ttl=3600.0)) is not None:
        return hit
    tag = hashlib.sha256(f"{ctag}|{tightness}".encode("utf-8")).hexdigest()[:10]
    npz_fp = (cache_dir / f"scan_masks_v1_{cube['cutoff_d8']}_{t_len}_{n_len}_{tag}.npz") if (cache_dir is not None and not cube.get("is_replay")) else None
    if npz_fp is not None:
        with contextlib.suppress(Exception), np.load(npz_fp, allow_pickle=False) as z:
            fids = [str(x) for x in z["fids"].tolist()]
            loaded = {fid: (_default_scan_role(fid), np.unpackbits(z[f"m{i}"], axis=1)[:, :n_len].astype(bool)) for i, fid in enumerate(fids)}
            if fids and all(m.shape == (t_len, n_len) for _, m in loaded.values()):
                _SCAN_MASK_CACHE.set(skey, loaded)
                return loaded
    scan_masks: Dict[str, Tuple[str, np.ndarray]] = {}
    for sp in _reg.FACTOR_ZOO_CATALOG:
        fid = sp.factor_id
        if fid not in cube["factor_idx"]:
            continue
        f_mat = _store.get_clean_factor_matrix(
            cube, fid, sp.default_neutralize, mainline_only=mainline_only,
            custom_univ=eff_univ if is_sliced else None, cache_tag=ctag if is_sliced else "",
        )
        rec_role = _default_scan_role(fid)
        scan_masks[fid] = (rec_role, _rm.build_factor_keep_mask({fid: f_mat}, eff_univ, {fid: rec_role}, tightness=tightness))
    _SCAN_MASK_CACHE.set(skey, scan_masks)
    if npz_fp is not None and scan_masks:
        with contextlib.suppress(Exception):
            npz_fp.parent.mkdir(parents=True, exist_ok=True)
            tmp_fp = npz_fp.with_name(f"{npz_fp.stem}.{os.getpid()}.tmp.npz")
            arrays = {f"m{i}": np.packbits(m.astype(np.uint8), axis=1) for i, (_, m) in enumerate(scan_masks.values())}
            np.savez(tmp_fp, schema_ver=np.array(["scan_v1"], dtype="U10"), fids=np.array(list(scan_masks.keys()), dtype="U40"), **arrays)
            os.replace(tmp_fp, npz_fp)
    return scan_masks


def _strip_nav(col: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in col.items() if k != "mtm_nav"}


def _clean_ledger_doc(raw_l: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "horizon_days": raw_l.get("horizon_days", 20),
        "baseline": _strip_nav(raw_l["baseline"]),
        "kept": _strip_nav(raw_l["kept"]),
        "dropped": _strip_nav(raw_l["dropped"]),
        "delta_ex_h_pct": raw_l["delta_ex_h_pct"],
        "delta_ex20_pct": raw_l["delta_ex20_pct"],
        "delta_cr5_pct": raw_l["delta_cr5_pct"],
        "delta_dd_pct": raw_l["delta_dd_pct"],
    }


def _run_snapshot_reaction(
    ctx: Any, cube: Dict[str, Any], strat: Dict[str, Any], clean_factors: Dict[str, np.ndarray],
    eff_roles: Dict[str, str], selected_gates: Sequence[str], clean_exits: Sequence[str], style_data: Dict[str, Any],
    style_slice: str, style_norm: str, mainline_only: bool, tightness: str,
    tape: Dict[str, Any], n_trials: int, t0: float,
) -> Dict[str, Any]:
    codes_all = list(cube["codes"])
    c_to_j = {c: j for j, c in enumerate(codes_all)}
    names_map, _ = _usr.load_stock_names_map(ctx)
    fmap = _reg.get_factor_map()
    snap_codes = [fc for c in (strat.get("snapshot_codes") or ()) if (fc := _usr.normalize_ashare_code(c))]
    if not snap_codes:
        raise ValueError("当前单期名单为空，暂无可诊断的 A 股标的")

    cuts = _rm.ROLE_TIGHTNESS_CUTOFFS.get(tightness, _rm.ROLE_TIGHTNESS_CUTOFFS["standard"])
    keep_last = _rm.build_factor_keep_mask(clean_factors, cube["universe_mask"], eff_roles, tightness=tightness)[-1]
    um_last, ml_last = cube["universe_mask"][-1], cube["mainline_mask"][-1]
    pm = (style_data.get("masks") or {}).get(style_norm) or {}

    pct_by_fid: Dict[str, np.ndarray] = {}
    for fid in dict.fromkeys([*clean_factors.keys(), "sp_anti_chase_brk", "sp_skel_chip_res", "pv_turnover_z20", "vol_downside_20d"]):
        mat = clean_factors.get(fid)
        if mat is None and fid in cube["factor_idx"]:
            mat = cube["tensor"][:, :, cube["factor_idx"][fid]].astype(np.float64)
        if mat is not None:
            row = mat[-1]
            v = um_last & np.isfinite(row)
            arr = np.full(len(codes_all), np.nan, dtype=np.float64)
            if int(np.sum(v)) >= 8:
                pool_v, fin_j = np.sort(row[v]), np.flatnonzero(np.isfinite(row))
                arr[fin_j] = np.searchsorted(pool_v, row[fin_j], side="right") / float(len(pool_v)) * 100.0
            pct_by_fid[fid] = arr

    float_map = {
        fc: float(np.exp(cube["log_mktcap"][-1, j]) / cube["raw_close"][-1, j])
        for fc in snap_codes
        if (j := c_to_j.get(fc)) is not None and np.isfinite(cube["log_mktcap"][-1, j]) and cube["raw_close"][-1, j] > 0
    }
    sp_diag = _spatial.diagnose_snapshot_spatial(ctx, snap_codes, str(cube["cutoff_d8"]), float_map)
    exit_ctx = _exits.get_or_build_exit_context(ctx, cube, tape)
    exit_anchors = _exits.build_snapshot_exit_anchors(exit_ctx, codes_all, snap_codes, clean_exits)

    pool_counts = {"dividend": 0, "whitehorse": 0, "growth": 0, "hotmoney": 0, "other": 0}
    hit_capsules, missed_capsules, warning_capsules = [], [], []
    g4_map = {
        "rail_breakdown": "放量跌穿骨架下沿外轨飞刀", "bear_suppress": "空头双轨压制逆势接刀",
        "ceiling_block": "箱体/通道上沿强阻滞涨", "half_rebound_cap": "空头1/2反弹腰部压制",
    }

    for fc in snap_codes:
        cap, j = _usr.format_stock_capsule(fc, names_map), c_to_j.get(fc)
        p_id, p_lbl = "other", "其他/观察池"
        if j is not None and style_data.get("style_ready"):
            for pid, plb, _ in _styles.STYLE_POOL_SPECS:
                if pid != "all" and pid in pm and bool(pm[pid][-1, j]):
                    p_id, p_lbl = pid, plb
                    break
        pool_counts[p_id] = pool_counts.get(p_id, 0) + 1

        sp_info = sp_diag.get(fc) or {}
        sp_grp, g4_rsn = str(sp_info.get("group") or "G2"), str(sp_info.get("g4_reason") or "")
        reasons_miss, fac_tags = [], []
        if j is None or not bool(um_last[j]):
            reasons_miss.append("不在市值≥40亿非ST合格池")
        else:
            if style_slice != "all" and style_data.get("style_ready") and style_slice in pm and not bool(pm[style_slice][-1, j]):
                reasons_miss.append(f"不在所选【{_styles.STYLE_POOL_LABELS.get(style_slice, style_slice)}】范围")
            if mainline_only and not bool(ml_last[j]):
                reasons_miss.append("不在今日主线板块")
            for fid in clean_factors:
                rk = eff_roles.get(fid, "score")
                ing_nm = (_chef.INGREDIENT_META.get(fid) or ("", fmap[fid].cn_name if fid in fmap else fid))[1]
                pv = float(pct_by_fid[fid][j]) if (fid in pct_by_fid and np.isfinite(pct_by_fid[fid][j])) else float("nan")
                if np.isfinite(pv):
                    fac_tags.append(f"{ing_nm} P{pv:.0f}")
                if rk == "filter" and (not np.isfinite(pv) or pv < cuts["filter"]):
                    reasons_miss.append(f"未达【{ing_nm}】门槛(P{pv:.0f}<{cuts['filter']:.0f})" if np.isfinite(pv) else f"缺【{ing_nm}】数据")
                elif rk == "veto" and np.isfinite(pv) and pv < cuts["veto"]:
                    reasons_miss.append(f"触发【{ing_nm}】排雷(后排P{pv:.0f})")
            if not reasons_miss and clean_factors and not bool(keep_last[j]):
                reasons_miss.append(f"综合打分低于分位线(P{cuts['score']:.0f})")

        entry = {
            **cap, "style_pool": p_id, "style_label": p_lbl, "spatial_group": sp_grp,
            "factor_summary": " · ".join(fac_tags[:3]) if fac_tags else "待选因子",
            "exit_anchors": exit_anchors.get(fc, []),
        }
        if not reasons_miss:
            hit_capsules.append(entry)
        else:
            missed_capsules.append({**entry, "miss_reason": "；".join(reasons_miss)})

        warn_rsns = []
        if sp_grp == "G4":
            warn_rsns.append(f"空间G4：{g4_map.get(g4_rsn, '空间负共振破轨压制')}")
        elif sp_grp == "G2" and j is not None:
            anti_p = float(pct_by_fid["sp_anti_chase_brk"][j]) if ("sp_anti_chase_brk" in pct_by_fid and np.isfinite(pct_by_fid["sp_anti_chase_brk"][j])) else 50.0
            turn_p = float(pct_by_fid["pv_turnover_z20"][j]) if ("pv_turnover_z20" in pct_by_fid and np.isfinite(pct_by_fid["pv_turnover_z20"][j])) else 50.0
            if anti_p < 20.0 or turn_p < 15.0:
                warn_rsns.append(f"半空悬空爆炒追高（防破轨P{anti_p:.0f} / 换手冷静度P{turn_p:.0f}）")
        if j is not None and "vol_downside_20d" in pct_by_fid and np.isfinite(pct_by_fid["vol_downside_20d"][j]) and pct_by_fid["vol_downside_20d"][j] < 15.0:
            warn_rsns.append(f"下行大阴线高波动毒性（抗跌分位仅P{pct_by_fid['vol_downside_20d'][j]:.0f}）")
        if warn_rsns:
            warning_capsules.append({**entry, "warning_text": " ｜ ".join(warn_rsns)})

    gm_map = {g["gate_id"]: g for g in (tape.get("gates_meta") or ())}
    gate_status = [{"gate_id": gid, "name": gm_map[gid]["name"], "active_on_asof": bool(gm_map[gid].get("active_on_asof", True))} for gid in selected_gates if gid in gm_map]
    style_dist = [
        {"pool_id": pid, "label": plb, "count": pool_counts.get(pid, 0), "share_pct": round(pool_counts.get(pid, 0) / float(len(snap_codes)) * 100.0, 1)}
        for pid, plb, _ in _styles.STYLE_POOL_SPECS if pid != "all"
    ]
    if pool_counts.get("other", 0) > 0:
        style_dist.append({"pool_id": "other", "label": "⚪ 其他/未满40亿", "count": pool_counts["other"], "share_pct": round(pool_counts["other"] / float(len(snap_codes)) * 100.0, 1)})

    trig_d = int(strat.get("trigger_days") or 0)
    note = f"当前导入的是单日/静态股池（历史独立触发日 {trig_d} 天 < 5 天最低门槛）。按防未来函数铁律，严禁拿今日股池倒推过去一年的伪造历史净值，已自动切换为截止日（{cube['cutoff_iso']}）横截面体质×因子碰撞透视。"
    return {
        "ok": True, "reaction_mode": "SNAPSHOT_REACTION", "asof": cube["cutoff_iso"], "is_replay": bool(cube["is_replay"]),
        "base_strategy": {"strategy_id": strat["strategy_id"], "label": strat["label"], "source_kind": strat["source_kind"]},
        "anti_hindsight_note": note, "total_stocks": len(snap_codes),
        "hit_count": len(hit_capsules), "missed_count": len(missed_capsules), "warning_count": len(warning_capsules),
        "style_distribution": style_dist, "hit_capsules": hit_capsules, "missed_capsules": missed_capsules,
        "warning_capsules": warning_capsules, "gate_status": gate_status, "selected_exits": list(clean_exits),
        "current_market": tape.get("current_summary") or {}, "n_trials": n_trials,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def run_strategy_factor_reaction(
    ctx: Any, *, base_strategy_id: str, factors: Sequence[str], factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Sequence[str] = (), selected_exits: Sequence[str] = (), custom_signals_text: str = "", mainline_only: bool = False,
    style_slice: str = "all", style_norm: str = "size_neutral", horizon_days: int = 20, tightness: str = "standard",
    asof: str = "", bump_trials_fn: Optional[Callable[..., int]] = None,
    safe_pack_id_fn: Optional[Callable[[str, str], str]] = None, include_internal: bool = False,
) -> Dict[str, Any]:
    """Execute Mode A (`HISTORICAL_REACTION`) or Mode B (`SNAPSHOT_REACTION`)."""
    t0 = time.perf_counter()
    h_days = int(horizon_days if horizon_days in (5, 10, 20) else 20)
    tight = tightness if tightness in _rm.ROLE_TIGHTNESS_CUTOFFS else "standard"
    cube = _store.get_or_build_cube(ctx, asof=asof, eval_days=REACTION_EVAL_DAYS)
    fmap, tape = _reg.get_factor_map(), _gates.get_or_build_market_tape(ctx, cube)
    style_data = _styles.get_or_build_style_pools(ctx, cube)
    eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=mainline_only, style_slice=style_slice, style_norm=style_norm)
    is_sliced, ctag = (s_slice != "all"), f"{s_slice}:{s_norm}:{int(mainline_only)}"

    clean_gates = [str(g) for g in dict.fromkeys(selected_gates or ()) if g in _gates.MARKET_GATE_IDS]
    clean_exits = _exits.normalize_exit_rules(selected_exits)
    f_list = [str(f) for f in dict.fromkeys(factors or ()) if f]
    clean_factors, all_clean_factors, factor_neut_map, eff_roles = {}, {}, {}, {}
    for fid in f_list:
        if (sp := fmap.get(fid)) is None:
            raise ValueError(f"未知因子 ID: {fid}")
        if fid not in cube["factor_idx"]:
            raise ValueError(f"因子【{sp.cn_name}】当前尚未挂载数据")
        factor_neut_map[fid] = sp.default_neutralize
        base_f = _store.get_clean_factor_matrix(cube, fid, sp.default_neutralize, mainline_only=mainline_only)
        all_clean_factors[fid] = base_f
        clean_factors[fid] = _store.get_clean_factor_matrix(cube, fid, sp.default_neutralize, mainline_only=mainline_only, custom_univ=eff_univ, cache_tag=ctag) if is_sliced else base_f
        rk = (factor_roles or {}).get(fid) or _reg.DEFAULT_FACTOR_ROLES.get(fid, "score")
        eff_roles[fid] = rk if rk in ("score", "filter", "veto") else "score"

    strat = _usr.resolve_user_strategy(ctx, cube, base_strategy_id, custom_text=custom_signals_text)
    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, asof)
    paste_h = hashlib.sha256(custom_signals_text.strip().encode("utf-8")).hexdigest()[:8] if strat["source_kind"] == "external_paste" else ""
    ex_sig = f"|ex:{','.join(clean_exits)}" if clean_exits else ""
    trial_sig = f"react|{strat['strategy_id']}:{paste_h}|h{h_days}|{tight}|{','.join(f'{k}:{eff_roles[k]}' for k in sorted(clean_factors))}|{','.join(sorted(clean_gates))}|{s_slice}:{s_norm}|{int(mainline_only)}{ex_sig}"
    raw_trials = bump_trials_fn(ctx, bool(cube["is_replay"]), str(cube["cutoff_d8"]), eff_ts14, trial_sig) if callable(bump_trials_fn) else 1
    n_trials = int(raw_trials) + (2 if clean_gates else 0) + (1 if is_sliced else 0) + (1 if tight != "standard" else 0) + len(clean_exits)

    if strat["mode"] == "SNAPSHOT_REACTION":
        return _run_snapshot_reaction(ctx, cube, strat, clean_factors, eff_roles, clean_gates, clean_exits, style_data, s_slice, s_norm, mainline_only, tight, tape, n_trials, t0)

    t_len = len(cube["dates"])
    cache_dir = Path(ctx.data_dir) / "cache" if getattr(ctx, "data_dir", None) is not None else None
    pre = get_cached_raw_pre(cube, cache_dir=cache_dir)
    ve_h = int(pre["valid_t_end_by_h"][h_days])
    raw_buyable = strat["signal_mask"] & pre["tradable_by_h"][h_days]
    if int(np.sum(np.any(raw_buyable[:ve_h], axis=1))) < 5 and strat["source_kind"] == "external_paste":
        return _run_snapshot_reaction(ctx, cube, strat, clean_factors, eff_roles, clean_gates, clean_exits, style_data, s_slice, s_norm, mainline_only, tight, tape, n_trials, t0)

    mkt_mask = _gates.build_combined_gate_mask(tape, clean_gates) if clean_gates else None
    gate_2d = mkt_mask[:, None] if mkt_mask is not None else np.ones_like(raw_buyable, dtype=bool)
    pool_mask = eff_univ
    scoped_buyable = raw_buyable & pool_mask & gate_2d
    factor_keep = _rm.build_factor_keep_mask(clean_factors, eff_univ, eff_roles, active_rows=np.any(scoped_buyable, axis=1), tightness=tight)
    keep_cond = pool_mask & gate_2d & factor_keep
    kept_full_mask = raw_buyable & keep_cond

    exit_ctx = _exits.get_or_build_exit_context(ctx, cube, tape)
    bm_dur = _exits.precompute_matched_benchmarks(cube, data_dir=getattr(ctx, "data_dir", None))
    u_out_mat, early_mask = (
        _exits.build_exit_u_out_matrix(exit_ctx, raw_buyable, pre, h_days, clean_exits)
        if clean_exits else (None, None)
    )
    ex_kw = {"u_out_mat": u_out_mat, "early_trig_mask": early_mask, "bm_dur": bm_dur, "cube": cube} if clean_exits else {}

    all_days = np.ones(t_len, dtype=bool)
    disc_days, oos_days, split_iso, is_canon_split = _rm.resolve_discovery_oos_masks(cube["dates"], ve_h, gap_days=h_days + 1)
    led_full = _rm.build_three_column_ledger(raw_buyable, keep_cond, all_days, pre, t_len, horizon_days=h_days, **ex_kw)
    led_disc = _rm.build_three_column_ledger(raw_buyable, keep_cond, disc_days, pre, t_len, horizon_days=h_days, **ex_kw)
    led_oos = _rm.build_three_column_ledger(raw_buyable, keep_cond, oos_days, pre, t_len, horizon_days=h_days, **ex_kw)
    waterfall_full = _rm.build_purification_waterfall(raw_buyable, pool_mask, mkt_mask, factor_keep, all_days, pre, t_len, horizon_days=h_days, **ex_kw)
    waterfall_oos = _rm.build_purification_waterfall(raw_buyable, pool_mask, mkt_mask, factor_keep, oos_days, pre, t_len, horizon_days=h_days, **ex_kw)
    exit_ablation = (
        {
            "full": _exits.compute_exit_ablation(cube, pre, bm_dur, kept_full_mask, all_days, h_days, u_out_mat, early_mask),
            "oos": _exits.compute_exit_ablation(cube, pre, bm_dur, kept_full_mask, oos_days, h_days, u_out_mat, early_mask),
        }
        if clean_exits and u_out_mat is not None and early_mask is not None
        else None
    )

    style_rows: List[Dict[str, Any]] = []
    pm = (style_data.get("masks") or {}).get(s_norm) or {}
    if style_data.get("style_ready"):
        all_univ_ml = (cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"]
        factor_keep_all = _rm.build_factor_keep_mask(all_clean_factors, all_univ_ml, eff_roles, active_rows=np.any(raw_buyable & gate_2d, axis=1), tightness=tight) if is_sliced else factor_keep
        ortho_keep = (cube["mainline_mask"] if mainline_only else np.ones_like(raw_buyable, dtype=bool)) & gate_2d & factor_keep_all
        for pid, plb, _ in _styles.STYLE_POOL_SPECS:
            if pid != "all" and pid in pm:
                sub_l = _rm.build_three_column_ledger(raw_buyable & pm[pid], ortho_keep, all_days, pre, t_len, horizon_days=h_days, **ex_kw)
                style_rows.append({"pool_id": pid, "label": plb, **_clean_ledger_doc(sub_l)})

    st3 = np.asarray(tape["amv_state3"], dtype="U4")
    weather_rows = [
        {"weather_id": wid, "label": wlb, **_clean_ledger_doc(_rm.build_three_column_ledger(raw_buyable, keep_cond, st3 == wval, pre, t_len, horizon_days=h_days, **ex_kw))}
        for wid, wlb, wval in (("amv_bull", "☀️ AMV 多头顺风区", "多"), ("amv_chop", "⛅ AMV 震荡轮动区", "震"), ("amv_bear", "🌧️ AMV 空头防守区", "空"))
    ]

    scan_masks = _get_scan_masks(cube, eff_univ, mainline_only, is_sliced, ctag, tight, cache_dir=cache_dir)
    scan_base = scoped_buyable if int(np.sum(scoped_buyable[:ve_h])) >= 8 else raw_buyable
    scan_disc_n = int(np.sum(scan_base[:ve_h] & disc_days[:ve_h, None]))
    scan_oos_n = int(np.sum(scan_base[:ve_h] & oos_days[:ve_h, None]))
    min_scan_n = max(3, min(15, scan_disc_n // 5)) if scan_disc_n >= 6 else 1
    min_oos_n = max(1, min(10, scan_oos_n // 5))

    scan_all: List[Dict[str, Any]] = []
    for sp in _reg.FACTOR_ZOO_CATALOG:
        fid = sp.factor_id
        if fid not in scan_masks:
            continue
        rec_role, k1 = scan_masks[fid]
        ld1 = _rm.build_three_column_ledger(scan_base, k1, disc_days, pre, t_len, horizon_days=h_days)
        lo1 = _rm.build_three_column_ledger(scan_base, k1, oos_days, pre, t_len, horizon_days=h_days)
        ing_meta = _chef.INGREDIENT_META.get(fid) or ("side_shield", sp.cn_name, sp.description, "pullback")
        disc_sc = float(ld1["delta_ex_h_pct"]) - 0.25 * float(ld1["delta_cr5_pct"]) + 0.12 * float(ld1["delta_dd_pct"])
        oos_ok = lo1["kept"]["n"] >= min_oos_n and (lo1["delta_ex_h_pct"] > 0.0 or (lo1["delta_ex_h_pct"] >= 0.0 and lo1["delta_dd_pct"] >= 0.6))
        scan_all.append({
            "factor_id": fid, "cn_name": sp.cn_name, "ingredient_name": ing_meta[1],
            "recommended_role": rec_role, "in_basket": fid in clean_factors,
            "disc_kept_n": ld1["kept"]["n"], "disc_delta_ex_h_pct": ld1["delta_ex_h_pct"], "disc_delta_ex20_pct": ld1["delta_ex_h_pct"],
            "disc_score": round(disc_sc, 3), "oos_kept_n": lo1["kept"]["n"], "oos_keep_rate_pct": lo1["kept"]["keep_rate_pct"],
            "oos_kept_ex_h_pct": lo1["kept"]["ex_h_pct"], "oos_drop_ex_h_pct": lo1["dropped"]["ex_h_pct"],
            "oos_delta_ex_h_pct": lo1["delta_ex_h_pct"], "oos_delta_ex20_pct": lo1["delta_ex_h_pct"],
            "oos_delta_cr5_pct": lo1["delta_cr5_pct"], "oos_delta_dd_pct": lo1["delta_dd_pct"], "oos_verified": bool(oos_ok),
        })

    disc_ranked = sorted([x for x in scan_all if x["disc_kept_n"] >= min_scan_n and x["disc_score"] > 0.0], key=lambda x: (x["disc_score"], x["disc_delta_ex_h_pct"]), reverse=True)
    best_partners = [x for x in disc_ranked if x["oos_verified"]][:5]
    best_ids = {x["factor_id"] for x in best_partners}
    clash_disc = sorted([x for x in scan_all if x["factor_id"] not in best_ids and x["disc_kept_n"] >= min_scan_n and (x["disc_score"] < 0.0 or x["disc_delta_ex_h_pct"] < 0.0)], key=lambda x: (x["disc_score"], x["disc_delta_ex_h_pct"]))
    worst_clashes = [x for x in clash_disc if x["oos_delta_ex_h_pct"] < 0.0][:3]
    exit_scan_base = kept_full_mask if int(np.sum(kept_full_mask[:ve_h])) >= 8 else scan_base
    exit_rule_scan = _exits.scan_single_exit_rules(cube, exit_ctx, pre, bm_dur, exit_scan_base, disc_days, oos_days, h_days, clean_exits, split_iso)

    nav_kept, nav_base, nav_drop = led_full["kept"]["mtm_nav"], led_full["baseline"]["mtm_nav"], led_full["dropped"]["mtm_nav"]
    ex_curve = nav_kept / np.maximum(nav_base, 1e-8)
    prev_ex = np.insert(ex_curve, 0, 1.0)
    daily_ex = np.diff(prev_ex) / np.maximum(prev_ex[:-1], 1e-8)
    act_r = daily_ex[np.abs(daily_ex) > 1e-12]
    sr_ann = float(np.mean(act_r) / np.std(act_r, ddof=1) * np.sqrt(242.0)) if (len(act_r) >= 10 and float(np.std(act_r, ddof=1)) > 1e-12) else 0.0
    sample_days = int(led_full["kept"]["active_days"])
    dsr_val = _gate.compute_deflated_sharpe_ratio(sr_ann, max(10, len(act_r)), max(1, n_trials)) if sample_days >= 10 else 0.0

    ics, coh_deltas, coh_beats = [], [], []
    if clean_factors and ve_h > 0:
        f_mats = list(clean_factors.values())
        if len(f_mats) > 1:
            stk_f = np.stack(f_mats, axis=0)
            cnt_f = np.sum(np.isfinite(stk_f), axis=0)
            comp_f = np.where(cnt_f > 0, np.nansum(stk_f, axis=0) / np.maximum(cnt_f, 1), np.nan)
        else:
            comp_f = f_mats[0]
        kept_m, drop_m = kept_full_mask[:ve_h], raw_buyable[:ve_h] & (~keep_cond[:ve_h])
        net_h_mat, bm_h_vec = pre["net_mats"][h_days], pre["bm_vecs"][h_days]
        for ti in np.flatnonzero(np.any(raw_buyable[:ve_h], axis=1)):
            ex_row = net_h_mat[ti] - bm_h_vec[ti]
            vi = eff_univ[ti] & np.isfinite(comp_f[ti]) & np.isfinite(ex_row)
            if int(np.sum(vi)) >= 8:
                ics.append(_math._spearman_1d(comp_f[ti, vi], ex_row[vi]))
            ki, di, bi = kept_m[ti], drop_m[ti], raw_buyable[ti]
            if np.any(ki) and np.any(bi):
                coh_deltas.append(float(np.mean(ex_row[ki]) - np.mean(ex_row[bi])))
                if np.any(di):
                    coh_beats.append(1.0 if float(np.mean(ex_row[ki])) > float(np.mean(ex_row[di])) else 0.0)

    ic_mean_v = float(np.mean(ics)) if ics else 0.0
    icir_v = float(ic_mean_v / np.std(ics, ddof=1) * np.sqrt(242.0 / float(h_days))) if (len(ics) >= 5 and float(np.std(ics, ddof=1)) > 1e-12) else 0.0
    nw_t = _math.newey_west_tstat(np.asarray(coh_deltas, dtype=np.float64), max_lags=min(max(1, h_days - 1), max(1, len(coh_deltas) // 4))) if len(coh_deltas) >= 12 else 0.0
    mono_v = float(np.mean(coh_beats)) if coh_beats else 0.0
    max_corr = 0.0
    if len(clean_factors) >= 2:
        fm_list = list(clean_factors.values())
        for i_f in range(len(fm_list)):
            for j_f in range(i_f + 1, len(fm_list)):
                v_pair = eff_univ & np.isfinite(fm_list[i_f]) & np.isfinite(fm_list[j_f])
                if int(np.sum(v_pair)) >= 30:
                    c_ij = abs(float(np.corrcoef(fm_list[i_f][v_pair], fm_list[j_f][v_pair])[0, 1]))
                    if np.isfinite(c_ij) and c_ij > max_corr:
                        max_corr = c_ij

    pinned_sigs = (
        [f"{cube['dates'][int(ti)]}:{cube['codes'][int(ji)]}" for ti, ji in list(zip(*np.nonzero(strat["signal_mask"])))[:25000]]
        if strat["source_kind"] == "external_paste" else []
    )
    base_st_doc = {"strategy_id": strat["strategy_id"], "label": strat["label"], "source_kind": strat["source_kind"]}
    base_st_rules = {**base_st_doc, "pinned_signals": pinned_sigs} if pinned_sigs else dict(base_st_doc)
    weights = {fid: round(1.0 / max(1, len(clean_factors)), 4) for fid in clean_factors}
    neut_summary = next(iter(set(factor_neut_map.values()))) if len(set(factor_neut_map.values())) == 1 else "ind_and_size"
    f_hash = _io.compute_formula_hash(
        weights, neut_summary, h_days, eff_roles, clean_gates, s_slice, s_norm,
        base_st_rules, mainline_only=bool(mainline_only), tightness=tight, selected_exits=clean_exits,
    )
    raw_h = hashlib.sha256(f"react19|{f_hash}|{tight}".encode("utf-8")).hexdigest()[:12]
    pack_id = safe_pack_id_fn(str(cube["cutoff_d8"]), raw_h) if callable(safe_pack_id_fn) else f"fp_{str(cube['cutoff_d8'])[2:]}_{raw_h[:6]}"

    min_req_days = 15 if len(cube["dates"]) < 200 else 30
    ab_full = exit_ablation["full"] if exit_ablation else {}
    ab_oos = exit_ablation["oos"] if exit_ablation else {}

    cal_span = max(20, ve_h)
    term_ex_ratio = float(np.clip(ex_curve[ve_h - 1] if ve_h > 0 else 1.0, 0.05, 50.0))
    ann_ex = float(term_ex_ratio ** (242.0 / float(cal_span)) - 1.0)
    if ann_ex <= 0.0 and led_full["delta_ex_h_pct"] > 0.0 and sample_days > 0:
        ann_ex = float((led_full["delta_ex_h_pct"] * 0.01) * (min(242.0, float(sample_days) * (242.0 / float(cal_span))) / float(h_days)))
    ex_seg = ex_curve[: max(1, ve_h)]
    ex_peaks = np.maximum.accumulate(np.insert(ex_seg, 0, 1.0))[1:]
    true_ex_dd = float(np.min(ex_seg / ex_peaks - 1.0)) if len(ex_seg) else 0.0

    pack_metrics: Dict[str, Any] = {
        "valid_days": sample_days, "reaction_active_days": sample_days, "recipe_mode": "strategy_reaction",
        "horizon_days": h_days, "tightness": tight, "base_strategy": base_st_doc,
        "selected_gates": clean_gates, "selected_exits": clean_exits,
        "factor_roles": {k: v for k, v in eff_roles.items() if v in ("filter", "veto")},
        "style_slice": s_slice, "style_norm": s_norm, "mainline_only": bool(mainline_only),
        "ic_mean": round(ic_mean_v, 5), "icir_ann": round(icir_v, 4), "nw_t_stat": round(nw_t, 3),
        "ann_excess_return": round(ann_ex, 5), "excess_sharpe": round(sr_ann, 4),
        "excess_max_dd": round(true_ex_dd, 5), "kept_mtm_max_dd": round(float(led_full["kept"]["mtm_max_dd_pct"]) * 0.01, 5),
        "monotonicity": round(mono_v, 4), "max_zoo_corr": round(max_corr, 4),
        "n_trials": int(n_trials), "dsr": round(dsr_val, 4), "cost_round_trip_bps": _rm.COST_RT_BPS,
        "delta_ex_h_pct": led_full["delta_ex_h_pct"], "oos_delta_ex_h_pct": led_oos["delta_ex_h_pct"],
        "delta_ex20_pct": led_full["delta_ex_h_pct"], "oos_delta_ex20_pct": led_oos["delta_ex_h_pct"],
        **(
            {
                "exit_lift_pct": ab_full.get("net_exit_lift_pct", 0.0),
                "oos_exit_lift_pct": ab_oos.get("net_exit_lift_pct", 0.0),
                "exit_avg_hold_days": ab_full.get("avg_hold_days", float(h_days)),
                "exit_early_rate_pct": ab_full.get("early_exit_rate_pct", 0.0),
                "exit_save3_pct": ab_full.get("save3_pct", 0.0),
                "exit_regret5_pct": ab_full.get("regret5_pct", 0.0),
                "oos_exit_regret5_pct": ab_oos.get("regret5_pct", 0.0),
                "exit_dd_cut_pct": ab_full.get("dd_cut_pct", 0.0),
                "exit_dd_cut_rel": ab_full.get("dd_cut_rel", 0.0),
                "exit_calmar_delta": ab_full.get("calmar_delta", 0.0),
                "exit_invested_keep_ratio": ab_full.get("invested_keep_ratio", 1.0),
                "exit_cash_dilution_warn": bool(ab_full.get("cash_dilution_warn", False)),
            }
            if clean_exits else {}
        ),
    }
    status_gate = _io.evaluate_reaction_status_gate(pack_metrics)
    has_edge = (
        led_full["kept"]["ex_h_pct"] > 0.0
        or led_oos["kept"]["ex_h_pct"] > 0.0
        or led_full["delta_ex_h_pct"] >= 0.25
        or (bool(clean_exits) and float(ab_full.get("dd_cut_pct", 0.0)) >= 2.0)
    )
    pack_save_ok = bool(
        (clean_factors or clean_exits)
        and sample_days >= min_req_days
        and has_edge
        and (status_gate in ("PASS", "WARN_OVERFIT"))
    )
    eng_tier = "reaction_v110" if clean_exits else "reaction_v19"
    pet_md = _io.render_pet_card_md(
        pack_id, eng_tier, status_gate, cube["cutoff_iso"], h_days, _rm.COST_RT_BPS,
        weights or {"base_only": 1.0}, pack_metrics, list(_reg.EMOTION_V2_REGIMES), [],
        factor_roles=pack_metrics["factor_roles"], selected_gates=clean_gates,
        style_slice=s_slice, style_norm=s_norm, base_strategy=base_st_doc, selected_exits=clean_exits,
    )

    idx_sl = slice(0, t_len, max(1, t_len // 140))
    curves_compact = {
        "curve_kind": "purify3col", "dates": [_store.d8_to_iso(d) for d in cube["dates"][idx_sl]],
        "baseline_nav": [round(float(v), 5) for v in nav_base[idx_sl]],
        "kept_nav": [round(float(v), 5) for v in nav_kept[idx_sl]],
        "dropped_nav": [round(float(v), 5) for v in nav_drop[idx_sl]],
    }
    out_doc: Dict[str, Any] = {
        "ok": True, "reaction_mode": "HISTORICAL_REACTION", "asof": cube["cutoff_iso"], "is_replay": bool(cube["is_replay"]),
        "horizon_days": h_days, "tightness": tight,
        "eval_window": {
            "total_days": t_len, "start_date": _store.d8_to_iso(cube["dates"][0]), "end_date": cube["cutoff_iso"],
            "oos_split_date": split_iso, "canonical_20250401_split": is_canon_split,
            "cost_rt_bps": _rm.COST_RT_BPS, "mtm_slots": h_days,
        },
        "base_strategy": base_st_doc, "base_strategy_rules": base_st_rules,
        "selected_factors": f_list, "factor_roles": eff_roles, "factor_neutralize": factor_neut_map,
        "selected_gates": clean_gates, "selected_exits": clean_exits,
        "style_slice": s_slice, "style_norm": s_norm, "mainline_only": bool(mainline_only),
        "purification_waterfall": {"full": waterfall_full, "oos": waterfall_oos},
        "three_col_ledger": {"full": _clean_ledger_doc(led_full), "discovery": _clean_ledger_doc(led_disc), "oos": _clean_ledger_doc(led_oos)},
        "exit_ablation": exit_ablation,
        "orthogonal_slices": {"style_pools": style_rows, "amv_weather": weather_rows},
        "single_factor_scan": {"split_date": split_iso, "horizon_days": h_days, "scanned_count": len(scan_all), "best_partners": best_partners, "worst_clashes": worst_clashes},
        "exit_rule_scan": exit_rule_scan,
        "curves": curves_compact,
        "pack_preview": {
            "pack_id": pack_id, "engine_tier": eng_tier, "status_gate": status_gate, "guard_passed": pack_save_ok,
            "dojo_ready": bool(clean_factors and status_gate == "PASS"),
            "horizon_days": h_days, "sample_days": sample_days, "dsr": pack_metrics["dsr"], "n_trials": int(n_trials),
            "weights": weights, "neutralize_mode": neut_summary, "factor_neutralize": factor_neut_map,
            "metrics": pack_metrics, "pet_card_md": pet_md,
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }
    if include_internal:
        out_doc["_kept_mask"] = kept_full_mask
        out_doc["_codes"] = list(cube["codes"])
        out_doc["_dates_iso"] = [_store.d8_to_iso(d) for d in cube["dates"]]
        if clean_exits and u_out_mat is not None:
            out_doc["_kept_exit_tau"] = _exits.build_kept_exit_tau_matrix(kept_full_mask, u_out_mat, ve_h)
    return out_doc

# -*- coding: utf-8 -*-
"""panel-v2 Quantitative Factor Workbench V1.6 — Thin FastAPI Router (`backend.py`, <= 600 lines)."""
from __future__ import annotations

import contextlib
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib, json, time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gate = _load_sibling(__file__, __package__ or "", "factor", "pet_evolution_gate")
_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_bridge = _load_sibling(__file__, __package__ or "", "factor", "pet_bridge")
_chef = _load_sibling(__file__, __package__ or "", "factor", "kitchen_chef")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_react = _load_sibling(__file__, __package__ or "", "factor", "reaction_lab")

FACTOR_ZOO_CATALOG, EMOTION_V2_REGIMES = _reg.FACTOR_ZOO_CATALOG, _reg.EMOTION_V2_REGIMES
EMOTION_REGIME_LABELS, PET_PERSONA_REGISTRY = _reg.EMOTION_REGIME_LABELS, _gate.PET_PERSONA_REGISTRY
_CATALOG_IC_CACHE: Dict[tuple, Dict[str, tuple]] = {}


class EvalFastReq(BaseModel):
    factors: List[str] = Field(..., min_length=1, max_length=5)
    horizon_days: Literal[5, 10, 20] = 5
    neutralize_mode: Literal["default", "none", "size_only", "ind_and_size"] = "default"
    combine_mode: Literal["equal", "rank_average", "icir_weighted", "custom"] = "equal"
    custom_weights: Optional[Dict[str, float]] = None
    enabled_regimes: List[str] = Field(default_factory=lambda: list(EMOTION_V2_REGIMES))
    selected_gates: List[str] = Field(default_factory=list)
    factor_roles: Dict[str, Literal["score", "filter", "veto"]] = Field(default_factory=dict)
    mainline_only: bool = False
    style_slice: Literal["all", "dividend", "whitehorse", "growth", "hotmoney"] = "all"
    style_norm: Literal["size_neutral", "raw_share"] = "size_neutral"
    owner_pet: Optional[str] = None
    slot: Optional[Literal["pool_filter", "wake_trigger", "size_multiplier", "risk_veto"]] = None
    recipe_mode: Literal["standard", "fast_stir", "slow_stew", "weather_special", "strategy_reaction"] = "standard"
    base_strategy_id: str = ""
    custom_signals_text: str = Field(default="", max_length=40000)
    asof: str = ""


class ReactReq(BaseModel):
    base_strategy_id: str = Field(..., min_length=1, max_length=96)
    factors: List[str] = Field(default_factory=list, max_length=5)
    factor_roles: Dict[str, Literal["score", "filter", "veto"]] = Field(default_factory=dict)
    selected_gates: List[str] = Field(default_factory=list)
    custom_signals_text: str = Field(default="", max_length=40000)
    horizon_days: Literal[5, 10, 20] = 20
    mainline_only: bool = False
    style_slice: Literal["all", "dividend", "whitehorse", "growth", "hotmoney"] = "all"
    style_norm: Literal["size_neutral", "raw_share"] = "size_neutral"
    asof: str = ""


class ArenaReq(BaseModel):
    strategy_source: Literal["basket", "builtin_peer", "custom_signals"] = "basket"
    factors: List[str] = Field(default_factory=list, max_length=5)
    factor_roles: Dict[str, Literal["score", "filter", "veto"]] = Field(default_factory=dict)
    builtin_peer_id: str = "peer_b2"
    custom_signals_text: str = Field(default="", max_length=40000)
    peer_benchmark_id: str = "peer_b2"
    horizon_days: Literal[5, 10, 20] = 5
    mainline_only: bool = False
    style_slice: Literal["all", "dividend", "whitehorse", "growth", "hotmoney"] = "all"
    style_norm: Literal["size_neutral", "raw_share"] = "size_neutral"
    asof: str = ""


class ProposePetCardReq(EvalFastReq):
    owner_pet: str
    hypothesis: str = Field(..., min_length=1, max_length=280)
    trigger_source: Literal["sentinel_2100", "post_dojo", "intraday"] = "post_dojo"


class ApprovePetCardReq(BaseModel):
    approved: bool = True


_TZ_CN = timezone(timedelta(hours=8))


def _server_clock_state(ctx: Any) -> Tuple[datetime, bool, bool]:
    tc = getattr(ctx, "trade_clock", None)
    if tc is not None:
        now_dt = tc._effective_now() if hasattr(tc, "_effective_now") else datetime.now(_TZ_CN).replace(tzinfo=None)
        is_td = bool(tc.is_trading_day(now_dt.date())) if hasattr(tc, "is_trading_day") else (now_dt.weekday() < 5)
        tc_intra = (hasattr(tc, "market_phase") and tc.market_phase(now_dt) == "intraday") or (hasattr(tc, "in_continuous_session") and tc.in_continuous_session(now_dt))
        return now_dt, is_td, bool(tc_intra or _gate.is_intraday_trading_window(now_dt, is_trading_day=is_td))
    now_dt = datetime.now(_TZ_CN).replace(tzinfo=None)
    is_td = now_dt.weekday() < 5
    return now_dt, is_td, _gate.is_intraday_trading_window(now_dt, is_trading_day=is_td)


def _safe_pack_id(cutoff_d8: str, formula_hash: str) -> str:
    alpha = "".join(chr(ord("a") + (int(ch, 16) % 26)) for ch in formula_hash[:6])
    ym = f"{cutoff_d8[2:4]}m{cutoff_d8[4:6]}d{cutoff_d8[6:8]}" if len(cutoff_d8) == 8 else "v1"
    return f"fp_{ym}_{alpha}"


def _bump_trials(ctx: Any, in_replay: bool, eff_d8: str = "", eff_ts14: str = "", trial_sig: str = "", alias_sigs: Tuple[str, ...] = ()) -> int:
    if in_replay:
        return max(1, len(_list_visible_fpacks(ctx, eff_d8, eff_ts14)) + 1)
    fp, cur, last_sigs = Path(ctx.data_dir) / "workbench_trials.json", 0, set()
    if fp.is_file():
        with contextlib.suppress(Exception):
            doc = json.loads(fp.read_text(encoding="utf-8"))
            cur = int(doc.get("n_trials") or 0)
            last_sigs = {str(s) for s in (doc.get("last_sigs") or ([doc["last_sig"]] if doc.get("last_sig") else [])) if s}
    if trial_sig and cur > 0 and trial_sig in last_sigs:
        return cur
    new_sigs = [s for s in (trial_sig, *alias_sigs) if s]
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"n_trials": cur + 1, "last_sig": trial_sig, "last_sigs": new_sigs}, ensure_ascii=False), encoding="utf-8")
    return cur + 1


def _list_visible_fpacks(ctx: Any, eff_d8: str, eff_ts14: str = "") -> List[Dict[str, Any]]:
    return [{k: v for k, v in it.items() if k != "_dir"} for it in _usr.list_visible_fpacks(ctx, eff_d8, eff_ts14)]


def _run_evaluation(ctx: Any, req: EvalFastReq, *, n_trials_override: Optional[int] = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    cube, fmap = _store.get_or_build_cube(ctx, asof=req.asof), _reg.get_factor_map()
    if not (enabled_regs := [r for r in req.enabled_regimes if r in EMOTION_V2_REGIMES]):
        raise HTTPException(status_code=400, detail="至少需要点亮 1 个情绪 v2.1 市场状态")
    muted_regs = [r for r in EMOTION_V2_REGIMES if r not in enabled_regs]
    clean_gates: List[str] = []
    for gid in dict.fromkeys(req.selected_gates):
        if gid not in _gates.MARKET_GATE_IDS:
            raise HTTPException(status_code=400, detail=f"未知大盘总闸门 ID: {gid}")
        clean_gates.append(gid)

    style_data = _styles.get_or_build_style_pools(ctx, cube)
    try:
        eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    is_sliced, ctag = (s_slice != "all"), f"{req.style_slice}:{req.style_norm}"

    clean_factors, uses_fund, neut_set = {}, is_sliced, set()
    for fid in dict.fromkeys(req.factors):
        if (sp := fmap.get(fid)) is None:
            raise HTTPException(status_code=400, detail=f"未知因子 ID: {fid}")
        if fid not in cube["factor_idx"]:
            raise HTTPException(status_code=400, detail=f"因子 {sp.cn_name} 当前不可用：{cube['unavailable'].get(fid, '暂缺数据')}")
        eff_n = sp.default_neutralize if req.neutralize_mode == "default" else req.neutralize_mode
        neut_set.add(eff_n)
        uses_fund = uses_fund or (sp.tier == "C_PIT_FUNDAMENTAL")
        clean_factors[fid] = _store.get_clean_factor_matrix(cube, fid, eff_n, mainline_only=req.mainline_only, custom_univ=eff_univ if is_sliced else None, cache_tag=ctag if is_sliced else "")

    min_stks = 10 if (is_sliced or req.mainline_only or len(cube["codes"]) < 60) else 30
    fwd_full = _store.compute_forward_open_returns(cube["open_prices"], req.horizon_days)
    clean_roles = {k: str(v) for k, v in (req.factor_roles or {}).items() if k in clean_factors and v in ("filter", "veto")}
    comp_sig, weights = _arena.apply_factor_roles(
        clean_factors, eff_univ, clean_roles,
        combine_mode="equal" if req.combine_mode == "custom" else req.combine_mode,
        fwd_returns_for_icir=fwd_full if req.combine_mode == "icir_weighted" else None,
        horizon_days=req.horizon_days, custom_weights=req.custom_weights if req.combine_mode == "custom" else None,
    )
    tape = _gates.get_or_build_market_tape(ctx, cube)
    mkt_mask_full = _gates.build_combined_gate_mask(tape, clean_gates)
    t_len, is_weather, user_reg_cnt = len(cube["dates"]), (req.recipe_mode == "weather_special"), len(enabled_regs)
    w_disc_days: Optional[int] = None
    if is_weather:
        enabled_regs, t_mid, w_disc_days = _chef._discover_causal_weather_regimes(
            comp_sig, cube["open_prices"], eff_univ, cube["regimes"], req.horizon_days, min_stks,
            mkt_gate_mask=mkt_mask_full if clean_gates else None,
        )
        muted_regs = [r for r in EMOTION_V2_REGIMES if r not in enabled_regs]
        sl_ev = slice(t_mid, t_len)
    else:
        sl_ev = slice(0, t_len)

    sig_s, op_s, univ_s = comp_sig[sl_ev], cube["open_prices"][sl_ev], eff_univ[sl_ev]
    cb_s, cs_s, regs_s, dates_s = cube["can_buy_open"][sl_ev], cube["can_sell_open"][sl_ev], cube["regimes"][sl_ev], cube["dates"][sl_ev]
    fwd_h = _store.compute_forward_open_returns(op_s, req.horizon_days)
    gate_mask = np.array([r in set(enabled_regs) for r in regs_s], dtype=bool) & mkt_mask_full[sl_ev]
    ic_all = _math.evaluate_factor_ic(sig_s, fwd_h, univ_s, horizon_days=req.horizon_days, regime_states=regs_s, min_stocks=min_stks)
    ic_res = _math.evaluate_factor_ic(sig_s, fwd_h, univ_s & gate_mask[:, None], horizon_days=req.horizon_days, min_stocks=min_stks)
    bt_res = _math.simulate_quantile_backtest(sig_s, op_s, univ_s, cb_s, cs_s, horizon_days=req.horizon_days, active_regime_mask=gate_mask, min_stocks=min_stks)

    ic_decay, sl_dec = {}, slice(max(0, len(dates_s) - 130), len(dates_s))
    for dh in (1, 5, 10, 20):
        if dh == req.horizon_days and req.recipe_mode == "standard":
            ic_decay[str(dh)] = round(float(ic_res["ic_mean"]), 5)
        elif len(dates_s[sl_dec]) > dh + 5:
            fd = _store.compute_forward_open_returns(op_s[sl_dec], dh)
            ic_decay[str(dh)] = round(float(_math.evaluate_factor_ic(sig_s[sl_dec], fd, univ_s[sl_dec], horizon_days=dh, min_stocks=min_stks)["ic_mean"]), 5)
        else:
            ic_decay[str(dh)] = 0.0

    tail = slice(max(0, t_len - 60), t_len, 3)
    ref_zoo = {fid: cube["tensor"][tail, :, idx].astype(np.float64) for fid, idx in cube["factor_idx"].items() if fid not in clean_factors}
    red_res = _math.check_zoo_redundancy(comp_sig[tail], ref_zoo, eff_univ[tail], max_corr=0.70, min_stocks=min_stks)

    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, req.asof)
    f_key, ml_bit = ",".join(sorted(clean_factors)), int(bool(req.mainline_only))
    v16_ext = (f"|g:{','.join(sorted(clean_gates))}" if clean_gates else "") + (f"|r:{','.join(f'{k}:{v}' for k, v in sorted(clean_roles.items()))}" if clean_roles else "") + (f"|s:{s_slice}:{s_norm}" if is_sliced else "")
    if is_weather:
        trial_sig = f"weather|{f_key}|{ml_bit}{v16_ext}"
    elif req.recipe_mode in ("fast_stir", "slow_stew"):
        trial_sig = f"{f_key}|{','.join(sorted(r for r in req.enabled_regimes if r in EMOTION_V2_REGIMES))}|{ml_bit}{v16_ext}"
    else:
        trial_sig = f"standard|{f_key}|{req.horizon_days}|{','.join(sorted(enabled_regs))}|{ml_bit}{v16_ext}"
    raw_trials = n_trials_override if n_trials_override is not None else _bump_trials(ctx, cube["is_replay"], cube["cutoff_d8"], eff_ts14, trial_sig)
    penalty = _chef.compute_recipe_trial_penalty(req.recipe_mode, user_reg_cnt, len(clean_gates), is_sliced)
    n_trials = int(raw_trials) + penalty
    active_bt_days = int(np.sum(gate_mask[1:-1])) if len(gate_mask) > 2 else int(ic_res["valid_days"])
    sample_n = min(active_bt_days, int(ic_res["valid_days"])) if int(ic_res["valid_days"]) > 0 else 0

    dsr_full = _gate.compute_deflated_sharpe_ratio(float(bt_res["excess_sharpe"]), max(20, len(bt_res["excess_daily_returns"])), n_trials, skewness=float(bt_res["skewness"]), raw_kurtosis=float(bt_res["raw_kurtosis"]))
    if sample_n < _chef.MIN_SIGNATURE_SAMPLE_DAYS or (is_weather and (w_disc_days is None or w_disc_days < 10)):
        dsr_val = 0.0
    elif bool(clean_gates) or len(enabled_regs) < len(EMOTION_V2_REGIMES) or is_weather:
        act_r = np.asarray(bt_res["excess_daily_returns"], dtype=np.float64)
        act_r = act_r[np.abs(act_r) > 1e-12]
        if len(act_r) >= 5 and float(np.std(act_r, ddof=1)) > 1e-12:
            sr_act = float(np.mean(act_r) / np.std(act_r, ddof=1) * np.sqrt(242.0))
            dsr_val = min(dsr_full, _gate.compute_deflated_sharpe_ratio(sr_act, max(20, sample_n), n_trials))
        else:
            dsr_val = 0.0
    else:
        dsr_val = dsr_full

    neut_tag = next(iter(neut_set)) if len(neut_set) == 1 else "ind_and_size"
    f_hash = _io.compute_formula_hash(weights, neut_tag, req.horizon_days, clean_roles, clean_gates, s_slice, s_norm)
    full_hash = hashlib.sha256(f"{req.recipe_mode}|{f_hash}|{','.join(sorted(enabled_regs))}|{int(bool(req.mainline_only))}{v16_ext}".encode("utf-8")).hexdigest()[:12]
    pack_id = _safe_pack_id(cube["cutoff_d8"], full_hash)

    if req.recipe_mode != "standard":
        status_gate = _chef._classify_dish(
            recipe_id=req.recipe_mode, active_days=sample_n, total_days=max(1, len(dates_s) - 2),
            dsr=dsr_val, n_trials_eff=n_trials, ic_mean=float(ic_res["ic_mean"]),
            icir_ann=float(ic_res["icir_ann"]), ann_excess=float(bt_res["ann_excess_return"]),
            max_dd=float(bt_res["excess_max_dd"]), turnover=float(bt_res["ann_one_way_turnover"]),
            blocked_buy=float(bt_res["tradability_audit"]["blocked_buy_ratio"]),
            max_corr=float(red_res["max_abs_corr"]), disc_days=w_disc_days,
        )["status_gate"]
    else:
        ic_ok, icir_ok = abs(float(ic_res["ic_mean"])) >= 0.03, abs(float(ic_res["icir_ann"])) >= 0.50
        sample_ok = sample_n >= _chef.MIN_SIGNATURE_SAMPLE_DAYS
        ex_ok, corr_ok, dsr_ok = float(bt_res["ann_excess_return"]) > 0.0, float(red_res["max_abs_corr"]) < 0.70, float(dsr_val) >= 0.90
        status_gate = "PASS" if (sample_ok and ic_ok and icir_ok and ex_ok and corr_ok and dsr_ok) else ("WARN_OVERFIT" if (sample_ok and ic_ok and ex_ok and not dsr_ok) else "FAIL")

    metrics: Dict[str, Any] = {
        "valid_days": int(sample_n), "recipe_mode": req.recipe_mode, "discovery_days": w_disc_days,
        "selected_gates": clean_gates, "factor_roles": clean_roles, "style_slice": s_slice, "style_norm": s_norm,
        "ic_mean": round(float(ic_res["ic_mean"]), 5), "ic_std": round(float(ic_res["ic_std"]), 5),
        "icir": round(float(ic_res["icir"]), 4), "icir_ann": round(float(ic_res["icir_ann"]), 4), "nw_t_stat": round(float(ic_res["nw_t_stat"]), 3),
        "ic_pos_rate": round(float(ic_res["ic_pos_rate"]), 4), "ann_top_net_return": round(float(bt_res["ann_top_net_return"]), 5),
        "ann_excess_return": round(float(bt_res["ann_excess_return"]), 5), "excess_sharpe": round(float(bt_res["excess_sharpe"]), 4),
        "excess_max_dd": round(float(bt_res["excess_max_dd"]), 5), "monotonicity": round(float(bt_res["monotonicity"]), 4),
        "ann_one_way_turnover": round(float(bt_res["ann_one_way_turnover"]), 3), "skewness": round(float(bt_res["skewness"]), 4),
        "raw_kurtosis": round(float(bt_res["raw_kurtosis"]), 4), "n_trials": int(n_trials), "dsr": round(float(dsr_val), 4),
        "max_zoo_corr": round(float(red_res["max_abs_corr"]), 4), "cost_round_trip_bps": float(bt_res["tradability_audit"]["cost_round_trip_bps"]),
        "regime_ic": ic_all["regime_ic"],
    }
    has_pet = req.owner_pet in PET_PERSONA_REGISTRY
    slot = req.slot or (PET_PERSONA_REGISTRY[req.owner_pet].preferred_slot if has_pet else "pool_filter")
    pet_md = _io.render_pet_card_md(pack_id, "local_fast", status_gate, cube["cutoff_iso"], req.horizon_days, metrics["cost_round_trip_bps"], weights, metrics, enabled_regs, muted_regs, owner_pet=req.owner_pet if has_pet else None, slot=slot if has_pet else None, factor_roles=clean_roles, selected_gates=clean_gates, style_slice=s_slice, style_norm=s_norm)
    return {
        "cube": cube, "comp_sig": comp_sig[sl_ev], "bt_res": bt_res, "uses_fund": uses_fund, "neut_tag": neut_tag, "enabled_regs": enabled_regs, "muted_regs": muted_regs, "clean_roles": clean_roles, "clean_gates": clean_gates, "style_slice": s_slice, "style_norm": s_norm, "slot": slot, "dates_eval": dates_s,
        "response": {
            "ok": True, "pack_id": pack_id, "asof": cube["cutoff_iso"], "is_replay": cube["is_replay"], "status_gate": status_gate,
            "horizon_days": req.horizon_days, "neutralize_mode": neut_tag, "combine_mode": req.combine_mode, "mainline_only": req.mainline_only,
            "style_slice": s_slice, "style_norm": s_norm,
            "weights": weights, "metrics": metrics, "q_terminal_returns": bt_res["q_terminal_returns"], "tradability_audit": bt_res["tradability_audit"],
            "ic_decay": ic_decay, "redundancy": {"passed": red_res["passed"], "max_abs_corr": red_res["max_abs_corr"], "conflict_factor": red_res["conflict_factor"]},
            "curves": {"dates": [_store.d8_to_iso(d) for d in dates_s[1:-1]], "q_navs": [[round(float(v), 5) for v in row] for row in bt_res["q_navs"]], "bench_nav": [round(float(v), 5) for v in bt_res["bench_nav"]], "excess_nav": [round(float(v), 5) for v in bt_res["excess_nav"]]},
            "enabled_regimes": enabled_regs, "muted_regimes": muted_regs, "selected_gates": clean_gates, "factor_roles": clean_roles,
            "pet_card_md": pet_md, "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        },
    }


def register(ctx: Any) -> APIRouter:
    router = APIRouter()

    @router.get("/catalog")
    def get_catalog(asof: str = Query(default=""), refresh: bool = Query(default=False)) -> Dict[str, Any]:
        try:
            cube = _store.get_or_build_cube(ctx, asof=asof, force_rebuild=refresh)
        except RuntimeError as exc:
            if "样本不足" not in str(exc):
                raise
            eff_d8, _, in_rep = _store.resolve_effective_clock(ctx, asof)
            iso = f"{eff_d8[:4]}-{eff_d8[4:6]}-{eff_d8[6:8]}" if len(eff_d8) == 8 else eff_d8
            factors_empty = [_chef.enrich_catalog_factor({"factor_id": sp.factor_id, "cn_name": sp.cn_name, "tier": sp.tier, "family": sp.family, "direction": sp.direction, "default_neutralize": sp.default_neutralize, "pit_source": sp.pit_source, "description": sp.description, "available": False, "unavailable_reason": str(exc), "ic_60d": 0.0, "icir_60d": 0.0}) for sp in FACTOR_ZOO_CATALOG]
            return {
                "ok": True, "degraded": True, "degraded_reason": str(exc),
                "asof": iso, "asof_d8": eff_d8, "is_replay": in_rep,
                "universe_summary": {"total_candidates": 0, "active_on_asof": 0, "mainline_on_asof": 0, "eval_days": 0, "min_mktcap_yi": 40},
                "current_regime": "STATE_DIVERGE",
                "regimes": [{"id": st, "label": EMOTION_REGIME_LABELS[st], "days": 0} for st in EMOTION_V2_REGIMES],
                "stalls": list(_chef.MARKET_STALLS),
                "gate_stall": dict(_gates.MARKET_GATE_STALL), "market_gates": [], "current_market": {},
                "peers_catalog": list(_arena.PEER_SPECS),
                "style_ready": False,
                "style_pools": [{"pool_id": pid, "label": lb, "desc": ds, "available": pid == "all", "active_on_asof": 0, "avg_daily_stocks": 0} for pid, lb, ds in _styles.STYLE_POOL_SPECS],
                "style_pools_by_norm": {},
                "style_norms": [{"id": a, "label": b, "desc": c} for a, b, c in _styles.STYLE_NORM_SPECS],
                "style_unlock_guide": dict(_styles.STYLE_UNLOCK_GUIDE),
                "user_strategies": _usr.list_user_strategies(ctx, asof=asof)["strategies"],
                "factors": factors_empty, "pets": [], "counts": {"fpacks": 0, "pending_approval": 0},
            }
        t_len, in_rep, sl60 = len(cube["dates"]), bool(cube["is_replay"]), slice(max(0, len(cube["dates"]) - 66), len(cube["dates"]))
        ic_key = (cube.get("cache_scope"), cube["cutoff_d8"], in_rep, t_len, len(cube["codes"]))
        ic_file = Path(ctx.data_dir) / "cache" / f"catalog_ic60_{cube['cutoff_d8']}_{t_len}_{len(cube['codes'])}.json"
        if not in_rep and not refresh and ic_key not in _CATALOG_IC_CACHE and ic_file.is_file():
            with contextlib.suppress(Exception):
                _CATALOG_IC_CACHE[ic_key] = {k: tuple(v) for k, v in json.loads(ic_file.read_text(encoding="utf-8")).items()}
        if refresh or ic_key not in _CATALOG_IC_CACHE:
            fwd5, univ60, min_stks = _store.compute_forward_open_returns(cube["open_prices"][sl60], 5), cube["universe_mask"][sl60], (15 if len(cube["codes"]) < 60 else 30)
            snap: Dict[str, tuple] = {}
            for sp in FACTOR_ZOO_CATALOG:
                if sp.factor_id in cube["factor_idx"] and len(cube["dates"][sl60]) > 8:
                    raw60 = cube["tensor"][sl60, :, cube["factor_idx"][sp.factor_id]].astype(np.float64)
                    cm60 = _math.preprocess_cross_section(raw60, univ60, sp.default_neutralize, cube["log_mktcap"][sl60], cube["industry_codes"], min_stocks=min_stks)
                    ev = _math.evaluate_factor_ic(cm60, fwd5, univ60, horizon_days=5, min_stocks=min_stks)
                    snap[sp.factor_id] = (round(float(ev["ic_mean"]), 5), round(float(ev["icir_ann"]), 3))
            _CATALOG_IC_CACHE[ic_key] = snap
            if not in_rep:
                with contextlib.suppress(Exception):
                    ic_file.parent.mkdir(parents=True, exist_ok=True)
                    ic_file.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        snap_map = _CATALOG_IC_CACHE[ic_key]
        factors_out: List[Dict[str, Any]] = []
        for sp in FACTOR_ZOO_CATALOG:
            avail = sp.factor_id in cube["factor_idx"]
            ic60, icir60 = snap_map.get(sp.factor_id, (0.0, 0.0))
            factors_out.append(_chef.enrich_catalog_factor({"factor_id": sp.factor_id, "cn_name": sp.cn_name, "tier": sp.tier, "family": sp.family, "direction": sp.direction, "default_neutralize": sp.default_neutralize, "pit_source": sp.pit_source, "description": sp.description, "available": avail, "unavailable_reason": None if avail else cube["unavailable"].get(sp.factor_id, "暂缺数据源"), "ic_60d": ic60, "icir_60d": icir60}))

        _, eff_ts14, _ = _store.resolve_effective_clock(ctx, asof)
        ledger, card_meta = _bridge.load_pet_ledger(ctx)
        proj = _bridge.project_ledger_asof(ledger, card_meta, cube["cutoff_d8"], eff_ts14=eff_ts14, strict_pit=True)
        pets_out = [{"pet_name": nm, "style_title": sp.style_title, "allowed_families": sorted(sp.allowed_families), "forbidden_factors": sorted(sp.forbidden_factors), "target_prior": sp.target_prior, "preferred_slot": sp.preferred_slot, "max_equipped_cards": sp.max_equipped_cards, "weekly_trial_cap": sp.weekly_trial_cap, "cumulative_trials": proj["cumulative_trials"].get(nm, 0), "active_equipped_count": sum(1 for c in proj["cards"] if c["owner_pet"] == nm and c["status"] in ("EQUIPPED_LIVE", "WATCH"))} for nm, sp in PET_PERSONA_REGISTRY.items()]
        fpacks = _list_visible_fpacks(ctx, cube["cutoff_d8"], eff_ts14)
        pending = sum(1 for c in proj["cards"] if c["status"] == "AWAITING_HUMAN_APPROVAL")
        reg_cnts = {st: sum(1 for r in cube["regimes"] if r == st) for st in EMOTION_V2_REGIMES}
        tape = _gates.get_or_build_market_tape(ctx, cube)
        s_data = _styles.get_or_build_style_pools(ctx, cube, force_rebuild=refresh)
        return {
            "ok": True, "asof": cube["cutoff_iso"], "asof_d8": cube["cutoff_d8"], "is_replay": cube["is_replay"],
            "universe_summary": {"total_candidates": len(cube["codes"]), "active_on_asof": int(np.sum(cube["universe_mask"][-1])), "mainline_on_asof": int(np.sum(cube["universe_mask"][-1] & cube["mainline_mask"][-1])), "eval_days": t_len, "min_mktcap_yi": 40},
            "current_regime": cube["regimes"][-1] if cube["regimes"] else "STATE_DIVERGE",
            "regimes": [{"id": st, "label": EMOTION_REGIME_LABELS[st], "days": reg_cnts[st]} for st in EMOTION_V2_REGIMES],
            "stalls": list(_chef.MARKET_STALLS),
            "gate_stall": dict(_gates.MARKET_GATE_STALL), "market_gates": tape["gates_meta"], "current_market": tape["current_summary"],
            "peers_catalog": list(_arena.PEER_SPECS),
            "style_ready": s_data["style_ready"],
            "style_pools": s_data["summary_by_norm"]["size_neutral"],
            "style_pools_by_norm": s_data["summary_by_norm"],
            "style_norms": [{"id": a, "label": b, "desc": c} for a, b, c in _styles.STYLE_NORM_SPECS],
            "style_unlock_guide": s_data["unlock_guide"],
            "user_strategies": _usr.list_user_strategies(ctx, asof=asof)["strategies"],
            "factors": factors_out, "pets": pets_out, "counts": {"fpacks": len(fpacks), "pending_approval": pending},
        }

    @router.post("/eval_fast")
    def post_eval_fast(req: EvalFastReq) -> Dict[str, Any]:
        return _run_evaluation(ctx, req)["response"]

    @router.post("/cook")
    def post_cook_basket(req: EvalFastReq) -> Dict[str, Any]:
        try:
            return _chef.cook_basket(
                ctx, factors=req.factors, enabled_regimes=req.enabled_regimes,
                selected_gates=req.selected_gates, factor_roles=req.factor_roles,
                mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm,
                owner_pet=req.owner_pet, slot=req.slot,
                asof=req.asof, bump_trials_fn=_bump_trials, safe_pack_id_fn=_safe_pack_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/user_strategies")
    def get_user_strategies(asof: str = Query(default="")) -> Dict[str, Any]:
        return _usr.list_user_strategies(ctx, asof=asof)

    @router.post("/react")
    def post_strategy_reaction(req: ReactReq) -> Dict[str, Any]:
        try:
            return _react.run_strategy_factor_reaction(
                ctx, base_strategy_id=req.base_strategy_id, factors=req.factors,
                factor_roles=req.factor_roles, selected_gates=req.selected_gates,
                custom_signals_text=req.custom_signals_text, mainline_only=req.mainline_only,
                style_slice=req.style_slice, style_norm=req.style_norm,
                horizon_days=req.horizon_days, asof=req.asof,
                bump_trials_fn=_bump_trials, safe_pack_id_fn=_safe_pack_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/arena")
    def post_strategy_arena(req: ArenaReq) -> Dict[str, Any]:
        try:
            return _arena.run_strategy_arena(
                ctx, strategy_source=req.strategy_source, factors=req.factors, factor_roles=req.factor_roles,
                builtin_peer_id=req.builtin_peer_id, custom_signals_text=req.custom_signals_text,
                peer_benchmark_id=req.peer_benchmark_id, horizon_days=req.horizon_days,
                mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm, asof=req.asof,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/fpacks")
    def get_fpacks(asof: str = Query(default="")) -> Dict[str, Any]:
        eff_d8, eff_ts14, in_rep = _store.resolve_effective_clock(ctx, asof)
        return {"ok": True, "asof": _store.d8_to_iso(eff_d8), "is_replay": in_rep, "items": _list_visible_fpacks(ctx, eff_d8, eff_ts14)}

    @router.post("/fpacks")
    def post_create_fpack(req: EvalFastReq) -> Dict[str, Any]:
        live_d8, now_ts14, in_rep = _store.resolve_effective_clock(ctx, "")
        if in_rep or _store.resolve_effective_asof(ctx, req.asof)[1]:
            raise HTTPException(status_code=403, detail="SimReadOnly: 回放态禁止签发持久化 .fpack 因子包")
        if req.asof and norm_d8(req.asof) != live_d8:
            raise HTTPException(status_code=400, detail="持久化 .fpack 因子包仅允许基于当前最新 PIT 截面签发，禁止回填历史截止日")
        has_base_st = bool(req.base_strategy_id and req.base_strategy_id != "universe_default")
        if has_base_st:
            try:
                rx = _react.run_strategy_factor_reaction(
                    ctx, base_strategy_id=req.base_strategy_id, factors=req.factors, factor_roles=req.factor_roles,
                    selected_gates=req.selected_gates, custom_signals_text=req.custom_signals_text,
                    mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm,
                    horizon_days=req.horizon_days, asof=req.asof, bump_trials_fn=_bump_trials, safe_pack_id_fn=_safe_pack_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if rx.get("reaction_mode") != "HISTORICAL_REACTION" or not rx["pack_preview"]["guard_passed"]:
                raise HTTPException(status_code=400, detail="该策略×因子提纯组合未达过关标准（需为 ≥5 日历史信号流且盲测/提纯正增益通过校验）")
            pv, cv, out_dir = rx["pack_preview"], rx["curves"], Path(ctx.data_dir) / "fpacks"
            has_pet = req.owner_pet in PET_PERSONA_REGISTRY
            slot_v = req.slot or (PET_PERSONA_REGISTRY[req.owner_pet].preferred_slot if has_pet else "pool_filter")
            b_nav = np.asarray(cv["baseline_nav"] or [1.0], dtype=np.float64)
            k_nav = np.asarray(cv["kept_nav"] or [1.0], dtype=np.float64)
            d_nav = np.asarray(cv["dropped_nav"] or [1.0], dtype=np.float64)
            q_navs = np.vstack([d_nav, 0.5 * (d_nav + b_nav), b_nav, 0.5 * (b_nav + k_nav), k_nav])
            ex_nav = k_nav / np.maximum(b_nav, 1e-8)
            zpath = _io.write_fpack(
                out_dir, pv["pack_id"], rx["asof"], pv["horizon_days"], "ind_and_size", True,
                pv["weights"], pv["metrics"], list(EMOTION_V2_REGIMES), [], q_navs, b_nav, ex_nav,
                dates=cv["dates"], engine_tier="reaction_v18", owner_pet=req.owner_pet if has_pet else None,
                slot=slot_v if has_pet else None, make_zip=True, created_ts14=now_ts14,
                factor_roles=rx["factor_roles"], selected_gates=rx["selected_gates"],
                style_slice=rx["style_slice"], style_norm=rx["style_norm"],
                mainline_only=req.mainline_only, base_strategy=rx.get("base_strategy_rules") or rx["base_strategy"],
            )
            _io.validate_fpack_pit(out_dir / f"{pv['pack_id']}.fpack", require_pass_for_sim=False)
            return {"ok": True, "pack_id": pv["pack_id"], "zip_name": zpath.name, "evaluation": rx}
        ev = _run_evaluation(ctx, req)
        resp, cube, bt, out_dir, has_pet = ev["response"], ev["cube"], ev["bt_res"], Path(ctx.data_dir) / "fpacks", (req.owner_pet in PET_PERSONA_REGISTRY)
        if req.recipe_mode != "standard" and resp["status_gate"] != "PASS":
            m = resp["metrics"]
            raise HTTPException(status_code=400, detail=f"未达招牌过关门槛（有效样本 N={m['valid_days']}天, DSR={m['dsr']:.2f}），禁止收录为私房招牌配方")
        zpath = _io.write_fpack(out_dir, resp["pack_id"], cube["cutoff_iso"], req.horizon_days, ev["neut_tag"], ev["uses_fund"], resp["weights"], resp["metrics"], ev["enabled_regs"], ev["muted_regs"], bt["q_navs"], bt["bench_nav"], bt["excess_nav"], signal_matrix=ev["comp_sig"], dates=[_store.d8_to_iso(d) for d in ev["dates_eval"]], owner_pet=req.owner_pet if has_pet else None, slot=ev["slot"] if has_pet else None, make_zip=True, created_ts14=now_ts14, factor_roles=ev["clean_roles"], selected_gates=ev["clean_gates"], style_slice=ev["style_slice"], style_norm=ev["style_norm"], mainline_only=req.mainline_only)
        _io.validate_fpack_pit(out_dir / f"{resp['pack_id']}.fpack", require_pass_for_sim=False)
        return {"ok": True, "pack_id": resp["pack_id"], "zip_name": zpath.name, "evaluation": resp}

    @router.get("/pet_cards")
    def get_pet_cards(asof: str = Query(default="")) -> Dict[str, Any]:
        eff_d8, eff_ts14, in_rep = _store.resolve_effective_clock(ctx, asof)
        ledger, card_meta = _bridge.load_pet_ledger(ctx)
        proj = _bridge.project_ledger_asof(ledger, card_meta, eff_d8, eff_ts14=eff_ts14, strict_pit=True)
        return {"ok": True, "asof": _store.d8_to_iso(eff_d8), "is_replay": in_rep, "cards": proj["cards"], "cumulative_trials": proj["cumulative_trials"], "negative_memories": proj["negative_memories"]}

    @router.post("/pet_cards/propose")
    def post_propose_pet_card(req: ProposePetCardReq) -> Dict[str, Any]:
        live_d8, now_ts14, in_rep = _store.resolve_effective_clock(ctx, "")
        if in_rep or _store.resolve_effective_asof(ctx, req.asof)[1]:
            raise HTTPException(status_code=403, detail="SimReadOnly: 回放态禁止提交宠物实盘进化提案")
        if req.asof and norm_d8(req.asof) != live_d8:
            raise HTTPException(status_code=400, detail="宠物实盘进化提案仅允许基于当前最新 PIT 截面提交，禁止指定历史截止日")
        now_dt, is_td, in_intra = _server_clock_state(ctx)
        if req.trigger_source == "intraday" or in_intra:
            raise HTTPException(status_code=403, detail="Intraday factor mining is strictly forbidden; wait for 21:00 review.")
        fmap, f_list = _reg.get_factor_map(), list(dict.fromkeys(req.factors))
        if len(f_list) > 3:
            raise HTTPException(status_code=400, detail="每张宠物战术卡最多允许 3 个亲和因子（防过拟合上限）")
        if any(f not in fmap for f in f_list):
            raise HTTPException(status_code=400, detail="包含未注册的因子 ID")

        ledger, card_meta = _bridge.load_pet_ledger(ctx)
        iso_wk = f"{now_dt.isocalendar()[0]}-W{now_dt.isocalendar()[1]:02d}"
        h8 = hashlib.sha256(f"{req.owner_pet}|{iso_wk}|{time.time_ns()}".encode("utf-8")).hexdigest()[:8]
        card_id = "gene_" + "".join(chr(ord("a") + (int(c, 16) % 26)) for c in h8)
        has_base_st = bool(req.base_strategy_id and req.base_strategy_id != "universe_default")
        if has_base_st:
            try:
                rx = _react.run_strategy_factor_reaction(
                    ctx, base_strategy_id=req.base_strategy_id, factors=req.factors, factor_roles=req.factor_roles,
                    selected_gates=req.selected_gates, custom_signals_text=req.custom_signals_text,
                    mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm,
                    horizon_days=req.horizon_days, asof=req.asof,
                    bump_trials_fn=lambda *_a, **_k: ledger.cumulative_trials.get(req.owner_pet, 0) + 1,
                    safe_pack_id_fn=_safe_pack_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if rx.get("reaction_mode") != "HISTORICAL_REACTION":
                raise HTTPException(status_code=400, detail="仅具备 ≥5 个历史信号日的策略×因子提纯组合可送入道场三战役盲测")
            pv, cv = rx["pack_preview"], rx["curves"]
            card_pack_id = f"{pv['pack_id']}_{card_id[-6:]}"
            try:
                card = ledger.submit_hypothesis(card_id, req.owner_pet, iso_wk, req.trigger_source, req.hypothesis, f_list, [fmap[f].family for f in f_list], list(EMOTION_V2_REGIMES), card_pack_id, slot=req.slot, now_dt=now_dt, is_trading_day=is_td)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except (KeyError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            m = pv["metrics"]
            card.trial_index = ledger.cumulative_trials.get(req.owner_pet, 1)
            m_card = {**m, "dsr": round(float(m["dsr"]), 4), "n_trials": card.trial_index}
            eff_gate = _io.evaluate_reaction_status_gate(m_card)
            card.val_ic_mean, card.val_icir, card.val_ann_excess, card.val_dsr = float(m["ic_mean"]), float(m["icir_ann"]), float(m["ann_excess_return"]), float(m_card["dsr"])
            if pv.get("dojo_ready") and eff_gate == "PASS":
                card.status = "DOJO_CANDIDATE"
            else:
                corr_note = f", max_corr={float(m.get('max_zoo_corr', 0.0)):.2f}>=0.70" if float(m.get("max_zoo_corr", 0.0)) >= 0.70 else ""
                card.status, card.reject_reason = "REJECTED_FAST", f"未过策略×因子提纯门禁(N={pv['sample_days']}天, DSR={m_card['dsr']:.2f}{corr_note}, 需N>=30、corr<0.70且DSR>=0.85)"
            if card.status == "DOJO_CANDIDATE":
                out_dir = Path(ctx.data_dir) / "fpacks"
                b_nav, k_nav, d_nav = np.asarray(cv["baseline_nav"] or [1.0], dtype=np.float64), np.asarray(cv["kept_nav"] or [1.0], dtype=np.float64), np.asarray(cv["dropped_nav"] or [1.0], dtype=np.float64)
                q_navs = np.vstack([d_nav, 0.5 * (d_nav + b_nav), b_nav, 0.5 * (b_nav + k_nav), k_nav])
                _io.write_fpack(out_dir, card_pack_id, rx["asof"], pv["horizon_days"], "ind_and_size", True, pv["weights"], m_card, list(EMOTION_V2_REGIMES), [], q_navs, b_nav, k_nav / np.maximum(b_nav, 1e-8), dates=cv["dates"], engine_tier="reaction_v18", owner_pet=req.owner_pet, slot=card.slot, make_zip=True, created_ts14=now_ts14, factor_roles=rx["factor_roles"], selected_gates=rx["selected_gates"], style_slice=rx["style_slice"], style_norm=rx["style_norm"], mainline_only=req.mainline_only, base_strategy=rx.get("base_strategy_rules") or rx["base_strategy"])
                try:
                    _bridge.run_blind_dojo_graduation(ctx, ledger, card_id, out_dir / f"{card_pack_id}.fpack", effective_asof=live_d8)
                except (PermissionError, ValueError) as exc:
                    card.status, card.reject_reason = "REJECTED_FAST", str(exc)
            _bridge.record_card_proposal_meta(card_meta, ledger.cards[card_id], cutoff_d8=live_d8, proposed_ts=now_ts14)
            _bridge.save_pet_ledger(ctx, ledger, card_meta)
            return {"ok": True, "card": {**asdict(ledger.cards[card_id]), **card_meta[card_id]}, "evaluation": rx}
        ev = _run_evaluation(ctx, req, n_trials_override=ledger.cumulative_trials.get(req.owner_pet, 0) + 1)
        resp, cube, bt = ev["response"], ev["cube"], ev["bt_res"]
        card_pack_id = f"{resp['pack_id']}_{card_id[-6:]}"
        try:
            card = ledger.submit_hypothesis(card_id, req.owner_pet, iso_wk, req.trigger_source, req.hypothesis, f_list, [fmap[f].family for f in f_list], ev["enabled_regs"], card_pack_id, slot=req.slot, now_dt=now_dt, is_trading_day=is_td)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        m = resp["metrics"]
        ledger.evaluate_fast_gate(card_id, float(m["ic_mean"]), float(m["icir_ann"]), float(m["ann_excess_return"]), float(m["excess_sharpe"]), max(20, len(bt["excess_daily_returns"])), float(m["skewness"]), float(m["raw_kurtosis"]), float(m["max_zoo_corr"]), max_allowed_corr=0.70)
        if resp["status_gate"] != "PASS" and card.status == "DOJO_CANDIDATE":
            card.status = "REJECTED_FAST"
            card.val_dsr = float(m["dsr"])
            card.reject_reason = f"未过防过拟合或有效样本门槛(N={m['valid_days']}天, DSR={m['dsr']:.2f})"
        if card.status == "DOJO_CANDIDATE":
            out_dir = Path(ctx.data_dir) / "fpacks"
            _io.write_fpack(out_dir, card_pack_id, cube["cutoff_iso"], req.horizon_days, ev["neut_tag"], ev["uses_fund"], resp["weights"], {**m, "dsr": card.val_dsr, "n_trials": card.trial_index}, ev["enabled_regs"], ev["muted_regs"], bt["q_navs"], bt["bench_nav"], bt["excess_nav"], signal_matrix=ev["comp_sig"], dates=[_store.d8_to_iso(d) for d in ev["dates_eval"]], owner_pet=req.owner_pet, slot=card.slot, make_zip=True, created_ts14=now_ts14, factor_roles=ev["clean_roles"], selected_gates=ev["clean_gates"], style_slice=ev["style_slice"], style_norm=ev["style_norm"], mainline_only=req.mainline_only)
            _bridge.run_blind_dojo_graduation(ctx, ledger, card_id, out_dir / f"{card_pack_id}.fpack", effective_asof=cube["cutoff_d8"])
        _bridge.record_card_proposal_meta(card_meta, ledger.cards[card_id], cutoff_d8=cube["cutoff_d8"], proposed_ts=now_ts14)
        _bridge.save_pet_ledger(ctx, ledger, card_meta)
        return {"ok": True, "card": {**asdict(ledger.cards[card_id]), **card_meta[card_id]}, "evaluation": resp}

    @router.post("/pet_cards/{card_id}/approve")
    def post_approve_pet_card(card_id: str, req: ApprovePetCardReq) -> Dict[str, Any]:
        _, now_ts14, in_rep = _store.resolve_effective_clock(ctx, "")
        if in_rep:
            raise HTTPException(status_code=403, detail="SimReadOnly: 回放态禁止审批实盘战术卡")
        ledger, card_meta = _bridge.load_pet_ledger(ctx)
        if card_id not in ledger.cards:
            raise HTTPException(status_code=404, detail=f"未找到战术基因卡: {card_id}")
        try:
            card = ledger.approve_for_live(card_id, human_approved=req.approved)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _bridge.record_card_approval_meta(card_meta, card, approved_ts=now_ts14)
        _bridge.save_pet_ledger(ctx, ledger, card_meta)
        return {"ok": True, "card": {**asdict(card), **card_meta[card_id]}}

    return router

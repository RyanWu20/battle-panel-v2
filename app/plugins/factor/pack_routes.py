# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.9 — `.fpack` Persistence & Pet Dojo Route Handlers (`pack_routes.py`, <= 240 lines)."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
from pathlib import Path
import time
from typing import Any, Callable, Dict
import numpy as np
from fastapi import HTTPException

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gate = _load_sibling(__file__, __package__ or "", "factor", "pet_evolution_gate")
_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_bridge = _load_sibling(__file__, __package__ or "", "factor", "pet_bridge")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_react = _load_sibling(__file__, __package__ or "", "factor", "reaction_lab")

EMOTION_V2_REGIMES = _reg.EMOTION_V2_REGIMES
PET_PERSONA_REGISTRY = _gate.PET_PERSONA_REGISTRY


def _strip_internal_keys(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in doc.items() if not str(k).startswith("_")}


def handle_get_fpack_detail(ctx: Any, pack_id: str, asof: str = "") -> Dict[str, Any]:
    eff_d8, eff_ts14, in_rep = _store.resolve_effective_clock(ctx, asof)
    item = _usr.get_visible_fpack_detail(ctx, pack_id, eff_d8, eff_ts14)
    if item is None:
        raise HTTPException(status_code=404, detail=f"未找到配方包 {pack_id}（或该包截止日超出当前时间水位）")
    return {"ok": True, "asof": _store.d8_to_iso(eff_d8), "is_replay": in_rep, "item": item}


def handle_create_fpack(
    ctx: Any,
    req: Any,
    *,
    run_eval_fn: Callable[..., Dict[str, Any]],
    bump_trials_fn: Callable[..., int],
    safe_pack_id_fn: Callable[[str, str], str],
) -> Dict[str, Any]:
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
                selected_gates=req.selected_gates, selected_exits=getattr(req, "selected_exits", ()),
                custom_signals_text=req.custom_signals_text,
                mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm,
                horizon_days=req.horizon_days, tightness=req.tightness, asof=req.asof,
                bump_trials_fn=bump_trials_fn, safe_pack_id_fn=safe_pack_id_fn, include_internal=True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if rx.get("reaction_mode") != "HISTORICAL_REACTION" or not rx["pack_preview"]["guard_passed"]:
            raise HTTPException(status_code=400, detail="该策略×因子/离场提纯组合未达过关标准（需为 ≥5 日历史信号流且盲测与提纯/护盾双轨校验过关）")

        pv, cv, out_dir = rx["pack_preview"], rx["curves"], Path(ctx.data_dir) / "fpacks"
        has_pet = req.owner_pet in PET_PERSONA_REGISTRY
        slot_v = req.slot or (PET_PERSONA_REGISTRY[req.owner_pet].preferred_slot if has_pet else "pool_filter")
        b_nav = np.asarray(cv["baseline_nav"] or [1.0], dtype=np.float64)
        k_nav = np.asarray(cv["kept_nav"] or [1.0], dtype=np.float64)
        d_nav = np.asarray(cv["dropped_nav"] or [1.0], dtype=np.float64)
        q_navs = np.vstack([d_nav, 0.5 * (d_nav + b_nav), b_nav, 0.5 * (b_nav + k_nav), k_nav])
        ex_nav = k_nav / np.maximum(b_nav, 1e-8)
        zpath = _io.write_fpack(
            out_dir, pv["pack_id"], rx["asof"], pv["horizon_days"], pv.get("neutralize_mode", "ind_and_size"), True,
            pv["weights"], pv["metrics"], list(EMOTION_V2_REGIMES), [], q_navs, b_nav, ex_nav,
            dates=rx.get("_dates_iso") or cv["dates"], engine_tier=pv.get("engine_tier", "reaction_v19"),
            owner_pet=req.owner_pet if has_pet else None, slot=slot_v if has_pet else None,
            make_zip=True, created_ts14=now_ts14, factor_roles=rx["factor_roles"], selected_gates=rx["selected_gates"],
            style_slice=rx["style_slice"], style_norm=rx["style_norm"], mainline_only=req.mainline_only,
            base_strategy=rx.get("base_strategy_rules") or rx["base_strategy"],
            factor_neutralize=rx.get("factor_neutralize"), kept_mask=rx.get("_kept_mask"),
            codes=rx.get("_codes"), purify_curves=cv, curve_kind="purify3col", tightness=rx.get("tightness", "standard"),
            selected_exits=rx.get("selected_exits"), kept_exit_tau=rx.get("_kept_exit_tau"),
        )
        _io.validate_fpack_pit(out_dir / f"{pv['pack_id']}.fpack", require_pass_for_sim=False)
        return {"ok": True, "pack_id": pv["pack_id"], "zip_name": zpath.name, "evaluation": _strip_internal_keys(rx)}

    if not req.factors:
        raise HTTPException(status_code=400, detail="全市场自由合成需至少选择 1 项选股因子条件")
    ev = run_eval_fn(req)
    resp, cube, bt, out_dir, has_pet = ev["response"], ev["cube"], ev["bt_res"], Path(ctx.data_dir) / "fpacks", (req.owner_pet in PET_PERSONA_REGISTRY)
    if req.recipe_mode != "standard" and resp["status_gate"] != "PASS":
        m = resp["metrics"]
        raise HTTPException(status_code=400, detail=f"未达招牌过关门槛（有效样本 N={m['valid_days']}天, DSR={m['dsr']:.2f}），禁止收录为私房招牌配方")
    zpath = _io.write_fpack(
        out_dir, resp["pack_id"], cube["cutoff_iso"], req.horizon_days, ev["neut_tag"], ev["uses_fund"],
        resp["weights"], resp["metrics"], ev["enabled_regs"], ev["muted_regs"], bt["q_navs"], bt["bench_nav"], bt["excess_nav"],
        signal_matrix=ev["comp_sig"], dates=[_store.d8_to_iso(d) for d in ev["dates_eval"]],
        owner_pet=req.owner_pet if has_pet else None, slot=ev["slot"] if has_pet else None,
        make_zip=True, created_ts14=now_ts14, factor_roles=ev["clean_roles"], selected_gates=ev["clean_gates"],
        style_slice=ev["style_slice"], style_norm=ev["style_norm"], mainline_only=req.mainline_only,
        factor_neutralize=ev.get("factor_neut_map"), codes=list(cube["codes"]), curve_kind="quantile5",
    )
    _io.validate_fpack_pit(out_dir / f"{resp['pack_id']}.fpack", require_pass_for_sim=False)
    return {"ok": True, "pack_id": resp["pack_id"], "zip_name": zpath.name, "evaluation": resp}


def handle_propose_pet_card(
    ctx: Any,
    req: Any,
    *,
    server_clock_fn: Callable[[Any], Any],
    run_eval_fn: Callable[..., Dict[str, Any]],
    safe_pack_id_fn: Callable[[str, str], str],
) -> Dict[str, Any]:
    live_d8, now_ts14, in_rep = _store.resolve_effective_clock(ctx, "")
    if in_rep or _store.resolve_effective_asof(ctx, req.asof)[1]:
        raise HTTPException(status_code=403, detail="SimReadOnly: 回放态禁止提交宠物实盘进化提案")
    if req.asof and norm_d8(req.asof) != live_d8:
        raise HTTPException(status_code=400, detail="宠物实盘进化提案仅允许基于当前最新 PIT 截面提交，禁止指定历史截止日")
    now_dt, is_td, in_intra = server_clock_fn(ctx)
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
                selected_gates=req.selected_gates, selected_exits=getattr(req, "selected_exits", ()),
                custom_signals_text=req.custom_signals_text,
                mainline_only=req.mainline_only, style_slice=req.style_slice, style_norm=req.style_norm,
                horizon_days=req.horizon_days, tightness=req.tightness, asof=req.asof,
                bump_trials_fn=lambda *_a, **_k: ledger.cumulative_trials.get(req.owner_pet, 0) + 1,
                safe_pack_id_fn=safe_pack_id_fn, include_internal=True,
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
            _io.write_fpack(
                out_dir, card_pack_id, rx["asof"], pv["horizon_days"], pv.get("neutralize_mode", "ind_and_size"), True,
                pv["weights"], m_card, list(EMOTION_V2_REGIMES), [], q_navs, b_nav, k_nav / np.maximum(b_nav, 1e-8),
                dates=rx.get("_dates_iso") or cv["dates"], engine_tier=pv.get("engine_tier", "reaction_v19"), owner_pet=req.owner_pet, slot=card.slot,
                make_zip=True, created_ts14=now_ts14, factor_roles=rx["factor_roles"], selected_gates=rx["selected_gates"],
                style_slice=rx["style_slice"], style_norm=rx["style_norm"], mainline_only=req.mainline_only,
                base_strategy=rx.get("base_strategy_rules") or rx["base_strategy"],
                factor_neutralize=rx.get("factor_neutralize"), kept_mask=rx.get("_kept_mask"),
                codes=rx.get("_codes"), purify_curves=cv, curve_kind="purify3col", tightness=rx.get("tightness", "standard"),
                selected_exits=rx.get("selected_exits"), kept_exit_tau=rx.get("_kept_exit_tau"),
            )
            try:
                _bridge.run_blind_dojo_graduation(ctx, ledger, card_id, out_dir / f"{card_pack_id}.fpack", effective_asof=live_d8)
            except (PermissionError, ValueError) as exc:
                card.status, card.reject_reason = "REJECTED_FAST", str(exc)
        _bridge.record_card_proposal_meta(card_meta, ledger.cards[card_id], cutoff_d8=live_d8, proposed_ts=now_ts14)
        _bridge.save_pet_ledger(ctx, ledger, card_meta)
        return {"ok": True, "card": {**asdict(ledger.cards[card_id]), **card_meta[card_id]}, "evaluation": _strip_internal_keys(rx)}

    ev = run_eval_fn(req, n_trials_override=ledger.cumulative_trials.get(req.owner_pet, 0) + 1)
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
        _io.write_fpack(
            out_dir, card_pack_id, cube["cutoff_iso"], req.horizon_days, ev["neut_tag"], ev["uses_fund"],
            resp["weights"], {**m, "dsr": card.val_dsr, "n_trials": card.trial_index}, ev["enabled_regs"], ev["muted_regs"],
            bt["q_navs"], bt["bench_nav"], bt["excess_nav"], signal_matrix=ev["comp_sig"],
            dates=[_store.d8_to_iso(d) for d in ev["dates_eval"]], owner_pet=req.owner_pet, slot=card.slot,
            make_zip=True, created_ts14=now_ts14, factor_roles=ev["clean_roles"], selected_gates=ev["clean_gates"],
            style_slice=ev["style_slice"], style_norm=ev["style_norm"], mainline_only=req.mainline_only,
            factor_neutralize=ev.get("factor_neut_map"), codes=list(cube["codes"]), curve_kind="quantile5",
        )
        _bridge.run_blind_dojo_graduation(ctx, ledger, card_id, out_dir / f"{card_pack_id}.fpack", effective_asof=cube["cutoff_d8"])
    _bridge.record_card_proposal_meta(card_meta, ledger.cards[card_id], cutoff_d8=cube["cutoff_d8"], proposed_ts=now_ts14)
    _bridge.save_pet_ledger(ctx, ledger, card_meta)
    return {"ok": True, "card": {**asdict(ledger.cards[card_id]), **card_meta[card_id]}, "evaluation": resp}


def handle_approve_pet_card(ctx: Any, card_id: str, approved: bool) -> Dict[str, Any]:
    _, now_ts14, in_rep = _store.resolve_effective_clock(ctx, "")
    if in_rep:
        raise HTTPException(status_code=403, detail="SimReadOnly: 回放态禁止审批实盘战术卡")
    ledger, card_meta = _bridge.load_pet_ledger(ctx)
    if card_id not in ledger.cards:
        raise HTTPException(status_code=404, detail=f"未找到战术基因卡: {card_id}")
    try:
        card = ledger.approve_for_live(card_id, human_approved=approved)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _bridge.record_card_approval_meta(card_meta, card, approved_ts=now_ts14)
    _bridge.save_pet_ledger(ctx, ledger, card_meta)
    return {"ok": True, "card": {**asdict(card), **card_meta[card_id]}}

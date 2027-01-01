# -*- coding: utf-8 -*-
"""panel-v2 Quantitative Factor Workbench V1.6 — Pet Arena Read-Only Bridge & Blind Dojo Exam (<= 600 lines)."""
from __future__ import annotations

from dataclasses import asdict
import contextlib, json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.core import paths
from app.core.contract import atomic_write_json_file, get_sim_context, is_replay
from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gate = _load_sibling(__file__, __package__ or "", "factor", "pet_evolution_gate")
_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")
_exits = _load_sibling(__file__, __package__ or "", "factor", "exit_rules")

DojoCampaignRecord, PET_PERSONA_REGISTRY = _gate.DojoCampaignRecord, _gate.PET_PERSONA_REGISTRY
PetEvolutionLedger, TacticalGeneCard = _gate.PetEvolutionLedger, _gate.TacticalGeneCard
MAX_EQUIPPED_MD_BYTES = 3000  # Strictly < 3 KB prompt budget

PET_ID_ALIASES: Dict[str, str] = {
    "whale": "鲸鱼娘", "deepseek": "鲸鱼娘", "鲸鱼": "鲸鱼娘", "鲸鱼娘": "鲸鱼娘",
    "qwen": "千问娘", "千问": "千问娘", "千问娘": "千问娘",
    "fox": "小狐狸", "xiaohuli": "小狐狸", "小狐狸": "小狐狸",
    "claude": "Claude娘", "claude娘": "Claude娘", "Claude娘": "Claude娘",
    "gemini": "Gemini娘", "gemini娘": "Gemini娘", "Gemini娘": "Gemini娘",
    "gpt": "GPT娘", "gpt娘": "GPT娘", "GPT娘": "GPT娘",
    "kimi": "Kimi娘", "kimi娘": "Kimi娘", "Kimi娘": "Kimi娘",
    "grok": "Grok娘", "grok娘": "Grok娘", "Grok娘": "Grok娘",
}


def resolve_pet_name(agent_id: str) -> str:
    raw = str(agent_id or "").strip()
    if raw in PET_PERSONA_REGISTRY: return raw
    low = raw.lower()
    if low in PET_ID_ALIASES: return PET_ID_ALIASES[low]
    return next((canon for k, canon in PET_ID_ALIASES.items() if k in low or k in raw), raw)

def _norm_meta(raw: Any, fallback_status: str = "DRAFT", fallback_rej: Optional[str] = None) -> Dict[str, Any]:
    if isinstance(raw, str):
        c8 = norm_d8(raw)
        pts = f"{c8}235959" if c8 else ""
        return {"cutoff_d8": c8, "proposed_d8": c8, "proposed_ts": pts, "pre_approve_status": fallback_status, "pre_approve_reject": fallback_rej, "approved_d8": "", "approved_ts": "", "post_approve_status": "", "post_approve_reject": None, "health_events": []}
    d = raw if isinstance(raw, dict) else {}
    c8 = norm_d8(d.get("cutoff_d8") or "")
    pts = _store.norm_ts14(d.get("proposed_ts") or d.get("proposed_d8") or c8, "235959")
    ats = _store.norm_ts14(d.get("approved_ts") or d.get("approved_d8") or "", "235959")
    p8, a8 = (norm_d8(d.get("proposed_d8") or "") or pts[:8]), (norm_d8(d.get("approved_d8") or "") or ats[:8])
    pre_st = str(d.get("pre_approve_status") or ("AWAITING_HUMAN_APPROVAL" if ats else fallback_status))
    pre_rej = d.get("pre_approve_reject") if "pre_approve_status" in d else (None if ats else fallback_rej)
    return {"cutoff_d8": c8, "proposed_d8": p8, "proposed_ts": pts, "pre_approve_status": pre_st, "pre_approve_reject": pre_rej, "approved_d8": a8, "approved_ts": ats, "post_approve_status": str(d.get("post_approve_status") or ""), "post_approve_reject": d.get("post_approve_reject"), "health_events": [dict(x) for x in (d.get("health_events") or []) if isinstance(x, dict)]}

def record_card_proposal_meta(card_meta: Dict[str, Any], card: TacticalGeneCard, *, cutoff_d8: str, proposed_ts: str = "", proposed_d8: str = "") -> None:
    c8 = norm_d8(cutoff_d8)
    pts = _store.norm_ts14(proposed_ts or proposed_d8 or c8, "210000")
    card_meta[card.card_id] = {"cutoff_d8": c8, "proposed_d8": pts[:8], "proposed_ts": pts, "pre_approve_status": card.status, "pre_approve_reject": card.reject_reason, "approved_d8": "", "approved_ts": "", "post_approve_status": "", "post_approve_reject": None, "health_events": []}

def record_card_approval_meta(card_meta: Dict[str, Any], card: TacticalGeneCard, *, approved_ts: str = "", approved_d8: str = "") -> None:
    m = _norm_meta(card_meta.get(card.card_id), "AWAITING_HUMAN_APPROVAL")
    ats = _store.norm_ts14(approved_ts or approved_d8, "213000")
    m.update(approved_d8=ats[:8], approved_ts=ats, post_approve_status=card.status, post_approve_reject=card.reject_reason)
    card_meta[card.card_id] = m

def record_card_health_meta(card_meta: Dict[str, Any], card: TacticalGeneCard, *, effective_ts: str = "", effective_d8: str = "") -> None:
    m = _norm_meta(card_meta.get(card.card_id), "AWAITING_HUMAN_APPROVAL")
    hts = _store.norm_ts14(effective_ts or effective_d8, "210000")
    m["health_events"].append({"ts": hts, "d8": hts[:8], "status": card.status, "scale": card.position_scale, "neg_note": card.negative_memory_note})
    card_meta[card.card_id] = m

def load_pet_ledger(ctx_or_dir: Any) -> Tuple[PetEvolutionLedger, Dict[str, Dict[str, Any]]]:
    d_dir = Path(ctx_or_dir.data_dir) if hasattr(ctx_or_dir, "data_dir") else Path(ctx_or_dir)
    fp, ledger, card_meta = d_dir / "pet_ledger.json", PetEvolutionLedger(), {}
    if not fp.is_file() or not isinstance(doc := json.loads(fp.read_text(encoding="utf-8")), dict): return ledger, card_meta
    for pet, cnt in (doc.get("cumulative_trials") or {}).items():
        if pet in ledger.cumulative_trials: ledger.cumulative_trials[pet] = int(cnt or 0)
    for k_str, cnt in (doc.get("weekly_trials") or {}).items():
        if "|" in str(k_str): p_nm, wk = str(k_str).split("|", 1); ledger.weekly_trials[(p_nm, wk)] = int(cnt or 0)
    for pet, notes in (doc.get("negative_memories") or {}).items():
        if pet in ledger.negative_memories and isinstance(notes, list): ledger.negative_memories[pet] = [str(x) for x in notes]
    for pet, sigs in (doc.get("suspended_signatures") or {}).items():
        if pet in ledger.suspended_signatures and isinstance(sigs, list): ledger.suspended_signatures[pet] = {str(x) for x in sigs}
    for cid, rc in (doc.get("cards") or {}).items():
        if not isinstance(rc, dict): continue
        recs = [DojoCampaignRecord(str(r.get("campaign_id") or ""), bool(r.get("blind_verified", False)), float(r.get("equipped_net_exp_bps") or 0.0), float(r.get("baseline_net_exp_bps") or 0.0), float(r.get("equipped_max_dd") or 0.0), float(r.get("baseline_max_dd") or 0.0)) for r in (rc.get("dojo_records") or []) if isinstance(r, dict)]
        card = TacticalGeneCard(
            card_id=str(rc.get("card_id") or cid), owner_pet=str(rc.get("owner_pet") or ""), slot=rc.get("slot") or "pool_filter", hypothesis=str(rc.get("hypothesis") or ""),
            factors=[str(x) for x in (rc.get("factors") or [])], factor_families=[str(x) for x in (rc.get("factor_families") or [])], enabled_regimes=[str(x) for x in (rc.get("enabled_regimes") or [])],
            pack_id=str(rc.get("pack_id") or ""), trial_index=int(rc.get("trial_index") or 1), val_ic_mean=float(rc.get("val_ic_mean") or 0.0), val_dsr=float(rc.get("val_dsr") or 0.0),
            max_zoo_corr=float(rc.get("max_zoo_corr") or 0.0), status=rc.get("status") or "DRAFT", reject_reason=rc.get("reject_reason"), position_scale=float(rc.get("position_scale", 1.0)),
            dojo_records=recs, negative_memory_note=rc.get("negative_memory_note"),
        )
        ledger.cards[str(cid)], card_meta[str(cid)] = card, _norm_meta(rc, card.status, card.reject_reason)
    return ledger, card_meta


def save_pet_ledger(ctx_or_dir: Any, ledger: PetEvolutionLedger, card_meta: Dict[str, Any]) -> Path:
    d_dir = Path(ctx_or_dir.data_dir) if hasattr(ctx_or_dir, "data_dir") else Path(ctx_or_dir)
    d_dir.mkdir(parents=True, exist_ok=True)
    cards_doc = {cid: {**asdict(c), **_norm_meta(card_meta.get(cid), c.status, c.reject_reason)} for cid, c in ledger.cards.items()}
    payload = {
        "schema_version": "pet_ledger.v1",
        "cumulative_trials": ledger.cumulative_trials,
        "weekly_trials": {f"{k[0]}|{k[1]}": v for k, v in ledger.weekly_trials.items()},
        "negative_memories": ledger.negative_memories,
        "suspended_signatures": {k: sorted(v) for k, v in ledger.suspended_signatures.items()},
        "cards": cards_doc,
    }
    fp = d_dir / "pet_ledger.json"
    atomic_write_json_file(fp, payload, indent=2)
    return fp


def _select_three_blind_windows(regimes: Sequence[str], horizon_days: int) -> List[Tuple[str, slice]]:
    t_len, min_seg = len(regimes), max(horizon_days + 6, 18)
    if t_len < min_seg * 3:
        raise ValueError(f"历史交易日长度不足以切分 3 段非重叠盲测战役 (T={t_len})")
    w = t_len // 3
    scored = []
    for sl in (slice(0, w), slice(w, w * 2), slice(w * 2, t_len)):
        sub = regimes[sl]
        bull = sum(1 for r in sub if r in ("STATE_TREND", "STATE_RECOVERY"))
        bear = sum(1 for r in sub if r in ("STATE_FREEZE", "STATE_CHAOS"))
        scored.append(((bull - bear) / max(1, len(sub)), sl))
    scored.sort(key=lambda x: x[0])
    return [("blind_headwind_c1", scored[0][1]), ("blind_choppy_c2", scored[1][1]), ("blind_tailwind_c3", scored[2][1])]


def _max_dd(daily_r: np.ndarray) -> float:
    if len(daily_r) == 0:
        return 0.0
    nav = np.cumprod(1.0 + daily_r)
    peaks = np.maximum.accumulate(np.insert(nav, 0, 1.0))[1:]
    return float(np.min(nav / peaks - 1.0))


def run_blind_dojo_graduation(ctx: Any, ledger: PetEvolutionLedger, card_id: str, pack_dir: Path, *, effective_asof: str = "") -> TacticalGeneCard:
    """Run 3 non-overlapping Blind Dojo campaigns; stops strictly at AWAITING_HUMAN_APPROVAL."""
    manifest = _io.validate_fpack_pit(Path(pack_dir), require_pass_for_sim=True)
    cutoff_d8 = norm_d8(manifest.get("pit_fingerprint", {}).get("data_cutoff_date", ""))
    eff_d8, _ = _store.resolve_effective_asof(ctx, effective_asof)
    if cutoff_d8 and eff_d8 and cutoff_d8 > eff_d8:
        raise PermissionError(f"PIT 防穿越拦截: 因子包截止日 {cutoff_d8} 晚于当前水位 {eff_d8}")

    rules_file, metrics_file = Path(pack_dir) / "weights_or_rules.json", Path(pack_dir) / "metrics.json"
    rules = json.loads(rules_file.read_text(encoding="utf-8")) if rules_file.is_file() else {}
    p_metrics = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.is_file() else {}
    weights = {str(k): float(v) for k, v in (rules.get("weights") or {}).items()}
    raw_roles = rules.get("factor_roles") if isinstance(rules.get("factor_roles"), dict) else (p_metrics.get("factor_roles") or {})
    raw_gates = rules.get("selected_gates") if isinstance(rules.get("selected_gates"), list) else (
        manifest.get("regime_gate", {}).get("market_gates") or p_metrics.get("selected_gates") or []
    )
    saved_roles = {str(k): str(v) for k, v in raw_roles.items() if v in ("filter", "veto")}
    saved_gates = [str(g) for g in raw_gates if g in _gates.MARKET_GATE_IDS]
    raw_exits = rules.get("selected_exits") if isinstance(rules.get("selected_exits"), list) else (
        (manifest.get("target") or {}).get("exit_rules") or p_metrics.get("selected_exits") or []
    )
    saved_exits = _exits.normalize_exit_rules(raw_exits)
    s_slice = str(rules.get("style_slice") or manifest.get("universe", {}).get("style_slice") or p_metrics.get("style_slice") or "all")
    s_norm = str(rules.get("style_norm") or manifest.get("universe", {}).get("style_norm") or p_metrics.get("style_norm") or "size_neutral")
    ml_only = bool(rules.get("mainline_only") or manifest.get("universe", {}).get("mainline_only") or p_metrics.get("mainline_only") or False)
    raw_bs_obj = rules.get("base_strategy") or manifest.get("universe", {}).get("base_strategy") or p_metrics.get("base_strategy")
    base_st = _io.normalize_base_strategy(raw_bs_obj)
    bs_pins = _io.extract_pinned_signals(raw_bs_obj if isinstance(raw_bs_obj, dict) else None)
    f_neut_map = rules.get("factor_neutralize") if isinstance(rules.get("factor_neutralize"), dict) else {}
    neut = str(rules.get("neutralize_mode") or "ind_and_size")
    saved_tight = str(rules.get("tightness") or p_metrics.get("tightness") or "standard")
    horizon = int(rules.get("horizon_days") or manifest.get("target", {}).get("horizon_days") or 5)
    h_eff = horizon if horizon in (5, 10, 20) else 20

    eval_d = 680 if base_st is not None else _store.DEFAULT_EVAL_DAYS
    cube = _store.get_or_build_cube(ctx, asof=cutoff_d8 or eff_d8, eval_days=eval_d)
    if s_slice != "all" or ml_only:
        style_data = _styles.get_or_build_style_pools(ctx, cube)
        eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=ml_only, style_slice=s_slice, style_norm=s_norm)
        ctag = f"{s_slice}:{s_norm}:{int(ml_only)}"
        clean_mats = {
            fid: _store.get_clean_factor_matrix(cube, fid, str(f_neut_map.get(fid) or neut), mainline_only=ml_only, custom_univ=eff_univ, cache_tag=ctag)
            for fid in weights if fid in cube["factor_idx"]
        }
    else:
        eff_univ = cube["universe_mask"]
        clean_mats = {
            fid: _store.get_clean_factor_matrix(cube, fid, str(f_neut_map.get(fid) or neut))
            for fid in weights if fid in cube["factor_idx"]
        }
    if not clean_mats and base_st is None:
        raise ValueError("因子包内无当前张量可用因子，无法执行盲测道场考核")

    tape = _gates.get_or_build_market_tape(ctx, cube) if (saved_gates or saved_exits) else None
    mkt_mask = _gates.build_combined_gate_mask(tape, saved_gates) if (saved_gates and tape is not None) else None
    card = ledger.cards[card_id]
    enabled_set = set(card.enabled_regimes)

    if base_st is not None:
        bs_res = _usr.resolve_user_strategy(ctx, cube, base_st["strategy_id"], pinned_signals=bs_pins)
        if bs_res["mode"] == "HISTORICAL_STREAM":
            pre = _rm.precompute_trade_outcomes(cube)
            base_buy = bs_res["signal_mask"] & pre["tradable_by_h"][h_eff]
            all_roles = {fid: saved_roles.get(fid, "score") for fid in clean_mats}
            keep_c = eff_univ & _rm.build_factor_keep_mask(clean_mats, eff_univ, all_roles, mkt_gate_mask=mkt_mask, tightness=saved_tight)
            kept_buy = base_buy & keep_c
            u_out_eq: Optional[np.ndarray] = None
            if saved_exits and tape is not None:
                exit_ctx = _exits.get_or_build_exit_context(ctx, cube, tape)
                u_out_eq, _ = _exits.build_exit_u_out_matrix(exit_ctx, kept_buy, pre, h_eff, saved_exits)
            t_len = len(cube["dates"])
            campaigns_bs: List[DojoCampaignRecord] = []
            for camp_id, sl in _select_three_blind_windows(cube["regimes"], h_eff):
                w_mask = np.zeros(t_len, dtype=bool)
                w_mask[sl] = np.array([r in enabled_set for r in cube["regimes"][sl]], dtype=bool)
                dd_eq, nav_eq = _rm.compute_1x_mtm_max_dd(kept_buy, w_mask, pre, t_len, horizon_days=h_eff, u_out_mat=u_out_eq)
                dd_bs, nav_bs = _rm.compute_1x_mtm_max_dd(base_buy, w_mask, pre, t_len, horizon_days=h_eff)
                eq_s = np.diff(np.insert(nav_eq, 0, 1.0))[sl] / np.maximum(np.insert(nav_eq, 0, 1.0)[:-1][sl], 1e-8)
                bs_s = np.diff(np.insert(nav_bs, 0, 1.0))[sl] / np.maximum(np.insert(nav_bs, 0, 1.0)[:-1][sl], 1e-8)
                campaigns_bs.append(DojoCampaignRecord(
                    campaign_id=camp_id, blind_verified=True,
                    equipped_net_exp_bps=round(float(np.mean(eq_s) * 1e4), 2),
                    baseline_net_exp_bps=round(float(np.mean(bs_s) * 1e4), 2),
                    equipped_max_dd=round(float(dd_eq), 5), baseline_max_dd=round(float(dd_bs), 5),
                ))
            return ledger.record_dojo_exam(card_id, campaigns_bs, min_campaigns=3)

    if saved_roles:
        comp_sig, _ = _arena.apply_factor_roles(clean_mats, eff_univ, saved_roles, custom_weights=weights, horizon_days=horizon)
    else:
        comp_sig, _ = _math.combine_factors(clean_mats, eff_univ, mode="equal", custom_weights=weights, horizon_days=horizon)
    min_stks = 10 if (s_slice != "all" or len(cube["codes"]) < 60) else 30
    base_fee = (_math.CostConfig().round_trip_bps * 1e-4) / max(1, horizon)
    campaigns: List[DojoCampaignRecord] = []

    for camp_id, sl in _select_three_blind_windows(cube["regimes"], horizon):
        gate_mask = np.array([r in enabled_set for r in cube["regimes"][sl]], dtype=bool)
        if mkt_mask is not None:
            gate_mask = gate_mask & mkt_mask[sl]
        bt_eq = _math.simulate_quantile_backtest(
            comp_sig[sl], cube["open_prices"][sl], eff_univ[sl],
            cube["can_buy_open"][sl], cube["can_sell_open"][sl],
            horizon_days=horizon, active_regime_mask=gate_mask, min_stocks=min_stks,
        )
        op_s, um_s = cube["open_prices"][sl], eff_univ[sl]
        ok_o = (op_s[:-1] > 0) & (op_s[1:] > 0)
        oo = np.zeros_like(op_s[:-1], dtype=np.float64)
        oo[ok_o] = op_s[1:][ok_o] / op_s[:-1][ok_o] - 1.0
        base_r = np.array([
            (float(np.mean(oo[u, um_s[u] & ok_o[u]])) - base_fee) if np.any(um_s[u] & ok_o[u]) else 0.0
            for u in range(1, len(op_s) - 1)
        ], dtype=np.float64)

        qn = bt_eq["q_navs"]
        nav_ref = np.mean(qn[2:], axis=0) if card.slot == "risk_veto" else qn[-1]
        prev_nav = np.insert(nav_ref, 0, 1.0)
        top_r = np.diff(prev_nav) / prev_nav[:-1]
        eq_r = (0.85 * top_r + 0.15 * base_r) if card.slot == "size_multiplier" else top_r
        campaigns.append(DojoCampaignRecord(
            campaign_id=camp_id, blind_verified=True,
            equipped_net_exp_bps=round(float(np.mean(eq_r) * 1e4), 2),
            baseline_net_exp_bps=round(float(np.mean(base_r) * 1e4), 2),
            equipped_max_dd=round(_max_dd(eq_r), 5), baseline_max_dd=round(_max_dd(base_r), 5),
        ))
    return ledger.record_dojo_exam(card_id, campaigns, min_campaigns=3)


def project_ledger_asof(ledger: PetEvolutionLedger, card_meta: Dict[str, Any], eff_d8: str, *, eff_ts14: str = "", strict_pit: bool = True) -> Dict[str, Any]:
    """Reconstruct causal PIT card statuses, approval state, trial counts, and negative memories as of `(eff_d8, eff_ts14)`."""
    d8 = norm_d8(eff_d8)
    ts14 = _store.norm_ts14(eff_ts14, "235959") or (f"{d8}235959" if d8 else "")
    cum, neg = {k: 0 for k in PET_PERSONA_REGISTRY}, {k: [] for k in PET_PERSONA_REGISTRY}
    if not d8 or not ts14:
        if strict_pit: return {"cards": [], "cumulative_trials": cum, "negative_memories": neg}
        live_cards = [{**asdict(c), **_norm_meta(card_meta.get(cid), c.status, c.reject_reason)} for cid, c in sorted(ledger.cards.items(), key=lambda kv: kv[1].trial_index, reverse=True)]
        return {"cards": live_cards, "cumulative_trials": dict(ledger.cumulative_trials), "negative_memories": {k: list(v) for k, v in ledger.negative_memories.items()}}

    cards_asc: List[Dict[str, Any]] = []
    for cid, c in sorted(ledger.cards.items(), key=lambda kv: kv[1].trial_index):
        m = _norm_meta(card_meta.get(cid), c.status, c.reject_reason)
        c_d8, p_ts = m["cutoff_d8"], m["proposed_ts"]
        if not c_d8 or not p_ts or c_d8 > d8 or p_ts > ts14: continue
        st, rej, scale, neg_note = m["pre_approve_status"], m["pre_approve_reject"], 1.0, None
        if st in ("EQUIPPED_LIVE", "WATCH", "SUSPENDED", "RETIRED"): st, rej = "AWAITING_HUMAN_APPROVAL", None
        a_ts, vis_a8, vis_ats = m["approved_ts"], "", ""
        if a_ts and a_ts <= ts14:
            st, rej, scale, vis_a8, vis_ats = (m["post_approve_status"] or "EQUIPPED_LIVE"), m["post_approve_reject"], 1.0, a_ts[:8], a_ts
        ordered_hevs = sorted(enumerate(m["health_events"]), key=lambda iv: (_store.norm_ts14(iv[1].get("ts") or iv[1].get("d8") or "", "235959"), iv[0]))
        for _, hev in ordered_hevs:
            if (hts := _store.norm_ts14(hev.get("ts") or hev.get("d8") or "", "235959")) and hts <= ts14:
                st, scale = str(hev.get("status") or st), float(hev.get("scale", scale))
                if "neg_note" in hev: neg_note = str(hev["neg_note"]) if hev.get("neg_note") else None
                elif st in ("EQUIPPED_LIVE", "WATCH"): neg_note = None
        cum[c.owner_pet] = cum.get(c.owner_pet, 0) + 1
        if neg_note and c.owner_pet in neg: neg[c.owner_pet].append(neg_note)
        cards_asc.append({**asdict(c), "trial_index": cum[c.owner_pet], "status": st, "reject_reason": rej, "position_scale": scale, "negative_memory_note": neg_note, "cutoff_d8": c_d8, "proposed_d8": p_ts[:8], "proposed_ts": p_ts, "approved_d8": vis_a8, "approved_ts": vis_ats})
    cards_asc.reverse()
    return {"cards": cards_asc, "cumulative_trials": cum, "negative_memories": neg}


def get_equipped_pet_cards_markdown(agent_id: str, asof_date: str = "", *, ctx: Any = None, data_dir: Optional[Path] = None) -> str:
    """Export human-approved EQUIPPED_LIVE & WATCH (0.5x) tactical cards (< 3 KB, PIT-filtered, zero bare tickers)."""
    d_dir = Path(data_dir) if data_dir is not None else (Path(ctx.data_dir) if ctx is not None and hasattr(ctx, "data_dir") else paths.plugin_out_dir("factor"))
    sim_mod = getattr(ctx, "sim", None) if ctx is not None else None
    in_rep = bool(sim_mod.is_replay()) if (sim_mod and hasattr(sim_mod, "is_replay")) else is_replay()
    req_ts = _store.norm_ts14(asof_date, "235959")
    eff_d8, eff_ts14 = req_ts[:8], req_ts
    if in_rep:
        sc = (sim_mod.get_sim_context() if (sim_mod and hasattr(sim_mod, "get_sim_context")) else None) or get_sim_context()
        wm_fn = getattr(sim_mod, "daily_watermark", None) if sim_mod else None
        wm8 = norm_d8((wm_fn() if callable(wm_fn) else "") or getattr(sc, "daily_watermark", "") or getattr(sc, "as_of_date", ""))
        if not wm8 or not (ad8 := norm_d8(getattr(sc, "as_of_date", "")) or wm8): return ""
        hms = dg[:6] if len(dg := "".join(c for c in str(getattr(sc, "as_of_time", "") or "15:00:00") if c.isdigit())) >= 6 else "150000"
        eff_d8 = min(wm8, eff_d8) if eff_d8 else wm8
        eff_ts14 = min(f"{ad8}{hms}", eff_ts14) if eff_ts14 else f"{ad8}{hms}"
    elif not eff_d8 and ctx is not None:
        with contextlib.suppress(Exception): eff_d8, eff_ts14, _ = _store.resolve_effective_clock(ctx, "")

    pet_name = resolve_pet_name(agent_id)
    ledger, card_meta = load_pet_ledger(d_dir)
    proj = project_ledger_asof(ledger, card_meta, eff_d8, eff_ts14=eff_ts14, strict_pit=bool(in_rep or eff_d8 or eff_ts14))
    blocks, used = [], 0
    for c in proj["cards"]:
        if c["owner_pet"] != pet_name or c["status"] not in ("EQUIPPED_LIVE", "WATCH"): continue
        pdir = d_dir / "fpacks" / f"{c['pack_id']}.fpack"
        if not (pdir / "manifest.json").is_file() and (d_dir / "packs" / f"{c['pack_id']}.fpack" / "manifest.json").is_file():
            pdir = d_dir / "packs" / f"{c['pack_id']}.fpack"
        c_d8 = c.get("cutoff_d8", "")
        if (pdir / "manifest.json").is_file():
            mf = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
            pit = mf.get("pit_fingerprint", {})
            mf_d8 = norm_d8(pit.get("data_cutoff_date", ""))
            mf_ts = _store.norm_ts14(pit.get("created_ts14") or mf_d8, "235959")
            if (eff_d8 and (not mf_d8 or mf_d8 > eff_d8)) or (eff_ts14 and (not mf_ts or mf_ts > eff_ts14)): continue
            c_d8 = mf_d8 or c_d8
        if eff_d8 and (not c_d8 or c_d8 > eff_d8): continue
        scale_tag = "满额1.0x" if c["status"] == "EQUIPPED_LIVE" else "观察降权0.5x"
        body = (pdir / "pet_card.md").read_text(encoding="utf-8").strip() if (pdir / "pet_card.md").is_file() else f"[战术基因卡: {c['card_id']} | 槽位: {c['slot']}]\n假设: {c['hypothesis']}"
        entry = f"### {pet_name} · 已批准实盘战术卡 `{c['card_id']}`（{scale_tag}）\n{body}\n"
        if _io.BARE_TICKER_RE.search(entry):
            continue
        b_len = len(entry.encode("utf-8"))
        if used + b_len > MAX_EQUIPPED_MD_BYTES:
            break
        blocks.append(entry)
        used += b_len
    return "\n".join(blocks)

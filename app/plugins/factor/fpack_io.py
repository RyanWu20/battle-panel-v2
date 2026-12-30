"""panel-v2 Standardized Factor Backtest Pack (.fpack) Serializer, Reader & PIT Validator (`<= 600` lines)."""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence
import zipfile
import numpy as np

MAX_PET_CARD_BYTES = 1536
BARE_TICKER_RE = re.compile(r"(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)")
STYLE_POOL_PLAIN = {"all": "全池", "dividend": "红利低波", "whitehorse": "绩优白马", "growth": "机构成长", "hotmoney": "游资弹性"}
EXIT_PLAIN_NAMES = {
    "stop_atr2": "2倍ATR硬止损",
    "stop_struct35": "破35日结构底",
    "trail_atr3": "3倍ATR移动吊灯",
    "trend_st2": "双日破快线护航",
    "tp_climax": "高位巨量见顶",
    "circuit_amv_bear": "AMV转空避险",
}
_EXIT_GROUP_BY_ID = {
    "stop_atr2": "shield", "stop_struct35": "shield", "trail_atr3": "shield",
    "trend_st2": "protect", "tp_climax": "protect", "circuit_amv_bear": "protect",
}
_PINNED_PAIR_RE = re.compile(r"^\d{8}:(?:00|30|60|68)\d{4}\.(?:SZ|SH)$")


def normalize_exit_ids(raw_exits: Optional[Sequence[object]]) -> List[str]:
    """Canonicalize exit IDs enforcing `<= 1 shield` + `<= 1 protect` in deterministic `[shield, protect]` order."""
    if not raw_exits:
        return []
    by_grp: Dict[str, str] = {}
    for item in raw_exits:
        eid = str(item or "").strip()
        if eid in _EXIT_GROUP_BY_ID:
            by_grp[_EXIT_GROUP_BY_ID[eid]] = eid
    return [by_grp[g] for g in ("shield", "protect") if g in by_grp]


def evaluate_reaction_status_gate(metrics: Dict[str, object]) -> str:
    """Single source-of-truth status gate (`PASS` / `WARN_OVERFIT` / `FAIL`) with Dual-Track Exit Gate."""
    try:
        r_days = int(metrics.get("valid_days") or 0)
        ex_v = float(metrics.get("ann_excess_return", 0.0) or 0.0)
        raw_d = metrics.get("delta_ex_h_pct") if metrics.get("delta_ex_h_pct") is not None else metrics.get("delta_ex20_pct", 0.0)
        raw_oos = metrics.get("oos_delta_ex_h_pct") if metrics.get("oos_delta_ex_h_pct") is not None else metrics.get("oos_delta_ex20_pct")
        d_ex = float(raw_d or 0.0)
        oos_d = float(raw_oos if raw_oos is not None else -1.0)
        corr_v = float(metrics.get("max_zoo_corr", 1.0) if metrics.get("max_zoo_corr") is not None else 1.0)
        dsr_v = float(metrics.get("dsr", 0.0) or 0.0)
    except (TypeError, ValueError):
        return "FAIL"
    if not all(math.isfinite(x) for x in (ex_v, d_ex, oos_d, corr_v, dsr_v)):
        return "FAIL"

    raw_exits = metrics.get("selected_exits")
    norm_exits = normalize_exit_ids(raw_exits if isinstance(raw_exits, (list, tuple)) else None)
    if not norm_exits:
        base_ok = (r_days >= 30) and (d_ex > 0.0) and (oos_d >= 0.0)
    else:
        try:
            ex_lift = float(metrics.get("exit_lift_pct") if metrics.get("exit_lift_pct") is not None else d_ex)
            oos_ex_lift = float(metrics.get("oos_exit_lift_pct") if metrics.get("oos_exit_lift_pct") is not None else oos_d)
            reg5 = float(metrics.get("exit_regret5_pct", 0.0) or 0.0)
            oos_reg5 = float(metrics.get("oos_exit_regret5_pct", reg5) or 0.0)
            dd_cut = float(metrics.get("exit_dd_cut_pct", 0.0) or 0.0)
            dd_rel = float(metrics.get("exit_dd_cut_rel", 0.0) or 0.0)
            cal_d = float(metrics.get("exit_calmar_delta", 0.0) or 0.0)
            inv_r = float(metrics.get("exit_invested_keep_ratio", 1.0) if metrics.get("exit_invested_keep_ratio") is not None else 1.0)
            cash_warn = bool(metrics.get("exit_cash_dilution_warn", False))
        except (TypeError, ValueError):
            return "FAIL"
        if not all(math.isfinite(x) for x in (ex_lift, oos_ex_lift, reg5, oos_reg5, dd_cut, dd_rel, cal_d, inv_r)):
            return "FAIL"
        reg_ok = (reg5 <= 22.0) and (oos_reg5 <= 25.0) and (not cash_warn)
        # Alpha Track MUST verify pure exit marginal lift >= 0 (never let a destructive exit piggyback on factor alpha!)
        track_alpha = (
            (d_ex > 0.0) and (oos_d >= 0.0)
            and (ex_lift > 0.0) and (oos_ex_lift >= -0.02)
            and (dd_cut >= -2.0) and (cal_d >= -0.05) and reg_ok
        )
        track_shield = (
            (d_ex >= -0.15) and (oos_d >= -0.15)
            and (ex_lift >= -0.15) and (oos_ex_lift >= -0.15)
            and ((dd_cut >= 2.0) or (dd_rel >= 0.12))
            and (cal_d >= 0.03) and (inv_r >= 0.55) and reg_ok
        )
        base_ok = (r_days >= 30) and (track_alpha or track_shield)

    if base_ok and (corr_v < 0.70) and (dsr_v >= 0.85):
        return "PASS"
    return "WARN_OVERFIT" if base_ok else "FAIL"


def extract_pinned_signals(base_strategy: Optional[Dict[str, object]]) -> List[str]:
    if not isinstance(base_strategy, dict) or not isinstance(raw := base_strategy.get("pinned_signals"), (list, tuple)):
        return []
    return [s for x in raw[:25000] if _PINNED_PAIR_RE.fullmatch(s := str(x or "").strip().upper())]


def normalize_base_strategy(base_strategy: Optional[Dict[str, object]]) -> Optional[Dict[str, str]]:
    if not isinstance(base_strategy, dict):
        return None
    sid = str(base_strategy.get("strategy_id") or "").strip()
    if not sid or sid in ("universe_default", "all", "none"):
        return None
    lbl = BARE_TICKER_RE.sub("自定义票", str(base_strategy.get("label") or sid).strip())[:48]
    sk = str(base_strategy.get("source_kind") or "panel_selection").strip()[:32]
    return {"strategy_id": sid[:64], "label": lbl or sid[:48], "source_kind": sk}


def compute_formula_hash(
    weights: Dict[str, float],
    neutralize_mode: str,
    horizon_days: int,
    factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Optional[Sequence[str]] = None,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
    base_strategy: Optional[Dict[str, object]] = None,
    *,
    mainline_only: bool = False,
    tightness: str = "standard",
    selected_exits: Optional[Sequence[str]] = None,
) -> str:
    payload: Dict[str, object] = {"w": sorted(weights.items()), "neut": neutralize_mode, "h": int(horizon_days)}
    clean_r = {k: v for k, v in (factor_roles or {}).items() if v in ("filter", "veto")}
    clean_g = sorted(dict.fromkeys(selected_gates or ()))
    clean_ex = normalize_exit_ids(selected_exits)
    norm_bs = normalize_base_strategy(base_strategy)
    if clean_r:
        payload["roles"] = sorted(clean_r.items())
    if clean_g:
        payload["gates"] = clean_g
    if clean_ex:
        payload["exits"] = clean_ex
    if style_slice and style_slice != "all":
        payload["style"] = f"{style_slice}:{style_norm or 'size_neutral'}"
    if mainline_only:
        payload["ml"] = 1
    if tightness and tightness != "standard":
        payload["tight"] = str(tightness)
    if norm_bs is not None:
        pins = extract_pinned_signals(base_strategy)
        pin_h = ("|" + hashlib.sha256(",".join(pins).encode("utf-8")).hexdigest()[:10]) if pins else ""
        payload["base"] = norm_bs["strategy_id"] + pin_h
    canonical = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def render_pet_card_md(
    pack_id: str,
    engine_tier: str,
    status_gate: str,
    cutoff_date: str,
    horizon_days: int,
    cost_rt_bps: float,
    weights: Dict[str, float],
    metrics: Dict[str, object],
    enabled_regimes: Sequence[str],
    muted_regimes: Sequence[str],
    owner_pet: Optional[str] = None,
    slot: Optional[str] = None,
    factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Optional[Sequence[str]] = None,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
    base_strategy: Optional[Dict[str, object]] = None,
    selected_exits: Optional[Sequence[str]] = None,
) -> str:
    """Render ultra-compact <= 1.5 KB Markdown tactical card with zero bare stock codes."""
    roles = factor_roles if factor_roles is not None else (metrics.get("factor_roles") if isinstance(metrics.get("factor_roles"), dict) else {})
    gates = list(selected_gates) if selected_gates is not None else (list(metrics.get("selected_gates") or []) if isinstance(metrics.get("selected_gates"), list) else [])
    exits_raw = list(selected_exits) if selected_exits is not None else (list(metrics.get("selected_exits") or []) if isinstance(metrics.get("selected_exits"), list) else [])
    exits = [EXIT_PLAIN_NAMES[e] for e in normalize_exit_ids(exits_raw)]
    s_slice = style_slice if style_slice != "all" else str(metrics.get("style_slice") or "all")
    s_norm = style_norm if style_slice != "all" else str(metrics.get("style_norm") or "size_neutral")
    norm_bs = normalize_base_strategy(base_strategy or (metrics.get("base_strategy") if isinstance(metrics.get("base_strategy"), dict) else None))
    pool_tag = "PIT市值>=40亿前复权" if s_slice == "all" else f"PIT市值>=40亿·{STYLE_POOL_PLAIN.get(s_slice, s_slice)}({'同市值档' if s_norm == 'size_neutral' else '原始重仓'})前复权"
    base_tag = f" | 底盘策略: {norm_bs['label']}" if norm_bs is not None else ""
    terms: List[str] = []
    for name, w in weights.items():
        rk = (roles or {}).get(name, "score")
        if rk == "filter":
            terms.append(f"门槛(前35%):{name}")
        elif rk == "veto":
            terms.append(f"排雷(剔后20%):{name}")
        else:
            terms.append(f"{w:+.2f}*{name}")
    formula_str = " ".join(terms) if terms else "N/A"
    owner_tag = f" | 归属: {owner_pet}({slot})" if owner_pet else ""
    mkt_gate_str = f" | 大盘总闸门:[{','.join(gates)}](未满足日空仓)" if gates else ""

    reg_ic = metrics.get("regime_ic", {})
    reg_highlights: List[str] = []
    if isinstance(reg_ic, dict):
        for st, info in list(reg_ic.items())[:4]:
            if isinstance(info, dict):
                reg_highlights.append(f"{st}({info.get('ic_mean', 0.0):+.3f})")
    reg_summary = " / ".join(reg_highlights) if reg_highlights else "全周期均摊"

    exit_line = (
        f"离场风控: {' + '.join(exits)}（日线收盘触发·T+1次日开盘成交·最长{horizon_days}日兜底；跌停封死计入顺延损耗）"
        if exits
        else f"实战红线: T+1开盘一字涨停严禁排板追单；跌停封死计入延期卖出损耗；固定持有{horizon_days}日到期次日开盘平仓。"
    )
    lines = [
        f"[战术因子包: {pack_id} | 引擎: {engine_tier} | 门禁: {status_gate}{owner_tag}]",
        f"数据截止: {cutoff_date} | 股票池: {pool_tag}{base_tag} | 周期: T+1开盘最长持{horizon_days}日 | 摩擦: {cost_rt_bps:.1f}bps",
        f"合成公式: {formula_str}",
        (
            f"样本外表现: RankIC={float(metrics.get('ic_mean', 0.0)):+.4f} "
            f"(年化ICIR={float(metrics.get('icir_ann', 0.0)):+.2f}, NW-t={float(metrics.get('nw_t_stat', 0.0)):+.2f}) | "
            f"Top组扣费年化超额={float(metrics.get('ann_excess_return', 0.0)):+.2%} | "
            f"超额最大回撤={float(metrics.get('excess_max_dd', 0.0)):.2%}"
        ),
        (
            f"防过拟合审计: 累计试错N={int(metrics.get('n_trials', 1))} | "
            f"缩水夏普DSR={float(metrics.get('dsr', 0.0)):.3f} | "
            f"分层单调性={float(metrics.get('monotonicity', 0.0)):+.2f} | "
            f"库内最高共线={float(metrics.get('max_zoo_corr', 0.0)):.2f}"
        ),
        f"情绪v2.1闸门: 开启[{','.join(enabled_regimes)}] | 静默[{','.join(muted_regimes) or '无'}]{mkt_gate_str} | 切片IC: {reg_summary}",
        exit_line,
    ]
    text = "\n".join(lines) + "\n"

    if BARE_TICKER_RE.search(text):
        raise ValueError("Bare 6-digit stock code detected in pet_card.md (violates panel-v2 Zero-Code rule).")
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) > MAX_PET_CARD_BYTES:
        raise ValueError(f"pet_card.md exceeded {MAX_PET_CARD_BYTES} bytes cap ({len(raw_bytes)} bytes).")
    return text


def write_fpack(
    out_dir: Path,
    pack_id: str,
    cutoff_date: str,
    horizon_days: int,
    neutralize_mode: str,
    uses_fundamentals: bool,
    weights: Dict[str, float],
    metrics: Dict[str, object],
    enabled_regimes: Sequence[str],
    muted_regimes: Sequence[str],
    q_navs: np.ndarray,
    bench_nav: np.ndarray,
    excess_nav: np.ndarray,
    signal_matrix: Optional[np.ndarray] = None,
    dates: Optional[Sequence[str]] = None,
    engine_tier: str = "local_fast",
    owner_pet: Optional[str] = None,
    slot: Optional[str] = None,
    make_zip: bool = True,
    created_ts14: str = "",
    factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Optional[Sequence[str]] = None,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
    mainline_only: bool = False,
    base_strategy: Optional[Dict[str, object]] = None,
    *,
    factor_neutralize: Optional[Dict[str, str]] = None,
    kept_mask: Optional[np.ndarray] = None,
    codes: Optional[Sequence[str]] = None,
    purify_curves: Optional[Dict[str, Sequence[float]]] = None,
    curve_kind: str = "",
    tightness: str = "",
    selected_exits: Optional[Sequence[str]] = None,
    kept_exit_tau: Optional[np.ndarray] = None,
) -> Path:
    """Materialize a complete, PIT-fingerprinted `.fpack` folder (and optional `.fpack.zip`)."""
    pack_dir = Path(out_dir) / f"{pack_id}.fpack"
    pack_dir.mkdir(parents=True, exist_ok=True)
    s_slice = style_slice if style_slice != "all" else str(metrics.get("style_slice") or "all")
    s_norm = style_norm if style_slice != "all" else str(metrics.get("style_norm") or "size_neutral")
    ml_flag = bool(mainline_only or metrics.get("mainline_only", False))
    eff_tight = str(tightness or metrics.get("tightness") or "standard")
    if eff_tight not in ("loose", "standard", "strict"):
        eff_tight = "standard"
    raw_bs_in = base_strategy if isinstance(base_strategy, dict) else (metrics.get("base_strategy") if isinstance(metrics.get("base_strategy"), dict) else None)
    norm_bs = normalize_base_strategy(raw_bs_in)
    eff_uses_fund = bool(uses_fundamentals or (s_slice != "all"))
    clean_roles = {
        str(k): str(v)
        for k, v in ((factor_roles if factor_roles is not None else metrics.get("factor_roles")) or {}).items()
        if v in ("filter", "veto")
    }
    clean_gates = [
        str(g) for g in ((selected_gates if selected_gates is not None else metrics.get("selected_gates")) or ()) if g
    ]
    clean_exits = normalize_exit_ids(
        (selected_exits if selected_exits is not None else metrics.get("selected_exits")) or ()
    )

    def _fin(key: str, default: float = 0.0) -> float:
        raw = metrics.get(key)
        try:
            return float(default if raw is None else raw)
        except (TypeError, ValueError):
            return float("nan")

    ic_v = _fin("ic_mean", 0.0)
    icir_v = _fin("icir_ann", 0.0)
    ex_v = _fin("ann_excess_return", 0.0)
    corr_v = _fin("max_zoo_corr", 1.0)
    dsr_v = _fin("dsr", 0.0)
    all_fin = all(math.isfinite(x) for x in (ic_v, icir_v, ex_v, corr_v, dsr_v))
    corr_ok = all_fin and corr_v < 0.70
    is_reaction = (engine_tier in ("reaction_v18", "reaction_v19", "reaction_v110")) or (str(metrics.get("recipe_mode") or "") == "strategy_reaction")
    if is_reaction:
        status_gate = evaluate_reaction_status_gate(metrics)
    else:
        sample_ok = True if "valid_days" not in metrics else (metrics.get("valid_days") is not None and int(metrics["valid_days"]) >= 60)
        ic_ok = all_fin and abs(ic_v) >= 0.03
        icir_ok = all_fin and abs(icir_v) >= 0.50
        ex_ok = all_fin and ex_v > 0.0
        dsr_ok = all_fin and dsr_v >= 0.90
        if sample_ok and ic_ok and icir_ok and ex_ok and corr_ok and dsr_ok:
            status_gate = "PASS"
        elif sample_ok and ic_ok and ex_ok and not dsr_ok:
            status_gate = "WARN_OVERFIT"
        else:
            status_gate = "FAIL"

    # Pass raw_bs_in (preserving pinned_signals!) so different custom pastes never collide on formula_hash
    f_hash = compute_formula_hash(
        weights, neutralize_mode, horizon_days, clean_roles, clean_gates,
        s_slice, s_norm, raw_bs_in, mainline_only=ml_flag, tightness=eff_tight, selected_exits=clean_exits,
    )
    cost_rt = float(metrics.get("cost_round_trip_bps", 18.0))
    prev_ts = ""
    if (pack_dir / "manifest.json").is_file():
        with contextlib.suppress(Exception):
            old_mf = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
            if old_mf.get("pit_fingerprint", {}).get("formula_hash") == f_hash and old_mf.get("owner_pet") == owner_pet and old_mf.get("slot") == slot:
                prev_ts = str(old_mf.get("pit_fingerprint", {}).get("created_ts14") or "")
    ts14_clean = "".join(c for c in str(prev_ts or created_ts14 or "") if c.isdigit())[:14]
    if len(ts14_clean) != 14:
        ts14_clean = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d%H%M%S")

    eff_curve_kind = curve_kind or ("purify3col" if (is_reaction or purify_curves) else "quantile5")
    has_signals = (signal_matrix is not None) or (kept_mask is not None)
    manifest = {
        "schema_version": "fpack.v1",
        "pack_id": pack_id,
        "engine_tier": engine_tier,
        "owner_pet": owner_pet,
        "slot": slot,
        "curve_kind": eff_curve_kind,
        "pit_fingerprint": {
            "dataset_id": "u40_daily_panel",
            "data_cutoff_date": cutoff_date,
            "created_ts14": ts14_clean,
            "price_basis": "arena_qfq",
            "fundamental_align": "ann_date_plus_1d" if eff_uses_fund else "not_used",
            "cross_sectional_hygiene": f"per_date_mad5_{neutralize_mode}_zscore",
            "formula_hash": f_hash,
        },
        "universe": {
            "filter": "pit_mktcap >= 40e8 AND not_st AND not_suspended AND t1_open_tradable",
            "style_slice": s_slice,
            "style_norm": s_norm,
            "mainline_only": ml_flag,
            **({"base_strategy": norm_bs} if norm_bs is not None else {}),
        },
        "target": {
            "horizon_days": int(horizon_days),
            "entry_exec": "open_t+1",
            "exit_exec": f"dynamic_t1_open_or_t+1+{int(horizon_days)}" if clean_exits else f"open_t+1+{int(horizon_days)}",
            **({"exit_rules": clean_exits} if clean_exits else {}),
        },
        "cost_model": {"round_trip_bps": cost_rt, "stamp_duty_sell_bps": 5.0},
        "validation": {
            "n_trials": int(metrics.get("n_trials", 1)),
            "dsr": round(float(metrics.get("dsr", 0.0)), 4),
            "nw_t_stat": round(float(metrics.get("nw_t_stat", 0.0)), 3),
            "max_zoo_corr": round(float(metrics.get("max_zoo_corr", 0.0)), 4),
            "status_gate": status_gate,
        },
        "regime_gate": {
            "source": "emotion_v2_1_decide_v2",
            "enabled_states": list(enabled_regimes),
            "muted_states": list(muted_regimes),
            "market_gates": clean_gates,
        },
        "consumers": {
            "kline_subchart_ready": has_signals,
            "screener_column_ready": has_signals,
            "sim_dojo_ready": status_gate == "PASS",
        },
    }

    pet_md = render_pet_card_md(
        pack_id=pack_id, engine_tier=engine_tier, status_gate=status_gate, cutoff_date=cutoff_date,
        horizon_days=horizon_days, cost_rt_bps=cost_rt, weights=weights, metrics=metrics,
        enabled_regimes=enabled_regimes, muted_regimes=muted_regimes, owner_pet=owner_pet, slot=slot,
        factor_roles=clean_roles, selected_gates=clean_gates, style_slice=s_slice, style_norm=s_norm,
        base_strategy=norm_bs, selected_exits=clean_exits,
    )

    (pack_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    rules_doc: Dict[str, object] = {
        "neutralize_mode": neutralize_mode,
        "horizon_days": int(horizon_days),
        "weights": weights,
        "curve_kind": eff_curve_kind,
        "tightness": eff_tight,
    }
    if factor_neutralize:
        rules_doc["factor_neutralize"] = {str(k): str(v) for k, v in factor_neutralize.items()}
    if clean_roles:
        rules_doc["factor_roles"] = clean_roles
    if clean_gates:
        rules_doc["selected_gates"] = clean_gates
    if clean_exits:
        rules_doc["selected_exits"] = clean_exits
    if s_slice != "all":
        rules_doc["style_slice"] = s_slice
        rules_doc["style_norm"] = s_norm
    if ml_flag:
        rules_doc["mainline_only"] = True
    if norm_bs is not None:
        pins = extract_pinned_signals(raw_bs_in)
        rules_doc["base_strategy"] = {**norm_bs, "pinned_signals": pins} if pins else norm_bs
    (pack_dir / "weights_or_rules.json").write_text(json.dumps(rules_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    serializable_metrics = {
        k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else v)
        for k, v in metrics.items()
        if not isinstance(v, np.ndarray)
    }
    (pack_dir / "metrics.json").write_text(json.dumps(serializable_metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (pack_dir / "pet_card.md").write_text(pet_md, encoding="utf-8")

    eq_payload: Dict[str, Any] = {
        "q_navs": np.asarray(q_navs, dtype=np.float32),
        "bench_nav": np.asarray(bench_nav, dtype=np.float32),
        "excess_nav": np.asarray(excess_nav, dtype=np.float32),
    }
    if dates is not None:
        eq_payload["dates"] = np.asarray(list(dates), dtype="U12")
    if isinstance(purify_curves, dict):
        for k_nav in ("baseline_nav", "kept_nav", "dropped_nav"):
            if k_nav in purify_curves:
                eq_payload[k_nav] = np.asarray(purify_curves[k_nav], dtype=np.float32)
        if "dates" in purify_curves:
            eq_payload["purify_dates"] = np.asarray(list(purify_curves["dates"]), dtype="U12")
    np.savez_compressed(pack_dir / "equity_curve.npz", **eq_payload)

    if signal_matrix is not None or kept_mask is not None:
        sig_payload: Dict[str, Any] = {"dates": np.asarray(dates if dates is not None else [], dtype="U12")}
        if codes is not None:
            sig_payload["codes"] = np.asarray(list(codes), dtype="U12")
        if signal_matrix is not None:
            sig_payload["signal_pct"] = np.asarray(signal_matrix, dtype=np.float16)
        if kept_mask is not None:
            km_bool = np.asarray(kept_mask, dtype=bool)
            sig_payload["kept_bits"] = np.packbits(km_bool.astype(np.uint8), axis=1)
            sig_payload["n_codes"] = np.asarray([km_bool.shape[1]], dtype=np.int32)
        if kept_exit_tau is not None:
            sig_payload["kept_exit_tau"] = np.asarray(kept_exit_tau, dtype=np.uint8)
        np.savez_compressed(pack_dir / "signals.npz", **sig_payload)

    if make_zip:
        zip_path = Path(out_dir) / f"{pack_id}.fpack.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp in sorted(pack_dir.iterdir()):
                zf.write(fp, arcname=f"{pack_id}.fpack/{fp.name}")
        return zip_path
    return pack_dir


def read_fpack_curves(pack_dir: Path, curve_kind: str = "") -> Dict[str, Any]:
    """Read stored equity curves (`purify3col` or `quantile5`) from `equity_curve.npz`."""
    eq_fp = Path(pack_dir) / "equity_curve.npz"
    if not eq_fp.is_file():
        return {"curve_kind": curve_kind or "quantile5"}
    with contextlib.suppress(Exception), np.load(eq_fp, allow_pickle=False) as z:
        keys = set(z.files)
        if (curve_kind == "purify3col" or "kept_nav" in keys) and {"baseline_nav", "kept_nav", "dropped_nav"}.issubset(keys):
            dts = [str(x) for x in (z["purify_dates"].tolist() if "purify_dates" in keys else (z["dates"].tolist() if "dates" in keys else []))]
            return {
                "curve_kind": "purify3col",
                "dates": dts,
                "baseline_nav": [round(float(v), 5) for v in z["baseline_nav"].tolist()],
                "kept_nav": [round(float(v), 5) for v in z["kept_nav"].tolist()],
                "dropped_nav": [round(float(v), 5) for v in z["dropped_nav"].tolist()],
            }
        qn = z["q_navs"] if "q_navs" in keys else np.zeros((0, 0))
        bn = z["bench_nav"] if "bench_nav" in keys else np.zeros(0)
        en = z["excess_nav"] if "excess_nav" in keys else np.zeros(0)
        dts_raw = [str(x) for x in (z["dates"].tolist() if "dates" in keys else [])]
        if len(dts_raw) == len(en) + 2:
            dts_raw = dts_raw[1:-1]
        return {
            "curve_kind": "quantile5",
            "dates": dts_raw[: len(en)] if dts_raw else [],
            "q_navs": [[round(float(v), 5) for v in row] for row in qn.tolist()],
            "bench_nav": [round(float(v), 5) for v in bn.tolist()],
            "excess_nav": [round(float(v), 5) for v in en.tolist()],
        }
    return {"curve_kind": curve_kind or "quantile5"}


def validate_fpack_pit(pack_dir: Path, require_pass_for_sim: bool = True) -> Dict[str, object]:
    """Fail-closed PIT & anti-lookahead audit before Sim Replay or Pet Arena loads a pack."""
    manifest_file = Path(pack_dir) / "manifest.json"
    pet_card_file = Path(pack_dir) / "pet_card.md"
    if not manifest_file.exists() or not pet_card_file.exists():
        raise FileNotFoundError("Incomplete .fpack bundle: missing manifest.json or pet_card.md.")

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    pit = manifest.get("pit_fingerprint", {})
    if pit.get("price_basis") != "arena_qfq":
        raise ValueError(f"PIT violation: price_basis must be 'arena_qfq', got {pit.get('price_basis')!r}.")
    if pit.get("fundamental_align") not in ("ann_date_plus_1d", "not_used"):
        raise ValueError("PIT violation: fundamentals must be aligned on 'ann_date_plus_1d' (never report-period ffill).")
    if manifest.get("target", {}).get("entry_exec") != "open_t+1":
        raise ValueError("Execution violation: A-share entry_exec must be 'open_t+1' (T+1 compliant).")
    univ_doc = manifest.get("universe") or {}
    if univ_doc.get("style_slice", "all") not in STYLE_POOL_PLAIN:
        raise ValueError(f"Universe violation: unsupported style_slice {univ_doc.get('style_slice')!r}.")
    if univ_doc.get("style_norm", "size_neutral") not in ("size_neutral", "raw_share"):
        raise ValueError(f"Universe violation: unsupported style_norm {univ_doc.get('style_norm')!r}.")
    raw_bs = univ_doc.get("base_strategy")
    if raw_bs is not None and (not isinstance(raw_bs, dict) or not str(raw_bs.get("strategy_id") or "").strip()):
        raise ValueError("Universe violation: base_strategy must carry non-empty strategy_id.")
    if BARE_TICKER_RE.search(pet_card_file.read_text(encoding="utf-8")):
        raise ValueError("Zero-Code violation: bare ticker symbol found inside pet_card.md.")
    if require_pass_for_sim and manifest.get("validation", {}).get("status_gate") != "PASS":
        raise PermissionError(
            f"Overfit gate blocked pack {manifest.get('pack_id')}: status_gate={manifest.get('validation', {}).get('status_gate')}."
        )
    return manifest

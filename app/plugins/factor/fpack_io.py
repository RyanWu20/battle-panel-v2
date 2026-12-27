"""panel-v2 Standardized Factor Backtest Pack (.fpack) Serializer & PIT Validator."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Dict, List, Optional, Sequence
import zipfile
import numpy as np

MAX_PET_CARD_BYTES = 1536
BARE_TICKER_RE = re.compile(r"(?<!\d)(?:00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)")
STYLE_POOL_PLAIN = {"all": "全池", "dividend": "红利低波", "whitehorse": "绩优白马", "growth": "机构成长", "hotmoney": "游资弹性"}


def compute_formula_hash(
    weights: Dict[str, float],
    neutralize_mode: str,
    horizon_days: int,
    factor_roles: Optional[Dict[str, str]] = None,
    selected_gates: Optional[Sequence[str]] = None,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
) -> str:
    payload: Dict[str, object] = {"w": sorted(weights.items()), "neut": neutralize_mode, "h": horizon_days}
    clean_r = {k: v for k, v in (factor_roles or {}).items() if v in ("filter", "veto")}
    clean_g = sorted(dict.fromkeys(selected_gates or ()))
    if clean_r:
        payload["roles"] = sorted(clean_r.items())
    if clean_g:
        payload["gates"] = clean_g
    if style_slice and style_slice != "all":
        payload["style"] = f"{style_slice}:{style_norm or 'size_neutral'}"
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
) -> str:
    """Render ultra-compact <= 1.5 KB Markdown tactical card with zero bare stock codes."""
    roles = factor_roles if factor_roles is not None else (metrics.get("factor_roles") if isinstance(metrics.get("factor_roles"), dict) else {})
    gates = list(selected_gates) if selected_gates is not None else (list(metrics.get("selected_gates") or []) if isinstance(metrics.get("selected_gates"), list) else [])
    s_slice = style_slice if style_slice != "all" else str(metrics.get("style_slice") or "all")
    s_norm = style_norm if style_slice != "all" else str(metrics.get("style_norm") or "size_neutral")
    pool_tag = "PIT市值>=40亿前复权" if s_slice == "all" else f"PIT市值>=40亿·{STYLE_POOL_PLAIN.get(s_slice, s_slice)}({'同盘子比' if s_norm == 'size_neutral' else '原始重仓'})前复权"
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

    lines = [
        f"[战术因子包: {pack_id} | 引擎: {engine_tier} | 门禁: {status_gate}{owner_tag}]",
        f"数据截止: {cutoff_date} | 股票池: {pool_tag} | 周期: T+1开盘持{horizon_days}日 | 摩擦: {cost_rt_bps:.1f}bps",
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
        "实战红线: T+1开盘一字涨停严禁排板追单；跌停封死计入延期卖出损耗；所属板块60日拥挤度>95分位时主动减半仓。",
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
) -> Path:
    """Materialize a complete, PIT-fingerprinted `.fpack` folder (and optional `.fpack.zip`)."""
    pack_dir = Path(out_dir) / f"{pack_id}.fpack"
    pack_dir.mkdir(parents=True, exist_ok=True)
    s_slice = style_slice if style_slice != "all" else str(metrics.get("style_slice") or "all")
    s_norm = style_norm if style_slice != "all" else str(metrics.get("style_norm") or "size_neutral")
    ml_flag = bool(mainline_only or metrics.get("mainline_only", False))
    eff_uses_fund = bool(uses_fundamentals or (s_slice != "all"))
    clean_roles = {
        str(k): str(v)
        for k, v in ((factor_roles if factor_roles is not None else metrics.get("factor_roles")) or {}).items()
        if v in ("filter", "veto")
    }
    clean_gates = [
        str(g) for g in ((selected_gates if selected_gates is not None else metrics.get("selected_gates")) or ()) if g
    ]

    def _fin(key: str, default: float = 0.0) -> float:
        raw = metrics.get(key)
        try:
            val = float(default if raw is None else raw)
        except (TypeError, ValueError):
            return float("nan")
        return val

    ic_v = _fin("ic_mean", 0.0)
    icir_v = _fin("icir_ann", 0.0)
    ex_v = _fin("ann_excess_return", 0.0)
    corr_v = _fin("max_zoo_corr", 1.0)
    dsr_v = _fin("dsr", 0.0)
    all_fin = all(math.isfinite(x) for x in (ic_v, icir_v, ex_v, corr_v, dsr_v))
    sample_ok = True if "valid_days" not in metrics else (metrics.get("valid_days") is not None and int(metrics["valid_days"]) >= 60)

    ic_ok = all_fin and abs(ic_v) >= 0.03
    icir_ok = all_fin and abs(icir_v) >= 0.50
    ex_ok = all_fin and ex_v > 0.0
    corr_ok = all_fin and corr_v < 0.70
    dsr_ok = all_fin and dsr_v >= 0.90

    if sample_ok and ic_ok and icir_ok and ex_ok and corr_ok and dsr_ok:
        status_gate = "PASS"
    elif sample_ok and ic_ok and ex_ok and not dsr_ok:
        status_gate = "WARN_OVERFIT"
    else:
        status_gate = "FAIL"

    f_hash = compute_formula_hash(weights, neutralize_mode, horizon_days, clean_roles, clean_gates, s_slice, s_norm)
    cost_rt = float(metrics.get("cost_round_trip_bps", 18.0))
    prev_ts = ""
    if (pack_dir / "manifest.json").is_file():
        try:
            old_mf = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
            if old_mf.get("pit_fingerprint", {}).get("formula_hash") == f_hash and old_mf.get("owner_pet") == owner_pet and old_mf.get("slot") == slot:
                prev_ts = str(old_mf.get("pit_fingerprint", {}).get("created_ts14") or "")
        except Exception:
            prev_ts = ""
    ts14_clean = "".join(c for c in str(prev_ts or created_ts14 or "") if c.isdigit())[:14]
    if len(ts14_clean) != 14:
        ts14_clean = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d%H%M%S")

    manifest = {
        "schema_version": "fpack.v1",
        "pack_id": pack_id,
        "engine_tier": engine_tier,
        "owner_pet": owner_pet,
        "slot": slot,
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
        },
        "target": {
            "horizon_days": int(horizon_days),
            "entry_exec": "open_t+1",
            "exit_exec": f"open_t+1+{int(horizon_days)}",
        },
        "cost_model": {
            "round_trip_bps": cost_rt,
            "stamp_duty_sell_bps": 5.0,
        },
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
            "kline_subchart_ready": signal_matrix is not None,
            "screener_column_ready": signal_matrix is not None,
            "sim_dojo_ready": status_gate == "PASS",
        },
    }

    pet_md = render_pet_card_md(
        pack_id=pack_id,
        engine_tier=engine_tier,
        status_gate=status_gate,
        cutoff_date=cutoff_date,
        horizon_days=horizon_days,
        cost_rt_bps=cost_rt,
        weights=weights,
        metrics=metrics,
        enabled_regimes=enabled_regimes,
        muted_regimes=muted_regimes,
        owner_pet=owner_pet,
        slot=slot,
        factor_roles=clean_roles,
        selected_gates=clean_gates,
        style_slice=s_slice,
        style_norm=s_norm,
    )

    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rules_doc: Dict[str, object] = {"neutralize_mode": neutralize_mode, "horizon_days": horizon_days, "weights": weights}
    if clean_roles:
        rules_doc["factor_roles"] = clean_roles
    if clean_gates:
        rules_doc["selected_gates"] = clean_gates
    if s_slice != "all":
        rules_doc["style_slice"] = s_slice
        rules_doc["style_norm"] = s_norm
    if ml_flag:
        rules_doc["mainline_only"] = True
    (pack_dir / "weights_or_rules.json").write_text(
        json.dumps(rules_doc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    serializable_metrics = {
        k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else v)
        for k, v in metrics.items()
        if not isinstance(v, np.ndarray)
    }
    (pack_dir / "metrics.json").write_text(
        json.dumps(serializable_metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (pack_dir / "pet_card.md").write_text(pet_md, encoding="utf-8")

    np.savez_compressed(
        pack_dir / "equity_curve.npz",
        q_navs=np.asarray(q_navs, dtype=np.float32),
        bench_nav=np.asarray(bench_nav, dtype=np.float32),
        excess_nav=np.asarray(excess_nav, dtype=np.float32),
    )

    if signal_matrix is not None:
        date_arr = np.asarray(dates if dates is not None else [], dtype="U10")
        np.savez_compressed(
            pack_dir / "signals.npz",
            signal_pct=np.asarray(signal_matrix, dtype=np.float16),
            dates=date_arr,
        )

    if make_zip:
        zip_path = Path(out_dir) / f"{pack_id}.fpack.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp in sorted(pack_dir.iterdir()):
                zf.write(fp, arcname=f"{pack_id}.fpack/{fp.name}")
        return zip_path
    return pack_dir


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

    card_bytes = pet_card_file.read_bytes()
    if len(card_bytes) > MAX_PET_CARD_BYTES:
        raise ValueError(f"pet_card.md exceeds {MAX_PET_CARD_BYTES}-byte prompt budget.")
    if BARE_TICKER_RE.search(card_bytes.decode("utf-8")):
        raise ValueError("pet_card.md contains bare 6-digit ticker code.")

    gate = manifest.get("validation", {}).get("status_gate")
    if require_pass_for_sim and gate != "PASS":
        raise PermissionError(f"Pack {manifest.get('pack_id')} blocked from Sim/Arena (status_gate={gate!r}).")

    return manifest

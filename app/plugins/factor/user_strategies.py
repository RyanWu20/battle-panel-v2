# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.10 — Causal Base Strategy Reader & `.fpack` Replayer (`user_strategies.py`, <= 600 lines).

Purges static `watchlist` (`wl:*`) groups and single-day `slot_*.json` (`slot:*`) snapshots from base strategies,
preserving only:
1) `universe_default` (`全市场自由合成`)
2) 7 single-source causal panel selection playbooks (`selection_playbooks.py`)
3) PIT-filtered saved `.fpack` packs (`packs/*.fpack` & `fpacks/*.fpack`, with lossless `signals.npz` `kept_bits` replay)
4) External historical selection imports (`ext:custom_paste`, `>= 5` trading days -> PIT purification; `< 5` -> zero-hindsight snapshot diagnosis).
"""
from __future__ import annotations

import bisect
import contextlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import numpy as np

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_playbooks = _load_sibling(__file__, __package__ or "", "factor", "selection_playbooks")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")

BUILTIN_SELECTION_PLAYBOOKS = _playbooks.BUILTIN_SELECTION_PLAYBOOKS
PLAYBOOK_DEFAULT_HORIZON = _playbooks.PLAYBOOK_DEFAULT_HORIZON

_CODE_TOKEN_RE = re.compile(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(SZ|SH))?(?!\d)", re.IGNORECASE)
_DATE_TOKEN_RE = re.compile(r"(20\d{2}[-/.]?\d{2}[-/.]?\d{2})")


def normalize_ashare_code(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    m = _CODE_TOKEN_RE.search(s)
    if not m:
        return ""
    c6 = m.group(1)
    sfx = (m.group(2) or ("SH" if c6.startswith(("60", "68")) else "SZ")).upper()
    return f"{c6}.{sfx}"


def load_stock_names_map(ctx: Any) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Return `(code_or_c6_to_name, exact_name_to_full_code)` with zero bare numeric names."""
    by_code: Dict[str, str] = {}
    by_name: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        raw = ctx.json_read("stock_names")
        src = raw.get("names") if isinstance(raw, dict) and isinstance(raw.get("names"), dict) else raw
        if isinstance(src, dict):
            for k, v in src.items():
                fc = normalize_ashare_code(k)
                nm = str(v or "").strip()
                if fc and nm and not _CODE_TOKEN_RE.search(nm):
                    by_code[fc] = nm
                    by_code[fc[:6]] = nm
                    by_name.setdefault(nm, fc)
                    by_name.setdefault(nm.replace(" ", ""), fc)
    return by_code, by_name


def format_stock_capsule(code: str, names_map: Dict[str, str], fallback_name: str = "") -> Dict[str, str]:
    fc = normalize_ashare_code(code)
    if not fc:
        return {"code": "", "name": "", "capsule": ""}
    fb = str(fallback_name or "").strip()
    if _CODE_TOKEN_RE.search(fb):
        fb = ""
    nm = names_map.get(fc) or names_map.get(fc[:6]) or fb or "A股标的"
    return {"code": fc, "name": nm, "capsule": f"{nm} {fc}"}


def iter_fpack_dirs(data_dir: Path) -> List[Path]:
    """Scan both `data/panel_v2/factor/packs/*.fpack` and `fpacks/*.fpack` (deduplicated by stem)."""
    seen: Set[str] = set()
    out: List[Path] = []
    for sub in ("packs", "fpacks"):
        d = Path(data_dir) / sub
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.fpack"), reverse=True):
            if p.is_dir() and p.stem not in seen and (p / "manifest.json").is_file():
                seen.add(p.stem)
                out.append(p)
    out.sort(key=lambda p: p.stem, reverse=True)
    return out


def list_visible_fpacks(ctx: Any, eff_d8: str, eff_ts14: str = "") -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for pdir in iter_fpack_dirs(Path(ctx.data_dir)):
        with contextlib.suppress(Exception):
            mf = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
            pit = mf.get("pit_fingerprint", {})
            cut_iso = str(pit.get("data_cutoff_date") or "")
            cut_d8 = norm_d8(cut_iso)
            c_ts14 = _store.norm_ts14(pit.get("created_ts14") or cut_d8, "235959")
            if (eff_d8 and (not cut_d8 or cut_d8 > eff_d8)) or (eff_ts14 and (not c_ts14 or c_ts14 > eff_ts14)):
                continue
            metrics = json.loads((pdir / "metrics.json").read_text(encoding="utf-8")) if (pdir / "metrics.json").is_file() else {}
            rules = json.loads((pdir / "weights_or_rules.json").read_text(encoding="utf-8")) if (pdir / "weights_or_rules.json").is_file() else {}
            pet_md = (pdir / "pet_card.md").read_text(encoding="utf-8") if (pdir / "pet_card.md").is_file() else ""
            raw_bs = rules.get("base_strategy") or (mf.get("universe") or {}).get("base_strategy") or metrics.get("base_strategy")
            norm_bs = _io.normalize_base_strategy(raw_bs if isinstance(raw_bs, dict) else None)
            ck = str(mf.get("curve_kind") or rules.get("curve_kind") or ("purify3col" if norm_bs else "quantile5"))
            out.append({
                "pack_id": mf.get("pack_id", pdir.stem),
                "engine_tier": mf.get("engine_tier", "local_fast"),
                "curve_kind": ck,
                "cutoff_date": cut_iso,
                "horizon_days": int(mf.get("target", {}).get("horizon_days") or rules.get("horizon_days") or 5),
                "status_gate": mf.get("validation", {}).get("status_gate", "FAIL"),
                "dsr": mf.get("validation", {}).get("dsr", 0.0),
                "n_trials": mf.get("validation", {}).get("n_trials", 1),
                "enabled_regimes": mf.get("regime_gate", {}).get("enabled_states", []),
                "selected_gates": rules.get("selected_gates") or mf.get("regime_gate", {}).get("market_gates") or metrics.get("selected_gates") or [],
                "selected_exits": rules.get("selected_exits") or (mf.get("target") or {}).get("exit_rules") or metrics.get("selected_exits") or [],
                "factor_roles": rules.get("factor_roles") or metrics.get("factor_roles") or {},
                "factor_neutralize": rules.get("factor_neutralize") or {},
                "style_slice": rules.get("style_slice") or mf.get("universe", {}).get("style_slice") or metrics.get("style_slice") or "all",
                "style_norm": rules.get("style_norm") or mf.get("universe", {}).get("style_norm") or metrics.get("style_norm") or "size_neutral",
                "mainline_only": bool(rules.get("mainline_only") or mf.get("universe", {}).get("mainline_only") or False),
                "tightness": str(rules.get("tightness") or metrics.get("tightness") or "standard"),
                "base_strategy": norm_bs,
                "_raw_base_strategy": raw_bs if isinstance(raw_bs, dict) else None,
                "weights": rules.get("weights", {}),
                "neutralize_mode": rules.get("neutralize_mode", "ind_and_size"),
                "metrics": metrics,
                "pet_card_md": pet_md,
                "has_zip": (pdir.parent / f"{pdir.stem}.fpack.zip").is_file(),
                "_dir": str(pdir),
            })
    return out


def get_visible_fpack_detail(ctx: Any, pack_id: str, eff_d8: str, eff_ts14: str = "") -> Optional[Dict[str, Any]]:
    """Return full `.fpack` metadata + stored curves (`purify3col` or `quantile5`) for `GET /fpacks/{pack_id}`."""
    pk = next((x for x in list_visible_fpacks(ctx, eff_d8, eff_ts14) if x["pack_id"] == pack_id), None)
    if pk is None:
        return None
    curves = _io.read_fpack_curves(Path(pk["_dir"]), pk.get("curve_kind") or "")
    raw_bs = pk.get("_raw_base_strategy") if isinstance(pk.get("_raw_base_strategy"), dict) else None
    pins = _io.extract_pinned_signals(raw_bs)
    clean = {k: v for k, v in pk.items() if not k.startswith("_")}
    if pins:
        clean["restored_signals_text"] = "\n".join(
            f"{p[:4]}-{p[4:6]}-{p[6:8]} {p[9:]}" for p in pins
        )
    clean["curves"] = curves
    return clean


def _snap_to_trading_day(raw_d8: str, cal_dates: Sequence[str], eff_d8: str) -> str:
    d8 = norm_d8(raw_d8)
    if not d8 or (eff_d8 and d8 > eff_d8) or not cal_dates:
        return ""
    idx = bisect.bisect_right(cal_dates, d8) - 1
    return cal_dates[idx] if idx >= 0 else ""


def list_user_strategies(ctx: Any, *, asof: str = "") -> Dict[str, Any]:
    """Read-only enumeration of authentic causal base strategies (`GET /api/p/factor/user_strategies`)."""
    eff_d8, eff_ts14, in_rep = _store.resolve_effective_clock(ctx, asof)
    fmap = _reg.get_factor_map()
    strategies: List[Dict[str, Any]] = [{
        "strategy_id": "universe_default",
        "label": "全市场自由合成",
        "short_label": "全市场自由合成",
        "source_kind": "default",
        "expected_mode": "COOK_3_DISHES",
        "default_horizon": 5,
        "desc": "不限底盘战法，在股票池内直接合成短线、波段与挑天 3 套方案",
    }]
    for pb in BUILTIN_SELECTION_PLAYBOOKS:
        strategies.append({
            "strategy_id": pb["id"],
            "label": pb["label"],
            "short_label": pb["label"],
            "source_kind": "panel_selection",
            "expected_mode": "HISTORICAL_STREAM",
            "default_horizon": int(pb["default_horizon"]),
            "desc": pb["desc"],
        })
    for pk in list_visible_fpacks(ctx, eff_d8, eff_ts14):
        w_names = [fmap[k].cn_name if k in fmap else k for k in list((pk.get("weights") or {}).keys())[:3] if k != "base_only"]
        ex_names = [_io.EXIT_PLAIN_NAMES[e] for e in (pk.get("selected_exits") or ()) if e in _io.EXIT_PLAIN_NAMES]
        tag_txt = "+".join([*w_names, *ex_names]) or "自定义"
        strategies.append({
            "strategy_id": f"fpack:{pk['pack_id']}",
            "label": f"已存配方 · {pk['pack_id']}（{tag_txt}）",
            "short_label": pk["pack_id"],
            "source_kind": "saved_fpack",
            "expected_mode": "HISTORICAL_STREAM",
            "default_horizon": int(pk.get("horizon_days") or 10),
            "desc": f"截止 {pk['cutoff_date']} · 最长持{pk['horizon_days']}日 · 支持叠加新条件二次提纯",
        })
    strategies.append({
        "strategy_id": "ext:custom_paste",
        "label": "导入历史信号",
        "short_label": "导入历史信号",
        "source_kind": "external_paste",
        "expected_mode": "AUTO_DETECT",
        "default_horizon": 10,
        "desc": "粘贴 ≥5 个历史交易日选股记录走提纯回测；单日名单自动走截面碰撞诊断",
    })
    return {
        "ok": True,
        "asof": _store.d8_to_iso(eff_d8),
        "asof_d8": eff_d8,
        "is_replay": in_rep,
        "default_id": "universe_default",
        "strategies": strategies,
    }


def parse_external_selection_text(
    raw_text: str,
    codes: Sequence[str],
    dates_d8: Sequence[str],
    eff_d8: str,
    names_map: Dict[str, str],
    name_to_code: Dict[str, str],
) -> Tuple[np.ndarray, Set[str], List[str]]:
    """Parse `(date + code/name)` or static stock codes/names; normalizes all hits to full `002371.SZ`."""
    t_len, n_len = len(dates_d8), len(codes)
    mask = np.zeros((t_len, n_len), dtype=bool)
    c_to_j = {c: j for j, c in enumerate(codes)}
    d_to_i = {d: i for i, d in enumerate(dates_d8)}
    matched_dates: Set[str] = set()
    matched_codes: List[str] = []
    undated_hits: List[str] = []
    sorted_names = sorted((nm for nm in name_to_code if len(nm) >= 2), key=len, reverse=True)
    _ = names_map

    for raw_line in str(raw_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        dm = _DATE_TOKEN_RE.search(line)
        raw_d8 = norm_d8(dm.group(1)) if dm else ""
        line_wo_date = line[: dm.start()] + " " + line[dm.end() :] if dm else line

        found_fc: List[str] = []
        for m in _CODE_TOKEN_RE.finditer(line_wo_date):
            fc = normalize_ashare_code(m.group(0))
            if fc and fc not in found_fc:
                found_fc.append(fc)
        if not found_fc:
            compact = line_wo_date.replace(" ", "")
            for nm in sorted_names:
                if nm in line_wo_date or nm in compact:
                    fc = name_to_code[nm]
                    if fc not in found_fc:
                        found_fc.append(fc)
        if not found_fc:
            continue
        snapped_d8 = _snap_to_trading_day(raw_d8, dates_d8, eff_d8) if raw_d8 else ""
        if not raw_d8:
            undated_hits.extend(found_fc)
        for fc in found_fc:
            if fc not in matched_codes:
                matched_codes.append(fc)
            j = c_to_j.get(fc)
            if j is not None and snapped_d8 and snapped_d8 in d_to_i:
                mask[d_to_i[snapped_d8], j] = True
                matched_dates.add(snapped_d8)
    if matched_dates and undated_hits:
        raise ValueError(
            f"检测到混合粘贴了「带日期历史记录」与「无日期股票行（如 {undated_hits[0]}）」："
            "历史提纯回测请为每行补齐交易日期，或仅粘贴今日单期名单走截面碰撞诊断"
        )
    return mask, matched_dates, matched_codes


def _load_kept_mask_from_signals_npz(pdir: Path, cube: Dict[str, Any]) -> Optional[np.ndarray]:
    """Losslessly reconstruct boolean `[T, N]` `kept_mask` from `signals.npz` when stored."""
    sig_fp = pdir / "signals.npz"
    if not sig_fp.is_file():
        return None
    with contextlib.suppress(Exception), np.load(sig_fp, allow_pickle=False) as z:
        if "kept_bits" not in z.files or "dates" not in z.files:
            return None
        n_stored = int(z["n_codes"][0]) if "n_codes" in z.files else len(cube["codes"])
        unpacked = np.unpackbits(z["kept_bits"], axis=1)[:, :n_stored].astype(bool)
        z_dates = [norm_d8(str(x)) for x in z["dates"].tolist()]
        z_codes = [str(x) for x in z["codes"].tolist()] if "codes" in z.files else list(cube["codes"])[:n_stored]
        if z_dates == list(cube["dates"]) and z_codes == list(cube["codes"]):
            return unpacked & cube["universe_mask"]
        out = np.zeros_like(cube["universe_mask"], dtype=bool)
        d_map = {d: i for i, d in enumerate(cube["dates"])}
        c_map = {c: j for j, c in enumerate(cube["codes"])}
        col_pairs = [(j_src, c_map[c]) for j_src, c in enumerate(z_codes) if c in c_map]
        if not col_pairs:
            return None
        src_js = np.array([p[0] for p in col_pairs], dtype=np.int32)
        dst_js = np.array([p[1] for p in col_pairs], dtype=np.int32)
        for i_src, d8 in enumerate(z_dates):
            if i_src < unpacked.shape[0] and (i_dst := d_map.get(d8)) is not None:
                out[i_dst, dst_js] = unpacked[i_src, src_js]
        return out & cube["universe_mask"]
    return None


def _resolve_fpack_mask(ctx: Any, cube: Dict[str, Any], pack_id: str, depth: int = 0) -> Tuple[np.ndarray, str]:
    eff_d8 = str(cube["cutoff_d8"])
    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, eff_d8)
    pk = next((x for x in list_visible_fpacks(ctx, eff_d8, eff_ts14) if x["pack_id"] == pack_id), None)
    if pk is None:
        raise ValueError(f"未找到可用策略包 {pack_id}（或该包截止日超出当前时间水位）")

    # 1) Fast & lossless path: use exact packed `kept_bits` if stored in `signals.npz`
    if (stored_km := _load_kept_mask_from_signals_npz(Path(pk["_dir"]), cube)) is not None and np.any(stored_km):
        return stored_km, f"已存配方 · {pack_id}"

    # 2) Reconstruction path for continuous or legacy `.fpack` bundles
    fmap = _reg.get_factor_map()
    s_slice, s_norm, ml_only = str(pk.get("style_slice") or "all"), str(pk.get("style_norm") or "size_neutral"), bool(pk.get("mainline_only", False))
    if s_slice != "all" or ml_only:
        s_data = _styles.get_or_build_style_pools(ctx, cube)
        eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, s_data, mainline_only=ml_only, style_slice=s_slice, style_norm=s_norm)
    else:
        eff_univ = cube["universe_mask"].copy()

    raw_bs = pk.get("_raw_base_strategy") or pk.get("base_strategy")
    if depth < 2 and isinstance(raw_bs, dict) and raw_bs.get("strategy_id"):
        sub = resolve_user_strategy(ctx, cube, str(raw_bs["strategy_id"]), pinned_signals=raw_bs.get("pinned_signals"), _depth=depth + 1)
        if sub["mode"] == "HISTORICAL_STREAM":
            weights = {str(k): float(v) for k, v in (pk.get("weights") or {}).items() if k in cube["factor_idx"] and k in fmap}
            f_neut_map = pk.get("factor_neutralize") or {}
            neut = str(pk.get("neutralize_mode") or "ind_and_size")
            clean_f = {
                fid: _store.get_clean_factor_matrix(cube, fid, str(f_neut_map.get(fid) or (fmap[fid].default_neutralize if neut == "default" else neut)))
                for fid in weights
            }
            mkt_m = _gates.build_combined_gate_mask(_gates.get_or_build_market_tape(ctx, cube), pk["selected_gates"]) if pk.get("selected_gates") else None
            roles_all = {fid: (pk.get("factor_roles") or {}).get(fid, "score") for fid in clean_f}
            keep_c = _rm.build_factor_keep_mask(clean_f, eff_univ, roles_all, mkt_gate_mask=mkt_m, tightness=str(pk.get("tightness") or "standard"))
            return (sub["signal_mask"] & eff_univ & keep_c), f"已存配方 · {pack_id}"

    _arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
    weights = {str(k): float(v) for k, v in (pk.get("weights") or {}).items() if k in cube["factor_idx"] and k in fmap}
    if not weights:
        raise ValueError(f"策略包 {pack_id} 内的因子在当前数据窗口均未挂载就绪")
    f_neut_map = pk.get("factor_neutralize") or {}
    neut = str(pk.get("neutralize_mode") or "ind_and_size")
    clean_f = {
        fid: _store.get_clean_factor_matrix(cube, fid, str(f_neut_map.get(fid) or (fmap[fid].default_neutralize if neut == "default" else neut)))
        for fid in weights
    }
    csig, _ = _arena.apply_factor_roles(clean_f, cube["universe_mask"], pk.get("factor_roles") or {}, custom_weights=weights, horizon_days=int(pk.get("horizon_days") or 5))
    en_regs = set(pk.get("enabled_regimes") or _reg.EMOTION_V2_REGIMES)
    day_ok = np.array([r in en_regs for r in cube["regimes"]], dtype=bool)
    if pk.get("selected_gates"):
        tape = _gates.get_or_build_market_tape(ctx, cube)
        day_ok &= _gates.build_combined_gate_mask(tape, pk["selected_gates"])

    t_len, n_codes = eff_univ.shape
    out_mask = np.zeros_like(eff_univ, dtype=bool)
    for ti in range(t_len):
        if not day_ok[ti]:
            continue
        v = eff_univ[ti] & np.isfinite(csig[ti]) & (csig[ti] > -6.0)
        cnt = int(np.sum(v))
        if cnt >= 1:
            k_top = cnt if (depth > 0 or cnt <= 4) else min(cnt, max(3 if n_codes < 100 else 5, min(25, max(1, cnt // 10))))
            iv = np.flatnonzero(v)
            out_mask[ti, iv[np.argpartition(csig[ti, iv], -k_top)[-k_top:]]] = True
    return out_mask, f"已存配方 · {pack_id}"


def _mask_from_pinned_signals(pinned: Sequence[Any], codes: Sequence[str], dates_d8: Sequence[str], eff_d8: str) -> Tuple[np.ndarray, Set[str], List[str]]:
    c_to_j, d_to_i = {c: j for j, c in enumerate(codes)}, {d: i for i, d in enumerate(dates_d8)}
    mask, m_dates, m_codes = np.zeros((len(dates_d8), len(codes)), dtype=bool), set(), []
    for raw in (pinned or ()):
        if len(parts := str(raw or "").strip().upper().split(":", 1)) == 2:
            sd8, fc = _snap_to_trading_day(parts[0], dates_d8, eff_d8), normalize_ashare_code(parts[1])
            if sd8 in d_to_i and fc in c_to_j:
                mask[d_to_i[sd8], c_to_j[fc]] = True
                m_dates.add(sd8)
                if fc not in m_codes:
                    m_codes.append(fc)
    return mask, m_dates, m_codes


def resolve_user_strategy(
    ctx: Any,
    cube: Dict[str, Any],
    strategy_id: str,
    custom_text: str = "",
    *,
    pinned_signals: Optional[Sequence[Any]] = None,
    _depth: int = 0,
) -> Dict[str, Any]:
    sid = str(strategy_id or "").strip()
    if not sid or sid == "universe_default":
        raise ValueError("请先在左货架「选股起点（底盘战法）」选择一项战法（全市场自由合成请点右侧合成方案按钮）")
    if sid.startswith(("wl:", "slot:")):
        if not pinned_signals:
            raise ValueError("自选分组与单日静态槽位已从底盘战法移除；请选用 7 大因果选股战法，或点击「导入历史信号」粘贴多日记录")

    eff_d8, codes, dates_d8 = str(cube["cutoff_d8"]), list(cube["codes"]), list(cube["dates"])
    if pinned_signals and (sid == "ext:custom_paste" or sid.startswith(("wl:", "slot:"))):
        mask, m_dates, m_codes = _mask_from_pinned_signals(pinned_signals, codes, dates_d8, eff_d8)
        trig_d = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        mode = "HISTORICAL_STREAM" if (len(m_dates) >= 5 and trig_d >= 5) else "SNAPSHOT_REACTION"
        return {
            "strategy_id": sid,
            "label": f"存档底盘信号（{len(m_dates)}个交易日）",
            "source_kind": "external_paste",
            "mode": mode,
            "signal_mask": mask,
            "trigger_days": len(m_dates),
            "snapshot_codes": m_codes,
        }

    if sid in {p["id"] for p in BUILTIN_SELECTION_PLAYBOOKS}:
        pb = next(p for p in BUILTIN_SELECTION_PLAYBOOKS if p["id"] == sid)
        pmasks = _playbooks.get_or_build_playbook_masks(ctx, cube)
        mask = pmasks[sid]
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        snap_codes = [codes[j] for j in np.flatnonzero(mask[-1])]
        return {
            "strategy_id": sid,
            "label": pb["label"],
            "source_kind": "panel_selection",
            "mode": "HISTORICAL_STREAM" if trig_days >= 5 else "SNAPSHOT_REACTION",
            "signal_mask": mask,
            "trigger_days": trig_days,
            "snapshot_codes": snap_codes,
            "default_horizon": int(pb["default_horizon"]),
        }

    if sid.startswith("fpack:"):
        pack_id = sid.split(":", 1)[1].strip()
        mask, lbl = _resolve_fpack_mask(ctx, cube, pack_id, depth=_depth)
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        return {
            "strategy_id": sid,
            "label": lbl,
            "source_kind": "saved_fpack",
            "mode": "HISTORICAL_STREAM" if trig_days >= 5 else "SNAPSHOT_REACTION",
            "signal_mask": mask,
            "trigger_days": trig_days,
            "snapshot_codes": [codes[j] for j in np.flatnonzero(mask[-1])],
        }

    if sid == "ext:custom_paste":
        names_map, name_to_code = load_stock_names_map(ctx)
        mask, matched_dates, matched_codes = parse_external_selection_text(
            custom_text, codes, dates_d8, eff_d8, names_map, name_to_code
        )
        if not matched_codes:
            raise ValueError("未在粘贴内容中识别到有效 A 股代码或名称，请输入「YYYY-MM-DD 002371.SZ / 北方华创」或今日名单")
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        mode = "HISTORICAL_STREAM" if (len(matched_dates) >= 5 and trig_days >= 5) else "SNAPSHOT_REACTION"
        lbl = f"导入历史信号（{len(matched_dates)}个交易日）" if mode == "HISTORICAL_STREAM" else f"导入单期名单（{len(matched_codes)}只）"
        return {
            "strategy_id": sid,
            "label": lbl,
            "source_kind": "external_paste",
            "mode": mode,
            "signal_mask": mask,
            "trigger_days": len(matched_dates),
            "snapshot_codes": matched_codes,
        }

    raise ValueError(f"未知底盘选股战法 ID: {sid}")

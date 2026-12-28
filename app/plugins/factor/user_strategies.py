# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.8 — Multi-Source User Selection Strategy Reader (`GET /user_strategies`)."""
from __future__ import annotations

import bisect
import contextlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import numpy as np

from app.core import paths
from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling
from app.shared.watchlist_groups import group_category, is_mmdd_group, is_mmdd_name, item_groups

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")

_CODE_TOKEN_RE = re.compile(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(SZ|SH))?(?!\d)", re.IGNORECASE)
_DATE_TOKEN_RE = re.compile(r"(20\d{2}[-/.]?\d{2}[-/.]?\d{2})")
_FLEX_MMDD_RE = re.compile(r"^(0[1-9]|1[0-2])-?(0[1-9]|[12]\d|3[01])$")

BUILTIN_SELECTION_PLAYBOOKS: Tuple[Dict[str, str], ...] = (
    {"id": "sel:b1", "label": "B1 缩量低吸", "desc": "双线多头+缩量回踩支撑且J值低位转强"},
    {"id": "sel:b2", "label": "B2 放量突破", "desc": "多头趋势+放量实体阳线突破起跳"},
    {"id": "sel:b3", "label": "B3 强势中继", "desc": "B2放量突破次日缩量企稳不破阳线实体的右侧中继"},
    {"id": "sel:brick", "label": "砖形图转强", "desc": "均线多头下绿砖缩量转红砖反包确立"},
    {"id": "sel:needle", "label": "单针急洗", "desc": "长周期强势+短周期RSV急杀洗盘承接"},
    {"id": "sel:p35_def", "label": "P35 紫砖/单针/关键K防守", "desc": "倍量重炮柱缩量回踩紫砖/单针与关键K下影缩量防守"},
    {"id": "sel:pc_sa", "label": "完美图 S/A 共振", "desc": "纯量价形态高分匹配与多战法因果共振"},
)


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
            base_st = rules.get("base_strategy") or (mf.get("universe") or {}).get("base_strategy") or metrics.get("base_strategy")
            out.append({
                "pack_id": mf.get("pack_id", pdir.stem), "engine_tier": mf.get("engine_tier", "local_fast"),
                "cutoff_date": cut_iso, "horizon_days": mf.get("target", {}).get("horizon_days", 5),
                "status_gate": mf.get("validation", {}).get("status_gate", "FAIL"),
                "dsr": mf.get("validation", {}).get("dsr", 0.0), "n_trials": mf.get("validation", {}).get("n_trials", 1),
                "enabled_regimes": mf.get("regime_gate", {}).get("enabled_states", []),
                "selected_gates": rules.get("selected_gates") or mf.get("regime_gate", {}).get("market_gates") or metrics.get("selected_gates") or [],
                "factor_roles": rules.get("factor_roles") or metrics.get("factor_roles") or {},
                "style_slice": rules.get("style_slice") or mf.get("universe", {}).get("style_slice") or metrics.get("style_slice") or "all",
                "style_norm": rules.get("style_norm") or mf.get("universe", {}).get("style_norm") or metrics.get("style_norm") or "size_neutral",
                "mainline_only": bool(rules.get("mainline_only") or mf.get("universe", {}).get("mainline_only") or False),
                "base_strategy": base_st if isinstance(base_st, dict) else None,
                "weights": rules.get("weights", {}), "neutralize_mode": rules.get("neutralize_mode", "ind_and_size"),
                "metrics": metrics, "pet_card_md": pet_md,
                "has_zip": (pdir.parent / f"{pdir.stem}.fpack.zip").is_file(),
                "_dir": str(pdir),
            })
    return out


def _align_mmdd_to_d8(mmdd: str, added_at: str, eff_d8: str) -> str:
    add_d8 = norm_d8(str(added_at or "")[:10])
    yr = add_d8[:4] if (len(add_d8) == 8 and add_d8[:4].isdigit()) else (eff_d8[:4] if len(eff_d8) == 8 else "2026")
    cand = f"{yr}{mmdd}"
    if eff_d8 and cand > eff_d8 and len(yr) == 4:
        prev_cand = f"{int(yr) - 1:04d}{mmdd}"
        if prev_cand <= eff_d8:
            cand = prev_cand
    return cand


def _snap_to_trading_day(raw_d8: str, cal_dates: Sequence[str], eff_d8: str) -> str:
    d8 = norm_d8(raw_d8)
    if not d8 or (eff_d8 and d8 > eff_d8) or not cal_dates:
        return ""
    idx = bisect.bisect_right(cal_dates, d8) - 1
    return cal_dates[idx] if idx >= 0 else ""


def _read_watchlist_groups(ctx: Any, eff_d8: str) -> Tuple[List[Dict[str, Any]], Dict[str, List[Tuple[str, str, str]]]]:
    """Parse `watchlist.json` (`v0.5.0`) into group descriptors and `(raw_d8, full_code, name)` tuples."""
    wl: Dict[str, Any] = {}
    with contextlib.suppress(Exception):
        if isinstance(doc := ctx.panel_json("watchlist"), dict):
            wl = doc
    raw_groups = [g for g in (wl.get("groups") or []) if isinstance(g, dict) and str(g.get("kind") or "stock") == "stock"]
    gmap = {str(g.get("id") or ""): g for g in raw_groups if g.get("id")}
    gmap.setdefault("stock_holdings", {"id": "stock_holdings", "name": "持仓", "kind": "stock"})
    gmap.setdefault("stock_default", {"id": "stock_default", "name": "自选", "kind": "stock"})

    members: Dict[str, List[Tuple[str, str, str]]] = {}
    mmdd_archive: List[Tuple[str, str, str]] = []
    for it in (wl.get("items") or []):
        if not isinstance(it, dict) or str(it.get("kind") or "stock") != "stock":
            continue
        fc = normalize_ashare_code(it.get("code"))
        if not fc:
            continue
        added = str(it.get("added_at") or "").strip()
        add_d8 = norm_d8(added[:10])
        if eff_d8 and add_d8 and add_d8 > eff_d8:
            continue
        nm = str(it.get("name") or "").strip()
        for gid in item_groups(it):
            grp = gmap.get(gid) or {"id": gid, "name": gid, "kind": "stock"}
            g_nm = str(grp.get("name") or "").strip()
            flex_m = _FLEX_MMDD_RE.fullmatch(g_nm)
            if is_mmdd_group(grp, gid) or flex_m:
                mmdd = (flex_m.group(1) + flex_m.group(2)) if flex_m else (g_nm if is_mmdd_name(g_nm) else gid[4:])
                sig_d8 = _align_mmdd_to_d8(mmdd, added, eff_d8)
                if eff_d8 and sig_d8 > eff_d8:
                    continue
                rec = (sig_d8, fc, nm)
                members.setdefault(gid, []).append(rec)
                mmdd_archive.append(rec)
            else:
                members.setdefault(gid, []).append(("", fc, nm))

    # Also merge historical archives from `selection_pool.json` if present
    with contextlib.suppress(Exception):
        if isinstance(sp_doc := ctx.panel_json("selection_pool"), dict):
            hist_map = sp_doc.get("history") if isinstance(sp_doc.get("history"), dict) else (sp_doc.get("by_date") if isinstance(sp_doc.get("by_date"), dict) else {})
            for h_date, h_items in hist_map.items():
                hd8 = norm_d8(h_date)
                if hd8 and (not eff_d8 or hd8 <= eff_d8) and isinstance(h_items, list):
                    for x in h_items:
                        if isinstance(x, dict) and (xfc := normalize_ashare_code(x.get("code"))):
                            mmdd_archive.append((hd8, xfc, str(x.get("name") or "")))

    if mmdd_archive:
        members["__mmdd_all__"] = mmdd_archive

    metas: List[Dict[str, Any]] = []
    if mmdd_archive:
        uniq_d = len({r[0] for r in mmdd_archive if r[0]})
        uniq_c = len({r[1] for r in mmdd_archive})
        metas.append({
            "strategy_id": "wl:mmdd_archive",
            "label": f"自选 · 每日选股归档合集（{uniq_d}期 / {uniq_c}只）",
            "source_kind": "watchlist_group",
            "expected_mode": "HISTORICAL_STREAM" if uniq_d >= 5 else "SNAPSHOT_REACTION",
            "stock_count": uniq_c,
            "date_count": uniq_d,
            "desc": "自动对齐 watchlist MM-DD 每日选股归档与入池时间戳",
        })
    ordered_gids = [str(g.get("id")) for g in raw_groups if g.get("id")]
    for extra_gid in ("stock_holdings", "stock_default"):
        if extra_gid not in ordered_gids and extra_gid in members:
            ordered_gids.append(extra_gid)
    for gid in ordered_gids:
        recs = members.get(gid) or []
        if not recs:
            continue
        grp = gmap.get(gid) or {"id": gid, "name": gid, "kind": "stock"}
        cat = group_category(gid, gmap, "stock")
        g_name = str(grp.get("name") or gid).strip()
        is_mmdd_cat = (cat == "mmdd") or bool(_FLEX_MMDD_RE.fullmatch(g_name))
        uniq_c = len({r[1] for r in recs})
        prefix = "每日选股" if is_mmdd_cat else "自选分组"
        metas.append({"strategy_id": f"wl:grp:{gid}", "label": f"{prefix} · {g_name}（{uniq_c}只）", "source_kind": "watchlist_group", "expected_mode": "SNAPSHOT_REACTION", "stock_count": uniq_c, "date_count": 1 if is_mmdd_cat else 0, "desc": "单期/静态自选股池（严守零后视镜铁律走横截面碰撞透视）"})
    return metas, members


def _list_selection_slot_files(eff_d8: str) -> List[Tuple[str, str, str, Path]]:
    out: List[Tuple[str, str, str, Path]] = []
    sel_dir = paths.plugin_out_dir("selection")
    if not sel_dir.is_dir(): return out
    for fp in sorted(sel_dir.glob("slot_*.json")):
        with contextlib.suppress(Exception):
            if isinstance(doc := json.loads(fp.read_text(encoding="utf-8")), dict):
                meta = doc.get("meta") or {}
                sd8 = norm_d8(meta.get("signal_date") or doc.get("date") or "")
                if not (eff_d8 and sd8 and sd8 > eff_d8):
                    slot_id = str(meta.get("slot_id") or fp.stem.replace("slot_", "")).strip()
                    out.append((slot_id, str(meta.get("slot_name") or slot_id).strip(), sd8, fp))
    return out


def list_user_strategies(ctx: Any, *, asof: str = "") -> Dict[str, Any]:
    """Read-only enumeration of all 4 user strategy sources (`GET /api/p/factor/user_strategies`)."""
    eff_d8, eff_ts14, in_rep = _store.resolve_effective_clock(ctx, asof)
    fmap = _reg.get_factor_map()
    strategies: List[Dict[str, Any]] = [{"strategy_id": "universe_default", "label": "全市场自由选股 (默认)", "source_kind": "default", "expected_mode": "COOK_3_DISHES", "desc": "不挂载外部底盘策略，直接在 PIT 市值≥40亿合格池内合成 3 套因子方案"}]
    for pb in BUILTIN_SELECTION_PLAYBOOKS:
        strategies.append({"strategy_id": pb["id"], "label": f"面板选股 · {pb['label']}", "source_kind": "panel_selection", "expected_mode": "HISTORICAL_STREAM", "desc": pb["desc"]})
    for slot_id, slot_nm, sd8, fp in _list_selection_slot_files(eff_d8):
        with contextlib.suppress(Exception):
            doc = json.loads(fp.read_text(encoding="utf-8"))
            codes = {normalize_ashare_code(r.get("code")) for g in (doc.get("groups") or []) for r in (g.get("rows") or []) if isinstance(r, dict)} - {""}
            if codes:
                strategies.append({"strategy_id": f"slot:{slot_id}", "label": f"选股槽位 · {slot_nm}（{len(codes)}只）", "source_kind": "panel_selection", "expected_mode": "SNAPSHOT_REACTION", "stock_count": len(codes), "desc": f"读取 selection/slot_{slot_id}.json 快照（日期 {_store.d8_to_iso(sd8) or '最新'}）"})
    for pk in list_visible_fpacks(ctx, eff_d8, eff_ts14):
        w_names = [fmap[k].cn_name if k in fmap else k for k in list((pk.get("weights") or {}).keys())[:3]]
        strategies.append({"strategy_id": f"fpack:{pk['pack_id']}", "label": f"已存策略包 · {pk['pack_id']}（{'+'.join(w_names) or '自定义'}）", "source_kind": "saved_fpack", "expected_mode": "HISTORICAL_STREAM", "desc": f"截止 {pk['cutoff_date']} · 拿{pk['horizon_days']}天 · 可在此基础上叠新因子二次提纯"})
    wl_metas, _ = _read_watchlist_groups(ctx, eff_d8)
    strategies.extend(wl_metas)
    strategies.append({"strategy_id": "ext:custom_paste", "label": "外部选股单粘贴/导入（日期 + 代码/名称）", "source_kind": "external_paste", "expected_mode": "AUTO_DETECT", "desc": "粘贴 ≥5 个历史交易日选股单走 PIT 历史提纯回测；单日/无日期股池自动走零后视镜截面碰撞"})
    return {"ok": True, "asof": _store.d8_to_iso(eff_d8), "asof_d8": eff_d8, "is_replay": in_rep, "default_id": "universe_default", "strategies": strategies}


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
    sorted_names = sorted((nm for nm in name_to_code if len(nm) >= 2), key=len, reverse=True)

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
        for fc in found_fc:
            if fc not in matched_codes:
                matched_codes.append(fc)
            j = c_to_j.get(fc)
            if j is not None and snapped_d8 and snapped_d8 in d_to_i:
                mask[d_to_i[snapped_d8], j] = True
                matched_dates.add(snapped_d8)
    _ = names_map
    return mask, matched_dates, matched_codes


def _build_selection_playbook_mask(ctx: Any, cube: Dict[str, Any], sid: str) -> np.ndarray:
    peers = _arena.get_or_build_peer_signals(ctx, cube)
    um = cube["universe_mask"]
    if sid == "sel:b1":
        return peers["peer_b1"] & um
    if sid == "sel:b2":
        return peers["peer_b2"] & um
    if sid == "sel:brick":
        return peers["peer_brick"] & um
    if sid == "sel:needle":
        return peers["peer_needle"] & um

    rc, tr = cube["raw_close"], cube["turn_20d"]
    t_len, n_len = rc.shape
    prev_rc = np.vstack([rc[:1], rc[:-1]])
    ret1 = np.where(prev_rc > 0, rc / np.maximum(prev_rc, 1e-6) - 1.0, 0.0)

    if sid == "sel:b3":
        b2_prev = np.vstack([np.zeros((1, n_len), dtype=bool), peers["peer_b2"][:-1]])
        m_b3 = b2_prev & um & (ret1 >= -0.022) & (ret1 <= 0.038)
        with contextlib.suppress(Exception):
            conn = ctx.db_read("track_pool.db")
            try:
                tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
                if "signal" in tbls:
                    d_map, c_map = {d: i for i, d in enumerate(cube["dates"])}, {c: j for j, c in enumerate(cube["codes"])}
                    for sc, sd, st in conn.execute("SELECT ts_code, trade_date, signal_type FROM signal WHERE trade_date >= ? AND trade_date <= ?", (cube["dates"][0], cube["cutoff_d8"])):
                        if "B3" in str(st or "").upper():
                            ti, ji = d_map.get(norm_d8(sd)), c_map.get(str(sc or "").upper())
                            if ti is not None and ji is not None and um[ti, ji]:
                                m_b3[ti, ji] = True
            finally:
                conn.close()
        return m_b3

    if sid == "sel:p35_def":
        pillar = ret1 >= 0.042
        recent_pillar = np.zeros_like(um, dtype=bool)
        for t in range(2, t_len):
            recent_pillar[t] = np.any(pillar[max(0, t - 18) : t - 1], axis=0)
        return (peers["peer_defense"] | ((peers["peer_brick"] | peers["peer_needle"]) & recent_pillar)) & um

    # sel:pc_sa — Causal multi-playbook S/A volume-price resonance + PIT perfect_chart snapshots
    base_res = (
        (peers["peer_b1"] & peers["peer_brick"])
        | (peers["peer_b2"] & peers["peer_brick"])
        | (peers["peer_b1"] & peers["peer_needle"])
    ) & um
    if "dl_quadrant_score" in cube["factor_idx"] and "pv_corr_10d" in cube["factor_idx"]:
        q_mat = cube["tensor"][:, :, cube["factor_idx"]["dl_quadrant_score"]]
        p_mat = cube["tensor"][:, :, cube["factor_idx"]["pv_corr_10d"]]
        any_core = (peers["peer_b1"] | peers["peer_b2"] | peers["peer_brick"] | peers["peer_needle"]) & um
        for t in range(t_len):
            v = um[t] & np.isfinite(q_mat[t]) & np.isfinite(p_mat[t])
            if int(np.sum(v)) >= 15:
                sc = q_mat[t] + 0.8 * p_mat[t]
                thr = float(np.percentile(sc[v], 78.0))
                base_res[t] |= any_core[t] & v & (sc >= thr)
    pc_dir = paths.plugin_out_dir("perfect_chart")
    if pc_dir.is_dir():
        d_map = {d: i for i, d in enumerate(cube["dates"])}
        c6_map = {c[:6]: j for j, c in enumerate(cube["codes"])}
        for fp in sorted(pc_dir.glob("*.json")):
            with contextlib.suppress(Exception):
                doc = json.loads(fp.read_text(encoding="utf-8"))
                ad8 = norm_d8((doc.get("meta") or {}).get("asof") or doc.get("asof") or "")
                if ad8 and ad8 <= cube["cutoff_d8"] and (ti := d_map.get(ad8)) is not None:
                    for row in (doc.get("rows") or ()):
                        if isinstance(row, dict) and float(row.get("best_score") or 0.0) >= 75.0:
                            c6 = str(row.get("code6") or str(row.get("ts_code") or "")[:6]).zfill(6)
                            if (ji := c6_map.get(c6)) is not None and um[ti, ji]:
                                base_res[ti, ji] = True
    _ = tr
    return base_res


def _resolve_fpack_mask(ctx: Any, cube: Dict[str, Any], pack_id: str, depth: int = 0) -> Tuple[np.ndarray, str]:
    eff_d8 = str(cube["cutoff_d8"])
    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, eff_d8)
    pk = next((x for x in list_visible_fpacks(ctx, eff_d8, eff_ts14) if x["pack_id"] == pack_id), None)
    if pk is None:
        raise ValueError(f"未找到可用策略包 {pack_id}（或该包截止日超出当前 PIT 水位）")
    fmap = _reg.get_factor_map()
    s_slice, s_norm, ml_only = str(pk.get("style_slice") or "all"), str(pk.get("style_norm") or "size_neutral"), bool(pk.get("mainline_only", False))
    if s_slice != "all" or ml_only:
        s_data = _styles.get_or_build_style_pools(ctx, cube)
        eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, s_data, mainline_only=ml_only, style_slice=s_slice, style_norm=s_norm)
    else:
        eff_univ = cube["universe_mask"].copy()
    if depth < 2 and isinstance(bs := pk.get("base_strategy"), dict) and bs.get("strategy_id"):
        sub = resolve_user_strategy(ctx, cube, str(bs["strategy_id"]), pinned_signals=bs.get("pinned_signals"), _depth=depth + 1)
        if sub["mode"] == "HISTORICAL_STREAM":
            eff_univ = eff_univ & sub["signal_mask"]

    weights = {str(k): float(v) for k, v in (pk.get("weights") or {}).items() if k in cube["factor_idx"] and k in fmap}
    if not weights:
        raise ValueError(f"策略包 {pack_id} 内的因子在当前数据窗口均未挂载就绪")
    neut = str(pk.get("neutralize_mode") or "ind_and_size")
    clean_f = {fid: _store.get_clean_factor_matrix(cube, fid, fmap[fid].default_neutralize if neut == "default" else neut) for fid in weights}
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
    return out_mask, f"已存策略包 · {pack_id}"


def _mask_from_pinned_signals(pinned: Sequence[Any], codes: Sequence[str], dates_d8: Sequence[str], eff_d8: str) -> Tuple[np.ndarray, Set[str], List[str]]:
    c_to_j, d_to_i = {c: j for j, c in enumerate(codes)}, {d: i for i, d in enumerate(dates_d8)}
    mask, m_dates, m_codes = np.zeros((len(dates_d8), len(codes)), dtype=bool), set(), []
    for raw in (pinned or ()):
        if len(parts := str(raw or "").strip().upper().split(":", 1)) == 2:
            sd8, fc = _snap_to_trading_day(parts[0], dates_d8, eff_d8), normalize_ashare_code(parts[1])
            if sd8 in d_to_i and fc in c_to_j:
                mask[d_to_i[sd8], c_to_j[fc]] = True; m_dates.add(sd8)
                if fc not in m_codes: m_codes.append(fc)
    return mask, m_dates, m_codes


def resolve_user_strategy(ctx: Any, cube: Dict[str, Any], strategy_id: str, custom_text: str = "", *, pinned_signals: Optional[Sequence[Any]] = None, _depth: int = 0) -> Dict[str, Any]:
    sid = str(strategy_id or "").strip()
    if not sid or sid == "universe_default":
        raise ValueError("请先在「🎯 底盘策略」下拉框选择一项您的选股策略（全市场默认态请点「开始合成 3 套方案」）")
    eff_d8, codes, dates_d8 = str(cube["cutoff_d8"]), list(cube["codes"]), list(cube["dates"])
    if pinned_signals and (sid == "ext:custom_paste" or sid.startswith("wl:")):
        mask, m_dates, m_codes = _mask_from_pinned_signals(pinned_signals, codes, dates_d8, eff_d8)
        trig_d = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        mode = "HISTORICAL_STREAM" if (len(m_dates) >= 5 and trig_d >= 5) else "SNAPSHOT_REACTION"
        return {"strategy_id": sid, "label": f"存档底盘信号（{len(m_dates)}个交易日）", "source_kind": "external_paste" if sid == "ext:custom_paste" else "watchlist_group", "mode": mode, "signal_mask": mask, "trigger_days": len(m_dates), "snapshot_codes": m_codes}
    names_map, name_to_code = load_stock_names_map(ctx)

    if sid in {p["id"] for p in BUILTIN_SELECTION_PLAYBOOKS}:
        pb = next(p for p in BUILTIN_SELECTION_PLAYBOOKS if p["id"] == sid)
        mask = _build_selection_playbook_mask(ctx, cube, sid)
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        snap_codes = [codes[j] for j in np.flatnonzero(mask[-1])]
        return {
            "strategy_id": sid, "label": f"面板选股 · {pb['label']}", "source_kind": "panel_selection",
            "mode": "HISTORICAL_STREAM" if trig_days >= 5 else "SNAPSHOT_REACTION",
            "signal_mask": mask, "trigger_days": trig_days, "snapshot_codes": snap_codes,
        }

    if sid.startswith("slot:"):
        target_slot = sid.split(":", 1)[1].strip()
        hit = next((x for x in _list_selection_slot_files(eff_d8) if x[0] == target_slot), None)
        if hit is None:
            raise ValueError(f"未找到选股槽位配置 slot_{target_slot}.json（或快照日期晚于当前回放日）")
        doc = json.loads(hit[3].read_text(encoding="utf-8"))
        snap_codes = list(dict.fromkeys(
            fc for g in (doc.get("groups") or []) for r in (g.get("rows") or [])
            if isinstance(r, dict) and (fc := normalize_ashare_code(r.get("code")))
        ))
        return {
            "strategy_id": sid, "label": f"选股槽位 · {hit[1]}", "source_kind": "panel_selection",
            "mode": "SNAPSHOT_REACTION", "signal_mask": np.zeros((len(dates_d8), len(codes)), dtype=bool),
            "trigger_days": 1, "snapshot_codes": snap_codes,
        }

    if sid.startswith("fpack:"):
        pack_id = sid.split(":", 1)[1].strip()
        mask, lbl = _resolve_fpack_mask(ctx, cube, pack_id, depth=_depth)
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        return {
            "strategy_id": sid, "label": lbl, "source_kind": "saved_fpack",
            "mode": "HISTORICAL_STREAM" if trig_days >= 5 else "SNAPSHOT_REACTION",
            "signal_mask": mask, "trigger_days": trig_days,
            "snapshot_codes": [codes[j] for j in np.flatnonzero(mask[-1])],
        }

    if sid.startswith("wl:"):
        wl_metas, members = _read_watchlist_groups(ctx, eff_d8)
        meta = next((m for m in wl_metas if m["strategy_id"] == sid), None)
        key = "__mmdd_all__" if sid == "wl:mmdd_archive" else sid.replace("wl:grp:", "", 1)
        recs = members.get(key) or []
        if not recs:
            raise ValueError("该自选/选股分组当前无有效 A 股标的（或均晚于当前回放时间水位）")
        lbl = meta["label"] if meta else f"自选分组 · {key}"
        c_to_j, d_to_i = {c: j for j, c in enumerate(codes)}, {d: i for i, d in enumerate(dates_d8)}
        mask = np.zeros((len(dates_d8), len(codes)), dtype=bool)
        matched_dates: Set[str] = set()
        snap_codes: List[str] = []
        for raw_d8, fc, _nm in recs:
            if fc not in snap_codes:
                snap_codes.append(fc)
            if raw_d8:
                sd8 = _snap_to_trading_day(raw_d8, dates_d8, eff_d8)
                if sd8 in d_to_i and fc in c_to_j:
                    mask[d_to_i[sd8], c_to_j[fc]] = True
                    matched_dates.add(sd8)
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        return {
            "strategy_id": sid, "label": lbl, "source_kind": "watchlist_group",
            "mode": "HISTORICAL_STREAM" if (len(matched_dates) >= 5 and trig_days >= 5) else "SNAPSHOT_REACTION",
            "signal_mask": mask, "trigger_days": len(matched_dates), "snapshot_codes": snap_codes,
        }

    if sid == "ext:custom_paste":
        mask, matched_dates, matched_codes = parse_external_selection_text(
            custom_text, codes, dates_d8, eff_d8, names_map, name_to_code
        )
        if not matched_codes:
            raise ValueError("未在粘贴内容中识别到有效 A 股代码或股票名称，请输入「YYYY-MM-DD 002371.SZ / 北方华创」或今日股池名单")
        trig_days = int(np.sum(np.any(mask & cube["universe_mask"], axis=1)))
        mode = "HISTORICAL_STREAM" if (len(matched_dates) >= 5 and trig_days >= 5) else "SNAPSHOT_REACTION"
        lbl = f"外部选股单（{len(matched_dates)}个交易日）" if mode == "HISTORICAL_STREAM" else f"外部静态股池（{len(matched_codes)}只）"
        return {
            "strategy_id": sid, "label": lbl, "source_kind": "external_paste",
            "mode": mode, "signal_mask": mask, "trigger_days": len(matched_dates), "snapshot_codes": matched_codes,
        }

    raise ValueError(f"未知底盘选股策略 ID: {sid}")

# -*- coding: utf-8 -*-
"""tools/selection_spatial.py · PIT Fail-Closed V1.7 4-Style Pool & Candidate Spatial Resonance Bridge."""
from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.shared.arena_qfq import norm_d8
from app.shared.spatial_resonance_pit import (
    classify_spatial_resonance,
    clean_spatial_tip,
    evaluate_top30_spatial_decision,
    summarize_spatial_micro_badge,
)
from app.shared.spatial_style_pit import compute_pit_style_pool_map_from_conn
from tools._common import read_json, ro_connect


def load_pit_style_pool_map(
    data_dir: Path,
    signal_date: str,
    raw_bars_by_ts: Dict[str, List[Dict[str, Any]]],
    float_map: Dict[str, float],
    names_map: Dict[str, str],
    *,
    style_norm: str = "size_neutral",
) -> Tuple[Dict[str, str], bool]:
    """Compute strictly causal `asof <= signal_date` (`ann_date + 1d`, Fail-Closed) V1.7 4-pool map."""
    sig_d8 = norm_d8(signal_date)
    track_db = Path(data_dir) / "track_pool.db"
    if not sig_d8 or not track_db.is_file() or not raw_bars_by_ts:
        return {}, False
    with contextlib.closing(ro_connect(track_db)) as con:
        return compute_pit_style_pool_map_from_conn(
            con, sig_d8, raw_bars_by_ts, float_map, names_map, style_norm=style_norm,
        )


def evaluate_candidate_spatial_for_top30(
    raw_bars_seq: Sequence[Dict[str, Any]],
    *,
    signal_date: str,
    code: str,
    eligible_strats: Sequence[str],
    style_pool: str = "",
    state3: str = "",
    breadth_l2: Optional[float] = None,
) -> Dict[str, Any]:
    """Fail-closed `asof <= signal_date` spatial resonance classification & Top30 bonus/veto verdict."""
    sig_d8 = norm_d8(signal_date)
    t_idx = len(raw_bars_seq) - 1
    if sig_d8:
        t_idx = -1
        for k in range(len(raw_bars_seq) - 1, -1, -1):
            bd8 = norm_d8(raw_bars_seq[k].get("trade_date") or raw_bars_seq[k].get("date") or raw_bars_seq[k].get("t"))
            if bd8 and bd8 <= sig_d8:
                t_idx = k
                break
    if t_idx < 0:
        return {
            "vetoed": False, "veto_code": "", "veto_badge": "", "veto_reason": "",
            "bonus": 0.0, "go_rules": [], "badges": [], "group": "G2", "style_pool": style_pool,
            "regime": "INSUFFICIENT", "chip_peak": None,
        }

    is_bull = (str(state3 or "").strip() == "多") or (breadth_l2 is not None and float(breadth_l2) >= 0.50)
    sp = classify_spatial_resonance(
        raw_bars_seq, t_idx, code=code, has_b2=("B2" in set(eligible_strats or ())), is_bull_amv=is_bull, chip_win=120,
    )
    dec = evaluate_top30_spatial_decision(
        sp, eligible_strats=eligible_strats, style_pool=style_pool, state3=state3, breadth_l2=breadth_l2,
    )
    return {
        **dec,
        "regime": sp["regime"],
        "pair_state": sp["pair_state"],
        "chip_peak": sp["chip_peak"],
        "lower_rail": sp["lower_rail"],
        "lower_outer": sp["lower_outer"],
        "g4_reason": sp["g4_reason"],
        "hit_chan_lower": sp["hit_chan_lower"],
        "hit_box_lower": sp["hit_box_lower"],
        "hit_ma_fast": sp["hit_ma_fast"],
        "hit_ma_slow": sp["hit_ma_slow"],
        "hit_chip": sp["hit_chip"],
        "hit_chip_pure": sp["hit_chip_pure"],
    }


_BADGE_TO_STRAT: Dict[str, str] = {"B1": "B1", "B2": "B2", "B3": "B3", "砖": "砖形图", "针": "单针"}
_STRAT_GROUPS = frozenset(("B1", "B2", "B3", "单针", "砖形图"))


def _merge_badges(orig: Any, extra: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for b in [*(orig if isinstance(orig, list) else ()), *(extra or ())]:
        if isinstance(b, dict) and (lbl := str(b.get("label") or "").strip()) and lbl not in seen:
            seen.add(lbl)
            out.append(dict(b))
    return out


def enrich_selection_snapshot_doc(
    doc: Dict[str, Any],
    *,
    data_dir: Path,
    panel_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Strictly causal (`asof <= signal_date`, QFQ) post-enrichment for `selection_latest.json`."""
    _ = panel_dir
    if not isinstance(doc, dict) or not isinstance(doc.get("groups"), list):
        return doc
    signal_date = str((doc.get("asof") or {}).get("signal_date") or doc.get("date") or "").strip()
    sig_d8 = norm_d8(signal_date)
    ddir = Path(data_dir).expanduser().resolve()
    track_db = ddir / "track_pool.db"
    if not sig_d8 or not track_db.is_file():
        return doc

    from tools import selection_top30 as _t30  # noqa: PLC0415

    names_raw = read_json(ddir / "stock_names.json")
    src_names = names_raw.get("names") if isinstance(names_raw, dict) and isinstance(names_raw.get("names"), dict) else names_raw
    names_map = {str(k).split(".")[0].zfill(6): str(v) for k, v in (src_names.items() if isinstance(src_names, dict) else ())}

    strats_by_ts: Dict[str, List[str]] = {}
    name_by_ts: Dict[str, str] = {}
    for g in doc["groups"]:
        if not isinstance(g, dict):
            continue
        gk = str(g.get("key") or "")
        for r in (g.get("rows") or ()):
            if not isinstance(r, dict) or not (ts := str(r.get("code") or "").strip().upper()):
                continue
            if r.get("name"):
                name_by_ts.setdefault(ts, str(r["name"]).strip())
            acc = strats_by_ts.setdefault(ts, [])
            if gk in _STRAT_GROUPS and gk not in acc:
                acc.append(gk)
            for zs in (*(r.get("zg_strats") or ()), *((r.get("zg") or {}).get("t1") or ())):
                if (z_s := str(zs or "").strip()) in _STRAT_GROUPS and z_s not in acc:
                    acc.append(z_s)
            for bd in (r.get("badges") or ()):
                if isinstance(bd, dict) and (mapped := _BADGE_TO_STRAT.get(str(bd.get("label") or "").strip())) and mapped not in acc:
                    acc.append(mapped)

    if not strats_by_ts:
        return doc

    with contextlib.closing(ro_connect(track_db)) as con:
        tbls = {str(r[0]) for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
        if "kline" not in tbls:
            return doc
        has_factor = "factor" in tbls
        float_map: Dict[str, float] = {}
        if "float_anchor" in tbls:
            fa_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(float_anchor)")}
            if (fa_key := ("ts_code" if "ts_code" in fa_cols else ("code" if "code" in fa_cols else None))) and "float_shares" in fa_cols:
                float_map = {str(c).split(".")[0].zfill(6): float(sh) for c, sh in con.execute(f"SELECT {fa_key}, float_shares FROM float_anchor") if sh is not None and float(sh) > 0}
        d_rows = [str(r[0]) for r in con.execute("SELECT DISTINCT trade_date FROM kline WHERE trade_date<=? ORDER BY trade_date DESC LIMIT 265", (sig_d8,))]
        if not d_rows:
            return doc
        d30, d265 = d_rows[min(29, len(d_rows) - 1)], d_rows[-1]
        uni_bars: Dict[str, List[Dict[str, Any]]] = {}
        for ts, td, o, h, l, c, v in con.execute(
            "SELECT ts_code, trade_date, open, high, low, close, vol FROM kline WHERE trade_date>=? AND trade_date<=? ORDER BY ts_code, trade_date",
            (d30, sig_d8),
        ):
            if c is not None and v is not None:
                cr = float(c)
                uni_bars.setdefault(str(ts).upper(), []).append({
                    "trade_date": str(td), "raw_open": float(o if o is not None else cr),
                    "raw_high": float(h if h is not None else cr), "raw_low": float(l if l is not None else cr),
                    "raw_close": cr, "vol": float(v),
                })

        k_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(kline)")}
        amt_expr = "k.amount" if ("amount" in k_cols and has_factor) else ("amount" if "amount" in k_cols else "0.0")
        hit_codes = sorted(strats_by_ts)
        hit_bars: Dict[str, List[Dict[str, Any]]] = {}
        for i0 in range(0, len(hit_codes), 400):
            sub_c = hit_codes[i0 : i0 + 400]
            ph = ",".join("?" for _ in sub_c)
            sql = (
                f"SELECT k.ts_code, k.trade_date, k.open, k.high, k.low, k.close, k.vol, {amt_expr}, f.qfq_scale, f.qfq_offset "
                f"FROM kline k LEFT JOIN factor f ON f.ts_code=k.ts_code AND f.trade_date=k.trade_date "
                f"WHERE k.ts_code IN ({ph}) AND k.trade_date>=? AND k.trade_date<=? ORDER BY k.ts_code, k.trade_date"
                if has_factor else
                f"SELECT ts_code, trade_date, open, high, low, close, vol, {amt_expr}, 1.0, 0.0 "
                f"FROM kline WHERE ts_code IN ({ph}) AND trade_date>=? AND trade_date<=? ORDER BY ts_code, trade_date"
            )
            for ts, td, o, h, l, c, v, amt, sc, off in con.execute(sql, (*sub_c, d265, sig_d8)):
                if c is not None and v is not None:
                    ts_u, cr = str(ts).upper(), float(c)
                    hit_bars.setdefault(ts_u, []).append({
                        "trade_date": str(td), "raw_open": float(o if o is not None else cr),
                        "raw_high": float(h if h is not None else cr), "raw_low": float(l if l is not None else cr),
                        "raw_close": cr, "vol": float(v), "amount": float(amt or 0.0),
                        "qfq_scale": 1.0 if sc is None else float(sc), "qfq_offset": 0.0 if off is None else float(off),
                        "float_shares": float_map.get(ts_u.split(".")[0].zfill(6), 0.0),
                    })

    style_pool_map, style_ready = load_pit_style_pool_map(ddir, signal_date, uni_bars, float_map, names_map)
    amv_state = str((doc.get("amv_regime") or {}).get("state") or "")
    if not amv_state:
        for g0 in doc["groups"]:
            if isinstance(g0, dict) and g0.get("key") == "精选Top30" and isinstance(tm0 := g0.get("top30_meta"), dict):
                amv_state = str(tm0.get("amv_state3") or tm0.get("state") or "")
                break
    if not amv_state and panel_dir is not None:
        if isinstance(rdoc := read_json(Path(panel_dir) / "amv_regime_latest.json"), dict):
            rd8 = norm_d8(rdoc.get("date") or rdoc.get("asof"))
            if not rd8 or rd8 <= sig_d8:
                amv_state = str(rdoc.get("state") or "")
    state3 = _t30.normalize_amv_state3(amv_state)
    breadth_l2 = _t30.compute_l2_breadth_pit(ddir, signal_date)

    sp_by_ts: Dict[str, Dict[str, Any]] = {}
    for ts, strats in strats_by_ts.items():
        if not strats or ts.endswith(".BJ") or ts not in hit_bars:
            continue
        c6 = ts.split(".")[0].zfill(6)
        nm = name_by_ts.get(ts) or names_map.get(c6) or c6
        if "ST" in nm.replace(" ", "").upper() or "退" in nm:
            continue
        sp_by_ts[ts] = evaluate_candidate_spatial_for_top30(
            hit_bars[ts], signal_date=signal_date, code=ts, eligible_strats=strats,
            style_pool=style_pool_map.get(ts, ""), state3=state3, breadth_l2=breadth_l2,
        )

    vetoed_top30_map: Dict[str, Dict[str, Any]] = {}
    spatial_vetoed_watch: List[Dict[str, Any]] = []
    for g in doc["groups"]:
        if not isinstance(g, dict) or g.get("key") != "精选Top30":
            continue
        kept_t30: List[Dict[str, Any]] = []
        for r in (g.get("rows") or ()):
            if not isinstance(r, dict):
                continue
            ts = str(r.get("code") or "").strip().upper()
            c6 = ts.split(".")[0].zfill(6)
            nm = str(r.get("name") or name_by_ts.get(ts) or names_map.get(c6) or c6).strip()
            t30_strats = [str(s) for s in (r.get("zg_strats") or r.get("top30_strats") or strats_by_ts.get(ts) or ()) if s]
            sp_t30 = (
                evaluate_candidate_spatial_for_top30(
                    hit_bars[ts], signal_date=signal_date, code=ts, eligible_strats=t30_strats,
                    style_pool=style_pool_map.get(ts, ""), state3=state3, breadth_l2=breadth_l2,
                )
                if (t30_strats and ts in hit_bars and not ts.endswith(".BJ"))
                else sp_by_ts.get(ts)
            )
            if sp_t30 and sp_t30.get("vetoed"):
                vetoed_top30_map[ts] = sp_t30
                spatial_vetoed_watch.append({
                    "code": ts, "name": nm, "capsule": f"{nm} {ts}",
                    "veto_code": sp_t30["veto_code"], "veto_badge": sp_t30["veto_badge"],
                    "reason": sp_t30["veto_reason"], "strats": t30_strats, "style_pool": sp_t30["style_pool"],
                })
                continue
            if sp_t30 is not None:
                r["spatial_resonance"] = sp_t30
                if sp_t30.get("badges"):
                    r["badges"] = _merge_badges(r.get("badges"), sp_t30["badges"])
            kept_t30.append(r)
        for idx, r in enumerate(kept_t30, 1):
            r["zg_rank"] = idx
        g["rows"] = kept_t30
        g["count"] = len(kept_t30)
        meta0 = dict(g.get("top30_meta") or {})
        t1_cnt = sum(1 for r in kept_t30 if int(r.get("zg_tier") or 1) == 1)
        t2_cnt = sum(1 for r in kept_t30 if int(r.get("zg_tier") or 1) == 2)
        meta0.update({
            "tier1": t1_cnt, "tier2": t2_cnt, "cap": int(meta0.get("cap") or 30), "mcap_min": int(meta0.get("mcap_min") or 40),
            "weights": "4d_continuous_v2_spatial", "amv_state3": state3, "breadth_l2": breadth_l2,
            "style_pit_ready": bool(style_ready),
            "spatial_boosted_count": sum(1 for r in kept_t30 if float(((r.get("spatial_resonance") or {}).get("bonus")) or 0.0) > 0.0),
            "spatial_vetoed_count": len(spatial_vetoed_watch),
            "spatial_vetoed_watch": spatial_vetoed_watch[:12],
        })
        g["top30_meta"] = meta0

    for g in doc["groups"]:
        if not isinstance(g, dict) or g.get("key") == "精选Top30":
            continue
        for r in (g.get("rows") or ()):
            if not isinstance(r, dict):
                continue
            ts = str(r.get("code") or "").strip().upper()
            sp_dec = vetoed_top30_map.get(ts) or sp_by_ts.get(ts)
            if sp_dec is None:
                continue
            r["spatial_resonance"] = sp_dec
            if sp_dec.get("vetoed"):
                r["zg_tier"] = 2
                clean_rsn = clean_spatial_tip(sp_dec["veto_reason"])
                r["badges"] = _merge_badges(r.get("badges"), [{"label": sp_dec["veto_badge"], "cls": "w", "desc": clean_rsn}])
                if r.get("zg_buy_hint") and "【降级观察】" not in str(r["zg_buy_hint"]):
                    r["zg_buy_hint"] = f"【降级观察】{clean_rsn} ｜ {r['zg_buy_hint']}"
            elif sp_dec.get("badges"):
                r["badges"] = _merge_badges(r.get("badges"), sp_dec["badges"])

    if isinstance(doc.get("stats"), dict) and doc["groups"] and isinstance(doc["groups"][0], dict):
        doc["stats"]["scored"] = sum(1 for r in (doc["groups"][0].get("rows") or ()) if isinstance(r, dict) and r.get("score"))
    return doc


__all__ = [
    "load_pit_style_pool_map",
    "evaluate_candidate_spatial_for_top30",
    "enrich_selection_snapshot_doc",
    "summarize_spatial_micro_badge",
]

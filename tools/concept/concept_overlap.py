# -*- coding: utf-8 -*-
"""tools/concept/concept_overlap.py · 当日涨跌停/龙虎榜/ETF 辅助池加载与『一票多概念』重叠去重矩阵。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.concept.concept_metrics import code6_of, norm_date8, read_json_ro, ts_code_of
from tools.fin_assistant import fin_paths


def _extract_hithink_items(doc: Any) -> list[dict[str, Any]]:
    if not isinstance(doc, dict):
        return []
    d1 = doc.get("data")
    d2 = d1["data"] if (isinstance(d1, dict) and "data" in d1) else d1
    if isinstance(d2, dict):
        items = d2.get("item") or d2.get("items") or d2.get("stock_items") or []
        return [x for x in items if isinstance(x, dict)]
    if isinstance(d2, list):
        return [x for x in d2 if isinstance(x, dict)]
    return []


def load_event_aux_pools(ws_dir: Path, data_dir: Path, eff_date8: str) -> dict[str, Any]:
    """读取当日涨停/跌停/炸板/龙虎榜与 ETF 份额快照（缺失时安全降级为空字典）。"""
    ht_dir = fin_paths.xiaoshi_cache_dir(ws_dir)
    lu_by_c6: dict[str, dict[str, Any]] = {}
    ld_by_c6: dict[str, dict[str, Any]] = {}
    lb_by_c6: dict[str, dict[str, Any]] = {}
    dragon_by_c6: dict[str, dict[str, Any]] = {}

    for it in _extract_hithink_items(read_json_ro(ht_dir / f"hithink_{eff_date8}_limitup.json")):
        if c6 := code6_of(it.get("ticker") or it.get("thscode")):
            lu_by_c6[c6] = {
                "code6": c6,
                "name": str(it.get("name") or ""),
                "boards": int(it.get("continue_day_cnt") or 1),
                "reason": str(it.get("limit_up_reason") or ""),
                "is_st": bool(it.get("is_st")),
            }
    for it in _extract_hithink_items(read_json_ro(ht_dir / f"hithink_{eff_date8}_limitdown.json")):
        if c6 := code6_of(it.get("ticker") or it.get("thscode")):
            ld_by_c6[c6] = {"code6": c6, "name": str(it.get("name") or "")}
    for it in _extract_hithink_items(read_json_ro(ht_dir / f"hithink_{eff_date8}_limitbreak.json")):
        if c6 := code6_of(it.get("ticker") or it.get("thscode")):
            lb_by_c6[c6] = {"code6": c6, "name": str(it.get("name") or ""), "open_times": int(it.get("open_times") or 1)}
    for it in _extract_hithink_items(read_json_ro(ht_dir / f"hithink_{eff_date8}_dragon.json")):
        if c6 := code6_of(it.get("ticker") or it.get("thscode")):
            dragon_by_c6[c6] = {
                "code6": c6,
                "name": str(it.get("name") or ""),
                "net_yi": round(float(it.get("net_value") or 0.0) / 1e8, 2),
                "org_net_yi": round(float(it.get("org_net_value") or 0.0) / 1e8, 2),
                "hot_net_yi": round(float(it.get("hot_money_net_value") or 0.0) / 1e8, 2),
            }

    etf_by_sector: dict[str, list[dict[str, Any]]] = {}
    em_doc = read_json_ro(Path(data_dir) / "panel" / "etf_sector_map.json")
    es_doc = read_json_ro(Path(data_dir) / "panel" / "etf_snapshot_latest.json")
    snap_by_c6: dict[str, dict[str, Any]] = {}
    if isinstance(es_doc, dict) and norm_date8(es_doc.get("date")) == eff_date8:
        flds = es_doc.get("fields") if isinstance(es_doc.get("fields"), list) else []
        for row in es_doc.get("rows") or []:
            if isinstance(row, list) and flds and len(row) >= len(flds):
                rd = dict(zip(flds, row))
                if c6 := code6_of(rd.get("code")):
                    snap_by_c6[c6] = rd
            elif isinstance(row, dict) and (c6 := code6_of(row.get("code"))):
                snap_by_c6[c6] = row

    if isinstance(em_doc, dict):
        etfs_raw = em_doc.get("etfs")
        etf_iter = etfs_raw.values() if isinstance(etfs_raw, dict) else (etfs_raw if isinstance(etfs_raw, list) else ())
        for ent in etf_iter:
            if not isinstance(ent, dict):
                continue
            scode = str(ent.get("sector_code") or "").strip()
            ec6 = code6_of(ent.get("code") or ent.get("etf_code"))
            if not scode or not ec6:
                continue
            sp = snap_by_c6.get(ec6) or {}
            amt_yi = round(float(sp.get("amount") or 0.0) / 1e8, 2) if sp.get("amount") else (float(sp["amount_yi"]) if sp.get("amount_yi") else 0.0)
            etf_by_sector.setdefault(scode, []).append({
                "code6": ec6,
                "name": str(ent.get("name") or sp.get("name") or ec6),
                "pct": sp.get("pct") if sp.get("pct") is not None else sp.get("change_pct"),
                "amount_yi": amt_yi,
            })
        for scode in etf_by_sector:
            etf_by_sector[scode].sort(key=lambda x: float(x.get("amount_yi") or 0.0), reverse=True)

    return {
        "has_hithink_limit": bool(lu_by_c6 or ld_by_c6 or lb_by_c6),
        "limitup": lu_by_c6,
        "limitdown": ld_by_c6,
        "limitbreak": lb_by_c6,
        "dragon": dragon_by_c6,
        "etf_by_sector": etf_by_sector,
    }


def compute_active_overlap_matrix(
    active_concepts: Sequence[Mapping[str, Any]],
    stock_metrics: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """计算活跃池内部『一票多概念』重叠矩阵与去重汇总（修复算力链重复计数权重放大）。"""
    stock_to_concepts: dict[str, list[str]] = {}
    stock_names: dict[str, str] = {}
    concept_sets: dict[str, set[str]] = {}

    raw_slots = 0
    raw_amount = 0.0
    for c in active_concepts:
        slug = str(c.get("slug") or c.get("name") or "")
        cset: set[str] = set()
        for stk in c.get("pool") or []:
            ts = ts_code_of(stk.get("code") or stk.get("ts_code"))
            if not ts or ts in cset:
                continue
            cset.add(ts)
            raw_slots += 1
            raw_amount += float((stock_metrics.get(ts) or {}).get("amount") or 0.0)
            stock_names[ts] = str(stk.get("name") or ts)
            stock_to_concepts.setdefault(ts, []).append(slug)
        concept_sets[slug] = cset

    unique_ts = sorted(stock_to_concepts.keys())
    is_fresh = lambda m: ("error" not in m) and not (m.get("stale") or m.get("suspended"))
    dedup_amount = sum(float(m.get("amount") or 0.0) for ts in unique_ts if is_fresh(m := (stock_metrics.get(ts) or {})))
    dedup_broken = sum(1 for ts in unique_ts if is_fresh(m := (stock_metrics.get(ts) or {})) and m.get("broken"))
    dedup_valid = sum(1 for ts in unique_ts if is_fresh(stock_metrics.get(ts) or {}))
    dedup_stale = sum(1 for ts in unique_ts if not is_fresh(stock_metrics.get(ts) or {}))

    multi_stocks = [
        {
            "ts_code": ts,
            "code6": code6_of(ts),
            "name": stock_names.get(ts, ts),
            "concept_count": len(c_list),
            "concepts": c_list,
            "amount_yi": round(float((stock_metrics.get(ts) or {}).get("amount") or 0.0) / 1e8, 2),
        }
        for ts, c_list in stock_to_concepts.items()
        if len(c_list) >= 2
    ]
    multi_stocks.sort(key=lambda x: (-x["concept_count"], -x["amount_yi"], x["ts_code"]))

    slugs = sorted(concept_sets.keys())
    pairs: list[dict[str, Any]] = []
    for i, sa in enumerate(slugs):
        set_a = concept_sets[sa]
        if not set_a:
            continue
        for sb in slugs[i + 1 :]:
            set_b = concept_sets[sb]
            if not set_b:
                continue
            inter = sorted(set_a & set_b)
            if not inter:
                continue
            union_n = len(set_a | set_b)
            min_n = min(len(set_a), len(set_b))
            pairs.append({
                "concept_a": sa,
                "concept_b": sb,
                "shared_count": len(inter),
                "jaccard": round(len(inter) / union_n, 3) if union_n else 0.0,
                "overlap_ratio": round(len(inter) / min_n, 3) if min_n else 0.0,
                "shared_stocks": [f"{stock_names.get(t, t)}({code6_of(t)})" for t in inter],
            })
    pairs.sort(key=lambda x: (-x["overlap_ratio"], -x["shared_count"], x["concept_a"], x["concept_b"]))

    return {
        "raw_stock_slots": raw_slots,
        "unique_stock_count": len(unique_ts),
        "duplicate_slots": max(0, raw_slots - len(unique_ts)),
        "dedup_broken_count": dedup_broken,
        "dedup_valid_count": dedup_valid,
        "dedup_stale_count": dedup_stale,
        "raw_amount_yi": round(raw_amount / 1e8, 2),
        "dedup_amount_yi": round(dedup_amount / 1e8, 2),
        "inflation_ratio": round(raw_amount / dedup_amount, 3) if dedup_amount > 0 else 1.0,
        "multi_concept_stocks": multi_stocks,
        "concept_overlap_pairs": pairs,
    }

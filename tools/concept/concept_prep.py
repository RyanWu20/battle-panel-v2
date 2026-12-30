#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/concept/concept_prep.py · 概念追踪确定性只读预处理引擎（对标 fupan_prep.py）。

职责：
1. 跨源 asof 强校验（--date vs sector_temp_latest / all_a_latest / amv_mainline_v3_latest）。
2. 非交易日/周末重跑与同日双跑幂等保护（watchlist_state 与 lifecycle_state 不误加 1）。
3. 概念级 stale/停牌统计直接进主表，且从均值中剔除防污染。
4. A 股题材追踪五大核心量化指标：
   - 成交额占全市场比例及 250 日历史分位（拥挤度）；
   - 活跃概念每日涨停 / 跌停 / 炸板家数与最高连板梯队；
   - 扣大盘（880008 价格口径）β 超额收益与 60 日前高回撤 / MDD；
   - 活跃池内部「一票多概念」重叠去重矩阵；
   - 龙虎榜 / 机构净买 / ETF 关联摘要。
5. 进程文件锁、写前自动快照、.tmp + os.replace 原子写与 --rollback 一键回滚。
"""
from __future__ import annotations

import os

os.environ["TRACK_DATA_READONLY"] = "1"

import argparse  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Mapping, Sequence  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.plugins.concept import md_parse as _mp, source as _cs  # noqa: E402
from tools.concept.concept_config import (  # noqa: E402
    STAGE_ENUMS,
    STOCK_PURITY_ENUMS,
    STOCK_ROLE_ENUMS,
    load_concept_config,
    watch_slug_of,
)
from tools.concept.concept_io import (  # noqa: E402
    atomic_write_json_safe,
    atomic_write_text_safe,
    concept_process_lock,
    create_concept_snapshot,
    load_prediction_ledger,
    now_cst_iso,
    rollback_concept_snapshot,
    summarize_prediction_ledger,
)
from tools.concept.concept_metrics import (  # noqa: E402
    ConceptDateMismatchError,
    _calc_beta,
    code6_of,
    connect_sqlite_ro,
    dash_date,
    load_benchmark_880008,
    load_board_crowding_map,
    load_board_members_map,
    load_qfq_stock_metrics,
    norm_date8,
    read_json_ro,
    resolve_effective_trading_day,
    ts_code_of,
    validate_cross_source_asof,
)
from tools.concept.concept_overlap import compute_active_overlap_matrix, load_event_aux_pools  # noqa: E402
from tools.concept.concept_report import COMPACT_MD_MAX_BYTES, fmt_pct as _fmt_pct, render_prep_markdown  # noqa: E402

_POOL_SEC_RE = re.compile(r"^##\s*\d*\.?\s*核心标的池.*$", re.M)


def _load_stock_name_resolver(data_dir: Path, aliases: Mapping[str, str]) -> dict[str, str]:
    doc = read_json_ro(Path(data_dir) / "stock_names.json") or {}
    raw = doc.get("names") if isinstance(doc, dict) else {}
    n2c: dict[str, str] = {}
    if isinstance(raw, dict):
        for c6, nm in raw.items():
            c6s = str(c6 or "").strip()
            nms = re.sub(r"\s+", "", str(nm or "").strip())
            if len(c6s) == 6 and c6s.isdigit() and not c6s.startswith(("88", "99")) and nms:
                n2c.setdefault(nms, ts_code_of(c6s))
    for k, v in aliases.items():
        n2c.setdefault(re.sub(r"\s+", "", k), ts_code_of(v))
    return n2c


def _load_sector_name_map(data_dir: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if (con := connect_sqlite_ro(Path(data_dir) / "ths_board.db")) is not None:
        try:
            for tbl in ("concept", "board"):
                try:
                    for code, name in con.execute(f"SELECT code, name FROM {tbl}").fetchall():
                        if nm := str(name or "").strip():
                            out.setdefault(nm, str(code or "").strip())
                except Exception:  # noqa: BLE001
                    continue
        finally:
            con.close()
    if not out:
        st = read_json_ro(Path(data_dir) / "panel" / "sector_temp_latest.json") or {}
        for b in (st.get("boards") or st.get("rows") or []):
            if isinstance(b, dict) and b.get("name") and b.get("code"):
                out.setdefault(str(b["name"]).strip(), str(b["code"]).strip())
    return out


def parse_card_stock_pool(card_md: str, n2c: Mapping[str, str]) -> list[dict[str, str]]:
    """解析概况.md 的『核心标的池』表，提取 code/name/role/purity。"""
    m = _POOL_SEC_RE.search(card_md or "")
    if not m:
        return []
    rest = card_md[m.end():]
    m_next = re.search(r"^##\s+", rest, re.M)
    sec_text = rest[: m_next.start()] if m_next else rest

    out: list[dict[str, str]] = []
    seen: set[str] = set()
    cur_seg = ""
    hdr: list[str] | None = None
    for ln in sec_text.splitlines():
        s = ln.strip()
        if s.startswith("###"):
            cur_seg = s.lstrip("#").strip()
            hdr = None
            continue
        if not s.startswith("|"):
            if hdr is not None and not s:
                hdr = None
            continue
        cells = [re.sub(r"[*`]", "", c).strip() for c in s.strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        if hdr is None:
            hdr = cells
            continue
        row = {hdr[i]: (cells[i] if i < len(cells) else "") for i in range(len(hdr))}
        name = next((v for k, v in row.items() if any(w in k for w in ("标的", "名称", "股票", "公司"))), "") or (cells[0] if cells else "")
        code_raw = next((v for k, v in row.items() if "代码" in k or "code" in k.lower()), "")
        if not code_raw:
            for c in cells:
                if re.fullmatch(r"\d{6}(?:\.(?:SH|SZ|BJ))?", c, re.I):
                    code_raw = c
                    break
        ts = ts_code_of(code_raw) or n2c.get(re.sub(r"\s+", "", name), "")
        if not ts or ts in seen:
            continue
        seen.add(ts)
        role_raw = next((v for k, v in row.items() if "角色" in k or "定位" in k), "")
        purity_raw = next((v for k, v in row.items() if "含金量" in k or "纯度" in k or "属性" in k), "")
        note_raw = next((v for k, v in row.items() if "备注" in k or "说明" in k), "")
        role = role_raw or next((r for r in STOCK_ROLE_ENUMS if r in (cur_seg + " " + note_raw)), "")
        purity = purity_raw or next((p for p in STOCK_PURITY_ENUMS if p in (purity_raw + " " + note_raw)), "")
        out.append({"name": name or ts, "ts_code": ts, "code6": code6_of(ts), "role": role, "purity": purity})
    return out


def _update_watchlist_tracker(
    watch_rows: Sequence[Mapping[str, Any]],
    board_map: Mapping[str, Mapping[str, Any]],
    prev_doc: Mapping[str, Any],
    eff_date8: str,
    is_trading_day: bool,
    watch_aliases: Mapping[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    prev_items = prev_doc.get("items") if isinstance(prev_doc.get("items"), Mapping) else {}
    new_items: dict[str, dict[str, Any]] = {}
    summary_rows: list[dict[str, Any]] = []

    for w in watch_rows:
        raw_name = str(w.get("name") or "").strip()
        codes = [str(c).strip() for c in (w.get("codes") or []) if str(c or "").strip()]
        if not raw_name or not codes:
            continue  # 硬性剔除空 codes: [] 僵尸项
        slug = watch_slug_of(raw_name, watch_aliases)
        states: list[str] = []
        wds: list[float | None] = []
        for c in codes:
            b = board_map.get(c)
            states.append(str((b or {}).get("state") or "缺失"))
            wd_val = (b or {}).get("d5") if (b or {}).get("d5") is not None else (b or {}).get("weight_delta")
            wds.append(round(float(wd_val), 8) if wd_val is not None else None)
        all_bear = bool(codes) and all(st == "空" for st in states) and all((x is None or x <= 0) for x in wds)

        old = prev_items.get(slug) or prev_items.get(raw_name) or {}
        old_cnt = int(old.get("consec_bear") or 0)
        old_last = norm_date8(old.get("last_date"))
        # 非交易日/周末重跑或同日双跑：绝不递增 consec_bear
        if not is_trading_day or (old_last and old_last >= eff_date8):
            cnt = old_cnt if (old_last or not all_bear) else 1
            eff_last = old_last or eff_date8
        else:
            cnt = (old_cnt + 1) if all_bear else 0
            eff_last = eff_date8

        rec = {
            "slug": slug,
            "name": raw_name,
            "codes": codes,
            "states": states,
            "weight_deltas": wds,
            "all_bear": all_bear,
            "consec_bear": cnt,
            "last_date": eff_last,
        }
        new_items[slug] = rec
        summary_rows.append(rec)

    doc = {
        "schema_version": 2,
        "updated_asof": eff_date8,
        "sector_temp_date": dash_date(eff_date8),
        "is_trading_day_run": is_trading_day,
        "items": new_items,
    }
    return doc, summary_rows


def _update_lifecycle_tracker(
    active_rows: Sequence[Mapping[str, Any]],
    prev_doc: Mapping[str, Any],
    eff_date8: str,
    is_trading_day: bool,
) -> dict[str, dict[str, Any]]:
    prev_items = prev_doc.get("items") if isinstance(prev_doc.get("items"), Mapping) else {}
    out: dict[str, dict[str, Any]] = {}
    for a in active_rows:
        slug = str(a.get("slug") or a.get("name") or "").strip()
        if not slug:
            continue
        md_enum = str(a.get("stage_enum") or "")
        md_days = a.get("days_in_stage")
        old = prev_items.get(slug) or {}
        old_enum = str(old.get("stage_enum") or "")
        old_days = int(old.get("days_in_stage") or 0)
        old_last = norm_date8(old.get("last_date"))

        cur_enum = md_enum or old_enum or ("退潮" if a.get("heat") == "cool" else ("主升" if a.get("heat") == "hot" else "分歧"))
        if cur_enum not in STAGE_ENUMS:
            cur_enum = "分歧"

        prev_changed_at = str(old.get("stage_changed_at") or old_last or eff_date8)
        prev_stage_enum = str(old.get("prev_stage_enum") or "")
        if old_enum and cur_enum != old_enum:
            days = 1
            eff_last = eff_date8
            prev_stage_enum = old_enum
            prev_changed_at = eff_date8
        elif not is_trading_day or (old_last and old_last >= eff_date8):
            days = old_days or (int(md_days) if md_days is not None else 1)
            eff_last = old_last or eff_date8
        else:
            base_d = old_days or (int(md_days) if md_days is not None else 0)
            days = max(1, base_d + 1)
            eff_last = eff_date8

        out[slug] = {
            "slug": slug,
            "name": str(a.get("name") or slug),
            "stage_enum": cur_enum,
            "prev_stage_enum": prev_stage_enum,
            "stage_changed_at": prev_changed_at,
            "days_in_stage": days,
            "last_date": eff_last,
        }
    return out


def _aggregate_concept_metrics(
    concept_entry: Mapping[str, Any],
    pool: Sequence[Mapping[str, str]],
    zone: str,
    sector_code: str,
    board_map: Mapping[str, Mapping[str, Any]],
    board_members: Mapping[str, set[str]],
    stock_metrics: Mapping[str, Mapping[str, Any]],
    bench: Mapping[str, Any],
    aux: Mapping[str, Any],
    full_a_amount: float,
    lifecycle_rec: Mapping[str, Any] | None,
) -> dict[str, Any]:
    slug = str(concept_entry.get("slug") or concept_entry.get("name") or "")
    name = str(concept_entry.get("name") or slug)
    pool_ts = [stk["ts_code"] for stk in pool if stk.get("ts_code")]
    pool_c6 = {stk["code6"] for stk in pool if stk.get("code6")}
    m_list = [stock_metrics[ts] for ts in pool_ts if ts in stock_metrics]
    valid = [m for m in m_list if "error" not in m]
    stale_list = [m for m in valid if m.get("stale") or m.get("suspended")]
    fresh = [m for m in valid if not (m.get("stale") or m.get("suspended"))]

    def _mean(items: Sequence[Mapping[str, Any]], key: str) -> float | None:
        vals = [float(x[key]) for x in items if x.get(key) is not None]
        return round(sum(vals) / len(vals), 6) if vals else None

    broken_cnt = sum(1 for m in fresh if m.get("broken"))
    stale_cnt = len(stale_list) + sum(1 for m in m_list if "error" in m)
    pool_amt = sum(float(m.get("amount") or 0.0) for m in fresh)
    pool_share_pct = round(pool_amt / full_a_amount * 100.0, 3) if full_a_amount > 0 else None

    # 概念等权逐日收益序列 -> 相对 880008 的滚动 60d beta 与扣 beta 超额
    by_day_rets: dict[str, list[float]] = {}
    for m in fresh:
        for d8, r in (m.get("daily_returns") or {}).items():
            by_day_rets.setdefault(d8, []).append(float(r))
    concept_daily = {d8: (sum(vs) / len(vs)) for d8, vs in by_day_rets.items() if vs}
    beta = _calc_beta(concept_daily, bench.get("daily_returns") or {})

    r1 = _mean(fresh, "ret_1d")
    r5 = _mean(fresh, "ret_5d")
    r20 = _mean(fresh, "ret_20d")
    vs60 = _mean(fresh, "vs60")
    mdd60 = _mean(fresh, "mdd_60d")
    dd_high = _mean(fresh, "dd_from_high_60d")

    bm_r5 = bench.get("ret_5d")
    bm_r20 = bench.get("ret_20d")
    ex5_raw = round(r5 - float(bm_r5), 6) if (r5 is not None and bm_r5 is not None) else None
    ex5_beta = round(r5 - beta * float(bm_r5), 6) if (r5 is not None and bm_r5 is not None) else None
    ex20_beta = round(r20 - beta * float(bm_r20), 6) if (r20 is not None and bm_r20 is not None) else None

    # 涨停 / 跌停 / 炸板 / 连板高度（合并核心标的池与窄参照板块成分，避免漏掉当日新冒头的板块先锋）
    b_info = board_map.get(sector_code) or {}
    b_mem = board_members.get(sector_code) or set()
    scan_c6 = pool_c6 | (b_mem if 0 < len(b_mem) <= 160 else set())
    lu_map, ld_map, lb_map = aux["limitup"], aux["limitdown"], aux["limitbreak"]
    if aux.get("has_hithink_limit"):
        lu_hits = [lu_map[c] for c in scan_c6 if c in lu_map]
        dt_cnt = sum(1 for c in scan_c6 if c in ld_map)
        zb_cnt = sum(1 for c in scan_c6 if c in lb_map)
    else:
        lu_hits = []
        dt_cnt = 0
        zb_cnt = 0
        for m in fresh:
            c6 = m["code6"]
            lim = 0.195 if c6.startswith(("30", "68")) else (0.295 if c6.startswith(("8", "92", "43")) else 0.098)
            rv = m.get("ret_1d")
            if rv is not None and rv >= lim:
                lu_hits.append({"code6": c6, "name": c6, "boards": 1})
            elif rv is not None and rv <= -lim:
                dt_cnt += 1

    lu_hits.sort(key=lambda x: (-int(x.get("boards") or 1), x["code6"]))
    max_ladder = max((int(x.get("boards") or 1) for x in lu_hits), default=0)
    leaders = [f"{x['name']}({x['boards']}板)" for x in lu_hits[:3]]

    # 龙虎榜与 ETF 关联摘要
    dg_map = aux["dragon"]
    dg_hits = [dg_map[c] for c in pool_c6 if c in dg_map]
    dg_hits.sort(key=lambda x: abs(float(x.get("net_yi") or 0.0)), reverse=True)
    etf_hits = (aux["etf_by_sector"].get(sector_code) or [])[:2]

    role_counts = {r: sum(1 for s in pool if s.get("role") == r) for r in STOCK_ROLE_ENUMS}
    purity_counts = {p: sum(1 for s in pool if s.get("purity") == p) for p in STOCK_PURITY_ENUMS}

    return {
        "name": name,
        "slug": slug,
        "zone": zone,
        "stage_enum": (lifecycle_rec or {}).get("stage_enum") or concept_entry.get("stage_enum") or ("归档" if zone == "archived" else ""),
        "days_in_stage": (lifecycle_rec or {}).get("days_in_stage") if lifecycle_rec else concept_entry.get("days_in_stage"),
        "stage_raw": concept_entry.get("stage") or "",
        "sector_code": sector_code,
        "sector_name": str(b_info.get("name") or ""),
        "sector_state": str(b_info.get("state") or ""),
        "sector_pct": b_info.get("pct"),
        "board_share_pct": round(float(b_info["share"]) * 100.0, 3) if b_info.get("share") is not None else None,
        "board_share_pctl_250d": b_info.get("share_pctl_250d"),
        "mainline_grade": b_info.get("mainline_grade"),
        "pool_total": len(pool),
        "valid_count": len(fresh),
        "fresh_count": len(fresh),
        "stale_count": stale_cnt,
        "broken_count": broken_cnt,
        "broken_ratio": round(broken_cnt / len(fresh), 4) if fresh else None,
        "pool_amount_yi": round(pool_amt / 1e8, 2),
        "pool_turnover_share_pct": pool_share_pct,
        "avg_ret_1d": r1,
        "avg_ret_5d": r5,
        "avg_ret_20d": r20,
        "avg_vs60": vs60,
        "beta_60d": beta,
        "excess_5d_raw": ex5_raw,
        "excess_5d_beta": ex5_beta,
        "excess_20d_beta": ex20_beta,
        "dd_from_high_60d": dd_high,
        "mdd_60d": mdd60,
        "zt_count": len(lu_hits),
        "dt_count": dt_cnt,
        "zb_count": zb_cnt,
        "max_ladder": max_ladder,
        "ladder_leaders": leaders,
        "dragon_hits": dg_hits[:3],
        "etf_hits": etf_hits,
        "role_counts": {k: v for k, v in role_counts.items() if v > 0},
        "purity_counts": {k: v for k, v in purity_counts.items() if v > 0},
    }


def run_concept_prep(
    *,
    ws_dir: Path | None = None,
    data_dir: Path | None = None,
    concept_dir: Path | None = None,
    date: str | None = None,
    allow_date_mismatch: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """执行完整确定性预处理并（非 dry_run 时）在进程文件锁与快照保护下原子落盘。"""
    eff_ws = Path(ws_dir or os.environ.get("PANEL_V2_WS") or (ROOT.parents[1])).expanduser().resolve()
    eff_dd = Path(data_dir or os.environ.get("PANEL_V2_DATA_DIR") or (eff_ws / "data")).expanduser().resolve()
    eff_cd = Path(concept_dir or (eff_ws / "夏天-activity" / "概念追踪")).expanduser().resolve()
    out_data_dir = eff_cd / "_data"
    snap_root = out_data_dir / "snapshots"

    day_info = resolve_effective_trading_day(date, eff_dd)
    eff_d8 = day_info["effective_trade_date"]
    is_td = bool(day_info["is_trading_day"])
    asof_check = validate_cross_source_asof(eff_d8, eff_dd, allow_mismatch=allow_date_mismatch)

    cfg = load_concept_config(concept_dir=eff_cd, data_dir=eff_dd)
    n2c = _load_stock_name_resolver(eff_dd, cfg["name_code_aliases"])
    sec_names = _load_sector_name_map(eff_dd)
    _cs.reset_cache()
    idx = _cs.load_index(eff_cd, sector_names=sec_names, name_to_code=lambda nm: n2c.get(re.sub(r"\s+", "", nm), ""))
    if not idx.get("ok"):
        raise FileNotFoundError(str(idx.get("error") or f"概念总表不可读: {eff_cd.as_posix()}"))

    # 解析所有活跃与已归档概念的核心标的池
    pools_by_slug: dict[str, list[dict[str, str]]] = {}
    all_ts_codes: set[str] = set()
    for zone_key in ("active", "archived"):
        for item in idx.get(zone_key) or []:
            slug = str(item.get("slug") or item.get("name") or "").strip()
            card_p = eff_cd / slug / "概况.md"
            pool = parse_card_stock_pool(card_p.read_text(encoding="utf-8-sig"), n2c) if card_p.is_file() else []
            if not pool and item.get("targets_detail"):
                pool = [
                    {
                        "name": str(t["name"]),
                        "ts_code": ts_code_of(t["code"]),
                        "code6": code6_of(t["code"]),
                        "role": str(t.get("role") or ""),
                        "purity": str(t.get("purity") or ""),
                    }
                    for t in item["targets_detail"]
                    if t.get("code") and ts_code_of(t["code"])
                ]
            pools_by_slug[slug] = pool
            all_ts_codes.update(p["ts_code"] for p in pool if p.get("ts_code"))

    bench = load_benchmark_880008(eff_dd, eff_d8)
    bench_dates = sorted((bench.get("daily_returns") or {}).keys())
    known_min_d8 = bench_dates[-85] if len(bench_dates) >= 85 else (bench_dates[0] if bench_dates else "")
    has_bm_amt = float(bench.get("full_a_amount") or 0.0) > 0
    stock_metrics, mkt_amt_fb = load_qfq_stock_metrics(
        eff_dd / "track_pool.db",
        sorted(all_ts_codes),
        eff_d8,
        known_min_date8=known_min_d8,
        need_market_amount_fallback=not has_bm_amt,
    )
    full_a_amt = float(bench.get("full_a_amount") or 0.0) or mkt_amt_fb
    bench["full_a_amount"] = full_a_amt

    board_map = load_board_crowding_map(eff_dd, eff_d8)
    slug_sec_map = cfg["slug_sector_map"]
    needed_boards = set(slug_sec_map.values()) | {
        s["code"] for a in idx.get("active") or [] for s in (a.get("sectors_list") or []) if isinstance(s, dict) and s.get("code")
    }
    board_members = load_board_members_map(eff_dd, sorted(needed_boards))
    aux = load_event_aux_pools(eff_ws, eff_dd, eff_d8)

    wl_path = out_data_dir / "watchlist_state.json"
    lc_path = out_data_dir / "lifecycle_state.json"
    pred_path = out_data_dir / "prediction_ledger.json"

    prev_wl = read_json_ro(wl_path) or {}
    prev_lc = read_json_ro(lc_path) or {}
    wl_doc, wl_rows = _update_watchlist_tracker(
        idx.get("watch") or [], board_map, prev_wl, eff_d8, is_td, cfg["watch_slug_aliases"]
    )
    lc_items = _update_lifecycle_tracker(idx.get("active") or [], prev_lc, eff_d8, is_td)
    lc_doc = {"schema_version": 1, "updated_asof": eff_d8, "is_trading_day_run": is_td, "items": lc_items}

    active_metrics: list[dict[str, Any]] = []
    active_for_overlap: list[dict[str, Any]] = []
    for a in idx.get("active") or []:
        slug = str(a.get("slug") or a.get("name") or "")
        scode = ((a.get("sectors_list") or [{}])[0].get("code") if a.get("sectors_list") else "") or slug_sec_map.get(slug, "")
        pool = pools_by_slug.get(slug, [])
        active_for_overlap.append({"slug": slug, "name": a["name"], "pool": pool})
        active_metrics.append(_aggregate_concept_metrics(
            a, pool, "active", scode, board_map, board_members, stock_metrics, bench, aux, full_a_amt, lc_items.get(slug)
        ))

    archived_metrics: list[dict[str, Any]] = []
    for ar in idx.get("archived") or []:
        slug = str(ar.get("slug") or ar.get("name") or "")
        scode = slug_sec_map.get(slug, "")
        pool = pools_by_slug.get(slug, [])
        archived_metrics.append(_aggregate_concept_metrics(
            ar, pool, "archived", scode, board_map, board_members, stock_metrics, bench, aux, full_a_amt, None
        ))

    overlap = compute_active_overlap_matrix(active_for_overlap, stock_metrics)
    pred_doc = load_prediction_ledger(pred_path)
    pred_summary = pred_doc.get("summary") or summarize_prediction_ledger(pred_doc.get("records") or [])

    report: dict[str, Any] = {
        "ok": True,
        "generated_at": now_cst_iso(),
        "requested_date": day_info["requested_date"],
        "effective_trade_date": eff_d8,
        "effective_trade_date_dash": dash_date(eff_d8),
        "is_trading_day": is_td,
        "readonly_enforced": os.environ.get("TRACK_DATA_READONLY") == "1",
        "asof_check": asof_check,
        "benchmark_880008": {k: v for k, v in bench.items() if k != "daily_returns"},
        "overlap_matrix": overlap,
        "active_metrics": active_metrics,
        "archived_metrics": archived_metrics,
        "watchlist_rows": wl_rows,
        "prediction_summary": pred_summary,
    }
    compact_md = render_prep_markdown(report, max_bytes=COMPACT_MD_MAX_BYTES)
    report["compact_md"] = compact_md
    report["compact_md_bytes"] = len(compact_md.encode("utf-8"))

    if not dry_run:
        prep_latest_json = out_data_dir / "concept_prep_latest.json"
        prep_dated_json = out_data_dir / f"concept_prep_{eff_d8}.json"
        prep_dated_md = out_data_dir / f"concept_prep_{eff_d8}.md"
        targets = [wl_path, lc_path, prep_latest_json, prep_dated_json, prep_dated_md]
        with concept_process_lock(out_data_dir, name="concept_prep", timeout_s=12.0):
            snap = create_concept_snapshot(targets, snap_root, reason=f"concept_prep:{eff_d8}", base_root=eff_cd)
            report["snapshot_id"] = snap["snapshot_id"]
            atomic_write_json_safe(wl_path, wl_doc)
            atomic_write_json_safe(lc_path, lc_doc)
            atomic_write_json_safe(prep_latest_json, report)
            atomic_write_json_safe(prep_dated_json, report)
            atomic_write_text_safe(prep_dated_md, compact_md)

    return report


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="概念追踪确定性只读预处理引擎（concept_prep.py）")
    ap.add_argument("--date", default="", help="目标日期 YYYYMMDD 或 YYYY-MM-DD（缺省=最新交易日）")
    ap.add_argument("--ws", default="", help="工作区根目录覆盖")
    ap.add_argument("--data-dir", default="", help="数据目录覆盖")
    ap.add_argument("--concept-dir", default="", help="概念追踪目录覆盖")
    ap.add_argument("--allow-date-mismatch", action="store_true", help="跨源日期不一致时降级为显式告警而非阻断")
    ap.add_argument("--dry-run", action="store_true", help="仅内存计算校验，不写任何状态与简报文件")
    ap.add_argument("--rollback", nargs="?", const="__LATEST__", default=None, help="一键回滚至最新或指定 snapshot_id")
    args = ap.parse_args(list(argv) if argv is not None else None)

    eff_ws = Path(args.ws).expanduser().resolve() if args.ws else Path(os.environ.get("PANEL_V2_WS") or ROOT.parents[1]).resolve()
    eff_cd = Path(args.concept_dir).expanduser().resolve() if args.concept_dir else (eff_ws / "夏天-activity" / "概念追踪")
    if args.rollback is not None:
        sid = None if args.rollback == "__LATEST__" else str(args.rollback).strip()
        with concept_process_lock(eff_cd / "_data", name="concept_prep", timeout_s=10.0):
            res = rollback_concept_snapshot(eff_cd / "_data" / "snapshots", snapshot_id=sid)
        print(f"[concept_prep] 已原子回滚快照 {res['snapshot_id']}（恢复 {len(res['restored'])} 项，清理新增 {len(res['removed_new'])} 项）")
        return 0

    try:
        rep = run_concept_prep(
            ws_dir=eff_ws,
            data_dir=(Path(args.data_dir).expanduser().resolve() if args.data_dir else None),
            concept_dir=eff_cd,
            date=args.date or None,
            allow_date_mismatch=args.allow_date_mismatch,
            dry_run=args.dry_run,
        )
    except ConceptDateMismatchError as exc:
        print(f"[concept_prep] ❌ {exc}", file=sys.stderr)
        return 4
    except Exception as exc:  # noqa: BLE001
        print(f"[concept_prep] ❌ 执行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    ov = rep["overlap_matrix"]
    print(
        f"[concept_prep] OK date={rep['effective_trade_date']} (trading_day={rep['is_trading_day']}) "
        f"active={len(rep['active_metrics'])} archived={len(rep['archived_metrics'])} "
        f"unique_stocks={ov['unique_stock_count']}/{ov['raw_stock_slots']} "
        f"brief_bytes={rep['compact_md_bytes']} dry_run={args.dry_run}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

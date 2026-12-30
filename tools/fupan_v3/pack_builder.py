# -*- coding: utf-8 -*-
"""fupan_v3/pack_builder.py · 阶段 A 确定性备料编排与 <=16KB 简报定稿。"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

from .board_matrix import build_board_dict, build_selection_risk_qa, build_v3_and_matrix, compute_guardrails
from .calendar_events import probe_calendar_events
from .config import FupanConfig, _dash, _fmt_num, _fmt_pct, _norm_date8, _read_json, _trim_utf8, ensure_legacy_tools_syspath
from .date_guard import extract_daxiao_tear, load_json_pit
from .ext_env import probe_external_env
from .metrics_blocks import (
    all_trading_dates_asc,
    build_5d_and_ledger,
    build_paper_blocks_data,
    compute_amv_metrics_and_days,
    compute_panic_250d,
)
from .news_pipeline import enrich_and_format_curated_news, extract_three_bucket_news
from .story_ledger import stage_a_audit_and_nominate


def run_prepare(
    date_raw: str,
    *,
    cfg: Optional[FupanConfig] = None,
    out_dir: Optional[Path] = None,
    skip_news_sync: bool = False,
    no_autofetch: bool = False,
    now_hhmm: Optional[str] = None,
    strict_pit: bool = False,
) -> dict:
    t0 = time.time()
    c = cfg or FupanConfig()
    d8 = _norm_date8(date_raw)
    d_dash = _dash(d8)
    out_root = Path(out_dir) if out_dir else c.tmp_dir
    out_root.mkdir(parents=True, exist_ok=True)
    pit_mode = "raise" if strict_pit else "reject"

    if not skip_news_sync and (sync_script := c.tools_dir / "news_ann_sync.py").is_file():
        try:
            subprocess.run(
                [sys.executable, "-X", "utf8", str(sync_script), "--date", d8],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
        except Exception:  # noqa: BLE001
            pass

    fund_path = c.panel_dir / f"fund_subject_{d8}.json"
    fund_doc, _ = _read_json(fund_path)
    today8 = dt.date.today().strftime("%Y%m%d")
    hhmm = now_hhmm or dt.datetime.now().strftime("%H:%M")
    if not fund_doc and not no_autofetch and (snap_script := c.tools_dir / "fund_subject_snap.py").is_file():
        try:
            subprocess.run(
                [sys.executable, "-X", "utf8", str(snap_script), "--date", d8],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
            )
            fund_doc, _ = _read_json(fund_path)
        except Exception:  # noqa: BLE001
            pass
    fund_note = ""
    if d8 == today8 and hhmm < "21:45":
        etf_dt = ((fund_doc or {}).get("meta") or {}).get("data_dates", {}).get("etf") if isinstance(fund_doc, dict) else None
        if not fund_doc or etf_dt != d_dash:
            fund_note = "[⏳宽基官方份额晚间21:45-22:50披露·当前启用盘中成交与全市场四档资金/前一交易日两融]"

    ensure_legacy_tools_syspath(c.tools_dir)
    import fupan_brief_build as fbb  # noqa: PLC0415
    fbb.ROOT, fbb.PANEL = c.root, c.panel_dir
    ctx = fbb.Ctx(d_dash)
    idx_data = fbb.get_index(ctx)
    sent_cur, _ = fbb.get_sentiment(ctx)
    tv_map, tv_dates = fbb.turnover_series(ctx)
    all_td_asc = all_trading_dates_asc(c.index_db)
    amt_today_yi = round(tv_map[d8] / 1e8, 1) if d8 in tv_map else None
    prev8 = next((x for x in tv_dates if x < d8), None) or next((x for x in reversed(all_td_asc) if x < d8), None)
    amt_prev_yi = round(tv_map[prev8] / 1e8, 1) if prev8 and prev8 in tv_map else None

    pit_blocked: List[str] = []

    def _pit(rel_panel: Path, *dated: Path) -> Optional[dict]:
        doc, info = load_json_pit(d8, rel_panel, dated_paths=dated, on_future=pit_mode)
        if info.get("future_blocked"):
            pit_blocked.append(f"{rel_panel.name}({info.get('doc_date')}>{d_dash})")
        return doc if isinstance(doc, dict) else None

    regime = _pit(c.panel_dir / "amv_regime_latest.json", c.panel_dir / f"amv_regime_{d8}.json")
    breadth = _pit(c.panel_dir / "amv_breadth_latest.json", c.panel_dir / f"amv_breadth_{d8}.json")
    cap = _pit(c.panel_dir / "position_cap_latest.json", c.panel_dir / f"position_cap_{d8}.json")
    sector_temp_doc = _pit(c.panel_dir / "sector_temp_latest.json", c.panel_dir / f"sector_temp_{d8}.json")
    v3_doc = _pit(c.panel_dir / "amv_mainline_v3_latest.json", c.panel_dir / f"amv_mainline_v3_{d8}.json")
    sel_doc = _pit(c.panel_dir / "selection_latest.json", c.panel_dir / f"selection_{d8}.json")
    score_doc = _pit(c.panel_v2_dir / "score" / "latest.json", c.panel_v2_dir / "score" / f"{d8}.json")
    dna_doc = _pit(c.panel_v2_dir / "score" / "dna_events_latest.json")
    dx_doc = _pit(c.panel_v2_dir / "daxiao" / "daxiao_latest.json", c.panel_v2_dir / "daxiao" / f"daxiao_{d8}.json")

    panic_doc, _ = _read_json(c.panel_dir / "panic_breadth.json")
    use_portfolio = (d8 >= today8) or (not strict_pit and len(pit_blocked) == 0)
    account_doc = _read_json(c.panel_dir / "real_account.json")[0] if use_portfolio else None
    watchlist_doc = _read_json(c.panel_dir / "watchlist.json")[0] if use_portfolio else None
    sel_pool_doc = _read_json(c.panel_dir / "selection_pool.json")[0] if use_portfolio else None
    real_pos_doc = _read_json(c.panel_dir / "real_positions.json")[0] if use_portfolio else None
    etf_min_doc, _ = _read_json(c.panel_dir / f"etf_minute_flow_{d8}.json")

    amv_metrics = compute_amv_metrics_and_days(d8, regime, c.index_db)
    board_dict = build_board_dict(c, d_dash, sector_temp_doc, v3_doc)
    v3_summary_md, matrix_md, v3_meta = build_v3_and_matrix(c, d_dash, v3_doc, board_dict)
    panic_line, panic_metrics = compute_panic_250d(d8, panic_doc)
    risk_qa_md, risk_items = build_selection_risk_qa(
        d_dash, sel_doc, v3_doc, score_doc, dna_doc, account_doc,
        watchlist_doc=watchlist_doc, sel_pool_doc=sel_pool_doc, real_pos_doc=real_pos_doc,
    )

    cal_pack = probe_calendar_events(d8, trading_dates_asc=all_td_asc)
    ext_pack = probe_external_env(d8, c, no_autofetch=no_autofetch, calendar_events=cal_pack["events"])
    daxiao_tear = extract_daxiao_tear(dx_doc, d_dash)

    cand_md, cand_items, cand_titles, news_meta = extract_three_bucket_news(d8, prev8, c, board_dict=board_dict)
    guardrails = compute_guardrails(d8, fund_doc, etf_min_doc, board_dict, cand_titles, trading_dates_asc=all_td_asc)
    seq5, pending_ledger, hyp_records = build_5d_and_ledger(d8, c, board_dict, amv_metrics, panic_doc)

    persist_cs = (len(pit_blocked) == 0) and (d8 == today8) and not c.story_ledger_path.is_file()
    story_pack = stage_a_audit_and_nominate(
        d8, c, board_dict, v3_doc, cand_items, hyp_records, persist_cold_start=persist_cs,
    )

    slow_notes: List[str] = []
    if daxiao_tear.get("available") and daxiao_tear.get("line"):
        slow_notes.append(daxiao_tear["line"])
    hcl_doc = _pit(c.hcl_path)
    if isinstance(hcl_doc, dict) and str(hcl_doc.get("asof") or hcl_doc.get("date") or "")[:10] == d_dash:
        slow_notes.append(f"HCL离散度({d_dash})：{hcl_doc.get('hcl') or hcl_doc.get('value') or '—'}")

    pb = build_paper_blocks_data(
        amv_metrics, breadth, cap, idx_data, sent_cur, amt_today_yi, amt_prev_yi,
        fund_doc, etf_min_doc, fund_note, panic_metrics=panic_metrics,
    )
    gaps = list(ctx.gaps) + ([f"历史防前视拦截未来快照：{'、'.join(pit_blocked)}"] if pit_blocked else [])

    pack = {
        "meta": {
            "schema_version": "3.0",
            "date": d8, "date_dash": d_dash, "prev_date": prev8,
            "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_s": round(time.time() - t0, 2),
            "twin_mae_disabled": True,
            "pit_blocked": pit_blocked,
            "news_buckets": news_meta.get("buckets"),
        },
        "gaps": gaps,
        "guardrails": guardrails,
        "amv_metrics": amv_metrics,
        "daxiao_tear": daxiao_tear,
        "calendar_probe": cal_pack,
        "ext_env": ext_pack,
        "key_metrics_line": pb["key_metrics_line"],
        "kpi_struct": pb["kpi_struct"],
        "funds_struct": pb["funds_struct"],
        "index_rows": pb["index_rows"],
        "section_02_md": pb["section_02_md"],
        "section_03_md": pb["section_03_md"],
        "panic_line": panic_line,
        "panic_metrics": panic_metrics,
        "v3_summary_md": v3_summary_md,
        "matrix_md": matrix_md,
        "v3_meta": v3_meta,
        "risk_qa_md": risk_qa_md,
        "risk_items": risk_items,
        "slow_notes": slow_notes,
        "seq5": seq5,
        "pending_ledger": pending_ledger,
        "story_pack": story_pack,
        "catalyst_vacuum_boards": news_meta.get("catalyst_vacuum_boards") or [],
        "board_dict": board_dict,
        "candidates": cand_items[:64],
    }

    pack_path = out_root / f"{d8}_fupan_pack.json"
    cand_path = out_root / f"{d8}_fupan_news_candidates.md"
    pack_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    cand_path.write_text(cand_md, encoding="utf-8", newline="\n")

    elapsed = round(time.time() - t0, 2)
    print(
        f"[fupan_prep.prepare v3] date={d8} boards={len(board_dict)} guardrails={len(guardrails)} "
        f"news_buckets={news_meta.get('buckets')} stories={len(story_pack.get('active_snapshot') or [])} "
        f"cands_bytes={len(cand_md.encode('utf-8'))}B elapsed={elapsed}s"
    )
    return {
        "pack_path": str(pack_path),
        "candidates_path": str(cand_path),
        "elapsed_s": elapsed,
        "guardrails": guardrails,
        "board_count": len(board_dict),
        "news_buckets": news_meta.get("buckets"),
        "pit_blocked": pit_blocked,
    }


def run_finalize_brief(
    date_raw: str,
    *,
    cfg: Optional[FupanConfig] = None,
    pack_path: Optional[Path] = None,
    curated_path: Optional[Path] = None,
    inline_news: bool = False,
    out_path: Optional[Path] = None,
) -> dict:
    c = cfg or FupanConfig()
    d8 = _norm_date8(date_raw)
    d_dash = _dash(d8)
    p_path = Path(pack_path) if pack_path else (c.tmp_dir / f"{d8}_fupan_pack.json")
    pack, err = _read_json(p_path)
    if not isinstance(pack, dict):
        raise FileNotFoundError(f"无法读取 pack：{p_path}（{err}）")

    board_dict = pack.get("board_dict") or {}
    curated: List[dict] = []
    if curated_path and Path(curated_path).is_file():
        cdoc, _ = _read_json(Path(curated_path))
        if isinstance(cdoc, list):
            curated = cdoc
        elif isinstance(cdoc, dict):
            curated = cdoc.get("items") or cdoc.get("news") or []

    enriched_news, priced_lines, unpriced_lines = enrich_and_format_curated_news(
        curated if (curated and not inline_news) else [],
        pack.get("candidates") or [],
        board_dict,
    )
    pack["curated_enriched"] = enriched_news
    try:
        p_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    except OSError:
        pass

    cal_line = ((pack.get("calendar_probe") or {}).get("summary_line")) or ""
    ext_line = ((pack.get("ext_env") or {}).get("summary_line")) or ""
    vac = pack.get("catalyst_vacuum_boards") or []

    parts: List[str] = [
        f"# {d_dash} 日复盘确定性简报（v3 · Data-Once 因果与故事证伪版）",
        "", pack.get("key_metrics_line") or "", "",
        f"- **情绪 250 日标尺**：{pack.get('panic_line') or '—'}",
    ]
    if pack.get("slow_notes"):
        parts.append("- **宽基估值与慢变量**：" + " ｜ ".join(pack["slow_notes"]))
    if cal_line:
        parts.append(f"- **日历与节前流动性探针**：{cal_line}")
    if ext_line:
        parts.append(f"- **外围跨资产与短端资金**：{ext_line}")
    if vac:
        parts.append(f"- **盘中异动催化真空提示（可<=2次定向Web搜索）**：{'、'.join(vac)}")
    if pack.get("guardrails"):
        parts.append("\n## ⚠ 三大防呆硬标签（写复盘必读）")
        parts.extend(f"- {g}" for g in pack["guardrails"])

    parts.extend([
        "", "## 一、0AMV 主线雷达 v3 与 T+0 板块攻防矩阵",
        pack.get("v3_summary_md") or "", "", pack.get("matrix_md") or "",
        "", "## 二、资金主体三层与宽基全景",
        pack.get("section_02_md") or "", "", pack.get("section_03_md") or "",
        "", "## 三、选股/持仓 v3 覆写与 R3 联合排雷",
        pack.get("risk_qa_md") or "",
    ])

    if seq5 := (pack.get("seq5") or []):
        parts.extend(["", "## 四、近 5 日情绪与成交序列", "| 日期 | 上证 | 成交额(亿) | 涨停 | 跌停 | 中位数 |", "|---|---:|---:|---:|---:|---:|"])
        for s in seq5:
            parts.append(
                f"| {s['date']} | {_fmt_num(s.get('sh_close'), 2)} | {_fmt_num(s.get('amt_yi'), 0)} "
                f"| {s.get('zt') if s.get('zt') is not None else '—'} | {s.get('dt') if s.get('dt') is not None else '—'} "
                f"| {_fmt_pct(s.get('median_pct'), 2)} |"
            )

    pending = pack.get("pending_ledger") or []
    parts.extend(["", "## 五、待核销假设台账（已预填当日实测含 AMV vs MA10 缺口）"])
    parts.extend(
        [f"- `{r['id']}` (due {r['due']}) {r['claim']}｜判据：{r['test']}" + (f" → 实测预填：{r['prefill_actual']}" if r.get("prefill_actual") else "") for r in pending[:8]]
        if pending else ["- 当前无 pending 挂账。"]
    )

    parts.extend(["", "## 六、双桶精选消息与板块认账回填"])
    parts.append("### 6.1 已定价桶（隔夜 + 盘中 <15:00，检验今日资金认账 vs LIHAO_FADE）")
    parts.extend(priced_lines or ["- 今日已定价桶无精选消息。"])
    parts.append("### 6.2 盘后未定价桶（>=15:00，仅作明日开盘推演，严禁倒果为因解释白天涨跌！）")
    parts.extend(unpriced_lines or ["- 今日盘后桶无重点增量公告。"])

    if story_md := (((pack.get("story_pack") or {}).get("brief_md")) or ""):
        parts.extend(["", story_md])
    if pack.get("gaps"):
        parts.extend(["", "## 缺口清单", "- " + "；".join(pack["gaps"][:8])])

    md = _trim_utf8("\n".join(parts) + "\n", c.brief_max_bytes)
    out_file = Path(out_path) if out_path else (p_path.parent / f"{d8}_fupan_brief.md")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(md, encoding="utf-8", newline="\n")
    nbytes = len(md.encode("utf-8"))
    print(f"[fupan_prep.finalize-brief v3] out={out_file} bytes={nbytes}/{c.brief_max_bytes}")
    return {"brief_path": str(out_file), "bytes": nbytes}

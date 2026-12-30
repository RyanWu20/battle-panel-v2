# -*- coding: utf-8 -*-
"""fin_review_brief.py · 最新日复盘结论与 fupan_v3 story_ledger 在途主线三层证伪只读衔接（<=450L）。

所有路径统一通过 `fin_paths.py` 解析，零旧目录硬编码；未查到的数据诚实标 missing_fields。
"""
from __future__ import annotations

import argparse, html, json, re
from pathlib import Path
from typing import Any
from tools.fin_assistant import fin_paths

EXIT_OK, EXIT_ERR = 0, 1
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub("", str(raw or ""))).split())


def _extract_review_highlights(r_doc: dict[str, Any] | None, md_text: str) -> dict[str, Any]:
    title = str((r_doc or {}).get("title") or "").strip()
    html_txt = str((r_doc or {}).get("paper_html") or "")
    one_liner, next_dir = "", ""
    tri_items: list[str] = []
    paths_tree: list[dict[str, str]] = []
    if html_txt:
        if m1 := re.search(r"<div class=\"takeaway\">(.*?)</div>", html_txt, re.S):
            one_liner = _strip_html(m1.group(1))
        if m2 := re.search(r"<div class=\"alert\">(.*?)</div>", html_txt, re.S):
            next_dir = _strip_html(m2.group(1))
        for li in re.findall(r"<li><span class=\"rvp-tri-no\">\d+</span><span>(.*?)</span></li>", html_txt, re.S):
            tri_items.append(_strip_html(li))
        for card in re.findall(r"<article class=\"rvp-path-card[^\"]*\">(.*?)</article>", html_txt, re.S):
            hd = _strip_html(m.group(1)) if (m := re.search(r"<div class=\"rvp-path-hd\">(.*?)</div>", card, re.S)) else ""
            rows = [_strip_html(r) for r in re.findall(r"<div class=\"rvp-path-row[^\"]*\">(.*?)</div>", card, re.S)]
            if hd:
                paths_tree.append({"scenario": hd, "details": rows})
    if md_text:
        lines = [ln.strip() for ln in md_text.splitlines() if ln.strip()]
        if not title and lines and lines[0].startswith("#"):
            title = lines[0].lstrip("#").strip()
        if not one_liner:
            one_liner = next((ln.lstrip(">").strip() for ln in lines if "一句话" in ln or "核心结论" in ln), "")
        if not next_dir:
            next_dir = next((ln.lstrip(">").strip() for ln in lines if "次日方向" in ln or "明日盯什么" in ln), "")
    return {
        "title": title or None,
        "one_liner": one_liner or None,
        "top3_events": tri_items,
        "next_day_direction": next_dir or None,
        "scenario_tree": paths_tree,
    }


def run_review_brief(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    want_raw = str(getattr(args, "date", "") or "").strip()
    want_iso = f"{want_raw[:4]}-{want_raw[4:6]}-{want_raw[6:8]}" if (len(want_raw) == 8 and want_raw.isdigit()) else want_raw
    missing: list[str] = []

    r_dir = fin_paths.review_rendered_dir()
    md_dir = fin_paths.legacy_daily_review_dir()
    r_file: Path | None = None
    md_file: Path | None = None
    if want_iso:
        cand_r = r_dir / f"{want_iso}.json"
        cand_m = md_dir / f"日复盘 {want_iso}.md"
        r_file = cand_r if cand_r.is_file() else None
        md_file = cand_m if cand_m.is_file() else None
    else:
        r_list = sorted(r_dir.glob("20*.json")) if r_dir.is_dir() else []
        m_list = sorted(md_dir.glob("日复盘 20*.md")) if md_dir.is_dir() else []
        r_file = r_list[-1] if r_list else None
        md_file = m_list[-1] if m_list else None
        if r_file:
            want_iso = r_file.stem
        elif md_file:
            want_iso = md_file.stem.replace("日复盘 ", "").strip()

    r_doc = json.loads(r_file.read_text(encoding="utf-8-sig")) if (r_file and r_file.is_file()) else None
    md_txt = md_file.read_text(encoding="utf-8", errors="replace") if (md_file and md_file.is_file()) else ""
    if r_doc is None and not md_txt:
        missing.append("daily_review_report")

    story_snap: dict[str, Any] | None = None
    sp = fin_paths.story_ledger_path()
    if sp.is_file():
        try:
            sdoc = json.loads(sp.read_text(encoding="utf-8-sig"))
            active_stories = []
            for st in (sdoc.get("active") or ()):
                if not isinstance(st, dict):
                    continue
                strikes = st.get("strikes") if isinstance(st.get("strikes"), dict) else {}
                hit_layers = [{"layer": k, "date": v.get("date"), "reason": v.get("reason")} for k, v in strikes.items() if isinstance(v, dict) and v.get("active")]
                active_stories.append({
                    "id": st.get("id"), "name": st.get("name"), "stage": st.get("stage"),
                    "age_days": st.get("age_days"), "ttl_left": st.get("ttl_left"),
                    "strike_count": st.get("strike_count", len(hit_layers)), "active_strikes": hit_layers,
                    "core_boards": st.get("core_boards") or [], "core_mids": st.get("core_mids") or [],
                    "core_thesis": st.get("core_thesis"), "falsify_triggers": st.get("falsify_triggers"),
                    "latest_progress": st.get("latest_progress"), "last_metrics": st.get("last_metrics"),
                })
            archived = [
                {"id": a.get("id"), "name": a.get("name"), "archive_date": a.get("archive_date") or a.get("archived_date"), "archive_reason": a.get("archive_reason") or a.get("reason")}
                for a in (sdoc.get("archived") or ())[-5:] if isinstance(a, dict)
            ]
            story_snap = {
                "updated_asof": sdoc.get("updated_asof"), "last_applied_trade_date": sdoc.get("last_applied_trade_date"),
                "active_count": len(active_stories), "active": active_stories, "recent_archived": archived,
            }
        except Exception:  # noqa: BLE001
            missing.append("story_ledger")
    else:
        missing.append("story_ledger")

    hyp_snap: list[dict[str, Any]] | None = None
    if fin_paths.hyp_ledger_path().is_file():
        try:
            hlist = json.loads(fin_paths.hyp_ledger_path().read_text(encoding="utf-8-sig"))
            if isinstance(hlist, list):
                hyp_snap = [{"id": h.get("id"), "raised": h.get("raised"), "due": h.get("due"), "status": h.get("status"), "claim": h.get("claim"), "test": h.get("test")} for h in hlist[-6:] if isinstance(h, dict)]
        except Exception:  # noqa: BLE001
            missing.append("hyp_ledger")
    else:
        missing.append("hyp_ledger")

    alerts_snap: list[dict[str, Any]] | None = None
    if fin_paths.review_alert_drafts_path().is_file():
        try:
            adoc = json.loads(fin_paths.review_alert_drafts_path().read_text(encoding="utf-8-sig"))
            if isinstance(adoc, dict) and isinstance(adoc.get("drafts"), list):
                alerts_snap = [{"code": d.get("code"), "name": d.get("name"), "type": d.get("type"), "threshold": d.get("threshold"), "note": d.get("note")} for d in adoc["drafts"][:8] if isinstance(d, dict)]
        except Exception:  # noqa: BLE001
            missing.append("alert_drafts")
    else:
        missing.append("alert_drafts")

    hl = _extract_review_highlights(r_doc, md_txt)
    ok = bool(r_doc or md_txt or story_snap)
    st_desc = "、".join(f"{s['name']}[{s['stage']}·{s['strike_count']}/3振]" for s in (story_snap or {}).get("active", [])) if story_snap else "story_ledger缺失"
    miss_s = f"｜缺失:{','.join(missing)}" if missing else ""
    return (EXIT_OK if ok else EXIT_ERR), {
        "ok": ok, "review_date": want_iso or None, "highlights": hl,
        "story_ledger": story_snap, "recent_hypotheses": hyp_snap, "watch_alert_drafts": alerts_snap,
        "sources": {
            "rendered_json": fin_paths.to_posix(r_file) if r_file else None,
            "markdown": fin_paths.to_posix(md_file) if md_file else None,
            "story_ledger": fin_paths.to_posix(sp) if sp.is_file() else None,
        },
        "missing_fields": missing,
        "summary_cn": f"【日复盘与主线证伪台账 · {want_iso or '无'}】{hl.get('title') or '复盘正文缺失'}｜在途故事：{st_desc}{miss_s}",
    }

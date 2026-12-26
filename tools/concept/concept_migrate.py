#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/concept/concept_migrate.py · 概念追踪冷热分离无损归档与结构化升级迁移器。

保障原则：
1. 零数据丢失：迁移前先把原总表、全部概况.md 与 watchlist_state.json 完整备份至
   `_archive/backups/pre_migration_<ts>/`（附 SHA-256 清单）；迁出的每一段历史周评与旧阶段判断
   均原样落入 `_archive/weekly_notes/` 与 `_archive/cards/{slug}_history.md`。
2. 大幅降 Token：
   - `概念与催化总表.md` 仅保留四张结构化表 + 最近 1 期周度摘要 + 上周预测核销台账；
   - 各概念 `概况.md` 的阶段判断小节仅保留最新 1–2 期判断，旧评下沉归档；
   - `watchlist_state.json` 升级至稳定 slug 键并剔除 `codes: []` 僵尸项。
3. 幂等可重入：已归档过的总表/卡片重复运行不会二次截断或覆盖历史归档。
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.plugins.concept import md_parse as _mp  # noqa: E402
from tools.concept.concept_config import STAGE_ENUMS  # noqa: E402
from tools.concept.concept_io import (  # noqa: E402
    atomic_write_json_safe,
    atomic_write_text_safe,
    concept_process_lock,
    now_cst_iso,
    now_cst_tag,
    upsert_prediction_records,
)
from tools.concept.concept_migrate_cards import (  # noqa: E402
    count_tokens_est as _count_tokens_est,
    migrate_concept_cards,
    migrate_watchlist_state,
    normalize_watch_sectors_cell as _normalize_watch_sectors_cell,
)

# 历史自由文本阶段 -> 显式 stage_enum(Nd) 映射（严格 <=14 字）
_LEGACY_STAGE_UPGRADE_MAP: dict[str, str] = {
    "传闻冷却·太极独走": "退潮·传闻冷却(5d)",
    "软硬劈叉·传动抱团": "分歧·软硬劈叉(5d)",
    "份额转出·方案仍空": "退潮·方案仍空(10d)",
    "贺岁有票房·破位加深": "退潮·破位加深(10d)",
    "万科破位·债务压制": "退潮·债务压制(10d)",
    "止跌证伪·新车未至": "退潮·新车未至(5d)",
    "矿端回线·旧闻点火": "发酵·矿端回线(5d)",
    "源杰退潮·上游同跌": "退潮·上游同跌(5d)",
    "反弹吞没·深度破位": "退潮·深度破位(15d)",
    "三环失守65·涨价未验": "退潮·涨价未验(10d)",
    "光库崩落·破位加深": "退潮·破位加深(10d)",
    "订单未减·破位新低": "退潮·订单未减(15d)",
    "随市回落·仍无公告": "退潮·仍无公告(15d)",
    "均值回线·尾部未跟": "分歧·均值回线(5d)",
    "止跌未续·钱未认": "分歧·止跌未续(5d)",
    "农化回吐·避险退潮": "退潮·农化回吐(5d)",
    "通威破线·硅料退守": "退潮·硅料退守(10d)",
    "量子借壳·公司泼冷": "分歧·借壳泼冷(5d)",
    "片仔回线·板块未跟": "分歧·龙头回线(5d)",
    "回补熄火·钱又走": "分歧·回补熄火(5d)",
    "PQC回流·高度重聚": "二波·PQC回流(5d)",
    "头部抱团·尾部出清": "分歧·头部抱团(5d)",
}

_INITIAL_PREDICTION_RECORDS: tuple[dict[str, str], ...] = (
    {
        "predict_date": "2026-12-18",
        "verify_date": "2026-12-25",
        "concept": "光通信CPO",
        "predicted_node": "源杰17.8亿订单延续、中际旭创守400元、CPO破线不再扩",
        "verdict": "证伪",
        "evidence": "中际旭创跌至361.74元失守400关口，CPO近5日-18.23%整周吞没反弹",
    },
    {
        "predict_date": "2026-12-18",
        "verify_date": "2026-12-25",
        "concept": "物理AI",
        "predicted_node": "破线8/23续缩、宇树科技守700元",
        "verdict": "证伪",
        "evidence": "宇树科技收690.00元失守700，破线由8/23扩至11/23，仅传动段缩圈抱团",
    },
    {
        "predict_date": "2026-12-18",
        "verify_date": "2026-12-25",
        "concept": "量子安全",
        "predicted_node": "PQC核心密码主业高位分歧后承接回流与高度重聚",
        "verdict": "兑现",
        "evidence": "12-25全A仅29家涨停中量子/网安占6家，格尔软件涨停、三未信安近5日+21.40%",
    },
    {
        "predict_date": "2026-12-18",
        "verify_date": "2026-12-25",
        "concept": "大消费扩内需",
        "predicted_node": "免税/旅游份额相对续正并升级为板块趋势",
        "verdict": "延期",
        "evidence": "峨眉山A近5日+32.55%头部独撑，但板块8/11破线、state仍空，待元旦档消费数据终验",
    },
    {
        "predict_date": "2026-12-18",
        "verify_date": "2026-12-25",
        "concept": "固态电池",
        "predicted_node": "≥2只核心标的站上60日线+硬催化重激活",
        "verdict": "延期",
        "evidence": "5/15站上60日线首次达位置门禁且出3首板，但886032 state仍空无2板梯队，待下周确认",
    },
)

_WEEKLY_HEAD_RE = re.compile(
    r"^>\s*\*\*(?:(\d{4}-\d{2}-\d{2})\s*(?:周度判断|周日复核|新增登记)|周度体检数据（数据日\s*(\d{8}))"
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _upgrade_stage_cell(raw_stage: str) -> str:
    clean = re.sub(r"\*\*", "", str(raw_stage or "")).strip()
    enum, days, short, heat = _mp.parse_stage_state(clean)
    if enum in STAGE_ENUMS and days is not None and len(clean) <= 14:
        return f"**{clean}**"
    if short in _LEGACY_STAGE_UPGRADE_MAP:
        return f"**{_LEGACY_STAGE_UPGRADE_MAP[short]}**"
    eff_enum = enum or ("主升" if heat == "hot" else ("退潮" if heat == "cool" else "分歧"))
    tail = re.split(r"[·・]", short)[-1].strip() if short else "跟踪"
    if tail == eff_enum:
        cand = f"{eff_enum}({days or 5}d)"
    else:
        max_tail = max(2, 14 - len(eff_enum) - 1 - len(f"({days or 5}d)"))
        cand = f"{eff_enum}·{tail[:max_tail]}({days or 5}d)"
    return f"**{cand[:14]}**"


def _clamp_next_node(raw_node: str, limit: int = 60) -> str:
    s = re.sub(r"\*\*", "", str(raw_node or "")).strip()
    return s if len(s) <= limit else (s[: limit - 1].rstrip("、，； ") + "…")


def _backup_before_migration(concept_dir: Path) -> Path:
    bdir = concept_dir / "_archive" / "backups" / f"pre_migration_{now_cst_tag()}"
    bdir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, Any]] = []

    master = concept_dir / "概念与催化总表.md"
    if master.is_file():
        shutil.copy2(master, bdir / "概念与催化总表.md")
        txt = master.read_text(encoding="utf-8-sig")
        manifest.append({"rel": "概念与催化总表.md", "lines": len(txt.splitlines()), "sha256": _sha256_text(txt)})

    wl = concept_dir / "_data" / "watchlist_state.json"
    if wl.is_file():
        (bdir / "_data").mkdir(parents=True, exist_ok=True)
        shutil.copy2(wl, bdir / "_data" / "watchlist_state.json")
        txt = wl.read_text(encoding="utf-8-sig")
        manifest.append({"rel": "_data/watchlist_state.json", "lines": len(txt.splitlines()), "sha256": _sha256_text(txt)})

    for card in sorted(concept_dir.glob("*/概况.md")):
        if card.parent.name.startswith("_"):
            continue
        dst = bdir / card.parent.name / "概况.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(card, dst)
        txt = card.read_text(encoding="utf-8-sig")
        manifest.append({"rel": f"{card.parent.name}/概况.md", "lines": len(txt.splitlines()), "sha256": _sha256_text(txt)})

    atomic_write_json_safe(bdir / "backup_manifest.json", {"created_at": now_cst_iso(), "files": manifest})
    return bdir


def _extract_first_md_table(lines: Sequence[str]) -> tuple[list[str], list[list[str]], int, int]:
    start_idx, end_idx = -1, -1
    rows: list[list[str]] = []
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("|") and s.endswith("|"):
            if start_idx < 0:
                start_idx = idx
            end_idx = idx + 1
            rows.append([c.strip() for c in s.strip("|").split("|")])
        elif start_idx >= 0:
            break
    data_rows = [r for r in rows if not all(re.fullmatch(r":?-{2,}:?", c or "-") for c in r)]
    if len(data_rows) < 2:
        return [], [], start_idx, end_idx
    return data_rows[0], data_rows[1:], start_idx, end_idx


def _format_md_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for r in rows:
        padded = [str(r[i] if i < len(r) else "").strip() for i in range(len(headers))]
        out.append("| " + " | ".join(padded) + " |")
    return out


def _split_weekly_notes(after_table_lines: Sequence[str]) -> list[tuple[str, str]]:
    """将活跃表下方的多期周评拆分为 [(date_str, block_text)]。"""
    blocks: list[tuple[str, list[str]]] = []
    cur_date = ""
    cur_buf: list[str] = []

    for ln in after_table_lines:
        s = ln.strip()
        if s.startswith("### 上周预测与验证节点核销台账"):
            break
        if "历史周评已无损归档至" in s:
            continue
        m = _WEEKLY_HEAD_RE.match(s)
        if m:
            if cur_date and any(x.strip() for x in cur_buf):
                blocks.append((cur_date, list(cur_buf)))
            raw_d = m.group(1) or m.group(2) or "historical"
            cur_date = f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]}" if len(raw_d) == 8 and raw_d.isdigit() else raw_d
            cur_buf = [ln]
        elif cur_date:
            cur_buf.append(ln)
    if cur_date and any(x.strip() for x in cur_buf):
        blocks.append((cur_date, list(cur_buf)))

    return [(d, "\n".join(buf).strip()) for d, buf in blocks if "\n".join(buf).strip()]


def _compact_archived_note(raw_note: str, slug: str, archive_notes_buf: list[str]) -> str:
    """保留已归档概念的核心归档原因 + 最新一期复检结论，将中间冗长旧复检下沉归档。"""
    txt = str(raw_note or "").strip()
    if len(txt) <= 180:
        return txt
    archive_notes_buf.append(f"## {slug}\n\n{txt}\n")
    # 截取核心原因首句 + 最后一段复检
    first_part = txt.split("。**")[0].split("**12-")[0].strip().rstrip("。")
    m_last = list(re.finditer(r"(\d{2}-\d{2}\s*复检[：:][^*]+)$", txt))
    if m_last:
        latest_recheck = m_last[-1].group(1).strip()
        return f"{first_part}。{latest_recheck}"
    return txt[:180]


def migrate_master_md(
    concept_dir: Path,
    stale_by_slug: dict[str, int] | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    master_path = concept_dir / "概念与催化总表.md"
    orig_text = master_path.read_text(encoding="utf-8-sig")
    orig_lines = len(orig_text.splitlines())
    orig_tokens = _count_tokens_est(orig_text)

    updated_date = _mp._extract_updated(orig_text) or "2026-12-25"
    top_quote_lines = [ln for ln in orig_text.splitlines()[:8] if ln.startswith(">")]

    # 按二级标题切分原文档（保留像 `## 2026-10-21 处置结果` 这样的历史一级块以便归档）
    h2_blocks: list[tuple[str, list[str]]] = []
    cur_t, cur_l = "", []
    for ln in orig_text.splitlines():
        if m := re.match(r"^##\s+(.*)$", ln):
            if cur_t:
                h2_blocks.append((cur_t, cur_l))
            cur_t, cur_l = m.group(1).strip(), []
        else:
            cur_l.append(ln)
    if cur_t:
        h2_blocks.append((cur_t, cur_l))

    pick_h2 = lambda *kws: next(((t, ls) for t, ls in h2_blocks if any(k in t for k in kws)), ("", []))
    act_t, act_ls = pick_h2("活跃概念")
    wat_t, wat_ls = pick_h2("观察池")
    chn_t, chn_ls = pick_h2("产业链链位映射", "链位映射")
    arc_t, arc_ls = pick_h2("已归档")

    # 1) 活跃概念表升级 + 周评冷热分离
    act_hdr, act_rows, _, act_end = _extract_first_md_table(act_ls)
    col_idx = {h: i for i, h in enumerate(act_hdr)}
    has_stale_col = any("陈旧" in h or "停牌" in h for h in act_hdr)
    new_act_hdr = list(act_hdr) if has_stale_col else [*act_hdr, "陈旧/停牌"]
    new_act_rows: list[list[str]] = []
    for r in act_rows:
        row_cp = [r[i] if i < len(r) else "" for i in range(len(act_hdr))]
        _, slug = _mp._name_slug(row_cp[col_idx.get("概念", 0)])
        for h, idx in col_idx.items():
            if "当前阶段" in h:
                row_cp[idx] = _upgrade_stage_cell(row_cp[idx])
            elif "验证节点" in h:
                row_cp[idx] = _clamp_next_node(row_cp[idx], 60)
        stale_n = (stale_by_slug or {}).get(slug or "", 0)
        stale_cell = f"{stale_n}只" if stale_n > 0 else "0"
        if has_stale_col:
            s_idx = next(i for i, h in enumerate(act_hdr) if "陈旧" in h or "停牌" in h)
            row_cp[s_idx] = stale_cell
        else:
            row_cp.append(stale_cell)
        new_act_rows.append(row_cp)

    weekly_notes = _split_weekly_notes(act_ls[act_end:] if act_end >= 0 else [])
    latest_note_md = weekly_notes[0][1] if weekly_notes else ""
    archived_weekly_files: list[str] = []
    weekly_dir = concept_dir / "_archive" / "weekly_notes"
    if not dry_run:
        weekly_dir.mkdir(parents=True, exist_ok=True)
    for note_date, note_body in weekly_notes[1:]:
        fn = f"weekly_{note_date}.md"
        archived_weekly_files.append(fn)
        if not dry_run:
            atomic_write_text_safe(weekly_dir / fn, f"# 概念追踪历史周度判断 · {note_date}\n\n{note_body}\n")

    # 2) 观察池表修复（补齐国产算力 .TI 与旧表头 AMV -> 多空）+ 迁出 10-21 历史处置段
    wat_hdr, wat_rows, wat_start, wat_end = _extract_first_md_table(wat_ls)
    wat_hdr = [("多空" if h.strip().upper() == "AMV" else h) for h in wat_hdr]
    wat_intro = [ln for ln in wat_ls[: max(0, wat_start)] if ln.strip()]
    new_wat_rows: list[list[str]] = []
    for r in wat_rows:
        row_cp = [r[i] if i < len(r) else "" for i in range(len(wat_hdr))]
        for i, h in enumerate(wat_hdr):
            if "参照板块" in h or "板块" in h:
                row_cp[i] = _normalize_watch_sectors_cell(row_cp[i])
        new_wat_rows.append(row_cp)

    wat_tail_lines = wat_ls[wat_end:] if wat_end >= 0 else []
    wat_keep_tail: list[str] = []
    wat_arch_tail: list[str] = []
    in_old_wat = False
    for ln in wat_tail_lines:
        if ln.strip().startswith("### 10-21") or "10-21 候选逐条处置" in ln:
            in_old_wat = True
        (wat_arch_tail if in_old_wat else wat_keep_tail).append(ln)

    for h2_t, h2_ls in h2_blocks:
        if "2026-10-21" in h2_t or "历史留痕" in h2_t:
            wat_arch_tail.extend(["", f"## {h2_t}", *h2_ls])

    if any(x.strip() for x in wat_arch_tail):
        archived_weekly_files.append("disposition_2026-10-21.md")
        if not dry_run:
            atomic_write_text_safe(
                weekly_dir / "disposition_2026-10-21.md",
                "# 2026-10-21 候选处置与历史留痕归档\n\n" + "\n".join(wat_arch_tail).strip() + "\n",
            )

    # 3) 产业链链位映射表原样完整保留
    chn_hdr, chn_rows, chn_start, _ = _extract_first_md_table(chn_ls)
    chn_intro = [ln for ln in chn_ls[: max(0, chn_start)] if ln.strip()]

    # 4) 已归档表保留 + 冗长多期复检历史无损下沉
    arc_hdr, arc_rows, arc_start, _ = _extract_first_md_table(arc_ls)
    arc_intro = [ln for ln in arc_ls[: max(0, arc_start)] if ln.strip()]
    arc_hist_buf: list[str] = []
    new_arc_rows: list[list[str]] = []
    for r in arc_rows:
        row_cp = [r[i] if i < len(r) else "" for i in range(len(arc_hdr))]
        _, slug = _mp._name_slug(row_cp[0] if row_cp else "")
        for i, h in enumerate(arc_hdr):
            if "说明" in h or "备注" in h:
                row_cp[i] = _compact_archived_note(row_cp[i], slug or row_cp[0], arc_hist_buf)
        new_arc_rows.append(row_cp)
    if arc_hist_buf and not dry_run:
        atomic_write_text_safe(
            weekly_dir / "archived_recheck_history.md",
            "# 已归档概念历次复检完整原档\n\n" + "\n".join(arc_hist_buf),
        )
        archived_weekly_files.append("archived_recheck_history.md")

    # 5) 写入/更新预测核销台账并生成总表核销小节
    pred_path = concept_dir / "_data" / "prediction_ledger.json"
    if not dry_run:
        pred_doc = upsert_prediction_records(pred_path, _INITIAL_PREDICTION_RECORDS)
    else:
        from tools.concept.concept_io import summarize_prediction_ledger
        pred_doc = {"records": list(_INITIAL_PREDICTION_RECORDS), "summary": summarize_prediction_ledger(_INITIAL_PREDICTION_RECORDS)}
    roll = (pred_doc.get("summary") or {}).get("rolling") or {}
    wr_txt = f"{roll['win_rate'] * 100:.1f}%" if roll.get("win_rate") is not None else "—"

    pred_table_rows = [
        [r["predict_date"], r["verify_date"], r["concept"], r["predicted_node"], f"**{r['verdict']}**", r["evidence"]]
        for r in (pred_doc.get("records") or [])[-8:]
    ]

    # 组装瘦身后的总表 Markdown
    out_lines: list[str] = [
        "# 概念与催化总表",
        "",
        *(top_quote_lines if top_quote_lines else [f"> 最后更新：{updated_date}"]),
        "",
        f"## {act_t or '活跃概念（有明确催化 + 盘面响应）'}",
        "",
        *_format_md_table(new_act_hdr, new_act_rows),
        "",
    ]
    if latest_note_md:
        # 仅保留最新 1 期周度摘要的核心前 4 段，完整版同步存入 weekly_notes 备查
        latest_date = weekly_notes[0][0]
        latest_arch_p = weekly_dir / f"weekly_{latest_date}.md"
        if not dry_run and (
            not latest_arch_p.is_file()
            or len(latest_note_md) > len(latest_arch_p.read_text(encoding="utf-8-sig"))
        ):
            atomic_write_text_safe(latest_arch_p, f"# 概念追踪周度判断完整版 · {latest_date}\n\n{latest_note_md}\n")
        paras = [p.strip() for p in re.split(r"\n>\s*\n|\n{2,}", latest_note_md) if p.strip()]
        compact_latest = "\n>\n".join(paras[:4])
        out_lines += [
            compact_latest,
            "",
            f"> 🗂 完整当期细节与历次历史周评已无损归档至 `_archive/weekly_notes/`（含 `{latest_date}` 及历史全部期次）。",
            "",
        ]

    out_lines += [
        "### 上周预测与验证节点核销台账",
        "",
        f"> 滚动统计：兑现 **{roll.get('hit', 0)}** / 证伪 **{roll.get('miss', 0)}** / 延期 **{roll.get('defer', 0)}** ｜ 闭环滚动胜率：**{wr_txt}**（持久化台账：`_data/prediction_ledger.json`）",
        "",
        *_format_md_table(["预测期", "核销期", "概念", "原定验证节点", "核销结论", "实盘证据"], pred_table_rows),
        "",
        f"## {wat_t or '观察池（AMV 主线口径，持续跟踪，等待催化激活）'}",
        "",
        *wat_intro,
        "",
        *_format_md_table(wat_hdr, new_wat_rows),
        "",
        *[ln for ln in wat_keep_tail if ln.strip()],
        "",
        f"## {chn_t or '产业链链位映射（异动归因用）'}",
        "",
        *chn_intro,
        "",
        *_format_md_table(chn_hdr, chn_rows),
        "",
        f"## {arc_t or '已归档（催化结束/轮动退潮）'}",
        "",
        *arc_intro,
        "",
        *_format_md_table(arc_hdr, new_arc_rows),
        "",
    ]

    new_master_text = "\n".join(out_lines).strip() + "\n"
    if not dry_run:
        atomic_write_text_safe(master_path, new_master_text)
        idx_files = sorted(p.name for p in weekly_dir.glob("*.md") if p.name != "INDEX.md")
        atomic_write_text_safe(
            weekly_dir / "INDEX.md",
            "# 概念追踪历史周评归档索引\n\n" + "\n".join(f"- [{fn}](./{fn})" for fn in idx_files) + "\n",
        )

    new_lines = len(new_master_text.splitlines())
    new_tokens = _count_tokens_est(new_master_text)
    return {
        "master_lines_before": orig_lines,
        "master_lines_after": new_lines,
        "master_tokens_before": orig_tokens,
        "master_tokens_after": new_tokens,
        "archived_weekly_files": sorted(set(archived_weekly_files)),
    }


def run_migration(
    concept_dir: Path,
    *,
    data_dir: Path | None = None,
    keep_recent_card_notes: int = 2,
    stale_by_slug: dict[str, int] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    cdir = Path(concept_dir).expanduser().resolve()
    with concept_process_lock(cdir / "_data", name="concept_migrate", timeout_s=15.0):
        backup_dir = None if dry_run else _backup_before_migration(cdir)
        m_res = migrate_master_md(cdir, stale_by_slug=stale_by_slug, dry_run=dry_run)
        c_res = migrate_concept_cards(cdir, keep_recent=keep_recent_card_notes, dry_run=dry_run)
        w_res = migrate_watchlist_state(cdir, data_dir=data_dir, dry_run=dry_run)
    return {
        "ok": True,
        "dry_run": dry_run,
        "backup_dir": backup_dir.as_posix() if backup_dir else "",
        **m_res,
        **c_res,
        **w_res,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="概念追踪冷热分离无损归档迁移脚本")
    ap.add_argument("--concept-dir", default="", help="概念追踪目录（缺省=<WS>/夏天-activity/概念追踪）")
    ap.add_argument("--keep-card-notes", type=int, default=2, help="概况.md §3 保留最新几期判断（默认 2）")
    ap.add_argument("--dry-run", action="store_true", help="仅统计迁移前后行数与 Token 降幅，不改动磁盘")
    args = ap.parse_args(list(argv) if argv is not None else None)

    ws = Path(ROOT.parents[1]).resolve()
    cdir = Path(args.concept_dir).expanduser().resolve() if args.concept_dir else (ws / "夏天-activity" / "概念追踪")
    res = run_migration(cdir, keep_recent_card_notes=args.keep_card_notes, dry_run=args.dry_run)
    m_drop = (1 - res["master_tokens_after"] / max(1, res["master_tokens_before"])) * 100
    c_drop = (1 - res["cards_tokens_after"] / max(1, res["cards_tokens_before"])) * 100
    print(
        f"[concept_migrate] OK dry_run={args.dry_run} "
        f"master={res['master_lines_before']}L→{res['master_lines_after']}L (tokens -{m_drop:.1f}%) "
        f"cards={res['cards_lines_before']}L→{res['cards_lines_after']}L (tokens -{c_drop:.1f}%) "
        f"watchlist={res['watchlist_before_count']}→{res['watchlist_after_count']} (purged={len(res['purged_zombies'])})"
    )
    if res["backup_dir"]:
        print(f"[concept_migrate] 迁移前完整备份：{res['backup_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

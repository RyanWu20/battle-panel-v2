# -*- coding: utf-8 -*-
"""app/core/ai_concept.py · 概念追踪（concept_master / concept_card）免 API Key 提示词与数据包组装模块。

独立小模块（严禁往 594 行的 app/core/ai_review.py 继续堆砌业务代码）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any

from app.core import paths
from tools.agent_bridge.policies import sanitize_concept_name

_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_COMPACT_MAX_BYTES = 15000


def _env_path(key: str, default: Path) -> Path:
    return Path(v).expanduser().resolve() if (v := os.environ.get(key)) else default


def _ws_dir() -> Path:
    return _env_path("PANEL_V2_WS", paths.WS)


def _data_dir() -> Path:
    return _env_path("PANEL_V2_DATA_DIR", paths.DATA_DIR)


def _concept_dir() -> Path:
    return _ws_dir() / "夏天-activity" / "概念追踪"


def _posix(p: Path | str) -> str:
    return Path(p).expanduser().resolve().as_posix()


def _trim_utf8_bytes(text: str, max_bytes: int = _COMPACT_MAX_BYTES) -> str:
    raw = str(text or "")
    if len(raw.encode("utf-8")) <= max_bytes:
        return raw
    note = "\n（数据包已按 15KB Token 上限紧凑裁剪）\n"
    budget = max(256, max_bytes - len(note.encode("utf-8")))
    cut = raw.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    if (nl := cut.rfind("\n")) > len(cut) // 2:
        cut = cut[:nl]
    return cut.rstrip() + note


def _norm_date(raw: str | None) -> tuple[str, str]:
    digits = "".join(ch for ch in str(raw or "").strip() if ch.isdigit())
    if len(digits) == 8:
        dt.datetime.strptime(digits, "%Y%m%d")
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}", digits
    panel = _data_dir() / "panel"
    for fn in ("all_a_latest.json", "sector_temp_latest.json", "amv_regime_latest.json"):
        p = panel / fn
        if p.is_file():
            try:
                doc = json.loads(p.read_text(encoding="utf-8-sig"))
                cand = "".join(ch for ch in str(doc.get("date") or doc.get("trade_date") or "") if ch.isdigit())
                if len(cand) == 8:
                    return f"{cand[:4]}-{cand[4:6]}-{cand[6:8]}", cand
            except (OSError, ValueError):
                continue
    today = dt.date.today()
    return today.strftime("%Y-%m-%d"), today.strftime("%Y%m%d")


def _load_skill_docs() -> tuple[str, str, str]:
    bp = paths.PANEL_V2_DIR / "examples" / "agent_skills" / "battle-panel"
    rd = lambda p: p.read_text(encoding="utf-8") if p.is_file() else ""
    return rd(bp / "SKILL.md"), rd(bp / "references" / "concept-tracker.md"), rd(bp / "references" / "concept-sop.md")


def _load_or_build_prep_report(ws: Path, dd: Path, cdir: Path, d8: str) -> dict[str, Any]:
    """优先复用 5 分钟内同交易日的新鲜预处理快照；否则只读内存 dry_run 生成简报。"""
    latest_p = cdir / "_data" / "concept_prep_latest.json"
    if latest_p.is_file():
        try:
            if (time.time() - latest_p.stat().st_mtime) < 300:
                doc = json.loads(latest_p.read_text(encoding="utf-8-sig"))
                if isinstance(doc, dict) and str(doc.get("effective_trade_date") or "") == d8 and doc.get("compact_md"):
                    return doc
        except (OSError, ValueError):
            pass
    try:
        from tools.concept.concept_prep import run_concept_prep  # noqa: PLC0415
        return run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date=d8, allow_date_mismatch=True, dry_run=True)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "effective_trade_date": d8,
            "compact_md": f"# 概念追踪基础环境提示（{d8}）\n\n- 确定性预处理暂不可用（{type(exc).__name__}: {exc}），请按现有底稿与本地数据增量维护。\n",
            "overlap_matrix": {"unique_stock_count": 0, "raw_stock_slots": 0, "dedup_broken_count": 0, "dedup_stale_count": 0},
            "active_metrics": [],
        }


def _list_available_concepts(cdir: Path) -> list[dict[str, str]]:
    from app.plugins.concept import source as _cs  # noqa: PLC0415
    _cs.reset_cache()
    idx = _cs.load_index(cdir)
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    if idx.get("ok"):
        for zone, arr in (("active", idx.get("active") or []), ("archived", idx.get("archived") or [])):
            for it in arr:
                slug = str(it.get("slug") or it.get("name") or "").strip()
                if slug and slug not in seen:
                    seen.add(slug)
                    items.append({"slug": slug, "name": str(it.get("name") or slug), "zone": zone, "stage": str(it.get("stage_short") or "已归档")})
    if cdir.is_dir():
        for p in sorted(cdir.glob("*/概况.md")):
            slug = p.parent.name
            if not slug.startswith("_") and slug not in seen:
                seen.add(slug)
                items.append({"slug": slug, "name": slug, "zone": "card", "stage": "独立卡片"})
    return items


def _build_card_slice_digest(rep: dict[str, Any], cname: str, card_file: Path) -> str:
    parts = [f"# 单概念概况卡数据包 · {cname}（数据日 {rep.get('effective_trade_date', '')}）", ""]
    hit = next(
        (m for m in [*(rep.get("active_metrics") or []), *(rep.get("archived_metrics") or [])] if m.get("slug") == cname or m.get("name") == cname),
        None,
    )
    if hit:
        f_pct = lambda v, nd=2: f"{float(v) * 100:+.{nd}f}%" if v is not None else "—"
        beta_s = f"{float(hit['beta_60d']):.2f}" if hit.get("beta_60d") is not None else "1.00"
        parts += [
            "## 1. 确定性量化切片（前复权 qfq · 880008 价格基准）",
            f"- 状态机：`{hit.get('stage_enum') or '—'}({hit.get('days_in_stage') or 1}d)` ｜ 参照板块：`{hit.get('sector_name') or hit.get('sector_code') or '—'}`（状态 `{hit.get('sector_state') or '—'}` · 250d拥挤分位 `{hit.get('board_share_pctl_250d') if hit.get('board_share_pctl_250d') is not None else '—'}%`）",
            f"- 池占全A成交：`{hit.get('pool_turnover_share_pct') if hit.get('pool_turnover_share_pct') is not None else '—'}%`（`{float(hit.get('pool_amount_yi') or 0.0):.2f}亿`） ｜ 破线/有效：`{hit.get('broken_count', 0)}/{hit.get('valid_count', 0)}` ｜ 陈旧/停牌：`{hit.get('stale_count', 0)}` 只",
            f"- 近5日收益：`{f_pct(hit.get('avg_ret_5d'))}` ｜ 扣 880008 β 超额(5d)：`{f_pct(hit.get('excess_5d_beta'))}`（β={beta_s}） ｜ 60d前高回撤/MDD：`{f_pct(hit.get('dd_from_high_60d'), 1)} / {f_pct(hit.get('mdd_60d'), 1)}`",
            f"- 当日涨停/跌停/炸板：`{hit.get('zt_count', 0)}/{hit.get('dt_count', 0)}/{hit.get('zb_count', 0)}`（最高 `{hit.get('max_ladder', 0)}` 板：{', '.join(hit.get('ladder_leaders') or []) or '无'}）",
        ]
    if card_file.is_file():
        old_md = card_file.read_text(encoding="utf-8-sig", errors="replace")
        parts += ["## 2. 当前现有概况.md 底稿（增量维护，§3 仅留最新 1–2 期）", "", old_md[:9000]]
    else:
        parts += ["## 2. 新建概念卡提示", "- 当前该概念尚无 `概况.md`，请严格按 `references/concept-sop.md` §5 标准模板新建。"]
    return _trim_utf8_bytes("\n".join(parts).strip() + "\n", _COMPACT_MAX_BYTES)


def build_concept_prompt_bundle(
    *,
    mode: str = "master",
    concept_name: str = "",
    date: str | None = None,
) -> dict[str, Any]:
    norm_mode = "card" if str(mode or "").strip().lower() in ("card", "concept_card") else "master"
    task_type = "concept_card" if norm_mode == "card" else "concept_master"
    target_dash, d8 = _norm_date(date)
    wd = _WEEKDAYS[dt.datetime.strptime(d8, "%Y%m%d").weekday()]
    ws, dd, cdir = _ws_dir(), _data_dir(), _concept_dir()
    concepts = _list_available_concepts(cdir)

    eff_cname = ""
    if norm_mode == "card":
        raw_cn = str(concept_name or "").strip() or (concepts[0]["slug"] if concepts else "新概念示例")
        eff_cname = sanitize_concept_name(raw_cn)
        out_file = cdir / eff_cname / "概况.md"
    else:
        out_file = cdir / "概念与催化总表.md"

    rep = _load_or_build_prep_report(ws, dd, cdir, d8)
    skill_md, tracker_md, sop_md = _load_skill_docs()
    skill_path = paths.PANEL_V2_DIR / "examples" / "agent_skills" / "battle-panel" / "SKILL.md"
    tracker_ref = skill_path.parent / "references" / "concept-tracker.md"
    sop_ref = skill_path.parent / "references" / "concept-sop.md"
    prep_script = paths.PANEL_V2_DIR / "tools" / "concept" / "concept_prep.py"

    digest = (
        _build_card_slice_digest(rep, eff_cname, out_file)
        if norm_mode == "card"
        else _trim_utf8_bytes(str(rep.get("compact_md") or ""), _COMPACT_MAX_BYTES)
    )
    ov = rep.get("overlap_matrix") or {}

    if norm_mode == "master":
        agent_prompt = (
            f"请更新 {target_dash}（{wd}）的 BattlePanel 概念追踪全量总表并写入工单 output/draft.md：\n"
            f"- 先运行确定性预处理：`python \"{_posix(prep_script)}\" --date {d8}` 并读取 `_data/concept_prep_{d8}.md`；\n"
            f"- 直读内置只读契约：`{_posix(tracker_ref)}` + `{_posix(sop_ref)}`；\n"
            f"- 基于工单 `input/baseline.md` 增量更新全部 4 张表（显式 `stage_enum` <=14字、下一验证节点 <=60字、观察池表头保留『多空』、核销上周预测台账、总表仅留最新 1 期摘要）。"
        )
        standalone_prompt = (
            f"请严格按下方 BattlePanel 唯一概念追踪契约，基于 {target_dash}（{wd}）预处理简报增量更新《概念与催化总表.md》：\n"
            f"- 保留四大分区表格与 `[概念名](./目录名/概况.md)` 链接；当前阶段采用显式状态机（发酵/主升/分歧/退潮/二波/归档 + 天数，<=14字），下一验证节点 <=60字。\n\n"
            f"【概念追踪权威契约】\n{tracker_md}\n\n---\n{digest}"
        )
    else:
        agent_prompt = (
            f"请更新或新建概念「{eff_cname}」的概况卡（数据日 {target_dash}）并写入工单 output/draft.md：\n"
            f"- 直读内置只读契约：`{_posix(tracker_ref)}` + `{_posix(sop_ref)}`；\n"
            f"- §3 仅保留最新 1–2 期判断，§4 新增催化强制标注发布日期、信源名称、URL/公告编号与信源级别（一手公告/官方文件/二手转述），§5 核心标的池分离中军与先锋并标注业务含金量。"
        )
        standalone_prompt = (
            f"请严格按下方 BattlePanel 单概念概况卡契约，基于 {target_dash}（{wd}）量化切片更新「{eff_cname}」的《概况.md》：\n"
            f"- 必须包含定位、产业链链位、当前阶段（仅留最新1–2期）、时间线（强制信源溯源）、核心标的池（分离容量中军/情绪先锋并标业务含金量）；保留首尾 `BP-RUN` 信封。\n\n"
            f"【概况卡标准模板与方法论】\n{sop_md}\n\n---\n{digest}"
        )

    return {
        "ok": True,
        "mode": norm_mode,
        "task_type": task_type,
        "allowed_tiers": [1, 2] if norm_mode == "master" else [1, 2, 3],
        "date": target_dash,
        "date8": str(rep.get("effective_trade_date") or d8),
        "weekday": wd,
        "concept_name": eff_cname,
        "output_file": _posix(out_file),
        "exists": out_file.is_file(),
        "concepts_list": concepts,
        "prep_summary": {
            "active_count": len(rep.get("active_metrics") or []),
            "unique_stocks": int(ov.get("unique_stock_count") or 0),
            "raw_slots": int(ov.get("raw_stock_slots") or 0),
            "dedup_broken": int(ov.get("dedup_broken_count") or 0),
            "dedup_stale": int(ov.get("dedup_stale_count") or 0),
        },
        "data_digest": digest,
        "digest_bytes": len(digest.encode("utf-8")),
        "agent_prompt": agent_prompt,
        "standalone_prompt": standalone_prompt,
        "skill_install_prompt": f"内置只读契约：`{_posix(skill_path)}` → `{_posix(tracker_ref)}` + `{_posix(sop_ref)}`",
        "skill_contract_md": f"{skill_md}\n\n---\n\n{tracker_md}\n\n---\n\n{sop_md}".strip(),
    }


def build_concept_run_prompt(task_type: str, tier: int, body: dict[str, Any]) -> tuple[str, str, str]:
    extra = str(body.get("extra_note") or body.get("user_prompt") or "").strip()
    date_raw = str(body.get("date") or "").strip()
    cname = str(body.get("concept_name") or body.get("target_id") or "").strip()
    mode = "card" if task_type == "concept_card" else "master"
    b = build_concept_prompt_bundle(mode=mode, concept_name=cname, date=date_raw or None)
    note_blk = f"\n\n【用户补充关注点】\n{extra}" if extra else ""
    target_id = b["concept_name"] if mode == "card" else "master"
    prompt = f"{b['standalone_prompt']}{note_blk}".strip() if tier == 3 else f"{b['agent_prompt']}\n\n【本次确定性预处理简报快照】\n{b['data_digest']}{note_blk}".strip()
    return b["date"], target_id, prompt

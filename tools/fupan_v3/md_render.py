# -*- coding: utf-8 -*-
"""fupan_v3/md_render.py · 内部权威复盘与微信公众号九节稿双端同源渲染器（<=450L）。"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Optional

from .config import _dash, _fmt_num, _fmt_pct
from .rules import ALERT_TYPE_CN
from .story_audit import STAGE_CN
from .text_clean import (
    MAX_ALERT_DRAFTS,
    _extract_complete_summary,
    _humanize_cn_text,
    _repair_bold_line,
    _sanitize_public,
    _split_balanced_clauses,
    _strip_4byte_emoji,
    parse_judgment_sections,
    repair_markdown_bold,
    validate_alert_drafts,
)

__all__ = [
    "MAX_ALERT_DRAFTS",
    "_extract_complete_summary",
    "_humanize_cn_text",
    "_resolve_wechat_title",
    "_sanitize_public",
    "_split_balanced_clauses",
    "_strip_4byte_emoji",
    "parse_judgment_sections",
    "render_internal_review",
    "render_wechat_draft",
    "repair_markdown_bold",
    "validate_alert_drafts",
]

_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_CN_Q_NUMS = ("一", "二", "三")
_DEFAULT_Q_TITLES = (
    "一、今天盘面看着热闹，钱的底色真变了吗？",
    "二、场内哪路钱在真干活，哪路在趁机撤？",
    "三、明天盯哪几把硬尺子，什么信号才算真转强？",
)


def _merge_colon_intros(items: List[str]) -> List[str]:
    merged, i = [], 0
    while i < len(items):
        cur = items[i].strip()
        if not cur:
            i += 1
        elif cur.endswith(("：", ":")) and i + 1 < len(items):
            merged.append(cur + items[i + 1].strip())
            i += 2
        else:
            merged.append(cur)
            i += 1
    return merged


def _format_kv_bullet(pt_clean: str, prefix: str = "- ") -> str:
    m = re.match(r"^([^，。；：]{2,22})[：:]\s*(.+)$", pt_clean)
    if m and (head := m.group(1).replace("**", "").strip()):
        return _repair_bold_line(f"{prefix}**{head}**：{m.group(2).strip()}")
    return _repair_bold_line(f"{prefix}{pt_clean}")


def _format_section_for_human(text: str, *, lead_label: str = "本节判断") -> str:
    s = _humanize_cn_text(str(text or "").strip())
    if not s:
        return ""
    if re.search(r"(?m)^\s*(?:[-*]|\d+\.|>|###\s|\|)\s*", s) or len(s) <= 110:
        return repair_markdown_bold(s)
    sents = _split_balanced_clauses(s, "。！？")
    if len(sents) < 2:
        return _repair_bold_line(f"> 💡 **{lead_label}**：{s}")
    raw_pts = _merge_colon_intros([seg.strip().rstrip("；;") for seg in _split_balanced_clauses("".join(sents[1:]).strip(), "。！？；") if seg.strip().rstrip("；;")])
    if len(raw_pts) > 8:
        raw_pts = raw_pts[:7] + ["；".join(raw_pts[7:])]
    bullets = [_format_kv_bullet(pt) for pt in raw_pts if pt.strip()]
    return "\n".join([_repair_bold_line(f"> 💡 **{lead_label}**：{sents[0]}"), *(["", *bullets] if bullets else [])])


def _format_tomorrow_watch_bullets(text: str, scenario_tree: Any = None) -> List[str]:
    out: List[str] = []
    if isinstance(scenario_tree, dict):
        for key, lb, star in (("base", "基准路径", "⭐ "), ("bull", "进攻转强路径", "⭐ "), ("bear", "防守退守路径", "")):
            node = scenario_tree.get(key)
            if isinstance(node, dict) and (node.get("trigger") or node.get("action")):
                trig = _humanize_cn_text(str(node.get("trigger") or "")).replace("**", "").strip()
                evo = _humanize_cn_text(str(node.get("evolution") or node.get("desc") or "")).replace("**", "").strip()
                act = _humanize_cn_text(str(node.get("action") or "")).replace("**", "").strip()
                seg = " → ".join(x for x in (f"触发：{trig}" if trig else "", evo, f"应对：{act}" if act else "") if x)
                out.append(_repair_bold_line(f"- {star}**{lb}**：{seg}"))
    s = _humanize_cn_text(str(text or "").strip())
    if not s:
        return out
    if re.search(r"(?m)^\s*[-*]\s+", s):
        return out + [_repair_bold_line(ln) for ln in s.splitlines() if ln.strip()]
    parts = _merge_colon_intros([p.strip().rstrip("；;") for p in _split_balanced_clauses(s, "。！？；") if p.strip()])
    if len(parts) <= 1:
        return out or [_repair_bold_line(f"- ⭐ **明日盯盘推演**：{s}")]
    if len(parts) > 6:
        parts = parts[:5] + ["；".join(parts[5:])]
    for idx, p in enumerate(parts, 1):
        if m_c := re.match(r"^([^，。；：]{2,18})[：:]\s*(.+)$", p):
            hd = m_c.group(1).replace("**", "").strip()
            star = "⭐ " if any(k in hd for k in ("基准", "偏强", "进攻", "开关", "核心", "重点")) else ""
            out.append(_repair_bold_line(f"- {star}**{hd}**：{m_c.group(2).strip()}"))
        elif not out:
            lb = "明日基准路径" if idx == 1 else ("转强确认条件" if any(k in p for k in ("偏强", "转强", "信号")) else "防守与纪律")
            out.append(_repair_bold_line(f"- {'⭐ ' if idx <= 2 else ''}**{lb}**：{p}"))
    return out


def _render_active_stories_internal(story_res: Optional[dict], pack: dict) -> List[str]:
    active = (story_res or {}).get("active") or ((pack.get("story_pack") or {}).get("active_snapshot")) or []
    if not active:
        return []
    lines = ["### 活跃故事台账与三层证伪雷达", ""]
    for st in active[:5]:
        st_cn = STAGE_CN.get(str(st.get("stage") or ""), "观察期")
        tr = st.get("falsify_triggers") or {}
        prog = _humanize_cn_text(str(st.get("latest_progress") or st.get("core_thesis") or "")).replace("**", "")
        thesis = _humanize_cn_text(str(st.get("core_thesis") or "")).replace("**", "")
        lines.append(_repair_bold_line(
            f"- **{st.get('name', '主线')}**（{st_cn} · 剩余考察 {st.get('ttl_left')} 天 · 证伪亮灯 {int(st.get('strike_count') or 0)}/3）："
            f"核心逻辑「{thesis}」；当日进展：{prog}。证伪红线——价格：{tr.get('price', '—')}｜资金：{tr.get('flow', '—')}｜逻辑：{tr.get('thesis', '—')}"
        ))
    return lines


def render_internal_review(
    d8: str, pack: dict, judg: Dict[str, str], ops: dict, ledger_res: dict, alert_drafts: List[dict], story_res: Optional[dict] = None,
) -> str:
    d_dash = _dash(d8)
    wd = _WEEKDAYS[dt.datetime.strptime(d8, "%Y%m%d").weekday()]
    short_title = str(ops.get("short_title") or "盘面复盘").strip()
    q1, q2, q3 = (_humanize_cn_text(judg.get(k) or "（待补）") for k in ("Q1", "Q2", "Q3"))
    one_line = _humanize_cn_text(str(ops.get("one_line") or judg.get("ONE_LINE") or _extract_complete_summary(q1, 72)).strip())
    km_raw = str(pack.get("key_metrics_line") or "**关键数**：—").lstrip("> ").strip()

    raw_three = ops.get("three_things")
    if isinstance(raw_three, list) and len(raw_three) >= 3 and all(str(x or "").strip() for x in raw_three[:3]):
        t1, t2, t3 = [_humanize_cn_text(str(x).replace("**", "").strip().rstrip("。；;")) for x in raw_three[:3]]
    else:
        t1, t2, t3 = _extract_complete_summary(q1, 68), _extract_complete_summary(q2, 68), _extract_complete_summary(q3, 68)
    tomorrow_dir = _humanize_cn_text(str(ops.get("tomorrow_dir") or _extract_complete_summary(judg.get("TOMORROW") or q3, 86)).replace("**", "").strip())

    lg_lines: List[str] = []
    added_ids, raw_adds = ledger_res.get("added") or [], ops.get("ledger_add") or []
    if added_ids:
        add_parts = []
        for idx, rid in enumerate(added_ids):
            it = raw_adds[idx] if idx < len(raw_adds) else {}
            cl, ts = _humanize_cn_text(str(it.get("claim") or "").strip()), _humanize_cn_text(str(it.get("test") or "").strip())
            add_parts.append(f"**{rid}** {cl}" + (f"（判据：{ts}）" if ts else ""))
        lg_lines.append("> **今日新挂**：" + "；".join(add_parts))
    ver_ids, raw_vers = ledger_res.get("verified") or [], ops.get("ledger_verify") or []
    if ver_ids:
        lg_lines.extend([">", f"> **昨日核销（{len(ver_ids)} 条）**"])
        for idx, rid in enumerate(ver_ids):
            it = raw_vers[idx] if idx < len(raw_vers) else {}
            st = str(it.get("status") or it.get("result") or "").lower()
            mark = "✅ 命中" if st == "hit" else ("❌ 未命中" if st == "miss" else "⚪ 作废")
            lg_lines.append(f"> - **{rid} → {mark}** {_humanize_cn_text(str(it.get('actual') or it.get('evidence') or '').strip())}")
    if not lg_lines:
        lg_lines.append("> **今日新挂**：今日无新挂台账。")

    lines = [
        f"# 日复盘 {d_dash}（{wd} · {short_title}）", "",
        f"> 数据时点：{d_dash} 收盘确定性快照（本地直读）",
        "> 口径：主线周期雷达 + 活跃故事证伪台账 + 当日板块攻防矩阵（前复权 · 红涨绿跌）", "",
        "## 三问作答（今日主线）", "", "| # | 今日的问题 | 核心回答 |", "|---|---|---|",
        f"| 1 | 今天是什么日子 | {q1.replace('|', '｜').replace(chr(10), ' ')} |",
        f"| 2 | 哪路钱在真干活 | {q2.replace('|', '｜').replace(chr(10), ' ')} |",
        f"| 3 | 明天盯什么底线 | {q3.replace('|', '｜').replace(chr(10), ' ')} |", "",
        *lg_lines, "", f"> 🎯 **一句话**：{one_line}", "", f"> 📌 **三件事**：①{t1}；②{t2}；③{t3}", "",
        f"> 🚨 **次日方向**：{tomorrow_dir}", "", "## 〇、市场全景", "", km_raw, "",
        f"- **情绪 250 日分位**：{_humanize_cn_text(pack.get('panic_line') or '—')}",
    ]
    if cal_line := ((pack.get("calendar_probe") or {}).get("summary_line") or ""):
        lines.append(f"- **日历与流动性窗口**：{_humanize_cn_text(cal_line)}")
    if ext_line := ((pack.get("ext_env") or {}).get("summary_line") or ""):
        lines.append(f"- **外围跨资产与短端资金**：{_humanize_cn_text(ext_line)}")
    if pack.get("guardrails"):
        lines.append("- **三大防呆硬标签**：" + " ｜ ".join(_humanize_cn_text(g) for g in pack["guardrails"]))
    if pack.get("slow_notes"):
        lines.append("- **慢变量观测**：" + " ｜ ".join(_humanize_cn_text(s) for s in pack["slow_notes"]))

    div_raw, misread_raw = judg.get("DIVERGENCES") or "", judg.get("MISREAD") or ""
    story_lines = _render_active_stories_internal(story_res, pack)
    lines.extend([
        "", _format_section_for_human(judg.get("CORE_CHANGE") or judg.get("MACRO") or "", lead_label="今日核心变量"),
        *(["", _format_section_for_human(div_raw, lead_label="盘面关键背离")] if div_raw.strip() else []),
        "", _humanize_cn_text(pack.get("section_02_md") or ""),
        "", _format_section_for_human(judg.get("FUNDS") or "", lead_label="资金三层拆解"),
        "", pack.get("section_03_md") or "", "", "## 一、主线雷达与今日攻防",
        *(["", *story_lines] if story_lines else []),
        "", _humanize_cn_text(pack.get("v3_summary_md") or ""), "", _humanize_cn_text(pack.get("matrix_md") or ""),
        "", _format_section_for_human(judg.get("MAINLINE") or "", lead_label="主线与攻防拆解"),
        *(["", _format_section_for_human(misread_raw, lead_label="常见误读纠偏")] if misread_raw.strip() else []),
        "", "## 二、消息面与认账检验", "", _format_section_for_human(judg.get("NEWS_PICK") or "今日无显著催化消息。", lead_label="消息定价拆解"),
        "", "## 三、上期判断核销与复盘反思", "", _format_section_for_human(judg.get("VERIFY") or "上期无到期或显著偏离判断。", lead_label="上期核销与反思"),
        "", "## 四、实战闸门、排雷与明日盯盘", "",
        f"- **总闸门与仓位指令**：{_humanize_cn_text(ops.get('gate_action') or '按模型闸门执行，不越线。')}",
        f"- **持仓与候选处置**：{_humanize_cn_text(ops.get('holdings_notes') or '空仓观察，严格等信号与主线共振。')}",
        *(_humanize_cn_text(ln) for ln in (pack.get("risk_qa_md") or "").splitlines() if ln.strip()),
        *_format_tomorrow_watch_bullets(judg.get("TOMORROW") or "", ops.get("scenario_tree")), "",
    ])
    if alert_drafts:
        lines.append("### 明日面板预警草案（已同步至面板预警台）")
        for a in alert_drafts:
            val_s = f"{a.get('value')} 点" if str(a["type"]).startswith("INDEX_PRICE") else str(a.get("value"))
            lines.append(f"- **{a['name']}（{a['code']}）** · {ALERT_TYPE_CN.get(a['type'], a['type'])} {val_s} · 有效期 {a['ttl_days']} 天 · {_humanize_cn_text(a['note'])}")
        lines.append("")
    return repair_markdown_bold("\n".join(lines).strip()) + "\n"


def _humanize_public_guardrail(raw: str) -> str:
    s = re.sub(r"\[左侧配置申购[·•]未达盘中护盘放量门槛[·•]禁判国家队护盘\]\s*", "宽基左侧申购与主力流出背离：", str(raw or "").strip())
    s = re.sub(r"\[⚠?虚正[·•]下跌换手分歧\]\s*", "下跌换手虚正警示：", s)
    s = re.sub(r"\[⚠?尾盘被动调仓[^\]]*\]\s*", "尾盘被动调仓失真警示：", s)
    s = re.sub(r"\[⚠?([^\]]+)\]", r"（\1）", re.sub(r"\s*→\s*\[⚠?([^\]]+)\]", r"，形成\1", s))
    s = s.replace("分钟判级=无", "盘中分钟共振为无（未达宽基托底资金盘中集中放量门槛）").replace("大额砸盘", "大额流出").replace("主力砸盘", "主力流出").replace("护盘", "托底")
    return _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(s))).strip()


def _highlight_wechat_inline(s: str) -> str:
    return re.sub(r"(?<!\*)(「[^」]{3,18}」)(?!\*)", r"**\1**", s)


def _render_wechat_block(text: str) -> str:
    s = _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(text))).strip()
    if not s:
        return ""
    out_blocks: List[str] = []
    for blk in re.split(r"\n\s*\n", s):
        if not (lines := [ln.rstrip() for ln in blk.strip().splitlines() if ln.strip()]):
            continue
        if any(re.match(r"^\s*(?:[-*•]|\d+\.|>|\||###\s)", ln) for ln in lines):
            out_blocks.append("\n".join(_repair_bold_line(_highlight_wechat_inline(ln)) for ln in lines))
            continue
        joined = " ".join(ln.strip() for ln in lines).strip()
        joined_h = _repair_bold_line(_highlight_wechat_inline(joined))
        sents = _split_balanced_clauses(joined_h, "。！？")
        if len(joined) > 155 and len(sents) >= 3:
            out_blocks.extend(_repair_bold_line("".join(sents[i : i + 2])) for i in range(0, len(sents), 2))
        else:
            out_blocks.append(joined_h)
    return "\n\n".join(out_blocks).strip()


def _normalize_q_title(idx: int, raw_title: str) -> str:
    t = re.sub(r"^#+\s*", "", _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(raw_title))).strip()).replace("**", "").strip("* ").strip()
    num = _CN_Q_NUMS[idx] if idx < len(_CN_Q_NUMS) else str(idx + 1)
    if not re.match(r"^(?:[一二三123][、.．\s])", t):
        t = f"{num}、{t}"
    return f"**{t if t.endswith(('？', '?')) else (t.rstrip('。：:；;') + '？')}**"


def _resolve_wechat_title(d_dash: str, ops: dict) -> str:
    raw_wt = re.sub(r"^(?:\d{1,2}-\d{1,2}\s*)?复盘[：:\s]*", "", _strip_4byte_emoji(_sanitize_public(ops.get("wechat_title") or "")).strip()).strip()
    if raw_wt:
        return raw_wt if 12 <= len(raw_wt) <= 28 else (_extract_complete_summary(raw_wt, 28) if len(raw_wt) > 28 else (f"{d_dash[5:]} {raw_wt}" if len(f"{d_dash[5:]} {raw_wt}") >= 12 else f"{d_dash[5:]} 盘面：{raw_wt}"))
    st = re.sub(r"^复盘[：:\s]*", "", _strip_4byte_emoji(_sanitize_public(ops.get("short_title") or "存量博弈与资金流向拆解")).strip()).strip()
    if 12 <= len(st) <= 28:
        return st
    cand = f"{d_dash[5:]}：{st}"
    return cand if 12 <= len(cand) <= 28 else ((f"{d_dash[5:]} 盘面观察：{st}")[:28] if len(cand) < 12 else _extract_complete_summary(st, 28))


def _render_seq5_mini_table(pack: dict) -> str:
    rows_asc = list(reversed((pack.get("seq5") or [])[:5]))
    if not rows_asc:
        return ""
    lines = ["**近 5 日情绪与量能序列**", "", "| 日期 | 上证 | 成交(亿) | 涨停 | 跌停 | 中位数 |", "|---|---:|---:|---:|---:|---:|"]
    for i, r in enumerate(rows_asc):
        d = str(r.get("date") or "")
        cells = [f"{d[4:6]}-{d[6:8]}" if len(d) == 8 else d, _fmt_num(r.get("sh_close"), 2), _fmt_num(r.get("amt_yi"), 0),
                 str(r.get("zt") if r.get("zt") is not None else "—"), str(r.get("dt") if r.get("dt") is not None else "—"), _fmt_pct(r.get("median_pct"), 2)]
        lines.append("| " + " | ".join([f"**{c}**" for c in cells] if i == len(rows_asc) - 1 else cells) + " |")
    return "\n".join(lines)


def _render_matrix_mini_table(pack: dict) -> str:
    rows = ((pack.get("v3_meta") or {}).get("matrix_rows") or [])[:8]
    if not rows:
        return ""
    return "\n".join([
        "| 阵营 | 板块 | 今日涨跌 | 今日 d1 | 主力净额(亿) |", "|---|---|---:|---:|---:|",
        *[f"| {_humanize_cn_text(r.get('bucket', '—'))} | {r.get('name', '—')} | {_fmt_pct(r.get('pct'), 2)} | {_fmt_num(r.get('d1'), 3, True)} | {_fmt_num(r.get('flow_yi'), 1, True)} |" for r in rows],
    ])


def render_wechat_draft(d8: str, pack: dict, judg: Dict[str, str], ops: dict, story_res: Optional[dict] = None) -> str:
    d_dash = _dash(d8)
    title = _resolve_wechat_title(d_dash, ops)
    hook_md = _render_wechat_block(judg.get("HOOK") or "")
    q1_raw = judg.get("Q1") or "市场缩量分歧，资金在高位与低位板块间加速切换。"
    q2_raw = judg.get("Q2") or "宽基配置盘与行业短线主力存在明显温差，局部低位方向承接更实。"
    q3_raw = judg.get("Q3") or "盯紧量能是否温和放大，以及逆势走强方向次日能否走出价量双正。"
    one_line = _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(judg.get("ONE_LINE") or "单日脉冲不构成动手理由，等市场自己走出价与份额的双重确认，永远不晚。"))).strip()

    raw_dig = _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(ops.get("digest") or ""))).strip()
    if 30 <= len(raw_dig) <= 70:
        digest = raw_dig
    elif 30 <= len(one_line) <= 70:
        digest = one_line
    else:
        c1 = _extract_complete_summary(_strip_4byte_emoji(_humanize_cn_text(_sanitize_public(q1_raw))), 34)
        c2 = _extract_complete_summary(_strip_4byte_emoji(_humanize_cn_text(_sanitize_public(q2_raw))), 30)
        cand_d = f"{c1}；{c2}。"
        digest = (_extract_complete_summary(c1, 66) + "。") if len(cand_d) > 70 else ((cand_d.rstrip("。") + "，拆清今日资金流向、真假背离与明日验证标尺。").strip() if len(cand_d) < 30 else cand_d)

    raw_qt = ops.get("q_titles") if isinstance(ops.get("q_titles"), list) else []
    q_heads = [_normalize_q_title(i, raw_qt[i] if i < len(raw_qt) and str(raw_qt[i] or "").strip() else _DEFAULT_Q_TITLES[i]) for i in range(3)]
    core_change = _render_wechat_block(judg.get("CORE_CHANGE") or judg.get("MACRO") or "指数涨跌只是表象，真正决定盘面性质的是存量筹码从哪条旧线撤出、又给哪条新线真正付了账。")
    if (panic_pub := _strip_4byte_emoji(_humanize_cn_text(_sanitize_public(pack.get("panic_line") or ""))).strip()) and "分位" not in core_change:
        core_change = f"{core_change}\n\n（当日情绪坐标：{panic_pub}。）"

    guard_items = [_humanize_public_guardrail(g) for g in (pack.get("guardrails") or [])[:3] if str(g or "").strip()]
    div_body = _render_wechat_block(judg.get("DIVERGENCES") or "") or ("\n\n".join(guard_items) if guard_items else "成交额与活跃市值、指数红绿与个股中位数、单日涨幅与份额日变之间的错位，是拆穿假突破的钥匙。")
    seq5_tbl = _render_seq5_mini_table(pack) if "|" not in div_body else ""
    main_body = _render_wechat_block(judg.get("MAINLINE") or "高位拥挤方向一遇风吹草动就容易分歧兑现，低位首日点火的板块也必须拿到次日价与份额的双正接力才算立住。")
    mat_tbl = _render_matrix_mini_table(pack) if "|" not in main_body else ""
    misread_md = _render_wechat_block(judg.get("MISREAD") or "") or (
        ("最容易踩坑的流行读法，就是只看单一维度的表面热闹：" + "；".join(guard_items) + "。价格收红与份额走扩缺一不可。")
        if guard_items else "盘面分歧期最常见的两个误区：一是把缩量抛压暂歇当成增量反转，二是把下跌放量换手带来的虚正份额当成资金低吸。"
    )

    sections: List[str] = [f"# {title}", "", f"> 摘要：{digest}", "", *([hook_md, ""] if hook_md else []),
        "## 今日三问", "", q_heads[0], "", _render_wechat_block(q1_raw), "", q_heads[1], "", _render_wechat_block(q2_raw), "", q_heads[2], "", _render_wechat_block(q3_raw), "",
        "## 一、今天真正变了的一件事", "", core_change, "",
        "## 二、资金主体三层：谁在动手", "", _render_wechat_block(judg.get("FUNDS") or "把宽基份额、两融余额与主力散户四档拆开对照：左侧申购只代表方向，盘中放量才代表身份。"), "",
        "## 三、三个背离", "", f"{div_body}\n\n{seq5_tbl}".strip() if seq5_tbl else div_body, "",
        "## 四、主线雷达与今日攻防", "", f"{main_body}\n\n{mat_tbl}".strip() if mat_tbl else main_body, "",
        "## 五、消息面：今天在定价什么", "", _render_wechat_block(judg.get("NEWS_PICK") or "消息满天飞的日子里只看一件事：收盘后哪条消息真有主力拿钱认账，哪条只是借高开把筹码倒给散户。"), "",
        "## 六、两个被误读的方向", "", misread_md, "",
        "## 七、昨天我判错的一件事", "", _render_wechat_block(judg.get("VERIFY") or "交易做的是大概率验证，判对的部分归功于守住客观尺子，判偏的部分如实复盘错在时序还是情绪。"), "",
        "## 八、明天盯什么", "", _render_wechat_block(judg.get("TOMORROW") or "明天只盯天然二元的硬条件：核心方向能否保持涨幅与份额日变双正，活跃市值与十日均线缺口是在收敛还是继续走阔。"), "",
        "---", "", f"**纪律**：{one_line}", "", "> 本文为个人盘面记录，不构成投资建议。市场有风险，决策须自负。",
    ]
    return repair_markdown_bold("\n".join(sections).strip()) + "\n"

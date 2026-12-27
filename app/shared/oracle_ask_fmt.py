# -*- coding: utf-8 -*-
"""纯函数客观信号卡（SignalCard）拼装与零越权数据包信封（零 IO、零网络、零人设劫持）。"""
from __future__ import annotations

import json
from typing import Any

MAX_STOCK_CTX_CHARS, MAX_HISTORY_MSGS, MAX_HISTORY_CHARS, MAX_CLIENT_CTX_CHARS = 4200, 1, 1200, 3000

LIVE_CONTEXT_NOTE = (
    "以下为作战面板提供的本地前复权客观快照（该卡片已在用户界面展示，请勿简单复述原始数字）。"
    "请完全发挥你自身的分析体系给出增量判断；若问题涉及快照未覆盖的财报细节、产业链、同行对比或最新公告，请自由调用你的工具或知识库补充核实（未核实的数据请勿编造）。"
)
GLOBAL_SAFETY_PREAMBLE = LIVE_CONTEXT_NOTE


def build_replay_context_note(asof: str = "") -> str:
    d_txt = str(asof or "").strip() or "当前回放截面"
    return (
        f"【历史回放防未来提示】当前处于历史回放截面（截至 {d_txt}），以下为截至该时点的前复权客观快照（界面已展示，请勿简单复述原始数字）。"
        f"请按你的分析体系给出增量判断，严禁引用或检索 {d_txt} 之后的未来行情、财报与新闻。"
    )


BUILTIN_PROMPTS: list[dict[str, Any]] = [
    {"id": "stock_quick", "scope": "stock", "title": "盘面博弈与关键位", "default": True, "requires_holding": False, "max_tokens": 1600,
     "instruction": "结合快照评判当前多空分歧、关键攻防位置与赔率性价比，指出最容易踩坑的盲点。"},
    {"id": "stock_fund", "scope": "stock", "title": "拆解基本面与财务", "default": False, "requires_holding": False, "max_tokens": 2048,
     "instruction": "拆解这家公司的主营业务护城河、最新财报质量（营收利润、现金流、资产负债与大股东动向）及估值性价比，并与当前股价位置交叉印证。"},
    {"id": "stock_risk", "scope": "stock", "title": "排雷与潜在风险", "default": False, "requires_holding": False, "max_tokens": 1600,
     "instruction": "重点排查该标的在财务隐患、解禁减持、估值拥挤度、异动毒性或技术破位上的潜在风险点与规避条件。"},
    {"id": "stock_holding", "scope": "stock", "title": "持仓应对策略", "default": False, "requires_holding": True, "max_tokens": 1600,
     "instruction": "结合我的持仓情况、当前盘面结构与基本面底色，给出客观的去留评估、关键观察价位与风险底线。"},
    {"id": "stock_deep", "scope": "stock", "title": "综合深度诊断", "default": False, "requires_holding": False, "max_tokens": 2048,
     "instruction": "从主营与财务底色、板块与资金身位、技术结构与赔率三个维度，对当前标的做一次有增量的综合诊断。"},
    {"id": "sector_quick", "scope": "sector", "title": "主线持续性与成色", "default": True, "requires_holding": False, "max_tokens": 1600,
     "instruction": "结合快照与产业逻辑，评估该板块主线持续性、资金真实度（含下跌日虚正换手排查）、龙头中军分化及退潮风险。"},
    {"id": "sector_leader", "scope": "sector", "title": "龙头与中军梯队", "default": False, "requires_holding": False, "max_tokens": 1600,
     "instruction": "梳理该板块核心领涨龙头、容量中军与后排跟风的分化特征及当前参与性价比。"},
    {"id": "news_impact", "scope": "news", "title": "实质影响与持续性", "default": True, "requires_holding": False, "max_tokens": 1600,
     "instruction": "评估这条快讯的实质含金量与持续性（真催化还是情绪噪音）、关联标的受益或受损逻辑及后续盘面验证点。"},
    {"id": "news_chain", "scope": "news", "title": "受益链与预期差", "default": False, "requires_holding": False, "max_tokens": 1600,
     "instruction": "梳理这条快讯传导的产业链上下游受益与受损环节、市场当前预期差与后续跟踪指标。"},
]
PROMPT_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in BUILTIN_PROMPTS}


def pick_prompt(scope: str, prompt_id: str) -> dict[str, Any]:
    p = PROMPT_BY_ID.get(prompt_id)
    if p and p["scope"] == scope:
        return p
    return next((x for x in BUILTIN_PROMPTS if x["scope"] == scope and x.get("default")), BUILTIN_PROMPTS[0])


def pack_oracle_ctx(
    scope: str, label: str, facts: dict[str, Any], entities: list[dict[str, Any]],
    degraded: list[str], cards: list[dict[str, str]] | None = None, *,
    in_replay: bool = False, asof: str = "",
) -> dict[str, Any]:
    c_list = list(cards or ())
    if c_list:
        card_blk = "\n".join(f"- [{c['tier']} {c['title']}｜{c['badge']}] {c['summary_line']}" for c in c_list)
        sec_nm = (facts.get("sector_mainline") or {}).get("sector") or facts.get("name") or "—"
        head = f"标的: {label}｜代码: {facts.get('code') or ''}｜板块: {sec_nm}\n{card_blk}"
        upos = facts.get("user_position") or {}
        s_txt = (head + (f"\n持仓上下文: {json.dumps(upos, ensure_ascii=False)}" if upos.get("is_holding") else ""))[:MAX_STOCK_CTX_CHARS]
    else:
        s_txt = json.dumps(facts, ensure_ascii=False)[:MAX_STOCK_CTX_CHARS]
    return {
        "ok": True, "scope": scope, "target_label": label, "facts": facts, "cards": c_list,
        "summary_text": s_txt, "entities": entities, "degraded_sources": degraded,
        "in_replay": bool(in_replay), "asof": str(asof or ""),
    }


def merge_stock_cards(
    deck_cards: list[dict[str, Any]], *, amv_date: str, amv_st: str, cap_v: Any,
    sec_name: str, v3_grade: str, kline_summary: dict[str, Any], sc: dict[str, Any],
    dna_summary: dict[str, Any], is_hold: bool, cost_p: Any, news_list: list[dict[str, Any]],
    stk_name: str = "",
) -> list[dict[str, str]]:
    cards = [dict(c) for c in (deck_cards or ())]
    if cards:
        if amv_st != "—":
            c0 = cards[0]
            bear = "空" in amv_st or "退" in amv_st
            c0.update(badge=f"{amv_st}" + (f"·上限{cap_v}%" if cap_v is not None else ""), tone="down" if bear else ("up" if "多" in amv_st else "neutral"))
            if "AMV体制: —" in c0["summary_line"]:
                c0["summary_line"] = c0["summary_line"].replace("AMV体制: —", f"AMV体制: {amv_st}" + (f"（总仓上限 {cap_v}%）" if cap_v is not None else ""))
        if sec_name and "未归类" in cards[1]["summary_line"]:
            cards[1].update(badge=f"主线 {v3_grade or '—'}级", summary_line=f"板块: {sec_name}（主线{v3_grade or '—'}级）")
        if is_hold and cost_p and "持仓成本" not in cards[-1]["summary_line"]:
            cards[-1]["summary_line"] += f"｜持仓成本 {cost_p}"
    else:
        r3_v = sc.get("dna_r3_tox") if sc.get("dna_r3_tox") is not None else dna_summary.get("r3_tox")
        cards = [
            {"id": "market_gate", "tier": "T2", "title": "大盘与仓位门控", "badge": f"{amv_st}" + (f"·{cap_v}%" if cap_v is not None else ""), "tone": "up" if "多" in amv_st else ("down" if "空" in amv_st else "neutral"), "summary_line": f"{amv_date or '最新'}｜AMV体制: {amv_st}｜总仓上限: {cap_v if cap_v is not None else '—'}%"},
            {"id": "sector_rank", "tier": "T1", "title": "板块身位与分位", "badge": f"主线 {v3_grade or '—'}级", "tone": "up" if v3_grade in ("S", "A") else "neutral", "summary_line": f"所属板块: {sec_name or '—'}（主线 {v3_grade or '—'}级）"},
            {"id": "skeleton_res", "tier": "T1", "title": "量价与均线位置", "badge": f"收 {kline_summary.get('close', '—')}", "tone": "neutral", "summary_line": f"最新收盘: {kline_summary.get('close', '—')}（当日 {kline_summary.get('pct', '—')}% / 5日 {kline_summary.get('chg_5d_pct', '—')}%）｜MA5 {kline_summary.get('ma5', '—')} / MA20 {kline_summary.get('ma20', '—')}"},
            {"id": "inst_risk", "tier": "T3", "title": "基本面与机构底牌", "badge": f"评分 {sc.get('grade') or '—'}", "tone": "down" if (r3_v is not None and float(r3_v) >= 0.8) else "neutral", "summary_line": f"综合评分: {sc.get('score') or '—'}({sc.get('grade') or '—'})｜DNA毒性: {r3_v if r3_v is not None else '—'}" + (f"｜持仓成本: {cost_p}" if is_hold and cost_p else "")},
        ]
    u_rank = {"U1": 0, "U2": 1, "U3": 2}
    u12 = [n for n in news_list if str(n.get("usability") or "") in u_rank] or [n for n in news_list if not str(n.get("usability") or "").startswith(("U4", "U5"))][:2]
    nm_key = str(stk_name or "").strip()
    if nm_key and len(u12) > 1:
        u12 = sorted(u12, key=lambda n: (0 if nm_key in str(n.get("title") or "") else 1, u_rank.get(str(n.get("usability") or ""), 9)))
    cards.append({
        "id": "catalyst_check", "tier": "T4", "title": "事件催化核验",
        "badge": f"{len(u12)}条相关事件" if u12 else "无硬催化",
        "tone": "accent" if any(n.get("usability") == "U1" for n in u12) else "neutral",
        "summary_line": "；".join(f"[{n.get('usability') or '快讯'} {n.get('time')}] {n['title'][:44]}" for n in u12[:2]) if u12 else "近14日无U1–U3高权重事件（以量价结构与基本面为主）",
    })
    return cards


def build_sector_cards(code: str, sec_name: str, sec_info: dict[str, Any], amv: dict[str, Any]) -> list[dict[str, str]]:
    pct, d1, grd = sec_info.get("pct"), sec_info.get("d1"), str(sec_info.get("grade") or "—")
    trap = bool(pct is not None and float(pct) < 0 and d1 is not None and float(d1) > 0)
    return [
        {"id": "sec_main", "tier": "T1", "title": "板块主线与虚正排查", "badge": "⚠虚正陷阱" if trap else f"主线 {grd}级", "tone": "warn" if trap else ("up" if grd in ("S", "A") else "neutral"),
         "summary_line": f"{sec_name}({code})｜主线等级: {grd}｜涨跌幅: {pct if pct is not None else '—'}%｜份额变化 d1: {d1 if d1 is not None else '—'}" + ("｜⚠下跌日d1>0虚正换手陷阱" if trap else "")},
        {"id": "mkt_amv", "tier": "T2", "title": "大盘AMV环境", "badge": str(amv.get("state") or amv.get("regime") or "—"), "tone": "neutral",
         "summary_line": f"{amv.get('date') or '最新'}｜大盘体制: {amv.get('state') or amv.get('regime') or '—'}（AMV涨跌 {amv.get('pct', '—')}%）"},
    ]


def assemble_ask_messages(scope: str, prompt_spec: dict[str, Any], ctx: dict[str, Any], body: dict[str, Any]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    extra_ctx_str = ""
    if (client_ctx := body.get("client_ctx")) is not None:
        raw_cc = json.dumps(client_ctx, ensure_ascii=False)
        if len(raw_cc) > MAX_CLIENT_CTX_CHARS:
            raise ValueError(f"client_ctx 超过 {MAX_CLIENT_CTX_CHARS} 字符上限")
        extra_ctx_str = f"\n\n【补充视图上下文】\n{raw_cc}"

    in_rep = bool(ctx.get("in_replay"))
    note = build_replay_context_note(str(ctx.get("asof") or "")) if in_rep else LIVE_CONTEXT_NOTE
    user_query = str(body.get("user_query") or "").strip()[:1000]
    question = user_query or str(prompt_spec.get("instruction") or "请结合以上客观快照与你的分析体系，直接给出有增量的核心判断与风险点。")
    prompt_title = "自定义提问" if user_query else str(prompt_spec.get("title") or "AI 分析")

    full_prompt = (
        f"【作战面板前复权客观快照】\n{ctx['summary_text']}{extra_ctx_str}\n\n"
        f"【说明】{note}\n\n"
        f"【问题】\n{question}"
    )
    messages: list[dict[str, str]] = [{"role": "user", "content": full_prompt}]
    return messages, {
        "scope": scope, "prompt_id": prompt_spec["id"], "prompt_title": prompt_title,
        "question_text": question, "in_replay": in_rep,
        "max_tokens": int(prompt_spec.get("max_tokens") or 1600), "target_label": ctx["target_label"],
        "cards": ctx.get("cards") or [], "entities": ctx["entities"], "degraded_sources": ctx["degraded_sources"],
        "context_chars": len(ctx["summary_text"]), "snapshot_preview": ctx["summary_text"],
        "copy_prompt": full_prompt,
    }

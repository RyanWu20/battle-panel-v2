# -*- coding: utf-8 -*-
"""纯函数先知信号卡（SignalCard）拼装与随手问提示词契约（零 IO、零网络、零副作用）。"""
from __future__ import annotations

import json
from typing import Any

MAX_STOCK_CTX_CHARS, MAX_HISTORY_MSGS, MAX_HISTORY_CHARS, MAX_CLIENT_CTX_CHARS = 4000, 6, 2500, 3000

GLOBAL_SAFETY_PREAMBLE = (
    "你是严谨务实的 A 股买方实战投研助手，严格基于下方作战面板提供的只读确定性信号卡（SignalCard）与事实快照回答。\n"
    "【不可违背铁律】\n"
    "1. 证据优先级：T1（真金白银量价/骨架/共振/赔率）> T2（板块拥挤分位/筹码峰/大盘门控）> T3（机构底牌/评分/解禁排雷）> T4（新闻快讯，仅核实催化事件，绝不凌驾于 T1 破位之上）。\n"
    "2. 算术禁令：所有价格、涨跌幅、目标位、防守位与赔率均已由 Python 代码算好，必须原样引述卡片数字，严禁自行心算改写或脑补缺失项（缺失一律写 `—`）。\n"
    "3. 分歧即核心产出：绝不搞模棱两可的多数派投票；当不同层级信号打架时，直接点明谁与谁冲突、哪个周期级别占主导。\n"
    "4. 强制可证伪：每次判断必须给出盘中可观测的「证伪触发器」（具体跌破/放量何处则当前剧本立即作废），不输出英文内部枚举名；文末仅附一句：以上基于面板快照分析，不构成投资建议。"
)

BUILTIN_PROMPTS: list[dict[str, Any]] = [
    {"id": "stock_quick", "scope": "stock", "title": "⚡ 闪电定调", "default": True, "requires_holding": False, "max_tokens": 800,
     "instruction": "在 240 字内严格按 4 行输出实战定调（原样引述信号卡数值，禁心算、禁汤水套话）：\n1) **剧本定性**：买点试错 / 持仓锁盈 / 观望避险 / 反抽离场（明确倾向）；\n2) **共振与分歧**：点明同向共振项，以及当前最尖锐的跨层信号打架（分歧在哪）；\n3) **攻防锚点与赔率**：引述上方目标/压力位、下方防守锚点及客观 R 倍数赔率；\n4) **证伪触发器**：写死 1–2 条可观测的逻辑作废红线（如跌破某具体价位或板块退潮信号）。"},
    {"id": "stock_deep", "scope": "stock", "title": "📊 深度诊断", "default": False, "requires_holding": False, "max_tokens": 2048,
     "instruction": "按 4 个小节给出紧凑深度诊断：\n1) **骨架体制与跨维共振**（结合快慢双轨/箱体通道、共振位与筹码主峰）；\n2) **板块身位与大盘门控**（结合主线等级、60日拥挤分位与虚正换手排查）；\n3) **机构底牌与排雷核验**（结合机构/国家队/牛散标签、DNA 毒性、解禁与 T4 快讯催化）；\n4) **量度空间与可证伪剧本**（明确进攻确认条件、部分止盈锚点与破位证伪红线）。"},
    {"id": "stock_risk", "scope": "stock", "title": "🚨 排雷与异动归因", "default": False, "requires_holding": False, "max_tokens": 1200,
     "instruction": "重点做排雷与异动归因：交叉核对 DNA 恶庄毒性、大额解禁、筹码高位发散、板块高分位拥挤或下跌日虚正换手陷阱，结合近 7 日快讯判断催化真伪，最后给出风险等级（低/中/高）与规避红线。"},
    {"id": "stock_holding", "scope": "stock", "title": "🛡 持仓处置剧本", "default": False, "requires_holding": True, "max_tokens": 1400,
     "instruction": "结合用户持仓成本/浮盈亏、大盘 AMV 总仓上限、个股骨架慢轨与量度目标位，严格按「持有底气与分歧 / 分批锁盈锚点 / 破位证伪止损线」三段给出条件剧本，严禁替用户直接下单。"},
    {"id": "sector_quick", "scope": "sector", "title": "🧭 板块主线与虚正体检", "default": True, "requires_holding": False, "max_tokens": 1200,
     "instruction": "评估该板块当前主线成色（S/A/B/C/D）、资金流向与持续性，特别排查是否存在「下跌日 d1>0 虚正换手陷阱」，并指出龙头/中军特征与退潮证伪信号。"},
    {"id": "news_impact", "scope": "news", "title": "⚡ 快讯影响分析", "default": True, "requires_holding": False, "max_tokens": 1400,
     "instruction": "按 4 点快速拆解这条快讯：\n1) **性质与持续性**：一次性脉冲 / 短线波段 / 中期催化及理由；\n2) **与我相关**：优先点评命中的用户持仓或自选标的（未命中则一句话带过）；\n3) **受益与受损方向**：列明产业链环节及快照中核验过的个股；\n4) **盘面认账证伪点**：接下来 30 分钟或次日竞价看什么确认资金真认账或证伪兑现。"},
    {"id": "news_chain", "scope": "news", "title": "🔗 受益链与预期差", "default": False, "requires_holding": False, "max_tokens": 1500,
     "instruction": "拆解这条快讯的上中下游受益/受损链条，分析市场已定价部分与潜在预期差（新催化首日还是既有逻辑兑现），给出后续跟踪验证指标。"},
]
PROMPT_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in BUILTIN_PROMPTS}


def pick_prompt(scope: str, prompt_id: str) -> dict[str, Any]:
    return PROMPT_BY_ID.get(prompt_id) or next((p for p in BUILTIN_PROMPTS if p["scope"] == scope and p.get("default")), BUILTIN_PROMPTS[0])


def pack_oracle_ctx(scope: str, label: str, facts: dict[str, Any], entities: list[dict[str, Any]], degraded: list[str], cards: list[dict[str, str]] | None = None) -> dict[str, Any]:
    c_list = list(cards or ())
    if c_list:
        card_blk = "\n".join(f"- [{c['tier']} {c['title']}｜{c['badge']}] {c['summary_line']}" for c in c_list)
        sec_nm = (facts.get("sector_mainline") or {}).get("sector") or facts.get("name") or "—"
        head = f"标的: {label}｜代码: {facts.get('code') or ''}｜板块: {sec_nm}\n{card_blk}"
        upos = facts.get("user_position") or {}
        s_txt = (head + (f"\n持仓上下文: {json.dumps(upos, ensure_ascii=False)}" if upos.get("is_holding") else ""))[:MAX_STOCK_CTX_CHARS]
    else:
        s_txt = json.dumps(facts, ensure_ascii=False)[:MAX_STOCK_CTX_CHARS]
    return {"ok": True, "scope": scope, "target_label": label, "facts": facts, "cards": c_list, "summary_text": s_txt, "entities": entities, "degraded_sources": degraded}


def merge_stock_cards(
    deck_cards: list[dict[str, Any]], *, amv_date: str, amv_st: str, cap_v: Any,
    sec_name: str, v3_grade: str, kline_summary: dict[str, Any], sc: dict[str, Any],
    dna_summary: dict[str, Any], is_hold: bool, cost_p: Any, news_list: list[dict[str, Any]],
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
            {"id": "inst_risk", "tier": "T3", "title": "评分与排雷底牌", "badge": f"评分 {sc.get('grade') or '—'}", "tone": "down" if (r3_v is not None and float(r3_v) >= 0.8) else "neutral", "summary_line": f"综合评分: {sc.get('score') or '—'}({sc.get('grade') or '—'})｜DNA毒性: {r3_v if r3_v is not None else '—'}" + (f"｜持仓成本: {cost_p}" if is_hold and cost_p else "")},
        ]
    u12 = [n for n in news_list if str(n.get("usability") or "") in ("U1", "U2", "U3")] or [n for n in news_list if not str(n.get("usability") or "").startswith(("U4", "U5"))][:2]
    cards.append({
        "id": "catalyst_check", "tier": "T4", "title": "事件催化核验",
        "badge": f"{len(u12)}条有效催化" if u12 else "无硬催化",
        "tone": "accent" if any(n.get("usability") == "U1" for n in u12) else "neutral",
        "summary_line": ("；".join(f"[{n.get('usability') or '快讯'} {n.get('time')}] {n['title'][:42]}" for n in u12[:2]) + "（仅核实催化，不覆盖T1量价）") if u12 else "近14日无U1–U3高权重催化（当前纯由量价骨架与资金驱动）",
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
        extra_ctx_str = f"\n\n【前端补充视图上下文】\n{raw_cc}"

    sys_prompt = f"{GLOBAL_SAFETY_PREAMBLE}\n\n【本次分析任务：{prompt_spec['title']}】\n{prompt_spec['instruction']}"
    first_user = f"【作战面板确定性信号卡与事实快照】\n{ctx['summary_text']}{extra_ctx_str}"
    user_query, history_raw = str(body.get("user_query") or "").strip(), body.get("history")
    messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]

    if isinstance(history_raw, list) and history_raw:
        messages.append({"role": "user", "content": first_user})
        used = 0
        for item in history_raw[-MAX_HISTORY_MSGS:]:
            if isinstance(item, dict) and (role := str(item.get("role") or "").strip()) in ("user", "assistant") and (content := str(item.get("content") or "").strip()) and (remain := MAX_HISTORY_CHARS - used) > 0:
                chunk = content[:remain]
                messages.append({"role": role, "content": chunk})
                used += len(chunk)
        if user_query:
            messages.append({"role": "user", "content": user_query[:1000]})
    else:
        messages.append({"role": "user", "content": first_user + (f"\n\n【用户补充提问】\n{user_query[:1000]}" if user_query else "\n\n请直接按任务要求输出分析。")})

    return messages, {
        "scope": scope, "prompt_id": prompt_spec["id"], "prompt_title": prompt_spec["title"],
        "max_tokens": int(prompt_spec.get("max_tokens") or 1600), "target_label": ctx["target_label"],
        "cards": ctx.get("cards") or [], "entities": ctx["entities"], "degraded_sources": ctx["degraded_sources"],
        "context_chars": len(ctx["summary_text"]), "snapshot_preview": ctx["summary_text"],
        "copy_prompt": f"{sys_prompt}\n\n---\n\n{first_user}" + (f"\n\n补充问题：{user_query}" if user_query else ""),
    }

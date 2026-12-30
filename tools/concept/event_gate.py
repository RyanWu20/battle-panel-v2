# -*- coding: utf-8 -*-
"""tools/concept/event_gate.py · 概念事件时间轴硬准入闸门（去重同源快讯、拒收旧闻翻炒、四维硬节点与生命周期对齐）。"""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.agent_bridge._common import AgentBridgeError
from tools.concept.concept_consts import (
    EVENT_FOLD_LEVELS,
    EVENT_HARD_LEVELS,
    EVENT_HARD_SOURCE_TIERS,
    EVENT_IMPACT_DOMAINS,
    EVENT_NODE_TYPES,
    EVENT_SELF_CITATION_TOKENS,
    PROVENANCE_TIER_ENUMS,
    STAGE_ENUMS,
)

_DAY_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_FLEX_DAY_RE = re.compile(r"(?<!\d)(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?!\d)")
_CN_MD_RE = re.compile(r"(?<!\d)(\d{1,2})月(\d{1,2})日")
_URL_RE = re.compile(r"https?://[^\s)）》\]`\"']+", re.I)
_DUMMY_URL_RE = re.compile(r"https?://(?:www\.)?(?:example\.(?:com|org|net)|localhost|127\.0\.0\.1)\b", re.I)
_DOC_NO_RE = re.compile(
    r"(?:公告(?:编号)?[：:\s]*[A-Za-z0-9\-〔〕\[\]【】]{4,}号?|(?:临|文号|证监|工信|国办|发改|财税)\s*[〔\[\(【]?20\d{2}[〕\]\)】\-][0-9A-Za-z\-]{1,8}号?|〔20\d{2}〕\s*\d{1,6}\s*号)"
)
_OFFICIAL_ISSUER_RE = re.compile(
    r"(?<![非假伪])(?:国务院|发改委|工信部|财政部|商务部|证监会|上交所|深交所|北交所|交易所|央行|人民银行|国家能源局|国资委|科技部|药监局|住建部|巨潮资讯|FCC|BIS|FDA|官微|官网)"
)
_DENIAL_SOURCE_RE = re.compile(r"(?:非官网|非官方|未证实|未获证实|辟谣|传言|传闻|群聊|截图)")
_ROUTINE_MARKET_RE = re.compile(
    r"(?:破线\s*\d+\s*/\s*\d+|均\s*vs\s*60|60日线|归档复检|常规周更|缩量震荡|随大盘回调|个股普跌|情绪观望)"
)
_EXTERNAL_FACT_HINT_RE = re.compile(
    r"(?:公告|中标|定点|合同|订单|扩产|投产|停产|提价|涨价|报价|集采|征求意见|通知|法案|禁令|制裁|许可|获批|临床|流片|送样|量产|切换为|晋升|归档)"
)
_BOILERPLATE_REASON_RE = re.compile(r"^(?:利好(?:板块|概念)?|持续关注|市场关注|情绪回暖|常规跟踪|待观察|催化落地)[。！!.\s]*$")
_NORM_CHARS_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")
_NUM_TOK_RE = re.compile(r"\d+(?:\.\d+)?%?")
_STOCK_CODE_RE = re.compile(r"\b\d{6}(?:\.(?:SH|SZ|BJ|TI))?\b", re.I)


def _parse_day(raw: Any) -> dt.date | None:
    s = str(raw or "").strip()
    if len(s) >= 10 and _DAY_RE.match(s[:10]):
        with contextlib.suppress(ValueError):
            return dt.datetime.strptime(s[:10], "%Y-%m-%d").date()
    return None


def _char_ngrams(text: str, n: int = 4) -> set[str]:
    clean = _NORM_CHARS_RE.sub("", str(text or "").lower())
    if not clean:
        return set()
    if len(clean) <= n:
        return {clean}
    return {clean[i : i + n] for i in range(len(clean) - n + 1)}


def text_jaccard(a: str, b: str, n: int = 4) -> float:
    sa, sb = _char_ngrams(a, n=n), _char_ngrams(b, n=n)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def is_same_event_flash(node_a: Mapping[str, Any], node_b: Mapping[str, Any]) -> bool:
    """判定两条事件候选是否属于同一事件的同源/多源重复快讯。"""
    uid_a = str(node_a.get("news_group_uid") or node_a.get("group_uid") or "").strip()
    uid_b = str(node_b.get("news_group_uid") or node_b.get("group_uid") or "").strip()
    if uid_a and uid_b and uid_a == uid_b:
        return True
    da, db = _parse_day(node_a.get("date")), _parse_day(node_b.get("date"))
    if da and db and abs((da - db).days) > 3:
        return False
    ta = f"{node_a.get('标题') or node_a.get('title') or ''} {node_a.get('事实') or node_a.get('fact') or ''}".strip()
    tb = f"{node_b.get('标题') or node_b.get('title') or ''} {node_b.get('事实') or node_b.get('fact') or ''}".strip()
    jac = text_jaccard(ta, tb, n=4)
    if jac >= 0.46:
        return True
    nums_a, nums_b = set(_NUM_TOK_RE.findall(ta)), set(_NUM_TOK_RE.findall(tb))
    codes_a, codes_b = {c[:6] for c in _STOCK_CODE_RE.findall(ta)}, {c[:6] for c in _STOCK_CODE_RE.findall(tb)}
    if jac >= 0.30 and ((codes_a and codes_a == codes_b) or (len(nums_a & nums_b) >= 2)):
        return True
    return False


def _resolve_news_group_uid(news_uid: str, news_db_path: Path | None) -> str:
    uid = str(news_uid or "").strip()
    if not uid or news_db_path is None or not news_db_path.is_file():
        return ""
    with contextlib.suppress(sqlite3.Error, OSError):
        con = sqlite3.connect(f"{news_db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=3.0)
        try:
            row = con.execute("SELECT group_uid FROM news_group_member WHERE uid=? LIMIT 1", (uid,)).fetchone()
            if row and row[0]:
                return str(row[0]).strip()
        finally:
            con.close()
    return ""


def _has_verifiable_primary_anchor(source_text: str, full_text: str) -> bool:
    if _DENIAL_SOURCE_RE.search(source_text):
        return False
    combined = f"{source_text} {full_text}"
    urls = [m.group(0) for m in _URL_RE.finditer(combined) if not _DUMMY_URL_RE.match(m.group(0))]
    return bool(urls or _DOC_NO_RE.search(combined) or _OFFICIAL_ISSUER_RE.search(source_text))


def _detect_stale_origin_date(node_day: dt.date, text: str, origin_raw: str = "") -> dt.date | None:
    cands: list[dt.date] = []
    if (od := _parse_day(origin_raw)) and od < node_day:
        cands.append(od)
    for m in _FLEX_DAY_RE.finditer(text):
        with contextlib.suppress(ValueError):
            cand = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if cand < node_day:
                cands.append(cand)
    for m in _CN_MD_RE.finditer(text):
        mo, dy = int(m.group(1)), int(m.group(2))
        with contextlib.suppress(ValueError):
            cand = dt.date(node_day.year, mo, dy)
            if cand > node_day + dt.timedelta(days=30):
                cand = dt.date(node_day.year - 1, mo, dy)
            if cand < node_day:
                cands.append(cand)
    return min(cands) if cands else None


def evaluate_event_node(
    node: Mapping[str, Any],
    *,
    expected_stage_enum: str = "",
    news_db_path: Path | None = None,
) -> dict[str, Any]:
    """对单条结构化事件节点执行确定性硬准入判定。

    返回值:
      {"disposition": "admit_hard" | "fold_secondary" | "drop_noise" | "reject",
       "reason_code": str, "message": str, "node": dict}
    """
    raw_date = str(node.get("date") or "").strip()
    node_day = _parse_day(raw_date)
    if node_day is None or len(raw_date) != 10:
        return {"disposition": "reject", "reason_code": "INVALID_DATE", "message": f"事件节点日期须为精确 YYYY-MM-DD: {raw_date!r}", "node": dict(node)}

    kind = str(node.get("类型") or node.get("type") or "").strip()
    if kind not in EVENT_NODE_TYPES:
        return {"disposition": "reject", "reason_code": "INVALID_NODE_TYPE", "message": f"节点类型须属于 {EVENT_NODE_TYPES}: {kind!r}", "node": dict(node)}

    title = str(node.get("标题") or node.get("title") or "").strip()
    fact = str(node.get("事实") or node.get("fact") or "").strip()
    impact = str(node.get("影响") or node.get("impact") or "").strip()
    source = str(node.get("来源") or node.get("source") or "").strip()
    domain = str(node.get("影响维度") or node.get("impact_domain") or "").strip()
    level = str(node.get("影响级别") or node.get("impact_level") or "").strip().upper()
    tier = str(node.get("信源级别") or node.get("source_tier") or "").strip()
    reason = str(node.get("变更理由") or node.get("change_reason") or "").strip()
    stage_after = str(node.get("切换后阶段") or node.get("stage_after") or "").strip()

    if not title or not fact or not source:
        return {"disposition": "reject", "reason_code": "MISSING_CORE_FIELDS", "message": "节点必须包含非空标题、事实与来源", "node": dict(node)}

    # 1. 严禁内部自引洗白信源（扫描标题/事实/影响/来源/理由全文）
    all_text = f"{title} {fact} {impact} {source} {reason}"
    if any(tok in all_text for tok in EVENT_SELF_CITATION_TOKENS):
        return {
            "disposition": "reject",
            "reason_code": "SELF_CITATION_FORBIDDEN",
            "message": f"禁止引用面板内部产物作为事件依据或信源: {source}",
            "node": dict(node),
        }

    # 2. 旧闻翻炒硬拦截（取 origin_date 与正文最早日期的 min，严禁自报近日遮蔽或补录豁免）
    full_body = f"{title} {fact} {source}"
    origin_day = _detect_stale_origin_date(node_day, f"{fact} {source}", str(node.get("origin_date") or ""))
    max_lag = 7 if (kind == "政策" or domain == "政策") else 3
    if origin_day is not None and (node_day - origin_day).days > max_lag:
        return {
            "disposition": "reject",
            "reason_code": "STALE_SOURCE_REHASH",
            "message": f"旧闻翻炒拦截：节点日期 {raw_date} 引用了早于 {max_lag} 天的旧事件 ({origin_day.isoformat()})",
            "node": dict(node),
        }

    # 3. 生命周期状态对齐硬校验（阶段状态维度强制填写 stage_after 且 fail-closed 比对权威阶段）
    if domain == "阶段状态" and not stage_after:
        return {
            "disposition": "reject",
            "reason_code": "MISSING_STAGE_AFTER",
            "message": "影响维度为 `阶段状态` 时必须显式填写 `切换后阶段`",
            "node": dict(node),
        }
    if stage_after:
        if stage_after not in STAGE_ENUMS:
            return {
                "disposition": "reject",
                "reason_code": "INVALID_STAGE_AFTER",
                "message": f"切换后阶段枚举非法（须为 {STAGE_ENUMS}）: {stage_after!r}",
                "node": dict(node),
            }
        if not expected_stage_enum or stage_after != expected_stage_enum:
            return {
                "disposition": "reject",
                "reason_code": "LIFECYCLE_MISMATCH",
                "message": f"节点声明阶段 `{stage_after}` 与概念权威生命周期 `{expected_stage_enum or '未知'}` 不一致",
                "node": dict(node),
            }

    # 4. 纯日常盘面播报噪音直接丢弃（除非显式改变阶段状态）
    if domain != "阶段状态" and not stage_after:
        if kind == "盘面" and not _EXTERNAL_FACT_HINT_RE.search(f"{title} {fact}"):
            return {"disposition": "drop_noise", "reason_code": "MARKET_NOISE_ONLY", "message": "常规盘面涨跌播报不入主轴", "node": dict(node)}
        if _ROUTINE_MARKET_RE.search(f"{title} {fact}") and not _EXTERNAL_FACT_HINT_RE.search(f"{title} {fact}"):
            return {"disposition": "drop_noise", "reason_code": "MARKET_NOISE_ONLY", "message": "常规均线/破线复检不入主轴", "node": dict(node)}

    if not tier or tier not in PROVENANCE_TIER_ENUMS:
        return {"disposition": "reject", "reason_code": "INVALID_SOURCE_TIER", "message": f"必须提供合法信源级别 {PROVENANCE_TIER_ENUMS}: {tier!r}", "node": dict(node)}

    # 5. 一手信源真伪校验（所有硬信源级别一律核验真实文号、权威机构或外部原始 URL，零豁免）
    if tier in EVENT_HARD_SOURCE_TIERS and not _has_verifiable_primary_anchor(source, full_body):
        return {
            "disposition": "reject",
            "reason_code": "FAKE_PRIMARY_PROVENANCE",
            "message": f"声称 `{tier}` 但缺少可核验公告编号、原始 URL 或权威发布机构: {source}",
            "node": dict(node),
        }

    norm = dict(node)
    if news_uid := str(norm.get("news_uid") or "").strip():
        if g_uid := _resolve_news_group_uid(news_uid, news_db_path):
            norm["news_group_uid"] = g_uid

    # 6. 次要线索下沉折叠（二手转述 或 B 级参考）
    if tier == "二手转述" or level in EVENT_FOLD_LEVELS:
        return {"disposition": "fold_secondary", "reason_code": "FOLDED_SECONDARY", "message": "二手转述或 B 级线索下沉折叠区", "node": norm}

    # 7. 主轴硬节点四要素校验（影响维度、S/A 级别、一手信源、非套话变更理由）
    if domain not in EVENT_IMPACT_DOMAINS:
        return {
            "disposition": "reject",
            "reason_code": "INVALID_IMPACT_DOMAIN",
            "message": f"主轴硬节点必须声明影响维度 {EVENT_IMPACT_DOMAINS}（当前 {domain!r}）",
            "node": norm,
        }
    if level not in EVENT_HARD_LEVELS:
        return {
            "disposition": "reject",
            "reason_code": "IMPACT_LEVEL_TOO_LOW",
            "message": f"主轴硬节点影响级别须为 S 或 A（当前 {level!r}）",
            "node": norm,
        }
    if tier not in EVENT_HARD_SOURCE_TIERS:
        return {
            "disposition": "reject",
            "reason_code": "SOURCE_TIER_NOT_PRIMARY",
            "message": f"主轴硬节点信源级别须为 {EVENT_HARD_SOURCE_TIERS}（当前 {tier!r}）",
            "node": norm,
        }
    if len(reason) < 8 or len(reason) > 160 or _BOILERPLATE_REASON_RE.match(reason):
        return {
            "disposition": "reject",
            "reason_code": "WEAK_CHANGE_REASON",
            "message": "主轴硬节点必须提供 8~160 字具体变更理由（写明改变了哪项供需/政策/定价/阶段边界，禁空泛套话）",
            "node": norm,
        }

    return {"disposition": "admit_hard", "reason_code": "ADMITTED_HARD_NODE", "message": "通过硬节点准入", "node": norm}


def merge_and_gate_event_ledger(
    existing_doc: Mapping[str, Any],
    candidate_nodes: Sequence[Mapping[str, Any]],
    *,
    expected_stage_enum: str = "",
    news_db_path: Path | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """将候选事件节点经去重与硬门槛过滤后合并至事件台账文档。"""
    doc = dict(existing_doc)
    main_nodes: list[dict[str, Any]] = [dict(x) for x in (doc.get("节点") or []) if isinstance(x, dict)]
    folded_nodes: list[dict[str, Any]] = [dict(x) for x in (doc.get("折叠线索") or []) if isinstance(x, dict)]
    admitted, folded, merged_dups, dropped_noise, rejected = 0, 0, 0, 0, []

    for cand in candidate_nodes:
        verdict = evaluate_event_node(cand, expected_stage_enum=expected_stage_enum, news_db_path=news_db_path)
        disp = verdict["disposition"]
        item = verdict["node"]
        if disp == "reject":
            rejected.append({"reason_code": verdict["reason_code"], "message": verdict["message"], "title": item.get("标题") or item.get("title") or ""})
            if strict:
                raise AgentBridgeError(
                    "CONTRACT_VIOLATION",
                    f"事件轴硬准入拦截 [{verdict['reason_code']}]: {verdict['message']}",
                    details=verdict,
                )
            continue
        if disp == "drop_noise":
            dropped_noise += 1
            continue
        target_list = main_nodes if disp == "admit_hard" else folded_nodes
        dup_hit = next((ex for ex in [*main_nodes, *folded_nodes] if is_same_event_flash(ex, item)), None)
        if dup_hit is not None:
            ev_arr = list(dup_hit.get("同源快讯") or [])
            src_lbl = f"{item.get('date', '')} {item.get('来源') or item.get('source') or ''}: {item.get('标题') or item.get('title') or ''}".strip()
            if src_lbl and src_lbl not in ev_arr:
                ev_arr.append(src_lbl)
                dup_hit["同源快讯"] = ev_arr[:8]
            merged_dups += 1
            continue
        target_list.append(item)
        if disp == "admit_hard":
            admitted += 1
        else:
            folded += 1

    main_nodes.sort(key=lambda x: str(x.get("date") or ""))
    folded_nodes.sort(key=lambda x: str(x.get("date") or ""))
    doc["节点"] = main_nodes
    if folded_nodes:
        doc["折叠线索"] = folded_nodes
    if main_nodes:
        doc["最近进展日"] = str(main_nodes[-1].get("date") or doc.get("最近进展日") or "")
    return {
        "doc": doc,
        "summary": {
            "admitted_hard": admitted,
            "folded_secondary": folded,
            "merged_duplicates": merged_dups,
            "dropped_noise": dropped_noise,
            "rejected_count": len(rejected),
            "rejected": rejected,
        },
    }


def validate_card_timeline_additions(
    added_dated_lines: Sequence[str],
    existing_dated_lines: Sequence[str] = (),
    *,
    target_id: str = "",
) -> None:
    """对 `概况.md §4 时间线` 新增带日期催化行执行反自引、反旧闻翻炒、反纯盘面播报与同源去重校验。"""
    seen_lines = list(existing_dated_lines)
    for raw_ln in added_dated_lines:
        ln = str(raw_ln or "").strip()
        if not ln:
            continue
        m_day = _DAY_RE.search(ln)
        if not m_day:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 新增时间线条目必须采用标准 `YYYY-MM-DD` 日期格式: {ln[:90]}",
                details={"reason_code": "INVALID_DATE", "line": ln},
            )
        line_day = _parse_day(m_day.group(1))
        if line_day is None:
            raise AgentBridgeError("CONTRACT_VIOLATION", f"概念概况卡 `{target_id}` 时间线日期非法: {ln[:90]}")
        if any(tok in ln for tok in EVENT_SELF_CITATION_TOKENS):
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 时间线严禁内部自引洗白信源: {ln[:90]}",
                details={"reason_code": "SELF_CITATION_FORBIDDEN", "line": ln},
            )
        if ("一手公告" in ln or "官方文件" in ln) and not _has_verifiable_primary_anchor(ln, ln):
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 时间线标注一手公告/官方文件但缺少编号、URL 或权威发布方: {ln[:90]}",
                details={"reason_code": "FAKE_PRIMARY_PROVENANCE", "line": ln},
            )
        if _ROUTINE_MARKET_RE.search(ln) and not _EXTERNAL_FACT_HINT_RE.search(ln):
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 时间线拒收纯日常盘面均线/破线流水账（请放入 §3 阶段判断）: {ln[:90]}",
                details={"reason_code": "MARKET_NOISE_ONLY", "line": ln},
            )
        tail_after_head = ln[m_day.end() :]
        origin_day = _detect_stale_origin_date(line_day, tail_after_head)
        max_lag = 7 if ("政策" in ln or "工信" in ln or "国务院" in ln or "发改" in ln or "证监会" in ln) else 3
        if origin_day is not None and (line_day - origin_day).days > max_lag:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 时间线拦截旧闻翻炒（条目日 {line_day} 引用了 {origin_day} 旧闻）: {ln[:90]}",
                details={"reason_code": "STALE_SOURCE_REHASH", "line": ln},
            )
        for prev in seen_lines:
            if is_same_event_flash({"date": m_day.group(1), "fact": ln}, {"date": (_DAY_RE.search(prev).group(1) if _DAY_RE.search(prev) else ""), "fact": prev}):
                if text_jaccard(ln, prev, n=4) >= 0.56:
                    raise AgentBridgeError(
                        "CONTRACT_VIOLATION",
                        f"概念概况卡 `{target_id}` 时间线检测到同源重复快讯堆砌，请合并证据勿重复记点: {ln[:90]}",
                        details={"reason_code": "DUPLICATE_TIMELINE_NODE", "line": ln},
                    )
        seen_lines.append(ln)

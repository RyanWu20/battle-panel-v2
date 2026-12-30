# -*- coding: utf-8 -*-
"""fupan_v3/text_clean.py · 中文术语清洗、块感知平衡加粗切句与预警草案校验（<=450L）。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import ensure_legacy_tools_syspath
from .rules import ALERT_TYPE_ALIASES, ALERT_TYPE_CN, CANONICAL_ALERT_TYPES

MAX_ALERT_DRAFTS = 3

_PUBLIC_SANITIZE = (
    (re.compile(r"(?<![A-Za-z0-9])H\d{8}-\d+(?!\d)", re.IGNORECASE), "上期判断"),
    (re.compile(r"(?<![A-Za-z0-9])ST-\d+(?:-\d+)?(?!\d)", re.IGNORECASE), "主线故事"),
    (re.compile(r"(?<![A-Za-z])(?:TIGHTEN|WITHDRAW|KEEP)(?![A-Za-z])"), "风控动作"),
    (re.compile(r"(?<![A-Za-z])resid(?![A-Za-z])", re.IGNORECASE), "换手残差"),
    (re.compile(r"闸门"), "仓位约束"),
    (re.compile(r"纸面|实盘|关注池"), "观察清单"),
    (re.compile(r"国家队"), "宽基托底资金"),
    (re.compile(r"救市"), "市场托底"),
)

_CN_TERM_SUBS = (
    (re.compile(r"\bmkt_state3\s*=", re.I), "大盘多空周期："),
    (re.compile(r"D\s*[·•]\s*NON_MAINLINE\b", re.I), "D级·非主线"),
    (re.compile(r"\bNON_MAINLINE\b", re.I), "非主线"),
    (re.compile(r"C\s*[·•]\s*(?:BROKEN_EXIT|TRUE_BROKEN|BROKEN)\b", re.I), "C级·破位走坏"),
    (re.compile(r"\b(?:BROKEN_EXIT|TRUE_BROKEN|BROKEN)\b", re.I), "破位走坏"),
    (re.compile(r"\bCROWDED_WARN\b", re.I), "高位拥挤预警"),
    (re.compile(r"\bACCELERATING\b", re.I), "加速主升"),
    (re.compile(r"\bESTABLISHED\b", re.I), "趋势确立"),
    (re.compile(r"\bBENIGN_PULLBACK\b", re.I), "良性分歧"),
    (re.compile(r"\bEMERGING\b", re.I), "右侧萌芽"),
    (re.compile(r"\bPASSIVE_FADED_D\b", re.I), "缩量退潮"),
    (re.compile(r"\bINCUBATE\b", re.I), "观察孵化"),
    (re.compile(r"\bMAIN_UP\b", re.I), "主升期"),
    (re.compile(r"\bDIVERGE\b", re.I), "高位分歧"),
    (re.compile(r"\bLIHAO_FADE\b", re.I), "利好兑现"),
    (re.compile(r"\bAUTO_STRIKE(?:_[ABC])?\b", re.I), "量化证伪记振"),
    (re.compile(r"\bTTL_NEAR_EXPIRY\b", re.I), "考察临期"),
    (re.compile(r"\bFALSE_POSITIVE_D1\b", re.I), "下跌换手虚正"),
    (re.compile(r"\bTH_0?\d+\b"), "主线主题"),
    (re.compile(r"\bTTL\s*(\d+)\s*天", re.I), r"有效期 \1 天"),
    (re.compile(r"\bTTL\b", re.I), "有效期"),
    (re.compile(r"([+-]?\d+(?:\.\d+)?)\s*pp\b", re.I), r"\1个百分点"),
    (re.compile(r"\bstate\s*=\s*([多空震荡])", re.I), r"趋势=\1"),
    (re.compile(r"\bpct\s*=", re.I), "涨幅="),
    (re.compile(r"\bd1\s*=", re.I), "份额日变="),
    (re.compile(r"\bR3\s*恶庄", re.I), "恶庄风险"),
    (re.compile(r"\bR3\s*高危", re.I), "高危庄股"),
    (re.compile(r"\b5m\s*暗中派发", re.I), "分时暗中派发"),
)
_EMOJI_4BYTE_RE = re.compile(r"[\U00010000-\U0010FFFF]")


def parse_judgment_sections(md_text: str) -> Dict[str, str]:
    secs: Dict[str, List[str]] = {}
    cur_key: Optional[str] = None
    for line in str(md_text or "").splitlines():
        m = re.match(r"^##\s+([A-Z0-9_]+)\b", line.strip())
        if m:
            cur_key = m.group(1)
            secs.setdefault(cur_key, [])
        elif cur_key is not None:
            secs[cur_key].append(line)
    return {k: "\n".join(v).strip() for k, v in secs.items()}


def _sanitize_public(text: str) -> str:
    out = str(text or "")
    for pat, repl in _PUBLIC_SANITIZE:
        out = pat.sub(repl, out)
    return out.strip()


def _humanize_cn_text(text: str) -> str:
    s = str(text or "")
    for pat, repl in _CN_TERM_SUBS:
        s = pat.sub(repl, s)
    for en, cn in ALERT_TYPE_CN.items():
        if en in s:
            s = re.sub(rf"\b{re.escape(en)}\b", cn, s)
    return s


def _strip_4byte_emoji(text: str) -> str:
    return _EMOJI_4BYTE_RE.sub("", str(text or ""))


def _repair_bold_line(line: str) -> str:
    if not line or line.strip().startswith("```"):
        return line
    s = re.sub(r"\*\*\*(?=ST[\u4e00-\u9fa5A-Za-z])", r"**\*", line)
    s = re.sub(r"(?<!\\)(?<!\*)\*(?=ST[\u4e00-\u9fa5A-Za-z])", r"\*", s)
    s = re.sub(r"\*\*\s*\*\*", "", re.sub(r"\*{4,}", "**", s))
    no_code = re.sub(r"`[^`]*`", "", s)
    if len(re.findall(r"\*\*", no_code)) % 2 != 0:
        idx = s.rfind("**")
        if idx >= 0:
            s = s[:idx] + s[idx + 2 :]
    return s


def repair_markdown_bold(md_text: str) -> str:
    out: List[str] = []
    in_fence = False
    for ln in str(md_text or "").splitlines():
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            out.append(ln)
        else:
            out.append(ln if in_fence else _repair_bold_line(ln))
    return "\n".join(out)


def _split_balanced_clauses(text: str, seps: str = "。！？；") -> List[str]:
    """仅在闭合 `**...**` 外部切句，彻底杜绝跨句加粗被腰斩成悬空 `**`。"""
    s = str(text or "").strip()
    if not s:
        return []
    parts, buf, in_bold, i, n = [], [], False, 0, len(s)
    while i < n:
        if s[i : i + 2] == "**":
            in_bold = not in_bold
            buf.append("**")
            i += 2
            continue
        ch = s[i]
        buf.append(ch)
        nxt = s[i + 1] if i + 1 < n else ""
        if (not in_bold) and (ch in seps) and (nxt not in "”」』）)*"):
            if seg := "".join(buf).strip():
                parts.append(seg)
            buf = []
        i += 1
    if tail := "".join(buf).strip():
        parts.append(tail)
    return parts


def _extract_complete_summary(text: str, max_chars: int = 78) -> str:
    s = " ".join(str(text or "").replace("**", "").split()).strip()
    if not s:
        return ""
    sents = _split_balanced_clauses(s, "。！？\n")
    first = (sents[0] if sents else s).strip().rstrip("。；;，,")
    if len(first) <= max_chars:
        return first
    semi_parts = [p.strip().rstrip("，,：:") for p in re.split(r"[；;]", first) if p.strip()]
    if semi_parts and len(semi_parts[0]) <= max_chars:
        acc = semi_parts[0]
        for nxt in semi_parts[1:]:
            if len(acc) + 1 + len(nxt) <= max_chars:
                acc = f"{acc}；{nxt}"
            else:
                break
        return acc
    cand = semi_parts[0] if semi_parts else first
    commas = [p.strip() for p in re.split(r"[，,]", cand) if p.strip()]
    if len(commas) >= 2:
        acc = commas[0]
        for nxt in commas[1:]:
            if len(acc) + 1 + len(nxt) <= max_chars:
                acc = f"{acc}，{nxt}"
            else:
                break
        if len(acc) >= 14:
            return acc
    return cand


def _load_valid_alert_types() -> set[str]:
    try:
        ensure_legacy_tools_syspath()
        import add_alert  # noqa: PLC0415
        raw = getattr(add_alert, "ALERT_TYPES", None)
        if isinstance(raw, dict):
            return {str(k).upper() for k in raw.keys()}
        if isinstance(raw, (tuple, list, set, frozenset)) and raw:
            return {str(x).upper() for x in raw}
    except Exception:  # noqa: BLE001
        pass
    return set(CANONICAL_ALERT_TYPES)


def validate_alert_drafts(raw_drafts: Sequence[dict], d_dash: str) -> Tuple[List[dict], List[str]]:
    valid_types = _load_valid_alert_types()
    clean, warnings = [], []
    for idx, item in enumerate(raw_drafts or (), 1):
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        name = str(item.get("name") or code).strip()
        atype_raw = str(item.get("type") or "").strip().upper()
        atype = ALERT_TYPE_ALIASES.get(atype_raw, atype_raw)
        if code.upper().endswith(".TI"):
            warnings.append(f"draft#{idx}({code}) 板块代码 .TI 暂不被预警引擎支持，已跳过")
            continue
        if atype not in valid_types:
            warnings.append(f"draft#{idx}({code}) 类型 {atype_raw!r} 不在 ALERT_TYPES 16 类内，已跳过")
            continue
        raw_val = item.get("value") if item.get("value") is not None else item.get("threshold")
        val: Optional[float] = None
        if raw_val is not None and str(raw_val).strip() != "":
            try:
                val = float(raw_val)
            except (TypeError, ValueError):
                warnings.append(f"draft#{idx}({code}) value/threshold 非法，已跳过")
                continue
        elif atype in (
            "PRICE_BELOW", "PRICE_ABOVE", "INDEX_PCT_BELOW", "INDEX_PRICE_BELOW",
            "AMV_LEVEL_BELOW", "AMV_MA_GAP_BELOW", "BREADTH_UP_BELOW",
        ):
            warnings.append(f"draft#{idx}({code}) 缺 value/threshold，已跳过")
            continue
        try:
            ttl = max(1, min(3, int(item.get("ttl_days") or 2)))
        except (TypeError, ValueError):
            ttl = 2
        rec: Dict[str, Any] = {
            "draft_id": f"rv_{d_dash.replace('-', '')}_{len(clean) + 1}",
            "asof": d_dash, "code": code, "name": name, "type": atype,
            "value": val, "threshold": val, "ttl_days": ttl,
            "origin": "review", "source": "session",
            "note": str(item.get("note") or f"复盘 {d_dash} 盯盘防线").strip()[:120],
        }
        for opt_k in ("line", "target", "op", "dynamic"):
            if item.get(opt_k) is not None:
                rec[opt_k] = item[opt_k]
        clean.append(rec)
        if len(clean) >= MAX_ALERT_DRAFTS:
            break
    return clean, warnings

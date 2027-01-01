# -*- coding: utf-8 -*-
"""fupan_v3/rules.py · 阶段 B 静态预检与公众号 lint.py 唯一规则真源。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import DEFAULT_ROOT, _norm_date8

DIGEST_MIN, DIGEST_MAX = 30, 70
BODY_MIN, BODY_MAX = 1800, 5000
TITLE_MIN, TITLE_MAX = 12, 28
JUDGMENT_STRIPPED_MIN, JUDGMENT_STRIPPED_MAX = 2200, 4500

JUDGMENT_13_SECTIONS: Tuple[str, ...] = (
    "## HOOK",
    "## Q1",
    "## Q2",
    "## Q3",
    "## CORE_CHANGE",
    "## FUNDS",
    "## DIVERGENCES",
    "## MAINLINE",
    "## NEWS_PICK",
    "## MISREAD",
    "## VERIFY",
    "## TOMORROW",
    "## ONE_LINE",
)

HARD_RULES: Tuple[Tuple[str, str], ...] = (
    (r"(?i)(?<![A-Za-z0-9])H\d{8}-\d+(?!\d)", "假设台账内部编号"),
    (r"(?i)(?<![A-Za-z0-9])ST-\d+(?:-\d+)?(?!\d)", "故事台账内部编号"),
    (r"纸面", "纸面账户"),
    (r"实盘", "实盘账户"),
    (r"关注池", "关注池"),
    (r"已实现盈亏", "盈亏数字"),
    (r"(?<![A-Za-z])(?:TIGHTEN|WITHDRAW|KEEP)(?![A-Za-z])", "内部裁决词"),
    (r"(?i)(?<![A-Za-z])resid(?![A-Za-z])", "内部字段（resid）"),
    (r"闸门", "内部字段（闸门）"),
    (
        r"(?<![A-Za-z0-9_])(?:NON_MAINLINE|BROKEN_EXIT|TRUE_BROKEN|CROWDED_WARN|INDEX_PRICE_BELOW|INDEX_PCT_BELOW|PRICE_BELOW|PRICE_ABOVE|AMV_LEVEL_BELOW|AMV_MA_GAP_BELOW|BREADTH_UP_BELOW|mkt_state3|INCUBATE|MAIN_UP|DIVERGE|AUTO_STRIKE(?:_[ABC])?|LIHAO_FADE|TTL_NEAR_EXPIRY|FALSE_POSITIVE_D1)(?![A-Za-z0-9_])",
        "底层英文代码枚举（公开稿须写自然中文）",
    ),
    (r"国家队|救市", "高敏官方干预词——公开稿请改用『宽基托底资金』，正向轻松语境可用『汪汪队』"),
    (r"习近平|习主席|李强总理|政治局|最高层|中央领导", "时政：国内领导人（含代称）——无任何余地"),
    (r"特朗普|普京|拜登|泽连斯基", "时政：外国领导人直接姓名——请改用代称"),
)

HARD_ARTICLE_RULES: Tuple[Tuple[str, str], ...] = (
    (r"(?i)(?<![A-Za-z0-9])H\d{8}-\d+(?!\d)", "假设台账内部编号"),
    (r"(?i)(?<![A-Za-z0-9])ST-\d+(?:-\d+)?(?!\d)", "故事台账内部编号"),
    (r"纸面", "纸面账户"),
    (r"关注池", "关注池"),
    (r"已实现盈亏", "盈亏数字"),
    (r"国家队|救市", "高敏官方干预词——公开稿请改用『宽基托底资金』，正向轻松语境可用『汪汪队』"),
    (r"习近平|习主席|李强总理|政治局|最高层|中央领导", "时政：国内领导人（含代称）——无任何余地"),
    (r"特朗普|普京|拜登|泽连斯基", "时政：外国领导人直接姓名——请改用代称"),
)

SOFT_RULES: Tuple[Tuple[str, str], ...] = (
    (r"买入|卖出|加仓|减仓|建仓|清仓", "买卖动作词——确认是在讲自己的纪律而非给读者指令"),
    (r"目标价|止损位|止盈位", "点位词——公开文章不宜给具体点位"),
    (r"仓位", "仓位词——确认没泄露自己的仓位数字"),
    (r"\d+% *仓位", "仓位百分比"),
    (r"元首会晤|三方会晤|首脑会谈|中美俄|中美关系", "时政议题词——可用但需代称、不展开细节、不评价"),
    (r"核裁军|核武器|俄乌|乌克兰危机|台海|涉台", "军事/领土议题——只能用代称一笔带过，不做分析"),
    (r"大鹅|鹰子|懂王|川子", "时政代称——确认只用于交代背景，不铺开"),
    (r"外交|峰会|多边", "时政边缘词——确认只是陈述日程"),
    (r"汪汪队|某队|村里", "市场代称黑话——仅限客观正向放量语境点缀，确认未搭配负面词"),
    (r"护盘", "干预类常用词——确认仅用于客观描述资金行为且无唱空/操纵暗示"),
)

REQUIRED_WECHAT_SECTIONS: Tuple[Tuple[str, str, bool], ...] = (
    (r"三问", "今日三问", True),
    (r"资金主体|资金三层", "资金主体三层", True),
    (r"背离", "三个背离", True),
    (r"六格|六个格子|主线.*攻防|今日攻防|主线雷达", "主线雷达与今日攻防", True),
    (r"消息面", "消息面", True),
    (r"判错|错了|证伪", "昨天我判错的一件事", False),
    (r"明天|明日", "明天盯什么", True),
)

OPENING_TABOO = r"判错|错了|证伪|失误"

LAODENG_RE = re.compile(
    r"核心特征是|宏观与微观呈|资金三层呈|消息面呈|呈[^，。；\n]{1,16}(?:态势|格局|并行)|释放出[^，。；\n]{1,10}信号|齐发力|托长线底"
)

CANONICAL_ALERT_TYPES: Tuple[str, ...] = (
    "PRICE_BELOW", "PRICE_ABOVE", "MA_BELOW", "MA_ABOVE", "LINE_BELOW",
    "CHANGE_PCT", "REVERSE_T_DEVIATION", "LINE_TOUCH_HOLD", "PRICE_TOUCH_HOLD",
    "PULLBACK_MA", "PULLBACK_KEYK",
    "INDEX_PCT_BELOW", "INDEX_PRICE_BELOW", "AMV_LEVEL_BELOW",
    "AMV_MA_GAP_BELOW", "BREADTH_UP_BELOW",
)
ALERT_TYPE_ALIASES: Dict[str, str] = {
    "PRICE_LE": "PRICE_BELOW",
    "PRICE_GE": "PRICE_ABOVE",
    "INDEX_LE": "INDEX_PRICE_BELOW",
    "INDEX_PCT_LE": "INDEX_PCT_BELOW",
}
ALERT_TYPE_CN: Dict[str, str] = {
    "PRICE_BELOW": "股价跌破",
    "PRICE_ABOVE": "股价突破",
    "MA_BELOW": "跌破均线",
    "MA_ABOVE": "站上均线",
    "LINE_BELOW": "跌破趋势线",
    "CHANGE_PCT": "涨跌幅达",
    "REVERSE_T_DEVIATION": "分时偏离反做差价",
    "LINE_TOUCH_HOLD": "回踩趋势线企稳",
    "PRICE_TOUCH_HOLD": "回踩关键价企稳",
    "PULLBACK_MA": "回踩均线观察",
    "PULLBACK_KEYK": "回踩关键K线",
    "INDEX_PCT_BELOW": "指数跌幅超",
    "INDEX_PRICE_BELOW": "指数跌破",
    "AMV_LEVEL_BELOW": "活跃市值跌破",
    "AMV_MA_GAP_BELOW": "活跃市值均线乖离低于",
    "BREADTH_UP_BELOW": "上涨家数低于",
}


def count_wechat_body_chars(body_md: str) -> Tuple[int, int, int]:
    """统一字数口径（与 lint.py 完全一致）：返回 (剔除Markdown标记字数, 去空白原始字数, 汉字数)。"""
    cleaned = re.sub(r"\[\[FIG:[^\]]*\]\]", "", str(body_md or ""))
    raw_len = len(re.sub(r"\s", "", cleaned))
    marked = re.sub(r"[*|#>`\-\[\]()]", "", cleaned)
    stripped_len = len(re.sub(r"\s", "", marked))
    cjk_len = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    return stripped_len, raw_len, cjk_len


def find_4byte_emojis(text: str) -> List[str]:
    return sorted({ch for ch in str(text or "") if ord(ch) >= 0x10000})


def check_markdown_bold_integrity(md_text: str) -> List[str]:
    """按段落块与单行双重检查断裂加粗（`****` 与段落内未闭合孤立 `**`）。"""
    issues: List[str] = []
    in_fence = False
    para_lines: List[Tuple[int, str]] = []

    def _flush_para() -> None:
        if not para_lines:
            return
        joined = "\n".join(txt for _, txt in para_lines)
        if len(re.findall(r"\*\*", joined)) % 2 != 0:
            ln0, s0 = para_lines[0]
            issues.append(f"L{ln0} 段落存在未闭合孤立 `**`: {s0[:42]}")
        para_lines.clear()

    for idx, raw_ln in enumerate(str(md_text or "").splitlines(), 1):
        s = raw_ln.strip()
        if s.startswith("```"):
            _flush_para()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not s:
            _flush_para()
            continue
        no_code = re.sub(r"`[^`]*`", "", s)
        if "****" in no_code:
            issues.append(f"L{idx} 存在连续断裂星号 `****`: {s[:42]}")
        if s.startswith(("#", "|", "- ", "* ", "> ")):
            _flush_para()
            if len(re.findall(r"\*\*", no_code)) % 2 != 0:
                issues.append(f"L{idx} 存在未闭合孤立 `**`: {s[:42]}")
        else:
            para_lines.append((idx, no_code))
    _flush_para()
    return issues


def scan_hard_violations(text: str, *, article_mode: bool = False) -> List[str]:
    hits: List[str] = []
    rules = HARD_ARTICLE_RULES if article_mode else HARD_RULES
    for pat, why in rules:
        for m in re.finditer(pat, text):
            ln = text[: m.start()].count("\n") + 1
            hits.append(f"L{ln} 「{m.group(0)}」 {why}")
    e4 = find_4byte_emojis(text)
    if e4:
        hits.append(f"含 4 字节 Emoji（微信草稿易截断空白）：{''.join(e4)}")
    return hits


def preflight_stage_b(
    date_raw: str,
    *,
    judgment_path: Optional[Path] = None,
    ops_path: Optional[Path] = None,
    tmp_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """阶段 B 跑前静态预检（与 lint.py 共用同一套规则真源，彻底消除双端口径打架）。"""
    d8 = _norm_date8(date_raw)
    tdir = Path(tmp_dir) if tmp_dir else (DEFAULT_ROOT / "OH-Works" / "临时文件")
    j_path = Path(judgment_path) if judgment_path else (tdir / f"{d8}_fupan_judgment.md")
    o_path = Path(ops_path) if ops_path else (tdir / f"{d8}_fupan_ops.json")

    j_txt = j_path.read_text(encoding="utf-8-sig")
    ops = json.loads(o_path.read_text(encoding="utf-8-sig"))

    secs = [ln.strip() for ln in j_txt.splitlines() if ln.strip().startswith("## ")]
    stripped_n, raw_n, _cjk = count_wechat_body_chars(j_txt)
    errors: List[str] = []

    if tuple(secs) != JUDGMENT_13_SECTIONS:
        errors.append(f"13段标顺序不符：实际={secs}，期望={list(JUDGMENT_13_SECTIONS)}")
    if not (JUDGMENT_STRIPPED_MIN <= stripped_n <= JUDGMENT_STRIPPED_MAX):
        errors.append(f"judgment 剃标记字数 {stripped_n} 越界（要求 {JUDGMENT_STRIPPED_MIN}-{JUDGMENT_STRIPPED_MAX}，去空白={raw_n}）")

    wt = str(ops.get("wechat_title") or "").strip()
    if not (TITLE_MIN <= len(wt) <= TITLE_MAX) or wt.startswith("复盘"):
        errors.append(f"wechat_title 长度 {len(wt)} 须在 {TITLE_MIN}-{TITLE_MAX} 且禁以『复盘』开头")
    qt = ops.get("q_titles") or []
    if not (isinstance(qt, list) and len(qt) == 3 and all(6 <= len(str(q).strip()) <= 36 for q in qt)):
        errors.append("q_titles 须为 3 条 6-36 字追问")
    st = str(ops.get("short_title") or "").strip()
    if not (10 <= len(st) <= 20) or "复盘" in st:
        errors.append(f"short_title 长度 {len(st)} 须在 10-20 且不含『复盘』")
    dig = str(ops.get("digest") or "").strip()
    if not (DIGEST_MIN <= len(dig) <= DIGEST_MAX):
        errors.append(f"digest 长度 {len(dig)} 须在 {DIGEST_MIN}-{DIGEST_MAX}")
    t3 = ops.get("three_things") or []
    if not (isinstance(t3, list) and len(t3) == 3 and all(24 <= len(str(x).strip()) <= 48 for x in t3)):
        errors.append("three_things 须为 3 条 24-48 字完整结论句")
    tmr = str(ops.get("tomorrow_dir") or "").strip()
    if not (45 <= len(tmr) <= 86):
        errors.append(f"tomorrow_dir 长度 {len(tmr)} 须在 45-86")

    pub_blob = "\n".join([j_txt, wt, st, dig, *[str(x) for x in qt], *[str(x) for x in t3], tmr])
    errors.extend(scan_hard_violations(pub_blob, article_mode=False))
    if "..." in pub_blob or "…" in pub_blob:
        errors.append("公开字段禁含半截省略号 `...` 或 `…`")
    laodeng_hits = LAODENG_RE.findall(pub_blob)
    if laodeng_hits:
        errors.append(f"命中公文联播腔（老登味）：{laodeng_hits[:5]}")
    ones_n = len(re.findall(r"一是", j_txt))
    if ones_n > 2:
        errors.append(f"全篇『一是』出现 {ones_n} 次（上限 <=2 次）")
    bold_errs = check_markdown_bold_integrity(j_txt)
    if bold_errs:
        errors.extend(bold_errs)

    return {
        "ok": len(errors) == 0,
        "date": d8,
        "stripped_chars": stripped_n,
        "raw_nospace_chars": raw_n,
        "ones_count": ones_n,
        "errors": errors,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="python -m fupan_v3.rules", description="日复盘 v3 阶段 B 静态预检（与 lint.py 同源）")
    ap.add_argument("--date", required=True, help="复盘日期 YYYYMMDD 或 YYYY-MM-DD")
    ap.add_argument("--judgment", default=None)
    ap.add_argument("--ops", default=None)
    a = ap.parse_args(argv)
    res = preflight_stage_b(
        a.date,
        judgment_path=Path(a.judgment) if a.judgment else None,
        ops_path=Path(a.ops) if a.ops else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

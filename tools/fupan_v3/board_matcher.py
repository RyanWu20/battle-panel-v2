# -*- coding: utf-8 -*-
"""fupan_v3/board_matcher.py · 同花顺板块词边界/同义词匹配器 + [LIHAO_FADE·利好不涨] 自动打标。"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

AMBIGUOUS_GENERIC_BOARDS = frozenset({
    "综合", "教育", "游戏", "贸易", "传媒", "环保", "其他", "金属", "零售", "农业", "包装", "多元金融",
})

BOARD_ALIASES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    (r"芯片|晶圆|大硅片|集成电路|封测|光刻", ("半导体", "存储芯片")),
    (r"DRAM|HBM|NAND|闪存|存储模组", ("存储芯片", "半导体")),
    (r"锂电|固态电池|动力电池|正极|负极|隔膜|电解液", ("电池", "固态电池")),
    (r"集运|集装箱船|海运|港口|远洋|油运", ("港口航运", "船舶制造")),
    (r"造船|船队|船舶", ("船舶制造", "港口航运")),
    (r"5G基站|基站|光模块|光通信|算力网络|CPO", ("通信设备", "共封装光学(CPO)")),
    (r"网安|信息安全|防火墙|数据安全|入侵攻击", ("网络安全", "软件开发")),
    (r"国产CPU|服务器|信创硬件|算力服务器", ("计算机设备", "半导体")),
    (r"大模型|AI应用|智能体|Agent|办公软件", ("软件开发", "人工智能")),
    (r"具身智能|人形机器人|减速器|丝杠", ("人形机器人", "通用设备")),
    (r"折叠屏|智能手机|消费终端|柔性显示", ("消费电子", "光学光电子")),
    (r"券商|融资保证金|两融扩围|投行", ("证券",)),
    (r"地产|不动产|保交楼|商品房", ("房地产",)),
    (r"钢企|粗钢|螺纹钢", ("钢铁",)),
    (r"电网|特高压|保供|绿电|火电|水电", ("电力", "电网设备")),
)

_ASCII_TOKEN_RE = re.compile(r"^[A-Za-z0-9.*+-]+$")
_BULL_KW_RE = re.compile(r"利好|中标|预增|大增|翻倍|回购.*注销|增资|增持|订单|扩产|突破|印发|支持|鼓励|上调|获批|超预期|补贴|降准|降息")
_BEAR_KW_RE = re.compile(r"利空|立案|留置|停牌核查|解禁|减持|预亏|破产|退市|低于1元|终止收购|违规|下调|处罚")


def _contains_board_safe(text: str, bname: str) -> bool:
    """带词边界与泛化词上下文保护的板块命中判断（防 AI 撞 ST、防『综合/教育』撞普通动词）。"""
    if not text or not bname or len(bname) < 2:
        return False
    if bname == text.strip():
        return True
    if _ASCII_TOKEN_RE.match(bname):
        pat = rf"(?<![A-Za-z0-9]){re.escape(bname)}(?![A-Za-z0-9])"
        return bool(re.search(pat, text, re.IGNORECASE))
    if bname in AMBIGUOUS_GENERIC_BOARDS:
        pat = rf"{re.escape(bname)}(?:板块|行业|概念|赛道|指数|ETF|龙头|股)"
        return bool(re.search(pat, text))
    return bname in text


def match_boards_in_text(
    text: str,
    board_dict: Dict[str, dict],
    *,
    explicit_boards: Sequence[str] = (),
    max_hits: int = 2,
) -> List[str]:
    """从显式指定列表 + 标准板块名 + 产业同义词表精确对齐至 board_dict 中的板块名（L2 优先）。"""
    s = str(text or "").strip()
    hits: List[str] = []

    def _push(cand: str) -> None:
        c = str(cand or "").strip()
        if c and c in board_dict and c not in hits:
            hits.append(c)

    for eb in explicit_boards or ():
        eb_s = str(eb or "").strip()
        if eb_s in board_dict:
            _push(eb_s)
        else:
            for pat, targets in BOARD_ALIASES:
                if re.search(pat, eb_s, re.IGNORECASE):
                    for t in targets:
                        _push(t)
        if len(hits) >= max_hits:
            return hits[:max_hits]

    if not s:
        return hits[:max_hits]

    ordered_names = sorted(
        (k for k in board_dict.keys() if len(k) >= 2),
        key=lambda k: (0 if board_dict[k].get("level") == "L2" else 1, -len(k), k),
    )
    for bname in ordered_names:
        if _contains_board_safe(s, bname):
            _push(bname)
            if len(hits) >= max_hits:
                return hits[:max_hits]

    for pat, targets in BOARD_ALIASES:
        if re.search(pat, s, re.IGNORECASE):
            for t in targets:
                _push(t)
                if len(hits) >= max_hits:
                    return hits[:max_hits]

    return hits[:max_hits]


def infer_impact(title: str, explicit_impact: Optional[str] = None) -> str:
    if explicit_impact in ("利好", "利空", "中性"):
        return explicit_impact
    t = str(title or "")
    if _BEAR_KW_RE.search(t):
        return "利空"
    if _BULL_KW_RE.search(t):
        return "利好"
    return "中性"


def evaluate_lihao_fade(
    *,
    impact: str,
    priced_status: str,
    matched_boards: Iterable[str],
    board_dict: Dict[str, dict],
) -> Tuple[bool, str]:
    """交叉量价自动识别『已定价利好却收跌出逃/下跌换手虚正』的利好兑现陷阱（[LIHAO_FADE]）。"""
    if impact != "利好" or priced_status != "PRICED_IN":
        return False, ""
    faded_names: List[str] = []
    for bn in matched_boards:
        bi = board_dict.get(bn)
        if not isinstance(bi, dict):
            continue
        pct = bi.get("pct")
        flow = bi.get("flow_yi")
        d1 = bi.get("d1")
        fp = bool(bi.get("false_pos_tag"))
        if pct is None:
            continue
        pct_f = float(pct)
        flow_f = float(flow) if flow is not None else 0.0
        d1_f = float(d1) if d1 is not None else 0.0
        if (pct_f <= -0.5 and (flow_f <= -3.0 or d1_f < 0 or fp)) or (pct_f <= -1.2):
            faded_names.append(bn)
    if not faded_names:
        return False, ""
    return True, f"[LIHAO_FADE·利好不涨/兑现:{'、'.join(faded_names)}]"

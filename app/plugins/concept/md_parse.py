# -*- coding: utf-8 -*-
"""concept · Markdown 知识库表格/状态机/链位/板块规则纯解析器（零 IO 与零 db/common）。"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

NameResolver = Callable[[str], str]

# 唯一显式生命周期状态机（废弃历史单期补丁词如“万科收复”“农化续强”）
STAGE_ENUMS: tuple[str, ...] = ("发酵", "主升", "分歧", "退潮", "二波", "归档")
STAGE_HEAT_MAP: dict[str, str] = {
    "主升": "hot",
    "二波": "hot",
    "发酵": "warm",
    "分歧": "warm",
    "退潮": "cool",
    "归档": "cool",
}
STOCK_ROLE_ENUMS: tuple[str, ...] = ("容量中军", "情绪先锋", "连板高标", "产业链配套")
STOCK_PURITY_ENUMS: tuple[str, ...] = ("主业核心", "参股", "蹭概念", "公告证伪")

# 仅用于未带显式 stage_enum 的历史旧档语义兜底（严禁塞入个股/单期事件补丁词）
_LEGACY_COOL_KEYS = ("降温", "回撤", "蓄势", "退潮", "防守", "冷却", "归档", "破位", "破线", "全破", "同跌", "跟跌", "失守", "证伪", "夭折", "结束", "回落", "份额转出", "底部", "未验")
_LEGACY_HOT_HEAD_KEYS = ("主升", "二波", "量产元年", "独立主线", "分化上行", "防御回补")
_LEGACY_HOT_KEYS = ("催化", "放量", "启动", "量产", "点火", "收复", "站线", "续强", "钱进场", "钱回补")
_LEGACY_TAIL_DOWN_KEYS = ("分歧", "回调", "回落", "分化", "未进", "未起", "未验", "未续", "未认", "试水", "待开工", "等新车", "无公告", "无新催化", "钱撤", "钱续撤", "钱先撤", "回吐")
_LEGACY_NEG_TAIL_KEYS = ("结束", "证伪", "夭折", "失守", "破位", "全破", "破线扩", "无公告", "无新催化", "钱续撤", "钱撤")

# 默认内置兜底映射（优先由外部 _data/concept_config.json 覆盖；已修复 TFLN 886084.TI 与 CPO 886033.TI 串码）
_SLUG_SECTOR_MAP: dict[str, str] = {
    "物理AI": "999001.TI", "AI应用数据要素": "999002.TI", "极端天气厄尔尼诺链": "999018.TI", "兵装重组": "886101.TI", "AI短剧出版传媒": "886060.TI",
    "房地产现房销售": "881153.TI", "汽车华为智行链": "885834.TI", "稀土永磁": "885343.TI", "磷化铟InP": "881129.TI", "PCB覆铜板": "884092.TI",
    "MLCC": "886112.TI", "薄膜铌酸锂TFLN": "884262.TI", "光纤光缆": "886084.TI", "光通信CPO": "886033.TI", "玻璃基板": "886111.TI", "CRO创新药": "885927.TI",
    "风电海上风电": "881280.TI", "光伏反内卷": "881279.TI", "数字货币稳定币": "885866.TI", "中药": "881141.TI", "铜工业金属": "884054.TI",
    "量子安全": "885730.TI", "大消费扩内需": "881160.TI", "国产DUV光刻机量产": "886054.TI", "电子特气": "881172.TI", "光刻胶": "885864.TI",
    "先进存储DRAM": "886042.TI", "固态电池": "886032.TI", "商业航天": "886078.TI",
}
_THS_CODE_RE, _NUM_RE = re.compile(r"\b(\d{6}\.(?:TI|SH|SZ|BJ))\b"), re.compile(r"[+\-\u2212]\s*\d+(?:\.\d+)?")
_STAGE_DAYS_RE = re.compile(r"[（(]\s*(\d+)\s*(?:d|D|天|交易日)\s*[）)]")
_TARGET_META_RE = re.compile(r"^([^\[\]【】（）()]+?)(?:\s*[\[【]([^\]】]+)[\]】])?$")
_CHAIN_OUTER_SEP, _CHAIN_INNER_SEP = "/+→、，；;", "/、，；;"
_CHAIN_LABEL_MARK_RE, _ASCII_WORD_RE = re.compile(r"[：=]"), re.compile(r"[0-9A-Za-z]")

_clean = lambda s: re.sub(r"\*\*", "", s or "").strip()
_field = lambda d, *keys: next((v for k in keys for hk, v in d.items() if k in hk), "")
_pick_section = lambda secs, *kws: next((s for s in secs if any(k in s["title"] for k in kws)), None)
_extract_updated = lambda md: m.group(1) if (m := re.search(r"最后更新[：:]\s*(\d{4}-\d{2}-\d{2})", md or "")) else ""
_watch_kind = lambda amv: "bull" if (s := _clean(amv)).startswith("多") else ("bear" if s.startswith("空") else "na")
_safe_slug = lambda slug: None if not (s := str(slug or "").strip()) or s in (".", "..") or any(ch in s for ch in '/\\:*?"<>|') else s


def _stage_short(stage: str) -> str:
    c = _clean(stage)
    if not c:
        return ""
    no_days = _STAGE_DAYS_RE.sub("", c)
    short = re.sub(r"[（(].*$", "", no_days).strip(" ·・")
    short = re.sub(r"[·・]{2,}", "·", short)
    return short or c


def _match_stage_enum(head_token: str) -> str:
    tok = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]+", "", head_token or "").strip()
    if tok in STAGE_ENUMS:
        return tok
    if tok.startswith("主升"):
        return "主升"
    if tok.startswith("二波"):
        return "二波"
    if tok.startswith("发酵"):
        return "发酵"
    if tok.startswith("分歧"):
        return "分歧"
    if tok.startswith("退潮"):
        return "退潮"
    if tok in ("已归档", "待归档") or tok.startswith("归档"):
        return "归档"
    return ""


def _legacy_heat(short: str) -> str:
    parts = re.split(r"[·・]", short)
    head, tail = (parts[0].strip() if parts else ""), "·".join(parts[1:])
    if any(k in head for k in _LEGACY_COOL_KEYS):
        return "warm" if "破位回补" in head else "cool"
    if any(k in tail for k in _LEGACY_NEG_TAIL_KEYS):
        return "cool"
    if any(k in head for k in _LEGACY_HOT_HEAD_KEYS):
        return "hot"
    if any(k in head for k in _LEGACY_HOT_KEYS) or any(k in tail for k in ("钱进场", "钱回补")):
        return "warm" if any(k in tail for k in _LEGACY_TAIL_DOWN_KEYS) else "hot"
    return "warm"


def parse_stage_state(stage: str) -> tuple[str, int | None, str, str]:
    """解析生命周期状态列 -> (stage_enum, days_in_stage, stage_short, heat)。"""
    cleaned = _clean(stage)
    m_days = _STAGE_DAYS_RE.search(cleaned)
    days_in_stage = int(m_days.group(1)) if m_days else None
    short = _stage_short(cleaned)
    head = re.split(r"[·・]", short)[0].strip() if short else ""
    stage_enum = _match_stage_enum(head)
    heat = STAGE_HEAT_MAP[stage_enum] if stage_enum else _legacy_heat(short)
    return stage_enum, days_in_stage, short, heat


def _heat(stage: str) -> str:
    return parse_stage_state(stage)[3]


def _parse_target_token(raw_tok: str) -> tuple[str, str, str]:
    tok = _clean(raw_tok)
    if not tok:
        return "", "", ""
    m = _TARGET_META_RE.match(tok)
    if not m:
        return tok, "", ""
    name = m.group(1).strip()
    meta_raw = (m.group(2) or "").strip()
    role, purity = "", ""
    if meta_raw:
        for seg in re.split(r"[·・/|、,，\s]+", meta_raw):
            s = seg.strip()
            if not s:
                continue
            if s in STOCK_ROLE_ENUMS and not role:
                role = s
            elif s in STOCK_PURITY_ENUMS and not purity:
                purity = s
            elif not role:
                role = s
    return name, role, purity


def _split_targets(cell: str) -> list[str]:
    s = _clean(cell)
    if not s or s == "—":
        return []
    out: list[str] = []
    for raw in re.split(r"[/、]", s):
        nm, _, _ = _parse_target_token(raw)
        if nm:
            out.append(nm)
    return out


def _resolve_code(name: str, name_to_code: NameResolver | None) -> str:
    try:
        return str(name_to_code(name) or "") if callable(name_to_code) else ""
    except Exception:  # noqa: BLE001
        return ""


def _targets_detail(cell: str, n2c: NameResolver | None = None) -> list[dict[str, Any]]:
    s = _clean(cell)
    if not s or s == "—":
        return []
    out: list[dict[str, Any]] = []
    for raw in re.split(r"[/、]", s):
        nm, role, purity = _parse_target_token(raw)
        if not nm:
            continue
        item: dict[str, Any] = {"name": nm, "code": _resolve_code(nm, n2c)}
        if role:
            item["role"] = role
        if purity:
            item["purity"] = purity
        out.append(item)
    return out


_table_dicts = lambda lines: [{h[i]: (r[i] if i < len(r) else "") for i in range(len(h))} for r in rows] if (t := _table(lines)) and (h := t[0]) and (rows := t[1]) is not None else []
_watch_sectors = lambda sectors: [{"name": _THS_CODE_RE.sub("", p).strip(" ·,，/\t") or p, "code": (codes[0] if (codes := _THS_CODE_RE.findall(p)) else "")} for p in (x.strip() for x in re.split(r"\s*/\s*", _clean(sectors)) if x.strip())]


def _name_slug(cell):
    raw = (cell or "").strip()
    if not (m := re.match(r"\[([^\]]+)\]\(([^)]+)\)", raw)):
        return _clean(raw), None
    slug = next((p for p in m.group(2).strip().replace("\\", "/").split("/") if p and p not in (".", "..")), "")
    return _clean(m.group(1).strip()), (_safe_slug(slug) or None)


def _sections(md: str) -> list[dict]:
    secs, cur = [], {"title": "", "lines": []}
    for ln in md.splitlines():
        if m := re.match(r"^#{2,3}\s+(.*)$", ln):
            secs.append(cur)
            cur = {"title": m.group(1).strip(), "lines": []}
        else:
            cur["lines"].append(ln)
    return [s for s in (*secs, cur) if s["title"]]


def _table(lines):
    raw: list[list[str]] = []
    started = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("|") and s.endswith("|"):
            started = True
            raw.append([c.strip() for c in s.strip("|").split("|")])
        elif started:
            break
    raw = [r for r in raw if not all(re.fullmatch(r":?-{2,}:?", c or "-") for c in r)]
    return (raw[0], raw[1:]) if len(raw) >= 2 else ([], [])


def _watch_deltas(amv) -> list[float]:
    out = []
    for m in _NUM_RE.findall(_clean(amv)):
        try:
            out.append(float(m.replace("\u2212", "-").replace(" ", "")))
        except ValueError:
            pass
    return out


def _chain_split(text: str, seps: str) -> list[str]:
    out, buf = [], []
    for i, ch in enumerate(text):
        latin = ch == "/" and 0 < i < len(text) - 1 and _ASCII_WORD_RE.match(text[i - 1]) and _ASCII_WORD_RE.match(text[i + 1])
        if ch in seps and not latin:
            if tok := "".join(buf).strip():
                out.append(tok)
            buf = []
        else:
            buf.append(ch)
    if tok := "".join(buf).strip():
        out.append(tok)
    return out


def _chain_segments(text: str) -> list[tuple[str, bool]]:
    segs, buf, depth = [], [], 0

    def flush(in_grp: bool) -> None:
        if tok := "".join(buf).strip():
            segs.append((tok, in_grp))
        buf.clear()

    for ch in text:
        if ch in "（(":
            flush(False) if depth == 0 else buf.append(ch)
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
            flush(True) if depth == 0 else buf.append(ch)
        else:
            buf.append(ch)
    flush(False)
    return segs


def _chain_item(tok: str, in_group: bool, n2c: NameResolver | None, as_label: bool = False, allow_trim: bool = False) -> dict:
    code = ""
    if not as_label:
        code = _resolve_code(tok, n2c)
        if not code and allow_trim and callable(n2c):
            code = next((c for end in range(len(tok) - 1, 1, -1) if (c := _resolve_code(tok[:end], n2c))), "")
    return {"name": tok, "code": code, "kind": "stock" if code else "label", "in_group": bool(in_group)}


def _chain_detail(cell, name_to_code: NameResolver | None = None) -> list[dict]:
    if not (text := _clean(cell)) or text == "—":
        return []
    out: list[dict] = []
    for seg, in_grp in _chain_segments(text):
        seps = _CHAIN_INNER_SEP if in_grp else _CHAIN_OUTER_SEP
        if m := _CHAIN_LABEL_MARK_RE.search(seg):
            out.extend(_chain_item(t, in_grp, name_to_code, as_label=True) for t in _chain_split(seg[:m.start()], seps))
            out.extend(_chain_item(t, in_grp, name_to_code, as_label=not in_grp, allow_trim=True) for t in _chain_split(seg[m.end():], seps))
        else:
            out.extend(_chain_item(t, in_grp, name_to_code, as_label=not in_grp) for t in _chain_split(seg, seps))
    return out


def _sector_resolve(tok, names: Mapping[str, str]):
    if not tok:
        return None, "", ""
    if tok in names:
        return names[tok], "精确", tok
    if (tok + "概念") in names:
        return names[tok + "概念"], "加概念", tok + "概念"
    hits = [n for n in names if tok in n]
    return (names[hits[0]], "唯一包含", hits[0]) if len(hits) == 1 else (None, "", "")


def _active_sectors(
    name,
    names: Mapping[str, str],
    slug: str | None = None,
    slug_sector_map: Mapping[str, str] | None = None,
) -> list[dict]:
    smap = _SLUG_SECTOR_MAP if slug_sector_map is None else slug_sector_map
    if slug and slug in smap and names:
        target_code = smap[slug]
        if hit := next(((nm, c) for nm, c in names.items() if c == target_code), None):
            return [{"name": hit[0], "code": hit[1], "src": "主参照"}]
    for t in sorted({x.strip() for x in re.split(r"[/、·]", name or "") if x.strip()}, key=lambda x: (-len(x), x)):
        code, src, real = _sector_resolve(t, names)
        if code:
            return [{"name": real, "code": code, "src": src}]
    return []


def _build_sector_map(active, watch) -> dict:
    codes = {c: w["name"] for w in watch for c in w.get("codes", [])}
    names: list[str] = []
    for a in active:
        for s in a.get("sectors_list") or []:
            if isinstance(s, dict) and s.get("code"):
                codes.setdefault(s["code"], a["name"])
        for tok in (a["name"], *(t.strip() for t in re.split(r"[/、]", a["name"]) if t.strip())):
            if tok not in names:
                names.append(tok)
    return {"codes": codes, "names": names}

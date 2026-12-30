# -*- coding: utf-8 -*-
"""report_builder 纸面解析、语义分块、表格着色与整页组装子模块。"""
from __future__ import annotations

import re
from datetime import datetime
from html import escape as esc, unescape as unesc
from markdown import markdown

COLOR_MARKS = {"r": "#c0392b", "y": "#8a6a00", "g": "#1e7a52", "x": "#888"}
SWIM_SYMBOLS = {"\u25cf": "#c0392b", "\u25cb": "#9a7114", "\u00b7": "#888", "\u00d7": "#bbb"}
UP_COLOR = "#c0392b"
DOWN_COLOR = "#1e7a52"
BRIEF_LABELS = ("数据时点", "口径", "温度", "指令", "执行说明", "备注")
DISCLAIMER = (
    "本报告由 TdxClaw 报告管线离线生成，数据源见正文各处标注；"
    "内容仅用于个人研究与复盘记录，不构成任何投资建议，据此操作风险自负。"
)

_TITLE_DATE = re.compile(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})")
_TITLE_FULL = re.compile(r"^\s*(.*?)[\s　]*(\d{4}[-年]\d{1,2}[-月]\d{1,2})\s*[（(]([^）)]*)[）)]\s*$")
_WEEKDAY = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_TONES = (
    ("情景", "scenario"), ("应对", "scenario"), ("温度", "temp"), ("消息", "news"),
    ("板块", "sector"), ("复板块", "sector"), ("情绪", "mood"), ("选股", "pick"),
    ("池内", "pool"), ("买点", "pool"), ("持仓", "hold"), ("纪律", "hold"),
    ("五日线", "signal"), ("信号", "signal"), ("盯盘", "watch"), ("明日", "watch"),
    ("自查", "check"), ("收尾", "check"),
)
_MAJOR_TONES = ("temp", "sector", "mood", "hold", "scenario")
SEC_NUM_RE = re.compile(r"^\s*([〇零一二三四五六七八九十\d]{1,3})\s*[、\.．]\s*(.+)$")
SEC_NOTE_RE = re.compile(r"[（(]([^）)]*)[）)]\s*$")
_PCT_KEYS = ("涨跌", "当日", "3日", "5日", "距锚", "涨幅", "跌幅")
_NUM_KEYS = ("家数", "收盘", "成交额", "得分", "量", "成本", "价格", "股数", "板")
_SEMANTIC_BLOCKS = (
    ("🎯", "takeaway"), ("🚨", "alert"), ("📌", "keycard"),
    ("⚠", "warning"), ("💡", "highlight"), ("📊", "highlight"),
)


def fix_lists(md_text: str) -> str:
    lines, out = md_text.split("\n"), []
    for i, line in enumerate(lines):
        out.append(line)
        cur = line.strip()
        nx = lines[i + 1].strip() if i + 1 < len(lines) else ""
        is_list = nx.startswith(("- ", "* ", "+ ")) or bool(re.match(r"^\d+\.\s", nx))
        if (
            cur and nx and is_list
            and not cur.startswith((">", "#", "|", "- ", "* ", "+ "))
            and not re.match(r"^\d+\.?\.\s|^\d+\.\s", cur)
        ):
            out.append("")
    return "\n".join(out)


def colorize_td_symbols(html: str) -> str:
    def repl(m):
        cell = m.group(0)
        for sym, c in SWIM_SYMBOLS.items():
            if sym in cell:
                cell = cell.replace(sym, f'<span class="sw" style="color:{c}">{sym}</span>')
        return cell
    return re.sub(r"<t[dh][^>]*>.*?</t[dh]>", repl, html, flags=re.S)


def colorize_td_pct(html: str) -> str:
    pct_re = re.compile(r"(?<![\d.])([+＋]|[-−－–])(\d+(?:\.\d+)?)\s*[%％]")

    def sub(mm):
        sign, num = mm.group(1), mm.group(2)
        up = sign in ("+", "\uff0b")
        cls = "pct pct--up" if up else "pct pct--down"
        tail = mm.group(0)[len(sign) + len(num):]
        return f'<span class="{cls}" style="color:{UP_COLOR if up else DOWN_COLOR}">{sign}{num}{tail}</span>'

    def repl(m):
        parts = re.split(r"(<[^>]+>)", m.group(0))
        return "".join(p if p.startswith("<") else pct_re.sub(sub, p) for p in parts)

    return re.sub(r"<t[dh][^>]*>.*?</t[dh]>", repl, html, flags=re.S)


def apply_color_marks(html: str) -> str:
    if html:
        for k, c in COLOR_MARKS.items():
            tpl = lambda m, k=k, c=c: f'<span class="cm cm-{k}" style="color:{c}">{m.group(1)}</span>'
            html = re.sub(r"\{" + k + r"\}(.+?)\{" + k + r"\}", tpl, html, flags=re.S)
            html = re.sub(r"\{" + k + r"\}([^{}\n]*)$", tpl, html, flags=re.M)
    return html


def strip_tags(s: str) -> str:
    return unesc(re.sub(r"<[^>]+>", "", s or ""))


def md_inline(text: str) -> str:
    try:
        h = markdown(text or "", extensions=[], output_format="html5").strip()
    except Exception:  # noqa: BLE001
        return esc(text or "")
    return re.sub(r"(^<p>|</p>$)", "", h)


def resolve_title_date(title: str, date_override: str | None = None) -> str:
    if date_override:
        return date_override
    if m := _TITLE_DATE.search(title or ""):
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return datetime.now().strftime("%Y-%m-%d")


def weekday_of(date_ymd: str) -> str:
    try:
        return _WEEKDAY[datetime.strptime(date_ymd, "%Y-%m-%d").weekday()]
    except Exception:  # noqa: BLE001
        return ""


def extract_title_and_meta(md_text: str) -> tuple[str, str, str, str]:
    lines = md_text.split("\n")
    title, date_str, custom_meta, content_start = "", "", "", 0
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("# ") and not title:
            title, content_start = s[2:].strip(), i + 1
        elif s.startswith("📅") and not custom_meta:
            custom_meta, content_start = s, i + 1
        elif s.lower().startswith(("date:", "日期:")):
            date_str, content_start = s.split(":", 1)[1].strip(), max(content_start, i + 1)
        elif (s == "" and content_start <= i + 1) or not title:
            continue
        else:
            break
    if not title:
        for line in lines:
            s = line.strip()
            if s and not s.startswith(("date:", "日期:", "📅")):
                title = s.lstrip("#").strip()
                break
    if not date_str and not custom_meta:
        date_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")
    return title, date_str, "\n".join(lines[content_start:]).strip(), custom_meta


def parse_temp(text: str) -> dict[str, str] | None:
    if not (m := re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[°度]?\s*[CcC℃]?\s*(.*)$", text or "")):
        return None
    val, rest = float(m.group(1)), (m.group(2) or "").strip()
    m2 = re.search(r"[（(]([^）)]*)[）)]", rest)
    label, meta = (rest[:m2.start()].strip(" ··-—"), m2.group(1).strip()) if m2 else (rest, "")
    band = "cold" if val < 20 else "cool" if val < 40 else "mid" if val < 60 else "warm" if val < 80 else "hot"
    return {"val": f"{val:g}", "label": label.strip(" ·"), "meta": meta, "band": band}


def extract_briefing(md_text: str) -> tuple[list[tuple[str, str]], dict[str, str] | None, str]:
    lines, items, temp = md_text.split("\n"), [], None
    i = next((idx for idx, ln in enumerate(lines) if ln.strip()), len(lines))
    start, j = None, i
    while j < len(lines):
        s = lines[j].strip()
        if s.startswith("#"):
            break
        if s.startswith(">"):
            body = s.lstrip(">").strip()
            m = re.match(r"^\*{0,2}\s*([^：:]{2,8}?)\s*[：:]\s*(.+)$", body, re.S)
            label, text = (m.group(1).strip(), m.group(2).strip()) if (m and m.group(1).strip() in BRIEF_LABELS) else (None, body)
            if label is None and "**本次" in body[:12]:
                label = "备注"
            if label is None:
                break
            start = j if start is None else start
            if label == "温度" and (parsed := parse_temp(text)) is not None:
                temp = parsed
                j += 1
                continue
            items.append((label, text))
            j += 1
        elif s == "":
            j += 1
        else:
            break
    if not items and temp is None:
        return [], None, md_text
    s_idx = j if start is None else start
    return items, temp, "\n".join(lines[:s_idx] + lines[j:])


def parse_title(title: str) -> tuple[str, str, str, list[str]]:
    t = (title or "").strip()
    if not (m := _TITLE_FULL.match(t)):
        return t, "", "", []
    prefix, date_raw, inner = m.group(1).strip(), m.group(2), m.group(3).strip()
    d = _TITLE_DATE.search(date_raw)
    date = f"{d.group(1)}-{int(d.group(2)):02d}-{int(d.group(3)):02d}" if d else date_raw
    m2 = re.match(r"^\s*(周[一二三四五六日天]|星期[一二三四五六日天])\s*[·•、,，\-—]?\s*(.*)$", inner)
    wd, rest = (m2.group(1).replace("星期", "周").replace("周天", "周日"), m2.group(2)) if m2 else ("", inner)
    chips = [c.strip() for c in re.split(r"[·•|｜]", rest) if c.strip()]
    return (prefix or "每日复盘"), date, (wd or weekday_of(date)), chips


def build_masthead(
    title: str, date_str: str, custom_meta: str, items: list[tuple[str, str]],
    temp: dict[str, str] | None, *, date_override: str | None = None,
) -> str:
    prefix, date, weekday, chips = parse_title(title)
    if not date:
        date = resolve_title_date(title, date_override)
        weekday = weekday_of(date)
    head_line, prefix_show = ("<i>·</i>".join(esc(c) for c in chips), prefix or "每日复盘") if chips else (esc(unesc(title)), "每日复盘")
    date_line = esc(date) + (f" · {esc(weekday)}" if weekday else "")
    temp_html = ""
    if temp:
        meta = f'<div class="temp-meta">{esc(temp["meta"])}</div>' if temp["meta"] else ""
        temp_html = (
            f'<div class="temp" data-band="{temp["band"]}"><div class="temp-val">{esc(temp["val"])}<i>°C</i></div>'
            f'<div class="temp-lab">{esc(temp["label"] or "—")}</div>{meta}</div>'
        )
    bis = "".join(f'<dl class="bi"><dt>{esc(lb)}</dt><dd>{md_inline(tx)}</dd></dl>' for lb, tx in items)
    brief_html = (
        f'<div class="brief{" is-solo" if not temp_html else ""}">{temp_html}<div class="brief-items">{bis}</div></div>'
        if bis else (f'<div class="brief is-solo">{temp_html}</div>' if temp_html else "")
    )
    foot = esc(unesc(custom_meta)) if custom_meta else (f"数据日期 {date_line}" if date else "")
    return (
        f'<header class="masthead"><div class="mh-band"><div class="mh-bar">'
        f'<span class="mh-brand">{esc(prefix_show)}<i>DAILY REVIEW</i></span><span class="mh-date">{date_line}</span></div>'
        f'<h1 class="mh-title">{head_line}</h1>{f"<div class=\"mh-foot\">{foot}</div>" if foot else ""}</div>{brief_html}</header>'
    )


def decorate_sections(html: str) -> str:
    out = []
    for p in re.split(r"(?=<h2>)", html):
        if not (m := re.match(r"<h2>(.*?)</h2>", p, re.S)):
            out.append(p)
            continue
        raw = strip_tags(m.group(1))
        num, title, note = "", raw, ""
        if mn := SEC_NUM_RE.match(raw):
            num, title = mn.group(1), mn.group(2).strip()
        if mnote := SEC_NOTE_RE.search(title):
            note, title = mnote.group(1).strip(), title[:mnote.start()].strip()
        tone = next((t for k, t in _TONES if k in raw), "note")
        cls = f'sec sec--{"major" if tone in _MAJOR_TONES else "minor"} tone-{tone}'
        head = (
            '<h2 class="sec-h">'
            + (f'<span class="s-num">{esc(num)}</span>' if num else "")
            + f'<span class="s-t">{esc(title)}</span>'
            + (f'<span class="s-note">{esc(note)}</span>' if note else "")
            + '<span class="s-rule"></span></h2>'
        )
        out.append(f'<section class="{cls}">{head}{p[m.end():]}</section>')
    return "".join(out)


def _col_kind(text: str, idx: int) -> str:
    t = (text or "").strip()
    if idx == 0:
        return "lbl"
    if any(k in t for k in _PCT_KEYS):
        return "num pctcol"
    if any(k in t for k in _NUM_KEYS) or re.fullmatch(r"[\d\.,]+", t):
        return "num"
    return ""


def _add_classes(block: str, tag: str, kinds: list[str]) -> str:
    idx = [0]

    def _r(m):
        i = idx[0]
        idx[0] += 1
        k = kinds[i] if i < len(kinds) else ""
        if not k:
            return m.group(0)
        t = m.group(0)
        return re.sub(r'class="', f'class="{k} ', t, count=1) if 'class="' in t else f'{t[:-1]} class="{k}">'

    return re.sub(rf"<{tag}\b[^>]*>", _r, block)


def _mark_chips(block: str) -> str:
    def td_sub(m):
        cell = m.group(0)
        if ("pct " in cell or 'pct"' in cell) and re.fullmatch(r"[+＋\-−－–]\d+(?:\.\d+)?[%％]", strip_tags(cell).strip()):
            return cell.replace('class="pct ', 'class="pct chip ')
        return cell
    return re.sub(r"<td\b[^>]*>.*?</td>", td_sub, block, flags=re.S)


def enhance_tables(html: str) -> str:
    def repl(m):
        tbl = m.group(0)
        if not (hm := re.search(r"<thead[^>]*>.*?</thead>", tbl, re.S)):
            return _mark_chips(tbl)
        kinds = [_col_kind(strip_tags(t), i) for i, t in enumerate(re.findall(r"<th[^>]*>(.*?)</th>", hm.group(0), re.S))]
        tbl = tbl[:hm.start()] + _add_classes(hm.group(0), "th", kinds) + tbl[hm.end():]
        tbl = re.sub(r"<tr\b[^>]*>.*?</tr>", lambda rm: _add_classes(rm.group(0), "td", kinds), tbl, flags=re.S)
        return _mark_chips(tbl)
    return re.sub(r"<table\b[^>]*>.*?</table>", repl, html, flags=re.S)


def enhance_figures(html: str) -> str:
    def repl(m):
        attrs = m.group(1)
        if not (src := re.search(r'src="([^"]+)"', attrs)):
            return m.group(0)
        alt = re.search(r'alt="([^"]*)"', attrs)
        cap = esc(unesc(alt.group(1))) if alt else ""
        return f'<figure class="chart"><img src="{src.group(1)}" alt="{cap}">{f"<figcaption>{cap}</figcaption>" if cap else ""}</figure>'
    return re.sub(r"<p>\s*<img((?:(?!>).)*)>\s*</p>", repl, html, flags=re.S)


def apply_semantic_blocks(html: str) -> str:
    if "<blockquote>" not in html and "</blockquote>" not in html:
        return html
    out, depth, pos = [], 0, 0
    for m in re.finditer(r"<blockquote>|</blockquote>", html):
        out.append(html[pos:m.start()])
        if m.group(0) == "<blockquote>":
            rest = html[m.end():]
            cls = next((c for mark, c in _SEMANTIC_BLOCKS if rest.startswith(f"\n<p>{mark}")), "quote")
            out.append(f'<div class="{cls}">')
            depth += 1
        elif depth > 0:
            out.append("</div>")
            depth -= 1
        pos = m.end()
    out.append(html[pos:])
    out.append("</div>" * depth)
    return "".join(out)


def wrap_html(title: str, date_str: str, body_html: str, css: str, custom_meta: str = "", masthead_html: str = "") -> str:
    meta_html = custom_meta or (f"📅 {date_str}" if date_str else "")
    if not masthead_html:
        masthead_html = (
            '<header class="masthead mh-simple"><div class="mh-band">'
            f'<div class="mh-bar"><span class="mh-brand">{esc("每日复盘")}<i>REPORT</i></span></div>'
            f'<h1 class="mh-title">{esc(unesc(title))}</h1>'
            f'{f"<div class=\"mh-foot\">{esc(unesc(meta_html))}</div>" if meta_html else ""}</div></header>'
        )
    return (
        f'<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"<title>{esc(unesc(title))}</title>\n<style>\n{css}\n</style>\n</head>\n<body>\n"
        f'<div class="sheet">\n{masthead_html}\n<main class="doc">\n\n{body_html}\n\n</main>\n'
        f'<footer class="colophon">\n  <div class="disc">{esc(DISCLAIMER)}</div>\n'
        f'  <div class="mark">OFFLINE · NO-JS · report-builder v2</div>\n</footer>\n</div>\n</body>\n</html>'
    )

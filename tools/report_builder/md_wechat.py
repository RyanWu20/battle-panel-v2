# -*- coding: utf-8 -*-
"""report_builder 微信公众号内联样式片段渲染与标签配平自检子模块。"""
from __future__ import annotations

import re
from html import escape as esc, unescape as unesc
from markdown import markdown

from tools.report_builder.md_blocks import (
    SEC_NOTE_RE, SEC_NUM_RE, apply_color_marks, apply_semantic_blocks,
    colorize_td_pct, colorize_td_symbols, enhance_tables, extract_briefing,
    extract_title_and_meta, fix_lists, md_inline, parse_title, resolve_title_date,
    strip_tags, weekday_of,
)

WX_W = 677
WX_FONT = "-apple-system,'PingFang SC','Microsoft YaHei','微软雅黑','Noto Sans SC',system-ui,sans-serif"
WX_MONO = "'Cascadia Mono',Consolas,'Liberation Mono',Menlo,monospace"
WX_INK, WX_INK2, WX_INK3, WX_INK4 = "#14181D", "#39414A", "#6E767F", "#A29E96"
WX_PAPER, WX_PAPER2, WX_PAPER3 = "#FAF8F4", "#FFFFFF", "#F6F4F0"
WX_RULE, WX_RULE2, WX_ACCENT = "#E3DED5", "#C9C2B6", "#B3322A"
WX_UP, WX_DOWN, WX_GOLD, WX_BLUE = "#C0392B", "#1E7A52", "#8A6A00", "#1B3A5C"
WX_UP_BG, WX_DOWN_BG = "#FBEFEC", "#EAF4EF"

WX_P = f"margin:0 0 18px;font-size:16px;line-height:1.9;color:{WX_INK2};letter-spacing:.3px;"
WX_STRONG = f"color:{WX_INK};font-weight:700;"
WX_EM = f"color:{WX_INK3};font-style:normal;"
WX_LINK = f"color:{WX_BLUE};text-decoration:none;border-bottom:1px solid rgba(27,58,92,.35);"
WX_CODE = f"font-family:{WX_MONO};font-size:14px;background:{WX_PAPER3};color:{WX_BLUE};padding:1px 5px;border-radius:3px;"
WX_PRE = f"margin:0 0 20px;padding:12px 14px;background:{WX_PAPER3};border:1px solid {WX_RULE};border-left:3px solid {WX_RULE2};overflow-x:auto;font-size:13px;line-height:1.7;color:{WX_INK};"
WX_HR = f"margin:32px 0;border-top:1px solid {WX_RULE2};height:0;font-size:0;line-height:0;"
WX_IMG = "display:block;max-width:100%;height:auto;margin:0 auto;"
WX_TD = f"padding:8px 11px;border-bottom:1px solid {WX_RULE};vertical-align:top;line-height:1.62;font-size:13.5px;color:{WX_INK2};"
WX_TH = f"background:{WX_INK};color:#F2EFE9;font-size:12.5px;font-weight:600;letter-spacing:.08em;padding:9px 11px;text-align:left;white-space:nowrap;border:none;"
WX_TABLE_WRAP = f"margin:16px 0 22px;overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid {WX_RULE2};background:{WX_PAPER2};"
WX_TABLE = f"width:100%;border-collapse:collapse;border-spacing:0;font-size:13.5px;min-width:480px;color:{WX_INK2};"

WX_CARD = {
    "quote": f"background:{WX_PAPER3};border:1px solid {WX_RULE};border-left:3px double {WX_RULE2};padding:11px 15px;margin:15px 0;font-size:14px;line-height:1.75;color:{WX_INK2};",
    "lead": f"background:{WX_PAPER3};border:1px solid {WX_RULE};border-left:3px solid {WX_ACCENT};padding:13px 15px;margin:16px 0 22px;font-size:15px;line-height:1.85;color:{WX_INK};",
    "takeaway": f"background:#FDF6F4;border:1px solid #EBD3CD;border-left:3px solid {WX_ACCENT};padding:14px 16px;margin:18px 0;font-size:16px;line-height:1.85;color:{WX_INK};",
    "alert": f"background:#FDF1EE;border:1px solid #E8C6BF;border-left:3px solid {WX_ACCENT};padding:13px 15px;margin:16px 0;font-size:15px;line-height:1.8;color:#7E2119;",
    "keycard": f"background:#F6F9FC;border:1px solid #D3DDE6;border-left:3px solid {WX_BLUE};padding:13px 15px;margin:16px 0;font-size:15px;line-height:1.8;color:{WX_INK2};",
    "warning": f"background:{WX_PAPER3};border-left:3px dashed {WX_INK4};padding:11px 15px;margin:15px 0;font-size:14px;line-height:1.75;color:{WX_INK2};",
    "highlight": f"background:#FBF5E6;border-left:3px solid {WX_GOLD};padding:13px 15px;margin:16px 0;font-size:15px;line-height:1.8;color:{WX_INK2};",
}
WX_BAND = {"cold": "#2C6E8F", "cool": "#3F7A7A", "mid": "#6E767F", "warm": "#B07A1E", "hot": "#B3322A"}
_WX_MARK_CLASS = {"🎯": "takeaway", "🚨": "alert", "📌": "keycard", "⚠": "warning", "💡": "highlight", "📊": "highlight"}
_WX_BALANCE_TAGS = (
    "section", "div", "p", "table", "thead", "tbody", "tr", "td", "th",
    "ul", "ol", "li", "span", "strong", "em", "code", "pre", "blockquote", "h3", "h4",
)


def _wx_style_from_classes(cls: list[str]) -> str:
    st: list[str] = []

    def add(frag: str) -> None:
        if frag and frag not in st:
            st.append(frag)

    for c in cls:
        if c in WX_CARD:
            add(WX_CARD[c])
        elif c == "lbl":
            add(f"color:{WX_INK};font-weight:600;")
        elif c in ("num", "pctcol"):
            add("text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;")
        elif c == "pct":
            add("font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:.01em;")
        elif c == "chip":
            add("display:inline-block;min-width:66px;text-align:right;padding:0 6px;border-radius:2px;line-height:1.65;font-size:13px;")
            if "pct--up" in cls:
                add(f"background:{WX_UP_BG};")
            elif "pct--down" in cls:
                add(f"background:{WX_DOWN_BG};")
        elif c == "sw":
            add("font-weight:700;")
    return "".join(st)


def wechat_inline_classes(html: str) -> str:
    def repl(m):
        name, attrs = m.group(1), m.group(2)
        if 'class="' not in attrs:
            return m.group(0)
        cm = re.search(r'class="([^"]*)"', attrs)
        cls = cm.group(1).split() if cm else []
        sm = re.search(r'style="([^"]*)"', attrs)
        base = sm.group(1) if sm else ""
        extra = _wx_style_from_classes(cls)
        attrs = re.sub(r'\s*class="[^"]*"', "", attrs)
        if extra:
            merged = extra + base
            if sm:
                attrs = re.sub(r'style="[^"]*"', f'style="{merged}"', attrs, count=1)
            else:
                stripped = attrs.rstrip()
                attrs = (stripped[:-1].rstrip() + f' style="{merged}" /') if stripped.endswith("/") else (stripped + f' style="{merged}"')
        return f"<{name}{attrs}>"
    return re.sub(r"<([a-zA-Z][\w-]*)((?:\s[^>]*)?)>", repl, html)


def _wx_para_spacing(inner: str) -> str:
    out, first = [], True
    for seg in re.split(r"(?=<p>)", inner):
        if seg.startswith("<p>"):
            seg = f'<p style="{"margin:0;" if first else "margin:8px 0 0;"}">{seg[3:]}'
            first = False
        out.append(seg)
    return "".join(out)


def wx_cards(html: str) -> str:
    def repl(m):
        cls, inner = m.group(1), m.group(2)
        if cls == "quote" and re.match(r"\s*<p>\s*摘要\s*[：:]", inner):
            return '<div class="lead">' + _wx_para_spacing(inner) + "</div>"
        runs: list[tuple[str, list[str]]] = []
        for seg in re.split(r"(?=<p>)", inner):
            if not seg.strip():
                continue
            mark = None
            if seg.startswith("<p>"):
                head = seg[3:].lstrip()
                mark = next((v for k, v in _WX_MARK_CLASS.items() if head.startswith(k)), None)
            if mark and runs and runs[-1][0] == mark:
                runs[-1][1].append(seg)
            elif mark:
                runs.append((mark, [seg]))
            elif runs and runs[-1][0] == "quote":
                runs[-1][1].append(seg)
            else:
                runs.append(("quote", [seg]))
        return "".join(f'<div class="{c}">{_wx_para_spacing("".join(ps))}</div>' for c, ps in runs)
    return re.sub(r'<div class="(quote|takeaway|alert|keycard|warning|highlight)">(.*?)</div>', repl, html, flags=re.S)


def _wx_add_base(tag_html: str, base: str) -> str:
    if sm := re.search(r'style="([^"]*)"', tag_html):
        return tag_html[:sm.start()] + f'style="{base}{sm.group(1)}"' + tag_html[sm.end():]
    return f'{tag_html[:-1]} style="{base}">'


def _wx_th(tag_html: str) -> str:
    sm = re.search(r'style="([^"]*)"', tag_html)
    right = bool(sm and "text-align:right" in sm.group(1))
    style = WX_TH + ("text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;" if right else "")
    return (tag_html[:sm.start()] + f'style="{style}"' + tag_html[sm.end():]) if sm else f'{tag_html[:-1]} style="{style}">'


def wx_tables(html: str) -> str:
    def tbl_repl(m):
        tbl = re.sub(
            r"<t([hd])(?=[\s>])([^>]*)>",
            lambda t: _wx_th(t.group(0)) if t.group(1) == "h" else _wx_add_base(t.group(0), WX_TD),
            m.group(0),
        )

        def body_repl(bm):
            rows = [r for r in re.split(r"(?=<tr)", bm.group(1)) if r.startswith("<tr")]
            n, out, i = len(rows), [], 0
            for seg in re.split(r"(?=<tr)", bm.group(1)):
                if seg.startswith("<tr"):
                    if i == n - 1:
                        seg = seg.replace(f"border-bottom:1px solid {WX_RULE};", "border-bottom:none;")
                    elif i % 2 == 1:
                        seg = seg.replace('<td style="', '<td style="background:#FBF9F5;')
                    i += 1
                out.append(seg)
            return "<tbody>" + "".join(out) + "</tbody>"

        tbl = re.sub(r"<tbody>(.*?)</tbody>", body_repl, tbl, flags=re.S)
        tbl = tbl.replace("<table>", f'<table style="{WX_TABLE}">')
        return f'<section style="{WX_TABLE_WRAP}">{tbl}</section>'
    return re.sub(r"<table>.*?</table>", tbl_repl, html, flags=re.S)


def wx_figures(html: str) -> str:
    n = [0]

    def cap_html(cap: str) -> str:
        if not cap:
            return ""
        return (
            f'<p style="margin:9px 0 0;font-size:12.5px;line-height:1.6;color:{WX_INK3};'
            f'letter-spacing:.06em;text-align:center;"><span style="color:{WX_ACCENT};'
            f'font-weight:700;">图 {n[0]} · </span>{cap}</p>'
        )

    def ph_repl(m):
        n[0] += 1
        name, cap = esc(m.group(1).strip()), (esc(m.group(2).strip()) if m.group(2) else "")
        return (
            f'<section style="margin:22px 0 24px;"><section style="padding:28px 14px;border:1px dashed {WX_RULE2};'
            f'background:{WX_PAPER3};text-align:center;"><p style="margin:0;font-size:12px;letter-spacing:.06em;'
            f'color:{WX_INK3};">配图位 · 待上传微信素材库</p><p style="margin:6px 0 0;font-family:{WX_MONO};'
            f'font-size:12px;color:{WX_INK4};word-break:break-all;">{name}</p></section>{cap_html(cap)}</section>'
        )

    def img_repl(m):
        attrs = m.group(1)
        if not (src := re.search(r'src="([^"]+)"', attrs)):
            return m.group(0)
        alt = re.search(r'alt="([^"]*)"', attrs)
        cap = esc(unesc(alt.group(1))) if alt else ""
        n[0] += 1
        return f'<section style="margin:22px 0 24px;text-align:center;"><img src="{src.group(1)}" alt="{cap}" style="{WX_IMG}">{cap_html(cap)}</section>'

    html = re.sub(r"<p>\s*\[\[FIG:([^|\]]+?)(?:\|([^\]]*))?\]\]\s*</p>", ph_repl, html, flags=re.S)
    return re.sub(r"<p>\s*<img((?:(?!>).)*)>\s*</p>", img_repl, html, flags=re.S)


def wx_sections(html: str) -> str:
    out, index = [], 0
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
        top = "" if index == 0 else f"border-top:1px solid {WX_RULE};"
        chip = (
            f'<span style="display:inline-block;min-width:24px;padding:2px 7px;margin-right:10px;background:{WX_INK};'
            f'color:#FFFFFF;font-size:15px;font-weight:700;text-align:center;line-height:1.45;border-bottom:3px solid {WX_ACCENT};'
            f'font-variant-numeric:tabular-nums;vertical-align:2px;">{esc(num)}</span>'
            if num else f'<span style="display:inline-block;width:4px;height:17px;margin-right:10px;background:{WX_ACCENT};vertical-align:2px;">&nbsp;</span>'
        )
        note_html = f'<p style="margin:8px 0 0;font-size:12px;line-height:1.6;color:{WX_INK3};letter-spacing:.02em;">{esc(note)}</p>' if note else ""
        out.append(
            f'<section style="margin:36px 0 8px;padding-top:12px;{top}">'
            f'<p style="margin:0;font-size:19px;font-weight:700;color:{WX_INK};line-height:1.5;letter-spacing:.02em;">{chip}{esc(title)}</p>{note_html}</section>'
        )
        index += 1
        out.append(p[m.end():])
    return "".join(out)


def wx_blocks(html: str) -> str:
    html = re.sub(
        r"<pre><code[^>]*>",
        f'<pre style="{WX_PRE}"><code style="font-family:{WX_MONO};background:none;padding:0;color:inherit;font-size:13px;">',
        html,
    )
    for raw_tag, styled in (
        ("<pre>", f'<pre style="{WX_PRE}">'),
        ("<code>", f'<code style="{WX_CODE}">'),
        ("<p>", f'<p style="{WX_P}">'),
        ("<h3>", f'<h3 style="margin:24px 0 9px;padding-left:10px;border-left:3px solid {WX_ACCENT};font-size:16px;font-weight:700;color:{WX_INK};line-height:1.5;letter-spacing:.03em;">'),
        ("<h4>", f'<h4 style="margin:18px 0 7px;padding-left:8px;border-left:2px solid {WX_INK4};font-size:15px;font-weight:700;color:{WX_INK2};line-height:1.5;">'),
        ("<ul>", '<ul style="margin:0 0 18px;padding-left:22px;list-style:disc;">'),
        ("<ol>", '<ol style="margin:0 0 18px;padding-left:22px;list-style:decimal;">'),
        ("<li>", f'<li style="margin:6px 0;font-size:16px;line-height:1.9;color:{WX_INK2};">'),
        ("<strong>", f'<strong style="{WX_STRONG}">'),
        ("<em>", f'<em style="{WX_EM}">'),
        ("<hr>", f'<section style="{WX_HR}"></section>'),
        ("<hr />", f'<section style="{WX_HR}"></section>'),
        ("<blockquote>", f'<blockquote style="margin:15px 0;padding:11px 15px;background:{WX_PAPER3};border-left:3px solid {WX_INK4};font-size:14px;">'),
    ):
        html = html.replace(raw_tag, styled)
    html = re.sub(r"<a\s[^>]*>", lambda m: m.group(0) if 'style="' in m.group(0) else f'{m.group(0)[:-1]} style="{WX_LINK}">', html)
    html = re.sub(r"<img\s[^>]*>", lambda m: m.group(0) if 'style="' in m.group(0) else f'{m.group(0)[:-1]} style="{WX_IMG}">', html)
    return re.sub(rf'(<li style="[^"]*">)\s*<p style="{re.escape(WX_P)}">', lambda m: m.group(1) + '<p style="margin:0;">', html)


def wx_masthead(title: str, custom_meta: str, with_title: bool = True, *, date_override: str | None = None) -> str:
    _, date, weekday, _ = parse_title(title)
    if not date:
        date = resolve_title_date(title, date_override)
        weekday = weekday_of(date)
    date_line = esc(date) + (f" · {esc(weekday)}" if weekday else "")
    head = f'<p style="margin:14px 0 0;font-size:24px;line-height:1.42;font-weight:700;color:#FFFFFF;letter-spacing:.01em;">{esc(unesc(title))}</p>' if with_title else ""
    foot = f'<p style="margin:12px 0 0;font-size:12px;line-height:1.6;color:rgba(242,239,233,.62);letter-spacing:.04em;">{esc(unesc(custom_meta))}</p>' if custom_meta else ""
    return (
        f'<section style="background:{WX_INK};padding:22px 20px 20px;">'
        f'<p style="margin:0;padding-bottom:12px;border-bottom:1px solid rgba(242,239,233,.22);'
        f'font-family:{WX_MONO};font-size:12.5px;letter-spacing:.08em;color:rgba(242,239,233,.78);'
        f'font-variant-numeric:tabular-nums;">{date_line}</p>{head}{foot}</section>'
    )


def wx_brief(items: list[tuple[str, str]], temp: dict[str, str] | None) -> str:
    if not items and not temp:
        return ""
    blocks = []
    if temp:
        tone = WX_BAND.get(temp["band"], "#2C6E8F")
        meta = f'<p style="margin:4px 0 0;font-size:11.5px;line-height:1.5;color:{WX_INK3};">{esc(temp["meta"])}</p>' if temp["meta"] else ""
        blocks.append(
            f'<section style="display:inline-block;min-width:190px;margin:0 0 14px;padding:11px 14px;background:{WX_PAPER};'
            f'border:1px solid {WX_RULE2};border-left:3px solid {tone};"><p style="margin:0;font-family:{WX_MONO};'
            f'font-size:32px;line-height:1;font-weight:700;color:{tone};font-variant-numeric:tabular-nums;">'
            f'{esc(temp["val"])}<span style="font-size:14px;margin-left:2px;">°C</span></p>'
            f'<p style="margin:5px 0 0;font-size:13px;font-weight:700;color:{WX_INK};letter-spacing:.06em;">'
            f'{esc(temp["label"] or "—")}</p>{meta}</section>'
        )
    for label, text in items:
        rich = md_inline(text).replace("<strong>", f'<strong style="{WX_STRONG}">')
        blocks.append(
            f'<p style="margin:0;padding:8px 0;border-top:1px dotted {WX_RULE2};font-size:13px;line-height:1.7;color:{WX_INK2};">'
            f'<span style="display:inline-block;width:64px;font-size:11.5px;font-weight:700;letter-spacing:.1em;color:{WX_INK};">'
            f"{esc(label)}</span>{rich}</p>"
        )
    return f'<section style="padding:16px 20px 8px;background:{WX_PAPER3};border-bottom:3px double {WX_RULE2};">{"".join(blocks)}</section>'


def convert_md_to_wechat_impl(md_text: str, with_title: bool = True, *, date_override: str | None = None) -> tuple[str, str, str]:
    title, date_str, body_md, custom_meta = extract_title_and_meta(md_text)
    items, temp, body_md = extract_briefing(body_md)
    body_html = markdown(fix_lists(body_md), extensions=["tables", "fenced_code", "sane_lists"], output_format="html5")
    body_html = apply_color_marks(enhance_tables(colorize_td_pct(colorize_td_symbols(body_html))))
    body_html = wx_blocks(wx_sections(wx_figures(wx_tables(wechat_inline_classes(wx_cards(apply_semantic_blocks(body_html)))))))
    body_html = re.sub(r'\s+class="[^"]*"', "", body_html)
    fragment = (
        f'<section style="max-width:{WX_W}px;margin:0 auto;background:{WX_PAPER};font-family:{WX_FONT};'
        f'font-size:16px;line-height:1.9;color:{WX_INK2};letter-spacing:.3px;text-align:left;'
        f'word-break:break-word;-webkit-text-size-adjust:100%;">'
        + wx_masthead(title, custom_meta, with_title, date_override=date_override)
        + wx_brief(items, temp)
        + f'<section style="padding:10px 20px 26px;">{body_html}</section></section>'
    )
    return title, date_str, fragment


def wechat_selfcheck(fragment: str) -> dict:
    unbalanced = [
        f"{t} {op}/{cl}"
        for t in _WX_BALANCE_TAGS
        if (op := len(re.findall(rf"<{t}[\s>]", fragment))) != (cl := len(re.findall(rf"</{t}>", fragment)))
    ]
    return {
        "chars": len(fragment),
        "style_tags": len(re.findall(r"<style\b", fragment, re.I)),
        "class_attrs": fragment.count("class="),
        "script_tags": len(re.findall(r"<script\b", fragment, re.I)),
        "link_tags": len(re.findall(r"<link\b", fragment, re.I)),
        "on_handlers": len(re.findall(r"\son[a-z]+\s*=", fragment, re.I)),
        "shell_tags": len(re.findall(r"</?(?:html|head|body)[\s>]", fragment, re.I)),
        "unbalanced": unbalanced,
        "tables": fragment.count("<table"),
        "sections": len(re.findall(r"border-bottom:3px solid #B3322A", fragment)),
    }

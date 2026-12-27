# -*- coding: utf-8 -*-
"""concept/render.py · 概念概况 MD → 正文 HTML（白名单 HTMLParser XSS 清洗 + ≥2 字个股名 linkify，零 common 依赖）。"""
from __future__ import annotations

import html as _html
from html.parser import HTMLParser
import re
from typing import Callable

NameResolver = Callable[[str], str | None]

_ALLOWED_TAGS: frozenset[str] = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "div", "span",
    "strong", "b", "em", "i", "u", "s", "del", "code", "pre", "blockquote",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "a",
    "sup", "sub", "details", "summary",
})
_VOID_TAGS: frozenset[str] = frozenset({"br", "hr"})
_DROP_CONTENT_TAGS: frozenset[str] = frozenset({
    "script", "iframe", "object", "embed", "style", "svg", "math",
    "template", "noscript", "textarea", "title", "xmp",
})
_NO_LINKIFY_TAGS: frozenset[str] = frozenset({"a", "code", "pre"})
_SAFE_GLOBAL_ATTRS: frozenset[str] = frozenset({"class", "title", "align"})
_SAFE_TAG_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "title", "class"}),
    "th": frozenset({"colspan", "rowspan", "align", "class"}),
    "td": frozenset({"colspan", "rowspan", "align", "class"}),
    "span": frozenset({"class", "title", "data-open-kline", "data-open-name"}),
}
_CTRL_WS_RE = re.compile(r"[\x00-\x20]+")
_DANGEROUS_SCHEMES = ("javascript:", "vbscript:", "data:", "blob:", "file:")
_RAW_UNCLOSED_DANGER_RE = re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|svg|math|style)\b[^>]*>?", re.I)


def _sanitize_href(raw_val: str | None) -> str:
    val = str(raw_val or "").strip()
    if not val:
        return "#"
    norm = val
    for _ in range(3):
        nxt = _html.unescape(norm)
        if nxt == norm:
            break
        norm = nxt
    compact = _CTRL_WS_RE.sub("", norm).lower()
    if compact.startswith(_DANGEROUS_SCHEMES):
        return "#"
    if ":" in compact.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]:
        if not compact.startswith(("http://", "https://", "mailto:")):
            return "#"
    return val


class _SafeHtmlSanitizer(HTMLParser):
    """基于标准库 HTMLParser 的严格标签/属性白名单清洗器。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._out: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth > 0 or t not in _ALLOWED_TAGS:
            return
        allowed = _SAFE_TAG_ATTRS.get(t, _SAFE_GLOBAL_ATTRS)
        clean_attrs: list[str] = []
        for k, v in attrs:
            ak = (k or "").lower().strip()
            if not ak or ak.startswith("on") or ak not in allowed:
                continue
            sval = _sanitize_href(v) if ak == "href" else str(v or "")
            clean_attrs.append(f' {ak}="{_html.escape(sval, quote=True)}"')
        if t == "table":
            self._out.append('<div class="md-table-wrap">')
        suffix = " />" if t in _VOID_TAGS else ">"
        self._out.append(f"<{t}{''.join(clean_attrs)}{suffix}")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS or self._drop_depth > 0 or t not in _ALLOWED_TAGS:
            return
        if t in _VOID_TAGS:
            self.handle_starttag(t, attrs)
        else:
            self.handle_starttag(t, attrs)
            self.handle_endtag(t)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            if self._drop_depth > 0:
                self._drop_depth -= 1
            return
        if self._drop_depth > 0 or t not in _ALLOWED_TAGS or t in _VOID_TAGS:
            return
        self._out.append(f"</{t}>")
        if t == "table":
            self._out.append("</div>")

    def handle_data(self, data: str) -> None:
        if self._drop_depth == 0 and data:
            self._out.append(_html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._drop_depth == 0:
            self._out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._drop_depth == 0:
            self._out.append(f"&#{name};")

    def get_html(self) -> str:
        return "".join(self._out)


def _sanitize_html_allowlist(raw_html: str) -> str:
    txt = str(raw_html or "")
    for _ in range(6):
        prev = txt
        txt = re.sub(r"<\s*(script|iframe|style)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>", "", txt, flags=re.I)
        txt = _RAW_UNCLOSED_DANGER_RE.sub("", txt)
        if txt == prev:
            break
    parser = _SafeHtmlSanitizer()
    parser.feed(txt)
    parser.close()
    return _RAW_UNCLOSED_DANGER_RE.sub("", parser.get_html())


def _linkify_seg(text: str, name_to_code: NameResolver) -> str:
    """纯文本段内个股名 → 可点元素（最长优先 2..10 字，覆盖『柳工』等 2 字 A 股简称）。"""
    out, i, n = [], 0, len(text)
    while i < n:
        hit = next(((text[i:i + ln], c) for ln in range(min(10, n - i), 1, -1) if (c := name_to_code(text[i:i + ln]))), None)
        if hit:
            ec, en = _html.escape(str(hit[1]), quote=True), _html.escape(str(hit[0]), quote=True)
            out.append(f'<span class="k-name" data-open-kline="{ec}" data-open-name="{en}" title="{ec} · 点击看 K 线">{en}</span>')
            i += len(hit[0])
        else:
            out.append(_html.escape(text[i], quote=False))
            i += 1
    return "".join(out)


def linkify_stock_names(html: str, name_to_code: NameResolver | None = None) -> str:
    """概念概况正文里的个股名 → 可点元素（仅处理标签外文本，跳过 a/code/pre 内部）。"""
    if not html or "k-name" in html or not callable(name_to_code):
        return html
    out: list[str] = []
    skip_depth = 0
    for seg in re.split(r"(<[^>]*>)", html):
        if not seg:
            continue
        if seg.startswith("<"):
            m = re.match(r"<\s*(/?)\s*([A-Za-z0-9]+)", seg)
            if m:
                is_end, tname = bool(m.group(1)), m.group(2).lower()
                if tname in _NO_LINKIFY_TAGS and not seg.rstrip().endswith("/>"):
                    skip_depth = max(0, skip_depth - 1) if is_end else (skip_depth + 1)
            out.append(seg)
        elif skip_depth == 0 and seg.strip():
            out.append(_linkify_seg(_html.unescape(seg), name_to_code))
        else:
            out.append(seg)
    return "".join(out)


def md_to_html(md_text: str, name_to_code: NameResolver | None = None) -> str:
    """概念概况 MD → 正文 HTML（包裹 .md-table-wrap、白名单 XSS 清洗与个股名 linkify）。"""
    import markdown  # noqa: PLC0415

    raw_html = markdown.markdown(md_text or "", extensions=["tables", "fenced_code", "sane_lists"], output_format="html5")
    clean_html = _sanitize_html_allowlist(raw_html)
    return linkify_stock_names(clean_html, name_to_code)

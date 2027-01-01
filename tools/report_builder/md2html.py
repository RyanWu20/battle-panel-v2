#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""md2html.py — 内迁版 report-builder v2（纸面 HTML + 公众号内联样式片段统一入口）。

保留冻结公共接口：
  extract_title_and_meta(md_text) -> (title, date_str, body_md, custom_meta)
  colorize_td_symbols(html)       -> html
  colorize_td_pct(html)           -> html
  apply_color_marks(html)         -> html
  convert_md_to_html(md_text, css) -> (title, date_str, html)
  convert_md_to_wechat(md_text, with_title=True) -> (title, date_str, fragment)
  wechat_selfcheck(fragment)      -> dict
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from markdown import markdown

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PANEL_V2_ROOT = str(Path(SCRIPT_DIR).resolve().parents[1])
if PANEL_V2_ROOT not in sys.path:
    sys.path.insert(0, PANEL_V2_ROOT)

from tools.fin_assistant import fin_paths  # noqa: E402
from tools.report_builder.md_blocks import (  # noqa: E402
    BRIEF_LABELS, COLOR_MARKS, DISCLAIMER, DOWN_COLOR, SWIM_SYMBOLS, UP_COLOR,
    apply_color_marks, apply_semantic_blocks, build_masthead, colorize_td_pct,
    colorize_td_symbols, decorate_sections, enhance_figures, enhance_tables,
    extract_briefing, extract_title_and_meta, fix_lists, md_inline, parse_temp,
    parse_title, resolve_title_date, strip_tags, wrap_html,
)
from tools.report_builder.md_wechat import (  # noqa: E402
    convert_md_to_wechat_impl, wechat_inline_classes, wechat_selfcheck,
)

CSS_PATH = os.path.join(SCRIPT_DIR, "report.css")
_DATE_OVERRIDE: str | None = None


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def load_css() -> str:
    if os.path.exists(CSS_PATH):
        with open(CSS_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return ""


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*]', "", name or "")).strip()
    return cleaned[:80] if len(cleaned) > 80 else cleaned


def get_output_dir() -> str:
    return str(fin_paths.legacy_daily_review_dir())


def title_date(title: str) -> str:
    return resolve_title_date(title, _DATE_OVERRIDE)


def convert_md_to_html(md_text: str, css: str) -> tuple[str, str, str]:
    title, date_str, body_md, custom_meta = extract_title_and_meta(md_text)
    items, temp, body_md = extract_briefing(body_md)
    body_html = markdown(
        fix_lists(body_md),
        extensions=["tables", "fenced_code", "codehilite", "sane_lists"],
        output_format="html5",
    )
    body_html = apply_color_marks(enhance_tables(colorize_td_pct(colorize_td_symbols(body_html))))
    body_html = re.sub(r"(<table>)", r'<div class="table-wrapper">\1', body_html)
    body_html = re.sub(r"(</table>)", r"\1</div>", body_html)
    body_html = decorate_sections(enhance_figures(apply_semantic_blocks(body_html)))
    masthead_html = build_masthead(title, date_str, custom_meta, items, temp, date_override=_DATE_OVERRIDE)
    return title, date_str, wrap_html(title, date_str, body_html, css, custom_meta, masthead_html)


def convert_md_to_wechat(md_text: str, with_title: bool = True) -> tuple[str, str, str]:
    return convert_md_to_wechat_impl(md_text, with_title=with_title, date_override=_DATE_OVERRIDE)


def main(argv: list[str] | None = None) -> int:
    global _DATE_OVERRIDE
    _ensure_utf8_stdio()
    args = list(sys.argv[1:] if argv is None else argv)
    wechat = "--wechat" in args
    with_title = "--no-title" not in args
    if "--date" in args:
        i = args.index("--date")
        if i + 1 < len(args):
            _DATE_OVERRIDE = args[i + 1]
            args = args[:i] + args[i + 2:]
    args = [a for a in args if a not in ("--wechat", "--no-title")]

    if not args:
        print("用法: python md2html.py input.md [output_path]")
        print("      python md2html.py --wechat [--no-title] [--date YYYY-MM-DD] input.md [output.html]")
        return 1

    input_path = args[0]
    with open(input_path, "r", encoding="utf-8") as f:
        md_text = f.read()

    if wechat:
        title, _date_str, fragment = convert_md_to_wechat(md_text, with_title=with_title)
        if len(args) >= 2:
            output_path = args[1]
            if not output_path.lower().endswith((".html", ".htm")):
                output_path = os.path.join(output_path, sanitize_filename(title) + ".wechat.html")
        else:
            output_path = os.path.splitext(input_path)[0] + ".wechat.html"
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(fragment)
        chk = wechat_selfcheck(fragment)
        bad = [
            label for cond, label in (
                (chk["style_tags"], f"<style> x{chk['style_tags']}"),
                (chk["class_attrs"], f"class= x{chk['class_attrs']}"),
                (chk["script_tags"], f"<script> x{chk['script_tags']}"),
                (chk["link_tags"], f"<link> x{chk['link_tags']}"),
                (chk["on_handlers"], f"on*= x{chk['on_handlers']}"),
                (chk["shell_tags"], f"html/head/body 外壳 x{chk['shell_tags']}"),
                (chk["unbalanced"], "标签不配平 " + ", ".join(chk["unbalanced"])),
            ) if cond
        ]
        print(f"[OK] {output_path}")
        print(f"   公众号片段 {chk['chars']} chars · 表格 {chk['tables']} · 节头 {chk['sections']} · {title}")
        print("   自检: " + (" / ".join(bad) if bad else "<style 0 · class= 0 · <script 0 · <link 0 · on*= 0 · 无外壳 · 标签配平 OK"))
        return 2 if bad else 0

    css = load_css()
    title, _date_str, html_doc = convert_md_to_html(md_text, css)
    if len(args) >= 2:
        out_arg = args[1]
        if out_arg.lower().endswith((".html", ".htm")):
            output_path, out_dir = out_arg, os.path.dirname(os.path.abspath(out_arg))
        else:
            out_dir = out_arg
            output_path = os.path.join(out_dir, sanitize_filename(title) + ".html")
    else:
        out_dir = get_output_dir()
        output_path = os.path.join(out_dir, "日复盘 " + title_date(title) + ".html")
    os.makedirs(out_dir, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_doc)
    print(f"[OK] {output_path}")
    print(f"   ({len(html_doc)} chars, {title})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

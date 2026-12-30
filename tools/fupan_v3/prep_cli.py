#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fupan_v3/prep_cli.py · 阶段 A CLI 参数解析与中立直调入口（<=120L）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

if __package__ in (None, ""):
    _TOOLS_PARENT = Path(__file__).resolve().parents[1]
    if str(_TOOLS_PARENT) not in sys.path:
        sys.path.insert(0, str(_TOOLS_PARENT))
    from fupan_v3.config import FupanConfig  # type: ignore[no-redef]
    from fupan_v3.pack_builder import run_finalize_brief, run_prepare  # type: ignore[no-redef]
else:
    from .config import FupanConfig
    from .pack_builder import run_finalize_brief, run_prepare


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="fupan_prep", description="日复盘 v3 阶段 A 确定性备料与 <=16KB 简报定稿")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("prepare", help="两步 1：拉齐三段式新闻 + 日历/跨资产探针 + 故事台账阶段 A 量化体检，产出 pack.json")
    p1.add_argument("--date", required=True, help="复盘日期 YYYYMMDD 或 YYYY-MM-DD")
    p1.add_argument("--out-dir", default=None, help="临时文件输出目录（默认 OH-Works/临时文件）")
    p1.add_argument("--skip-news-sync", action="store_true", help="跳过 news_ann_sync 增量拉取（离线/单测用）")
    p1.add_argument("--no-autofetch", action="store_true", help="禁用 fund_subject 与在线跨资产网络拉取")
    p1.add_argument("--strict-pit", action="store_true", help="历史回放遇到未来 *_latest.json 直接抛 LookaheadError")

    p2 = sub.add_parser("finalize-brief", help="两步 2：为双桶精选消息回填板块涨跌/d1/主力 + [LIHAO_FADE] 检验，定稿 <=16KB 简报")
    p2.add_argument("--date", required=True, help="复盘日期 YYYYMMDD 或 YYYY-MM-DD")
    p2.add_argument("--pack", default=None, help="指定 pack.json 路径")
    p2.add_argument("--curated", default=None, help="精选消息 JSON 路径")
    p2.add_argument("--inline-news", action="store_true", help="直接从候选前排自动回填双桶消息")
    p2.add_argument("--out", default=None, help="输出简报 MD 路径")
    return ap


def main(argv: Optional[Sequence[str]] = None, *, shim_module: Any = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    a = build_parser().parse_args(argv)
    cfg = FupanConfig.from_module(shim_module or sys.modules.get("fupan_prep"))
    try:
        if a.cmd == "prepare":
            run_prepare(
                a.date,
                cfg=cfg,
                out_dir=Path(a.out_dir) if a.out_dir else None,
                skip_news_sync=a.skip_news_sync,
                no_autofetch=a.no_autofetch,
                strict_pit=a.strict_pit,
            )
        elif a.cmd == "finalize-brief":
            run_finalize_brief(
                a.date,
                cfg=cfg,
                pack_path=Path(a.pack) if a.pack else None,
                curated_path=Path(a.curated) if a.curated else None,
                inline_news=a.inline_news,
                out_path=Path(a.out) if a.out else None,
            )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

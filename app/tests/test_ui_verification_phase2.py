# -*- coding: utf-8 -*-
"""panel-v2 UI 验收二期静态契约、零裸色预算与 Bombadil 属性不变量 Node 单测门禁。"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "docs" / "ui_verification"
FEATURES_DIR = DOCS_DIR / "features"
JS_DIR = ROOT / "app" / "tests" / "js"

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RAW_COLOR_RE = re.compile(r"\b(?:rgba?|hsla?)\s*\(", re.I)

EXPECTED_FEATURES = (
    "intraday-watch.md",
    "watchlist.md",
    "selection.md",
    "kline.md",
    "sector.md",
    "review.md",
    "factor.md",
    "dashboard.md",
)

REQUIRED_SECTIONS = (
    "## 入口路径",
    "## 稳定选择器",
    "## 最容易假通过的坑",
    "## 刷新持久化检查点",
)

PHASE2_MJS_FILES = (
    JS_DIR / "ui_smoke_phase2_guard.mjs",
    JS_DIR / "ui_smoke_phase2_chains.mjs",
    JS_DIR / "ui_smoke_phase2.playwright.mjs",
    JS_DIR / "ui_bombadil_watch.playwright.mjs",
    JS_DIR / "bombadil_watch.test.mjs",
    JS_DIR / "bombadil" / "bombadil_shim.mjs",
    JS_DIR / "bombadil" / "watch.bombadil.spec.mjs",
)


def _resolve_node_bin() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    win_default = Path(r"C:\Program Files\nodejs\node.exe")
    return str(win_default) if win_default.is_file() else None


def test_ui_verification_docs_sections_and_zero_raw_colors() -> None:
    readme = DOCS_DIR / "README.md"
    assert readme.is_file(), "缺少 docs/ui_verification/README.md"
    readme_txt = readme.read_text(encoding="utf-8")
    assert not HEX_RE.findall(readme_txt), "README.md 严禁硬编码 hex 色值"
    assert not RAW_COLOR_RE.findall(readme_txt), "README.md 严禁硬编码 rgb/hsl 色值"
    for idx in ("`00`", "`01`", "`02`", "`03`", "`04`", "`05`", "`06`", "`07`", "`08`"):
        assert idx in readme_txt, f"README.md 顶层回归序缺少 {idx}"

    for fname in EXPECTED_FEATURES:
        fpath = FEATURES_DIR / fname
        assert fpath.is_file(), f"缺少功能地图文件: {fname}"
        txt = fpath.read_text(encoding="utf-8")
        assert not HEX_RE.findall(txt), f"{fname} 严禁硬编码 hex 色值"
        assert not RAW_COLOR_RE.findall(txt), f"{fname} 严禁硬编码 rgb/hsl 色值"
        for sec in REQUIRED_SECTIONS:
            assert sec in txt, f"{fname} 缺少固定四问章节: {sec}"


def test_phase2_mjs_budget_syntax_and_zero_raw_colors() -> None:
    node_bin = _resolve_node_bin()
    for mjs in PHASE2_MJS_FILES:
        assert mjs.is_file(), f"缺少二期验收脚本: {mjs.relative_to(ROOT)}"
        src = mjs.read_text(encoding="utf-8")
        line_count = len(src.splitlines())
        assert line_count <= 600, f"{mjs.name} 超 600 行预算: {line_count}"
        assert not HEX_RE.findall(src), f"{mjs.name} 严禁硬编码 hex 色值"
        assert not RAW_COLOR_RE.findall(src), f"{mjs.name} 严禁硬编码 rgb/hsl 色值"
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(mjs)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=str(ROOT),
                timeout=20,
            )
            assert proc.returncode == 0, f"{mjs.name} ESM 语法检查失败:\n{proc.stderr}"


def test_bombadil_watch_invariants_node_unit_suite() -> None:
    node_bin = _resolve_node_bin()
    if not node_bin:
        pytest.skip("Node.js 未安装，跳过 bombadil_watch.test.mjs")
    suite = JS_DIR / "bombadil_watch.test.mjs"
    proc = subprocess.run(
        [node_bin, "--test", str(suite)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(ROOT),
        timeout=30,
    )
    assert proc.returncode == 0, f"bombadil_watch.test.mjs 失败:\n{proc.stdout}\n{proc.stderr}"

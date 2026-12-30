# -*- coding: utf-8 -*-
"""review 预编译 HTML 片段包（rendered/YYYY-MM-DD.json）0ms 直挂与降级回退测试。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.contract import SimContext  # noqa: E402
from app.plugins.review import backend  # noqa: E402
from app.plugins.review import paper as review_paper  # noqa: E402
from app.plugins.review import source as review_source  # noqa: E402

REPORT_CSS = Path.home() / ".hanako" / "skills" / "report-builder" / "report.css"
EXPECTED_KEYS = {"date", "file", "title", "html", "mtime_ns", "charts", "degraded", "error", "cache", "theme"}
EXPECTED_PAPER_KEYS = EXPECTED_KEYS | {"paper", "masthead", "css", "footer"}


class _FakeSim:
    def __init__(self, as_of_date: str, reveal: bool = False) -> None:
        self._sc = SimContext(mode="replay", as_of_date=as_of_date, reveal=reveal)

    def is_replay(self) -> bool:
        return True

    def current(self) -> SimContext:
        return self._sc


class _FakeCtx:
    id = "review"

    def __init__(self, directory: Path, sim=None) -> None:
        self.directory = Path(directory)
        self.sim = sim

    def text_dir(self, name: str) -> Path:
        if name != "daily_review":
            raise PermissionError(name)
        return self.directory


@pytest.fixture(autouse=True)
def _clean_review_caches():
    review_source.reset_caches()
    review_paper.reset_css_cache()
    yield
    review_source.reset_caches()
    review_paper.reset_css_cache()


def test_precompiled_sidecar_hit_sanitize_and_cache_bust(tmp_path: Path) -> None:
    """存在 rendered/YYYY-MM-DD.json 时 0ms 优先直挂、XSS 净化生效、修改 sidecar 自动失效缓存。"""
    if not REPORT_CSS.exists():
        pytest.skip("report.css 不可用")
    md_path = tmp_path / "日复盘 2026-12-30.md"
    md_path.write_text("# 日复盘 2026-12-30（周三 · 原稿正文）\n\n这里是原稿回退标记 ORIGINAL_MD_BODY。\n", encoding="utf-8")

    rendered_dir = tmp_path / "rendered"
    rendered_dir.mkdir(parents=True)
    sidecar_path = rendered_dir / "2026-12-30.json"
    sidecar_payload = {
        "schema_version": "3.0",
        "date": "2026-12-30",
        "file": "日复盘 2026-12-30.md",
        "title": "日复盘 2026-12-30（周三 · 预编译直挂测试）",
        "masthead": '<header class="masthead"><div class="mh-band"><span class="mh-brand">日复盘<i>每日复盘</i></span></div></header>',
        "paper_html": '<div class="rvp-hero"><p onclick="evil()">PRECOMPILED_V1</p><script>alert(1)</script></div><section class="sec sec--major"><h2 class="sec-h"><span class="s-num">01</span><span class="s-t">故事台账</span></h2><div class="rvp-story-grid">CARD_OK</div></section>',
        "footer": '<footer class="colophon"><div class="mark">预编译版</div></footer>',
    }
    sidecar_path.write_text(json.dumps(sidecar_payload, ensure_ascii=False), encoding="utf-8")

    ctx = _FakeCtx(tmp_path)
    res1 = backend.build_review_md_paper(ctx, "2026-12-30")
    assert set(res1) == EXPECTED_PAPER_KEYS
    assert res1["paper"] is True
    assert res1["cache"] == "miss"
    assert "PRECOMPILED_V1" in res1["html"]
    assert "rvp-story-grid" in res1["html"]
    assert "ORIGINAL_MD_BODY" not in res1["html"]
    assert "<script" not in res1["html"].lower()
    assert "onclick" not in res1["html"].lower()

    # 第二次请求命中缓存
    res2 = backend.build_review_md_paper(ctx, "2026-12-30")
    assert res2["cache"] == "hit"

    # 「原稿」视图仍走 Markdown 原文，与预编译纸面互不干扰
    raw_res = backend.build_review_md(ctx, "2026-12-30", None)
    assert set(raw_res) == EXPECTED_KEYS
    assert "ORIGINAL_MD_BODY" in raw_res["html"]

    # 更新 sidecar JSON 后 asset_paths 指纹自动变化，无需碰 MD 即刻重绘
    sidecar_payload["paper_html"] = '<div class="rvp-hero"><p>PRECOMPILED_V2_UPDATED</p></div>'
    sidecar_path.write_text(json.dumps(sidecar_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    res3 = backend.build_review_md_paper(ctx, "2026-12-30")
    assert res3["cache"] == "miss"
    assert "PRECOMPILED_V2_UPDATED" in res3["html"]


def test_precompiled_corrupt_or_missing_falls_back_to_markdown(tmp_path: Path) -> None:
    """历史日期无 sidecar 或 sidecar 损坏时，无缝降级回旧版 Markdown 纸面渲染。"""
    if not REPORT_CSS.exists():
        pytest.skip("report.css 不可用")
    md_29 = tmp_path / "日复盘 2026-12-29.md"
    md_29.write_text("# 日复盘 2026-12-29（周二 · 历史无预编译）\n\n> 数据时点：收盘\n\n## 一、历史正文\n\nLEGACY_FALLBACK_29\n", encoding="utf-8")
    md_30 = tmp_path / "日复盘 2026-12-30.md"
    md_30.write_text("# 日复盘 2026-12-30（周三 · 损坏降级）\n\n> 数据时点：收盘\n\n## 一、损坏回退\n\nCORRUPT_FALLBACK_30\n", encoding="utf-8")

    rendered_dir = tmp_path / "rendered"
    rendered_dir.mkdir(parents=True)
    (rendered_dir / "2026-12-30.json").write_text("{broken json!!!", encoding="utf-8")

    ctx = _FakeCtx(tmp_path)
    r29 = backend.build_review_md_paper(ctx, "2026-12-29")
    assert r29["degraded"] is False and "LEGACY_FALLBACK_29" in r29["html"]

    r30 = backend.build_review_md_paper(ctx, "2026-12-30")
    assert r30["degraded"] is False and "CORRUPT_FALLBACK_30" in r30["html"]

    # 若 sidecar 日期不匹配或正式 MD 在 sidecar 之后超过 2 秒被手工编辑，自动回退最新 MD 渲染
    md_31 = tmp_path / "日复盘 2026-12-31.md"
    md_31.write_text("# 日复盘 2026-12-31（周四 · 手工修订稿）\n\n> 数据时点：收盘\n\n## 一、修订正文\n\nFRESH_MANUAL_EDIT_31\n", encoding="utf-8")
    sc_31 = rendered_dir / "2026-12-31.json"
    sc_31.write_text(
        json.dumps({"date": "2026-12-31", "masthead": '<header class="masthead">x</header>', "paper_html": "<p>STALE_SIDECAR_31</p>"}),
        encoding="utf-8",
    )
    old_ns = md_31.stat().st_mtime_ns - 5_000_000_000
    os.utime(sc_31, ns=(old_ns, old_ns))
    review_source.reset_caches()
    r31 = backend.build_review_md_paper(ctx, "2026-12-31")
    assert "FRESH_MANUAL_EDIT_31" in r31["html"] and "STALE_SIDECAR_31" not in r31["html"]


def test_precompiled_respects_replay_seal(tmp_path: Path) -> None:
    """模拟训练回放封存态（reveal=False）必须在挂载 sidecar 前直接拦截，严禁提前剧透。"""
    (tmp_path / "日复盘 2026-12-30.md").write_text("# 日复盘 2026-12-30\n\n正文\n", encoding="utf-8")
    rdir = tmp_path / "rendered"
    rdir.mkdir()
    (rdir / "2026-12-30.json").write_text(
        json.dumps({"masthead": '<header class="masthead"></header>', "paper_html": "<p>SPOILER</p>"}),
        encoding="utf-8",
    )
    ctx = _FakeCtx(tmp_path, sim=_FakeSim("20261230", reveal=False))
    with pytest.raises(backend.ReviewSealedError):
        backend.build_review_md_paper(ctx, "2026-12-30")

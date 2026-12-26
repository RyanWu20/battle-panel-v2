# -*- coding: utf-8 -*-
"""concept 插件 HTTP 契约测试（纯 tmp_path 隔离夹具版，不依赖真实盘面目录，不写任何生产文件）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import contract, paths  # noqa: E402
from app.plugins.concept import backend, source  # noqa: E402

_MASTER_MD = """# 概念与催化总表

> 最后更新：2026-12-25
> 维护规范：`examples/agent_skills/battle-panel/references/concept-tracker.md`

## 活跃概念

| 概念 | 当前阶段 | 逻辑 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 |
|---|---|---|---|---|---|---|
| [光通信CPO](./光通信CPO/概况.md) | **退潮·上游同跌(5d)** | AI算力光互连升级 | 中期 | 2026-12-25 | 中际旭创守360元且破线不再扩大 | 中际旭创[容量中军·主业核心]、源杰科技[情绪先锋·主业核心]、柳工 |
| [薄膜铌酸锂TFLN](./薄膜铌酸锂TFLN/概况.md) | **分歧·光库换手(3d)** | 1.6T调制器薄膜方案 | 中长期 | 2026-12-25 | 光库科技量产订单落地公告 | 光库科技[容量中军·主业核心]、福晶科技[参股] |
| [量子安全](./量子安全/概况.md) | **主升·PQC回流(5d)** | 抗量子密码替代 | 中期 | 2026-12-25 | 金融行业PQC试点招标公告 | 格尔软件[情绪先锋·主业核心] |

## 观察池

| 方向 | 参照板块 | 多空 | 待验证 |
|---|---|---|---|
| 国产算力 | 华为昇腾 886058.TI / AI算力 886031.TI | 空/空 | 昇腾910C大单招标落地 |

## 产业链链位映射

| 概念 | 上游 | 本环节 | 下游 |
|---|---|---|---|
| 光通信CPO | 新能源车/光芯片（源杰科技） | 光模块（中际旭创） | 数据要素/算力中心 |

## 已归档

| 概念 | 说明 |
|---|---|
| [固态电池](./固态电池/概况.md) | 2026-11-20 破位归档；12-25 复检：5/15 站上60线待硬催化。 |
"""

_CPO_CARD_MD = """# 光通信CPO · 概念概况

## 1. 概念定义与底层逻辑
800G/1.6T 光模块向共封装光学演进，关联中际旭创与柳工跨界设备测试。

## 2. 核心标的池
- 容量中军：中际旭创（主业核心）
- 情绪先锋：源杰科技（主业核心）

## 3. 当前阶段判断
> 📅 **2026-12-25**：**退潮·上游同跌(5d)** —— 短期破位消化估值。
<script>alert('xss')</script>
<img src="x" onerror="alert(1)" />
[恶意链接](javascript:alert(1))

## 4. 时间线与催化溯源
- **2026-12-25**：行业订单跟踪（信源：巨潮资讯 公告编号 2026-108）
"""


class _IsolatedConceptCtx:
    def __init__(self, tmp_path: Path, *, with_master: bool = True) -> None:
        self.concept_dir = tmp_path / "concept_tracking"
        self.concept_dir.mkdir(parents=True, exist_ok=True)
        (self.concept_dir / "_data").mkdir(parents=True, exist_ok=True)
        (self.concept_dir / "_data" / "concept_config.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "slug_sector_map": {
                        "光通信CPO": "886033.TI",
                        "薄膜铌酸锂TFLN": "886084.TI",
                        "量子安全": "885950.TI",
                        "固态电池": "886032.TI",
                    },
                    "name_code_aliases": {
                        "宇树科技": "688836.SH",
                        "新能源车": "399417.SZ",
                        "数据要素": "399418.SZ",
                        "中银证券": "601696.SH",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        if with_master:
            (self.concept_dir / "概念与催化总表.md").write_text(_MASTER_MD, encoding="utf-8")
            for slug, body in (
                ("光通信CPO", _CPO_CARD_MD),
                ("薄膜铌酸锂TFLN", "# 薄膜铌酸锂TFLN\n\n光库科技与福晶科技。\n"),
                ("量子安全", "# 量子安全\n\n格尔软件。\n"),
                ("固态电池", "# 固态电池\n\n已归档。\n"),
            ):
                d = self.concept_dir / slug
                d.mkdir(parents=True, exist_ok=True)
                (d / "概况.md").write_text(body, encoding="utf-8")

        self.event_dir = tmp_path / "event_ledger"
        self.event_dir.mkdir(parents=True, exist_ok=True)
        (self.event_dir / "evt_cpo.json").write_text(
            json.dumps(
                {
                    "id": "evt_cpo",
                    "名称": "1.6T光模块招标",
                    "concept_slug": "光通信CPO",
                    "状态": "跟踪中",
                    "最近进展日": "2026-12-24",
                    "节点": [{"date": "2026-12-24"}],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        self.board_db = tmp_path / "ths_board.db"
        con = sqlite3.connect(str(self.board_db))
        try:
            con.execute("CREATE TABLE concept (code TEXT, name TEXT)")
            con.executemany(
                "INSERT INTO concept VALUES (?, ?)",
                [
                    ("886033.TI", "共封装光学(CPO)"),
                    ("886084.TI", "光纤概念"),
                    ("885950.TI", "量子科技"),
                    ("886032.TI", "固态电池"),
                    ("886058.TI", "华为昇腾"),
                    ("886031.TI", "AI算力"),
                ],
            )
            con.commit()
        finally:
            con.close()

    def text_dir(self, name: str) -> Path:
        if name == "concept_tracking":
            return self.concept_dir
        if name == "event_ledger":
            return self.event_dir
        return self.concept_dir.parent / name

    def db_read(self, name: str) -> sqlite3.Connection:
        assert name == "ths_board.db"
        return sqlite3.connect(f"file:{self.board_db.as_posix()}?mode=ro", uri=True)

    def json_read(self, name: str) -> dict[str, Any]:
        assert name == "stock_names"
        return {
            "names": {
                "300308": "中际旭创",
                "688498": "源杰科技",
                "300620": "光库科技",
                "002222": "福晶科技",
                "603232": "格尔软件",
                "000528": "柳 工",
                "601696": "XD中银证",
            }
        }

    def panel_json(self, key: str) -> dict[str, Any]:
        return {
            "meta": {"asof": "2026-12-25"},
            "by_code": {
                "886033.TI": {"code": "886033.TI", "name": "共封装光学(CPO)", "grade": "B", "mainline_score": 68.5, "amv_state": "空"},
                "886084.TI": {"code": "886084.TI", "name": "光纤概念", "grade": "B", "mainline_score": 62.0, "amv_state": "空"},
                "885950.TI": {"code": "885950.TI", "name": "量子科技", "grade": "A", "mainline_score": 81.2, "amv_state": "多"},
            },
        }


def _make_client(tmp_path: Path, *, with_master: bool = True) -> tuple[TestClient, _IsolatedConceptCtx]:
    source.reset_cache()
    ctx = _IsolatedConceptCtx(tmp_path, with_master=with_master)
    api = FastAPI()
    api.include_router(backend.register(ctx), prefix="/api")
    return TestClient(api), ctx


def test_concept_index_isolated_contract_and_sector_collision_fix(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    body = client.get("/api/concept.json").json()
    assert set(body) == {
        "ok", "updated", "active", "watch", "chain", "archived",
        "counts", "sector_map", "unresolved_targets", "sector_unresolved",
    }
    assert body["ok"] is True
    assert body["updated"] == "2026-12-25"
    assert body["counts"]["active"] == 3
    assert body["counts"]["hot"] + body["counts"]["warm"] + body["counts"]["cool"] == body["counts"]["active"]
    assert body["sector_unresolved"] == []

    # 验证薄膜铌酸锂TFLN 与 光通信CPO 串码冲突已彻底修复
    by_slug = {a["slug"]: a for a in body["active"]}
    assert by_slug["光通信CPO"]["mainline"]["code"] == "886033.TI"
    assert by_slug["薄膜铌酸锂TFLN"]["mainline"]["code"] == "886084.TI"
    assert by_slug["光通信CPO"]["stage_enum"] == "退潮"
    assert by_slug["光通信CPO"]["days_in_stage"] == 5
    assert by_slug["光通信CPO"]["event"]["id"] == "evt_cpo"

    td = by_slug["光通信CPO"]["targets_detail"]
    assert td[0]["name"] == "中际旭创" and td[0]["code"] == "300308.SZ"
    assert td[0].get("role") == "容量中军" and td[0].get("purity") == "主业核心"
    assert callable(contract._HOOKS.get("concept.reset_cache"))  # noqa: SLF001


def test_chain_detail_outer_tokens_are_never_stock(tmp_path: Path) -> None:
    """链位：括号外行业词/指数别名（新能源车/数据要素）一律保持 label，禁止误链为股票。"""
    client, _ = _make_client(tmp_path)
    body = client.get("/api/concept.json").json()
    assert body["ok"] is True
    for c in body["chain"]:
        for key in ("up_detail", "mid_detail", "down_detail"):
            for it in c[key]:
                assert set(it) == {"name", "code", "kind", "in_group"}, it
                if not it["in_group"]:
                    assert it["kind"] == "label" and it["code"] == "", (c["name"], key, it)


def test_concept_detail_xss_sanitized_and_two_char_stock_linked(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    res = client.get("/api/concept.json", params={"slug": "光通信CPO"})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["slug"] == "光通信CPO"
    html = body["html"]
    assert "<script" not in html.lower()
    assert "onerror" not in html.lower()
    assert "javascript:" not in html.lower()
    assert 'data-open-kline="000528.SZ"' in html
    assert 'data-open-kline="300308.SZ"' in html


def test_concept_detail_missing_404(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    assert client.get("/api/concept.json", params={"slug": "__no_such__"}).status_code == 404


def test_concept_missing_master_degrades_without_stale_seed_demo_hint(tmp_path: Path, monkeypatch) -> None:
    client, ctx = _make_client(tmp_path, with_master=False)
    monkeypatch.setitem(paths.READABLE_TEXT_DIR, "concept_tracking", ctx.concept_dir)
    body = client.get("/api/concept.json").json()
    assert body.get("ok") is False
    assert "概念与催化总表.md" in (body.get("error") or "")
    assert "seed_demo.py" not in (body.get("guide") or "")
    assert "更新概念追踪" in (body.get("guide") or "")


def test_name_alias_covers_exright_temporary_name() -> None:
    class _Ctx:
        def json_read(self, name: str) -> dict[str, Any]:
            assert name == "stock_names"
            return {"names": {"601696": "XD中银证"}}

    names = backend._name_to_code_map(_Ctx())  # noqa: SLF001
    resolve = backend._make_name_to_code(names)  # noqa: SLF001
    assert resolve("中银证券") == "601696.SH"

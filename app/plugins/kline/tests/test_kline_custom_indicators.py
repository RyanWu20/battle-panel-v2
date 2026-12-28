# -*- coding: utf-8 -*-
"""kline 自定义声明式指标插槽 V1 单元测试。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.plugins.kline import backend, custom_indicators as CI


class _FakeCtx:
    def __init__(self, root: Path) -> None:
        self.data_dir = root / "data"
        self.out_dir = root / "out"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def data_write_text(self, rel_path: str, text: str) -> None:
        target = (self.data_dir / rel_path).resolve()
        target.relative_to(self.data_dir.resolve())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def output_write(self, name: str, payload: Dict[str, Any]) -> None:
        (self.out_dir / f"{name}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def output_read(self, plugin_id: str, name: str, default: Any = None) -> Any:
        p = self.out_dir / f"{name}.json"
        if not p.is_file():
            return default
        return json.loads(p.read_text(encoding="utf-8"))


def _base_spec(**overrides: Any) -> Dict[str, Any]:
    spec: Dict[str, Any] = {
        "id": "my_bias",
        "name": "我的乖离",
        "schema_version": 1,
        "pane": "sub",
        "scale": {"mode": "separate"},
        "params": {"n": 20},
        "outputs": [
            {
                "key": "bias",
                "label": "BIAS",
                "expr": "(C - MA(C, n)) / MA(C, n) * 100",
                "type": "hist",
                "colorToken": "accent",
            }
        ],
    }
    spec.update(overrides)
    return spec


def test_crud_and_persistence_roundtrip(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    empty = CI.list_custom_indicators(ctx)
    assert empty["ok"] is True
    assert empty["items"] == []

    saved = CI.save_custom_indicator(ctx, _base_spec())
    assert saved["ok"] is True
    assert saved["item"]["id"] == "my_bias"
    assert saved["item"]["status"] == "ok"
    assert (ctx.data_dir / "indicators" / "my_bias.json").is_file()

    listed = CI.list_custom_indicators(ctx)
    assert len(listed["items"]) == 1
    assert listed["items"][0]["spec"]["pane"] == "sub"

    deleted = CI.delete_custom_indicator(ctx, "my_bias")
    assert deleted["ok"] is True
    assert deleted["deleted"] == "my_bias"
    assert deleted["items"] == []
    assert "my_bias" in deleted["config"]["hidden_ids"]


@pytest.mark.parametrize("bad_id", ["../evil", "a/b", "UPPER-BAD", "_lead", "a" * 33, ""])
def test_rejects_invalid_and_traversal_ids(tmp_path: Path, bad_id: str) -> None:
    ctx = _FakeCtx(tmp_path)
    with pytest.raises(HTTPException) as exc:
        CI.save_custom_indicator(ctx, _base_spec(id=bad_id))
    assert exc.value.status_code == 400


def test_rejects_oversized_spec(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    spec = _base_spec(desc="x" * (CI.MAX_FILE_BYTES + 100))
    with pytest.raises(HTTPException) as exc:
        CI.save_custom_indicator(ctx, spec)
    assert exc.value.status_code == 400
    assert "32 KB" in str(exc.value.detail)


@pytest.mark.parametrize(
    "bad_expr",
    [
        "ZIG(C, 5)",
        "PEAK(H, 5, 1)",
        "TROUGH(L, 5, 1)",
        "BACKSET(C > O, 3)",
        "REFX(C, 1)",
        "XMA(C, 5)",
        "FFT(C, 8)",
        "REF(C, -1)",
        "ref(CLOSE, -2)",
        "eval('1+1')",
        "fetch('/x')",
    ],
)
def test_rejects_future_and_code_exec_expressions(tmp_path: Path, bad_expr: str) -> None:
    ctx = _FakeCtx(tmp_path)
    spec = _base_spec()
    spec["outputs"][0]["expr"] = bad_expr
    with pytest.raises(HTTPException) as exc:
        CI.save_custom_indicator(ctx, spec)
    assert exc.value.status_code == 400


def test_rejects_bare_colors_and_version_query(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    bad_tok = _base_spec()
    bad_tok["outputs"][0]["colorToken"] = "#ff0000"
    with pytest.raises(HTTPException):
        CI.save_custom_indicator(ctx, bad_tok)

    bad_rgb = _base_spec(desc="color rgb(1,2,3)")
    with pytest.raises(HTTPException):
        CI.save_custom_indicator(ctx, bad_rgb)

    bad_ver = _base_spec(desc="foo?v=0.9.80")
    with pytest.raises(HTTPException):
        CI.save_custom_indicator(ctx, bad_ver)


def test_isolates_corrupted_json_file(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    CI.save_custom_indicator(ctx, _base_spec(id="good_one"))
    bad_path = ctx.data_dir / "indicators" / "broken_one.json"
    bad_path.write_text("{not valid json", encoding="utf-8")

    res = CI.list_custom_indicators(ctx)
    by_id = {it["id"]: it for it in res["items"]}
    assert by_id["good_one"]["status"] == "ok"
    assert by_id["broken_one"]["status"] == "error"
    assert by_id["broken_one"]["error"]


def test_backend_routes_roundtrip(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    app = FastAPI()
    app.include_router(backend.register(ctx), prefix="/api/p/kline")
    client = TestClient(app)

    r0 = client.get("/api/p/kline/custom_indicators")
    assert r0.status_code == 200
    assert r0.json()["items"] == []

    r1 = client.post("/api/p/kline/custom_indicators", json=_base_spec(id="dual_ma", pane="main"))
    assert r1.status_code == 200
    assert r1.json()["item"]["id"] == "dual_ma"

    r2 = client.post("/api/p/kline/custom_indicators/delete", json={"id": "dual_ma"})
    assert r2.status_code == 200
    assert r2.json()["deleted"] == "dual_ma"

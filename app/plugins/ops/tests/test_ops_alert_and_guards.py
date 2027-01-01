# -*- coding: utf-8 -*-
"""ops 插件契约测试续篇：长期预警开关/删除、state_json 契约与静态写禁令（拆分保持单文件 <= 600L）。"""
from __future__ import annotations

import pytest

from app.core import contract as core_contract
from app.core.contract import PluginContext, find_forbidden_db_usage, find_forbidden_quote_usage
from app.plugins.ops.tests.test_ops_plugin import BACKEND_PY, PLUGIN_DIR, Env, env  # noqa: F401


def _alert_doc() -> dict:
    return {
        "meta": {"persistent": True, "updated_at": "2026-10-20 13:49:44", "source": "add_alert.py"},
        "plans": [
            {"dp_id": "AL-1", "enabled": True, "name": "破位预警", "switch": "keep"},
            {"dp_id": "AL-2", "enabled": False, "name": "黄线预警"},
        ],
    }


def test_alert_toggle(env: Env) -> None:
    env.put_panel("alert_plan_persistent", _alert_doc())
    body = env.client.post("/api/alert_plan/toggle", json={"dp_id": "AL-1", "enabled": False}).json()
    assert body == {"ok": True, "dp_id": "AL-1", "enabled": False}
    doc = env.read_panel("alert_plan_persistent")
    assert doc["plans"][0]["enabled"] is False
    assert doc["plans"][0]["switch"] == "keep", "未知键原样保留"
    assert doc["plans"][1]["enabled"] is False, "不碰其他条目"
    assert doc["meta"]["updated_at"] != "2026-10-20 13:49:44"
    assert doc["meta"]["persistent"] is True
    assert env.backups("alert_plan"), "写前必须备份（WRITABLE_PANEL 名 alert_plan）"


def test_alert_delete(env: Env) -> None:
    env.put_panel("alert_plan_persistent", _alert_doc())
    body = env.client.post("/api/alert_plan/delete", json={"dp_id": "AL-2"}).json()
    assert body == {"ok": True, "dp_id": "AL-2", "remaining": 1}
    doc = env.read_panel("alert_plan_persistent")
    assert [p["dp_id"] for p in doc["plans"]] == ["AL-1"]


def test_alert_unknown_dp_id_404(env: Env) -> None:
    env.put_panel("alert_plan_persistent", _alert_doc())
    for path in ("/api/alert_plan/toggle", "/api/alert_plan/delete"):
        res = env.client.post(path, json={"dp_id": "NOPE"})
        assert res.status_code == 404, path
        assert "NOPE" in res.json()["detail"]
    assert env.read_panel("alert_plan_persistent") == _alert_doc(), "404 分支不许写盘"


def test_alert_file_missing_404(env: Env) -> None:
    for path in ("/api/alert_plan/toggle", "/api/alert_plan/delete"):
        res = env.client.post(path, json={"dp_id": "AL-1"})
        assert res.status_code == 404
        assert "长期预警文件不存在" in res.json()["detail"]


def test_alert_dp_id_required(env: Env) -> None:
    env.put_panel("alert_plan_persistent", _alert_doc())
    assert env.client.post("/api/alert_plan/toggle", json={}).status_code == 422


def test_state_json_requires_manifest_declaration(env: Env) -> None:
    m = core_contract.validate_manifest({
        "manifest_version": 1, "id": "ops", "name": "x", "version": "0.1.0",
        "min_core_version": "0.1.0", "enabled": True, "kind": "domain",
        "backend": {"module": "backend", "entry": "register", "mount": "root"},
        "data": {"state": ["engine_state"]},
    }, PLUGIN_DIR)
    ctx = PluginContext(m)
    with pytest.raises(PermissionError):
        ctx.state_json("ui_notes")


def test_state_json_missing_file_and_bad_top(env: Env) -> None:
    with pytest.raises(FileNotFoundError):
        env.ctx.state_json("ui_notes")
    env.state["ui_notes"].write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        env.ctx.state_json("ui_notes")


def test_no_forbidden_sources() -> None:
    source = BACKEND_PY.read_text(encoding="utf-8")
    assert find_forbidden_db_usage(source) == []
    assert find_forbidden_quote_usage(source) == []
    for token in ("subprocess.", "Popen(", "os.system(", "urllib.request.urlopen",
                  "requests.post", "requests.put", "json.dump(", ".write_text(",
                  ".write_bytes(", "os.replace(", "os.remove(", ".mkdir("):
        assert token not in source, "插件不得自带写/进程/网络通道: %s" % token
    assert "ctx.state_write(" in source and "ctx.panel_write(" in source

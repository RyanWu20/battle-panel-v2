# -*- coding: utf-8 -*-
"""回归测试：app_version / git_sha 启动缓存、/_plugins 透出与设置抽屉「复制诊断」契约。"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core import main as core_main


def test_read_build_info_from_version_file_single_line(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "app_version.txt").write_text("v2.0.12\n", encoding="utf-8")
    with patch.object(core_main, "_run_git_short", return_value="abc1234"):
        info = core_main._read_build_info(tmp_path)
    assert info == {"app_version": "v2.0.12", "git_sha": "abc1234"}


def test_read_build_info_from_version_file_two_lines(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "app_version.txt").write_text("v2.0.12\n43b7377deadbeef\n", encoding="utf-8")
    with patch.object(core_main, "_run_git_short", side_effect=AssertionError("should not call git")):
        info = core_main._read_build_info(tmp_path)
    assert info == {"app_version": "v2.0.12", "git_sha": "43b7377"}


def test_read_build_info_from_version_file_git_describe(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "app_version.txt").write_text("v2.0.11-5-g9a8b7c6\n", encoding="utf-8")
    with patch.object(core_main, "_run_git_short", side_effect=AssertionError("should not call git")):
        info = core_main._read_build_info(tmp_path)
    assert info == {"app_version": "v2.0.11-5-g9a8b7c6", "git_sha": "9a8b7c6"}


def test_read_build_info_fallback_dev(tmp_path: Path) -> None:
    with patch.object(core_main, "_run_git_short", return_value=""):
        info = core_main._read_build_info(tmp_path)
    assert info == {"app_version": "dev", "git_sha": ""}


def test_plugins_endpoint_exposes_build_info() -> None:
    client = TestClient(core_main.app)
    resp = client.get("/_plugins")
    assert resp.status_code == 200
    data = resp.json()
    assert data["core_version"] == "0.5.0"
    assert isinstance(data.get("app_version"), str) and data["app_version"]
    assert isinstance(data.get("git_sha"), str)


def test_shell_diagnostics_contract() -> None:
    web = Path(__file__).resolve().parents[1] / "web"
    html = (web / "shell.html").read_text(encoding="utf-8")
    js = (web / "shell.js").read_text(encoding="utf-8")
    css = (web / "shell.css").read_text(encoding="utf-8")

    assert 'id="core-version"' in html
    assert 'id="btn-copy-diag"' in html
    assert "复制诊断" in html
    assert "dr-ver-row" in css and "dr-ver-copy" in css
    for field in ("app_version:", "git_sha:", "core_version:", "plugins:", "expected_data_date:", "theme:", "route:", "ua:"):
        assert field in js
    assert "copyText" in js

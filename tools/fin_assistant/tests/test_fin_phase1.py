# -*- coding: utf-8 -*-
"""Alma 专职金融助手 Phase 1 全链路回归测试：
1. report-builder 脱离 ~/.hanako 路径回归（paper.py + md2html 纸面/微信片段 + publish.py）；
2. 实盘账本 SSOT -> real_account.json 原子投影 + MISSING/CORRUPT 显式报错禁当空仓；
3. alma_fin_cli.py 顶部 $ALMA_THREAD_ID 看盘房门禁 Exit 2 + 任意外部 cwd 下 UTF-8 直调；
4. fin_bot_bind.py 专家 Bot 专属挂载、总管家 @alma 零污染、看盘房 skillIds=[] 锁定；
5. 新建模块零旧目录硬编码与单文件 <=450L 预算硬校验。
"""
from __future__ import annotations

import contextlib, http.server, importlib.util, json, os, socketserver, subprocess, sys, threading
from pathlib import Path
from typing import Any
import pytest
from fastapi.testclient import TestClient
from app.core import ai_mcp, paths, real_ledger
from app.core.main import create_app
from app.plugins.review import paper as review_paper
from tools.fin_assistant import alma_fin_cli, fin_bot_bind, fin_paths
from tools.report_builder import md2html as rb_md2html


def _seed_ws(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    ws, data, panel, out = tmp_path / "ws", tmp_path / "ws" / "data", tmp_path / "ws" / "data" / "panel", tmp_path / "ws" / "data" / "panel_v2"
    panel.mkdir(parents=True); out.mkdir(parents=True)
    monkeypatch.setenv("PANEL_V2_WS", str(ws)); monkeypatch.setenv("PANEL_V2_DATA_DIR", str(data)); monkeypatch.setenv("PANEL_V2_OUT_DIR", str(out))
    (data / "stock_names.json").write_text(json.dumps({"names": {"603175": "超颖电子", "300750": "宁德时代"}, "etfs": {"510300": "沪深300ETF"}}, ensure_ascii=False), encoding="utf-8")
    (panel / "watchlist.json").write_text(json.dumps({"groups": [{"id": "stock_holdings", "name": "持仓", "kind": "stock", "order": -1}], "items": []}, ensure_ascii=False), encoding="utf-8")
    return ws, data, out


@contextlib.contextmanager
def _mock_http_server(handler_cls):
    class _TCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
    srv = _TCPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try: yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally: srv.shutdown(); srv.server_close()


def test_report_builder_decoupled_from_hanako(tmp_path: Path, monkeypatch) -> None:
    fake_home = tmp_path / "empty_home_without_hanako"
    fake_home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))

    assert ".hanako" not in review_paper.REPORT_CSS_PATH.lower()
    assert Path(review_paper.REPORT_CSS_PATH).is_file()
    review_paper.reset_css_cache()
    scoped_css = review_paper._paper_scope_css()
    assert "#panel-review .rv-paper" in scoped_css and len(scoped_css) > 500

    sample_md = tmp_path / "2026-12-30_测试复盘报告.md"
    sample_md.write_text(
        "# 日复盘 2026-12-30（周三 · 结构分化 · 冰点防守）\n\n"
        "> 数据时点：2026-12-30 15:00\n"
        "> 温度：18°C 冰点档（防守优先）\n\n"
        "> 🎯 核心结论：{r}严控仓位{r}，等待右侧放量共振。\n\n"
        "## 一、板块梯队（前复权口径）\n\n"
        "| 板块 | 涨跌幅 | 状态 |\n"
        "|---|---|---|\n"
        "| 半导体 | +2.35% | ● |\n"
        "| 软件服务 | −1.80% | ○ |\n",
        encoding="utf-8",
    )
    out_html = tmp_path / "paper_out.html"
    out_wx = tmp_path / "wx_out.html"

    assert rb_md2html.main([str(sample_md), str(out_html)]) == 0
    html_txt = out_html.read_text(encoding="utf-8")
    assert "masthead" in html_txt and "pct chip pct--up" in html_txt and "pct chip pct--down" in html_txt

    assert rb_md2html.main(["--wechat", "--no-title", "--date", "2026-12-30", str(sample_md), str(out_wx)]) == 0
    wx_txt = out_wx.read_text(encoding="utf-8")
    chk = rb_md2html.wechat_selfcheck(wx_txt)
    assert chk["style_tags"] == 0 and chk["class_attrs"] == 0 and chk["unbalanced"] == [] and chk["tables"] == 1

    # 验证公众号 publish.py 走内迁 md2html.py（无 ~/.hanako 仍 100% 渲染成功）
    pub_path = fin_paths.legacy_scripts_map()["wechat_publish"]
    if pub_path.is_file():
        spec = importlib.util.spec_from_file_location("_test_wx_publish", pub_path)
        assert spec and spec.loader
        pub_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pub_mod)
        rendered_wx, figs = pub_mod.render_via_report_builder(str(sample_md))
        assert isinstance(rendered_wx, str) and "半导体" in rendered_wx and "class=" not in rendered_wx
        assert figs == []


def test_real_ledger_missing_corrupt_and_atomic_mirror_projection(tmp_path: Path, monkeypatch) -> None:
    _ws, data, out = _seed_ws(tmp_path, monkeypatch)
    mirror_path = data / "panel" / "real_account.json"
    ssot_path = out / "real_ledger" / "ledger.json"

    # 1) 未初始化前：显式报 MISSING（含 API 503、import 默认拒绝、MCP 拒绝静默当空仓）
    res_missing = real_ledger.get_ledger()
    assert res_missing["ok"] is False and res_missing["status"] == "MISSING" and res_missing["ledger_missing"] is True
    for fn, kw in ((real_ledger.get_ledger, {"strict": True}), (real_ledger.delete_entry, {"body": {"scope": "all"}}), (real_ledger.import_ledger, {"body": {"positions": [{"code": "603175.SH", "name": "超颖电子", "qty": 100, "cost_price": 40.0}]}})):
        with pytest.raises(FileNotFoundError, match="MISSING"): fn(**kw)

    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    with TestClient(app) as client:
        r0 = client.get("/api/real_ledger")
        assert r0.status_code == 503 and r0.json()["ok"] is False and r0.json()["status"] == "MISSING"
        if ai_mcp.FastMCP is not None:
            hdrs = {"Accept": "application/json, text/event-stream"}
            client.post("/mcp", headers=hdrs, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
            rm = client.post("/mcp", headers=hdrs, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_user_pools", "arguments": {}}})
            mp = rm.json()["result"].get("structuredContent") or json.loads(rm.json()["result"]["content"][0]["text"])
            assert mp["ok"] is False and mp["ledger_status"] == "MISSING" and mp["real_positions"] is None

    # 2) 语法损坏与 schema 结构损坏：显式报 CORRUPT（ledger_missing=False, ledger_corrupt=True），禁当空仓
    ssot_path.parent.mkdir(parents=True, exist_ok=True)
    for bad_raw in ("{corrupt json", '{"positions": "BAD", "trades": []}', '{"hello": 1}', '{"positions": [{"code": "603175.SH", "qty": "xx"}], "trades": []}'):
        ssot_path.write_text(bad_raw, encoding="utf-8")
        c_res = real_ledger.get_ledger()
        assert c_res["ok"] is False and c_res["status"] == "CORRUPT" and c_res["ledger_missing"] is False and c_res["ledger_corrupt"] is True
        with pytest.raises(ValueError, match="CORRUPT"):
            real_ledger.import_ledger({"positions": [{"code": "603175.SH", "name": "超颖电子", "qty": 100, "cost_price": 40.0}]})
    ssot_path.unlink()

    # 3) 备份旧测试账本 + 清零初始化 SSOT -> 原子派生镜像
    mirror_path.write_text(json.dumps({"legacy_test_data": True}, ensure_ascii=False), encoding="utf-8")
    init_res = real_ledger.init_clean_ledger(backup_existing_mirror=True)
    assert init_res["ok"] is True and init_res["status"] == "CONFIRMED" and init_res["backed_up"] is True
    assert (data / "panel" / "real_account.json.bak").is_file()
    assert json.loads((data / "panel" / "real_account.json.bak").read_text(encoding="utf-8"))["legacy_test_data"] is True

    mirror_doc0 = json.loads(mirror_path.read_text(encoding="utf-8"))
    assert mirror_doc0["meta"]["is_ledger"] is True
    assert mirror_doc0["meta"]["status"] == "CONFIRMED"
    assert mirror_doc0["positions"] == []

    # 4) 写入与删除自动原子派生 real_account.json 兼容镜像（对齐 amv_breadth 四道关）
    real_ledger.import_ledger({
        "positions": [
            {"code": "603175.SH", "name": "超颖电子", "qty": 1000, "cost_price": 42.5},
            {"code": "300750.SZ", "name": "宁德时代", "qty": 200, "cost_price": 248.0},
        ],
        "trades": [
            {"date": "20261230", "time": "09:40", "code": "603175.SH", "name": "超颖电子", "side": "BUY", "price": 42.5, "qty": 1000, "amount": 42500.0},
        ],
        "sync_holdings": True,
    })
    mirror_doc1 = json.loads(mirror_path.read_text(encoding="utf-8"))
    assert [p["code"] for p in mirror_doc1["positions"]] == ["300750.SZ", "603175.SH"]
    assert len(mirror_doc1["trades"]) == 1

    amv_path = fin_paths.legacy_scripts_map()["amv_breadth"]
    if amv_path.is_file():
        spec = importlib.util.spec_from_file_location("_test_amv_breadth", amv_path)
        assert spec and spec.loader
        amv_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(amv_mod)
        chk_amv = amv_mod.load_ledger_positions(str(mirror_path))
        assert chk_amv["ok"] is True and set(chk_amv["codes"]) == {"300750", "603175"}

    real_ledger.delete_entry({"scope": "position", "code": "603175.SH"})
    mirror_doc2 = json.loads(mirror_path.read_text(encoding="utf-8"))
    assert [p["code"] for p in mirror_doc2["positions"]] == ["300750.SZ"]

    # 5) 镜像写入失败时 SSOT 逐字节回滚（杜绝半提交分裂），且拒绝无授权清零非空 SSOT
    with pytest.raises(PermissionError): real_ledger.init_clean_ledger(backup_existing_mirror=True)
    orig_write, ssot_before = real_ledger._file_io.atomic_write_json_file, ssot_path.read_bytes()
    def _fail_mirror(p: Path, payload: Any, **kw: Any) -> None:
        if Path(p) == mirror_path: raise OSError("simulated mirror disk full")
        orig_write(p, payload, **kw)
    monkeypatch.setattr(real_ledger._file_io, "atomic_write_json_file", _fail_mirror)
    with pytest.raises(OSError, match="simulated mirror disk full"): real_ledger.delete_entry({"scope": "all"})
    assert ssot_path.read_bytes() == ssot_before
    monkeypatch.setattr(real_ledger._file_io, "atomic_write_json_file", orig_write)

    real_ledger.delete_entry({"scope": "all"})
    mirror_doc3 = json.loads(mirror_path.read_text(encoding="utf-8"))
    assert mirror_doc3["positions"] == [] and mirror_doc3["trades"] == [] and mirror_doc3["meta"]["status"] == "CONFIRMED"


def test_alma_fin_cli_watchroom_guard_and_external_cwd_utf8(tmp_path: Path, monkeypatch) -> None:
    ws, data, out = _seed_ws(tmp_path, monkeypatch)
    ext_cwd = tmp_path / "arbitrary_external_cwd"
    ext_cwd.mkdir(parents=True)

    reg_dir = out / "agent_arena"
    reg_dir.mkdir(parents=True)
    (reg_dir / "registry.json").write_text(
        json.dumps({
            "agents": {
                "xiatian": {
                    "bound_session": {"agent_id": "summer", "session_id": "my7lft272aa85ocwpyu"},
                    "wake_contract": {"bot_id": "bot_8300acc8f9", "bot_slug": "summer", "session_id": "my7lft272aa85ocwpyu"},
                },
                "xiaoqiao": {"bound_session": {"session_id": "watch_dyn_other"}},
            }
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    cli_script = str(fin_paths.alma_fin_cli_py())
    base_env = {
        **os.environ,
        "PANEL_V2_WS": str(ws),
        "PANEL_V2_DATA_DIR": str(data),
        "PANEL_V2_OUT_DIR": str(out),
    }
    base_env.pop("PYTHONUTF8", None)
    base_env.pop("PYTHONIOENCODING", None)

    # 1) 命中看盘房线程 my7lft272aa85ocwpyu -> 所有子命令一律 Exit 2 硬拒绝
    for subcmd in (["ledger", "status"], ["arena-peek"], ["paths"]):
        env_guard = {**base_env, "ALMA_THREAD_ID": "my7lft272aa85ocwpyu"}
        proc = subprocess.run([sys.executable, cli_script, *subcmd], cwd=str(ext_cwd), env=env_guard, capture_output=True)
        assert proc.returncode == 2
        out_json = json.loads(proc.stdout.decode("utf-8"))
        assert out_json["error"] == "ARENA_WATCHROOM_FORBIDDEN"
        assert out_json["thread_id"] == "my7lft272aa85ocwpyu"

    # 动态注册表里的其他看盘房线程同样 Exit 2
    proc_dyn = subprocess.run(
        [sys.executable, cli_script, "ledger", "status"],
        cwd=str(ext_cwd), env={**base_env, "ALMA_THREAD_ID": "watch_dyn_other"}, capture_output=True,
    )
    assert proc_dyn.returncode == 2

    # 2) 日常会话（非看盘房）下 ledger status：缺失时 Exit 1 + MISSING，初始化后 Exit 0 + CONFIRMED
    daily_env = {**base_env, "ALMA_THREAD_ID": "my7drss03qsdzzjuje0"}
    proc_miss = subprocess.run([sys.executable, cli_script, "ledger", "status"], cwd=str(ext_cwd), env=daily_env, capture_output=True)
    assert proc_miss.returncode == 1
    assert json.loads(proc_miss.stdout.decode("utf-8"))["status"] == "MISSING"

    real_ledger.init_clean_ledger(backup_existing_mirror=False)
    proc_ok = subprocess.run([sys.executable, cli_script, "ledger", "status"], cwd=str(ext_cwd), env=daily_env, capture_output=True)
    assert proc_ok.returncode == 0 and json.loads(proc_ok.stdout.decode("utf-8"))["mirror_in_sync"] is True

    ssot_p, mir_p = out / "real_ledger" / "ledger.json", data / "panel" / "real_account.json"
    for bad_s in ('{"positions": "BAD"}', '{"positions": [{"code": "603175.SH", "qty": "xx"}], "trades": []}'):
        ssot_p.write_text(bad_s, encoding="utf-8")
        pr_bad = subprocess.run([sys.executable, cli_script, "ledger", "status"], cwd=str(ext_cwd), env=daily_env, capture_output=True)
        assert pr_bad.returncode == 1 and pr_bad.stderr == b"" and json.loads(pr_bad.stdout.decode("utf-8"))["status"] == "CORRUPT"
    real_ledger.init_clean_ledger(backup_existing_mirror=False, allow_nonempty_reset=True)
    real_ledger.import_ledger({"positions": [{"code": "603175.SH", "name": "超颖电子", "qty": 1000, "cost_price": 42.5}]})
    mdoc = json.loads(mir_p.read_text(encoding="utf-8")); mdoc["positions"][0]["cost_price"] = 99.9
    mir_p.write_text(json.dumps(mdoc, ensure_ascii=False), encoding="utf-8")
    pr_drift = subprocess.run([sys.executable, cli_script, "ledger", "status"], cwd=str(ext_cwd), env=daily_env, capture_output=True)
    assert pr_drift.returncode == 1 and json.loads(pr_drift.stdout.decode("utf-8"))["status"] == "MIRROR_DRIFT"

    # 3) 任意外部 cwd 下 arena-peek UTF-8 输出测试
    class _PanelHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_GET(self):  # noqa: N802
            payload = {
                "ok": True,
                "active_agent_id": "xiatian",
                "seats": [{
                    "agent_id": "xiatian", "name": "夏天猫猫", "status": "ONLINE", "session_epoch": 15,
                    "onboarding": {"status": "GRADUATED", "graduated": True, "badge": "🎓 新手营已通关"},
                    "ap": {"daily_budget": 8, "used_today": 0, "remaining": 8},
                    "dojo_uids": ["d1"], "replay_uids": ["r1", "r2"],
                    "bound_session": {"agent_id": "summer", "session_id": "my7lft272aa85ocwpyu"},
                    "wake_contract": {"bot_slug": "summer", "session_id": "my7lft272aa85ocwpyu"},
                }],
                "seat": {
                    "agent_id": "xiatian", "name": "夏天猫猫", "status": "ONLINE", "session_epoch": 15,
                    "onboarding": {"status": "GRADUATED", "graduated": True, "badge": "🎓 新手营已通关"},
                    "ap": {"daily_budget": 8, "used_today": 0, "remaining": 8},
                    "dojo_uids": ["d1"], "replay_uids": ["r1", "r2"],
                    "bound_session": {"agent_id": "summer", "session_id": "my7lft272aa85ocwpyu"},
                    "wake_contract": {"bot_slug": "summer", "session_id": "my7lft272aa85ocwpyu"},
                },
                "account": {"uid": "arena_xiatian_8655", "initial_cash": 500000.0, "cash": 500000.0, "market_value": 0.0, "equity": 500000.0, "return_pct": 0.0, "realized_pnl": 0.0, "positions": [], "active_cond_orders": []},
                "wake_rules": [{"rule_id": "w1", "type": "price_above", "ts_code": "300308.SZ", "threshold": 392.7, "note": "观察"}],
                "wake_inbox": [{"rule_id": "pulse_1440", "ts": "2026-12-30 14:40:31", "trade_date": "20261230", "summary": "尾盘先手终审"}],
            }
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with _mock_http_server(_PanelHandler) as mock_panel_url:
        proc_peek = subprocess.run(
            [sys.executable, cli_script, "arena-peek", "--agent", "summer", "--panel-url", mock_panel_url],
            cwd=str(ext_cwd), env=daily_env, capture_output=True,
        )
        assert proc_peek.returncode == 0
        peek_doc = json.loads(proc_peek.stdout.decode("utf-8"))
        assert peek_doc["ok"] is True
        assert peek_doc["ledger_scope"] == "arena_sim"
        assert peek_doc["agent_id"] == "xiatian"
        assert peek_doc["seat_name"] == "夏天猫猫"
        assert "夏天猫猫" in peek_doc["summary_cn"]


def test_fin_bot_bind_exclusive_mount_and_watchroom_lock(tmp_path: Path, monkeypatch) -> None:
    _ws, _data, out = _seed_ws(tmp_path, monkeypatch)
    alma_cfg = tmp_path / "alma_cfg"
    agents_skills = tmp_path / "agents_global_skills"
    (alma_cfg / "skills").mkdir(parents=True)
    agents_skills.mkdir(parents=True)
    butler_soul = alma_cfg / "SOUL.md"
    butler_soul.write_text("# Alma Butler\nKeep clean.\n", encoding="utf-8")

    summer_dir = alma_cfg / "bots" / "bot_8300acc8f9"
    summer_dir.mkdir(parents=True)
    summer_soul = summer_dir / "SOUL.md"
    summer_mem = summer_dir / "MEMORY.md"
    summer_soul.write_text("# 夏天\n\n原始灵魂设定。\n", encoding="utf-8")
    summer_mem.write_text("# 夏天长期记忆\n- 跨会话互通记忆锚点。\n", encoding="utf-8")

    other_dir = alma_cfg / "bots" / "bot_636f55bbd9"
    other_dir.mkdir(parents=True)
    (other_dir / "SOUL.md").write_text("# 01\n", encoding="utf-8")

    monkeypatch.setenv("ALMA_CONFIG_DIR", str(alma_cfg))
    monkeypatch.setenv("AGENTS_GLOBAL_SKILLS_DIR", str(agents_skills))

    (out / "agent_arena").mkdir(parents=True, exist_ok=True)
    (out / "agent_arena" / "registry.json").write_text(
        json.dumps({"agents": {"xiatian": {"wake_contract": {"bot_id": "bot_8300acc8f9", "bot_slug": "summer", "session_id": "my7lft272aa85ocwpyu"}}}}, ensure_ascii=False),
        encoding="utf-8",
    )

    threads_state: dict[str, dict[str, Any]] = {
        "my7lft272aa85ocwpyu": {"id": "my7lft272aa85ocwpyu", "title": "竞技场看盘·夏天猫猫", "skillIds": None},
        "my7drss03qsdzzjuje0": {"id": "my7drss03qsdzzjuje0", "title": "夏天", "skillIds": None},
    }

    class _AlmaHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _json(self, obj: Any, code: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/api/bots?"):
                return self._json({"bots": [
                    {"id": "alma", "slug": "alma", "name": "Alma", "isDefault": True, "soulPath": str(butler_soul), "dmThreadId": "dm_alma"},
                    {"id": "bot_8300acc8f9", "slug": "summer", "name": "夏天", "isDefault": False, "soulPath": str(summer_soul), "dmThreadId": "my7drss03qsdzzjuje0"},
                    {"id": "bot_636f55bbd9", "slug": "zero-one", "name": "01", "isDefault": False, "soulPath": str(other_dir / "SOUL.md"), "dmThreadId": "dm_01"},
                ]})
            if self.path == "/api/bots/summer":
                return self._json({
                    "id": "bot_8300acc8f9", "slug": "summer", "name": "夏天", "isDefault": False,
                    "soulPath": str(summer_soul), "dmThreadId": "my7drss03qsdzzjuje0",
                    "soul": summer_soul.read_text(encoding="utf-8"),
                })
            if self.path.startswith("/api/threads/"):
                tid = self.path.split("/api/threads/", 1)[1]
                return self._json(threads_state[tid]) if tid in threads_state else self._json({"error": "not found"}, 404)
            return self._json({"error": "unknown"}, 404)

        def do_PUT(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path.startswith("/api/threads/"):
                tid = self.path.split("/api/threads/", 1)[1]
                if "skillIds" in body:
                    threads_state[tid]["skillIds"] = body["skillIds"]
                return self._json(threads_state[tid])
            if self.path.startswith("/api/bots/"):
                return self._json({"ok": True})
            return self._json({"error": "unknown"}, 404)

    with _mock_http_server(_AlmaHandler) as mock_alma_url:
        # 严禁挂载给默认总管家 @alma
        with pytest.raises(PermissionError):
            fin_bot_bind.bind_financial_bot("alma", base_url=mock_alma_url)

        # 专属挂载 @summer + 幂等重跑校验
        r1 = fin_bot_bind.bind_financial_bot("summer", base_url=mock_alma_url)
        assert r1["ok"] is True
        soul_after_1 = summer_soul.read_text(encoding="utf-8")
        assert "主人的实盘仓 (`real`)" in soul_after_1
        assert "我的竞技场训练仓 (`arena_sim`)" in soul_after_1
        assert "【历史闯关训练】" in soul_after_1
        assert (summer_dir / "skills" / "fin-assistant" / "SKILL.md").is_file()

        r2 = fin_bot_bind.bind_financial_bot("summer", base_url=mock_alma_url)
        assert r2["ok"] is True
        assert summer_soul.read_text(encoding="utf-8") == soul_after_1

        # 跨会话记忆零破坏、总管家与其他 Bot 零污染、看盘房 skillIds==[] 而主私聊 dmThreadId 未被误锁
        assert summer_mem.read_text(encoding="utf-8") == "# 夏天长期记忆\n- 跨会话互通记忆锚点。\n"
        assert butler_soul.read_text(encoding="utf-8") == "# Alma Butler\nKeep clean.\n"
        assert (other_dir / "SOUL.md").read_text(encoding="utf-8") == "# 01\n"
        assert not (alma_cfg / "skills" / "fin-assistant").exists()
        assert not (agents_skills / "fin-assistant").exists()
        assert threads_state["my7lft272aa85ocwpyu"]["skillIds"] == []
        assert threads_state["my7drss03qsdzzjuje0"]["skillIds"] is None

        rv = fin_bot_bind.bind_financial_bot("summer", base_url=mock_alma_url, verify_only=True)
        assert rv["ok"] is True and rv["bot_skill_mounted"] is True and rv["soul_bound"] is True and rv["watchrooms_all_locked"] is True
        assert fin_bot_bind.main(["--bot", "summer", "--alma-url", mock_alma_url, "--verify-only"]) == 0
        threads_state["my7lft272aa85ocwpyu"]["skillIds"] = ["rogue_skill"]
        assert fin_bot_bind.main(["--bot", "summer", "--alma-url", mock_alma_url, "--verify-only"]) == 1
        threads_state["my7lft272aa85ocwpyu"]["skillIds"] = []
        fin_bot_bind.bind_financial_bot("summer", base_url=mock_alma_url, unbind=True)
        assert fin_bot_bind.main(["--bot", "summer", "--alma-url", mock_alma_url, "--verify-only"]) == 1


def test_new_modules_budget_and_no_legacy_hardcoding() -> None:
    p2, legacy_tok = fin_paths.panel_v2_dir(), "夏天" + "-activity"
    thin_md = fin_bot_bind._build_bot_thin_skill_md("a/SKILL.md", "b/alma_fin_cli.py", "c/python.exe", "summer")
    assert len(thin_md.splitlines()) <= 450 and legacy_tok not in thin_md
    new_files = [
        *(p2 / "tools" / "fin_assistant" / n for n in (
            "__init__.py", "fin_paths.py", "fin_brick_cyq.py", "fin_ledger_wl.py",
            "fin_diag.py", "fin_market_intel.py", "fin_review_brief.py",
            "alma_fin_cli.py", "fin_bot_bind.py", "tests/test_fin_phase1.py", "tests/test_fin_phase2.py",
        )),
        *(p2 / "tools" / "fupan_v3").glob("*.py"),
        *(p2 / "tools" / "report_builder" / n for n in ("__init__.py", "md2html.py", "md_blocks.py", "md_wechat.py", "report.css")),
        p2 / "examples" / "agent_skills" / "fin-assistant" / "SKILL.md",
    ]
    for fp in new_files:
        assert fp.is_file(), f"缺失新建文件: {fp}"
        txt = fp.read_text(encoding="utf-8")
        assert (lines := len(txt.splitlines())) <= 450, f"单文件超 450 行上限: {fp} ({lines}L)"
        if fp.name != "fin_paths.py": assert legacy_tok not in txt, f"除 fin_paths.py 外严禁硬编码旧目录名: {fp}"

# -*- coding: utf-8 -*-
"""无 API 订阅制桥接路由（/api/ai/hosts & /api/ai/runs）与复盘提示词网关单测。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.core import ai_review, contract, paths, sim_clock
from app.core.main import create_app


def _seed_ai_ws(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    ws = tmp_path / "ws"
    data = ws / "data"
    panel = data / "panel"
    out = data / "panel_v2"
    (out / "score").mkdir(parents=True)
    panel.mkdir(parents=True)
    (ws / "夏天-activity" / "每日复盘").mkdir(parents=True)

    monkeypatch.setenv("PANEL_V2_WS", str(ws))
    monkeypatch.setenv("PANEL_V2_DATA_DIR", str(data))
    monkeypatch.setenv("PANEL_V2_OUT_DIR", str(out))

    (panel / "amv_regime_latest.json").write_text(
        json.dumps({"date": "2026-12-14", "state": "空", "amv": 141441.0, "ma10": 144749.2, "pct": -0.44}, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "watchlist.json").write_text(
        json.dumps({
            "groups": [
                {"id": "g_hold", "name": "持仓", "kind": "stock"},
                {"id": "sel_1214", "name": "1214", "kind": "stock"},
            ],
            "items": [
                {"code": "600400.SH", "name": "红豆股份", "kind": "stock", "group": "g_hold"},
                {"code": "603175.SH", "name": "超颖电子", "kind": "stock", "group": "sel_1214"},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "selection_latest.json").write_text(
        json.dumps({
            "date": "2026-12-14",
            "groups": [{
                "key": "精选Top30",
                "rows": [
                    {"code": "603175.SH", "code6": "603175", "name": "超颖电子", "pct": 1.2, "mainline": {"g": "C", "sn": "元件"}},
                    {"code": "000001.SZ", "code6": "000001", "name": "平安银行", "pct": -0.2, "mainline": {"g": "D", "sn": "银行"}},
                ],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    return ws, data, out


def test_retired_ai_api_key_routes_are_404(tmp_path: Path, monkeypatch) -> None:
    _seed_ai_ws(tmp_path, monkeypatch)
    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    with TestClient(app) as client:
        assert client.get("/api/ai/config").status_code == 404
        for ep in ("/api/ai/config", "/api/ai/test", "/api/ai/models", "/api/ai/recognize", "/api/ai/review/generate", "/api/ai/ask/stream"):
            assert client.post(ep, json={}).status_code == 404, f"retired route {ep} should be 404"


def test_ai_review_prompt_only_checks_user_pools_and_compact_digest(tmp_path: Path, monkeypatch) -> None:
    _seed_ai_ws(tmp_path, monkeypatch)
    bundle = ai_review.build_review_prompt_bundle("2026-12-14")
    assert bundle["ok"] is True
    assert bundle["date"] == "2026-12-14"
    assert bundle["digest_bytes"] <= 15000
    assert len(bundle["data_digest"].encode("utf-8")) <= 15000
    ps = bundle["pools_summary"]
    assert ps["holdings_count"] == 1 and ps["holdings"][0]["code6"] == "600400"
    assert ps["today_pool_count"] == 1 and ps["today_pool"][0]["code6"] == "603175"
    assert "平安银行" not in bundle["data_digest"]
    assert "超颖电子" in bundle["agent_prompt"]
    assert "BP-RUN" in bundle["standalone_prompt"]
    assert "battle-panel" in bundle["skill_install_prompt"]
    assert "每日复盘" in bundle["skill_contract_md"]
    assert len(ai_review._trim_utf8_bytes("中" * 8000, 15000).encode("utf-8")) <= 15000


def test_bridge_hosts_select_locator_and_replay_guards(tmp_path: Path, monkeypatch) -> None:
    ws, _data, _out = _seed_ai_ws(tmp_path, monkeypatch)
    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    with TestClient(app) as client:
        r_hosts = client.get("/api/ai/hosts")
        assert r_hosts.status_code == 200
        d = r_hosts.json()
        assert d["ok"] is True and d["active_host_id"] in d["by_id"]
        assert "mcp" in d and "workbuddy" in d["by_id"] and "web_ai" in d["by_id"]

        r_sel = client.post("/api/ai/hosts/select", json={"host_id": "workbuddy", "locator_host": "workbuddy", "locator_action": "install"})
        assert r_sel.status_code == 200
        ds = r_sel.json()
        assert ds["preferred_host"] == "workbuddy"
        assert ds["locator_result"]["installed"] if "installed" in ds["locator_result"] else ds["locator_result"]["ok"]
        assert (ws / ".agents" / "skills" / "battle-panel" / "SKILL.md").is_file()

        r_rm = client.post("/api/ai/hosts/select", json={"locator_host": "workbuddy", "locator_action": "remove"})
        assert r_rm.status_code == 200
        assert not (ws / ".agents" / "skills" / "battle-panel" / "SKILL.md").exists()

        tok = sim_clock.set_sim_context(sim_clock.SimContext(mode="replay", as_of_date="20261214", as_of_time="10:30:00", blind=True))
        try:
            assert client.get("/api/ai/review/prompt").status_code == 409
            assert client.post("/api/ai/hosts/select", json={"host_id": "web_ai"}).status_code == 409
            assert client.post("/api/ai/hosts/pair/init", json={}).status_code == 409
            assert client.post("/api/ai/hosts/pair/claim", json={}).status_code == 409
            assert client.post("/api/ai/hosts/pair/confirm", json={}).status_code == 409
            assert client.post("/api/ai/hosts/pair/clipboard", json={}).status_code == 409
            assert client.delete("/api/ai/hosts/hermes::quant_v1").status_code == 409
            assert client.post("/api/ai/runs", json={"task_type": "daily_review"}).status_code == 409
            assert client.post("/api/ai/runs/x/commit", json={}).status_code == 409
            assert client.post("/api/ai/runs/x/cancel").status_code == 409
        finally:
            sim_clock.reset_sim_context(tok)

        # Replay GET /api/ai/runs/{run_id} must NOT auto-commit to disk
        rw_ro = client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "workbuddy", "date": "2026-12-16"}).json()
        out_ro = Path(rw_ro["output_path"])
        out_ro.write_text("# 日复盘 2026-12-16（周三 · 回放禁写）\n\n正文。\n", encoding="utf-8")
        os.utime(out_ro, (time.time() - 5.0, time.time() - 5.0))
        tok2 = sim_clock.set_sim_context(sim_clock.SimContext(mode="replay", as_of_date="20261214", as_of_time="10:30:00"))
        try:
            rp_ro = client.get(f"/api/ai/runs/{rw_ro['run_id']}")
            assert rp_ro.status_code == 200 and rp_ro.json()["status"] == "WAITING_OUTPUT"
            assert not (ws / "夏天-activity" / "每日复盘" / "日复盘 2026-12-16.md").exists()
        finally:
            sim_clock.reset_sim_context(tok2)


def test_bridge_runs_workbuddy_auto_commit_doubao_envelope_and_cancel(tmp_path: Path, monkeypatch) -> None:
    ws, _data, _out = _seed_ai_ws(tmp_path, monkeypatch)
    inv_calls: list[int] = []
    saved_hook = contract._HOOKS.get("review.invalidate_scan")  # noqa: SLF001
    contract._HOOKS["review.invalidate_scan"] = lambda: inv_calls.append(1)  # noqa: SLF001
    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    try:
        with TestClient(app) as client:
            # 1) Workbuddy 创建工单 -> 模拟落盘 -> GET 自动 commit + 触发 invalidate_scan
            rw = client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "workbuddy", "date": "2026-12-14"})
            assert rw.status_code == 200
            wb = rw.json()
            assert wb["status"] == "WAITING_OUTPUT" and wb["watch_command"]
            out_p = Path(wb["output_path"])
            out_p.write_text("# 日复盘 2026-12-14（周一 · 监听自动入库）\n\n> 🎯 **一句话**：测试。\n", encoding="utf-8")
            os.utime(out_p, (time.time() - 3.0, time.time() - 3.0))
            rp = client.get(f"/api/ai/runs/{wb['run_id']}")
            assert rp.status_code == 200 and rp.json()["status"] == "COMMITTED"
            target_md = ws / "夏天-activity" / "每日复盘" / "日复盘 2026-12-14.md"
            assert target_md.is_file() and "监听自动入库" in target_md.read_text(encoding="utf-8")
            assert len(inv_calls) == 1

            # 2) 豆包/网页端创建工单 -> 错误信封 400 -> 正确信封遇到正式稿 409 CONFLICT -> force_overwrite 二次确认 200
            rd = client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "web_ai", "date": "2026-12-14"})
            assert rd.status_code == 200
            cb = rd.json()
            assert cb["status"] == "WAITING_PASTE" and cb["envelope"] in cb["clipboard_prompt"]
            r_bad = client.post(f"/api/ai/runs/{cb['run_id']}/commit", json={"pasted_text": "# 日复盘 2026-12-14\n无信封"})
            assert r_bad.status_code == 400 and r_bad.json()["error_code"] == "ENVELOPE_MISMATCH"
            good_paste = f"{cb['envelope']}\n# 日复盘 2026-12-14（周一 · 豆包回填）\n\n新正文。\n{cb['envelope']}"
            r_conf = client.post(f"/api/ai/runs/{cb['run_id']}/commit", json={"pasted_text": good_paste})
            assert r_conf.status_code == 409 and r_conf.json()["error_code"] == "FORMAL_REVIEW_EXISTS"
            r_force = client.post(f"/api/ai/runs/{cb['run_id']}/commit", json={"force_overwrite": True})
            assert r_force.status_code == 200 and r_force.json()["status"] == "COMMITTED"
            assert "豆包回填" in target_md.read_text(encoding="utf-8")

            # 3) Cancel 释放槽位锁
            rc1 = client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "workbuddy", "date": "2026-12-15"}).json()
            r_busy = client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "workbuddy", "date": "2026-12-15"})
            assert r_busy.status_code == 409 and r_busy.json()["error_code"] == "SLOT_BUSY"
            assert client.post(f"/api/ai/runs/{rc1['run_id']}/cancel").json()["status"] == "CANCELLED"
            assert client.post("/api/ai/runs", json={"task_type": "daily_review", "requested_host": "workbuddy", "date": "2026-12-15"}).status_code == 200
    finally:
        if saved_hook is None:
            contract._HOOKS.pop("review.invalidate_scan", None)  # noqa: SLF001
        else:
            contract._HOOKS["review.invalidate_scan"] = saved_hook  # noqa: SLF001


def test_canonical_review_contract_single_source_and_thin_onboarding(tmp_path: Path) -> None:
    """验证唯一契约源动态抽取 + 首跑引导/空态话术均已转为薄指针且不铺排 Top30。"""
    custom_daily = (
        "# 每日复盘契约\n\n"
        "## 1. 路径\n- path\n\n"
        "## 2. 报头契约\n- SENTINEL_RULE_ALPHA\n\n"
        "## 5. 推荐复盘骨架\n- SENTINEL_RULE_BETA\n\n"
        "## 6. 预警联动\n- SHOULD_NOT_BE_IN_CORE_SPEC\n"
    )
    spec = ai_review._extract_canonical_review_spec(custom_daily)
    assert "SENTINEL_RULE_ALPHA" in spec and "SENTINEL_RULE_BETA" in spec and "SHOULD_NOT_BE_IN_CORE_SPEC" not in spec
    sys_prompt = ai_review._build_system_prompt(custom_daily)
    assert "SENTINEL_RULE_ALPHA" in sys_prompt and "SENTINEL_RULE_BETA" in sys_prompt

    from tools import seed_starter_docs

    ws = tmp_path / "starter_ws"
    data_dir = ws / "data"
    panel_dir = data_dir / "panel"
    panel_dir.mkdir(parents=True)
    (panel_dir / "amv_regime_latest.json").write_text(json.dumps({"date": "2026-12-14", "state": "偏多"}, ensure_ascii=False), encoding="utf-8")
    (panel_dir / "selection_latest.json").write_text(json.dumps({
        "date": "2026-12-14", "stats": {"hits": 20},
        "groups": [{"key": "精选Top30", "rows": [{"code6": "000001", "name": "平安银行", "pct": 1.2}]}],
    }, ensure_ascii=False), encoding="utf-8")
    assert seed_starter_docs.seed_review_doc(ws, data_dir, panel_dir, log=lambda *_: None) is True
    starter_md = (ws / "夏天-activity" / "每日复盘" / "日复盘 2026-12-14.md").read_text(encoding="utf-8")
    assert "选股精选速览" not in starter_md and "平安银行" not in starter_md
    assert "✨ AI 复盘 / 提示词" in starter_md and "references/daily-review.md" in starter_md

    from app.plugins.review import backend as review_backend

    guide = review_backend._review_md_guide("2026-12-14", "无文件")
    for lbl in ("原因：", "缺文件：", "放这里：", "怎么生成："):
        assert lbl in guide
    assert "✨ AI 复盘 / 提示词" in guide and "仓库 docs/" not in guide


def test_ai_concept_prompt_and_bridge_commit_gate(tmp_path: Path, monkeypatch) -> None:
    ws, _data, _out = _seed_ai_ws(tmp_path, monkeypatch)
    cdir = ws / "夏天-activity" / "概念追踪"
    (cdir / "光通信CPO").mkdir(parents=True, exist_ok=True)
    (cdir / "固态电池").mkdir(parents=True, exist_ok=True)
    (cdir / "光通信CPO" / "概况.md").write_text("# 光通信CPO\n\n## 1. 概念定义\n光互连。\n", encoding="utf-8")
    (cdir / "固态电池" / "概况.md").write_text("# 固态电池\n\n## 1. 概念定义\n固态。\n", encoding="utf-8")

    valid_master = (
        "# 概念与催化总表\n\n> 最后更新：2026-12-14\n\n"
        "## 活跃概念\n\n"
        "| 概念 | 当前阶段 | 逻辑 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 |\n"
        "|---|---|---|---|---|---|---|\n"
        "| [光通信CPO](./光通信CPO/概况.md) | **主升·放量(3d)** | 1.6T光互连 | 中期 | 2026-12-14 | 订单公告 | 中际旭创 |\n\n"
        "## 观察池\n\n"
        "| 方向 | 参照板块 | 多空 | 待验证 |\n"
        "|---|---|---|---|\n"
        "| 国产算力 | 华为昇腾 886058.TI | 空 | 招标落地 |\n\n"
        "## 产业链链位映射\n\n"
        "| 概念 | 上游 | 本环节 | 下游 |\n"
        "|---|---|---|---|\n"
        "| 光通信CPO | 光芯片 | 光模块 | 算力中心 |\n\n"
        "## 已归档\n\n"
        "| 概念 | 说明 |\n"
        "|---|---|\n"
        "| [固态电池](./固态电池/概况.md) | 破位归档 |\n"
    )
    (cdir / "概念与催化总表.md").write_text(valid_master, encoding="utf-8")

    reset_calls: list[int] = []
    saved_hook = contract._HOOKS.get("concept.reset_cache")  # noqa: SLF001
    contract._HOOKS["concept.reset_cache"] = lambda: reset_calls.append(1)  # noqa: SLF001
    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    try:
        with TestClient(app) as client:
            rp_m = client.get("/api/ai/concept/prompt", params={"mode": "master", "date": "2026-12-14"})
            assert rp_m.status_code == 200
            bm = rp_m.json()
            assert bm["ok"] is True and bm["task_type"] == "concept_master"
            assert bm["digest_bytes"] <= 15000
            assert "concept-tracker.md" in bm["agent_prompt"]

            rp_c = client.get("/api/ai/concept/prompt", params={"mode": "card", "concept_name": "光通信CPO", "date": "2026-12-14"})
            assert rp_c.status_code == 200 and rp_c.json()["task_type"] == "concept_card"

            # Sim Replay 双盲态严格拦截
            tok = sim_clock.set_sim_context(sim_clock.SimContext(mode="replay", as_of_date="20261214", as_of_time="10:30:00", blind=True))
            try:
                assert client.get("/api/ai/concept/prompt").status_code == 409
            finally:
                sim_clock.reset_sim_context(tok)

            # 1) concept_master 走 workbuddy 提交：先验证漏掉『多空』被拦截，再验证合法四表落盘并触发 concept.reset_cache
            run_r = client.post("/api/ai/runs", json={"task_type": "concept_master", "requested_host": "workbuddy", "date": "2026-12-14"}).json()
            out_p = Path(run_r["output_path"])
            bad_md = valid_master.replace("| 方向 | 参照板块 | 多空 | 待验证 |", "| 方向 | 参照板块 | AMV | 待验证 |")
            out_p.write_text(bad_md, encoding="utf-8")
            r_bad = client.post(f"/api/ai/runs/{run_r['run_id']}/commit", json={"force_overwrite": True})
            assert r_bad.status_code == 400 and r_bad.json()["error_code"] == "CONTRACT_VIOLATION"

            good_md = valid_master.replace("**主升·放量(3d)**", "**分歧·换手(4d)**")
            out_p.write_text(good_md, encoding="utf-8")
            r_ok = client.post(f"/api/ai/runs/{run_r['run_id']}/commit", json={"force_overwrite": True})
            assert r_ok.status_code == 200 and r_ok.json()["status"] == "COMMITTED"
            assert "分歧·换手(4d)" in (cdir / "概念与催化总表.md").read_text(encoding="utf-8")
            assert len(reset_calls) >= 1

            # 2) concept_card 走 web_ai（豆包复制提示词 + BP-RUN 信封）提交
            rc = client.post("/api/ai/runs", json={"task_type": "concept_card", "requested_host": "web_ai", "concept_name": "光通信CPO", "date": "2026-12-14"}).json()
            env = rc["envelope"]
            good_card = (
                "# 光通信CPO\n\n## 1. 一句话定位\n光互连。\n\n## 2. 产业链链位\n光模块。\n\n"
                "## 3. 当前阶段\n> 📅 **2026-12-14**：**分歧(4d)**\n\n"
                "## 4. 时间线\n- **2026-12-14**：新订单（信源：巨潮资讯 公告 2026-088）\n\n"
                "## 5. 核心标的池\n- 中际旭创\n"
            )
            rc_ok = client.post(f"/api/ai/runs/{rc['run_id']}/commit", json={"pasted_text": f"{env}\n{good_card}\n{env}", "force_overwrite": True})
            assert rc_ok.status_code == 200 and rc_ok.json()["status"] == "COMMITTED"
    finally:
        if saved_hook is None:
            contract._HOOKS.pop("concept.reset_cache", None)  # noqa: SLF001
        else:
            contract._HOOKS["concept.reset_cache"] = saved_hook  # noqa: SLF001


def test_dynamic_host_pairing_http_clipboard_unbind_and_shadow_routes(tmp_path: Path, monkeypatch) -> None:
    import re
    from tools import shadow_check

    _seed_ai_ws(tmp_path, monkeypatch)
    app = create_app(plugins_dir=tmp_path / "empty_plugins", web_dir=paths.WEB_DIR)
    with TestClient(app) as client:
        # OpenAPI routes must be declared in shadow_check.DECLARED_NEW_ROUTES
        oas_paths = set((client.get("/openapi.json").json().get("paths") or {}).keys())
        ai_paths = {p for p in oas_paths if p.startswith("/api/ai/")}
        assert ai_paths.issubset(set(shadow_check.DECLARED_NEW_ROUTES.keys()))

        # 1) Two-step HTTP pairing: init -> claim (yellow) -> replay rejected -> confirm (green)
        r_init = client.post("/api/ai/hosts/pair/init", json={})
        assert r_init.status_code == 200
        init_doc = r_init.json()
        m_tok = re.search(r"bp_pair_[A-Za-z0-9_-]{16,}", init_doc["prompt_text"])
        assert m_tok is not None
        tok = m_tok.group(0)

        r_claim = client.post("/api/ai/hosts/pair/claim", json={"pair_token": tok, "host_name": "Hermes", "sub_agent_name": "quant_v1"})
        assert r_claim.status_code == 200 and r_claim.json()["status"] == "CONNECTING"
        assert client.post("/api/ai/hosts/pair/claim", json={"pair_token": tok, "host_name": "Hermes"}).status_code == 400

        # Unsafe HTTP port (panel self port 8810 even with spoofed body panel_port, or public URL) rejected with 400
        c_doc = r_claim.json()
        r_spoof_port = client.post("/api/ai/hosts/pair/confirm", json={
            "pair_id": c_doc["pair_id"], "handshake_nonce": c_doc["handshake_nonce"],
            "panel_port": 9999, "call_mode": "http", "transport": {"http_url": "http://127.0.0.1:8810/api/ai/runs"},
        })
        assert r_spoof_port.status_code == 400 and r_spoof_port.json()["error_code"] == "UNSAFE_HTTP_ENDPOINT"
        r_bad_url = client.post("/api/ai/hosts/pair/confirm", json={
            "pair_id": c_doc["pair_id"], "handshake_nonce": c_doc["handshake_nonce"],
            "call_mode": "http", "transport": {"http_url": "https://evil.example.com/hook"},
        })
        assert r_bad_url.status_code == 400 and r_bad_url.json()["error_code"] == "UNSAFE_HTTP_ENDPOINT"

        r_conf = client.post("/api/ai/hosts/pair/confirm", json={
            "pair_id": c_doc["pair_id"], "handshake_nonce": c_doc["handshake_nonce"],
            "display_name": "Hermes · 量化一号", "call_mode": "file-semi-auto",
        })
        assert r_conf.status_code == 200 and r_conf.json()["status"] == "MOUNTED"
        assert r_conf.json()["agent_key"] == "hermes::quant_v1"

        # 2) Clipboard pairing forces call_mode="clipboard" even if JSON payload claims "cli"
        r_init2 = client.post("/api/ai/hosts/pair/init").json()
        tok2 = re.search(r"bp_pair_[A-Za-z0-9_-]{16,}", r_init2["prompt_text"]).group(0)  # type: ignore[union-attr]
        r_cb = client.post("/api/ai/hosts/pair/clipboard", json={
            "pasted_text": f'<!-- BP-PAIR:{tok2} -->{{"host_name":"WebBot","sub_agent_name":"chat","call_mode":"cli","transport":{{"cli_bin":"cmd.exe"}}}}<!-- /BP-PAIR -->',
        })
        assert r_cb.status_code == 200 and r_cb.json()["host"]["call_mode"] == "clipboard" and r_cb.json()["host"]["tier"] == 3

        # 3) Builtin clipboard::web_default delete refused with 400; custom agent delete succeeds
        r_prot = client.delete("/api/ai/hosts/clipboard::web_default")
        assert r_prot.status_code == 400 and r_prot.json()["error_code"] == "BUILTIN_HOST_PROTECTED"

        r_del = client.delete("/api/ai/hosts/hermes::quant_v1")
        assert r_del.status_code == 200 and "hermes::quant_v1" not in r_del.json()["by_id"]

        # 4) Malformed ttl_s returns 400 INVALID_TTL instead of unhandled 500
        for bad_ttl in ("abc", {"x": 1}):
            r_bad_ttl = client.post("/api/ai/hosts/pair/init", json={"ttl_s": bad_ttl})
            assert r_bad_ttl.status_code == 400 and r_bad_ttl.json()["error_code"] == "INVALID_TTL"


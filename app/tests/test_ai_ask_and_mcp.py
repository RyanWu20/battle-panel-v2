# -*- coding: utf-8 -*-
"""方案 C（极简内置随手问抽屉 + 本地只读 MCP 外挂）自动化单测与守门测试。"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import ai_mcp, paths, sim_clock
from app.core.main import create_app


def _seed_workspace(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    ws = tmp_path / "ws"
    data = ws / "data"
    panel = data / "panel"
    news_dir = data / "news"
    out = data / "panel_v2"
    (out / "score").mkdir(parents=True)
    (out / "real_ledger").mkdir(parents=True)
    panel.mkdir(parents=True)
    news_dir.mkdir(parents=True)

    monkeypatch.setenv("PANEL_V2_WS", str(ws))
    monkeypatch.setenv("PANEL_V2_DATA_DIR", str(data))
    monkeypatch.setenv("PANEL_V2_OUT_DIR", str(out))

    (panel / "amv_regime_latest.json").write_text(
        json.dumps({"date": "2026-12-14", "state": "偏多", "amv": 152000.0, "ma10": 148000.0, "pct": 1.25}, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "position_cap_latest.json").write_text(
        json.dumps({"date": "2026-12-14", "cap_pct": 60, "reason": "偏多环境"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "amv_mainline_v3_latest.json").write_text(
        json.dumps({
            "by_code": {
                "881121.TI": {"name": "半导体", "grade": "S", "pct": 3.4, "d1": 1.8},
                "881155.TI": {"name": "银行", "grade": "D", "pct": -0.5, "d1": 0.6},
            },
            "stock_summary": {
                "603175": {"role_sector_name": "半导体"},
            },
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "watchlist.json").write_text(
        json.dumps({
            "groups": [
                {"id": "stock_holdings", "name": "持仓", "kind": "stock"},
                {"id": "default", "name": "自选", "kind": "stock"},
            ],
            "items": [
                {"code": "603175.SH", "name": "超颖电子", "kind": "stock", "group": "stock_holdings"},
                {"code": "000001.SZ", "name": "平安银行", "kind": "stock", "group": "default"},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (out / "real_ledger" / "ledger.json").write_text(
        json.dumps({
            "positions": [
                {"code": "600519.SH", "code6": "600519", "name": "贵州茅台", "qty": 100, "cost_price": 1500.0},
            ],
            "trades": [],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (out / "score" / "latest.json").write_text(
        json.dumps({
            "meta": {"asof": "2026-12-14"},
            "rows": {
                "603175.SH": {"score": 84.5, "grade": "A", "dna_r3_tox": 0.18},
            },
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "risk_badges_latest.json").write_text(
        json.dumps({
            "meta": {"retired": True, "retired_at": "2026-12-19", "note": "5m暗中派发经两年因果回测无排雷力已下线"},
            "by_code": {"603175": {"stealth_dist": False}},
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # 创建测试只读 news.db
    conn = sqlite3.connect(str(news_dir / "news.db"))
    conn.execute(
        "CREATE TABLE news_raw (uid TEXT PRIMARY KEY, source TEXT, source_ts INTEGER, trade_date TEXT, "
        "time_text TEXT, title TEXT, content TEXT, stock_codes TEXT, stock_names TEXT)"
    )
    conn.execute(
        "CREATE TABLE news_tag (uid TEXT PRIMARY KEY, norm_title TEXT, usability TEXT, usability_reason TEXT)"
    )
    conn.execute(
        "INSERT INTO news_raw VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "cls_001", "cls", 1765700000, "20261214", "14:20",
            "半导体设备国产替代再提速，超颖电子获大单",
            "财联社12月14日电，半导体产业链持续景气，603175.SH 超颖电子与 000001.SZ 获机构关注。",
            "603175.SH 000001.SZ", "超颖电子 平安银行",
        ),
    )
    conn.execute(
        "INSERT INTO news_tag VALUES (?, ?, ?, ?)",
        ("cls_001", "半导体设备国产替代再提速", "U1", "重大订单催化"),
    )
    conn.commit()
    conn.close()
    return ws, data, out


@pytest.fixture(scope="module")
def _empty_app(tmp_path_factory: pytest.TempPathFactory):
    return create_app(plugins_dir=tmp_path_factory.mktemp("empty_plugins"), web_dir=paths.WEB_DIR)


def test_ask_prompts_and_zero_key_prompt_render(tmp_path: Path, monkeypatch, _empty_app) -> None:
    _seed_workspace(tmp_path, monkeypatch)
    with TestClient(_empty_app) as client:
        r = client.get("/api/ai/ask/prompts")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert "603175" in body["holding_codes"]
        assert "600519" in body["holding_codes"]
        assert body["mcp"]["enabled"] is (ai_mcp.FastMCP is not None)
        assert any(p["id"] == "stock_quick" for p in body["prompts"])

        # 个股无 Key 渲染提示词（含 snapshot_preview）
        r_stk = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH", "prompt_id": "stock_deep"})
        assert r_stk.status_code == 200
        j_stk = r_stk.json()
        assert j_stk["ok"] is True
        assert "603175" in j_stk["prompt_text"]
        assert "半导体" in j_stk["prompt_text"]
        assert "603175" in j_stk["meta"]["snapshot_preview"]

        # 板块无 Key 渲染提示词
        r_sec = client.post("/api/ai/ask/prompt", json={"scope": "sector", "code": "881121.TI", "name": "半导体"})
        assert r_sec.status_code == 200
        assert "半导体" in r_sec.json()["prompt_text"]

        # 快讯直读 news.db + 穿透持仓/自选
        r_news = client.post("/api/ai/ask/prompt", json={"scope": "news", "uid": "cls_001", "fallback_title": "伪造标题"})
        assert r_news.status_code == 200
        j_news = r_news.json()
        assert "半导体设备国产替代再提速" in j_news["prompt_text"]
        assert "伪造标题" not in j_news["prompt_text"]
        assert "hit_holdings" in j_news["prompt_text"]


def test_ask_prompts_and_prompt_do_not_create_hana_session(tmp_path: Path, monkeypatch, _empty_app) -> None:
    from tools.agent_bridge import fast_ask

    _seed_workspace(tmp_path, monkeypatch)
    created: list[str] = []

    def _no_create(*_a, **_k):
        created.append("new-detached")
        return {"sid": "should-not-create", "spath": "/tmp/should-not-create"}

    monkeypatch.setattr(fast_ask, "_create_hana_detached_session", _no_create)
    monkeypatch.setattr(
        fast_ask,
        "resolve_fast_host",
        lambda *_a, **_k: {
            "ok": True,
            "host": {"id": "hana::jinze-4", "call_mode": "hana", "hana_agent_id": "jinze-4", "label": "HANA · jinze-4"},
            "hana_info": {"base_url": "http://127.0.0.1:9", "token": "t", "port": 9, "pid": 1},
        },
    )

    with TestClient(_empty_app) as client:
        r = client.get("/api/ai/ask/prompts")
        assert r.status_code == 200 and r.json()["ok"] is True
        rp = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH", "prompt_id": "stock_quick"})
        assert rp.status_code == 200 and rp.json()["ok"] is True
    assert created == []


def test_ask_stream_retired_returns_404(tmp_path: Path, monkeypatch, _empty_app) -> None:
    _seed_workspace(tmp_path, monkeypatch)
    with TestClient(_empty_app) as client:
        assert client.post("/api/ai/ask/stream", json={"scope": "stock", "code": "603175.SH"}).status_code == 404


def test_ask_fast_sse_and_signal_cards_contract(tmp_path: Path, monkeypatch, _empty_app) -> None:
    from tools.agent_bridge import fast_ask

    _seed_workspace(tmp_path, monkeypatch)

    def _fake_stream(messages, **_kwargs):
        prompt_inline = fast_ask.build_fast_inline_prompt(messages)
        assert "严禁调用" not in prompt_inline
        assert "不可违背铁律" not in prompt_inline
        assert "自由调用你的工具" in prompt_inline
        assert "603175" in prompt_inline
        yield {"type": "meta", "host_id": "hana::hanako", "host_label": "HANA · 夏天", "mode": "hana_ws"}
        yield {"type": "status", "tool_calls": 1, "text": "🔧 HANA · 夏天 正在调用工具核查数据（第 1 步）…"}
        yield {"type": "delta", "text": "核心业务与盘面共振分析：\n", "first_token_ms": 420}
        yield {"type": "delta", "text": "下方关键支撑与证伪风险点明确。", "first_token_ms": 420}
        yield {"type": "done", "host_id": "hana::hanako", "host_label": "HANA · 夏天", "first_token_ms": 420, "elapsed_ms": 980, "tool_calls": 1}

    monkeypatch.setattr(fast_ask, "stream_fast_ask", _fake_stream)

    with TestClient(_empty_app) as client:
        rp = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH", "prompt_id": "stock_quick"})
        assert rp.status_code == 200
        cards = rp.json()["meta"]["cards"]
        assert isinstance(cards, list) and len(cards) >= 5
        assert all({"id", "tier", "title", "badge", "tone", "summary_line"} <= set(c.keys()) for c in cards)

        # 自定义提问不得夹带默认盘面八股任务指令
        rq = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH", "prompt_id": "stock_quick", "user_query": "说说这个公司的基本面"})
        assert rq.status_code == 200
        q_txt = rq.json()["prompt_text"]
        assert "说说这个公司的基本面" in q_txt
        assert "多空分歧、关键攻防位置" not in q_txt

        rf = client.post("/api/ai/ask/fast", json={"scope": "stock", "code": "603175.SH", "prompt_id": "stock_quick"})
        assert rf.status_code == 200
        assert "text/event-stream" in rf.headers.get("content-type", "")
        events = [json.loads(line[5:].strip()) for line in rf.text.splitlines() if line.startswith("data:")]
        assert [e["type"] for e in events] == ["cards", "meta", "status", "delta", "delta", "done"]
        assert "证伪风险点" in "".join(e.get("text", "") for e in events if e["type"] == "delta")

    tok = sim_clock.set_sim_context(sim_clock.SimContext(mode="replay", as_of_date="20261214", as_of_time="10:30:00", blind=True))
    try:
        with TestClient(_empty_app) as client:
            rb = client.post("/api/ai/ask/fast", json={"scope": "stock", "code": "603175.SH"})
            assert rb.status_code == 409 and rb.json()["error"] == "sim_blind_blocked"
    finally:
        sim_clock.reset_sim_context(tok)


def test_non_blind_replay_pit_seals_live_json_and_ws_eof_aborts_hana(tmp_path: Path, monkeypatch, _empty_app) -> None:
    from tools.agent_bridge import fast_ask, fast_ws
    from tools.agent_bridge.runner import _encode_ws_client_frame

    _seed_workspace(tmp_path, monkeypatch)
    # 注入无 asof 的 score/latest.json，验证非双盲回放态必须 Fail-Closed 拦截实盘文件与未来快讯
    (tmp_path / "ws" / "data" / "panel_v2" / "score" / "latest.json").write_text(
        json.dumps({"meta": {}, "rows": {"603175.SH": {"score": 99.9, "grade": "S"}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    tok = sim_clock.set_sim_context(sim_clock.SimContext(mode="replay", as_of_date="20261201", as_of_time="10:30:00", daily_watermark="20261130", blind=False))
    try:
        with TestClient(_empty_app) as client:
            rs = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH"})
            assert rs.status_code == 200
            pt = rs.json()["prompt_text"]
            assert "99.9" not in pt
            assert "偏多" not in pt
            assert "半导体设备国产替代再提速" not in pt
            assert "历史回放防未来提示" in pt and "严禁引用或检索" in pt
            rsec = client.post("/api/ai/ask/prompt", json={"scope": "sector", "code": "881121.TI", "name": "半导体"})
            assert "3.4%" not in rsec.json()["prompt_text"]
    finally:
        sim_clock.reset_sim_context(tok)

    # 故障注入：HANA WS 吐 1 个 text_delta 后中途 EOF 断流，必须报 error 且触发 /abort（绝不可误报 done）
    aborted_sids: list[str] = []
    created_sessions: list[str] = []

    class FakeResp:
        def __init__(self, code: int, body: dict):
            self.status_code, self._b = code, body
        def json(self) -> dict:
            return self._b

    def _fake_http(method: str, url: str, **_kw):
        if url.endswith("/api/sessions/new-detached"):
            created_sessions.append(url)
            return FakeResp(200, {"sessionId": "sid_eof_1", "path": "/tmp/s1"})
        if url.endswith("/api/ws-ticket"):
            return FakeResp(200, {"ticket": "tk1"})
        if "/abort" in url:
            aborted_sids.append(url)
            return FakeResp(200, {"ok": True})
        return FakeResp(404, {})

    class FakeSock:
        def __init__(self, raw_frames: bytes):
            self._buf = bytearray(raw_frames)
        def settimeout(self, _t): pass
        def sendall(self, _b): pass
        def shutdown(self, _h): pass
        def close(self): pass
        def recv(self, n: int) -> bytes:
            if not self._buf:
                return b""
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out

    delta_msg = json.dumps({"type": "text_delta", "sessionId": "sid_eof_1", "delta": "半截话"}).encode("utf-8")
    # 服务端发给客户端的帧不带 mask bit：0x81 + len + payload，随后 EOF
    server_frame = bytes([0x81, len(delta_msg)]) + delta_msg
    fake_sock = FakeSock(server_frame)

    evs = list(fast_ask._stream_hana_fast(
        "test", {"id": "hana::hanako", "label": "HANA", "hana_agent_id": "hanako"},
        {"port": 30743, "token": "t", "base_url": "http://127.0.0.1:30743"},
        http_request=_fake_http,
        ws_connect=lambda _p, _w: fast_ws.WsReader(fake_sock),  # type: ignore[arg-type]
    ))
    assert any(e.get("type") == "error" for e in evs)
    assert not any(e.get("type") == "done" for e in evs)
    assert len(aborted_sids) == 1 and "sid_eof_1" in aborted_sids[0]
    assert len(created_sessions) == 1

    # 验证实盘创建 HANA 会话不强塞 memoryEnabled=False / thinkingLevel=off，且多步 tool_start 自动续期空闲超时不误杀
    import time as _t
    created_bodies: list[dict] = []

    def _fake_http_tools(method: str, url: str, **kw):
        if url.endswith("/api/sessions/new-detached"):
            created_bodies.append(dict(kw.get("json") or {}))
            return FakeResp(200, {"sessionId": "sid_tool_1", "path": "/tmp/st1"})
        if url.endswith("/api/ws-ticket"):
            return FakeResp(200, {"ticket": "tk2"})
        return FakeResp(200, {"ok": True})

    def _mk_frame(obj: dict) -> bytes:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        return (bytes([0x81, len(raw)]) if len(raw) < 126 else bytes([0x81, 126, (len(raw) >> 8) & 0xFF, len(raw) & 0xFF])) + raw

    class PacedSock(FakeSock):
        def __init__(self, frames: list[bytes], gap_s: float):
            super().__init__(b"")
            self._q = list(frames)
            self._gap = gap_s
        def recv(self, n: int) -> bytes:
            if not self._buf and self._q:
                _t.sleep(self._gap)
                self._buf.extend(self._q.pop(0))
            return super().recv(n)

    paced = PacedSock([
        _mk_frame({"type": "tool_start", "sessionId": "sid_tool_1", "name": "query_f10"}),
        _mk_frame({"type": "tool_start", "sessionId": "sid_tool_1", "name": "query_balance"}),
        _mk_frame({"type": "text_delta", "sessionId": "sid_tool_1", "delta": "完整基本面结论"}),
        _mk_frame({"type": "turn_end", "sessionId": "sid_tool_1"}),
    ], gap_s=0.09)
    # 单步空闲阈值 0.20s，4 帧总耗时 ~0.36s > 0.20s：靠 tool_start 心跳续期必须完整成功而不超时
    evs_ok = list(fast_ask._stream_hana_fast(
        "说说基本面", {"id": "hana::hanako", "label": "HANA · 夏天", "hana_agent_id": "hanako"},
        {"port": 30743, "token": "t", "base_url": "http://127.0.0.1:30743"},
        timeout_s=0.20, http_request=_fake_http_tools,
        ws_connect=lambda _p, _w: fast_ws.WsReader(paced),  # type: ignore[arg-type]
    ))
    assert created_bodies and "memoryEnabled" not in created_bodies[0] and "thinkingLevel" not in created_bodies[0]
    assert any(e.get("type") == "status" and "query_f10" in e.get("text", "") for e in evs_ok)
    done_ev = next(e for e in evs_ok if e.get("type") == "done")
    assert done_ev["tool_calls"] == 2

    # 回放态建会话若失败必须 Fail-Closed，绝不可去掉 memoryEnabled=False 重试裸奔
    rep_calls: list[dict] = []
    def _fail_rep(_m, _u, **kw):
        rep_calls.append(dict(kw.get("json") or {}))
        return FakeResp(400, {"error": "bad param"})
    assert fast_ask._create_hana_detached_session({"base_url": "http://127.0.0.1:30743", "token": "t"}, "hanako", _fail_rep, replay_isolated=True) is None
    assert len(rep_calls) == 1 and rep_calls[0].get("memoryEnabled") is False


def test_blind_replay_blocks_ask_and_mcp(tmp_path: Path, monkeypatch, _empty_app) -> None:
    _seed_workspace(tmp_path, monkeypatch)
    tok = sim_clock.set_sim_context(
        sim_clock.SimContext(mode="replay", as_of_date="20261214", as_of_time="10:30:00", blind=True)
    )
    try:
        with TestClient(_empty_app) as client:
            r1 = client.post("/api/ai/ask/prompt", json={"scope": "stock", "code": "603175.SH"})
            assert r1.status_code == 409
            assert r1.json()["error"] == "sim_blind_blocked"

            r2 = client.post("/api/ai/runs", json={"task_type": "quick_ask", "ask_payload": {"scope": "stock", "code": "603175.SH"}})
            assert r2.status_code == 409
            assert r2.json()["error"] == "sim_blind_blocked"

            if ai_mcp.FastMCP is not None:
                r_mcp = client.post(
                    "/mcp",
                    headers={"Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "get_market_overview", "arguments": {}}},
                )
                assert r_mcp.status_code == 200
                assert "sim_blind_blocked" in r_mcp.text
    finally:
        sim_clock.reset_sim_context(tok)


@pytest.mark.skipif(ai_mcp.FastMCP is None, reason="可选依赖 fastmcp 未安装，跳过 /mcp 挂载测试")
def test_mcp_streamable_http_all_six_tools_no_redirect(tmp_path: Path, monkeypatch, _empty_app) -> None:
    _seed_workspace(tmp_path, monkeypatch)
    hdrs = {"Accept": "application/json, text/event-stream"}

    with TestClient(_empty_app, follow_redirects=False) as client:
        # 确认不污染 OpenAPI
        oas = client.get("/openapi.json").json()
        assert "/mcp" not in (oas.get("paths") or {})

        # initialize
        r_init = client.post("/mcp", headers=hdrs, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
        })
        assert r_init.status_code == 200

        # tools/list
        r_list = client.post("/mcp", headers=hdrs, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        assert r_list.status_code == 200
        tool_names = {t["name"] for t in r_list.json()["result"]["tools"]}
        assert tool_names == {
            "get_market_overview",
            "get_stock_brief",
            "compare_stocks",
            "get_news_detail",
            "get_user_pools",
            "validate_panel_theme",
        }

        def _call(tool: str, args: dict) -> dict:
            resp = client.post("/mcp", headers=hdrs, json={
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": tool, "arguments": args},
            })
            assert resp.status_code == 200
            sc = resp.json()["result"].get("structuredContent")
            if sc is not None:
                return sc
            return json.loads(resp.json()["result"]["content"][0]["text"])

        assert _call("get_market_overview", {})["amv_regime"]["state"] == "偏多"
        assert _call("get_stock_brief", {"code": "603175.SH"})["facts"]["code6"] == "603175"
        assert _call("compare_stocks", {"codes": ["603175.SH", "000001.SZ"]})["count"] == 2
        assert _call("get_news_detail", {"uid": "cls_001"})["facts"]["news"]["usability"] == "U1"
        assert _call("get_news_detail", {"keyword": "半导体"})["count"] == 1
        pools = _call("get_user_pools", {})
        assert len(pools["real_positions"]) == 1

        # 主题模板 + 合法/非法校验
        tpl = _call("validate_panel_theme", {})
        assert tpl["mode"] == "template"
        ok_val = _call("validate_panel_theme", {"theme_json": json.dumps(tpl["template"])})
        assert ok_val["valid"] is True
        bad_val = _call("validate_panel_theme", {"theme_json": json.dumps({"id": "dark", "name": "bad"})})
        assert bad_val["valid"] is False


def test_frontend_static_guards_for_ai_drawer() -> None:
    web = paths.WEB_DIR
    css = (web / "shell_ai_drawer.css").read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css), "shell_ai_drawer.css 不得含裸 hex"
    assert not re.search(r"\b(?:rgba?|hsla?)\s*\(", css), "shell_ai_drawer.css 不得含裸 rgb/rgba/hsl"
    assert "::-webkit-scrollbar" not in css, "shell_ai_drawer.css 不得覆写滚动条"
    assert "data-ai-dock" in css

    chrome = (paths.PLUGINS_DIR / "kline" / "frontend" / "v2" / "host_chrome.js").read_text(encoding="utf-8")
    assert len(chrome.splitlines()) <= 600, "host_chrome.js 须保持 <= 600 行"
    assert "els.aiBtn.hidden = !!masked" in chrome

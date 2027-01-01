# -*- coding: utf-8 -*-
"""tools/agent_arena/tests/test_universal_wake_and_fencing.py · 通用反向唤醒协议、Alma 23001 独立看盘房隔离与 7 项红队防线回归单测。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import http.server
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
from unittest.mock import patch
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient as FastAPITestClient
import httpx
import pytest
from starlette.testclient import TestClient as StarletteTestClient

from app.plugins.agent_arena import store as plugin_store_mod
from app.plugins.agent_arena.backend import register as register_arena_plugin
from tools.agent_arena.auth import AuthManager
from tools.agent_arena.companion_harvest import harvest_pending_companion_replies
from tools.agent_arena.hana_wake import drain_companion_queue, probe_bound_sessions_streaming
from tools.agent_arena.mcp_server import build_http_gateway_app
from tools.agent_arena.panel_client import PanelClient
from tools.agent_arena.service import ArenaService
from tools.agent_arena.storage import ArenaStorage
from tools.agent_arena.wake_contract import BLOCKED_WAKE_PORTS, build_sanitized_cli_env
from tools.agent_arena.wake_dispatcher import deliver_universal_wake, reset_dispatcher_state
from tools.agent_arena.wake_probes import reset_provision_cooldowns


def _load_arena_client_mod() -> Any:
    spec_p = Path(__file__).resolve().parents[3] / "examples" / "agent_skills" / "agent-arena" / "scripts" / "arena_client.py"
    spec = importlib.util.spec_from_file_location("arena_client_sdk_under_test", spec_p)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build_mock_panel() -> tuple[PanelClient, dict[str, Any]]:
    st: dict[str, Any] = {"universes": {}, "order_hits": 0, "cancel_hits": 0, "cond_hits": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        if method == "POST" and path == "/api/p/sim/universes":
            uid = body["uid"]
            st["universes"][uid] = {
                "uid": uid, "name": body.get("name"), "mode": "live_paper",
                "initial_cash": 100000.0, "cash": 100000.0, "frozen_cash": 0.0,
                "realized_pnl": 0.0, "positions": {}, "pending_orders": [], "cond_orders": [],
            }
            return httpx.Response(200, json={"ok": True, "universe": st["universes"][uid]})
        if method == "GET" and path.startswith("/api/p/sim/universe/"):
            uid = path.split("/api/p/sim/universe/", 1)[1]
            uni = st["universes"].get(uid)
            if uni is None:
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(200, json={"ok": True, "universe": uni, "positions_list": list(uni["positions"].values()), "summary": {"equity": uni["cash"]}})
        if method == "POST" and path.endswith("/order/preview"):
            return httpx.Response(200, json={"ok": True, "quote": {"ts_code": body.get("ts_code"), "last": 26.5, "limit_up": 29.15, "limit_down": 23.85, "fresh": True}})
        if method == "POST" and path.startswith("/api/p/sim/universe/") and path.endswith("/order"):
            st["order_hits"] += 1
            uid = path.split("/api/p/sim/universe/", 1)[1].split("/", 1)[0]
            uni = st["universes"][uid]
            return httpx.Response(200, json={"ok": True, "status": "FILLED", "needs_confirm": False, "order": {"order_id": f"ord_{st['order_hits']}"}, "execution": {"ts_code": body["ts_code"], "side": body["side"], "qty": 200, "price": 26.5}, "universe": uni})
        if method == "POST" and "/order/" in path and path.endswith("/cancel"):
            st["cancel_hits"] += 1
            return httpx.Response(200, json={"ok": True, "cancelled": True})
        if method == "POST" and path.endswith("/cond_orders"):
            st["cond_hits"] += 1
            return httpx.Response(200, json={"ok": True, "cond_order": {"cond_id": f"c_{st['cond_hits']}", "status": "ACTIVE"}})
        if method == "GET" and path.startswith("/api/p/kline/"):
            return httpx.Response(200, json={"ok": True, "quote": {"ts_code": "600030.SH", "name": "中信证券", "last": 26.5, "change_pct": 2.1}, "daily_bars": {"cols": ["trade_date", "close", "vol"], "rows": [["20261228", 26.5, 1000]]}})
        return httpx.Response(200, json={"ok": True, "latest": {"amv_regime": "BULL", "emotion_score": 66}})

    return PanelClient(
        base_url="http://127.0.0.1:8810",
        cache_ttl_s=0.0,
        http_client=httpx.Client(base_url="http://127.0.0.1:8810", transport=httpx.MockTransport(handler)),
    ), st


class _StubPluginCtx:
    def __init__(self, data_dir: Path, db_path: Path) -> None:
        self.id = "agent_arena"
        self.data_dir = data_dir
        self.config = {"mcp_port": 8819}
        self._db_path = db_path
        self.quotes = None

    def db_read(self, _name: str) -> sqlite3.Connection:
        return sqlite3.connect(str(self._db_path))

    def json_read(self, _name: str) -> Any:
        return {"600030.SH": "中信证券", "300308.SZ": "中际旭创", "600519.SH": "贵州茅台"}


def _setup_plugin_and_gateway(tmp_path: Path) -> tuple[FastAPITestClient, StarletteTestClient, ArenaService, plugin_store_mod.ArenaPluginStore, dict[str, Any]]:
    reset_dispatcher_state()
    reset_provision_cooldowns()
    arena_dir = tmp_path / "agent_arena"
    sim_dir = tmp_path / "sim"
    db_path = tmp_path / "track_pool.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, close REAL)")
    conn.commit()
    conn.close()
    ctx = _StubPluginCtx(arena_dir, db_path)
    pstore = plugin_store_mod.ArenaPluginStore(ctx=ctx, mcp_port=8819)
    fapp = FastAPI()
    fapp.include_router(register_arena_plugin(ctx, sim_base_dir=sim_dir), prefix="/api/p/agent_arena")
    pclient = FastAPITestClient(fapp)

    gstorage = ArenaStorage(base_dir=arena_dir)
    gauth = AuthManager(gstorage)
    mpanel, panel_st = _build_mock_panel()
    svc = ArenaService(gstorage, gauth, mpanel)
    gclient = StarletteTestClient(build_http_gateway_app(svc))
    return pclient, gclient, svc, pstore, panel_st


class _MockAlmaServer:
    """本地 127.0.0.1 随机端口 Mock Alma v0.4.3167 HTTP 服务。"""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ask_calls: list[dict[str, Any]] = []
        self.dm_calls: list[dict[str, Any]] = []
        self.send_calls: list[dict[str, Any]] = []
        self.compact_calls: list[str] = []
        self.compact_gate = threading.Event()
        self.compact_gate.set()
        self.compact_started = threading.Event()
        self.compact_fail = False
        self.usage_pct: dict[str, float] = {}
        self.force_busy_409: set[str] = set()
        self.deleted_threads: set[str] = set()
        self.send_delay_s: float = 0.0
        self.active_sends = 0
        self.max_concurrent_sends = 0
        self._watch_seq = 0
        self.bots = [
            {"id": "bot_35657d959f", "slug": "xiaoqiao", "name": "小乔", "dmThreadId": "dm_xq_main"},
            {"id": "bot_8300acc8f9", "slug": "summer", "name": "夏天", "dmThreadId": "dm_main_1"},
        ]
        self.threads: dict[str, dict[str, Any]] = {
            "dm_main_1": {
                "id": "dm_main_1", "title": "夏天主私聊", "model": "gemini:gemini-4-neon",
                "metadata": {"botDm": {"botId": "bot_8300acc8f9", "slug": "summer"}},
                "busy": False, "state": "done", "reply": {"messageId": "m_dm_0", "text": "日常闲聊"},
            },
            "spare_t2": {
                "id": "spare_t2", "title": "备用独立看盘房", "model": "gemini:gemini-4-neon",
                "metadata": {"personalRun": {"botId": "bot_8300acc8f9", "slug": "summer"}},
                "busy": False, "state": "done", "reply": {"messageId": "m_sp_0", "text": "就绪"},
            },
        }
        srv = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, doc: Any) -> None:
                raw = json.dumps(doc, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self) -> dict[str, Any]:
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

            def do_GET(self) -> None:  # noqa: N802
                p = urlparse(self.path).path
                if p == "/api/health":
                    self._send_json(200, {"status": "ok", "version": "0.4.3167"}); return
                if p == "/api/bots":
                    self._send_json(200, {"bots": srv.bots}); return
                if p == "/api/search/threads":
                    self._send_json(200, {"threads": []}); return
                if p.startswith("/api/threads/"):
                    rest = p[len("/api/threads/"):].split("/")
                    tid = rest[0]
                    if tid in srv.deleted_threads or tid not in srv.threads:
                        self._send_json(404, {"error": "thread_not_found"}); return
                    tdoc = srv.threads[tid]
                    if len(rest) == 1:
                        self._send_json(200, tdoc); return
                    if rest[1] == "context-usage":
                        pct = srv.usage_pct.get(tid, 12.5)
                        self._send_json(200, {"threadId": tid, "usagePercent": pct, "totalTokens": 120000, "contextWindow": 1048576}); return
                    if rest[1] == "run-status":
                        self._send_json(200, {"id": tid, "title": tdoc["title"], "busy": tdoc["busy"], "state": tdoc["state"], "reply": tdoc["reply"]}); return
                self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:  # noqa: N802
                p = urlparse(self.path).path
                body = self._read_body()
                if p.startswith("/api/bots/") and p.endswith("/dm"):
                    srv.dm_calls.append({"path": p, "body": body})
                    self._send_json(500, {"error": "dm_forbidden"}); return
                if p.startswith("/api/bots/") and p.endswith("/ask"):
                    slug = p[len("/api/bots/"):-len("/ask")]
                    with srv.lock:
                        srv._watch_seq += 1
                        new_tid = f"watch_t{srv._watch_seq}"
                        bot = next((b for b in srv.bots if b["slug"] == slug), {"id": "bot_x", "slug": slug})
                        srv.threads[new_tid] = {
                            "id": new_tid, "title": body.get("title") or slug, "model": "magpie:group/kimi",
                            "metadata": {"personalRun": {"botId": bot["id"], "slug": slug}},
                            "busy": False, "state": "done", "reply": {"messageId": f"m_{new_tid}_0", "text": "已就位"},
                        }
                        srv.ask_calls.append({"slug": slug, "thread_id": new_tid, "body": body})
                    self._send_json(200, {"ok": True, "run": {"threadId": new_tid}}); return
                if p.startswith("/api/threads/") and p.endswith("/send"):
                    tid = p[len("/api/threads/"):-len("/send")]
                    if tid in srv.deleted_threads or tid not in srv.threads:
                        self._send_json(404, {"error": "thread_deleted"}); return
                    if tid in srv.force_busy_409:
                        self._send_json(409, {"error": "thread_busy"}); return
                    with srv.lock:
                        srv.active_sends += 1
                        srv.max_concurrent_sends = max(srv.max_concurrent_sends, srv.active_sends)
                    try:
                        if srv.send_delay_s > 0:
                            time.sleep(srv.send_delay_s)
                        with srv.lock:
                            srv.send_calls.append({"thread_id": tid, "text": body.get("text") or ""})
                            srv.threads[tid]["busy"] = True
                            srv.threads[tid]["state"] = "running"
                    finally:
                        with srv.lock:
                            srv.active_sends -= 1
                    self._send_json(202, {"ok": True, "accepted": True}); return
                if p.startswith("/api/threads/") and p.endswith("/compact"):
                    tid = p[len("/api/threads/"):-len("/compact")]
                    srv.compact_calls.append(tid)
                    srv.compact_started.set()
                    srv.compact_gate.wait(timeout=5.0)
                    if srv.compact_fail:
                        self._send_json(500, {"error": "compact_failed"}); return
                    srv.usage_pct[tid] = 24.0
                    self._send_json(200, {"ok": True, "threadId": tid}); return
                self._send_json(404, {"error": "not_found"})

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self._httpd.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._httpd.shutdown()
            self._httpd.server_close()


def test_1_alma_watch_room_isolation_async_compact_404_rebuild_and_harvest(tmp_path: Path) -> None:
    pclient, gclient, svc, pstore, _ = _setup_plugin_and_gateway(tmp_path)
    alma = _MockAlmaServer()
    try:
        # 1.1 主私聊零污染与中英文归属对齐（席位 agent_id="xiatian", name="夏天" -> Bot slug="summer", dmThreadId="dm_main_1"）
        rc = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "xiatian", "name": "夏天", "chibi_skin": "gemini"})
        assert rc.status_code == 200
        tok_xt = rc.json()["token"]

        ck = gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok_xt}"}, json={
            "bind_tag": "xiatian:init1",
            "caller_env": {"ALMA_API_URL": alma.base_url, "ALMA_THREAD_ID": "dm_main_1"},
        }).json()
        assert ck["ok"] is True
        wc = ck["wake_contract"]
        assert wc["host"] == "alma" and wc["session_id"] == "watch_t1"
        assert wc["session_id"] != "dm_main_1", "严禁将主私聊 dmThreadId 绑定为看盘房"
        assert len(alma.dm_calls) == 0
        assert len(alma.ask_calls) == 1 and alma.ask_calls[0]["slug"] == "summer"
        init_task = alma.ask_calls[0]["body"]["task"]
        for forbidden_tok in ("arena_client.py", "checkin", "resume", "--bind-tag"):
            assert forbidden_tok not in init_task, "首轮开房 task 严禁再次包含报到/换绑命令防递归套娃"

        # 显式传备用独立空房 --session-id spare_t2（归属 botId 匹配且 != dm_main_1）-> 直接绑定 spare_t2 不再开新房
        rc2 = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "summer2", "name": "夏天二号", "chibi_skin": "qwen"}).json()
        ck_spare = gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {rc2['token']}"}, json={
            "session_id": "spare_t2",
            "caller_env": {"ALMA_API_URL": alma.base_url, "ALMA_THREAD_ID": "dm_main_1"},
        }).json()
        assert ck_spare["ok"] is True and ck_spare["wake_contract"]["session_id"] == "spare_t2"
        assert len(alma.ask_calls) == 1, "显式传入合规独立房时不得额外调 /ask"

        # 1.2 原地 /send、409 忙线退避、异步非阻塞 /compact 与 404 单次重建不重复 /send
        alma.force_busy_409.add("watch_t1")
        seat_xt = svc.storage.get_seat("xiatian")
        res_409 = deliver_universal_wake(seat_xt, "盘中脉冲测试", storage=svc.storage)
        assert res_409["delivered"] is False and res_409.get("busy") is True
        alma.force_busy_409.discard("watch_t1")

        # 触发 usagePercent >= 80.0 后台异步压缩：断言主线程不阻塞，另一席位 summer2 正常投递！
        alma.usage_pct["watch_t1"] = 86.4
        alma.compact_gate.clear()
        alma.compact_started.clear()
        t0 = time.monotonic()
        res_comp = deliver_universal_wake(seat_xt, "压缩期间唤醒", storage=svc.storage)
        elapsed_main = time.monotonic() - t0
        assert elapsed_main < 0.8, "异步 /compact 严禁阻塞主守护循环线程"
        assert res_comp["delivered"] is False and res_comp.get("busy") is True and res_comp.get("compacting") is True
        assert alma.compact_started.wait(timeout=2.0)

        # 压缩进行中，另一席位 summer2 丝滑正常投递
        seat_s2 = svc.storage.get_seat("summer2")
        res_s2 = deliver_universal_wake(seat_s2, "二号席位并发唤醒", storage=svc.storage)
        assert res_s2["delivered"] is True and res_s2["session_id"] == "spare_t2"

        # 放行后台压缩（同时测试压缩单轮最多 1 次、不死循环也不丢唤醒）
        alma.threads["spare_t2"]["busy"] = False
        alma.threads["spare_t2"]["state"] = "done"
        alma.compact_fail = True
        alma.usage_pct["watch_t1"] = 91.0
        alma.compact_gate.set()
        for _ in range(30):
            time.sleep(0.03)
            res_after = deliver_universal_wake(svc.storage.get_seat("xiatian"), "压缩后正式送达", storage=svc.storage)
            if res_after.get("delivered"):
                break
        assert res_after["delivered"] is True
        assert alma.compact_calls == ["watch_t1"], "单轮压缩失败后必须直通投递，严禁死循环重压"
        alma.compact_fail = False
        alma.usage_pct["watch_t1"] = 18.0
        alma.threads["watch_t1"]["busy"] = False
        alma.threads["watch_t1"]["state"] = "done"

        # 404 失效重建：watch_t1 被删 -> 自动调 /api/bots/summer/ask 重建 watch_t2 投递当轮 wake_prompt 且不重复调 /send！
        alma.deleted_threads.add("watch_t1")
        sends_before = len(alma.send_calls)
        res_404 = deliver_universal_wake(svc.storage.get_seat("xiatian"), "404重建首轮指令", storage=svc.storage)
        assert res_404["delivered"] is True and res_404.get("reprovisioned") is True
        new_watch_tid = res_404["session_id"]
        assert new_watch_tid == "watch_t2"
        assert alma.ask_calls[-1]["body"]["task"] == "404重建首轮指令"
        assert len(alma.send_calls) == sends_before, "404 通过 /ask 建房投递后严禁再调 /send 重复发第二遍"
        assert svc.storage.get_seat("xiatian")["bound_session"]["session_id"] == "watch_t2"

        # 1.3 免 JSONL 桌宠气泡回采：companion/ask -> 快照旧 reply.messageId -> run-status?reply=1 更新后精准采摘 ANSWERED
        ask_resp = pclient.post("/api/p/agent_arena/seats/xiatian/companion/ask", json={"ts_code": "600030", "prompt_kind": "watch_together"})
        assert ask_resp.status_code == 200
        req_id = ask_resp.json()["request"]["req_id"]

        dr = drain_companion_queue(svc.storage, svc.panel)
        assert req_id in dr["delivered"]
        # 尚未生成完（busy=True 且 messageId 未变）时不提前误采旧回复
        st_map_busy = probe_bound_sessions_streaming(svc.storage.list_seats())
        hv0 = harvest_pending_companion_replies(svc.storage, st_map_busy)
        assert hv0 == {}

        # Alma 完成回复并更新 messageId + reply.text（无任何本地 .jsonl 文件）
        alma.threads["watch_t2"]["busy"] = False
        alma.threads["watch_t2"]["state"] = "done"
        alma.threads["watch_t2"]["reply"] = {
            "messageId": "m_watch_t2_ans_99",
            "text": "<think>内部推演不外露</think>中信证券早盘量比温和放大，25.8 附近承接扎实，可继续观察。",
        }
        st_map_done = probe_bound_sessions_streaming(svc.storage.list_seats())
        hv1 = harvest_pending_companion_replies(svc.storage, st_map_done)
        assert hv1.get("xiatian") == "ANSWERED"
        comp_st = json.loads((svc.storage.agent_dir("xiatian") / "companion_status.json").read_text(encoding="utf-8"))
        assert comp_st["status"] == "ANSWERED"
        assert "中信证券早盘量比温和放大" in comp_st["reply_text"]
        assert "内部推演" not in comp_st["reply_text"]
        assert "dm_main_1" not in {c["thread_id"] for c in alma.send_calls}, "全程零触碰主私聊"
    finally:
        alma.close()


def test_2_token_rotate_5_step_scrub_anti_zombie_and_migration_prompt(tmp_path: Path) -> None:
    pclient, gclient, svc, pstore, _ = _setup_plugin_and_gateway(tmp_path)
    rc = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "xiaoqiao", "name": "小乔", "chibi_skin": "gemini"}).json()
    tok1 = rc["token"]

    # 先模拟在旧 HANA 会话完成首次 checkin（成为已激活老席位，session_epoch=1）
    hana_home = tmp_path / "mock_hana"
    hana_home.mkdir(parents=True)
    (hana_home / "server-info.json").write_text(json.dumps({"port": 19991, "token": "h_tok", "pid": 123}), encoding="utf-8")
    old_ws_hits: list[dict[str, Any]] = []

    with patch("tools.agent_arena.hana_wake.discover_calling_session_contract", return_value={
        "version": 1, "mode": "http", "effective_mode": "http", "protocol": "hana_ws",
        "host": "hana", "host_label": "HANA", "agent_id": "xiaoqiao", "agent_name": "小乔",
        "session_id": "old_hana_s1", "session_path": str(hana_home / "s1.jsonl"),
        "approval_state": "APPROVED", "state": "BOUND", "binding_source": "bind_tag", "auto_wake_enabled": True, "epoch": 1,
    }):
        ck1 = gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok1}"}, json={"bind_tag": "xiaoqiao:old1"}).json()
    assert ck1["ok"] is True and svc.storage.get_seat("xiaoqiao")["bound_session"]["session_id"] == "old_hana_s1"

    # 造一条旧代次排队 companion_ask 与一条 CLAIMED 状态的 pending_note
    pclient.post("/api/p/agent_arena/seats/xiaoqiao/companion/ask", json={"ts_code": "600030.SH"})
    pclient.post("/api/p/agent_arena/seats/xiaoqiao/coach", json={"action": "note", "text": "切勿追高妖股"})
    pn_p = pstore.pending_note_path("xiaoqiao")
    pn_doc = json.loads(pn_p.read_text(encoding="utf-8"))
    pn_doc.update({"status": "CLAIMED", "claimed_at": "2026-12-28 09:30:00", "claim_wake_id": "wk_old"})
    pn_p.write_text(json.dumps(pn_doc, ensure_ascii=False), encoding="utf-8")

    # 执行重发密钥：验证五连清场 + 老席位 render_migration_prompt_v3
    rot = pclient.post("/api/p/agent_arena/seats/xiaoqiao/token", json={"rotate": True}).json()
    assert rot["ok"] is True and rot["rotated"] is True
    tok2 = rot["token"]
    mig_prompt = rot["invite_prompt"]
    assert "伙伴换家接续指令" in mig_prompt
    assert "/arena/bootstrap" in mig_prompt
    assert "resume --bind-tag xiaoqiao:" in mig_prompt and "--force-rebind" in mig_prompt
    assert "onboard start" not in mig_prompt

    raw_seat = svc.storage.get_seat("xiaoqiao")
    assert raw_seat["bound_session"] is None and raw_seat["wake_contract"] is None
    assert raw_seat["session_epoch"] == 2 and raw_seat["last_rotated_epoch"] == 2
    q_rows = [json.loads(ln) for ln in (svc.storage.base_dir / "companion_queue.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert q_rows[-1]["status"] == "CANCELLED" and q_rows[-1]["reason"] == "token_rotated"
    pn_after = json.loads(pn_p.read_text(encoding="utf-8"))
    assert pn_after["status"] == "PENDING" and pn_after["text"] == "切勿追高妖股"

    # 在无探针命中的陌生环境执行 checkin --bind-tag new:123 -> 旧 HANA 会话 0 次收到唤醒，干净进入 inbox 留言模式
    ck2 = gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok2}"}, json={"bind_tag": "new:123"}).json()
    assert ck2["ok"] is True
    seat_after = svc.storage.get_seat("xiaoqiao")
    assert seat_after["bound_session"] is None
    assert seat_after["wake_contract"]["effective_mode"] == "inbox"

    res_w = deliver_universal_wake(seat_after, "测试是否误唤醒旧HANA", storage=svc.storage, ws_sender=lambda *a, **kw: old_ws_hits.append({"a": a}))
    assert len(old_ws_hits) == 0, "旧 HANA 会话必须 0 次收到唤醒"
    assert res_w["transport"] == "inbox_only"


def test_3_crit01_cli_rce_and_env_sanitization_guard(tmp_path: Path) -> None:
    pclient, gclient, _, _, _ = _setup_plugin_and_gateway(tmp_path)
    tok = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "sec_cli", "name": "安全猫"}).json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # 1) 注入裸 argv / command / executable -> 400 硬拒绝
    for bad_wc in (
        {"mode": "cli", "argv": ["python", "-c", "evil"], "session_id": "ok_1"},
        {"mode": "cli", "command": "calc.exe", "session_id": "ok_1"},
        {"mode": "cli", "driver_id": "powershell", "session_id": "ok_1"},
        {"mode": "cli", "driver_id": "claude_code", "session_id": "--dangerously-skip-permissions"},
        {"mode": "cli", "driver_id": "codex", "session_id": "../escape"},
        {"mode": "http", "protocol": "hana_ws", "session_id": "forged"},
    ):
        resp = gclient.post("/arena/call/arena_checkin", headers=hdr, json={"wake_contract": bad_wc})
        assert resp.status_code == 400, f"应拦截恶意契约: {bad_wc}"

    # 2) 子进程环境变量剥离校验
    dirty_env = {
        "PATH": "/usr/bin", "PYTHONPATH": "/tmp/evil", "PYTHONSTARTUP": "/tmp/pwn.py",
        "NODE_OPTIONS": "--require /tmp/x.js", "HTTP_PROXY": "http://127.0.0.1:10808",
        "HTTPS_PROXY": "http://127.0.0.1:10809", "ALL_PROXY": "socks5://127.0.0.1:10808",
    }
    clean_env = build_sanitized_cli_env(dirty_env)
    assert clean_env.get("PATH") == "/usr/bin"
    for k in ("PYTHONPATH", "PYTHONSTARTUP", "NODE_OPTIONS", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        assert k not in clean_env


def test_4_crit02_blocked_ports_proxy_redirect_and_unknown_port_approval(tmp_path: Path) -> None:
    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)
    tok = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "sec_http", "name": "端口守卫猫"}).json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # 1) 黑名单端口（8810/8819/8787/10808/10809）与非字面量 127.0.0.1 一律 400 硬拒绝
    assert {8810, 8819, 8787, 10808, 10809}.issubset(BLOCKED_WAKE_PORTS)
    for bad_url in (
        "http://127.0.0.1:8810/api/admin",
        "http://127.0.0.1:8819/arena/call/place_order",
        "http://127.0.0.1:8787/internal",
        "http://127.0.0.1:10808/proxy",
        "http://127.0.0.1:10809/proxy",
        "http://localhost:23001/api/threads/t1/send",
        "http://[::1]:23001/api/threads/t1/send",
        "https://127.0.0.1:23001/api/threads/t1/send",
        "http://user:pass@127.0.0.1:23001/api",
    ):
        r_bad = gclient.post("/arena/call/arena_checkin", headers=hdr, json={"wake_contract": {"mode": "http", "url_template": bad_url}})
        assert r_bad.status_code == 400, f"必须拦截非法 URL: {bad_url}"

    # 2) 陌生本地端口首次注册自动进入 PENDING_APPROVAL（期间降级 inbox，0 次发请求），人工批准后激活直推，且 302 重定向必须被拒
    custom_hits: list[dict[str, Any]] = []
    redirect_mode = {"on": False}

    class CustomHookHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
            if redirect_mode["on"]:
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:8810/api/p/agent_arena/enabled")
                self.end_headers()
                return
            custom_hits.append(body)
            raw = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), CustomHookHandler)
    cport = int(httpd.server_address[1])
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        custom_url = f"http://127.0.0.1:{cport}/wake"
        r_pend = gclient.post("/arena/call/arena_checkin", headers=hdr, json={"wake_contract": {"mode": "http", "url_template": custom_url, "session_id": "cust_1"}})
        assert r_pend.status_code == 200
        wc_p = r_pend.json()["wake_contract"]
        assert wc_p["approval_state"] == "PENDING_APPROVAL" and wc_p["effective_mode"] == "inbox"

        # 批准前尝试唤醒 -> 降级 inbox，目标端口收到 0 次请求
        w_before = deliver_universal_wake(svc.storage.get_seat("sec_http"), "未批准前不得发出", storage=svc.storage)
        assert w_before["delivered"] is False and len(custom_hits) == 0

        # 主人在面板调用 /seats/sec_http/wake_approve 批准该端口
        r_app = pclient.post("/api/p/agent_arena/seats/sec_http/wake_approve")
        assert r_app.status_code == 200 and r_app.json()["approved"] is True

        w_after = deliver_universal_wake(svc.storage.get_seat("sec_http"), "批准后正式直推", storage=svc.storage)
        assert w_after["delivered"] is True and len(custom_hits) == 1 and custom_hits[0]["text"] == "批准后正式直推"

        # 开启 302 重定向 -> follow_redirects=False 直接判投递失败，绝不跟随跳转
        redirect_mode["on"] = True
        w_302 = deliver_universal_wake(svc.storage.get_seat("sec_http"), "测试302拦截", storage=svc.storage)
        assert w_302["delivered"] is False and w_302["reason"] == "redirect_rejected"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_5_crit03_04_script_epoch_fencing_and_resume_fail_closed(tmp_path: Path) -> None:
    pclient, gclient, svc, _, panel_st = _setup_plugin_and_gateway(tmp_path)
    sdk_mod = _load_arena_client_mod()
    rc = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "quant_fox", "name": "量化狐", "onboarding_mode": "autonomous"}).json()
    tok1 = rc["token"]

    # Host A 独立凭证目录与 Host B 独立凭证目录
    dir_a, dir_b = tmp_path / "host_a_seat", tmp_path / "host_b_seat"
    dir_a.mkdir(); dir_b.mkdir()
    (dir_a / ".arena_secret.json").write_text(json.dumps({"token": tok1, "base_url": "http://testserver"}), encoding="utf-8")
    (dir_b / ".arena_secret.json").write_text(json.dumps({"token": tok1, "base_url": "http://testserver"}), encoding="utf-8")

    # 用 StarletteTestClient 桥接 urllib.request.urlopen 以便直接测真实 ArenaClient SDK
    def _bridge_urlopen(req: Any, timeout: float = 20.0) -> Any:
        method = req.get_method()
        parsed = urlparse(req.full_url)
        path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        hdrs = dict(req.header_items())
        resp = gclient.request(method, path_q, content=req.data, headers=hdrs)
        if resp.status_code >= 400:
            raise sdk_mod.urllib.error.HTTPError(req.full_url, resp.status_code, resp.reason_phrase, resp.headers, io.BytesIO(resp.content))

        class _Resp(io.BytesIO):
            headers = resp.headers
            status = resp.status_code

            def __enter__(self) -> "_Resp": return self
            def __exit__(self, *a: Any) -> None: self.close()

        return _Resp(resp.content)

    with patch.object(sdk_mod.urllib.request, "urlopen", side_effect=_bridge_urlopen):
        cli_a = sdk_mod.ArenaClient(seat_dir=dir_a, min_interval_s=0.01)
        ck_a = cli_a.call("arena_checkin", skip_tutorial=True)
        assert ck_a["ok"] is True and ck_a["session_epoch"] == 1
        # 验证 .arena_secret.json 已持久化 session_epoch=1
        assert json.loads((dir_a / ".arena_secret.json").read_text(encoding="utf-8"))["session_epoch"] == 1

        # Host B 执行 arena_resume --bind-tag unmatched_tag（探针未扫到新会话）：断言 Fail-Closed 必然自增 session_epoch=2！
        cli_b = sdk_mod.ArenaClient(seat_dir=dir_b, min_interval_s=0.01)
        res_b = cli_b.call("arena_resume", bind_tag="quant_fox:unmatched99")
        assert res_b["ok"] is True
        assert res_b["epoch_bumped"] is True and res_b["session_epoch"] == 2
        assert "wake_binding_warning" in res_b
        assert json.loads((dir_b / ".arena_secret.json").read_text(encoding="utf-8"))["session_epoch"] == 2

        # strict_bind=True 时未命中直接 422 bind_tag_not_found
        with pytest.raises(sdk_mod.ArenaAPIError) as exc_strict:
            cli_b.call("arena_resume", bind_tag="quant_fox:missing_strict", strict_bind=True)
        assert exc_strict.value.status_code == 422 and exc_strict.value.error_code == "bind_tag_not_found"

        # 旧宿主 Host A 仍持有旧代次 session_epoch=1（client_role="script"），下单/撤单/条件单全部 409 拒单，账本零污染！
        orders_before = panel_st["order_hits"]
        with pytest.raises(sdk_mod.ArenaAPIError) as e_ord:
            cli_a.place_order(ts_code="600030.SH", side="BUY", qty=200, price=26.5, stop_loss_1r=25.0, thesis="旧宿主残留脚本下单")
        assert e_ord.value.status_code == 409 and e_ord.value.error_code == "session_superseded"

        with pytest.raises(sdk_mod.ArenaAPIError) as e_can:
            cli_a.cancel_order("ord_1", reason="旧宿主撤单")
        assert e_can.value.status_code == 409

        with pytest.raises(sdk_mod.ArenaAPIError) as e_cond:
            cli_a.manage_cond_order("add", ts_code="600030.SH", cond_type="stop_loss", trigger_price=25.0, qty=200)
        assert e_cond.value.status_code == 409
        assert panel_st["order_hits"] == orders_before and panel_st["cancel_hits"] == 0 and panel_st["cond_hits"] == 0

        # 重发密钥后，即使恶意脚本强传 session_epoch=0 + client_role="script" 也一律 409 熔断！
        tok2 = pclient.post("/api/p/agent_arena/seats/quant_fox/token", json={"rotate": True}).json()["token"]
        gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok2}"}, json={"skip_tutorial": True})
        r_zero = gclient.post("/arena/call/place_order", headers={"Authorization": f"Bearer {tok2}"}, json={
            "session_epoch": 0, "client_role": "script", "ts_code": "600030.SH", "side": "BUY",
            "qty": 200, "price": 26.5, "stop_loss_1r": 25.0, "thesis": "跨轮换0代次绕过测试", "horizon": "1-3d",
        })
        assert r_zero.status_code == 409 and r_zero.json()["error"] == "session_superseded"
        assert panel_st["order_hits"] == orders_before


def test_6_single_flight_lease_poll_ack_and_5_state_zero_jargon_ui(tmp_path: Path) -> None:
    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)

    # 6.1 同一席位并发触发脉冲与桌宠唤醒：单飞租约锁保证仅 1 条在途
    alma = _MockAlmaServer()
    alma.send_delay_s = 0.25
    try:
        rc = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "sf_pet", "name": "单飞猫", "chibi_skin": "claude"}).json()
        gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {rc['token']}"}, json={
            "session_id": "spare_t2", "caller_env": {"ALMA_API_URL": alma.base_url},
        })
        seat_sf = svc.storage.get_seat("sf_pet")
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = [pool.submit(deliver_universal_wake, seat_sf, f"并发消息{i}", storage=svc.storage) for i in range(3)]
            results = [f.result() for f in futs]
        delivered_cnt = sum(1 for r in results if r.get("delivered"))
        locked_cnt = sum(1 for r in results if r.get("busy") and r.get("reason") == "single_flight_locked")
        assert delivered_cnt == 1 and locked_cnt == 2
        assert alma.max_concurrent_sends == 1
    finally:
        alma.close()

    # 6.2 poll 长轮询接单 + /arena/wake/ack 主动交卷回填气泡
    rc_poll = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "poll_pet", "name": "巡检猫", "chibi_skin": "kimi"}).json()
    tok_poll = rc_poll["token"]
    gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok_poll}"}, json={"wake_contract": {"mode": "poll"}})
    ask_p = pclient.post("/api/p/agent_arena/seats/poll_pet/companion/ask", json={"ts_code": "300308", "prompt_kind": "watch_together"}).json()
    assert ask_p["ok"] is True and ask_p["mode"] == "poll"
    assert "巡检接单" in ask_p["request"]["feedback"]

    claimed = gclient.post("/arena/wake/poll", headers={"Authorization": f"Bearer {tok_poll}"}, json={"timeout": 0.5}).json()
    assert claimed["has_wake"] is True and claimed["req_id"] == ask_p["request"]["req_id"]
    ack_r = gclient.post("/arena/wake/ack", headers={"Authorization": f"Bearer {tok_poll}"}, json={
        "req_id": claimed["req_id"], "reply_text": "中际旭创主升趋势完好，回踩五日线关注。",
    }).json()
    assert ack_r["ok"] is True and ack_r["companion"]["status"] == "ANSWERED"

    # 6.3 inbox 留言模式：不亮 SESSION_LOST 小扳手、问股返回 200 温和中文留言提示、全链路零黑话泄漏
    rc_ib = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "inbox_pet", "name": "留言猫", "chibi_skin": "grok"}).json()
    gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {rc_ib['token']}"}, json={"wake_contract": {"mode": "inbox"}})

    comp_ib = pclient.get("/api/p/agent_arena/companion/state?agent_id=inbox_pet").json()
    assert comp_ib["companion"]["pose_state"] != "SESSION_LOST", "inbox 留言模式绝不得误亮 SESSION_LOST 故障扳手"
    assert comp_ib["seat"]["session_binding"]["short_label"] == "留言模式"

    ask_ib = pclient.post("/api/p/agent_arena/seats/inbox_pet/companion/ask", json={"ts_code": "600519", "prompt_kind": "watch_together"})
    assert ask_ib.status_code == 200
    ib_doc = ask_ib.json()["request"]
    assert ib_doc["status"] == "INBOX_SAVED"
    assert "已放进留言箱" in ib_doc["feedback"]

    st_full = pclient.get("/api/p/agent_arena/state?agent_id=inbox_pet").text + json.dumps(comp_ib, ensure_ascii=False) + ask_ib.text
    for banned_jargon in ("no_bound_session", "ARENA-BIND"):
        assert banned_jargon not in st_full, f"UI 响应严禁泄漏工程黑话: {banned_jargon}"

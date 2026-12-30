# -*- coding: utf-8 -*-
"""tools/agent_bridge/alma_adapter.py · Alma 金融专家 Bot 强制新开独立会话适配器与串台隔离守卫。

硬边界：
1. 仅暴露非默认启用领域专家 Bot（如 `alma::summer` 夏天），严禁挂载默认总管家 `@alma`（`isDefault=True`）。
2. 每次触发一律调用 `POST /api/bots/{slug}/ask` 新建独立无头线程，硬校验返回 `threadId`：
   - 非空且不等于该 Bot 的日常主聊天线程 `dmThreadId`；
   - 不属于 `:8819` `agent_arena` 竞技场看盘房绑定线程（含 `my7lft272aa85ocwpyu` 与 `agent_arena/registry.json`）；
   - 未在历史 `agent_runs` 中出现过（严禁跨工单复用旧线程）。
3. 创建后立即将无头线程标记 `gtdStatus=archived` + `skipUpdatedAt=True`，零侧边栏刷屏；取消/超时原生发送 WS `stop_generation`。
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import socket
import struct
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

import httpx

from tools.agent_bridge._common import (
    AgentBridgeError,
    assert_cwd_not_in_app,
    atomic_write_json,
    now_iso,
    redact_text,
    to_posix_path,
)

DEFAULT_ALMA_URL = "http://127.0.0.1:23001"
ALMA_PROBE_TIMEOUT_S = 3.5
STATIC_PROTECTED_WATCHROOM_THREADS: frozenset[str] = frozenset({"my7lft272aa85ocwpyu"})


def _encode_ws_client_frame(payload_bytes: bytes, opcode: int = 0x1) -> bytes:
    mask_key, n, header = os.urandom(4), len(payload_bytes), bytearray([0x80 | (opcode & 0x0F)])
    if n < 126: header.append(0x80 | n)
    elif n < 65536: header.append(0x80 | 126); header.extend(struct.pack("!H", n))
    else: header.append(0x80 | 127); header.extend(struct.pack("!Q", n))
    header.extend(mask_key)
    return bytes(header) + bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload_bytes))


def send_local_ws_json(port: int, path_with_query: str, message_obj: dict[str, Any], *, timeout_s: float = 5.0) -> None:
    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    raw_req = "\r\n".join([
        f"GET {path_with_query} HTTP/1.1", f"Host: 127.0.0.1:{port}",
        "Upgrade: websocket", "Connection: Upgrade",
        f"Sec-WebSocket-Key: {ws_key}", "Sec-WebSocket-Version: 13", "\r\n",
    ]).encode("ascii")
    payload = json.dumps(message_obj, ensure_ascii=False).encode("utf-8")
    with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout_s) as sock:
        sock.settimeout(timeout_s)
        sock.sendall(raw_req)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk: raise RuntimeError("WebSocket 握手被提前关闭")
            buf += chunk
            if len(buf) > 32768: raise RuntimeError("WebSocket 响应头超限")
        status_line = buf.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if " 101 " not in status_line: raise RuntimeError(f"WebSocket 握手失败: {status_line}")
        sock.sendall(_encode_ws_client_frame(payload, opcode=0x1))
        sock.settimeout(0.6)
        with contextlib.suppress(socket.timeout): _ = sock.recv(4096)
        with contextlib.suppress(OSError): sock.sendall(_encode_ws_client_frame(b"", opcode=0x8))


def resolve_alma_url(*, home_dir: Path | None = None, env: Mapping[str, str] | None = None) -> str:
    eff_env = os.environ if env is None else env
    if "PANEL_V2_ALMA_URL" in eff_env:
        raw = str(eff_env.get("PANEL_V2_ALMA_URL") or "").strip().rstrip("/")
        return "" if raw in ("", "0", "off", "false", "disabled") else raw
    eff_home = (home_dir or Path.home()).expanduser().resolve()
    if (eff_home / ".config" / "alma").is_dir():
        return DEFAULT_ALMA_URL
    return ""


def _default_alma_http(method: str, url: str, **kwargs: Any) -> Any:
    timeout = float(kwargs.pop("timeout", ALMA_PROBE_TIMEOUT_S))
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as cli:
        return cli.request(method, url, **kwargs)


def collect_protected_watchroom_threads(data_dir: Path | str | None = None) -> set[str]:
    protected = set(STATIC_PROTECTED_WATCHROOM_THREADS)
    if data_dir is None:
        return protected
    reg_file = Path(data_dir).expanduser().resolve() / "panel_v2" / "agent_arena" / "registry.json"
    if not reg_file.is_file():
        return protected
    with contextlib.suppress(OSError, ValueError):
        doc = json.loads(reg_file.read_text(encoding="utf-8-sig"))
        agents = doc.get("agents") if isinstance(doc, dict) else None
        items = agents.values() if isinstance(agents, dict) else (agents if isinstance(agents, list) else ())
        for item in items:
            if not isinstance(item, dict):
                continue
            for key in ("bound_session", "wake_contract"):
                sub = item.get(key)
                if isinstance(sub, dict):
                    for sk in ("session_id", "thread_id", "threadId"):
                        if sid := str(sub.get(sk) or "").strip():
                            protected.add(sid)
    return protected


def collect_existing_run_sessions(runs_dir: Path | None, *, exclude_run_id: str = "") -> set[str]:
    seen: set[str] = set()
    if runs_dir is None or not runs_dir.is_dir():
        return seen
    for child in runs_dir.iterdir():
        if not child.is_dir() or child.name == exclude_run_id:
            continue
        cf = child / ".claimed_session"
        if cf.is_file():
            with contextlib.suppress(OSError):
                if csid := cf.read_text(encoding="utf-8", errors="ignore").strip():
                    seen.add(csid)
        rf = child / "run.json"
        if not rf.is_file():
            continue
        with contextlib.suppress(OSError, ValueError):
            doc = json.loads(rf.read_text(encoding="utf-8-sig"))
            if isinstance(doc, dict) and (sid := str(doc.get("session_id") or "").strip()):
                seen.add(sid)
    return seen


def assert_fresh_isolated_session(
    session_id: str,
    *,
    runs_dir: Path | None = None,
    data_dir: Path | str | None = None,
    dm_thread_id: str = "",
    exclude_run_id: str = "",
    claim_run_dir: Path | None = None,
) -> str:
    from app.core._file_io import exclusive_lock  # noqa: PLC0415
    sid = str(session_id or "").strip()
    if not sid:
        raise AgentBridgeError("SESSION_ISOLATION_VIOLATION", "宿主未返回独立会话 ID，已拒绝执行防串味")
    if dm_thread_id and sid == str(dm_thread_id).strip():
        raise AgentBridgeError(
            "SESSION_ISOLATION_VIOLATION",
            f"检测到复用日常主聊天会话 ({sid})，违反强制新开独立会话红线",
        )
    if sid in collect_protected_watchroom_threads(data_dir):
        raise AgentBridgeError(
            "WATCHROOM_SESSION_FORBIDDEN",
            f"严禁触碰或污染 :8819 竞技场看盘房绑定会话 ({sid})",
        )
    eff_runs = runs_dir or (claim_run_dir.parent if claim_run_dir is not None else None)
    lock_ctx = exclusive_lock(eff_runs / ".session_claim.lock", timeout_s=5.0) if (eff_runs is not None and eff_runs.is_dir()) else contextlib.nullcontext()
    with lock_ctx:
        if sid in collect_existing_run_sessions(eff_runs, exclude_run_id=exclude_run_id):
            raise AgentBridgeError(
                "SESSION_REUSE_FORBIDDEN",
                f"检测到跨工单复用历史会话 ({sid})，每次触发必须新开独立会话",
            )
        if claim_run_dir is not None and claim_run_dir.is_dir():
            with contextlib.suppress(OSError):
                (claim_run_dir / ".claimed_session").write_text(sid, encoding="utf-8")
    return sid


_TERMINAL_RUN_STATES: frozenset[str] = frozenset({"CANCELLED", "COMMITTED", "DONE", "FAILED", "EXPIRED"})


def update_run_monotonic(
    run_dir: Path,
    run_mem: dict[str, Any],
    updates: Mapping[str, Any],
    *,
    on_terminal_abort: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """在 .commit.lock 互斥锁内原子读改写 run.json；已取消/终态工单拒绝复活并立即触发远端中止回收。"""
    from app.core._file_io import exclusive_lock  # noqa: PLC0415
    run_file = run_dir / "run.json"
    aborted_already = False
    with exclusive_lock(run_dir / ".commit.lock", timeout_s=5.0):
        disk_doc: dict[str, Any] = dict(run_mem)
        if run_file.is_file():
            with contextlib.suppress(OSError, ValueError):
                loaded = json.loads(run_file.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    disk_doc = loaded
        cur_st = str(disk_doc.get("status") or "").upper()
        next_st = str(updates.get("status") or cur_st).upper()
        if cur_st in _TERMINAL_RUN_STATES and next_st not in _TERMINAL_RUN_STATES:
            for k in ("session_id", "pid", "alma_bot_slug", "alma_base_url", "hana_base_url", "http_url"):
                if updates.get(k):
                    disk_doc[k] = updates[k]
            disk_doc["updated_at"] = now_iso()
            atomic_write_json(run_file, disk_doc)
            aborted_already = True
        elif cur_st in ("COMMITTED", "DONE", "CANCELLED") and next_st in ("FAILED", "EXPIRED"):
            pass
        else:
            disk_doc.update(updates)
            disk_doc["updated_at"] = now_iso()
            atomic_write_json(run_file, disk_doc)
        run_mem.clear()
        run_mem.update(disk_doc)
    if aborted_already and on_terminal_abort is not None:
        with contextlib.suppress(Exception):
            on_terminal_abort(run_mem)
    return run_mem


def probe_alma_host(
    entry: dict[str, Any],
    *,
    home_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
    http_get: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    alma_url = resolve_alma_url(home_dir=home_dir, env=env)
    if not alma_url:
        entry["reason"] = "未检测到 ~/.config/alma 或 PANEL_V2_ALMA_URL"
        return entry
    getter = http_get or (lambda url, *, headers, timeout: _default_alma_http("GET", url, headers=headers, timeout=timeout))
    try:
        resp = getter(f"{alma_url}/api/bots?all=1", headers={"Accept": "application/json"}, timeout=ALMA_PROBE_TIMEOUT_S)
        code = int(getattr(resp, "status_code", 0))
        if code != 200:
            entry["reason"] = f"Alma /api/bots 返回异常状态 {code}"
            return entry
        body = resp.json()
    except Exception as exc:  # noqa: BLE001
        entry["reason"] = f"无法直连本机 Alma 服务: {redact_text(str(exc), max_len=120)}"
        return entry

    raw_bots = body if isinstance(body, list) else (body.get("bots") if isinstance(body, dict) else [])
    experts: list[dict[str, str]] = []
    for item in raw_bots or ():
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip().lower()
        if not slug or slug == "alma" or bool(item.get("isDefault")):
            continue  # 铁律：总管家 @alma 绝不作为领域专家暴露
        if item.get("enabled") is False or bool(item.get("archived")):
            continue
        experts.append({
            "id": slug,
            "bot_id": str(item.get("id") or ""),
            "name": str(item.get("name") or slug).strip(),
            "dm_thread_id": str(item.get("dmThreadId") or "").strip(),
        })
    # 金融主专家 summer 置顶
    experts.sort(key=lambda b: (0 if b["id"] == "summer" else 1, b["id"]))
    if not experts:
        entry["reason"] = "Alma 在线，但未启用任何非默认领域专家 Bot"
        return entry
    entry.update({
        "status": "MOUNTED",
        "available": True,
        "likely_authed": True,
        "agents": experts,
        "base_url": alma_url,
    })
    return entry


def _archive_alma_thread(req_fn: Callable[..., Any], alma_url: str, thread_id: str, run_id: str) -> None:
    meta: dict[str, Any] = {}
    with contextlib.suppress(Exception):
        g_resp = req_fn("GET", f"{alma_url}/api/threads/{thread_id}", timeout=3.0)
        if int(getattr(g_resp, "status_code", 0)) == 200 and isinstance(g_doc := g_resp.json(), dict):
            if isinstance(existing_meta := g_doc.get("metadata"), dict):
                meta.update(existing_meta)
    meta.update({"gtdStatus": "archived", "bpIsolatedRunId": run_id, "bpHeadless": True})
    with contextlib.suppress(Exception):
        req_fn(
            "PUT",
            f"{alma_url}/api/threads/{thread_id}",
            headers={"Content-Type": "application/json"},
            json={"metadata": meta, "skipUpdatedAt": True},
            timeout=3.5,
        )


class AlmaBotAdapter:
    """Alma 领域专家 Bot 新开独立会话无头适配器。"""

    def dispatch(
        self,
        run: dict[str, Any],
        run_dir: Path,
        *,
        bot_slug: str,
        alma_url: str = "",
        dm_thread_id: str = "",
        runs_dir: Path | None = None,
        data_dir: Path | str | None = None,
        http_request: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        slug = str(bot_slug or "").strip().lower()
        if not slug or slug == "alma":
            raise AgentBridgeError("BUTLER_BOT_FORBIDDEN", "总管家 @alma 不可作为概念追踪执行专家，请选择领域专家 Bot（如夏天）")
        eff_url = (alma_url or resolve_alma_url() or DEFAULT_ALMA_URL).rstrip("/")
        assert_cwd_not_in_app(run_dir)
        req_fn = http_request or _default_alma_http
        short_prompt = (
            f"本次任务为 BattlePanel 独立新会话工单 `{run['run_id']}`（严禁引用日常闲聊或竞技场上下文）。\n"
            f"请直接读取工单 `{to_posix_path(run_dir / 'task.md')}` 并严格按其单源内置契约执行，"
            f"仅将最终产物写入 `{run['output_path']}`（UTF-8 无 BOM），完成后回复一句简短摘要。"
        )
        payload = {"title": f"[概念追踪] {run.get('task_type', 'concept')} · {run['run_id']}", "task": short_prompt}
        resp = req_fn(
            "POST",
            f"{eff_url}/api/bots/{slug}/ask",
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=12.0,
        )
        code = int(getattr(resp, "status_code", 0))
        if code not in (200, 201, 202):
            raise AgentBridgeError("ALMA_DISPATCH_FAILED", f"Alma /api/bots/{slug}/ask 返回异常状态 HTTP {code}")
        doc = resp.json() if hasattr(resp, "json") else {}
        run_obj = doc.get("run") if isinstance(doc, dict) and isinstance(doc.get("run"), dict) else {}
        tid = str(run_obj.get("threadId") or (doc.get("threadId") if isinstance(doc, dict) else "") or "").strip()
        assert_fresh_isolated_session(
            tid,
            runs_dir=runs_dir or run_dir.parent,
            data_dir=data_dir or run.get("data_dir"),
            dm_thread_id=dm_thread_id,
            exclude_run_id=str(run.get("run_id") or ""),
            claim_run_dir=run_dir,
        )
        _archive_alma_thread(req_fn, eff_url, tid, str(run["run_id"]))
        return update_run_monotonic(
            run_dir,
            run,
            {
                "status": "RUNNING",
                "call_mode": "alma",
                "session_id": tid,
                "fresh_session": True,
                "alma_bot_slug": slug,
                "alma_base_url": eff_url,
            },
            on_terminal_abort=lambda r: self.abort(r, http_request=req_fn),
        )

    def poll(self, run: dict[str, Any], *, http_request: Callable[..., Any] | None = None) -> dict[str, Any]:
        eff_url = str(run.get("alma_base_url") or DEFAULT_ALMA_URL).rstrip("/")
        tid = str(run.get("session_id") or "").strip()
        if not tid:
            return {"poll_ok": False, "is_streaming": True, "state": "missing_thread"}
        req_fn = http_request or _default_alma_http
        try:
            resp = req_fn("GET", f"{eff_url}/api/threads/{tid}/run-status?reply=1", timeout=ALMA_PROBE_TIMEOUT_S)
            if int(getattr(resp, "status_code", 0)) != 200:
                return {"poll_ok": False, "is_streaming": True, "state": f"http_{getattr(resp, 'status_code', 0)}"}
            doc = resp.json() if hasattr(resp, "json") else {}
        except Exception:  # noqa: BLE001
            return {"poll_ok": False, "is_streaming": True, "state": "network_error"}
        busy = bool(doc.get("busy")) if isinstance(doc, dict) else False
        state = str((doc.get("state") if isinstance(doc, dict) else "") or "").strip().lower()
        is_streaming = busy or state in ("running", "working", "queued", "pending", "streaming", "starting")
        err_msg = str((doc.get("error") if isinstance(doc, dict) else "") or "").strip()
        return {"poll_ok": True, "is_streaming": is_streaming, "busy": busy, "state": state or ("busy" if busy else "idle"), "error": err_msg}

    def abort(
        self,
        run: dict[str, Any],
        *,
        ws_sender: Callable[..., Any] | None = None,
        http_request: Callable[..., Any] | None = None,
    ) -> None:
        tid = str(run.get("session_id") or "").strip()
        eff_url = str(run.get("alma_base_url") or DEFAULT_ALMA_URL).rstrip("/")
        if not tid:
            return
        parsed = urlparse(eff_url)
        port = int(parsed.port or 23001)
        with contextlib.suppress(Exception):
            (ws_sender or send_local_ws_json)(port, "/ws/threads", {"type": "stop_generation", "data": {"threadId": tid}})
        _archive_alma_thread(http_request or _default_alma_http, eff_url, tid, str(run.get("run_id") or ""))

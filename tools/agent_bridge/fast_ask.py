# -*- coding: utf-8 -*-
"""tools/agent_bridge/fast_ask.py · 零工单沙箱、零工具绕圈、热会话预热的单轮 SSE 闪电直答流式引擎。"""
from __future__ import annotations

import asyncio, contextlib, json, os, socket, subprocess, threading, time
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping
from urllib.parse import quote

import httpx

from tools.agent_bridge._common import is_pid_alive, redact_text, resolve_runtime_port
from tools.agent_bridge.fast_ws import (
    FAST_ZERO_TOOL_RULE, WsReader, build_fast_inline_prompt,
    extract_last_assistant_text, norm_path_key, open_ws_handshake,
)
from tools.agent_bridge.hosts import load_host_preferences, read_hana_server_info, resolve_active_host
from tools.agent_bridge.registry import validate_loopback_http_url
from tools.agent_bridge.runner import _encode_ws_client_frame, _kill_proc_tree, prepare_windows_cmd_args

_HOST_CACHE_LOCK = threading.Lock()
_HOST_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_HOST_CACHE_TTL_S = 15.0
_WARM_LOCK = threading.Lock()
_WARM_SESSIONS: dict[tuple[str, str], tuple[float, dict[str, str]]] = {}
_WARM_INFLIGHT: set[tuple[str, str]] = set()
_WARM_TTL_S = 240.0


def clear_fast_host_cache() -> None:
    with _HOST_CACHE_LOCK:
        _HOST_CACHE.clear()
    with _WARM_LOCK:
        _WARM_SESSIONS.clear()


def _default_req(method: str, url: str, **kw: Any) -> Any:
    t_out = kw.pop("timeout", 8.0)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=t_out) as cli:
        return cli.request(method, url, **kw)


def resolve_fast_host(
    requested_host: str = "", *, config_path: Path | str | None = None,
    registry_path: Path | str | None = None, hana_home: Path | str | None = None,
) -> dict[str, Any]:
    prefs = load_host_preferences(config_path=config_path, registry_path=registry_path)
    req = str(requested_host or prefs.get("preferred_host") or "").strip().lower()
    info = read_hana_server_info(hana_home)
    if info and (info.get("pid") is None or is_pid_alive(info["pid"])) and (not req or req == "hana" or req.startswith("hana::")):
        aid = req.split("::", 1)[1] if req.startswith("hana::") else str(prefs.get("preferred_hana_agent") or "hanako")
        hid = f"hana::{aid}" if aid else "hana"
        return {"ok": True, "host": {"id": hid, "tier": 1, "call_mode": "hana", "label": f"HANA · {aid}" if aid else "HANA", "hana_agent_id": aid, "base_url": info["base_url"]}, "hana_info": info}
    ckey, now = f"{req}|{config_path}|{registry_path}", time.monotonic()
    with _HOST_CACHE_LOCK:
        if (cached := _HOST_CACHE.get(ckey)) and (now - cached[0]) < _HOST_CACHE_TTL_S:
            return cached[1]
    res = resolve_active_host(req, hana_home=hana_home, config_path=config_path, registry_path=registry_path)
    if res.get("ok"):
        with _HOST_CACHE_LOCK:
            _HOST_CACHE[ckey] = (now, res)
    return res


def _create_hana_detached_session(info: Mapping[str, Any], aid: str, req_fn: Callable[..., Any], *, replay_isolated: bool = False) -> dict[str, str] | None:
    headers = {"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"}
    s_body: dict[str, Any] = {"namespace": "home"}
    if replay_isolated:
        s_body["memoryEnabled"] = False
    if aid:
        s_body["agentId"] = aid
    resp = req_fn("POST", f"{info['base_url']}/api/sessions/new-detached", headers=headers, json=s_body, timeout=6.0)
    if int(getattr(resp, "status_code", 0)) not in (200, 201):
        return None
    sdoc = resp.json() if hasattr(resp, "json") else {}
    sid = str(sdoc.get("sessionId") or sdoc.get("id") or "").strip()
    return {"sid": sid, "spath": str(sdoc.get("path") or sdoc.get("sessionPath") or "").strip()} if sid else None


def _replenish_warm_hana_async(info: Mapping[str, Any], aid: str) -> None:
    wkey = (str(info["base_url"]), aid)
    with _WARM_LOCK:
        existing = _WARM_SESSIONS.get(wkey)
        if (existing and (time.monotonic() - existing[0]) < _WARM_TTL_S) or wkey in _WARM_INFLIGHT:
            return
        _WARM_INFLIGHT.add(wkey)

    def _bg() -> None:
        try:
            if sess := _create_hana_detached_session(info, aid, _default_req):
                with _WARM_LOCK:
                    _WARM_SESSIONS.setdefault(wkey, (time.monotonic(), sess))
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _WARM_LOCK:
                _WARM_INFLIGHT.discard(wkey)

    threading.Thread(target=_bg, name="bp-hana-prewarm", daemon=True).start()


def prewarm_fast_host_async(*, config_path: Path | str | None = None, registry_path: Path | str | None = None, hana_home: Path | str | None = None) -> None:
    with contextlib.suppress(Exception):
        h_res = resolve_fast_host("", config_path=config_path, registry_path=registry_path, hana_home=hana_home)
        if h_res.get("ok") and str((h_res.get("host") or {}).get("call_mode") or "") == "hana" and (info := h_res.get("hana_info")):
            _replenish_warm_hana_async(info, str(h_res["host"].get("hana_agent_id") or ""))


def _stream_hana_fast(
    prompt_text: str, host: Mapping[str, Any], info: Mapping[str, Any], *,
    timeout_s: float = 120.0, http_request: Callable[..., Any] | None = None,
    stop_ev: threading.Event | None = None, register_cancel: Callable[[Callable[[], None]], None] | None = None,
    ws_connect: Callable[[int, str], WsReader] | None = None, replay_isolated: bool = False,
) -> Iterator[dict[str, Any]]:
    started, first_ms = time.perf_counter(), None
    req_fn = http_request or _default_req
    headers = {"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"}
    aid = str(host.get("hana_agent_id") or "").strip()

    sess: dict[str, str] | None = None
    if http_request is None and not replay_isolated:
        wkey = (str(info["base_url"]), aid)
        with _WARM_LOCK:
            popped = _WARM_SESSIONS.pop(wkey, None)
        if popped and (time.monotonic() - popped[0]) < _WARM_TTL_S:
            sess = popped[1]
        _replenish_warm_hana_async(info, aid)
    if sess is None:
        sess = _create_hana_detached_session(info, aid, req_fn, replay_isolated=replay_isolated)
        if http_request is None and not replay_isolated and sess is not None:
            _replenish_warm_hana_async(info, aid)
    if not sess:
        yield {"type": "error", "detail": "HANA 创建轻量会话失败"}
        return
    sid, spath = sess["sid"], sess["spath"]

    ws_path = f"/ws?token={quote(str(info['token']))}"
    with contextlib.suppress(Exception):
        tr = req_fn("POST", f"{info['base_url']}/api/ws-ticket", headers=headers, json={}, timeout=2.5)
        if int(getattr(tr, "status_code", 0)) == 200 and (tk := str((tr.json() or {}).get("ticket") or "").strip()):
            ws_path = f"/ws?wsTicket={quote(tk)}"

    spath_key, stream_id, got_delta, completed = norm_path_key(spath), "", False, False
    aborted_once = threading.Event()

    def _abort_remote() -> None:
        if sid and not aborted_once.is_set():
            aborted_once.set()
            with contextlib.suppress(Exception):
                req_fn("POST", f"{info['base_url']}/api/sessions/{quote(sid)}/abort", headers={"Authorization": f"Bearer {info['token']}"}, timeout=1.5)

    sock_holder: list[socket.socket] = []
    try:
        if ws_connect is not None:
            reader = ws_connect(int(info["port"]), ws_path)
            sock = reader.sock
        else:
            sock = socket.create_connection(("127.0.0.1", int(info["port"])), timeout=5.0)
            sock_holder.append(sock)
            reader = open_ws_handshake(sock, int(info["port"]), ws_path)

        if register_cancel is not None:
            def _cancel_now() -> None:
                with contextlib.suppress(Exception):
                    sock.shutdown(socket.SHUT_RDWR)
                with contextlib.suppress(Exception):
                    sock.close()
                _abort_remote()
            register_cancel(_cancel_now)

        cmd = {"type": "prompt", "text": prompt_text, "sessionId": sid, "sessionPath": spath}
        sock.sendall(_encode_ws_client_frame(json.dumps(cmd, ensure_ascii=False).encode("utf-8"), opcode=0x1))
        yield {"type": "meta", "host_id": host["id"], "host_label": host["label"], "mode": "hana_ws", "session_id": sid}

        now0 = time.monotonic()
        hard_deadline = now0 + max(timeout_s * 3.0, timeout_s)
        deadline, saw_running, sent_thinking, tool_calls, post_tool_think = now0 + timeout_s, False, False, 0, 0
        while time.monotonic() < deadline and not (stop_ev and stop_ev.is_set()):
            sock.settimeout(max(0.2, min(1.5, deadline - time.monotonic())))
            try:
                fr = reader.recv_frame()
            except socket.timeout:
                continue
            if fr is None or fr[0] == 0x8:
                break
            if fr[0] != 0x1:
                continue
            try:
                msg = json.loads(fr[1].decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            m_sid, m_path, m_stm = str(msg.get("sessionId") or ""), norm_path_key(msg.get("sessionPath")), str(msg.get("streamId") or "")
            if not ((m_sid and m_sid == sid) or (spath_key and m_path == spath_key) or (stream_id and m_stm == stream_id)):
                continue
            if m_stm:
                stream_id = m_stm
            mtype = str(msg.get("type") or "")
            deadline = min(hard_deadline, time.monotonic() + timeout_s)
            if mtype in ("tool_start", "tool_use", "tool_call"):
                tool_calls += 1
                saw_running = True
                tnm = str(msg.get("name") or msg.get("toolName") or "").strip()[:28]
                yield {"type": "status", "tool_calls": tool_calls, "text": f"🔧 {host['label']} 正在调用工具核查数据（第 {tool_calls} 步{f' · {tnm}' if tnm else ''}）…"}
            elif mtype in ("thinking_start", "thinking_delta") and not got_delta:
                saw_running = True
                if not sent_thinking:
                    sent_thinking = True
                    yield {"type": "status", "text": f"🧠 {host['label']} 正在思考分析…"}
                elif tool_calls > post_tool_think:
                    post_tool_think = tool_calls
                    yield {"type": "status", "tool_calls": tool_calls, "text": f"🧠 {host['label']} 已完成 {tool_calls} 步工具查验，正在整理结论…"}
            elif mtype == "text_delta" and isinstance(delta := msg.get("delta"), str) and delta:
                got_delta = saw_running = True
                if first_ms is None:
                    first_ms = int(round((time.perf_counter() - started) * 1000))
                yield {"type": "delta", "text": delta, "first_token_ms": first_ms}
            elif mtype == "status":
                if msg.get("isStreaming") is True:
                    saw_running = True
                elif msg.get("isStreaming") is False and (saw_running or got_delta):
                    completed = True
                    break
            elif mtype == "turn_end":
                completed = True
                break
            elif mtype == "error":
                completed = True
                yield {"type": "error", "detail": redact_text(str(msg.get("message") or msg.get("error") or "HANA 执行异常"), max_len=240)}
                return
        with contextlib.suppress(Exception):
            sock.sendall(_encode_ws_client_frame(b"", opcode=0x8))

        if stop_ev and stop_ev.is_set():
            return
        if not completed:
            _abort_remote()
            yield {"type": "error", "detail": f"等待 {host['label']} 流式响应超时（>{int(timeout_s)}s）" if time.monotonic() >= deadline else f"{host['label']} 流式连接在完成前意外中断"}
            return
        if not got_delta:
            mr = req_fn("GET", f"{info['base_url']}/api/sessions/messages?sessionId={quote(sid)}", headers={"Authorization": f"Bearer {info['token']}"}, timeout=6.0)
            if int(getattr(mr, "status_code", 0)) == 200 and (fb_txt := extract_last_assistant_text(mr.json())):
                got_delta = True
                first_ms = first_ms or int(round((time.perf_counter() - started) * 1000))
                yield {"type": "delta", "text": fb_txt, "first_token_ms": first_ms}
        if not got_delta:
            yield {"type": "error", "detail": f"{host['label']} 未返回有效文本结论"}
            return
        total_ms = int(round((time.perf_counter() - started) * 1000))
        yield {"type": "done", "host_id": host["id"], "host_label": host["label"], "first_token_ms": first_ms or total_ms, "elapsed_ms": total_ms, "tool_calls": tool_calls, "session_id": sid}
    except GeneratorExit:
        raise
    except Exception as exc:  # noqa: BLE001
        if not (stop_ev and stop_ev.is_set()):
            yield {"type": "error", "detail": f"HANA 流式通道异常: {redact_text(str(exc), max_len=200)}"}
    finally:
        for s in sock_holder:
            with contextlib.suppress(Exception):
                s.close()
        if not completed:
            _abort_remote()


def _stream_cli_fast(
    prompt_text: str, host: Mapping[str, Any], *, timeout_s: float = 60.0,
    stop_ev: threading.Event | None = None, register_cancel: Callable[[Callable[[], None]], None] | None = None,
) -> Iterator[dict[str, Any]]:
    started, first_ms = time.perf_counter(), None
    exe, hid = str(host.get("executable") or ""), str(host.get("id") or "")
    trans = host.get("transport") if isinstance(host.get("transport"), Mapping) else {}
    c_args = list(trans.get("cli_args") or ()) or (["-p", "--output-format", "text"] if hid == "claude_code" else (["exec", "-"] if hid == "codex" else ["-p", ""]))
    raw_cmd = ["cmd.exe", "/d", "/s", "/c", exe, *c_args] if (os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))) else [exe, *c_args]
    cmd, env = prepare_windows_cmd_args(raw_cmd), {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    proc: subprocess.Popen[str] | None = None
    completed, timed_out, err_chunks, watchdog = False, threading.Event(), [], None
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env, shell=False)  # noqa: S603
        if register_cancel is not None:
            register_cancel(lambda p=proc: _kill_proc_tree(p))
        threading.Thread(target=lambda: proc and proc.stderr and err_chunks.append(proc.stderr.read(4096)), name="bp-cli-err", daemon=True).start()
        watchdog = threading.Timer(timeout_s, lambda: (timed_out.set(), _kill_proc_tree(proc)))
        watchdog.daemon = True
        watchdog.start()
        if proc.stdin:
            proc.stdin.write(prompt_text + "\n")
            proc.stdin.close()
        yield {"type": "meta", "host_id": hid, "host_label": host.get("label") or hid, "mode": "cli_stream"}
        got_any = False
        if proc.stdout:
            for line in iter(proc.stdout.readline, ""):
                if (stop_ev and stop_ev.is_set()) or timed_out.is_set():
                    break
                got_any = True
                first_ms = first_ms or int(round((time.perf_counter() - started) * 1000))
                yield {"type": "delta", "text": line, "first_token_ms": first_ms}
        if stop_ev and stop_ev.is_set():
            return
        if timed_out.is_set():
            yield {"type": "error", "detail": f"CLI 响应超时（>{int(timeout_s)}s）"}
            return
        rc = proc.wait(timeout=5.0)
        if rc != 0 or not got_any:
            yield {"type": "error", "detail": redact_text(("".join(err_chunks)).strip() or (f"CLI 退出码 {rc}" if rc != 0 else "CLI 未输出任何文本内容"), max_len=240)}
            return
        completed = True
        tot = int(round((time.perf_counter() - started) * 1000))
        yield {"type": "done", "host_id": hid, "host_label": host.get("label") or hid, "first_token_ms": first_ms or tot, "elapsed_ms": tot}
    except GeneratorExit:
        raise
    except Exception as exc:  # noqa: BLE001
        if not (stop_ev and stop_ev.is_set()):
            yield {"type": "error", "detail": f"CLI 快车道异常: {redact_text(str(exc), max_len=200)}"}
    finally:
        if watchdog is not None:
            watchdog.cancel()
        if not completed and proc is not None and proc.poll() is None:
            _kill_proc_tree(proc)


def stream_fast_ask(
    messages: list[dict[str, str]], *, requested_host: str = "", panel_port: int = 8810,
    config_path: Path | str | None = None, registry_path: Path | str | None = None, hana_home: Path | str | None = None,
    timeout_s: float = 120.0, http_request: Callable[..., Any] | None = None,
    stop_ev: threading.Event | None = None, register_cancel: Callable[[Callable[[], None]], None] | None = None,
    ws_connect: Callable[[int, str], WsReader] | None = None, replay_isolated: bool = False,
) -> Iterator[dict[str, Any]]:
    h_res = resolve_fast_host(requested_host, config_path=config_path, registry_path=registry_path, hana_home=hana_home)
    if not h_res.get("ok"):
        yield {"type": "error", "error_code": h_res.get("error_code") or "HOST_UNAVAILABLE", "detail": str(h_res.get("error") or "未找到可用 AI 宿主")}
        return
    host, mode, prompt_text = h_res["host"], str(h_res["host"].get("call_mode") or ""), build_fast_inline_prompt(messages)
    if mode == "hana" or str(host.get("id") or "").startswith("hana"):
        if not (info := h_res.get("hana_info") or read_hana_server_info(hana_home)):
            yield {"type": "error", "error_code": "HOST_UNAVAILABLE", "detail": "未检测到运行中的本机 HANA 服务"}
            return
        yield from _stream_hana_fast(prompt_text, host, info, timeout_s=timeout_s, http_request=http_request, stop_ev=stop_ev, register_cancel=register_cancel, ws_connect=ws_connect, replay_isolated=replay_isolated)
        return
    if mode == "cli" and host.get("executable"):
        yield from _stream_cli_fast(prompt_text, host, timeout_s=max(timeout_s, 120.0), stop_ev=stop_ev, register_cancel=register_cancel)
        return
    if mode == "http":
        started, trans = time.perf_counter(), (host.get("transport") if isinstance(host.get("transport"), Mapping) else {})
        try:
            safe_url = validate_loopback_http_url(str(trans.get("http_url") or ""), panel_port=int(panel_port or resolve_runtime_port(default=8810)))
            resp = (http_request or _default_req)("POST", safe_url, headers={"Content-Type": "application/json"}, json={"mode": "fast_ask", "prompt": prompt_text, "messages": messages}, timeout=timeout_s)
            doc = resp.json() if hasattr(resp, "json") else {}
            txt = str(doc.get("text") or doc.get("content") or doc.get("reply") or "").strip() if isinstance(doc, dict) else ""
            if int(getattr(resp, "status_code", 0)) not in (200, 201) or not txt:
                yield {"type": "error", "detail": f"本机 HTTP 宿主未返回直接文本 (HTTP {getattr(resp, 'status_code', 0)})，请改点「工单深挖」"}
                return
            tot = int(round((time.perf_counter() - started) * 1000))
            yield {"type": "meta", "host_id": host["id"], "host_label": host.get("label") or host["id"], "mode": "http_fast"}
            yield {"type": "delta", "text": txt, "first_token_ms": tot}
            yield {"type": "done", "host_id": host["id"], "host_label": host.get("label") or host["id"], "first_token_ms": tot, "elapsed_ms": tot}
        except Exception as exc:  # noqa: BLE001
            yield {"type": "error", "detail": f"HTTP 宿主快车道调用失败: {redact_text(str(exc), max_len=200)}"}
        return
    yield {"type": "error", "error_code": "TIER_MANUAL_ONLY", "detail": f"当前宿主（{host.get('label') or host.get('id')}）为半自动/剪贴板模式，请直接查看上方 7 张信号卡或一键复制提示词"}


async def iter_fast_sse_lines(
    messages: list[dict[str, str]], meta: Mapping[str, Any], *, requested_host: str = "",
    panel_port: int = 8810, config_path: Path | str | None = None, registry_path: Path | str | None = None,
) -> Any:
    loop, aq, stop_ev, cancel_lock, cancel_fns = asyncio.get_running_loop(), asyncio.Queue(), threading.Event(), threading.Lock(), []

    def _reg_cancel(fn: Callable[[], None]) -> None:
        with cancel_lock:
            if stop_ev.is_set():
                with contextlib.suppress(Exception):
                    fn()
            else:
                cancel_fns.append(fn)

    def _push(item: dict[str, Any] | None) -> None:
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(aq.put_nowait, item)

    def _worker() -> None:
        gen = stream_fast_ask(messages, requested_host=requested_host, panel_port=panel_port, config_path=config_path, registry_path=registry_path, stop_ev=stop_ev, register_cancel=_reg_cancel, replay_isolated=bool(meta.get("in_replay")))
        try:
            for ev in gen:
                if stop_ev.is_set():
                    break
                _push(ev)
        finally:
            with contextlib.suppress(Exception):
                gen.close()
            _push(None)

    threading.Thread(target=_worker, name="bp-fast-ask", daemon=True).start()
    yield f"data: {json.dumps({'type': 'cards', 'target_label': meta.get('target_label', ''), 'cards': meta.get('cards') or [], 'entities': meta.get('entities') or []}, ensure_ascii=False)}\n\n"
    try:
        while (item := await aq.get()) is not None:
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
    finally:
        stop_ev.set()
        with cancel_lock:
            fns, cancel_fns[:] = list(cancel_fns), []
        for fn in fns:
            with contextlib.suppress(Exception):
                fn()

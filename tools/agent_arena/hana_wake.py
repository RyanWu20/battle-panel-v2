# -*- coding: utf-8 -*-
"""tools/agent_arena/hana_wake.py · 向后兼容门面（委托 wake_probes 与 wake_dispatcher，100% 保留顶层 monkeypatch 入口）。"""
from __future__ import annotations

import base64
import contextlib
import json
import os
from pathlib import Path
import socket
import struct
from typing import Any

import httpx

from tools.agent_arena.prompt_router import build_companion_wake_prompt
from tools.agent_arena.storage import ArenaStorage
from tools.agent_arena.wake_contract import contract_to_bound_session
from tools.agent_arena.wake_dispatcher import deliver_universal_wake, drain_companion_queue_universal
from tools.agent_arena.wake_probes import (
    discover_calling_session_contract,
    probe_all_seats_streaming,
    read_hana_server_info as _probe_read_hana_server_info,
    resolve_hana_home as _probe_resolve_hana_home,
)

__all__ = [
    "auto_bind_calling_session", "build_companion_wake_prompt", "deliver_bound_session_wake",
    "drain_companion_queue", "probe_bound_sessions_streaming", "read_hana_server_info", "resolve_hana_home",
]


def resolve_hana_home() -> Path:
    return _probe_resolve_hana_home()


def read_hana_server_info(hana_home: Path | None = None) -> dict[str, Any] | None:
    return _probe_read_hana_server_info(hana_home if hana_home is not None else resolve_hana_home())


def _local_http_request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    timeout = kwargs.pop("timeout", 8.0)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as cli:
        return cli.request(method, url, **kwargs)


def _local_http_get(url: str, **kwargs: Any) -> httpx.Response:
    return _local_http_request("GET", url, **kwargs)


def _encode_ws_client_frame(payload_bytes: bytes, opcode: int = 0x1) -> bytes:
    mask_key, n = os.urandom(4), len(payload_bytes)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if n < 126: header.append(0x80 | n)
    elif n < 65536: header.append(0x80 | 126); header.extend(struct.pack("!H", n))
    else: header.append(0x80 | 127); header.extend(struct.pack("!Q", n))
    header.extend(mask_key)
    return bytes(header) + bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload_bytes))


def _ws_send_local_prompt(port: int, path_with_query: str, message_obj: dict[str, Any], *, timeout_s: float = 4.0) -> None:
    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    raw_req = "\r\n".join([
        f"GET {path_with_query} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Upgrade: websocket", "Connection: Upgrade",
        f"Sec-WebSocket-Key: {ws_key}", "Sec-WebSocket-Version: 13", "\r\n",
    ]).encode("ascii")
    payload = json.dumps(message_obj, ensure_ascii=False).encode("utf-8")
    with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout_s) as sock:
        sock.settimeout(timeout_s)
        sock.sendall(raw_req)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk: raise RuntimeError("HANA WebSocket 握手被提前关闭")
            buf += chunk
            if len(buf) > 32768: raise RuntimeError("HANA WebSocket 握手响应头超限")
        status_line = buf.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if " 101 " not in status_line:
            raise RuntimeError(f"HANA WebSocket 握手失败: {status_line}")
        sock.sendall(_encode_ws_client_frame(payload, opcode=0x1))
        sock.settimeout(0.6)
        with contextlib.suppress(socket.timeout): _ = sock.recv(4096)
        with contextlib.suppress(OSError): sock.sendall(_encode_ws_client_frame(b"", opcode=0x8))


def auto_bind_calling_session(
    agent_id: str, seat_name: str = "", *, bind_tag: str = "", caller_cwd: str = "",
    exclude_session_ids: set[str] | None = None, hana_home: Path | None = None,
    claude_home: Path | None = None, codex_home: Path | None = None,
    http_get: Any = None, http_request: Any = None, explicit_session_id: str = "",
    caller_env: dict[str, str] | None = None, seat: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    contract = discover_calling_session_contract(
        agent_id, seat_name, seat=seat, bind_tag=bind_tag, caller_cwd=caller_cwd,
        explicit_session_id=explicit_session_id, caller_env=caller_env, exclude_session_ids=exclude_session_ids,
        hana_home=hana_home, claude_home=claude_home, codex_home=codex_home,
        http_get=http_get, http_request=http_request, server_info_fn=read_hana_server_info,
    )
    if contract is None: return None
    bs = contract_to_bound_session(contract)
    if isinstance(bs, dict): bs["_wake_contract"] = contract
    return bs


def deliver_bound_session_wake(
    seat: dict[str, Any], wake_prompt: str, *, storage: ArenaStorage | None = None,
    hana_home: Path | None = None, http_request: Any = None, ws_sender: Any = None,
) -> dict[str, Any]:
    return deliver_universal_wake(
        seat, wake_prompt, storage=storage, hana_home=hana_home,
        http_request=http_request, ws_sender=ws_sender or _ws_send_local_prompt, server_info_fn=read_hana_server_info,
    )


def probe_bound_sessions_streaming(
    seats: list[dict[str, Any]], *, hana_home: Path | None = None, http_get: Any = None, http_request: Any = None,
) -> dict[str, dict[str, Any]]:
    return probe_all_seats_streaming(
        seats, hana_home=hana_home, http_get=http_get, http_request=http_request, server_info_fn=read_hana_server_info,
    )


def drain_companion_queue(
    storage: ArenaStorage, panel: Any = None, *, hana_home: Path | None = None, http_request: Any = None,
    ws_sender: Any = None, bound_deliver_fn: Any = None, now_dt: Any = None,
) -> dict[str, Any]:
    eff_fn = bound_deliver_fn or (lambda s, p: deliver_bound_session_wake(
        s, p, storage=storage, hana_home=hana_home, http_request=http_request, ws_sender=ws_sender,
    ))
    return drain_companion_queue_universal(
        storage, panel, hana_home=hana_home, http_request=http_request,
        ws_sender=ws_sender, bound_deliver_fn=eff_fn, server_info_fn=read_hana_server_info, now_dt=now_dt,
    )

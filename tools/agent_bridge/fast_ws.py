# -*- coding: utf-8 -*-
"""tools/agent_bridge/fast_ws.py · 零第三方依赖 RFC-6455 客户端帧读取器与单轮内联提示词提取辅助。"""
from __future__ import annotations

import base64, contextlib, hashlib, os, socket, struct
from typing import Any

from tools.agent_bridge.runner import _encode_ws_client_frame

FAST_ZERO_TOOL_RULE = (
    "【闪电直答执行纪律】下方所有价格、涨跌幅、均线骨架、共振锚点、筹码峰、目标位、赔率与排雷数字均已由本地 Python 确定性引擎精确算好。"
    "严禁调用任何文件读取、Bash/Python 脚本、数据库查询或搜索工具，严禁口算改写任何卡片数字，请立即在 1 轮内直接输出正文！"
)
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_WS_HEADER_BYTES, MAX_WS_FRAME_BYTES = 32768, 4 * 1024 * 1024


def norm_path_key(p: Any) -> str:
    return str(p or "").strip().replace("\\", "/").rstrip("/").lower()


def _extract_msg_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for it in content:
        if isinstance(it, str):
            parts.append(it)
        elif isinstance(it, dict):
            if it.get("type") == "text" and isinstance(it.get("text"), str):
                parts.append(it["text"])
            elif not it.get("type") and isinstance(it.get("content"), str):
                parts.append(it["content"])
    return "\n".join(parts).strip()


def extract_last_assistant_text(payload: Any) -> str:
    msgs = payload.get("messages") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
    if not isinstance(msgs, list):
        msgs = []
    last_u = next((i for i in range(len(msgs) - 1, -1, -1) if isinstance(msgs[i], dict) and msgs[i].get("role") == "user"), -1)
    out = [t for m in msgs[last_u + 1:] if isinstance(m, dict) and m.get("role") == "assistant" and (t := _extract_msg_text(m.get("content") if m.get("content") is not None else m.get("text")))]
    if not out and isinstance(payload, dict) and isinstance(blks := payload.get("blocks"), list):
        for b in reversed(blks):
            if not isinstance(b, dict):
                continue
            if b.get("role") == "user" or b.get("type") == "user_message":
                break
            if b.get("type") in ("text", "assistant_text") and isinstance(b.get("text"), str) and b["text"].strip():
                out.insert(0, b["text"].strip())
    return "\n\n".join(out).strip()


def build_fast_inline_prompt(messages: list[dict[str, str]]) -> str:
    sys_parts, turns = [], []
    for m in messages or ():
        role, txt = str(m.get("role") or ""), str(m.get("content") or "").strip()
        if not txt:
            continue
        if role == "system":
            sys_parts.append(txt)
        elif role == "assistant":
            turns.append(f"【上一轮助手回复】\n{txt}")
        else:
            turns.append(txt)
    head = "\n\n".join([*sys_parts, FAST_ZERO_TOOL_RULE]).strip()
    body = "\n\n".join(turns).strip()
    return f"{head}\n\n---\n\n{body}".strip() if head else body


def open_ws_handshake(sock: socket.socket, port: int, ws_path: str) -> WsReader:
    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    exp_accept = base64.b64encode(hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
    raw_hs = "\r\n".join([
        f"GET {ws_path} HTTP/1.1", f"Host: 127.0.0.1:{port}",
        "Upgrade: websocket", "Connection: Upgrade",
        f"Sec-WebSocket-Key: {ws_key}", "Sec-WebSocket-Version: 13", "\r\n",
    ]).encode("ascii")
    sock.settimeout(5.0)
    sock.sendall(raw_hs)
    hbuf = bytearray()
    while b"\r\n\r\n" not in hbuf:
        ck = sock.recv(4096)
        if not ck:
            raise RuntimeError("HANA WebSocket 握手提前断开")
        hbuf.extend(ck)
        if len(hbuf) > MAX_WS_HEADER_BYTES:
            raise RuntimeError("HANA WebSocket 响应头超过 32KB 上限")
    head_end = hbuf.index(b"\r\n\r\n") + 4
    head_lines = bytes(hbuf[:head_end]).decode("latin1", errors="replace").split("\r\n")
    if " 101 " not in head_lines[0]:
        raise RuntimeError(f"HANA WebSocket 握手失败: {head_lines[0]}")
    hdr_map = {k.strip().lower(): v.strip() for ln in head_lines[1:] if ":" in ln for k, v in [ln.split(":", 1)]}
    if (acc := hdr_map.get("sec-websocket-accept")) and acc != exp_accept:
        raise RuntimeError("HANA WebSocket Sec-WebSocket-Accept 校验不匹配")
    return WsReader(sock, bytes(hbuf[head_end:]))


class WsReader:
    """持久保存接收缓冲与跨超时分片重组状态的轻量 RFC-6455 客户端帧读取器。"""

    def __init__(self, sock: socket.socket, initial: bytes = b"") -> None:
        self.sock = sock
        self.buf = bytearray(initial)
        self.frag_op: int | None = None
        self.frag_bytes = bytearray()

    def _ensure(self, n: int) -> bool:
        while len(self.buf) < n:
            chunk = self.sock.recv(4096)
            if not chunk:
                return False
            self.buf.extend(chunk)
        return True

    def recv_frame(self) -> tuple[int, bytes] | None:
        while True:
            if not self._ensure(2):
                return None
            b0, b1 = self.buf[0], self.buf[1]
            fin, opcode, masked, plen = bool(b0 & 0x80), (b0 & 0x0F), bool(b1 & 0x80), (b1 & 0x7F)
            idx = 2
            if plen == 126:
                if not self._ensure(4):
                    return None
                plen, idx = struct.unpack("!H", bytes(self.buf[2:4]))[0], 4
            elif plen == 127:
                if not self._ensure(10):
                    return None
                raw64 = struct.unpack("!Q", bytes(self.buf[2:10]))[0]
                if raw64 & (1 << 63) or raw64 > MAX_WS_FRAME_BYTES:
                    raise RuntimeError(f"WebSocket 帧长度越界: {raw64}")
                plen, idx = raw64, 10
            if plen > MAX_WS_FRAME_BYTES:
                raise RuntimeError(f"WebSocket 帧超过 {MAX_WS_FRAME_BYTES} 字节上限")
            mask_key = b""
            if masked:
                if not self._ensure(idx + 4):
                    return None
                mask_key, idx = bytes(self.buf[idx:idx + 4]), idx + 4
            if not self._ensure(idx + plen):
                return None
            payload = bytes(self.buf[idx:idx + plen])
            del self.buf[:idx + plen]
            if masked:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
            if opcode == 0x9:
                with contextlib.suppress(OSError):
                    self.sock.sendall(_encode_ws_client_frame(payload, opcode=0xA))
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                return 0x8, payload
            if not fin:
                if opcode != 0x0:
                    self.frag_op = opcode
                    self.frag_bytes.clear()
                if len(self.frag_bytes) + len(payload) > MAX_WS_FRAME_BYTES:
                    raise RuntimeError("WebSocket 分片帧总长度越界")
                self.frag_bytes.extend(payload)
                continue
            if opcode == 0x0 and self.frag_op is not None:
                if len(self.frag_bytes) + len(payload) > MAX_WS_FRAME_BYTES:
                    raise RuntimeError("WebSocket 分片帧总长度越界")
                self.frag_bytes.extend(payload)
                op_out, data_out = self.frag_op, bytes(self.frag_bytes)
                self.frag_op = None
                self.frag_bytes.clear()
                return op_out, data_out
            return opcode, payload

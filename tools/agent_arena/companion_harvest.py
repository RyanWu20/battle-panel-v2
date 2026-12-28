# -*- coding: utf-8 -*-
"""tools/agent_arena/companion_harvest.py · 三源通用回程采摘引擎（HTTP probe reply.text / 会话 JSONL CASK 锚点 / 主动 ACK 交卷）。"""
from __future__ import annotations

import contextlib
import datetime as _dt
import json
import os
from pathlib import Path
import re
from typing import Any

from tools.agent_arena.storage import (
    ArenaStorage,
    TZ_SH,
    atomic_write_json,
    exclusive_lock,
    now_sh,
    read_json_safe,
    redact_tokens,
)
from tools.agent_arena.wake_contract import bound_session_to_contract
from tools.agent_arena.wake_probes import query_contract_probe

CASK_ANCHOR_PREFIX = "<!-- CASK:"
_INTERNAL_TAG_RE = re.compile(
    r"<(?:pulse|think|thinking|reasoning|analysis)\b[^>]*>[\s\S]*?</(?:pulse|think|thinking|reasoning|analysis)>",
    re.IGNORECASE,
)
_UNCLOSED_INTERNAL_RE = re.compile(
    r"<(?:pulse|think|thinking|reasoning|analysis)\b[^>]*>[\s\S]*$",
    re.IGNORECASE,
)
_CASK_COMMENT_RE = re.compile(r"<!--\s*CASK:[A-Za-z0-9_:-]+\s*-->")
MAX_REPLY_CHARS = 1600
DEFAULT_ASK_TIMEOUT_S = 95.0
HARD_STREAMING_TIMEOUT_S = 240.0
LATE_REPLY_GRACE_S = 360.0


def _parse_sh_dt(ts_str: Any) -> _dt.datetime | None:
    raw = str(ts_str or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        with contextlib.suppress(ValueError):
            return _dt.datetime.strptime(raw[:19], fmt).replace(tzinfo=TZ_SH)
    return None


def _read_jsonl_tail_rows(path: Path, max_bytes: int = 196608) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                raw_bytes = f.read()
                nl = raw_bytes.find(b"\n")
                if nl >= 0:
                    raw_bytes = raw_bytes[nl + 1 :]
            else:
                raw_bytes = f.read()
        text = raw_bytes.decode("utf-8", errors="replace")
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if s and s.startswith("{"):
            with contextlib.suppress(ValueError):
                if isinstance(obj := json.loads(s), dict):
                    rows.append(obj)
    return rows


def clean_assistant_reply_text(raw: str, *, max_chars: int = MAX_REPLY_CHARS) -> str:
    txt = str(raw or "").replace("\r\n", "\n")
    txt = _INTERNAL_TAG_RE.sub("", txt)
    txt = _UNCLOSED_INTERNAL_RE.sub("", txt)
    txt = _CASK_COMMENT_RE.sub("", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
    txt = str(redact_tokens(txt))
    if len(txt) > max_chars:
        txt = txt[: max_chars - 1].rstrip(" ，,;；:：\n") + "…"
    return txt


def _normalize_session_record(obj: dict[str, Any]) -> dict[str, Any] | None:
    rec_type = str(obj.get("type") or "").strip().lower()
    if rec_type in ("compaction", "summary", "custom", "system", "event_msg", "session_meta", "turn_context"):
        return None
    if rec_type == "response_item" and isinstance(obj.get("payload"), dict):
        pl = obj["payload"]
        ptype = str(pl.get("type") or "").strip().lower()
        if ptype in ("function_call", "custom_tool_call", "local_shell_call"):
            return {"role": "assistant", "text": "", "has_tool_call": True, "stop_reason": "tool_use", "timestamp": str(obj.get("timestamp") or "")}
        if ptype in ("function_call_output", "custom_tool_call_output", "local_shell_call_output"):
            return {"role": "tool", "text": "", "has_tool_call": False, "stop_reason": "", "timestamp": str(obj.get("timestamp") or "")}
        if ptype in ("reasoning",):
            return None
        msg = pl
    else:
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj

    role = str(msg.get("role") or rec_type or "").strip().lower()
    if role not in ("user", "assistant", "toolresult", "tool"):
        return None
    content = msg.get("content")
    texts: list[str] = []
    has_tool_call = False
    has_tool_result = role in ("toolresult", "tool")
    if isinstance(content, str):
        texts.append(content)
    elif isinstance(content, list):
        for blk in content:
            if isinstance(blk, str):
                texts.append(blk)
            elif isinstance(blk, dict):
                btype = str(blk.get("type") or "").strip().lower()
                if btype in ("text", "input_text", "output_text"):
                    texts.append(str(blk.get("text") or ""))
                elif btype in ("toolcall", "tool_use", "function_call"):
                    has_tool_call = True
                elif btype in ("toolresult", "tool_result"):
                    has_tool_result = True
    stop_reason = str(msg.get("stopReason") or msg.get("stop_reason") or obj.get("stop_reason") or "").strip().lower()
    if stop_reason in ("tooluse", "tool_use", "function_call"):
        has_tool_call = True
    return {
        "role": "tool" if has_tool_result and role == "user" else role,
        "text": "\n".join(t for t in texts if t),
        "has_tool_call": has_tool_call,
        "stop_reason": stop_reason,
        "timestamp": str(obj.get("timestamp") or msg.get("timestamp") or ""),
    }


def extract_reply_from_session_jsonl(session_path: str | Path, req_id: str) -> dict[str, Any] | None:
    rid = str(req_id or "").strip()
    if not rid or not session_path:
        return None
    p = Path(str(session_path))
    if not p.is_file():
        return None
    needle = f"<!-- CASK:{rid} -->"
    try:
        fsize = p.stat().st_size
    except OSError:
        return None

    parsed: list[dict[str, Any]] = []
    anchor_idx = -1
    for win_bytes in (262144, 1572864):
        rows = _read_jsonl_tail_rows(p, max_bytes=win_bytes)
        parsed = [norm for r in rows if (norm := _normalize_session_record(r)) is not None]
        anchor_idx = next((i for i in range(len(parsed) - 1, -1, -1) if parsed[i]["role"] == "user" and needle in parsed[i]["text"]), -1)
        if anchor_idx >= 0 or fsize <= win_bytes:
            break
    if anchor_idx < 0:
        return None
    turn_records: list[dict[str, Any]] = []
    for rec in parsed[anchor_idx + 1 :]:
        if rec["role"] == "user":
            break
        turn_records.append(rec)
    if not turn_records:
        return {"state": "IN_PROGRESS"}
    last_rec = turn_records[-1]
    if last_rec["role"] == "tool" or last_rec["has_tool_call"] or last_rec["role"] != "assistant":
        return {"state": "IN_PROGRESS"}
    if last_rec["stop_reason"] in ("error", "aborted", "cancelled"):
        err_txt = clean_assistant_reply_text(last_rec["text"])
        return {"state": "FAILED", "reply_text": err_txt or "本轮对话思考被中止，请稍后重试。"}
    cleaned = clean_assistant_reply_text(last_rec["text"])
    return {"state": "ANSWERED", "reply_text": cleaned, "raw_ts": last_rec["timestamp"]} if cleaned else {"state": "IN_PROGRESS"}


def _extract_reply_from_http_probe(
    seat: dict[str, Any],
    doc: dict[str, Any],
    ag_stream: dict[str, Any],
    *,
    http_request: Any = None,
) -> dict[str, Any] | None:
    pre_id = str(doc.get("pre_reply_id") or "").strip()
    if ag_stream.get("reply_id") and ag_stream.get("is_done") and not ag_stream.get("is_streaming"):
        rep_id = str(ag_stream.get("reply_id") or "").strip()
        if rep_id and rep_id != pre_id:
            cleaned = clean_assistant_reply_text(str(ag_stream.get("reply_text") or ""))
            if cleaned:
                return {"state": "ANSWERED", "reply_text": cleaned, "reply_id": rep_id}
    wc = bound_session_to_contract(seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else None, seat=seat)
    if not isinstance(wc.get("probe"), dict) or not wc["probe"].get("url_template"):
        return None
    if os.environ.get("PYTEST_CURRENT_TEST") and http_request is None and str(wc.get("port") or "") == "23001":
        return None
    pr = query_contract_probe(wc, http_request=http_request)
    if not pr.get("supported") or pr.get("busy") or not pr.get("is_done"):
        return None
    rep_id = str(pr.get("reply_id") or "").strip()
    if not rep_id or rep_id == pre_id:
        return None
    cleaned = clean_assistant_reply_text(str(pr.get("reply_text") or ""))
    return {"state": "ANSWERED", "reply_text": cleaned, "reply_id": rep_id} if cleaned else None


def submit_companion_reply_ack(
    storage: ArenaStorage,
    agent_id: str,
    *,
    req_id: str = "",
    reply_text: str = "",
    status: str = "ANSWERED",
    now_dt: _dt.datetime | None = None,
) -> dict[str, Any]:
    aid = str(agent_id or "").strip().lower()
    st_path = storage.agent_dir(aid) / "companion_status.json"
    cleaned = clean_assistant_reply_text(reply_text)
    now_s = (now_dt or now_sh()).strftime("%Y-%m-%d %H:%M:%S")
    eff_status = "FAILED" if str(status or "").upper() == "FAILED" else "ANSWERED"
    with exclusive_lock(st_path):
        cur_doc = read_json_safe(st_path, None)
        if not isinstance(cur_doc, dict):
            cur_doc = {"req_id": req_id or f"cask_ack_{int(now_sh().timestamp() * 1000)}", "agent_id": aid, "prompt_kind": "custom"}
        if req_id and cur_doc.get("req_id") and str(cur_doc.get("req_id")) != str(req_id):
            return {"ok": False, "reason": "req_id_mismatch", "current_req_id": cur_doc.get("req_id")}
        cur_doc["status"] = eff_status
        if cleaned:
            cur_doc["reply_text"] = cleaned
        cur_doc["answered_at"] = now_s
        cur_doc["updated_at"] = now_s
        cur_doc["feedback"] = "伙伴已回复" if eff_status == "ANSWERED" else (cleaned[:120] or "伙伴回复失败")
        atomic_write_json(st_path, redact_tokens(cur_doc))
        return {"ok": True, "agent_id": aid, "req_id": cur_doc.get("req_id"), "status": eff_status}


def _latest_seat_activity_dt(storage: ArenaStorage, agent_id: str, fallback_dt: _dt.datetime | None) -> _dt.datetime | None:
    best = fallback_dt
    for ev in storage.read_events(agent_id, limit=6):
        if str(ev.get("event_type") or "").upper() == "TOOL_SCAN":
            ev_dt = _parse_sh_dt(ev.get("ts"))
            if ev_dt is not None and (best is None or ev_dt > best):
                best = ev_dt
    return best


def harvest_pending_companion_replies(
    storage: ArenaStorage,
    stream_map: dict[str, dict[str, Any]] | None = None,
    *,
    now_dt: _dt.datetime | None = None,
    timeout_s: float = DEFAULT_ASK_TIMEOUT_S,
    http_request: Any = None,
) -> dict[str, str]:
    cur_dt = now_dt or now_sh()
    now_s = cur_dt.strftime("%Y-%m-%d %H:%M:%S")
    smap = stream_map or {}
    outcomes: dict[str, str] = {}

    for seat in storage.list_seats():
        if not isinstance(seat, dict):
            continue
        aid = str(seat.get("agent_id") or "").strip().lower()
        if not aid:
            continue
        st_path = storage.agent_dir(aid) / "companion_status.json"
        doc = read_json_safe(st_path, None)
        if not isinstance(doc, dict):
            continue
        req_id = str(doc.get("req_id") or "").strip()
        pkind = str(doc.get("prompt_kind") or "").strip().lower()
        status = str(doc.get("status") or "").strip().upper()
        if not req_id.startswith("cask_") or pkind == "campaign_wake" or status not in ("DELIVERED", "TIMEOUT"):
            continue

        deliv_dt = _parse_sh_dt(doc.get("delivered_at") or doc.get("updated_at") or doc.get("queued_at"))
        age_since_deliv = (cur_dt - deliv_dt).total_seconds() if deliv_dt is not None else 0.0
        if status == "TIMEOUT" and age_since_deliv > LATE_REPLY_GRACE_S:
            continue

        ag_stream = smap.get(aid) if isinstance(smap.get(aid), dict) else {}
        is_stream_stuck = bool(ag_stream.get("is_streaming")) and age_since_deliv >= HARD_STREAMING_TIMEOUT_S
        if bool(ag_stream.get("is_streaming")) and not is_stream_stuck:
            continue

        hit = _extract_reply_from_http_probe(seat, doc, ag_stream, http_request=http_request)
        if hit is None:
            bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
            sess_path = str(ag_stream.get("session_path") or doc.get("session_path") or bs.get("session_path") or "").strip()
            hit = extract_reply_from_session_jsonl(sess_path, req_id) if sess_path else None

        if hit and hit.get("state") in ("ANSWERED", "FAILED"):
            new_status = str(hit["state"])
            reply_txt = str(hit.get("reply_text") or "").strip()
            with exclusive_lock(st_path):
                cur_doc = read_json_safe(st_path, None)
                if not isinstance(cur_doc, dict) or str(cur_doc.get("req_id") or "") != req_id:
                    continue
                if str(cur_doc.get("status") or "").upper() not in ("DELIVERED", "TIMEOUT"):
                    continue
                cur_doc["status"] = new_status
                cur_doc["reply_text"] = reply_txt
                if hit.get("reply_id"):
                    cur_doc["reply_message_id"] = str(hit["reply_id"])
                cur_doc["answered_at"] = now_s
                cur_doc["updated_at"] = now_s
                cur_doc["feedback"] = "伙伴已回复" if new_status == "ANSWERED" else reply_txt[:120]
                atomic_write_json(st_path, redact_tokens(cur_doc))
            outcomes[aid] = new_status
            continue

        if status == "DELIVERED":
            last_act = _latest_seat_activity_dt(storage, aid, deliv_dt)
            idle_s = (cur_dt - last_act).total_seconds() if last_act is not None else 0.0
            if is_stream_stuck or idle_s >= float(timeout_s):
                with exclusive_lock(st_path):
                    cur_doc = read_json_safe(st_path, None)
                    if not isinstance(cur_doc, dict) or str(cur_doc.get("req_id") or "") != req_id:
                        continue
                    if str(cur_doc.get("status") or "").upper() != "DELIVERED":
                        continue
                    cur_doc["status"] = "TIMEOUT"
                    cur_doc["updated_at"] = now_s
                    cur_doc["feedback"] = "伙伴思考时间较长暂未返回，可稍候或关闭后重试"
                    atomic_write_json(st_path, redact_tokens(cur_doc))
                outcomes[aid] = "TIMEOUT"
    return outcomes

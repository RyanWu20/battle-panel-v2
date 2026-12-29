# -*- coding: utf-8 -*-
"""盘中个股盯盘（watch）轻量备注持久化：仅经 ctx.output_read / ctx.output_write 落盘插件自有目录，零生产写入、回放只读。"""
from __future__ import annotations

import re
import threading
from typing import Any, Dict

from fastapi import HTTPException

from app.shared.values import now_str

OUTPUT_NAME = "watch_notes"
MAX_NOTE_LEN = 120
MAX_NOTES_COUNT = 2000

_NOTES_LOCK = threading.Lock()
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS_LINE_RE = re.compile(r"[\r\n\t]+")
_CODE6_RE = re.compile(r"^\d{6}$")
_SAFE_CODE_RE = re.compile(r"^[A-Z0-9^][A-Z0-9._=-]{1,23}$")


def normalize_note_code(raw: Any) -> str:
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail="标的代码不能为空")
    s = raw.strip().upper()
    if not s or len(s) > 24 or _CTRL_RE.search(s):
        raise HTTPException(status_code=422, detail=f"非法标的代码：{raw!r}")
    if _CODE6_RE.match(s):
        if s.startswith("920") or s[0] in ("4", "8"):
            return f"{s}.BJ"
        if s[0] in ("6", "5", "9"):
            return f"{s}.SH"
        if s[0] in ("0", "1", "2", "3"):
            return f"{s}.SZ"
    if not _SAFE_CODE_RE.match(s):
        raise HTTPException(status_code=422, detail=f"非法标的代码：{raw!r}")
    return s


def sanitize_note_text(raw: Any) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail="备注内容必须是字符串")
    cleaned = _WS_LINE_RE.sub(" ", _CTRL_RE.sub("", raw)).strip()
    if len(cleaned) > MAX_NOTE_LEN:
        raise HTTPException(status_code=422, detail=f"备注长度不能超过 {MAX_NOTE_LEN} 字")
    return cleaned


def _load_items(ctx: Any) -> tuple[Dict[str, Dict[str, str]], str]:
    reader = getattr(ctx, "output_read", None)
    if not callable(reader):
        return {}, ""
    try:
        doc = reader("intraday", OUTPUT_NAME, default=None)
    except Exception:  # noqa: BLE001
        doc = None
    if not isinstance(doc, dict):
        return {}, ""
    raw_items = doc.get("items") if isinstance(doc.get("items"), dict) else doc.get("notes")
    if not isinstance(raw_items, dict):
        return {}, str(doc.get("updated_at") or "")
    out: Dict[str, Dict[str, str]] = {}
    for k, val in raw_items.items():
        if not isinstance(k, str):
            continue
        try:
            code = normalize_note_code(k)
        except HTTPException:
            continue
        if isinstance(val, dict):
            txt = _WS_LINE_RE.sub(" ", _CTRL_RE.sub("", str(val.get("text") or ""))).strip()[:MAX_NOTE_LEN]
            ts = str(val.get("updated_at") or "")
        elif isinstance(val, str):
            txt = _WS_LINE_RE.sub(" ", _CTRL_RE.sub("", val)).strip()[:MAX_NOTE_LEN]
            ts = ""
        else:
            continue
        if txt:
            out[code] = {"text": txt, "updated_at": ts}
    return out, str(doc.get("updated_at") or "")


def _flat_notes(items: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    return {k: v["text"] for k, v in items.items() if v.get("text")}


def read_watch_notes(ctx: Any) -> Dict[str, Any]:
    items, updated_at = _load_items(ctx)
    return {"ok": True, "notes": _flat_notes(items), "updated_at": updated_at}


def upsert_watch_note(ctx: Any, body: Any, *, sim_replay: bool = False) -> Dict[str, Any]:
    if sim_replay:
        raise HTTPException(status_code=403, detail="回放态只读，暂不修改个股备注")
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="请求体必须是 JSON 对象")
    code = normalize_note_code(body.get("code"))
    note = sanitize_note_text(body.get("note", ""))
    writer = getattr(ctx, "output_write", None)
    if not callable(writer):
        raise HTTPException(status_code=503, detail="备注存储通道未就绪")

    with _NOTES_LOCK:
        items, _ = _load_items(ctx)
        ts = now_str()
        if not note:
            items.pop(code, None)
            action = "deleted"
        else:
            if code not in items and len(items) >= MAX_NOTES_COUNT:
                raise HTTPException(status_code=422, detail=f"备注数量已达上限（{MAX_NOTES_COUNT}）")
            items[code] = {"text": note, "updated_at": ts}
            action = "saved"
        writer(OUTPUT_NAME, {"schema_version": 1, "updated_at": ts, "items": items})

    return {
        "ok": True,
        "code": code,
        "note": note,
        "action": action,
        "updated_at": ts,
        "notes": _flat_notes(items),
    }

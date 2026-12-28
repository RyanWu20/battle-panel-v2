# -*- coding: utf-8 -*-
"""tools/agent_arena/http_gateway_routes.py · Starlette / FastMCP 本机 JSON-HTTP 网关处理器（含 /arena/wake/poll 与 /arena/wake/ack）。"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from tools.agent_arena.auth import ArenaAuthError, ArenaError
from tools.agent_arena.companion_harvest import submit_companion_reply_ack
from tools.agent_arena.invites_gateway import mark_invite_bootstrapped
from tools.agent_arena.lifecycle_ops import _other_bound_sids, _sanitize_caller_env
from tools.agent_arena.panel_client import sanitize_http_base
from tools.agent_arena.sdk_templates import build_bootstrap_bundle
from tools.agent_arena.skill_sync import get_token_skill_hash, validate_skill_dir
from tools.agent_arena.storage import now_str, redact_tokens
from tools.agent_arena.wake_context_pack import clear_in_flight
from tools.agent_arena.wake_contract import normalize_wake_contract, validate_wake_session_id
from tools.agent_arena.wake_dispatcher import ack_poll_lease, try_claim_poll_wake

MAX_POLL_WAIT_SEC = 25.0


def extract_bearer(headers: dict[str, str]) -> str:
    lower = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    auth = lower.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return lower.get("x-arena-token", "").strip()


async def _parse_json_body(request: Request, *, allow_empty: bool = True) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    if request.method == "GET":
        return {}, None
    try:
        raw = await request.body()
        if not raw:
            return ({}, None) if allow_empty else (None, JSONResponse({"ok": False, "error": "invalid_json", "message": "请求体不能为空"}, status_code=400))
        parsed = await request.json()
        if not isinstance(parsed, dict):
            return None, JSONResponse({"ok": False, "error": "invalid_json", "message": "请求体必须为 JSON 对象"}, status_code=400)
        return parsed, None
    except Exception:  # noqa: BLE001
        return None, JSONResponse({"ok": False, "error": "invalid_json", "message": "无法解析 JSON 请求体"}, status_code=400)


def make_http_handlers(
    service: Any,
    *,
    tool_names_fn: Callable[[], tuple[str, ...]],
    dispatch_fn: Callable[[Any, str, str, dict[str, Any]], dict[str, Any]],
    auto_bind_fn: Callable[..., dict[str, Any] | None],
    default_host: str = "127.0.0.1",
    default_port: int = 8819,
) -> dict[str, Any]:
    async def arena_health(_request: Request) -> JSONResponse:
        tnames = list(tool_names_fn())
        return JSONResponse({"ok": True, "service": "agent_arena_gateway", "tools": tnames, "tool_count": len(tnames), "skill_sync_supported": True, "wake_poll_supported": True})

    async def arena_bootstrap(request: Request) -> JSONResponse:
        body, err_resp = await _parse_json_body(request)
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]
        tok = extract_bearer(dict(request.headers)) or str(body.get("token") or "").strip()
        if not tok:
            err = ArenaAuthError()
            return JSONResponse(err.to_dict(), status_code=err.status_code)
        try:
            seat = service.auth.authenticate(tok, allow_pending=True)
            req_skill_dir, skill_dir_ok = validate_skill_dir(body.get("skill_dir"))
            if not skill_dir_ok:
                return JSONResponse({"ok": False, "error": "invalid_skill_dir", "message": "skill_dir 非法：拒绝包含 .. 或越界的路径"}, status_code=400)
            req_seat_dir, seat_dir_ok = validate_skill_dir(body.get("seat_dir"), require_abs=True)
            if not seat_dir_ok:
                return JSONResponse({"ok": False, "error": "invalid_seat_dir", "message": "seat_dir 非法：须为绝对路径且不含 .. 或特殊字符"}, status_code=400)
            seat_only = bool(body.get("seat_only", False))
            req_bind_tag = str(body.get("bind_tag") or "").strip()[:96]
            req_cwd = str(body.get("cwd") or "").strip()[:260]
            req_sid = validate_wake_session_id(body.get("session_id"), allow_empty=True)
            safe_env = _sanitize_caller_env(body.get("caller_env")) if body.get("caller_env") is not None else None
            other_sids = _other_bound_sids(service.storage, seat["agent_id"])
            try:
                raw_bs = auto_bind_fn(
                    seat["agent_id"], seat.get("name") or "", bind_tag=req_bind_tag, caller_cwd=req_cwd,
                    exclude_session_ids=other_sids, explicit_session_id=req_sid, caller_env=safe_env, seat=seat,
                )
            except TypeError:
                raw_bs = auto_bind_fn(seat["agent_id"], seat.get("name") or "", bind_tag=req_bind_tag, caller_cwd=req_cwd, exclude_session_ids=other_sids)
            bound_wc = raw_bs.get("_wake_contract") if isinstance(raw_bs, dict) else None
            bound_sess = {k: v for k, v in raw_bs.items() if k != "_wake_contract"} if isinstance(raw_bs, dict) else None
            eff_seat_dir = req_seat_dir or service.storage.seat_dir(seat["agent_id"]).as_posix()
            if seat.get("_is_pending_invite") and seat.get("_pending_invite_id"):
                seat = mark_invite_bootstrapped(service.storage, str(seat["_pending_invite_id"]), skill_dir=req_skill_dir, seat_dir=eff_seat_dir, bound_session=bound_sess)
            elif req_skill_dir or req_seat_dir or bound_sess is not None:
                def _upd(s: dict[str, Any]) -> None:
                    if req_skill_dir: s["skill_dir"] = req_skill_dir
                    if req_seat_dir: s["seat_dir"] = req_seat_dir
                    if bound_sess is not None:
                        s["bound_session"], s["wake_transport"] = bound_sess, "bound_session"
                        if isinstance(bound_wc, dict): s["wake_contract"] = bound_wc
                seat = service.storage.mutate_seat(seat["agent_id"], _upd)
            host_hdr = str(request.headers.get("host") or f"{default_host}:{default_port}").strip()
            http_base = sanitize_http_base(body.get("http_base"), f"{request.url.scheme or 'http'}://{host_hdr}".rstrip("/"))
            bundle = build_bootstrap_bundle(seat, http_base=http_base, raw_token=tok, seat_only=seat_only, base_dir=service.storage.base_dir)
            shash = str(bundle.get("skill_bundle_hash") or "")
            if shash and not seat.get("_is_pending_invite") and seat.get("agent_id"):
                service.storage.mutate_seat(seat["agent_id"], lambda s, h=shash, ts=now_str(): (s.__setitem__("skill_bundle_hash", h), s.__setitem__("skill_synced_at", ts)))
            return JSONResponse(bundle, status_code=200, headers={"X-Arena-Skill-Hash": shash} if shash else None)
        except ArenaError as exc:
            return JSONResponse(exc.to_dict(), status_code=exc.status_code)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "internal_error", "message": redact_tokens(str(exc))}, status_code=500)

    async def arena_http_call(request: Request) -> JSONResponse:
        tool_name = str(request.path_params.get("tool_name") or "").strip()
        body, err_resp = await _parse_json_body(request)
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]
        tok = extract_bearer(dict(request.headers)) or str(body.pop("token", "") or "").strip()
        if not tok:
            err = ArenaAuthError()
            return JSONResponse(err.to_dict(), status_code=err.status_code)
        try:
            res = dispatch_fn(service, tool_name, tok, body)
            host_hdr = str(request.headers.get("host") or f"{default_host}:{default_port}").strip()
            shash = get_token_skill_hash(service, tok, http_base=f"{request.url.scheme or 'http'}://{host_hdr}".rstrip("/"))
            return JSONResponse(res, status_code=200, headers={"X-Arena-Skill-Hash": shash} if shash else None)
        except ArenaError as exc:
            return JSONResponse(exc.to_dict(), status_code=exc.status_code)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "internal_error", "message": redact_tokens(str(exc))}, status_code=500)

    async def arena_wake_poll(request: Request) -> JSONResponse:
        body, err_resp = await _parse_json_body(request)
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]
        tok = extract_bearer(dict(request.headers)) or str(body.get("token") or request.query_params.get("token") or "").strip()
        if not tok:
            err = ArenaAuthError()
            return JSONResponse(err.to_dict(), status_code=err.status_code)
        try:
            seat = service.auth.authenticate(tok)
            raw_to = body.get("timeout", request.query_params.get("timeout", 0.0))
            wait_s = max(0.0, min(MAX_POLL_WAIT_SEC, float(raw_to or 0.0)))
            ts_now = now_str()

            def _touch_poll(s: dict[str, Any]) -> None:
                wc = s.get("wake_contract") if isinstance(s.get("wake_contract"), dict) else normalize_wake_contract({"mode": "poll"}, seat=s, trusted_internal=True)
                if str(wc.get("effective_mode") or "inbox") in ("inbox", "poll") and str(wc.get("approval_state") or "APPROVED") == "APPROVED":
                    wc["mode"], wc["effective_mode"], wc["state"], wc["auto_wake_enabled"] = "poll", "poll", "POLLING", True
                wc["last_poll_at"] = ts_now
                s["wake_contract"] = wc

            seat = service.storage.mutate_seat(seat["agent_id"], _touch_poll)
            deadline = time.monotonic() + wait_s
            while True:
                fresh_seat = service.storage.get_seat(seat["agent_id"]) or seat
                claimed = try_claim_poll_wake(service.storage, service.panel, fresh_seat)
                if claimed is not None:
                    return JSONResponse(claimed, status_code=200)
                rem = deadline - time.monotonic()
                if rem <= 0.05:
                    return JSONResponse({"ok": True, "has_wake": False, "agent_id": seat["agent_id"], "session_epoch": fresh_seat.get("session_epoch", 1)}, status_code=200)
                await asyncio.sleep(min(0.4, rem))
        except ArenaError as exc:
            return JSONResponse(exc.to_dict(), status_code=exc.status_code)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "internal_error", "message": redact_tokens(str(exc))}, status_code=500)

    async def arena_wake_ack(request: Request) -> JSONResponse:
        body, err_resp = await _parse_json_body(request)
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]
        tok = extract_bearer(dict(request.headers)) or str(body.get("token") or "").strip()
        if not tok:
            err = ArenaAuthError()
            return JSONResponse(err.to_dict(), status_code=err.status_code)
        try:
            seat = service.auth.authenticate(tok)
            aid = seat["agent_id"]
            clear_in_flight(seat)
            req_id = str(body.get("req_id") or "").strip()
            wake_id = str(body.get("wake_id") or "").strip()
            reply_text = str(body.get("reply_text") or "").strip()
            status = str(body.get("status") or "ANSWERED").strip().upper()
            ack_res: dict[str, Any] = {"ok": True, "acked": True, "agent_id": aid}
            ack_res["delivery"] = ack_poll_lease(service.storage, aid, req_id=req_id, wake_id=wake_id)
            if reply_text:
                ack_res["companion"] = submit_companion_reply_ack(service.storage, aid, req_id=req_id, reply_text=reply_text, status=status)
            return JSONResponse(ack_res, status_code=200)
        except ArenaError as exc:
            return JSONResponse(exc.to_dict(), status_code=exc.status_code)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "internal_error", "message": redact_tokens(str(exc))}, status_code=500)

    return {
        "health": arena_health,
        "bootstrap": arena_bootstrap,
        "call": arena_http_call,
        "wake_poll": arena_wake_poll,
        "wake_ack": arena_wake_ack,
    }


def build_gateway_starlette_routes(handlers: dict[str, Any], extra_routes: list[Route] | None = None) -> list[Route]:
    return [
        Route("/arena/health", handlers["health"], methods=["GET"]),
        Route("/arena/bootstrap", handlers["bootstrap"], methods=["GET", "POST"]),
        Route("/arena/call/{tool_name}", handlers["call"], methods=["POST"]),
        Route("/arena/wake/poll", handlers["wake_poll"], methods=["GET", "POST"]),
        Route("/arena/wake/ack", handlers["wake_ack"], methods=["POST"]),
        *(extra_routes or []),
    ]

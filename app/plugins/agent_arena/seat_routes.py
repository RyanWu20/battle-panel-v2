# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/seat_routes.py · 席位管理、重发密钥、本地唤醒通道人工批准、暂停/删除与桌宠陪看路由（零 import tools.*）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.shared.plugin_kit import load_sibling_module

_STORE = load_sibling_module(__file__, __package__ or "", "agent_arena", "store")
_LIFE = load_sibling_module(__file__, __package__ or "", "agent_arena", "seat_lifecycle")
_COMP = load_sibling_module(__file__, __package__ or "", "agent_arena", "companion")


class CreateSeatBody(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=48)
    style_profile: str = Field(default="balanced")
    ap_daily_budget: int = Field(default=8, ge=1, le=30)
    wake_transport: str = Field(default="inbox_only")
    theme_color: str = Field(default="")
    chibi_skin: str = Field(default="")
    avatar: Any = Field(default=None)
    onboarding_mode: str = Field(default="standard")
    scope: str = Field(default="full_trade")


class UpdateSeatProfileBody(BaseModel):
    theme_color: Optional[str] = Field(default=None)
    chibi_skin: Optional[str] = Field(default=None)
    avatar: Any = Field(default=None)
    name: Optional[str] = Field(default=None, max_length=48)


class TokenActionBody(BaseModel):
    rotate: bool = Field(default=True)


class PauseSeatBody(BaseModel):
    paused: bool = Field(default=True)
    reason: str = Field(default="", max_length=160)


class DeleteSeatBody(BaseModel):
    archive_ledger: bool = Field(default=True)


class CompanionAskBody(BaseModel):
    ts_code: str = Field(default="", max_length=24)
    stock_name: str = Field(default="", max_length=48)
    prompt_kind: str = Field(default="watch_together", max_length=32)
    message: str = Field(default="", max_length=280)


class CompanionToggleBody(BaseModel):
    enabled: bool = Field(default=True)


def register_seat_and_companion_routes(
    router: APIRouter,
    ctx: Any,
    store: Any,
    *,
    mcp_port: int,
    sim_base_dir: Optional[Path],
    handle_err: Callable[[Exception], None],
) -> None:
    @router.post("/seats")
    def create_seat(body: CreateSeatBody) -> dict[str, Any]:
        try:
            seat, raw_tok, invite_prompt = store.create_seat(
                body.agent_id, body.name, style_profile=body.style_profile,
                ap_daily_budget=body.ap_daily_budget, wake_transport=body.wake_transport,
                theme_color=body.theme_color, chibi_skin=body.chibi_skin, avatar=body.avatar,
                onboarding_mode=body.onboarding_mode, scope=body.scope, sim_base_dir=sim_base_dir,
            )
            return {"ok": True, "seat": seat, "token": raw_tok, "invite_prompt": invite_prompt}
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/profile")
    def update_seat_profile(agent_id: str, body: UpdateSeatProfileBody) -> dict[str, Any]:
        try:
            seat = store.update_seat_profile(agent_id, theme_color=body.theme_color, chibi_skin=body.chibi_skin, avatar=body.avatar, name=body.name)
            _COMP.invalidate_companion_cache(store.base_dir)
            return {"ok": True, "seat": seat}
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/token")
    def token_action(agent_id: str, body: TokenActionBody) -> dict[str, Any]:
        try:
            seat, new_tok, prompt = store.revoke_or_rotate_token(agent_id, rotate=bool(body.rotate))
            _COMP.invalidate_companion_cache(store.base_dir)
            out: dict[str, Any] = {"ok": True, "seat": seat, "rotated": bool(new_tok)}
            if new_tok:
                out["token"] = new_tok
                out["invite_prompt"] = prompt
            return out
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/wake_approve")
    def approve_seat_wake(agent_id: str) -> dict[str, Any]:
        try:
            res = store.approve_wake_target(agent_id)
            _COMP.invalidate_companion_cache(store.base_dir)
            return res
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/pause")
    def pause_or_resume_seat(agent_id: str, body: PauseSeatBody) -> dict[str, Any]:
        try:
            res = _LIFE.set_seat_paused(store, agent_id, paused=bool(body.paused), reason=body.reason)
            _COMP.invalidate_companion_cache(store.base_dir)
            return res
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/delete")
    def delete_seat(agent_id: str, body: DeleteSeatBody) -> dict[str, Any]:
        try:
            res = _LIFE.delete_seat(store, agent_id, archive_ledger=bool(body.archive_ledger), sim_base_dir=sim_base_dir)
            _COMP.invalidate_companion_cache(store.base_dir)
            return res
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.get("/seats/{agent_id}/resume_prompt")
    def get_resume_prompt(agent_id: str) -> dict[str, Any]:
        try:
            seat = store.get_seat(agent_id)
            if seat is None:
                raise KeyError(f"席位不存在: {agent_id}")
            return {"ok": True, "agent_id": seat["agent_id"], "resume_prompt": _STORE.render_resume_prompt(seat, mcp_port=mcp_port, base_dir=store.base_dir)}
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/wake_inbox/{item_id}/ack")
    def ack_wake_item(agent_id: str, item_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "agent_id": agent_id, "item_id": item_id, "acked": store.ack_wake_inbox(agent_id, item_id)}
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.get("/companion/state")
    def get_companion_state(agent_id: str = Query(default=""), code: str = Query(default="")) -> dict[str, Any]:
        try:
            return _COMP.build_companion_state(ctx, store, agent_id=agent_id, current_code=code, sim_base_dir=sim_base_dir)
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/companion/state")
    def post_companion_toggle(body: CompanionToggleBody) -> dict[str, Any]:
        try:
            return _COMP.set_arena_enabled(store, bool(body.enabled))
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.get("/enabled")
    def get_arena_enabled() -> dict[str, Any]:
        return {"ok": True, "arena_enabled": _COMP.is_arena_enabled(store)}

    @router.post("/enabled")
    def post_arena_enabled(body: CompanionToggleBody) -> dict[str, Any]:
        try:
            return _COMP.set_arena_enabled(store, bool(body.enabled))
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/companion/ask")
    def post_companion_ask(agent_id: str, body: CompanionAskBody) -> dict[str, Any]:
        try:
            return _COMP.enqueue_companion_ask(store, agent_id, ts_code=body.ts_code, stock_name=body.stock_name, prompt_kind=body.prompt_kind, message=body.message, ctx=ctx)
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

    @router.post("/seats/{agent_id}/desktop")
    def post_seat_desktop(agent_id: str, body: CompanionToggleBody) -> dict[str, Any]:
        try:
            res = _COMP.set_seat_desktop_enabled(store, agent_id, bool(body.enabled))
            _COMP.invalidate_companion_cache(store.base_dir)
            return res
        except Exception as exc:  # noqa: BLE001
            handle_err(exc); raise

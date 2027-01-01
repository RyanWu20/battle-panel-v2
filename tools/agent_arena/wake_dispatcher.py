# -*- coding: utf-8 -*-
"""tools/agent_arena/wake_dispatcher.py · 统一单飞唤醒分发器（零宿主硬编码、异步原地压缩、404 单飞重建、长轮询与留言合并）。"""
from __future__ import annotations

import contextlib, copy, json, os, subprocess, threading, time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from tools.agent_arena.auth import ArenaValidationError
from tools.agent_arena.bind_policy import EMERGENCY_BLOCKED_HANA_AGENTS, check_session_collision, is_binding_eligible, record_wake_result
from tools.agent_arena.prompt_router import build_companion_wake_prompt, resolve_companion_route
from tools.agent_arena.skill_sync import clear_skill_synced_notice, prepare_seat_skill_before_wake
from tools.agent_arena.storage import ArenaStorage, atomic_write_json, exclusive_lock, now_sh, now_str, read_jsonl_safe, redact_tokens
from tools.agent_arena.wake_context_pack import clear_in_flight, flight_key_for_seat, format_companion_stock_snapshot, is_session_in_flight, mark_cli_in_flight, mark_hana_in_flight
from tools.agent_arena.wake_contract import bound_session_to_contract, build_sanitized_cli_env, contract_to_bound_session, expand_preset_cli_argv, extract_json_path, load_probe_specs, render_json_template, validate_wake_http_url
from tools.agent_arena.wake_heartbeat import sync_agent_streaming_heartbeat
from tools.agent_arena.wake_probes import MAX_PROBE_RESP_BYTES, provision_isolated_watch_room, query_contract_probe, read_hana_server_info, safe_loopback_http

_DISPATCH_META_LOCK = threading.Lock()
_SEAT_LOCKS: dict[str, threading.Lock] = {}
_SEAT_LAST_EPOCH: dict[str, int] = {}
_COMPACT_WORKERS: dict[str, threading.Thread] = {}
_COMPACT_BYPASS_ONCE: set[str] = set()
_POLL_COND = threading.Condition()
_POLL_LEASES: dict[str, dict[str, Any]] = {}


def reset_dispatcher_state() -> None:
    with _DISPATCH_META_LOCK: _SEAT_LOCKS.clear(); _SEAT_LAST_EPOCH.clear(); _COMPACT_WORKERS.clear(); _COMPACT_BYPASS_ONCE.clear()
    with _POLL_COND: _POLL_LEASES.clear()
    clear_in_flight()


def _seat_lock(agent_id: str) -> threading.Lock:
    with _DISPATCH_META_LOCK: return _SEAT_LOCKS.setdefault(str(agent_id or "").strip().lower() or "_anon", threading.Lock())


def notify_poll_waiters() -> None:
    with _POLL_COND: _POLL_COND.notify_all()


def release_poll_lease(agent_id: str) -> None:
    with _POLL_COND: _POLL_LEASES.pop(str(agent_id or "").strip().lower(), None); _POLL_COND.notify_all()


def _check_epoch_fence(seat: dict[str, Any]) -> None:
    aid, ep = str(seat.get("agent_id") or "").strip().lower(), int(seat.get("session_epoch") or 0)
    if not aid: return
    with _DISPATCH_META_LOCK: prev = _SEAT_LAST_EPOCH.get(aid); _SEAT_LAST_EPOCH[aid] = ep
    if prev is not None and prev != ep: clear_in_flight(seat); clear_in_flight(aid); release_poll_lease(aid)


def _maybe_trigger_async_compact(aid: str, contract: dict[str, Any], *, http_request: Any = None) -> bool:
    hy = contract.get("context_hygiene") if isinstance(contract.get("context_hygiene"), dict) else None
    sid, base_url = str(contract.get("session_id") or "").strip(), str(contract.get("base_url") or "").strip()
    if not hy or not sid or not hy.get("compact_url_template") or not hy.get("usage_url_template"): return False
    bkey = f"{aid}:{sid}"
    with _DISPATCH_META_LOCK:
        if (wk := _COMPACT_WORKERS.get(aid)) is not None and wk.is_alive(): return True
        if bkey in _COMPACT_BYPASS_ONCE: _COMPACT_BYPASS_ONCE.discard(bkey); return False
    model_s = ""
    if t_tmpl := str(hy.get("thread_url_template") or ""):
        tc, tdoc, _ = safe_loopback_http("GET", t_tmpl.replace("{base_url}", base_url).replace("{session_id}", quote(sid)), timeout=2.0, http_request=http_request)
        if tc == 200 and isinstance(tdoc, dict): model_s = str(extract_json_path(tdoc, str(hy.get("model_path") or "model")) or "").strip()
    u_url = str(hy["usage_url_template"]).replace("{base_url}", base_url).replace("{session_id}", quote(sid)).replace("{model_urlencoded}", quote(model_s, safe=""))
    uc, udoc, _ = safe_loopback_http("GET", u_url, timeout=2.0, http_request=http_request)
    if uc != 200 or not isinstance(udoc, dict): return False
    try:
        if float(extract_json_path(udoc, str(hy.get("usage_pct_path") or "usagePercent")) or 0.0) < float(hy.get("usage_threshold_pct") or 80.0): return False
    except (TypeError, ValueError): return False
    c_url, c_to = str(hy["compact_url_template"]).replace("{base_url}", base_url).replace("{session_id}", quote(sid)), float(hy.get("compact_timeout_sec") or 120.0)
    def _worker() -> None:
        try: safe_loopback_http("POST", c_url, json_body={}, timeout=c_to, http_request=http_request)
        finally:
            with _DISPATCH_META_LOCK: _COMPACT_BYPASS_ONCE.add(bkey); _COMPACT_WORKERS.pop(aid, None)
    with _DISPATCH_META_LOCK:
        if (wk2 := _COMPACT_WORKERS.get(aid)) is not None and wk2.is_alive(): return True
        th = threading.Thread(target=_worker, name=f"arena-compact-{aid}", daemon=True); _COMPACT_WORKERS[aid] = th; th.start()
    return True


def _reprovision_contract_on_404(contract: dict[str, Any], seat: dict[str, Any], wake_prompt: str, *, storage: ArenaStorage | None = None, http_request: Any = None) -> dict[str, Any] | None:
    host, slug = str(contract.get("host") or "").strip().lower(), str(contract.get("bot_slug") or contract.get("agent_id") or "").strip()
    spec = next((s for s in load_probe_specs() if str(s.get("host") or "").lower() == host), None)
    if not isinstance(spec, dict) or not isinstance(spec.get("provision"), dict) or not slug: return None
    aid = str(seat.get("agent_id") or "").strip().lower()
    bot = {"id": str(contract.get("bot_id") or ""), "slug": slug, "name": str(contract.get("agent_name") or seat.get("name") or slug), "dmThreadId": ""}
    new_c = provision_isolated_watch_room(spec, base_url=str(contract.get("base_url") or "http://127.0.0.1:23001"), agent_id=aid, seat_name=str(seat.get("name") or aid), bot=bot, seat=seat, initial_task=wake_prompt, reason="rebuild_404", deleted_session_id=str(contract.get("session_id") or "").strip(), http_request=http_request)
    if new_c is None: return None
    ep = int(seat.get("session_epoch") or 1); new_c["epoch"] = ep; new_bs = contract_to_bound_session(new_c, epoch=ep)
    seat["wake_contract"], seat["bound_session"] = new_c, new_bs
    if storage is not None and aid:
        with contextlib.suppress(KeyError): storage.mutate_seat(aid, lambda s: s.update({"wake_contract": new_c, "bound_session": new_bs, "wake_transport": "bound_session"}))
    return new_c


def deliver_universal_wake(
    seat: dict[str, Any], wake_prompt: str, *, storage: ArenaStorage | None = None,
    hana_home: Path | None = None, http_request: Any = None, ws_sender: Any = None, server_info_fn: Any = None,
) -> dict[str, Any]:
    _check_epoch_fence(seat)
    wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else None
    bound = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else None
    if wc is None and (not isinstance(bound, dict) or not bound.get("session_id")):
        return {"transport": "bound_session", "delivered": False, "reason": "no_bound_session"}
    contract = wc if isinstance(wc, dict) else bound_session_to_contract(bound, seat=seat)
    if str(contract.get("approval_state") or "").upper() == "PENDING_APPROVAL":
        return {"transport": "inbox_only", "delivered": False, "degraded": "inbox", "reason": "pending_port_approval"}
    eff_mode = str(contract.get("effective_mode") or contract.get("mode") or "inbox").lower()
    if eff_mode == "unsupported": return {"transport": "bound_session", "delivered": False, "reason": f"unsupported_bound_host:{contract.get('host')}"}
    if eff_mode == "inbox": return {"transport": "inbox_only", "delivered": True, "mode": "inbox"} if bound is None else {"transport": "bound_session", "delivered": False, "reason": "no_bound_session"}
    if eff_mode == "poll": notify_poll_waiters(); return {"transport": "poll", "delivered": True, "mode": "poll"}
    ok_bind, bind_reason = is_binding_eligible(seat, bound or contract_to_bound_session(contract))
    if not ok_bind: return {"transport": "bound_session", "host": str(contract.get("host") or ""), "delivered": False, "reason": bind_reason}

    aid, sid = str(seat.get("agent_id") or "").strip().lower(), str(contract.get("session_id") or "").strip()
    host, spath = str(contract.get("host") or "").strip().lower(), str(contract.get("session_path") or (bound or {}).get("session_path") or "").strip()
    if storage is not None and sid and eff_mode in ("http", "cli") and (col_other := check_session_collision(storage, aid, sid, host=host)):
        return {"transport": "bound_session", "host": host, "delivered": False, "reason": f"session_collision:{col_other}"}
    fkey, slock = flight_key_for_seat(seat), _seat_lock(aid or sid)
    if not slock.acquire(blocking=False): return {"transport": "bound_session", "host": host, "delivered": False, "busy": True, "reason": "single_flight_locked"}
    try:
        if eff_mode == "http" and str(contract.get("protocol") or "") == "hana_ws":
            if (bag := str(contract.get("agent_id") or "").strip().lower()) in EMERGENCY_BLOCKED_HANA_AGENTS:
                return {"transport": "bound_session", "host": "hana", "delivered": False, "reason": f"blocked_hana_agent:{bag}"}
            info = (server_info_fn or read_hana_server_info)(hana_home)
            if not info: return {"transport": "bound_session", "host": "hana", "delivered": False, "reason": "hana_server_not_running"}
            hdrs = {"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"}
            sc, s_raw, s_err = safe_loopback_http("GET", f"{info['base_url']}/api/sessions?namespace=all", headers=hdrs, timeout=8.0, max_bytes=262144, http_request=http_request)
            if sc != 200: return {"transport": "bound_session", "host": "hana", "delivered": False, "reason": s_err}
            s_list = s_raw if isinstance(s_raw, list) else (s_raw.get("sessions") if isinstance(s_raw, dict) else [])
            found = next((x for x in s_list if isinstance(x, dict) and str(x.get("sessionId") or "") == sid), None)
            if found is not None and str(found.get("agentId") or "").strip().lower() in EMERGENCY_BLOCKED_HANA_AGENTS:
                return {"transport": "bound_session", "host": "hana", "delivered": False, "reason": "blocked_hana_agent"}
            if found is None or found.get("deletedAt"):
                clear_in_flight(fkey); return {"transport": "bound_session", "host": "hana", "delivered": False, "session_lost": True, "reason": "bound_session_deleted"}
            if found.get("isStreaming") is True: return {"transport": "bound_session", "host": "hana", "delivered": False, "busy": True, "reason": "session_busy_streaming"}
            busy_cd, busy_rsn = is_session_in_flight(fkey)
            if busy_cd: return {"transport": "bound_session", "host": "hana", "delivered": False, "busy": True, "reason": busy_rsn}
            eff_path, qk = str(found.get("path") or spath).strip(), "to" + "ken"
            ws_path = f"/ws?{qk}={quote(str(info['token']))}"
            tc, tdoc, _ = safe_loopback_http("POST", f"{info['base_url']}/api/ws-ticket", headers=hdrs, json_body={}, timeout=3.0, http_request=http_request)
            if tc == 200 and isinstance(tdoc, dict) and (tk := str(tdoc.get("ticket") or "").strip()): ws_path = f"/ws?wsTicket={quote(tk)}"
            if ws_sender is None:
                from tools.agent_arena.hana_wake import _ws_send_local_prompt  # noqa: PLC0415
                ws_sender = _ws_send_local_prompt
            ws_sender(int(info["port"]), ws_path, {"type": "prompt", "text": wake_prompt, "sessionId": sid, "sessionPath": eff_path})
            mark_hana_in_flight(fkey)
            return {"transport": "bound_session", "host": "hana", "delivered": True, "session_id": sid, "session_path": eff_path, "agent_name": contract.get("agent_name") or ""}
        if eff_mode == "http":
            pre_reply_id = ""
            if isinstance(contract.get("probe"), dict):
                pr = query_contract_probe(contract, http_request=http_request)
                if pr.get("busy"): return {"transport": "bound_session", "host": host, "delivered": False, "busy": True, "reason": "remote_session_busy"}
                pre_reply_id = str(pr.get("reply_id") or "")
            if _maybe_trigger_async_compact(aid or sid, contract, http_request=http_request):
                return {"transport": "bound_session", "host": host, "delivered": False, "busy": True, "compacting": True, "reason": "compacting"}
            send_url = str(contract.get("url_template") or "").replace("{base_url}", str(contract.get("base_url") or "").strip()).replace("{session_id}", quote(sid))
            body_obj = render_json_template(contract.get("body_template") or {"text": "{{prompt}}"}, {"prompt": wake_prompt, "session_id": sid, "agent_id": aid})
            code, _, rsn = safe_loopback_http(str(contract.get("method") or "POST"), send_url, json_body=body_obj, timeout=10.0, max_bytes=MAX_PROBE_RESP_BYTES, http_request=http_request)
            if code in (contract.get("accepted_statuses") or [200, 202, 204]):
                return {"transport": "bound_session", "mode": "http", "host": host, "delivered": True, "session_id": sid, "pre_reply_id": pre_reply_id}
            if code in (contract.get("busy_statuses") or [409]):
                return {"transport": "bound_session", "mode": "http", "host": host, "delivered": False, "busy": True, "status_code": code, "reason": "http_busy_409"}
            if code in (contract.get("lost_statuses") or [404]):
                if (rebuilt := _reprovision_contract_on_404(contract, seat, wake_prompt, storage=storage, http_request=http_request)) is not None:
                    return {"transport": "bound_session", "mode": "http", "host": host, "delivered": True, "reprovisioned": True, "old_session_id": sid, "session_id": rebuilt["session_id"], "pre_reply_id": ""}
                clear_in_flight(fkey); return {"transport": "bound_session", "host": host, "delivered": False, "session_lost": True, "reason": "bound_session_deleted"}
            return {"transport": "bound_session", "host": host, "delivered": False, "status_code": code, "reason": rsn if rsn != "ok" else f"http_{code}"}
        if eff_mode == "cli":
            if spath and not Path(spath).is_file(): clear_in_flight(fkey); return {"transport": "bound_session", "host": host, "delivered": False, "session_lost": True, "reason": "bound_session_file_missing"}
            busy_cli, busy_rsn = is_session_in_flight(fkey)
            if busy_cli: return {"transport": "bound_session", "host": host, "delivered": False, "busy": True, "reason": busy_rsn}
            argv, drv_rsn = expand_preset_cli_argv(str(contract.get("driver_id") or host), sid, wake_prompt)
            if argv is None: return {"transport": "bound_session", "host": host, "delivered": False, "reason": drv_rsn}
            popen_kw: dict[str, Any] = {"cwd": str(contract.get("cwd") or "").strip() or None, "env": build_sanitized_cli_env(), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "shell": False}
            if os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"): popen_kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else: popen_kw["start_new_session"] = True
            proc = subprocess.Popen(argv, **popen_kw); mark_cli_in_flight(fkey, proc)
            return {"transport": "bound_session", "mode": "cli", "host": host, "delivered": True, "session_id": sid, "session_path": spath, "pid": proc.pid}
    except Exception as exc:  # noqa: BLE001
        return {"transport": "bound_session", "host": host, "delivered": False, "reason": str(redact_tokens(str(exc)))[:160]}
    finally:
        slock.release()
    return {"transport": "bound_session", "delivered": False, "reason": f"unsupported_mode:{eff_mode}"}


def deliver_wake_packet(
    seat: dict[str, Any], packet: dict[str, Any], *, storage: ArenaStorage | None = None,
    allow_cli_transport: bool = False, http_post: Any = None, bound_deliver_fn: Any = None,
) -> dict[str, Any]:
    wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else None
    bound, transport, prompt = seat.get("bound_session"), str(seat.get("wake_transport") or "inbox_only").strip().lower(), str(packet.get("wake_prompt") or "")
    if isinstance(wc, dict):
        if str(wc.get("approval_state") or "").upper() == "PENDING_APPROVAL": return {"transport": "inbox_only", "delivered": True, "degraded": "pending_port_approval"}
        eff_m = str(wc.get("effective_mode") or wc.get("mode") or "inbox").lower()
        if eff_m == "inbox": return {"transport": "inbox_only", "delivered": True}
        if eff_m == "poll": notify_poll_waiters(); return {"transport": "poll", "delivered": True}
        return (bound_deliver_fn or (lambda s, p: deliver_universal_wake(s, p, storage=storage)))(seat, prompt)
    if isinstance(bound, dict) and bound.get("session_id") and transport in ("bound_session", "inbox_only", "hana_exec"):
        return (bound_deliver_fn or (lambda s, p: deliver_universal_wake(s, p, storage=storage)))(seat, prompt)
    if transport == "bound_session": return {"transport": "bound_session", "delivered": False, "reason": "no_bound_session"}
    if transport == "inbox_only": return {"transport": "inbox_only", "delivered": True}
    target = seat.get("wake_target")
    payload = redact_tokens({k: packet.get(k) for k in ("id", "rule_id", "summary", "ts_code", "ap", "wake_prompt")} | {"agent_id": seat.get("agent_id"), "name": seat.get("name"), "sim_uid": seat.get("sim_uid")})
    if transport in ("webhook", "hana_exec"):
        url = str(target or seat.get("webhook_url") or "").strip()
        if not url: return {"transport": transport, "delivered": False, "degraded": "inbox_only", "reason": "missing_wake_target"}
        try: clean_url, _, _ = validate_wake_http_url(url)
        except ArenaValidationError as exc: return {"transport": transport, "delivered": False, "reason": exc.error_code}
        try:
            if http_post is not None:
                code = int(getattr(http_post(clean_url, json=payload, timeout=5.0), "status_code", 200))
                return {"transport": transport, "delivered": 200 <= code < 300, "status_code": code}
            code, _, rsn = safe_loopback_http("POST", clean_url, json_body=payload, timeout=5.0)
            return {"transport": transport, "delivered": 200 <= code < 300, "status_code": code, "reason": "" if 200 <= code < 300 else rsn}
        except Exception as exc:  # noqa: BLE001
            return {"transport": transport, "delivered": False, "degraded": "inbox_only", "reason": redact_tokens(str(exc))}
    if transport == "cli":
        if not allow_cli_transport: return {"transport": "cli", "delivered": False, "reason": "cli_transport_disabled"}
        if not isinstance(target, list) or not target or not all(isinstance(x, str) and x for x in target): return {"transport": "cli", "delivered": False, "reason": "invalid_cli_argv"}
        try:
            proc = subprocess.run(target, input=json.dumps(payload, ensure_ascii=False), text=True, capture_output=True, timeout=15, shell=False, env=build_sanitized_cli_env(), check=False)
            return {"transport": "cli", "delivered": proc.returncode == 0, "returncode": proc.returncode}
        except Exception as exc:  # noqa: BLE001
            return {"transport": "cli", "delivered": False, "degraded": "inbox_only", "reason": redact_tokens(str(exc))}
    return {"transport": transport, "delivered": False, "reason": "unknown_transport"}


def append_inbox_with_pulse_coalesce(storage: ArenaStorage, agent_id: str, packet: dict[str, Any], *, coalesce_slot: bool, slot_ids: frozenset[str]) -> None:
    rid, ib_path = str(packet.get("rule_id") or ""), storage.wake_inbox_path(agent_id)
    if not coalesce_slot or rid not in slot_ids or not ib_path.is_file(): storage.append_wake_inbox(agent_id, packet); return
    with storage._tlock, exclusive_lock(ib_path):
        rows = [r for r in read_jsonl_safe(ib_path) if not (not r.get("read") and str(r.get("rule_id") or "") == rid)]
        row = copy.deepcopy(redact_tokens(packet)); row.setdefault("read", False); rows.append(row)
        tmp = ib_path.parent / f"{ib_path.name}.{os.getpid()}.tmp"
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[-200:]), encoding="utf-8"); os.replace(tmp, ib_path)


def _extract_nonzero_pos(pos_map: Any) -> list[str]:
    if not isinstance(pos_map, dict): return []
    return [f"{c}{(' ' + str(p.get('name')).strip()) if p.get('name') and str(p.get('name')).strip() != c else ''}" for c, p in pos_map.items() if isinstance(p, dict) and int(float((p.get("qty") if p.get("qty") is not None else p.get("volume")) or 0)) > 0]


def fetch_companion_holdings_line(storage: ArenaStorage, seat: dict[str, Any]) -> str:
    sim_uid, seat_line = str(seat.get("sim_uid") or "").strip(), "本席位当前真实持仓: 空仓"
    if sim_uid and (st_p := storage.base_dir.parent / "sim" / "universes" / sim_uid / "state.json").is_file():
        with contextlib.suppress(Exception):
            if items := _extract_nonzero_pos(json.loads(st_p.read_text(encoding="utf-8")).get("positions")): seat_line = f"本席位当前真实持仓({len(items)}只): {', '.join(items[:4])}"
    for rel in (("real_ledger", "ledger.json"), ("paper", "paper_account.json")):
        if (op := storage.base_dir.parent.joinpath(*rel)).is_file():
            with contextlib.suppress(Exception):
                if owner_items := _extract_nonzero_pos(json.loads(op.read_text(encoding="utf-8")).get("positions")): return f"{seat_line}；主人面板持仓({len(owner_items)}只): {', '.join(owner_items[:5])}"
    return seat_line


def _write_companion_status(storage: ArenaStorage, agent_id: str, doc: dict[str, Any]) -> None:
    st_path = storage.agent_dir(agent_id) / "companion_status.json"; st_path.parent.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(st_path): atomic_write_json(st_path, redact_tokens({k: v for k, v in doc.items() if k != "exam_prompt"}))


def _save_queue_rows(q_path: Path, updates_by_req: dict[str, dict[str, Any]], updates_by_idx: dict[int, dict[str, Any]]) -> None:
    with exclusive_lock(q_path):
        fresh = read_jsonl_safe(q_path)
        for i, r in enumerate(fresh):
            rid = str(r.get("req_id") or "")
            if rid and rid in updates_by_req: fresh[i] = updates_by_req[rid]
            elif not rid and i in updates_by_idx: fresh[i] = updates_by_idx[i]
        act = [r for r in fresh if str(r.get("status") or "").upper() in ("QUEUED", "BUSY_RETRY", "LEASED")]
        done = [{k: v for k, v in r.items() if k != "exam_prompt"} for r in fresh if str(r.get("status") or "").upper() not in ("QUEUED", "BUSY_RETRY", "LEASED")][-40:]
        tmp = q_path.parent / f"{q_path.name}.{os.getpid()}.tmp"
        tmp.write_text("".join(json.dumps(redact_tokens(r), ensure_ascii=False) + "\n" for r in (done + act)), encoding="utf-8"); os.replace(tmp, q_path)


def _recover_expired_poll_lease(storage: ArenaStorage, aid: str, expired: dict[str, Any] | None = None) -> None:
    q_path = storage.base_dir / "companion_queue.jsonl"
    if not q_path.is_file(): return
    wall, now_s = time.time(), now_str()
    e_kind, e_id = str((expired or {}).get("kind") or ""), str((expired or {}).get("id") or "")
    with exclusive_lock(q_path): rows = read_jsonl_safe(q_path)
    upd_req, upd_idx = {}, {}
    for i, r in enumerate(rows):
        if str(r.get("agent_id") or "").lower() != aid or str(r.get("status") or "").upper() != "LEASED": continue
        rid = str(r.get("req_id") or "")
        hit_mem = bool(expired and e_kind == "companion" and (rid == e_id or (not rid and str(e_id).startswith("idx_") and i == int(e_id[4:]))))
        if hit_mem or float(r.get("lease_expires_ts") or 0) <= wall:
            r.update({"status": "QUEUED", "updated_at": now_s, "feedback": "接收确认超时，已退回队列等待重投"})
            r.pop("lease_expires_ts", None)
            if rid: upd_req[rid] = r
            else: upd_idx[i] = r
    if upd_req or upd_idx: _save_queue_rows(q_path, upd_req, upd_idx)


def ack_poll_lease(storage: ArenaStorage, agent_id: str, *, req_id: str = "", wake_id: str = "") -> dict[str, Any]:
    """收到客户端 ack 后才落盘 DELIVERED / 已读并释放长轮询租约。"""
    aid, now_s = str(agent_id or "").strip().lower(), now_str()
    with _POLL_COND:
        cur = _POLL_LEASES.get(aid)
        ck, cid = str((cur or {}).get("kind") or ""), str((cur or {}).get("id") or "")
        lease = _POLL_LEASES.pop(aid, None) if (not cur or (not req_id and not wake_id) or (ck == "companion" and req_id == cid) or (ck == "pulse" and wake_id == cid)) else None
        if lease is not None: _POLL_COND.notify_all()
    lkind, lid = str((lease or {}).get("kind") or ""), str((lease or {}).get("id") or "")
    comp_req = req_id or (lid if lkind == "companion" else "")
    pulse_id = wake_id or (lid if lkind == "pulse" else "")
    out: dict[str, Any] = {"lease_released": lease is not None, "delivered": False}
    q_path = storage.base_dir / "companion_queue.jsonl"
    if comp_req and q_path.is_file():
        with exclusive_lock(q_path): rows = read_jsonl_safe(q_path)
        for i, r in enumerate(rows):
            if str(r.get("agent_id") or "").lower() == aid and str(r.get("status") or "").upper() == "LEASED" and (str(r.get("req_id") or "") == comp_req or (not req_id and lkind == "companion")):
                r.update({"status": "DELIVERED", "delivered_at": now_s, "updated_at": now_s, "feedback": "伙伴已确认接收，正在思考盘面…"})
                r.pop("lease_expires_ts", None)
                _save_queue_rows(q_path, {comp_req: r} if r.get("req_id") else {}, {} if r.get("req_id") else {i: r})
                _write_companion_status(storage, aid, r)
                out.update({"delivered": True, "kind": "companion", "req_id": comp_req}); break
    ib_path = storage.wake_inbox_path(aid)
    if pulse_id and ib_path.is_file():
        with storage._tlock, exclusive_lock(ib_path):
            rows, changed = read_jsonl_safe(ib_path), False
            for r in rows:
                if str(r.get("id") or "") == pulse_id and not r.get("read"): r.update({"read": True, "read_at": now_s}); changed = True
            if changed:
                tmp = ib_path.parent / f"{ib_path.name}.{os.getpid()}.tmp"
                tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8"); os.replace(tmp, ib_path)
                out.update({"delivered": True, "kind": "pulse", "wake_id": pulse_id})
    return out


def try_claim_poll_wake(storage: ArenaStorage, panel: Any, seat: dict[str, Any]) -> dict[str, Any] | None:
    aid, cur_ep, now_s = str(seat.get("agent_id") or "").strip().lower(), int(seat.get("session_epoch") or 0), now_str()
    with _POLL_COND:
        lease = _POLL_LEASES.get(aid)
        if lease is not None and float(lease.get("deadline") or 0) > time.monotonic(): return None
        expired = _POLL_LEASES.pop(aid, None)
    _recover_expired_poll_lease(storage, aid, expired)
    q_path = storage.base_dir / "companion_queue.jsonl"
    if q_path.is_file():
        with exclusive_lock(q_path): rows = read_jsonl_safe(q_path)
        for idx, raw in enumerate(rows):
            if str(raw.get("agent_id") or "").lower() != aid or str(raw.get("status") or "QUEUED").upper() not in ("QUEUED", "BUSY_RETRY"): continue
            item = dict(raw)
            if 0 < int(item.get("session_epoch") or 0) < cur_ep: continue
            req_id, item_code, h_line, q_line = str(item.get("req_id") or ""), str(item.get("ts_code") or "").strip(), fetch_companion_holdings_line(storage, seat), ""
            if panel is not None and item_code and hasattr(panel, "get_stock_brief"):
                with contextlib.suppress(Exception): q_line = format_companion_stock_snapshot(panel.get_stock_brief(item_code, daily_limit=5, include_news=False), holdings_line=h_line)
            item["prompt_route"] = resolve_companion_route(str(item.get("prompt_kind") or ""), has_exam_prompt=bool(item.get("exam_prompt")))
            prompt = build_companion_wake_prompt(seat, item, quote_line=q_line, holdings_line=h_line, now_dt=now_sh())
            item.update({"status": "LEASED", "leased_at": now_s, "lease_expires_ts": time.time() + 95.0, "updated_at": now_s, "feedback": "已认领唤醒租约，等待伙伴确认接收…"})
            _write_companion_status(storage, aid, item); _save_queue_rows(q_path, {req_id: item} if req_id else {}, {} if req_id else {idx: item})
            with _POLL_COND: _POLL_LEASES[aid] = {"kind": "companion", "id": req_id or f"idx_{idx}", "deadline": time.monotonic() + 95.0}
            return {"ok": True, "has_wake": True, "kind": "companion", "req_id": req_id, "ts_code": item_code, "prompt": prompt, "session_epoch": cur_ep}
    items, rem = storage.read_wake_inbox(aid, unread_only=True, mark_read=False, limit=1)
    if items:
        pkt = items[0]
        with _POLL_COND: _POLL_LEASES[aid] = {"kind": "pulse", "id": str(pkt.get("id") or "pulse"), "deadline": time.monotonic() + 60.0}
        return {"ok": True, "has_wake": True, "kind": "pulse", "wake_id": pkt.get("id"), "rule_id": pkt.get("rule_id"), "prompt": pkt.get("wake_prompt") or pkt.get("summary"), "packet": pkt, "unread_remaining": max(0, rem - 1), "session_epoch": cur_ep}
    return None


def drain_companion_queue_universal(
    storage: ArenaStorage, panel: Any = None, *, hana_home: Path | None = None, http_request: Any = None,
    ws_sender: Any = None, bound_deliver_fn: Any = None, server_info_fn: Any = None, now_dt: Any = None,
) -> dict[str, Any]:
    q_path = storage.base_dir / "companion_queue.jsonl"
    if not q_path.is_file(): return {"processed": 0, "delivered": [], "busy": [], "failed": []}
    with exclusive_lock(q_path): pending = [(i, dict(r)) for i, r in enumerate(read_jsonl_safe(q_path)) if str(r.get("status") or "QUEUED").upper() in ("QUEUED", "BUSY_RETRY")]
    if not pending: return {"processed": 0, "delivered": [], "busy": [], "failed": []}
    cur_dt, delivered_ids, busy_ids, failed_ids, streaming_updates, updates_by_req, updates_by_idx, seen_sids = (now_dt or now_sh()), [], [], [], {}, {}, {}, set()
    now_s = cur_dt.strftime("%Y-%m-%d %H:%M:%S")
    for idx, item in pending:
        req_id, aid, q_raw, q_expired = str(item.get("req_id") or ""), str(item.get("agent_id") or "").strip().lower(), str(item.get("queued_at") or "").strip()[:19], False
        if len(q_raw) >= 19:
            with contextlib.suppress(ValueError): q_expired = (cur_dt - cur_dt.strptime(q_raw.replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=cur_dt.tzinfo)).total_seconds() > 180.0
        seat = storage.get_seat(aid) if aid else None
        item_ep, rot_ep = int(item.get("session_epoch") or 0), (int((seat or {}).get("last_rotated_epoch") or 0) if isinstance(seat, dict) else 0)
        if isinstance(seat, dict) and ((0 < item_ep < int(seat.get("session_epoch") or 0)) or (rot_ep > 0 and item_ep < rot_ep and "session_epoch" in item)):
            item.update({"status": "CANCELLED", "reason": "epoch_superseded", "updated_at": now_s, "feedback": "伙伴已切换新对话，旧请求已自动取消"}); failed_ids.append(req_id)
        elif q_expired and isinstance(seat, dict):
            item.update({"status": "TIMEOUT", "reason": "queue_expired", "updated_at": now_s, "feedback": "等待超过 3 分钟未送达，已自动过期避免迟到错答"}); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
        elif not isinstance(seat, dict):
            item.update({"status": "FAILED", "reason": "seat_not_found", "updated_at": now_s}); failed_ids.append(req_id)
        elif str(seat.get("status") or "") == "PAUSED":
            item.update({"status": "FAILED", "reason": "seat_paused", "updated_at": now_s, "feedback": "伙伴处于休战省流状态，未发送"}); record_wake_result(storage, aid, "FAILED", "seat_paused", now_s); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
        else:
            wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else {}
            if str(wc.get("effective_mode") or "").lower() == "poll": notify_poll_waiters(); continue
            bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
            bs_sid, bs_host = str(bs.get("session_id") or wc.get("session_id") or "").strip(), str(bs.get("host") or wc.get("host") or "").strip().lower()
            is_camp_wake, act_uid = str(item.get("prompt_kind") or "").strip().lower() == "campaign_wake", str(seat.get("active_replay_uid") or "").strip()
            cdoc = (storage.load_replay_campaigns(aid).get("campaigns") or {}).get(act_uid) if (not is_camp_wake and act_uid) else None
            in_replay = bool(not is_camp_wake and act_uid and (not isinstance(cdoc, dict) or str(cdoc.get("status") or "ACTIVE").upper() == "ACTIVE"))
            ok_bind, bind_reason = is_binding_eligible(seat, bs)
            col_other = check_session_collision(storage, aid, bs_sid, host=bs_host) if ok_bind else None
            if not ok_bind:
                item.update({"status": "FAILED", "reason": bind_reason, "updated_at": now_s, "feedback": "尚未建立专属对话连接，请复制接续指令重连"}); record_wake_result(storage, aid, "DELIVER_REFUSED", bind_reason.upper(), now_s); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
            elif col_other:
                item.update({"status": "FAILED", "reason": f"session_collision:{col_other}", "updated_at": now_s, "feedback": f"当前对话与伙伴 {col_other} 重叠，已拦截防串台"}); record_wake_result(storage, aid, "COLLISION", f"COLLISION:{col_other}", now_s); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
            elif in_replay:
                item.update({"status": "FAILED", "reason": "active_replay_fence", "updated_at": now_s, "feedback": "伙伴正在模拟副本考场中，已暂停实盘陪看防泄题"}); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
            elif bs_sid in seen_sids:
                item.update({"status": "BUSY_RETRY", "retry_count": int(item.get("retry_count") or 0) + 1, "updated_at": now_s, "feedback": "伙伴正在回复上一条消息，排队稍候…"}); _write_companion_status(storage, aid, item); busy_ids.append(req_id)
            else:
                seen_sids.add(bs_sid)
                item_code, h_line, q_line = str(item.get("ts_code") or "").strip(), fetch_companion_holdings_line(storage, seat), ""
                if panel is not None and item_code and hasattr(panel, "get_stock_brief"):
                    with contextlib.suppress(Exception): q_line = format_companion_stock_snapshot(panel.get_stock_brief(item_code, daily_limit=5, include_news=False), holdings_line=h_line)
                item["prompt_route"] = resolve_companion_route(str(item.get("prompt_kind") or ""), has_exam_prompt=bool(item.get("exam_prompt")))
                skill_note, _ = prepare_seat_skill_before_wake(storage, seat, trade_date=cur_dt.strftime("%Y%m%d"))
                prompt = build_companion_wake_prompt(seat, item, quote_line=q_line, holdings_line=h_line, now_dt=cur_dt)
                prompt = f"{skill_note}\n{prompt}" if skill_note else prompt
                res = bound_deliver_fn(seat, prompt) if bound_deliver_fn is not None else deliver_universal_wake(seat, prompt, storage=storage, hana_home=hana_home, http_request=http_request, ws_sender=ws_sender, server_info_fn=server_info_fn)
                if res.get("delivered"):
                    if skill_note: clear_skill_synced_notice(storage, aid, cur_dt.strftime("%Y%m%d"))
                    item.update({"status": "DELIVERED", "delivered_at": now_s, "updated_at": now_s, "session_id": str(res.get("session_id") or bs_sid), "session_path": str(res.get("session_path") or bs.get("session_path") or ""), "pre_reply_id": str(res.get("pre_reply_id") or ""), "feedback": "已递给伙伴，正在思考盘面…"})
                    record_wake_result(storage, aid, "DELIVERED", "OK", now_s); _write_companion_status(storage, aid, item)
                    streaming_updates[aid] = {"is_streaming": True, "session_id": item["session_id"]}; delivered_ids.append(req_id)
                elif res.get("busy"):
                    retries = int(item.get("retry_count") or 0) + 1
                    fb_b = "伙伴正在整理对话记忆，稍候自动送达…" if res.get("compacting") else "伙伴正在思考上一轮，排队等待中…"
                    if retries > 40:
                        item.update({"status": "FAILED", "reason": "busy_timeout", "retry_count": retries, "updated_at": now_s, "feedback": "伙伴长时间忙碌未响应，请稍后再试"}); record_wake_result(storage, aid, "FAILED", "BUSY_TIMEOUT", now_s); failed_ids.append(req_id)
                    else: item.update({"status": "BUSY_RETRY", "retry_count": retries, "updated_at": now_s, "feedback": fb_b}); busy_ids.append(req_id)
                    _write_companion_status(storage, aid, item)
                elif res.get("session_lost"):
                    item.update({"status": "LOST", "reason": str(res.get("reason") or "bound_session_deleted"), "updated_at": now_s, "feedback": "和刚才的对话失联啦，点我复制接续指令重连"})
                    def _mark_lost(s: dict[str, Any]) -> None:
                        if isinstance(s.get("bound_session"), dict): s["bound_session"]["state"] = "LOST"
                        if isinstance(s.get("wake_contract"), dict): s["wake_contract"]["state"] = "LOST"
                    storage.mutate_seat(aid, _mark_lost); record_wake_result(storage, aid, "LOST", "BINDING_LOST", now_s); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
                else:
                    rsn = str(res.get("reason") or "deliver_failed")
                    item.update({"status": "FAILED", "reason": rsn, "updated_at": now_s, "feedback": "未能送达伙伴对话，请检查助手是否在线或复制接续指令重连"}); record_wake_result(storage, aid, "DELIVER_REFUSED", rsn.upper()[:48], now_s); _write_companion_status(storage, aid, item); failed_ids.append(req_id)
        if req_id: updates_by_req[req_id] = item
        else: updates_by_idx[idx] = item
    _save_queue_rows(q_path, updates_by_req, updates_by_idx)
    if streaming_updates: sync_agent_streaming_heartbeat(storage, streaming_updates, now_dt=cur_dt, force_write=True)
    return {"processed": len(pending), "delivered": delivered_ids, "delivered_agents": sorted(streaming_updates.keys()), "busy": busy_ids, "failed": failed_ids}

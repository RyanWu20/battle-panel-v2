# -*- coding: utf-8 -*-
"""tools/agent_arena/wake_probes.py · 外置 probes/*.json 声明式零幻觉会话发现、独立看盘房置备与多宿主状态探针。"""
from __future__ import annotations

import contextlib, copy, json, os, threading, time
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from tools.agent_arena.auth import ArenaValidationError
from tools.agent_arena.bind_policy import EMERGENCY_BLOCKED_HANA_AGENTS, is_binding_eligible
from tools.agent_arena.storage import now_str
from tools.agent_arena.wake_contract import bound_session_to_contract, extract_json_path, load_probe_specs, normalize_wake_contract, validate_wake_http_url, validate_wake_session_id

MAX_PROBE_RESP_BYTES = 4096
MAX_LIST_RESP_BYTES = 65536
_PROVISION_LOCK = threading.Lock()
_PROVISION_STATE: dict[str, dict[str, Any]] = {}


def reset_provision_cooldowns() -> None:
    with _PROVISION_LOCK: _PROVISION_STATE.clear()


def resolve_hana_home(hana_home: Path | None = None) -> Path:
    if hana_home is not None: return Path(hana_home).expanduser().resolve()
    raw = str(os.environ.get("HANA_HOME") or "").strip()
    return Path(raw).expanduser().resolve() if raw else (Path.home() / ".hanako").resolve()


def read_hana_server_info(hana_home: Path | None = None) -> dict[str, Any] | None:
    info_path = resolve_hana_home(hana_home) / "server-info.json"
    if not info_path.is_file(): return None
    try: doc = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    if not isinstance(doc, dict): return None
    port, tok = doc.get("port"), str(doc.get("token") or "").strip()
    if not isinstance(port, int) or port <= 0 or not tok: return None
    return {"port": port, "token": tok, "pid": doc.get("pid"), "base_url": f"http://127.0.0.1:{port}"}


def _read_file_tail(path_str: str, max_bytes: int = 98304) -> str:
    p = Path(path_str) if path_str else None
    if p is None or not p.is_file(): return ""
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            if size > max_bytes: f.seek(size - max_bytes)
            return f.read().decode("utf-8", errors="replace")
    except OSError: return ""


def safe_loopback_http(
    method: str, url: str, *, headers: dict[str, str] | None = None, json_body: Any = None,
    timeout: float = 5.0, max_bytes: int = MAX_PROBE_RESP_BYTES, http_request: Any = None, extra_blocked_ports: tuple[int, ...] = (),
) -> tuple[int, dict[str, Any] | list[Any] | None, str]:
    try: clean_url, _, _ = validate_wake_http_url(url, extra_blocked_ports=extra_blocked_ports)
    except ArenaValidationError as exc: return 0, None, exc.error_code
    try:
        if http_request is not None:
            kw: dict[str, Any] = {"timeout": timeout}
            if headers: kw["headers"] = headers
            if json_body is not None: kw["json"] = json_body
            resp = http_request(method.upper(), clean_url, **kw)
            code = int(getattr(resp, "status_code", 0))
            if 300 <= code < 400: return code, None, "redirect_rejected"
            data = resp.json() if hasattr(resp, "json") else None
            return code, data if isinstance(data, (dict, list)) else None, "ok"
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as cli:
            with cli.stream(method.upper(), clean_url, headers=headers, json=json_body) as resp:
                code = int(resp.status_code)
                if 300 <= code < 400: return code, None, "redirect_rejected"
                chunks, total = [], 0
                for chunk in resp.iter_bytes():
                    if take := chunk[: max(0, max_bytes - total)]: chunks.append(take); total += len(take)
                    if total >= max_bytes: break
                raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
                parsed = json.loads(raw) if raw and raw[0] in "{[" else None
                return code, parsed if isinstance(parsed, (dict, list)) else None, "ok"
    except Exception as exc:  # noqa: BLE001
        return 0, None, f"http_error:{type(exc).__name__}"


def _extract_thread_bot_identity(tdoc: dict[str, Any] | None) -> tuple[str, str]:
    if not isinstance(tdoc, dict): return "", ""
    meta = tdoc.get("metadata") if isinstance(tdoc.get("metadata"), dict) else {}
    for k in ("botDm", "personalRun"):
        if isinstance(sub := meta.get(k), dict):
            bid, slug = str(sub.get("botId") or "").strip(), str(sub.get("slug") or sub.get("botSlug") or "").strip()
            if bid or slug: return bid, slug
    return str(tdoc.get("botId") or "").strip(), str(tdoc.get("botSlug") or "").strip()


def _match_http_bot(bots: list[dict[str, Any]], *, agent_id: str, seat_name: str, seat: dict[str, Any] | None, thread_bot_id: str = "", thread_bot_slug: str = "", hit_dm_tid: str = "") -> dict[str, Any] | None:
    seat_slug = str((seat or {}).get("alma_bot_slug") or ((seat or {}).get("wake_contract") or {}).get("bot_slug") or "").strip().lower()
    aid_l, sname = str(agent_id or "").strip().lower(), str(seat_name or (seat or {}).get("name") or "").strip()
    for active, pred in (
        (bool(thread_bot_id), lambda b: str(b.get("id") or "") == thread_bot_id),
        (bool(thread_bot_slug), lambda b: str(b.get("slug") or "").lower() == thread_bot_slug.lower()),
        (bool(hit_dm_tid), lambda b: str(b.get("dmThreadId") or "") == hit_dm_tid),
        (bool(seat_slug), lambda b: str(b.get("slug") or "").lower() == seat_slug),
        (bool(aid_l), lambda b: str(b.get("slug") or "").lower() == aid_l),
        (bool(sname), lambda b: str(b.get("name") or "").strip() == sname),
    ):
        if active and (hit := next((b for b in bots if pred(b)), None)): return hit
    return None


def _build_http_bot_contract(spec: dict[str, Any], *, base_url: str, session_id: str, bot: dict[str, Any] | None, seat: dict[str, Any] | None, binding_source: str = "bind_tag") -> dict[str, Any]:
    host, hlabel = str(spec.get("host") or "http").strip().lower(), str(spec.get("host_label") or spec.get("host") or "HTTP")
    tr = spec.get("transport") if isinstance(spec.get("transport"), dict) else {}
    pr = copy.deepcopy(spec["probe"]) if isinstance(spec.get("probe"), dict) else {}
    if pr.get("url_template"): pr["url_template"] = str(pr["url_template"]).replace("{base_url}", base_url)
    hy = copy.deepcopy(spec["context_hygiene"]) if isinstance(spec.get("context_hygiene"), dict) else {}
    for hk in ("thread_url_template", "usage_url_template", "compact_url_template"):
        if hy.get(hk): hy[hk] = str(hy[hk]).replace("{base_url}", base_url)
    pv = copy.deepcopy(spec["provision"]) if isinstance(spec.get("provision"), dict) else {}
    slug, bname = str((bot or {}).get("slug") or "").strip(), str((bot or {}).get("name") or (bot or {}).get("slug") or hlabel).strip()
    return normalize_wake_contract({
        "mode": "http", "protocol": "http_json", "host": host, "host_label": hlabel, "agent_id": slug or host, "agent_name": bname,
        "bot_id": str((bot or {}).get("id") or "").strip(), "bot_slug": slug, "base_url": base_url, "session_id": validate_wake_session_id(session_id),
        "session_title": f"竞技场看盘·{str((seat or {}).get('name') or bname)}"[:60], "method": str(tr.get("method") or "POST"),
        "url_template": str(tr.get("url_template") or "{base_url}/api/threads/{session_id}/send").replace("{base_url}", base_url),
        "body_template": tr.get("body_template") or {"text": "{{prompt}}"}, "accepted_statuses": tr.get("accepted_statuses") or [200, 202],
        "busy_statuses": tr.get("busy_statuses") or [409], "lost_statuses": tr.get("lost_statuses") or [404],
        "probe": pr, "provision": pv, "context_hygiene": hy, "binding_source": binding_source, "auto_wake_enabled": True,
    }, seat=seat, trusted_internal=True)


def provision_isolated_watch_room(
    spec: dict[str, Any], *, base_url: str, agent_id: str, seat_name: str, bot: dict[str, Any],
    seat: dict[str, Any] | None = None, initial_task: str = "", reason: str = "initial", deleted_session_id: str = "", http_request: Any = None,
) -> dict[str, Any] | None:
    if not (slug := str(bot.get("slug") or "").strip()): return None
    prov = spec.get("provision") if isinstance(spec.get("provision"), dict) else {}
    cooldown_s, aid, sname = float(prov.get("cooldown_sec") or 60.0), str(agent_id or "").strip().lower(), str(seat_name or (seat or {}).get("name") or agent_id).strip()
    with _PROVISION_LOCK:
        now_m, st = time.monotonic(), _PROVISION_STATE.get(aid)
        if st is not None:
            if st.get("in_progress"): return None
            prev_tid = str(st.get("thread_id") or "")
            if (now_m - float(st.get("ts") or 0.0)) < cooldown_s and prev_tid and not (reason == "rebuild_404" and deleted_session_id == prev_tid):
                return _build_http_bot_contract(spec, base_url=base_url, session_id=prev_tid, bot=bot, seat=seat, binding_source="provisioned")
        _PROVISION_STATE[aid] = {"in_progress": True, "ts": now_m, "thread_id": ""}
    task_text = str(initial_task or "").strip() or f"【竞技场专属看盘房就位确认】席位「{sname}」（{aid}）已绑定本独立看盘会话（与主私聊物理隔离）。请仅回复一句简短就位确认，切勿在本会话再次执行任何报到或换绑终端命令。"
    title = str(prov.get("title_template") or "竞技场看盘·{seat_name}").replace("{seat_name}", sname)[:60]
    ask_url = f"{base_url.rstrip('/')}{str(prov.get('path_template') or '/api/bots/{bot_slug}/ask').replace('{bot_slug}', quote(slug))}"
    try:
        code, body, _ = safe_loopback_http("POST", ask_url, json_body={"title": title, "task": task_text}, timeout=12.0, max_bytes=MAX_PROBE_RESP_BYTES, http_request=http_request)
        new_tid = str(extract_json_path(body, str(prov.get("thread_id_path") or "run.threadId")) or (body or {}).get("threadId") or "").strip() if (code in (200, 201, 202) and isinstance(body, dict)) else ""
        if not new_tid or new_tid == str(bot.get("dmThreadId") or "").strip():
            with _PROVISION_LOCK: _PROVISION_STATE.pop(aid, None)
            return None
        with _PROVISION_LOCK: _PROVISION_STATE[aid] = {"in_progress": False, "ts": time.monotonic(), "thread_id": new_tid}
        return _build_http_bot_contract(spec, base_url=base_url, session_id=new_tid, bot=bot, seat=seat, binding_source="provisioned")
    except Exception:  # noqa: BLE001
        with _PROVISION_LOCK: _PROVISION_STATE.pop(aid, None)
        return None


def _probe_http_managed_session(
    spec: dict[str, Any], *, agent_id: str, seat_name: str, seat: dict[str, Any] | None,
    bind_tag: str, explicit_session_id: str, excluded: set[str], env_map: Mapping[str, str], host_hint: str, http_request: Any = None,
) -> dict[str, Any] | None:
    hs, env_keys = (spec.get("http_search") if isinstance(spec.get("http_search"), dict) else {}), [str(k) for k in (spec.get("env_keys") or [])]
    tid_key, url_key = next((k for k in env_keys if k.endswith("_ID")), "ALMA_THREAD_ID"), next((k for k in env_keys if k.endswith("_URL")), "ALMA_API_URL")
    base_url, env_tid = str(env_map.get(url_key) or spec.get("default_base_url") or "").strip().rstrip("/"), str(env_map.get(tid_key) or "").strip()
    if not base_url or (os.environ.get("PYTEST_CURRENT_TEST") and http_request is None and url_key not in env_map and not env_tid and not explicit_session_id): return None
    code_b, bots_doc, _ = safe_loopback_http("GET", f"{base_url}{str(hs.get('bots_path') or '/api/bots?all=1')}", timeout=2.5, max_bytes=MAX_LIST_RESP_BYTES, http_request=http_request)
    if code_b != 200 or not isinstance(bots_doc, (dict, list)): return None
    bots = [b for b in (bots_doc if isinstance(bots_doc, list) else (bots_doc.get("bots") or [])) if isinstance(b, dict) and b.get("slug")]
    if not bots: return None
    dm_ids, search_hit_tid = ({str(b.get("dmThreadId") or "").strip() for b in bots} - {""}), ""
    if bind_tag and not explicit_session_id and not env_tid:
        sp_tmpl = str(hs.get("search_threads_path") or "/api/search/threads?q={query}&limit=5")
        sc, sdoc, _ = safe_loopback_http("GET", f"{base_url}{sp_tmpl.replace('{query}', quote(f'ARENA-BIND:{bind_tag}'))}", timeout=2.5, max_bytes=MAX_LIST_RESP_BYTES, http_request=http_request)
        if sc == 200 and isinstance(sdoc, (dict, list)):
            s_rows = sdoc if isinstance(sdoc, list) else (sdoc.get("threads") or sdoc.get("items") or sdoc.get("results") or [])
            search_hit_tid = next((str(r.get("id") or r.get("threadId") or "").strip() for r in s_rows if isinstance(r, dict) and (r.get("id") or r.get("threadId"))), "")
    if not (explicit_session_id or env_tid or search_hit_tid or host_hint == str(spec.get("host") or "").lower()): return None
    td_tmpl, probe_tid, t_doc, t_bid, t_slug = str(hs.get("thread_detail_path") or "/api/threads/{thread_id}"), (explicit_session_id or env_tid or search_hit_tid), None, "", ""
    if probe_tid:
        tc, t_raw, _ = safe_loopback_http("GET", f"{base_url}{td_tmpl.replace('{thread_id}', quote(probe_tid))}", timeout=2.5, max_bytes=MAX_PROBE_RESP_BYTES, http_request=http_request)
        if tc == 200 and isinstance(t_raw, dict): t_doc = t_raw; t_bid, t_slug = _extract_thread_bot_identity(t_doc)
    caller_bid, caller_slug = "", ""
    if explicit_session_id and env_tid and env_tid != explicit_session_id:
        ec, e_raw, _ = safe_loopback_http("GET", f"{base_url}{td_tmpl.replace('{thread_id}', quote(env_tid))}", timeout=2.5, max_bytes=MAX_PROBE_RESP_BYTES, http_request=http_request)
        if ec == 200 and isinstance(e_raw, dict): caller_bid, caller_slug = _extract_thread_bot_identity(e_raw)
    if (bot := _match_http_bot(bots, agent_id=agent_id, seat_name=seat_name, seat=seat, thread_bot_id=caller_bid or t_bid, thread_bot_slug=caller_slug or t_slug, hit_dm_tid=env_tid or probe_tid)) is None:
        return None
    if explicit_session_id:
        if explicit_session_id in dm_ids or explicit_session_id == str(bot.get("dmThreadId") or ""):
            return provision_isolated_watch_room(spec, base_url=base_url, agent_id=agent_id, seat_name=seat_name, bot=bot, seat=seat, http_request=http_request)
        if t_doc is not None and explicit_session_id not in excluded and (not t_bid or t_bid == str(bot.get("id") or "")) and (not t_slug or t_slug.lower() == str(bot.get("slug") or "").lower()):
            return _build_http_bot_contract(spec, base_url=base_url, session_id=explicit_session_id, bot=bot, seat=seat, binding_source="bind_tag")
    cand = env_tid or search_hit_tid
    if cand and cand not in dm_ids and cand != str(bot.get("dmThreadId") or "") and cand not in excluded and t_doc is not None and (not t_bid or t_bid == str(bot.get("id") or "")):
        return _build_http_bot_contract(spec, base_url=base_url, session_id=cand, bot=bot, seat=seat, binding_source="bind_tag")
    return provision_isolated_watch_room(spec, base_url=base_url, agent_id=agent_id, seat_name=seat_name, bot=bot, seat=seat, http_request=http_request)


def _scan_jsonl_dir(root: Path, exact_needle: str, excluded: set[str], max_files: int = 20) -> Path | None:
    if not exact_needle or not root.is_dir(): return None
    try: files = sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:max_files]
    except OSError: return None
    return next((fp for fp in files if fp.stem not in excluded and exact_needle in _read_file_tail(str(fp))), None)


def discover_calling_session_contract(
    agent_id: str, seat_name: str = "", *, seat: dict[str, Any] | None = None, bind_tag: str = "",
    caller_cwd: str = "", explicit_session_id: str = "", host_hint: str = "",
    caller_env: Mapping[str, str] | None = None, exclude_session_ids: set[str] | None = None,
    hana_home: Path | None = None, claude_home: Path | None = None, codex_home: Path | None = None,
    http_get: Any = None, http_request: Any = None, server_info_fn: Any = None,
) -> dict[str, Any] | None:
    in_pytest = bool(os.environ.get("PYTEST_CURRENT_TEST"))
    env_map = dict(caller_env) if caller_env is not None else ({} if in_pytest else dict(os.environ))
    btag = str(bind_tag or "").strip()
    exact_needle = f"ARENA-BIND:{btag}" if btag else ""
    excluded = {str(x).strip() for x in (exclude_session_ids or set()) if str(x).strip()}
    req_fn = http_request or (lambda m, u, **kw: http_get(u, **kw) if (m == "GET" and http_get) else None) if (http_request or http_get) else None
    home_overrides = {"claude_code": claude_home, "codex": codex_home}

    for spec in load_probe_specs():
        host = str(spec.get("host") or "").strip().lower()
        if isinstance(spec.get("http_search"), dict) and isinstance(spec.get("provision"), dict):
            if (hit_c := _probe_http_managed_session(spec, agent_id=agent_id, seat_name=seat_name, seat=seat, bind_tag=btag, explicit_session_id=str(explicit_session_id or "").strip(), excluded=excluded, env_map=env_map, host_hint=str(host_hint or "").strip().lower(), http_request=http_request)) is not None:
                return hit_c
            continue
        if not exact_needle: continue
        if spec.get("server_info_file"):
            if (in_pytest and hana_home is None and req_fn is None) or not (info := (server_info_fn or read_hana_server_info)(hana_home)): continue
            code, body, _ = safe_loopback_http("GET", f"{info['base_url']}/api/sessions?namespace=all", headers={"Authorization": f"Bearer {info['token']}"}, timeout=6.0, max_bytes=MAX_LIST_RESP_BYTES * 4, http_request=req_fn)
            raw = body if isinstance(body, list) else (body.get("sessions") if isinstance(body, dict) else [])
            rows = sorted([s for s in (raw if code == 200 else []) if isinstance(s, dict) and not s.get("deletedAt") and s.get("sessionId") and str(s.get("agentId") or "").strip().lower() not in EMERGENCY_BLOCKED_HANA_AGENTS], key=lambda s: str(s.get("modified") or s.get("updatedAt") or ""), reverse=True)
            hit_s = next((s for s in rows if str(s.get("sessionId")) not in excluded and exact_needle in str(s.get("firstMessage") or "")), None) or next((s for s in rows[:25] if str(s.get("sessionId")) not in excluded and exact_needle in _read_file_tail(str(s.get("path") or ""), 65536)), None)
            if hit_s is not None:
                haid = str(hit_s.get("agentId") or "").strip()
                return normalize_wake_contract({"mode": "http", "protocol": "hana_ws", "host": host, "host_label": str(spec.get("host_label") or "HANA"), "agent_id": haid, "agent_name": str(hit_s.get("agentName") or haid).strip(), "session_id": str(hit_s.get("sessionId") or "").strip(), "session_path": str(hit_s.get("path") or "").strip(), "session_title": str(hit_s.get("title") or "")[:60], "cwd": str(hit_s.get("cwd") or "").strip(), "binding_source": "bind_tag", "auto_wake_enabled": True, "bound_at": now_str()}, seat=seat, trusted_internal=True)
            continue
        if isinstance(spec.get("jsonl_scan"), dict):
            ov_root = home_overrides.get(host)
            if in_pytest and ov_root is None: continue
            root = Path(ov_root) if ov_root is not None else Path(str(spec["jsonl_scan"].get("root") or "")).expanduser()
            if (hit_fp := _scan_jsonl_dir(root, exact_needle, excluded, max_files=int(spec["jsonl_scan"].get("max_files") or 20))) is not None:
                tr = spec.get("transport") if isinstance(spec.get("transport"), dict) else {}
                return normalize_wake_contract({"mode": "cli", "driver_id": str(tr.get("driver_id") or host), "host": host, "host_label": str(spec.get("host_label") or host), "agent_id": host, "agent_name": str(spec.get("host_label") or host), "session_id": hit_fp.stem, "session_path": str(hit_fp), "cwd": str(caller_cwd or (hit_fp.parent if spec["jsonl_scan"].get("cwd_from_parent") or host == "claude_code" else os.getcwd())), "binding_source": "bind_tag", "auto_wake_enabled": True, "bound_at": now_str()}, seat=seat, trusted_internal=True)
    return None


def query_contract_probe(contract: dict[str, Any], *, http_request: Any = None) -> dict[str, Any]:
    probe = contract.get("probe") if isinstance(contract.get("probe"), dict) else None
    sid, base_url = str(contract.get("session_id") or "").strip(), str(contract.get("base_url") or "").strip()
    if not isinstance(probe, dict) or not probe.get("url_template") or not sid: return {"supported": False}
    code, doc, reason = safe_loopback_http("GET", str(probe["url_template"]).replace("{base_url}", base_url).replace("{session_id}", quote(sid)), timeout=3.5, max_bytes=MAX_PROBE_RESP_BYTES, http_request=http_request)
    if code == 404: return {"supported": True, "status_code": 404, "session_lost": True, "busy": False}
    if code != 200 or not isinstance(doc, dict): return {"supported": True, "status_code": code, "error": reason, "busy": False}
    busy, state_v = bool(extract_json_path(doc, str(probe.get("busy_path") or "busy"))), str(extract_json_path(doc, str(probe.get("state_path") or "state")) or "").strip().lower()
    done_set = {str(x).lower() for x in (probe.get("done_states") or ["done", "idle", "completed"])}
    return {"supported": True, "status_code": 200, "busy": busy, "is_done": (not busy) and (not state_v or state_v in done_set), "state": state_v, "reply_id": str(extract_json_path(doc, str(probe.get("reply_id_path") or "reply.messageId")) or "").strip(), "reply_text": str(extract_json_path(doc, str(probe.get("reply_text_path") or "reply.text")) or "")}


def probe_all_seats_streaming(seats: list[dict[str, Any]], *, hana_home: Path | None = None, http_get: Any = None, http_request: Any = None, server_info_fn: Any = None) -> dict[str, dict[str, Any]]:
    out, hana_seats = {}, []
    req_fn = http_request or (lambda m, u, **kw: http_get(u, **kw) if (m == "GET" and http_get) else None) if (http_request or http_get) else None
    for s in seats or []:
        if not isinstance(s, dict) or str(s.get("status") or "") == "PAUSED": continue
        aid, bs = str(s.get("agent_id") or "").strip().lower(), (s.get("bound_session") if isinstance(s.get("bound_session"), dict) else None)
        if not aid or not is_binding_eligible(s, bs)[0]: continue
        wc = bound_session_to_contract(bs, seat=s)
        sid = str(wc.get("session_id") or "").strip()
        if not sid or str(wc.get("state") or "BOUND").upper() == "LOST": continue
        if str(wc.get("protocol") or "") == "hana_ws": hana_seats.append((aid, sid))
        elif isinstance(wc.get("probe"), dict) and wc["probe"].get("url_template"):
            if os.environ.get("PYTEST_CURRENT_TEST") and req_fn is None and str(wc.get("port") or "") == "23001": continue
            pr = query_contract_probe(wc, http_request=req_fn)
            if pr.get("supported") and pr.get("status_code") in (200, 404):
                has_prov = isinstance(wc.get("provision"), dict) and bool(wc["provision"].get("path_template"))
                out[aid] = {"is_streaming": bool(pr.get("busy")), "session_lost": bool(pr.get("session_lost") and not has_prov), "session_id": sid, "is_done": bool(pr.get("is_done")), "reply_id": str(pr.get("reply_id") or ""), "reply_text": str(pr.get("reply_text") or "")}
    if hana_seats and (info := (server_info_fn or read_hana_server_info)(hana_home)):
        with contextlib.suppress(Exception):
            code, body, _ = safe_loopback_http("GET", f"{info['base_url']}/api/sessions?namespace=all", headers={"Authorization": f"Bearer {info['token']}"}, timeout=4.0, max_bytes=MAX_LIST_RESP_BYTES * 4, http_request=req_fn)
            raw = body if isinstance(body, list) else (body.get("sessions") if isinstance(body, dict) else [])
            by_sid = {str(it["sessionId"]): it for it in (raw if code == 200 else []) if isinstance(it, dict) and it.get("sessionId")}
            for aid, sid in hana_seats:
                hit = by_sid.get(sid)
                if hit is None or hit.get("deletedAt"): out[aid] = {"is_streaming": False, "session_lost": True, "session_id": sid}
                elif str(hit.get("agentId") or "").strip().lower() in EMERGENCY_BLOCKED_HANA_AGENTS: out[aid] = {"is_streaming": False, "blocked": True, "session_id": sid}
                else: out[aid] = {"is_streaming": bool(hit.get("isStreaming")), "session_lost": False, "session_id": sid, "session_path": str(hit.get("path") or "").strip()}
    return out

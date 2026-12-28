# -*- coding: utf-8 -*-
"""tools/agent_arena/wake_contract.py · UniversalWakeContract v1 归一化、回环端口门卫、CLI 模板清洗与兼容视图映射。"""
from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Collection, Mapping
from urllib.parse import urlparse

from tools.agent_arena.auth import ArenaValidationError
from tools.agent_arena.storage import now_str

BLOCKED_WAKE_PORTS: frozenset[int] = frozenset({8810, 8819, 8787, 10808, 10809})
VALID_CONTRACT_MODES: tuple[str, ...] = ("http", "cli", "poll", "inbox")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
FORBIDDEN_CLIENT_CLI_KEYS: frozenset[str] = frozenset({
    "argv", "command", "cmd", "executable", "bin", "shell", "script", "args",
})
STRIPPED_SUBPROCESS_ENV_KEYS: frozenset[str] = frozenset({
    "PYTHONPATH", "PYTHONSTARTUP", "NODE_OPTIONS", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES",
})
DEFAULT_PROBES_DIR = Path(__file__).resolve().parent / "probes"
_PROBE_CACHE: tuple[str, list[dict[str, Any]]] | None = None


def load_probe_specs(probes_dir: Path | None = None) -> list[dict[str, Any]]:
    global _PROBE_CACHE  # noqa: PLW0603
    pdir = (probes_dir or DEFAULT_PROBES_DIR).resolve()
    key = str(pdir)
    if _PROBE_CACHE is not None and _PROBE_CACHE[0] == key:
        return copy.deepcopy(_PROBE_CACHE[1])
    specs: list[dict[str, Any]] = []
    if pdir.is_dir():
        for fp in sorted(pdir.glob("*.json")):
            try:
                doc = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(doc, dict) and doc.get("host"):
                    specs.append(doc)
            except (OSError, ValueError):
                continue
    specs.sort(key=lambda d: int(d.get("priority") or 100))
    _PROBE_CACHE = (key, specs)
    return copy.deepcopy(specs)


def get_preset_cli_drivers(probes_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    drivers: dict[str, dict[str, Any]] = {}
    for spec in load_probe_specs(probes_dir):
        host = str(spec.get("host") or "").strip().lower()
        hlabel = str(spec.get("host_label") or host)
        for blk in (spec.get("transport"), spec.get("cli_driver")):
            if isinstance(blk, dict) and blk.get("driver_id") and blk.get("bin"):
                did = str(blk["driver_id"]).strip().lower()
                drivers[did] = {
                    "driver_id": did, "host": host, "host_label": hlabel,
                    "bin": str(blk["bin"]).strip(), "args_template": [str(x) for x in (blk.get("args_template") or [])],
                }
    return drivers


def get_known_probe_ports(probes_dir: Path | None = None) -> frozenset[int]:
    ports: set[int] = set()
    for spec in load_probe_specs(probes_dir):
        for p in spec.get("known_ports") or []:
            try:
                ports.add(int(p))
            except (TypeError, ValueError):
                continue
    return frozenset(ports - BLOCKED_WAKE_PORTS)


def validate_wake_session_id(raw_sid: Any, *, allow_empty: bool = False) -> str:
    sid = str(raw_sid or "").strip()
    if not sid:
        if allow_empty:
            return ""
        raise ArenaValidationError("缺少唤醒 session_id", error_code="invalid_wake_session_id")
    if ".." in sid or sid.startswith("-") or not SESSION_ID_RE.fullmatch(sid):
        raise ArenaValidationError(f"安全拦截：非法 session_id 格式 {sid[:32]!r}", error_code="invalid_wake_session_id")
    return sid


def validate_wake_http_url(raw_url: Any, *, extra_blocked_ports: Collection[int] = ()) -> tuple[str, str, int]:
    url_s = str(raw_url or "").strip()
    if not url_s or "\\" in url_s or re.match(r"^[A-Za-z]:", url_s):
        raise ArenaValidationError("唤醒地址仅支持 http://127.0.0.1:<端口>/...", error_code="non_loopback_rejected")
    parsed = urlparse(url_s)
    if parsed.scheme != "http" or parsed.username is not None or parsed.password is not None or "@" in (parsed.netloc or ""):
        raise ArenaValidationError("唤醒地址仅允许无凭据的 http://127.0.0.1 字面量协议", error_code="non_loopback_rejected")
    host = parsed.hostname or ""
    if host != "127.0.0.1":
        raise ArenaValidationError("唤醒地址仅允许 127.0.0.1 字面量 IPv4 回环", error_code="non_loopback_rejected")
    try:
        ip_obj, port = ipaddress.ip_address(host), parsed.port
    except ValueError:
        raise ArenaValidationError("唤醒地址 IP 或端口格式非法", error_code="non_loopback_rejected") from None
    if ip_obj != ipaddress.IPv4Address("127.0.0.1") or port is None or not (1024 <= int(port) <= 65535):
        raise ArenaValidationError("唤醒地址必须显式声明 1024~65535 本地端口", error_code="non_loopback_rejected")
    if int(port) in (set(BLOCKED_WAKE_PORTS) | {int(p) for p in extra_blocked_ports if p}):
        raise ArenaValidationError(f"安全拦截：端口 {port} 属于受保护的基础设施或代理黑名单", error_code="unsafe_wake_port")
    return url_s, f"http://127.0.0.1:{int(port)}", int(port)


def compute_wake_approval_fingerprint(agent_id: str, token_hash: str, url_origin: str) -> str:
    raw = f"{str(agent_id or '').strip().lower()}|{str(token_hash or '').strip()}|{str(url_origin or '').strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def build_sanitized_cli_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    src = dict(os.environ if base_env is None else base_env)
    upper_strip = {x.upper() for x in STRIPPED_SUBPROCESS_ENV_KEYS}
    return {k: v for k, v in src.items() if k not in STRIPPED_SUBPROCESS_ENV_KEYS and k.upper() not in upper_strip}


def expand_preset_cli_argv(
    driver_id: str, session_id: str, prompt: str, *, which_fn: Any = None, probes_dir: Path | None = None,
) -> tuple[list[str] | None, str]:
    did = str(driver_id or "").strip().lower()
    drv = get_preset_cli_drivers(probes_dir).get(did)
    if drv is None:
        return None, f"unknown_cli_driver:{did}"
    sid = validate_wake_session_id(session_id)
    exe = (which_fn or shutil.which)(drv["bin"])
    if not exe:
        return None, f"{drv['bin']}_cli_not_found"
    return [exe] + [p.replace("{session_id}", sid).replace("{prompt}", str(prompt or "")) for p in drv["args_template"]], "ok"


def extract_json_path(doc: Any, dotted_path: str) -> Any:
    cur = doc
    for seg in (str(dotted_path).split(".") if dotted_path else ()):
        if not (isinstance(cur, dict) and seg in cur):
            return None
        cur = cur[seg]
    return cur


def render_json_template(tmpl: Any, mapping: Mapping[str, str]) -> Any:
    if isinstance(tmpl, str):
        out = tmpl
        for k, v in mapping.items():
            out = out.replace(f"{{{{{k}}}}}", str(v)).replace(f"{{{k}}}", str(v))
        return out
    if isinstance(tmpl, dict):
        return {str(k): render_json_template(v, mapping) for k, v in tmpl.items()}
    return [render_json_template(v, mapping) for v in tmpl] if isinstance(tmpl, list) else tmpl


def normalize_wake_contract(
    raw: dict[str, Any] | None, *, seat: dict[str, Any] | None = None, trusted_internal: bool = False,
    extra_blocked_ports: Collection[int] = (), trusted_ports: Collection[int] | None = None,
    epoch: int | None = None, probes_dir: Path | None = None,
) -> dict[str, Any]:
    seat_d = seat if isinstance(seat, dict) else {}
    eff_ep = int(epoch if epoch is not None else (seat_d.get("session_epoch") or 0))
    ts = now_str()
    if not isinstance(raw, dict) or not raw:
        return {"version": 1, "mode": "inbox", "effective_mode": "inbox", "approval_state": "APPROVED", "state": "INBOX", "epoch": eff_ep, "updated_at": ts}
    if not trusted_internal:
        if bad_keys := sorted(FORBIDDEN_CLIENT_CLI_KEYS & {str(k).strip().lower() for k in raw.keys()}):
            raise ArenaValidationError(f"安全拦截：禁止通过 HTTP 注入裸 CLI 参数 {bad_keys}", error_code="cli_raw_argv_forbidden")
        if str(raw.get("protocol") or "").strip().lower() == "hana_ws":
            raise ArenaValidationError("安全拦截：禁止外部伪造内部 hana_ws 凭证协议", error_code="internal_protocol_forbidden")
    raw_mode = str(raw.get("mode") or "inbox").strip().lower()
    raw_mode = "inbox" if raw_mode == "inbox_only" else raw_mode
    if raw_mode not in VALID_CONTRACT_MODES:
        raise ArenaValidationError(f"不支持的唤醒模式: {raw_mode!r}", error_code="invalid_wake_mode")
    sid = validate_wake_session_id(raw.get("session_id"), allow_empty=(raw_mode in ("inbox", "poll", "http")))
    host = str(raw.get("host") or raw_mode).strip().lower()[:32]
    host_label = str(raw.get("host_label") or host or "本机助手").strip()[:48]
    # 外部显式契约绝不继承客户端自报/默认的 bind_tag 信任，统一标记未核验来源。
    bind_src = str(raw.get("binding_source") or "bind_tag").strip().lower() if trusted_internal else "external_explicit"

    if raw_mode in ("inbox", "poll"):
        return {
            "version": 1, "mode": raw_mode, "effective_mode": raw_mode, "host": host, "host_label": host_label,
            "session_id": sid, "approval_state": "APPROVED", "state": "POLLING" if raw_mode == "poll" else "INBOX",
            "binding_source": bind_src, "auto_wake_enabled": raw_mode == "poll",
            "last_poll_at": str(raw.get("last_poll_at") or ""), "epoch": eff_ep, "updated_at": ts,
        }
    if raw_mode == "cli":
        did = str(raw.get("driver_id") or host).strip().lower()
        drivers = get_preset_cli_drivers(probes_dir)
        if did not in drivers:
            raise ArenaValidationError(f"未知的预置 CLI 驱动: {did!r}", error_code="invalid_cli_driver")
        sid, drv = validate_wake_session_id(raw.get("session_id"), allow_empty=False), drivers[did]
        cli_ok = bool(trusted_internal)
        return {
            "version": 1, "mode": "cli", "effective_mode": "cli" if cli_ok else "inbox", "driver_id": did,
            "host": str(raw.get("host") or drv["host"]), "host_label": str(raw.get("host_label") or drv["host_label"]),
            "agent_id": str(raw.get("agent_id") or drv["host"]), "agent_name": str(raw.get("agent_name") or drv["host_label"]),
            "session_id": sid, "session_path": str(raw.get("session_path") or "").strip(), "cwd": str(raw.get("cwd") or "").strip(),
            "approval_state": "APPROVED" if cli_ok else "PENDING_APPROVAL", "state": "BOUND" if cli_ok else "PENDING_APPROVAL",
            "pending_origin": "", "binding_source": "bind_tag" if cli_ok else bind_src,
            "auto_wake_enabled": bool(raw.get("auto_wake_enabled", True)) and cli_ok,
            "epoch": eff_ep, "bound_at": str(raw.get("bound_at") or ts), "updated_at": ts,
        }
    if str(raw.get("protocol") or "http_json").strip().lower() == "hana_ws" and trusted_internal:
        sid = validate_wake_session_id(raw.get("session_id"), allow_empty=False)
        return {
            "version": 1, "mode": "http", "effective_mode": "http", "protocol": "hana_ws", "host": "hana", "host_label": "HANA",
            "agent_id": str(raw.get("agent_id") or "").strip(), "agent_name": str(raw.get("agent_name") or "").strip(),
            "session_id": sid, "session_path": str(raw.get("session_path") or "").strip(),
            "session_title": str(raw.get("session_title") or "")[:60], "cwd": str(raw.get("cwd") or "").strip(),
            "approval_state": "APPROVED", "state": str(raw.get("state") or "BOUND").upper(), "binding_source": bind_src,
            "auto_wake_enabled": bool(raw.get("auto_wake_enabled", True)), "epoch": eff_ep, "bound_at": str(raw.get("bound_at") or ts), "updated_at": ts,
        }

    raw_url = str(raw.get("url_template") or raw.get("url") or raw.get("wake_url") or "").strip()
    _, origin, port = validate_wake_http_url(raw_url.replace("{session_id}", sid or "s").replace("{{session_id}}", sid or "s"), extra_blocked_ports=extra_blocked_ports)
    # 外部显式 HTTP 契约不再因端口属于常见探针白名单(如 23001)而自动批准，须人工批准或内部显式可信端口。
    allow_ports = set(trusted_ports or ()) if not trusted_internal else (set(get_known_probe_ports(probes_dir)) | set(trusted_ports or ()))
    exp_fp = compute_wake_approval_fingerprint(str(seat_d.get("agent_id") or ""), str(seat_d.get("token_hash") or ""), origin)
    approved = bool(trusted_internal or (port in allow_ports) or (seat_d.get("approved_wake_fingerprint") and seat_d.get("approved_wake_fingerprint") == exp_fp))
    if not trusted_internal and approved:
        bind_src = "manual"
    probe_cfg = raw.get("probe") if isinstance(raw.get("probe"), dict) else None
    if isinstance(probe_cfg, dict) and probe_cfg.get("url_template"):
        validate_wake_http_url(str(probe_cfg["url_template"]).replace("{session_id}", sid or "s").replace("{base_url}", origin), extra_blocked_ports=extra_blocked_ports)
    out_c: dict[str, Any] = {
        "version": 1, "mode": "http", "requested_mode": "http", "effective_mode": "http" if approved else "inbox",
        "protocol": "http_json", "host": host, "host_label": host_label,
        "agent_id": str(raw.get("agent_id") or host), "agent_name": str(raw.get("agent_name") or host_label),
        "bot_id": str(raw.get("bot_id") or ""), "bot_slug": str(raw.get("bot_slug") or ""),
        "base_url": origin, "port": port, "url_origin": origin, "session_id": sid or f"http_{port}",
        "session_path": str(raw.get("session_path") or "").strip(), "session_title": str(raw.get("session_title") or "")[:60],
        "method": str(raw.get("method") or "POST").upper(), "url_template": raw_url,
        "body_template": copy.deepcopy(raw.get("body_template") if raw.get("body_template") is not None else {"text": "{{prompt}}"}),
        "accepted_statuses": [int(x) for x in (raw.get("accepted_statuses") or [200, 202, 204])],
        "busy_statuses": [int(x) for x in (raw.get("busy_statuses") or [409])],
        "lost_statuses": [int(x) for x in (raw.get("lost_statuses") or [404])],
        "approval_state": "APPROVED" if approved else "PENDING_APPROVAL", "pending_origin": "" if approved else origin,
        "state": str(raw.get("state") or ("BOUND" if approved else "PENDING_APPROVAL")).upper(),
        "binding_source": bind_src, "auto_wake_enabled": bool(raw.get("auto_wake_enabled", True)),
        "epoch": eff_ep, "bound_at": str(raw.get("bound_at") or ts), "updated_at": ts,
    }
    if isinstance(probe_cfg, dict):
        out_c["probe"] = copy.deepcopy(probe_cfg)
    if trusted_internal:
        for k in ("provision", "context_hygiene"):
            if isinstance(raw.get(k), dict):
                out_c[k] = copy.deepcopy(raw[k])
    return out_c


def contract_to_bound_session(contract: dict[str, Any] | None, *, epoch: int = 0) -> dict[str, Any] | None:
    if not isinstance(contract, dict):
        return None
    eff_mode = str(contract.get("effective_mode") or contract.get("mode") or "inbox").lower()
    st_up = str(contract.get("state") or "").upper()
    if st_up != "LOST" and (eff_mode not in ("http", "cli") or contract.get("approval_state") == "PENDING_APPROVAL"):
        return None
    sid = str(contract.get("session_id") or "").strip()
    if not sid and st_up != "LOST":
        return None
    return {
        "host": str(contract.get("host") or ""), "host_label": str(contract.get("host_label") or ""),
        "agent_id": str(contract.get("agent_id") or ""), "agent_name": str(contract.get("agent_name") or ""),
        "session_id": sid, "session_path": str(contract.get("session_path") or ""),
        "session_title": str(contract.get("session_title") or ""), "cwd": str(contract.get("cwd") or ""),
        "state": "LOST" if st_up == "LOST" else "BOUND", "binding_source": str(contract.get("binding_source") or "legacy_unverified"),
        "auto_wake_enabled": bool(contract.get("auto_wake_enabled", True)), "epoch": int(contract.get("epoch") or epoch),
        "mode": eff_mode, "bound_at": str(contract.get("bound_at") or contract.get("updated_at") or now_str()),
    }


def bound_session_to_contract(bound: dict[str, Any] | None, *, seat: dict[str, Any] | None = None) -> dict[str, Any]:
    seat_d = seat if isinstance(seat, dict) else {}
    if isinstance(seat_d.get("wake_contract"), dict) and seat_d["wake_contract"].get("mode"):
        return copy.deepcopy(seat_d["wake_contract"])
    if not isinstance(bound, dict) or not str(bound.get("session_id") or "").strip():
        return {"version": 1, "mode": "inbox", "effective_mode": "inbox", "approval_state": "APPROVED", "state": "INBOX", "epoch": int(seat_d.get("session_epoch") or 0)}
    host = str(bound.get("host") or "").strip().lower()
    if host == "hana":
        return normalize_wake_contract({**bound, "mode": "http", "protocol": "hana_ws"}, seat=seat_d, trusted_internal=True)
    if host in get_preset_cli_drivers():
        return normalize_wake_contract({**bound, "mode": "cli", "driver_id": host}, seat=seat_d, trusted_internal=True)
    return {"version": 1, "mode": "unsupported", "effective_mode": "unsupported", "host": host, "session_id": str(bound.get("session_id") or ""), "state": str(bound.get("state") or "BOUND")}

# -*- coding: utf-8 -*-
"""tools/agent_bridge/hosts.py · 零 Token 毫秒级宿主嗅探、动态注册融合、偏好持久化与无静默降级选路。"""
from __future__ import annotations

import json, os, shutil, time
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping

import httpx

from tools.agent_bridge._common import (
    AgentBridgeError, atomic_write_json, is_pid_alive, now_iso, redact_text,
    resolve_out_dir, resolve_portable_root, to_posix_path,
)
from tools.agent_bridge.registry import (
    WEB_DEFAULT_AGENT_KEY, agent_record_to_host_entry, is_valid_agent_key,
    load_registry, resolve_and_sanitize_cli_bin, set_registry_active_key,
)

HANA_PROBE_TIMEOUT_S = 6.0

HOST_PRIORITY: tuple[str, ...] = ("hana", "alma", "claude_code", "codex", "gemini_cli", "workbuddy", "web_ai")

HOST_SPECS: Mapping[str, Mapping[str, Any]] = MappingProxyType({
    "hana": MappingProxyType({
        "id": "hana", "tier": 1, "call_mode": "hana", "label": "HANA",
        "description": "本机 HANA 后台无头会话（自动派发与轮询）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": True}),
        "cli_bins": (), "cred_rel": (),
    }),
    "alma": MappingProxyType({
        "id": "alma", "tier": 1, "call_mode": "alma", "label": "Alma 专家",
        "description": "本机 Alma 绑定金融专家 Bot（每次强制新开独立无头会话）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": True}),
        "cli_bins": (), "cred_rel": (),
    }),
    "claude_code": MappingProxyType({
        "id": "claude_code", "tier": 1, "call_mode": "cli", "label": "Claude Code",
        "description": "本机 Claude Code CLI（订阅制 stdin 无头执行）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": True}),
        "cli_bins": ("claude",), "cred_rel": (".claude/.credentials.json",),
    }),
    "codex": MappingProxyType({
        "id": "codex", "tier": 1, "call_mode": "cli", "label": "Codex",
        "description": "本机 Codex CLI（订阅制 stdin 沙箱执行）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": True}),
        "cli_bins": ("codex",), "cred_rel": (".codex/auth.json",),
    }),
    "gemini_cli": MappingProxyType({
        "id": "gemini_cli", "tier": 1, "call_mode": "cli", "label": "Gemini CLI",
        "description": "本机 Gemini CLI（订阅制 stdin 无头执行）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": False}),
        "cli_bins": ("gemini",), "cred_rel": (".gemini/oauth_creds.json",),
    }),
    "workbuddy": MappingProxyType({
        "id": "workbuddy", "tier": 2, "call_mode": "file-semi-auto", "label": "Workbuddy / Cursor",
        "description": "本地文件半自动（复制短指令执行，落盘自动提交）",
        "capabilities": MappingProxyType({"fs_local": True, "exec_local": True, "headless_spawn": False, "session_wake": False}),
        "cli_bins": (), "cred_rel": (),
    }),
    "web_ai": MappingProxyType({
        "id": "web_ai", "tier": 3, "call_mode": "clipboard", "label": "网页端 / 剪贴板",
        "description": "纯剪贴板闭环（带防串台信封，粘贴后自动校验落盘）",
        "capabilities": MappingProxyType({"fs_local": False, "exec_local": False, "headless_spawn": False, "session_wake": False}),
        "cli_bins": (), "cred_rel": (),
    }),
})


def resolve_host_config_path(
    *, config_path: Path | str | None = None, portable_root: Path | str | None = None, out_dir: Path | str | None = None,
) -> Path:
    """偏好持久化路径：显式参数 > PANEL_V2_AGENT_HOST_CONFIG > <PortableRoot>/state > <OUT_DIR>/state。"""
    if config_path is not None and str(config_path).strip(): return Path(config_path).expanduser().resolve()
    if env_cfg := str(os.environ.get("PANEL_V2_AGENT_HOST_CONFIG") or "").strip(): return Path(env_cfg).expanduser().resolve()
    if (pr := resolve_portable_root(portable_root)) is not None: return (pr / "state" / "agent_host.json").resolve()
    return (resolve_out_dir(out_dir, portable_root=pr) / "state" / "agent_host.json").resolve()


def _is_known_preference_id(
    pref: str, *, config_path: Path, registry_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None,
) -> bool:
    if not pref: return True
    if pref == "alma::alma": return False
    if pref in HOST_SPECS or pref == WEB_DEFAULT_AGENT_KEY or pref.startswith(("hana::", "alma::")): return True
    if not is_valid_agent_key(pref): return False
    reg = load_registry(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    return pref in reg.get("agents", {})


def load_host_preferences(
    *, config_path: Path | str | None = None, registry_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None,
) -> dict[str, Any]:
    path = resolve_host_config_path(config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    empty = {"preferred_host": "", "preferred_hana_agent": "", "updated_at": "", "config_path": to_posix_path(path)}
    if not path.is_file(): return empty
    try: doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): return empty
    if not isinstance(doc, dict): return empty
    pref = str(doc.get("preferred_host") or "").strip().lower()
    if pref and not _is_known_preference_id(pref, config_path=path, registry_path=registry_path, portable_root=portable_root, out_dir=out_dir):
        pref = ""
    return {
        "preferred_host": pref,
        "preferred_hana_agent": str(doc.get("preferred_hana_agent") or "").strip(),
        "updated_at": str(doc.get("updated_at") or "").strip(),
        "config_path": to_posix_path(path),
    }


def save_host_preferences(
    preferred_host: str, *, preferred_hana_agent: str = "",
    config_path: Path | str | None = None, registry_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None,
) -> dict[str, Any]:
    pref = str(preferred_host or "").strip().lower()
    path = resolve_host_config_path(config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    if pref and not _is_known_preference_id(pref, config_path=path, registry_path=registry_path, portable_root=portable_root, out_dir=out_dir):
        raise AgentBridgeError("UNKNOWN_HOST", f"不支持或未注册的宿主标识: {pref}")
    eff_hana = str(preferred_hana_agent or "").strip()
    if pref.startswith("hana::") and not eff_hana:
        eff_hana = pref.split("::", 1)[1]
    payload = {"preferred_host": pref, "preferred_hana_agent": eff_hana, "updated_at": now_iso()}
    atomic_write_json(path, payload)
    if "::" in pref and not pref.startswith(("hana::", "alma::")) and pref != WEB_DEFAULT_AGENT_KEY:
        set_registry_active_key(pref, registry_path=registry_path, config_path=path, portable_root=portable_root, out_dir=out_dir)
    return {**payload, "config_path": to_posix_path(path)}


def resolve_hana_home(hana_home: Path | str | None = None) -> Path:
    if hana_home is not None and str(hana_home).strip(): return Path(hana_home).expanduser().resolve()
    if raw := str(os.environ.get("HANA_HOME") or "").strip(): return Path(raw).expanduser().resolve()
    return (Path.home() / ".hanako").resolve()


def read_hana_server_info(hana_home: Path | str | None = None) -> dict[str, Any] | None:
    info_path = resolve_hana_home(hana_home) / "server-info.json"
    if not info_path.is_file(): return None
    try: doc = json.loads(info_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): return None
    if not isinstance(doc, dict): return None
    port, token = doc.get("port"), str(doc.get("token") or "").strip()
    if not isinstance(port, int) or port <= 0 or not token: return None
    pid = doc.get("pid")
    return {"port": port, "token": token, "pid": pid if isinstance(pid, int) else None, "base_url": f"http://127.0.0.1:{port}", "server_info_path": to_posix_path(info_path)}


def _default_local_get(url: str, *, headers: dict[str, str], timeout: float) -> Any:
    with httpx.Client(trust_env=False, timeout=timeout) as cli:
        return cli.get(url, headers=headers)


def _base_entry(host_id: str) -> dict[str, Any]:
    spec, caps = HOST_SPECS[host_id], HOST_SPECS[host_id]["capabilities"]
    loc_host = host_id if host_id in ("hana", "claude_code", "codex", "gemini_cli", "workbuddy") else ""
    return {
        "id": host_id, "agent_key": host_id, "host_name": str(spec["label"]), "sub_agent_name": "default",
        "tier": int(spec["tier"]), "call_mode": str(spec["call_mode"]),
        "label": str(spec["label"]), "display_name": str(spec["label"]), "description": str(spec["description"]),
        "status": "OFFLINE", "available": False, "likely_authed": False,
        "capabilities": {k: bool(caps[k]) for k in ("fs_local", "exec_local", "headless_spawn", "session_wake")},
        "transport": {"http_url": "", "cli_bin": "", "cli_args": []},
        "executable": "", "reason": "", "agents": [],
        "source": "builtin_fallback" if host_id == "web_ai" else "builtin_seed",
        "removable": False, "locator_host": loc_host,
    }


def _probe_hana(
    *, hana_home: Path | str | None = None,
    pid_checker: Callable[[int | None], bool] | None = None, http_get: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    entry = _base_entry("hana")
    if not (info := read_hana_server_info(hana_home)):
        entry["reason"] = "未检测到 ~/.hanako/server-info.json"
        return entry
    if info.get("pid") is not None and not (pid_checker or is_pid_alive)(info["pid"]):
        entry["reason"] = f"HANA 进程未存活 (pid={info['pid']})"
        return entry
    getter, headers = (http_get or _default_local_get), {"Authorization": f"Bearer {info['token']}"}
    try:
        resp = getter(f"{info['base_url']}/api/agents", headers=headers, timeout=HANA_PROBE_TIMEOUT_S)
        if (status := int(getattr(resp, "status_code", 0))) != 200:
            entry["reason"] = f"HANA /api/agents 返回异常状态 {status}"
            return entry
        body = resp.json()
    except Exception as exc:  # noqa: BLE001
        entry["reason"] = f"无法直连本机 HANA 服务: {redact_text(str(exc), max_len=120)}"
        return entry
    raw_agents = body if isinstance(body, list) else (body.get("agents") if isinstance(body, dict) else [])
    agents = [
        {"id": aid, "name": str(item.get("name") or item.get("agentName") or aid).strip()}
        for item in (raw_agents or []) if isinstance(item, dict) and (aid := str(item.get("id") or item.get("agentId") or "").strip())
    ]
    entry.update({"status": "MOUNTED", "available": True, "likely_authed": True, "agents": agents, "base_url": info["base_url"]})
    return entry


def _candidate_cli_dirs(*, home_dir: Path, env: Mapping[str, str]) -> list[Path]:
    dirs: list[Path] = []
    if appdata := str(env.get("APPDATA") or "").strip(): dirs.append(Path(appdata) / "npm")
    if local_appdata := str(env.get("LOCALAPPDATA") or "").strip(): dirs.append(Path(local_appdata) / "Programs")
    if userprofile := str(env.get("USERPROFILE") or "").strip(): dirs.append(Path(userprofile) / ".local" / "bin")
    dirs.append(home_dir / ".local" / "bin")
    seen, uniq = set(), []
    for d in dirs:
        if (key := str(d).lower()) not in seen:
            seen.add(key); uniq.append(d)
    return uniq


def _scan_cli_binary(
    bin_name: str, *, home_dir: Path, env: Mapping[str, str], which_fn: Callable[[str], str | None] | None = None,
) -> str:
    finder = which_fn or shutil.which
    if found := finder(bin_name): return to_posix_path(found)
    if os.name == "nt" or which_fn is not None or env.get("APPDATA") or env.get("LOCALAPPDATA"):
        names = (f"{bin_name}.cmd", f"{bin_name}.exe", f"{bin_name}.bat", bin_name)
        for base in _candidate_cli_dirs(home_dir=home_dir, env=env):
            if not base.is_dir(): continue
            for nm in names:
                if (cand := base / nm).is_file(): return to_posix_path(cand)
            if base.name.lower() == "programs":
                try:
                    for sub in base.iterdir():
                        if not sub.is_dir(): continue
                        for nm in names:
                            for p in (sub / nm, sub / "bin" / nm):
                                if p.is_file(): return to_posix_path(p)
                except OSError:
                    continue
    return ""


def _probe_cli_host(
    host_id: str, *, home_dir: Path | None = None,
    env: Mapping[str, str] | None = None, which_fn: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    entry, spec = _base_entry(host_id), HOST_SPECS[host_id]
    home, eff_env = (home_dir or Path.home()).expanduser().resolve(), (os.environ if env is None else env)
    exe = next((found for b in spec["cli_bins"] if (found := _scan_cli_binary(str(b), home_dir=home, env=eff_env, which_fn=which_fn))), "")
    if not exe:
        entry["reason"] = f"未找到 {spec['label']} 可执行文件"
        return entry
    authed = False
    for rel in spec["cred_rel"]:
        try:
            if (cp := home / rel).is_file() and cp.stat().st_size > 2:
                authed = True; break
        except OSError:
            continue
    entry.update({"status": "MOUNTED", "available": True, "executable": exe, "likely_authed": authed})
    if not authed: entry["reason"] = "已检测到可执行文件，但未发现本地登录凭据文件"
    return entry


def probe_host(
    host_id: str, *, hana_home: Path | str | None = None, home_dir: Path | None = None,
    env: Mapping[str, str] | None = None, pid_checker: Callable[[int | None], bool] | None = None,
    http_get: Callable[..., Any] | None = None, which_fn: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    hid = str(host_id or "").strip().lower()
    if hid not in HOST_SPECS:
        raise AgentBridgeError("UNKNOWN_HOST", f"未知宿主标识: {hid}")
    if hid == "hana": return _probe_hana(hana_home=hana_home, pid_checker=pid_checker, http_get=http_get)
    if hid == "alma":
        from tools.agent_bridge.alma_adapter import probe_alma_host  # noqa: PLC0415
        return probe_alma_host(_base_entry("alma"), home_dir=home_dir, env=env, http_get=http_get)
    if hid in ("claude_code", "codex", "gemini_cli"): return _probe_cli_host(hid, home_dir=home_dir, env=env, which_fn=which_fn)
    entry = _base_entry(hid)
    entry.update({"status": "MOUNTED", "available": True, "likely_authed": True})
    return entry


def _make_web_default_entry() -> dict[str, Any]:
    return {
        "id": WEB_DEFAULT_AGENT_KEY, "agent_key": WEB_DEFAULT_AGENT_KEY,
        "host_name": "网页端", "sub_agent_name": "web_default",
        "tier": 3, "call_mode": "clipboard",
        "label": "网页端剪贴板（通用兜底）", "display_name": "网页端剪贴板（通用兜底）",
        "description": "纯剪贴板闭环（带 BP-RUN 防串台信封，任意网页 AI 零配置可用）",
        "status": "MOUNTED", "available": True, "likely_authed": True,
        "capabilities": {"fs_local": False, "exec_local": False, "headless_spawn": False, "session_wake": False},
        "transport": {"http_url": "", "cli_bin": "", "cli_args": []},
        "executable": "", "reason": "", "agents": [],
        "source": "builtin_fallback", "removable": False, "locator_host": "",
    }


def _make_pending_ui_entry(pair_id: str, item: Mapping[str, Any], now_ts: float) -> dict[str, Any]:
    st = str(item.get("status") or "CONNECTING").upper()
    ckey = str(item.get("claimed_agent_key") or pair_id)
    h_name, s_name = str(item.get("host_name") or ckey), str(item.get("sub_agent_name") or "default")
    label = h_name if s_name == "default" else f"{h_name} · {s_name}"
    left_s = max(0, int(round(float(item.get("expires_ts") or 0.0) - now_ts))) if st == "CONNECTING" else 0
    desc = f"第 1 步握手已接入，等待能力声明确认（{left_s}s 后超时回收）" if st == "CONNECTING" else "连接超时已自动回收（超过 180 秒未完成第 2 步确认）"
    return {
        "id": ckey, "agent_key": ckey, "pair_id": pair_id, "host_name": h_name, "sub_agent_name": s_name,
        "tier": 3, "call_mode": "pending", "label": label, "display_name": label, "description": desc,
        "status": st, "available": False, "likely_authed": False,
        "capabilities": {"fs_local": False, "exec_local": False, "headless_spawn": False, "session_wake": False},
        "transport": {"http_url": "", "cli_bin": "", "cli_args": []},
        "executable": "", "reason": desc, "agents": [], "source": "pending_pair",
        "removable": st == "CONNECTING", "locator_host": "",
        "expires_ts": float(item.get("expires_ts") or 0.0), "expires_in_s": left_s,
    }


def detect_hosts(
    *, hana_home: Path | str | None = None, home_dir: Path | None = None, env: Mapping[str, str] | None = None,
    pid_checker: Callable[[int | None], bool] | None = None, http_get: Callable[..., Any] | None = None,
    which_fn: Callable[[str], str | None] | None = None, config_path: Path | str | None = None,
    registry_path: Path | str | None = None, portable_root: Path | str | None = None,
    out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    eff_cfg = resolve_host_config_path(config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    prefs = load_host_preferences(config_path=eff_cfg, registry_path=registry_path, portable_root=portable_root, out_dir=out_dir)
    legacy_hosts: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for hid in HOST_PRIORITY:
        info = probe_host(hid, hana_home=hana_home, home_dir=home_dir, env=env, pid_checker=pid_checker, http_get=http_get, which_fn=which_fn)
        legacy_hosts.append(info)
        by_id[hid] = info

    web_def = _make_web_default_entry()
    by_id[WEB_DEFAULT_AGENT_KEY] = web_def

    reg_doc = load_registry(registry_path=registry_path, config_path=eff_cfg, portable_root=portable_root, out_dir=out_dir, now_fn=now_fn)
    dyn_mounted: list[dict[str, Any]] = []
    for akey, rec in (reg_doc.get("agents") or {}).items():
        if not isinstance(rec, dict) or akey in by_id: continue
        exe, avail, reason = "", True, ""
        if str(rec.get("call_mode") or "") == "cli":
            cbin = str((rec.get("transport") or {}).get("cli_bin") or "")
            try: _, exe = resolve_and_sanitize_cli_bin(cbin, home_dir=home_dir, env=env, which_fn=which_fn)
            except AgentBridgeError as exc: avail, reason = False, exc.message
        h_entry = agent_record_to_host_entry(rec, executable=exe, available=avail, reason=reason)
        dyn_mounted.append(h_entry)
        by_id[akey] = h_entry

    hosts = [*legacy_hosts, *dyn_mounted]
    connecting_keys: set[str] = set()
    connecting_ui: list[dict[str, Any]] = []
    expired_ui: list[dict[str, Any]] = []
    for pid, p in (reg_doc.get("pending_pairs") or {}).items():
        if not isinstance(p, dict): continue
        st, ckey = str(p.get("status") or "").upper(), str(p.get("claimed_agent_key") or "").strip()
        if not ckey or st not in {"CONNECTING", "EXPIRED"}: continue
        if st == "CONNECTING":
            connecting_keys.add(ckey)
            connecting_ui.append(_make_pending_ui_entry(pid, p, now_ts))
        elif ckey not in by_id:
            expired_ui.append(_make_pending_ui_entry(pid, p, now_ts))

    ui_hosts: list[dict[str, Any]] = [*connecting_ui, *[h for h in dyn_mounted if h["id"] not in connecting_keys], *expired_ui]
    alma_entry = by_id["alma"]
    if alma_entry["available"] and alma_entry["agents"]:
        for bot in alma_entry["agents"]:
            bslug = str(bot["id"])
            skey = f"alma::{bslug}"
            sub_entry = {
                **alma_entry, "id": skey, "agent_key": skey, "sub_agent_name": bslug,
                "alma_bot_slug": bslug, "dm_thread_id": str(bot.get("dm_thread_id") or ""),
                "label": f"Alma · {bot.get('name') or bslug}", "display_name": f"Alma · {bot.get('name') or bslug}",
                "description": f"本机 Alma 绑定专家 Bot（{bslug} · 独立新会话）", "locator_host": "",
            }
            by_id[skey] = sub_entry
            ui_hosts.append(sub_entry)
    hana_entry = by_id["hana"]
    if hana_entry["available"]:
        if hana_entry["agents"]:
            for ag in hana_entry["agents"]:
                aid = str(ag["id"])
                skey = f"hana::{aid}"
                sub_entry = {
                    **hana_entry, "id": skey, "agent_key": skey, "sub_agent_name": aid, "hana_agent_id": aid,
                    "label": f"HANA · {ag.get('name') or aid}", "display_name": f"HANA · {ag.get('name') or aid}",
                    "description": f"本机 HANA 在线子助手（{aid}）", "locator_host": "hana",
                }
                by_id[skey] = sub_entry
                ui_hosts.append(sub_entry)
        else:
            ui_hosts.append(hana_entry)
    for cid in ("claude_code", "codex", "gemini_cli"):
        if by_id[cid]["available"]: ui_hosts.append(by_id[cid])
    if prefs["preferred_host"] == "workbuddy":
        ui_hosts.append(by_id["workbuddy"])
    ui_hosts.append(web_def)

    reg_active = str(reg_doc.get("active_agent_key") or "").strip().lower()
    if reg_active and reg_active in by_id and by_id[reg_active]["available"]:
        recommended = reg_active
    else:
        recommended = next((h["id"] for h in legacy_hosts if h["available"]), "web_ai")
    return {
        "ok": True, "hosts": hosts, "ui_hosts": ui_hosts, "by_id": by_id,
        "recommended_host": recommended, "preferred_host": prefs["preferred_host"],
        "preferred_hana_agent": prefs["preferred_hana_agent"], "active_agent_key": reg_active,
        "config_path": prefs["config_path"],
    }


def enrich_hosts_snapshot(snap: dict[str, Any], *, workspace_dir: Path, mcp_info: dict[str, Any] | None = None) -> dict[str, Any]:
    from tools.agent_bridge.locator import inspect_thin_locators  # noqa: PLC0415
    loc_map = inspect_thin_locators(workspace_dir=workspace_dir).get("locators") or {}
    seen: set[int] = set()
    for seq in (snap.get("hosts") or (), snap.get("ui_hosts") or (), (snap.get("by_id") or {}).values()):
        for h in seq:
            if not isinstance(h, dict) or id(h) in seen: continue
            seen.add(id(h))
            li = loc_map.get(str(h.get("locator_host") or h.get("id") or ""))
            h["locator_supported"] = li is not None
            h["locator_installed"] = bool(li and li.get("installed"))
            h["locator_dir"] = str((li or {}).get("locator_dir") or "")
    pref = str(snap.get("preferred_host") or "")
    active_id = pref or str(snap.get("recommended_host") or WEB_DEFAULT_AGENT_KEY)
    by_id = snap.get("by_id") or {}
    if active_id == "hana" and snap.get("preferred_hana_agent") and f"hana::{snap['preferred_hana_agent']}" in by_id:
        active_id = f"hana::{snap['preferred_hana_agent']}"
    active = by_id.get(active_id) or by_id.get(WEB_DEFAULT_AGENT_KEY) or by_id.get("web_ai") or {}
    snap.update({
        "active_host_id": active.get("id") or active_id,
        "active_host": active,
        "active_host_available": bool(active.get("available")),
        "locators": loc_map,
    })
    if mcp_info is not None: snap["mcp"] = mcp_info
    return snap


def resolve_active_host(
    requested_host: str = "", *, hana_home: Path | str | None = None, home_dir: Path | None = None,
    env: Mapping[str, str] | None = None, pid_checker: Callable[[int | None], bool] | None = None,
    http_get: Callable[..., Any] | None = None, which_fn: Callable[[str], str | None] | None = None,
    config_path: Path | str | None = None, registry_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None,
    now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """选定当前宿主；严禁静默跨宿主降级偷跑。"""
    snap = detect_hosts(
        hana_home=hana_home, home_dir=home_dir, env=env, pid_checker=pid_checker, http_get=http_get,
        which_fn=which_fn, config_path=config_path, registry_path=registry_path,
        portable_root=portable_root, out_dir=out_dir, now_fn=now_fn,
    )
    target_id = str(requested_host or "").strip().lower() or str(snap["preferred_host"] or "").strip().lower()
    if target_id == "alma::alma":
        return {"ok": False, "error_code": "BUTLER_BOT_FORBIDDEN", "requested_host": target_id, "reason": "总管家 @alma 不可作为概念追踪执行专家，请选择领域专家 Bot（如 alma::summer）", "candidates": [h for h in snap["ui_hosts"] if h["available"]]}
    if target_id == "alma" and snap["by_id"]["alma"]["available"] and snap["by_id"]["alma"]["agents"]:
        first_slug = str(snap["by_id"]["alma"]["agents"][0]["id"])
        target_id = f"alma::{first_slug}"
    if not target_id:
        chosen = snap["by_id"][snap["recommended_host"]]
        return {"ok": True, "host": chosen, "selection_source": "recommended", "preferred_hana_agent": snap["preferred_hana_agent"]}
    if target_id not in snap["by_id"]:
        candidates = [h for h in snap["ui_hosts"] if h["available"]]
        return {"ok": False, "error_code": "HOST_UNAVAILABLE", "requested_host": target_id, "reason": f"未知宿主标识: {target_id}", "candidates": candidates}
    info = snap["by_id"][target_id]
    if not info["available"]:
        candidates = [h for h in snap["hosts"] if h["available"]]
        return {"ok": False, "error_code": "HOST_UNAVAILABLE", "requested_host": target_id, "reason": info.get("reason") or f"选定宿主 {target_id} 当前不可用", "candidates": candidates}
    return {
        "ok": True, "host": info,
        "selection_source": "requested" if str(requested_host or "").strip() else "preferred",
        "preferred_hana_agent": info.get("hana_agent_id") or snap["preferred_hana_agent"],
    }

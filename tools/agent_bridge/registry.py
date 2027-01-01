# -*- coding: utf-8 -*-
"""tools/agent_bridge/registry.py · AI 宿主动态自注册表、两步握手状态机与 180s 惰性超时回收（零后台常驻线程）。"""
from __future__ import annotations

import datetime as dt, hashlib, hmac, json, os, re, secrets, shutil, threading, time
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlparse

from tools.agent_bridge._common import (
    AgentBridgeError, _SH_TZ, atomic_write_json, resolve_out_dir, resolve_portable_root, resolve_runtime_port,
)

REGISTRY_SCHEMA_VERSION = 1
PAIR_TTL_DEFAULT_S, PAIR_TTL_MIN_S, PAIR_TTL_MAX_S = 180, 120, 180
EXPIRED_RETENTION_S, MAX_PENDING_PAIRS = 60.0, 32
WEB_DEFAULT_AGENT_KEY = "clipboard::web_default"
RESERVED_AGENT_KEYS: frozenset[str] = frozenset({
    WEB_DEFAULT_AGENT_KEY, "web_ai", "hana", "alma", "claude_code", "codex", "gemini_cli", "workbuddy",
})
FORBIDDEN_HTTP_PORTS: frozenset[int] = frozenset({8819, 8787})
FORBIDDEN_CLI_RESUME_FLAGS: frozenset[str] = frozenset({
    "resume", "continue", "--last",
    "--resume", "-r", "--continue", "-c", "--session", "--session-id", "--fork-session", "--thread", "--thread-id",
})
VALID_CALL_MODES: tuple[str, ...] = ("http", "cli", "file-semi-auto", "clipboard")
_CALL_MODE_LABELS: dict[str, str] = {
    "http": "自注册 · 本机 HTTP 直连", "cli": "自注册 · 本机 CLI 无头执行",
    "file-semi-auto": "自注册 · 本地文件半自动监听", "clipboard": "自注册 · 纯剪贴板信封闭环",
}
_SLUG_INVALID_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff_-]+")
_AGENT_KEY_RE = re.compile(r"^[a-z0-9\u4e00-\u9fff_-]{1,32}::[a-z0-9\u4e00-\u9fff_-]{1,32}$")
_ABS_DISK_PATH_RE = re.compile(r"(?:(?<![A-Za-z0-9])[A-Za-z](?::|%3A)(?:[\\/]|%2F|%5C)|\\\\[A-Za-z0-9_.$ -]+[\\/]|(?:[\\/]|%2F)(?:Users|home|root|var|tmp|opt|etc|mnt|private)(?:[\\/]|%2F|$))", re.I)
BP_PAIR_ENVELOPE_RE = re.compile(r"<!--\s*BP-PAIR:([A-Za-z0-9_-]+)\s*-->\s*(.*?)\s*<!--\s*/BP-PAIR\s*-->", re.S)
_REGISTRY_LOCK = threading.RLock()

def _ts_to_iso(ts: float) -> str: return dt.datetime.fromtimestamp(ts, tz=_SH_TZ).isoformat(timespec="seconds")
def _sha256_hex(val: str) -> str: return hashlib.sha256(val.encode("utf-8")).hexdigest()

def norm_slug(raw: str, default: str = "default") -> str:
    return _SLUG_INVALID_RE.sub("_", re.sub(r"\s+", "_", str(raw or "").strip().lower())).strip("_-")[:32] or default

def make_agent_key(host_name: str, sub_agent_name: str = "default") -> str:
    h_raw = str(host_name or "").strip()
    if not h_raw or not (h_slug := norm_slug(h_raw, default="")):
        raise AgentBridgeError("INVALID_AGENT_IDENTITY", f"host_name 不能为空或无有效字符: {host_name!r}")
    return f"{h_slug}::{norm_slug(str(sub_agent_name or '').strip() or 'default', default='default')}"

def is_valid_agent_key(agent_key: str) -> bool:
    return bool(_AGENT_KEY_RE.match(str(agent_key or "").strip().lower()))

def resolve_registry_path(
    *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None,
) -> Path:
    if registry_path is not None and str(registry_path).strip(): return Path(registry_path).expanduser().resolve()
    if env_reg := str(os.environ.get("PANEL_V2_AGENT_REGISTRY") or "").strip(): return Path(env_reg).expanduser().resolve()
    if (pr := resolve_portable_root(portable_root)) is not None: return (pr / "state" / "agent_registry.json").resolve()
    if out_dir is not None and str(out_dir).strip(): return (resolve_out_dir(out_dir) / "state" / "agent_registry.json").resolve()
    if config_path is not None and str(config_path).strip(): return (Path(config_path).expanduser().resolve().parent / "agent_registry.json").resolve()
    return (resolve_out_dir(None) / "state" / "agent_registry.json").resolve()

def validate_loopback_http_url(http_url: str, *, panel_port: int = 8810) -> str:
    raw = str(http_url or "").strip()
    if not raw or any(ch in raw for ch in ("\x00", "\r", "\n", " ")):
        raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", "http 模式必须提供合法的本机回环 http_url")
    if _ABS_DISK_PATH_RE.search(raw):
        raise AgentBridgeError("NON_PORTABLE_PATH", f"http_url 严禁内嵌宿主机绝对磁盘路径: {raw}")
    parsed = urlparse(raw)
    if parsed.scheme != "http" or parsed.username is not None or parsed.password is not None:
        raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", f"仅允许无凭据本机 http:// 回环地址: {raw}")
    if (parsed.hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", f"严禁非本机回环 HTTP 地址（防 SSRF）: {raw}")
    try: port = parsed.port
    except ValueError as exc: raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", f"HTTP 端口非法: {raw}") from exc
    if port is None or not (1 <= int(port) <= 65535) or int(port) == int(panel_port) or int(port) in FORBIDDEN_HTTP_PORTS:
        raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", f"http_url 端口须为有效回环端口且禁止指向面板 {panel_port} 或竞技场守护端口 {sorted(FORBIDDEN_HTTP_PORTS)}: {raw}")
    low_path = unquote(parsed.path or "").lower()
    if re.search(r"/api/threads/[^/]+/(?:send|messages)", low_path) or "/api/bots/alma/" in low_path:
        raise AgentBridgeError("UNSAFE_HTTP_ENDPOINT", f"http_url 禁止绑定既有聊天线程续写端点或总管家 @alma 端点（防串味）: {raw}")
    return raw

def _find_cli_on_machine(
    bin_name: str, *, home_dir: Path | None = None,
    env: Mapping[str, str] | None = None, which_fn: Callable[[str], str | None] | None = None,
) -> str:
    from tools.agent_bridge.hosts import _scan_cli_binary  # noqa: PLC0415
    home, eff_env = (home_dir or Path.home()).expanduser().resolve(), (os.environ if env is None else env)
    if which_fn is not None: return _scan_cli_binary(bin_name, home_dir=home, env=eff_env, which_fn=which_fn)
    if found := shutil.which(bin_name, path=(eff_env.get("PATH") if env is not None else None)):
        return Path(found).expanduser().resolve().as_posix()
    return _scan_cli_binary(bin_name, home_dir=home, env=eff_env, which_fn=None)

def resolve_and_sanitize_cli_bin(
    cli_bin: str, *, home_dir: Path | None = None,
    env: Mapping[str, str] | None = None, which_fn: Callable[[str], str | None] | None = None,
) -> tuple[str, str]:
    raw = str(cli_bin or "").strip()
    if not raw or any(ch in raw for ch in ("\x00", "\r", "\n", ";", "|", "&", "`")):
        raise AgentBridgeError("CLI_BIN_NOT_FOUND", f"CLI 可执行文件名非法或为空: {cli_bin!r}")
    home = (home_dir or Path.home()).expanduser().resolve()
    if raw.startswith(("~/", "~\\")):
        rel = raw[2:].replace("\\", "/").lstrip("/")
        cand = (home / rel).resolve()
        if home not in cand.parents or not cand.is_file():
            raise AgentBridgeError("CLI_BIN_NOT_FOUND", f"未找到用户目录下可执行文件: ~/{rel}")
        return f"~/{rel}", cand.as_posix()
    if not _ABS_DISK_PATH_RE.search(raw) and "/" not in raw and "\\" not in raw:
        if not (exe := _find_cli_on_machine(raw, home_dir=home, env=env, which_fn=which_fn)):
            raise AgentBridgeError("CLI_BIN_NOT_FOUND", f"未找到 CLI 可执行文件: {raw}")
        return raw, exe
    cand_abs = Path(raw).expanduser().resolve()
    if not cand_abs.is_file():
        raise AgentBridgeError("CLI_BIN_NOT_FOUND", f"未找到 CLI 可执行文件: {raw}")
    if (by_name := _find_cli_on_machine(cand_abs.name, home_dir=home, env=env, which_fn=which_fn)) and Path(by_name).resolve() == cand_abs:
        return cand_abs.name, cand_abs.as_posix()
    if home in cand_abs.parents:
        return f"~/{cand_abs.relative_to(home).as_posix()}", cand_abs.as_posix()
    raise AgentBridgeError("NON_PORTABLE_PATH", "cli_bin 严禁写入宿主机绝对路径，请放入 PATH 或以 ~/ 引用")

def _sanitize_cli_args(raw_args: Any) -> list[str]:
    if raw_args is None or raw_args == "": return []
    if not isinstance(raw_args, (list, tuple)) or len(raw_args) > 16:
        raise AgentBridgeError("INVALID_CLI_ARGS", "transport.cli_args 须为长度 <=16 的字符串数组")
    out: list[str] = []
    for item in raw_args:
        s = str(item)
        if any(ch in s for ch in ("\x00", "\r", "\n")) or _ABS_DISK_PATH_RE.search(s):
            raise AgentBridgeError("INVALID_CLI_ARGS", f"cli_args 严禁包含换行或宿主机绝对路径: {s!r}")
        flag_head = s.strip().split("=", 1)[0].lower()
        if flag_head in FORBIDDEN_CLI_RESUME_FLAGS:
            raise AgentBridgeError("SESSION_RESUME_FORBIDDEN", f"cli_args 严禁传入会话续接参数 {flag_head!r}（每次触发必须新开独立会话）")
        out.append(s[:128])
    return out

def _empty_doc(now_ts: float) -> dict[str, Any]:
    return {"schema_version": REGISTRY_SCHEMA_VERSION, "updated_at": _ts_to_iso(now_ts), "active_agent_key": "", "agents": {}, "pending_pairs": {}}

def _read_doc_unlocked(path: Path, now_ts: float) -> dict[str, Any]:
    if not path.is_file(): return _empty_doc(now_ts)
    try: raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): return _empty_doc(now_ts)
    if not isinstance(raw, dict): return _empty_doc(now_ts)
    return {
        "schema_version": REGISTRY_SCHEMA_VERSION, "updated_at": str(raw.get("updated_at") or _ts_to_iso(now_ts)),
        "active_agent_key": str(raw.get("active_agent_key") or "").strip().lower(),
        "agents": dict(raw["agents"]) if isinstance(raw.get("agents"), dict) else {},
        "pending_pairs": dict(raw["pending_pairs"]) if isinstance(raw.get("pending_pairs"), dict) else {},
    }

def _write_doc_unlocked(path: Path, doc: dict[str, Any], now_ts: float) -> None:
    doc["schema_version"], doc["updated_at"] = REGISTRY_SCHEMA_VERSION, _ts_to_iso(now_ts)
    atomic_write_json(path, doc)

def reap_expired_pairs(doc: dict[str, Any], now_ts: float) -> bool:
    pending = doc.get("pending_pairs")
    if not isinstance(pending, dict) or not pending: return False
    changed = False
    for pid, item in list(pending.items()):
        if not isinstance(item, dict):
            del pending[pid]; changed = True; continue
        st, exp_ts = str(item.get("status") or "").upper(), float(item.get("expires_ts") or 0.0)
        if st in {"WAITING", "CONNECTING"} and now_ts > exp_ts:
            if st == "WAITING": del pending[pid]
            else: item.update({"status": "EXPIRED", "pair_token_sha256": "", "handshake_nonce_sha256": "", "expired_ts": now_ts})
            changed = True
        elif st == "EXPIRED" and (now_ts - float(item.get("expired_ts") or exp_ts or 0.0)) > EXPIRED_RETENTION_S:
            del pending[pid]; changed = True
    return changed

def load_registry(
    *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        if reap_expired_pairs(doc, now_ts) and path.is_file(): _write_doc_unlocked(path, doc, now_ts)
        return json.loads(json.dumps(doc, ensure_ascii=False))

def set_registry_active_key(
    agent_key: str, *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> None:
    now_ts = float((now_fn or time.time)())
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    if not path.is_file(): return
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reap_expired_pairs(doc, now_ts)
        if (key := str(agent_key or "").strip().lower()) in doc["agents"]:
            doc["active_agent_key"], doc["agents"][key]["last_seen_at"] = key, _ts_to_iso(now_ts)
            _write_doc_unlocked(path, doc, now_ts)

def build_runtime_endpoints(*, panel_port: int = 8810) -> dict[str, str]:
    p = int(panel_port or 8810)
    return {"panel_url": f"http://127.0.0.1:{p}", "mcp_url": f"http://127.0.0.1:{p}/mcp", "arena_gateway_url": "http://127.0.0.1:8819", "skill_entry": "examples/agent_skills/battle-panel/SKILL.md"}

def build_pairing_prompt(*, pair_token: str, panel_port: int = 8810, ttl_s: int = PAIR_TTL_DEFAULT_S) -> str:
    base = f"http://127.0.0.1:{int(panel_port)}"
    return "\n".join([
        f"# BattlePanel AI 协作宿主动态自注册协议（一次性口令，{int(ttl_s)} 秒内单次有效）", "",
        "请根据你所处的运行环境，从下方【通道 A】或【通道 B】二选一立即完成挂载：", "",
        "## 通道 A：本地 Agent 两步 HTTP 握手（推荐，可直连 127.0.0.1 的 CLI / IDE / Harness / 桌面 Agent）",
        f"1. **第 1 步 · 申请接入（点亮面板黄灯 `连接中`）**：`POST {base}/api/ai/hosts/pair/claim`",
        f'   JSON 请求体：`{{"pair_token": "{pair_token}", "host_name": "<你的宿主名>", "sub_agent_name": "<子角色名，单实例填 default>"}}`',
        "   （`pair_token` 单次即焚，请保存响应返回的 `pair_id` 与 `handshake_nonce`。）",
        f"2. **第 2 步 · 能力声明与绿灯确认**：`POST {base}/api/ai/hosts/pair/confirm`",
        '   JSON 请求体：`{"pair_id": "<pair_id>", "handshake_nonce": "<handshake_nonce>", "host_name": "<同上>", "sub_agent_name": "<同上>", "display_name": "<展示名>", "call_mode": "<http|cli|file-semi-auto|clipboard>", "capabilities": {"fs_local": true, "exec_local": true, "headless_spawn": false, "session_wake": false}, "transport": {"http_url": "", "cli_bin": "", "cli_args": []}}`',
        "   - `call_mode` 选型：本机常驻回环服务填 `http`（`transport.http_url` 必填 `http://127.0.0.1:<端口>/...`）；本机命令无头拉起填 `cli`（`transport.cli_bin` 填 PATH 内可执行文件名）；交互式终端/IDE Agent 填 `file-semi-auto`；无本地文件权限填 `clipboard`。",
        "   - 收到 `status: MOUNTED` 后，记录响应中的 `runtime_endpoints`（含本地只读 MCP 与 `skill_entry`），并向用户简短自我介绍。", "",
        "## 通道 B：纯网页端对话模型免网络兜底（无法访问 127.0.0.1 时使用）",
        "若无法访问本机回环网络，请直接原样输出下方单行配对回执（仅替换名称），供用户在面板点击「📥 粘贴网页回执」完成绿灯挂载：",
        f'<!-- BP-PAIR:{pair_token} -->{{"host_name":"WebAI","sub_agent_name":"default","display_name":"网页端 AI 助手","call_mode":"clipboard"}}<!-- /BP-PAIR -->',
    ]) + "\n"

def agent_record_to_host_entry(rec: Mapping[str, Any], *, executable: str = "", available: bool = True, reason: str = "") -> dict[str, Any]:
    mode = str(rec.get("call_mode") or "clipboard")
    caps = rec.get("capabilities") if isinstance(rec.get("capabilities"), Mapping) else {}
    trans = rec.get("transport") if isinstance(rec.get("transport"), Mapping) else {}
    label = str(rec.get("display_name") or rec.get("agent_key") or "")
    return {
        "id": str(rec["agent_key"]), "agent_key": str(rec["agent_key"]),
        "host_name": str(rec.get("host_name") or ""), "sub_agent_name": str(rec.get("sub_agent_name") or "default"),
        "label": label, "display_name": label, "description": _CALL_MODE_LABELS.get(mode, "自注册协作 Agent"),
        "status": "MOUNTED" if available else "OFFLINE", "call_mode": mode, "tier": int(rec.get("tier") or 3),
        "available": bool(available), "likely_authed": bool(available),
        "capabilities": {k: bool(caps.get(k)) for k in ("fs_local", "exec_local", "headless_spawn", "session_wake")},
        "transport": {"http_url": str(trans.get("http_url") or ""), "cli_bin": str(trans.get("cli_bin") or ""), "cli_args": list(trans.get("cli_args") or [])},
        "executable": executable, "panel_port": int(rec.get("panel_port") or 0), "reason": reason, "agents": [],
        "source": str(rec.get("source") or "self_registered"), "removable": True,
        "mounted_at": str(rec.get("mounted_at") or ""), "last_seen_at": str(rec.get("last_seen_at") or ""),
    }

def _match_waiting_token(pending: dict[str, Any], pair_token: str, now_ts: float) -> tuple[str, dict[str, Any]]:
    if not (raw_tok := str(pair_token or "").strip()):
        raise AgentBridgeError("PAIR_TOKEN_INVALID", "缺少配对口令 pair_token")
    tok_sha = _sha256_hex(raw_tok)
    for pid, item in pending.items():
        if isinstance(item, dict) and str(item.get("status") or "").upper() == "WAITING":
            stored = str(item.get("pair_token_sha256") or "")
            if stored and now_ts <= float(item.get("expires_ts") or 0.0) and hmac.compare_digest(stored, tok_sha):
                return pid, item
    raise AgentBridgeError("PAIR_TOKEN_INVALID", "配对口令无效、已被使用或已超时过期")

def init_pairing(
    *, ttl_s: int = PAIR_TTL_DEFAULT_S, panel_port: int | None = None,
    registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    eff_ttl = max(PAIR_TTL_MIN_S, min(PAIR_TTL_MAX_S, int(ttl_s or PAIR_TTL_DEFAULT_S)))
    eff_port = int(panel_port) if panel_port else resolve_runtime_port(portable_root=portable_root, default=8810)
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    pair_id = f"pair_{dt.datetime.fromtimestamp(now_ts, tz=_SH_TZ).strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"
    pair_token, exp_ts = f"bp_pair_{secrets.token_urlsafe(24)}", now_ts + eff_ttl
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reap_expired_pairs(doc, now_ts)
        pending = doc["pending_pairs"]
        if len(pending) >= MAX_PENDING_PAIRS:
            for old_id, _ in sorted(pending.items(), key=lambda kv: float((kv[1] or {}).get("created_ts") or 0.0))[: max(1, len(pending) - MAX_PENDING_PAIRS + 1)]:
                pending.pop(old_id, None)
        pending[pair_id] = {
            "pair_id": pair_id, "status": "WAITING", "pair_token_sha256": _sha256_hex(pair_token),
            "handshake_nonce_sha256": "", "claimed_agent_key": "", "host_name": "", "sub_agent_name": "",
            "panel_port": eff_port, "created_ts": now_ts, "claimed_ts": 0.0, "expires_ts": exp_ts,
        }
        _write_doc_unlocked(path, doc, now_ts)
    return {"ok": True, "pair_id": pair_id, "expires_in_s": eff_ttl, "expires_at": _ts_to_iso(exp_ts), "prompt_text": build_pairing_prompt(pair_token=pair_token, panel_port=eff_port, ttl_s=eff_ttl)}

def claim_pairing(
    body: Mapping[str, Any], *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    host_name, sub_name = str(body.get("host_name") or "").strip()[:48], (str(body.get("sub_agent_name") or "default").strip() or "default")[:48]
    if _ABS_DISK_PATH_RE.search(host_name) or _ABS_DISK_PATH_RE.search(sub_name):
        raise AgentBridgeError("NON_PORTABLE_PATH", "宿主名或子体名严禁包含本机绝对路径")
    agent_key = make_agent_key(host_name, sub_name)
    if agent_key in RESERVED_AGENT_KEYS or agent_key.startswith(("hana::", "alma::")):
        raise AgentBridgeError("RESERVED_AGENT_KEY", f"保留主键不可覆盖注册: {agent_key}")
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reapped = reap_expired_pairs(doc, now_ts)
        try: pair_id, rec = _match_waiting_token(doc["pending_pairs"], str(body.get("pair_token") or ""), now_ts)
        except AgentBridgeError:
            if reapped and path.is_file(): _write_doc_unlocked(path, doc, now_ts)
            raise
        nonce = f"bp_hs_{secrets.token_urlsafe(24)}"
        rec.update({
            "status": "CONNECTING", "pair_token_sha256": "", "handshake_nonce_sha256": _sha256_hex(nonce),
            "claimed_agent_key": agent_key, "host_name": host_name, "sub_agent_name": sub_name,
            "claimed_ts": now_ts, "expires_ts": now_ts + PAIR_TTL_DEFAULT_S,
        })
        _write_doc_unlocked(path, doc, now_ts)
    return {"ok": True, "pair_id": pair_id, "agent_key": agent_key, "status": "CONNECTING", "handshake_nonce": nonce, "expires_in_s": PAIR_TTL_DEFAULT_S}

def _build_validated_agent_record(
    *, agent_key: str, host_name: str, sub_name: str, display_name: str, call_mode: str,
    raw_caps: Any, raw_trans: Any, panel_port: int, now_ts: float,
    home_dir: Path | None = None, env: Mapping[str, str] | None = None, which_fn: Callable[[str], str | None] | None = None,
) -> tuple[dict[str, Any], str]:
    if call_mode not in VALID_CALL_MODES:
        raise AgentBridgeError("INVALID_CALL_MODE", f"不支持的 call_mode: {call_mode!r}（仅支持 {VALID_CALL_MODES}）")
    caps_in = raw_caps if isinstance(raw_caps, Mapping) else {}
    trans_in = raw_trans if isinstance(raw_trans, Mapping) else {}
    exe_resolved = ""
    if call_mode == "http":
        http_url = validate_loopback_http_url(str(trans_in.get("http_url") or ""), panel_port=panel_port)
        tier, caps = 1, {"fs_local": bool(caps_in.get("fs_local", True)), "exec_local": bool(caps_in.get("exec_local", True)), "headless_spawn": True, "session_wake": bool(caps_in.get("session_wake", False))}
        transport = {"http_url": http_url, "cli_bin": "", "cli_args": []}
    elif call_mode == "cli":
        stored_bin, exe_resolved = resolve_and_sanitize_cli_bin(str(trans_in.get("cli_bin") or ""), home_dir=home_dir, env=env, which_fn=which_fn)
        tier, caps = 1, {"fs_local": True, "exec_local": True, "headless_spawn": True, "session_wake": bool(caps_in.get("session_wake", False))}
        transport = {"http_url": "", "cli_bin": stored_bin, "cli_args": _sanitize_cli_args(trans_in.get("cli_args"))}
    elif call_mode == "file-semi-auto":
        tier, caps, transport = 2, {"fs_local": True, "exec_local": True, "headless_spawn": False, "session_wake": False}, {"http_url": "", "cli_bin": "", "cli_args": []}
    else:
        tier, caps, transport = 3, {"fs_local": False, "exec_local": False, "headless_spawn": False, "session_wake": False}, {"http_url": "", "cli_bin": "", "cli_args": []}
    disp = (display_name or (host_name if sub_name == "default" else f"{host_name} · {sub_name}")).strip()[:64]
    if any(_ABS_DISK_PATH_RE.search(x) for x in (host_name, sub_name, disp)):
        raise AgentBridgeError("NON_PORTABLE_PATH", "身份与展示字段严禁包含本机绝对磁盘路径")
    iso = _ts_to_iso(now_ts)
    return ({"agent_key": agent_key, "host_name": host_name, "sub_agent_name": sub_name, "display_name": disp, "status": "MOUNTED", "call_mode": call_mode, "tier": tier, "panel_port": int(panel_port), "capabilities": caps, "transport": transport, "source": "self_registered", "mounted_at": iso, "last_seen_at": iso}, exe_resolved)

def confirm_pairing(
    body: Mapping[str, Any], *, panel_port: int | None = None,
    home_dir: Path | None = None, env: Mapping[str, str] | None = None, which_fn: Callable[[str], str | None] | None = None,
    registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    pair_id, nonce = str(body.get("pair_id") or "").strip(), str(body.get("handshake_nonce") or "").strip()
    if not pair_id or not nonce:
        raise AgentBridgeError("HANDSHAKE_INVALID", "缺少 pair_id 或 handshake_nonce")
    nonce_sha = _sha256_hex(nonce)
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reapped = reap_expired_pairs(doc, now_ts)
        p = doc["pending_pairs"].get(pair_id)
        stored_sha = str((p or {}).get("handshake_nonce_sha256") or "")
        if not (isinstance(p, dict) and str(p.get("status") or "").upper() == "CONNECTING" and stored_sha and now_ts <= float(p.get("expires_ts") or 0.0) and hmac.compare_digest(stored_sha, nonce_sha)):
            if reapped and path.is_file(): _write_doc_unlocked(path, doc, now_ts)
            raise AgentBridgeError("HANDSHAKE_INVALID", "握手凭证无效、已核销或已超过 180s 超时回收")
        eff_port = int(panel_port or p.get("panel_port") or resolve_runtime_port(portable_root=portable_root, default=8810))
        host_name = str(body.get("host_name") or p.get("host_name") or "").strip()[:48]
        sub_name = (str(body.get("sub_agent_name") or p.get("sub_agent_name") or "default").strip() or "default")[:48]
        agent_key = make_agent_key(host_name, sub_name)
        if agent_key != p.get("claimed_agent_key"):
            raise AgentBridgeError("HANDSHAKE_IDENTITY_MISMATCH", "确认阶段身份与 claim 阶段不一致")
        rec, exe = _build_validated_agent_record(
            agent_key=agent_key, host_name=host_name, sub_name=sub_name, display_name=str(body.get("display_name") or "").strip(),
            call_mode=str(body.get("call_mode") or "").strip().lower(), raw_caps=body.get("capabilities"), raw_trans=body.get("transport"),
            panel_port=eff_port, now_ts=now_ts, home_dir=home_dir, env=env, which_fn=which_fn,
        )
        doc["pending_pairs"].pop(pair_id, None)
        doc["agents"][agent_key], doc["active_agent_key"] = rec, agent_key
        _write_doc_unlocked(path, doc, now_ts)
    return {"ok": True, "agent_key": agent_key, "status": "MOUNTED", "host": agent_record_to_host_entry(rec, executable=exe), "runtime_endpoints": build_runtime_endpoints(panel_port=eff_port)}

def pair_via_clipboard(
    body: Mapping[str, Any], *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    raw_text = str(body.get("pasted_text") if "pasted_text" in body else (body.get("text") or "")).strip()
    if not (m := BP_PAIR_ENVELOPE_RE.search(raw_text)):
        raise AgentBridgeError("PAIR_ENVELOPE_INVALID", "未识别到合法的 <!-- BP-PAIR:... --> 配对回执信封")
    pair_token, inner = m.group(1).strip(), re.sub(r"^```(?:json)?\s*|\s*```$", "", m.group(2).strip(), flags=re.I).strip()
    try: parsed = json.loads(inner)
    except ValueError as exc: raise AgentBridgeError("PAIR_PAYLOAD_INVALID", f"BP-PAIR 信封内 JSON 解析失败: {exc}") from exc
    if not isinstance(parsed, dict):
        raise AgentBridgeError("PAIR_PAYLOAD_INVALID", "BP-PAIR 信封内必须是 JSON 对象")
    host_name, sub_name = str(parsed.get("host_name") or "").strip()[:48], (str(parsed.get("sub_agent_name") or "default").strip() or "default")[:48]
    disp_name = str(parsed.get("display_name") or "").strip()[:64]
    if _ABS_DISK_PATH_RE.search(host_name) or _ABS_DISK_PATH_RE.search(sub_name) or _ABS_DISK_PATH_RE.search(disp_name):
        raise AgentBridgeError("NON_PORTABLE_PATH", "剪贴板回执字段严禁包含本机绝对路径")
    agent_key = make_agent_key(host_name, sub_name)
    if agent_key in RESERVED_AGENT_KEYS or agent_key.startswith(("hana::", "alma::")):
        raise AgentBridgeError("RESERVED_AGENT_KEY", f"保留主键不可覆盖注册: {agent_key}")
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reapped = reap_expired_pairs(doc, now_ts)
        try: pair_id, pending_rec = _match_waiting_token(doc["pending_pairs"], pair_token, now_ts)
        except AgentBridgeError:
            if reapped and path.is_file(): _write_doc_unlocked(path, doc, now_ts)
            raise
        eff_port = int(pending_rec.get("panel_port") or resolve_runtime_port(portable_root=portable_root, default=8810))
        rec, _ = _build_validated_agent_record(
            agent_key=agent_key, host_name=host_name, sub_name=sub_name, display_name=disp_name,
            call_mode="clipboard", raw_caps={}, raw_trans={}, panel_port=eff_port, now_ts=now_ts,
        )
        doc["pending_pairs"].pop(pair_id, None)
        doc["agents"][agent_key], doc["active_agent_key"] = rec, agent_key
        _write_doc_unlocked(path, doc, now_ts)
    return {"ok": True, "agent_key": agent_key, "status": "MOUNTED", "host": agent_record_to_host_entry(rec)}

def remove_registered_agent(
    agent_key: str, *, registry_path: Path | str | None = None, config_path: Path | str | None = None,
    portable_root: Path | str | None = None, out_dir: Path | str | None = None, now_fn: Callable[[], float] | None = None,
) -> dict[str, Any]:
    now_ts = float((now_fn or time.time)())
    key = str(agent_key or "").strip().lower()
    if not key or key in RESERVED_AGENT_KEYS or key.startswith(("hana::", "alma::")):
        raise AgentBridgeError("BUILTIN_HOST_PROTECTED", f"内置宿主或默认剪贴板兜底不可解绑删除: {key}")
    path = resolve_registry_path(registry_path=registry_path, config_path=config_path, portable_root=portable_root, out_dir=out_dir)
    with _REGISTRY_LOCK:
        doc = _read_doc_unlocked(path, now_ts)
        reap_expired_pairs(doc, now_ts)
        removed_mounted = doc["agents"].pop(key, None) is not None
        removed_pending = [pid for pid, p in list(doc["pending_pairs"].items()) if isinstance(p, dict) and p.get("claimed_agent_key") == key]
        for pid in removed_pending: doc["pending_pairs"].pop(pid, None)
        if not removed_mounted and not removed_pending:
            raise AgentBridgeError("AGENT_NOT_FOUND", f"未找到自注册 Agent: {key}")
        if doc.get("active_agent_key") == key: doc["active_agent_key"] = next(iter(doc["agents"]), "")
        _write_doc_unlocked(path, doc, now_ts)
    return {"ok": True, "removed_agent_key": key}

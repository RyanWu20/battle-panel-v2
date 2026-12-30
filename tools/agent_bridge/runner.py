# -*- coding: utf-8 -*-
"""tools/agent_bridge/runner.py · TaskRun 单次工单沙箱、槽位租约与 4 类宿主无头派发器。"""
from __future__ import annotations

import contextlib, json, os, shutil, subprocess, threading, time, uuid
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote

import httpx

from tools.agent_bridge._common import (
    PANEL_V2_DIR, AgentBridgeError, assert_cwd_not_in_app, atomic_write_json, atomic_write_text,
    is_pid_alive, now_dt, now_iso, redact_text, resolve_data_dir, resolve_python_exe,
    resolve_runtime_port, resolve_workspace_dir, to_posix_path,
)
from tools.agent_bridge.alma_adapter import AlmaBotAdapter, _encode_ws_client_frame, assert_fresh_isolated_session, send_local_ws_json as _default_ws_send, update_run_monotonic
from tools.agent_bridge.commit import commit_run_output, compute_file_sha256, format_bp_envelope
from tools.agent_bridge.hosts import HANA_PROBE_TIMEOUT_S, read_hana_server_info, resolve_active_host
from tools.agent_bridge.policies import check_host_admission, get_task_policy, resolve_task_target
from tools.agent_bridge.registry import FORBIDDEN_CLI_RESUME_FLAGS, validate_loopback_http_url

SLOT_LEASE_TTL_S, GC_KEEP_FINISHED, DEFAULT_CLI_TIMEOUT_S = 600, 20, 240.0
_TERMINAL_STATES = frozenset({"COMMITTED", "DONE", "FAILED", "CANCELLED", "CONFLICT", "EXPIRED"})
_ACTIVE_STATES = frozenset({"RUNNING", "WAITING_OUTPUT", "WAITING_PASTE"})
_ACTIVE_CLI_LOCK = threading.Lock()
_ACTIVE_CLI_PROCS: dict[str, subprocess.Popen[str]] = {}


def resolve_runs_dir(runs_dir: Path | str | None = None, *, data_dir: Path | str | None = None, portable_root: Path | str | None = None) -> Path:
    if runs_dir is not None and str(runs_dir).strip():
        return Path(runs_dir).expanduser().resolve()
    return (resolve_data_dir(data_dir, portable_root=portable_root) / "panel_v2" / "agent_runs").resolve()


def _save_run(run_dir: Path, doc: dict[str, Any], *, on_abort: Callable[[dict[str, Any]], None] | None = None) -> None:
    update_run_monotonic(run_dir, doc, dict(doc), on_terminal_abort=on_abort)


def _load_run_safe(run_dir: Path) -> dict[str, Any] | None:
    rf = run_dir / "run.json"
    if not rf.is_file(): return None
    try: return doc if isinstance(doc := json.loads(rf.read_text(encoding="utf-8-sig")), dict) else None
    except (OSError, ValueError): return None


def gc_old_runs(runs_dir: Path, *, keep: int = GC_KEEP_FINISHED) -> list[str]:
    """清理已结束历史工单，仅保留最近 keep 个（绝不清理在途工单）。"""
    if not runs_dir.is_dir(): return []
    finished = [
        (str(doc.get("finished_at") or doc.get("updated_at") or doc.get("created_at") or ""), child)
        for child in runs_dir.iterdir()
        if child.is_dir() and (doc := _load_run_safe(child)) and str(doc.get("status") or "").upper() in _TERMINAL_STATES
    ]
    finished.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    removed: list[str] = []
    for _, path in finished[max(0, int(keep)):]:
        with contextlib.suppress(OSError):
            shutil.rmtree(path, ignore_errors=False); removed.append(path.name)
    return removed


def _check_slot_lease(runs_dir: Path, slot_key: str, *, ttl_s: int = SLOT_LEASE_TTL_S, pid_checker: Callable[[int | None], bool] | None = None) -> dict[str, Any] | None:
    if not runs_dir.is_dir(): return None
    check_pid, now_ts = (pid_checker or is_pid_alive), time.time()
    for child in runs_dir.iterdir():
        doc = _load_run_safe(child) if child.is_dir() else None
        status = str(doc.get("status") or "").upper() if doc else ""
        if not doc or doc.get("slot_key") != slot_key or status not in (_ACTIVE_STATES | {"CREATED"}): continue
        created_ts = float(doc.get("created_ts") or 0.0)
        if created_ts > 0 and (now_ts - created_ts) > ttl_s:
            doc.update({"status": "EXPIRED", "finished_at": now_iso(), "error_code": "LEASE_EXPIRED", "error": "槽位租约超过 10 分钟已自动过期"})
            _save_run(child, doc); continue
        if status == "RUNNING" and (pid := doc.get("pid")) is not None and not check_pid(pid):
            doc.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "PROCESS_EXITED", "error": f"后台进程已退出 (pid={pid})"})
            _save_run(child, doc); continue
        return doc
    return None


def _slot_lock_path(runs_dir: Path, slot_key: str) -> Path:
    import hashlib
    return runs_dir / f".slot_{hashlib.sha1(slot_key.encode('utf-8')).hexdigest()[:12]}.lock"


def _acquire_slot_lock(runs_dir: Path, slot_key: str, run_id: str, *, ttl_s: int = 30) -> bool:
    from app.core._file_io import exclusive_lock  # noqa: PLC0415
    lp = _slot_lock_path(runs_dir, slot_key)
    with exclusive_lock(lp.with_suffix(".guard"), timeout_s=5.0):
        for _ in range(2):
            try:
                fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try: os.write(fd, f"{run_id}:{os.getpid()}:{time.time():.3f}".encode("utf-8"))
                finally: os.close(fd)
                return True
            except FileExistsError:
                with contextlib.suppress(OSError):
                    if (time.time() - lp.stat().st_mtime) > ttl_s: lp.unlink(); continue
                return False
    return False


def _release_slot_lock(runs_dir: Path, slot_key: str, run_id: str = "") -> None:
    from app.core._file_io import exclusive_lock  # noqa: PLC0415
    lp = _slot_lock_path(runs_dir, slot_key)
    with contextlib.suppress(OSError), exclusive_lock(lp.with_suffix(".guard"), timeout_s=5.0):
        if not run_id or (lp.is_file() and lp.read_text(encoding="utf-8", errors="ignore").startswith(f"{run_id}:")):
            lp.unlink()


def build_task_markdown(
    *, run_id: str, task_type: str, target_id: str, workspace_dir: Path, data_dir: Path,
    run_dir: Path, output_path: Path, python_exe: str, user_prompt: str = "",
    skill_dir: Path | None = None, baseline_path: Path | None = None, sidecar_output_path: Path | None = None,
) -> str:
    policy = get_task_policy(task_type)
    eff_skill = (skill_dir or (PANEL_V2_DIR / "examples" / "agent_skills" / "battle-panel")).resolve()
    ref_lines = [f"- `{to_posix_path(eff_skill / 'SKILL.md')}`", *[f"- `{to_posix_path(eff_skill / rel)}`" for rel in policy.skill_refs]]
    py_quoted = f'"{to_posix_path(python_exe)}"'
    lines = [
        f"# BattlePanel 任务工单 · {policy.label}",
        "",
        f"- **工单 ID**: `{run_id}`",
        f"- **任务类型**: `{task_type}`",
        f"- **目标标识**: `{target_id}`",
        f"- **工作区目录**: `{to_posix_path(workspace_dir)}`",
        f"- **数据目录**: `{to_posix_path(data_dir)}`",
        f"- **工单沙箱目录**: `{to_posix_path(run_dir)}`",
        f"- **唯一产物输出路径（UTF-8 无 BOM）**: `{to_posix_path(output_path)}`",
    ]
    if baseline_path is not None and baseline_path.is_file():
        lines.append(f"- **旧底稿只读副本**: `{to_posix_path(baseline_path)}`")
    if sidecar_output_path is not None:
        lines.append(f"- **可选预警草案输出路径（最多 3 条 JSON）**: `{to_posix_path(sidecar_output_path)}`")
    lines += [
        "",
        "## 1. 按需直读内置权威契约（只读，请勿复制）",
        *ref_lines,
        "",
        "## 2. 执行与脚本调用规范",
        f"- 如需调用 Python 读取 SQLite 或 JSON，必须使用本机便携 Python 绝对路径（严禁裸写 `python`）：`{py_quoted} -X utf8 -c \"...\"`",
        f"- 严禁直接修改生产目录或数据库；**只允许写入** `{to_posix_path(output_path)}`（由面板提交闸门校验并原子落盘）。",
    ]
    if user_prompt.strip():
        lines += ["", "## 3. 本次任务上下文与指令", "", user_prompt.strip()]
    return "\n".join(lines).strip() + "\n"


def _default_http_request(method: str, url: str, **kwargs: Any) -> Any:
    timeout = kwargs.pop("timeout", 8.0)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout) as cli:
        return cli.request(method, url, **kwargs)


def build_cli_command(
    host_id: str, executable: str, run_dir_posix: str,
    *, cli_args: list[str] | tuple[str, ...] | None = None, allow_custom: bool = False,
) -> list[str]:
    """构造极短 CLI 参数列表（严禁塞入长正文，防 Windows 8191 字符截断与 .cmd 破壳，硬拦会话续接参数）。"""
    exe = str(executable)
    extra: list[str] = []
    for raw_a in (cli_args or ()):
        sa = str(raw_a).replace("{run_dir}", run_dir_posix)
        head = sa.strip().split("=", 1)[0].lower()
        if head in FORBIDDEN_CLI_RESUME_FLAGS:
            raise AgentBridgeError("SESSION_RESUME_FORBIDDEN", f"CLI 严禁使用历史会话续接参数 {head!r}（每次触发强制新开独立会话）")
        extra.append(sa)
    if host_id == "claude_code": args = ["-p", "--output-format", "text", "--add-dir", run_dir_posix, *extra]
    elif host_id == "codex": args = ["exec", "--sandbox", "workspace-write", "-C", run_dir_posix, *extra, "-"]
    elif host_id == "gemini_cli": args = ["-p", "", *extra]
    elif cli_args is not None and (allow_custom or "::" in str(host_id)): args = extra
    elif allow_custom or "::" in str(host_id): args = extra
    else: raise AgentBridgeError("UNSUPPORTED_CLI", f"宿主 {host_id} 不是 CLI 适配器")
    return ["cmd.exe", "/d", "/s", "/c", exe, *args] if (os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))) else [exe, *args]


def prepare_windows_cmd_args(cmd: list[str]) -> str | list[str]:
    """Windows 下对 cmd.exe /d /s /c <cmd> 做外层再包裹引号，防中文/空格/括号 () 破壳。"""
    if os.name == "nt" and len(cmd) >= 5 and str(cmd[0]).lower() == "cmd.exe" and str(cmd[3]).lower() == "/c":
        inner = " ".join('"' + str(arg).replace('"', '""') + '"' for arg in cmd[4:])
        return f'cmd.exe /d /s /c "{inner}"'
    return cmd


class HanaAdapter:
    """HANA 本机无头后台会话适配器。"""

    def dispatch(
        self, run: dict[str, Any], run_dir: Path, *, hana_home: Path | str | None = None,
        agent_id: str = "", http_request: Callable[..., Any] | None = None, ws_sender: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        info = read_hana_server_info(hana_home)
        if not info:
            raise AgentBridgeError("HOST_UNAVAILABLE", "未检测到运行中的 HANA server-info.json")
        assert_cwd_not_in_app(run_dir)
        req_fn = http_request or _default_http_request
        headers = {"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"}
        body: dict[str, Any] = {"namespace": "code", "cwd": to_posix_path(run_dir), "memoryEnabled": False}
        if aid := str(agent_id or "").strip():
            body["agentId"] = aid
        resp = req_fn("POST", f"{info['base_url']}/api/sessions/new-detached", headers=headers, json=body, timeout=10.0)
        if int(getattr(resp, "status_code", 0)) not in (200, 201):
            raise AgentBridgeError("HANA_DISPATCH_FAILED", f"new-detached 失败: HTTP {getattr(resp, 'status_code', 0)}")
        sdoc = resp.json() if hasattr(resp, "json") else {}
        sid = str(sdoc.get("sessionId") or sdoc.get("id") or "").strip()
        spath = str(sdoc.get("path") or sdoc.get("sessionPath") or "").strip()
        if not sid:
            raise AgentBridgeError("HANA_DISPATCH_FAILED", "HANA 未返回有效 sessionId")
        assert_fresh_isolated_session(sid, runs_dir=run_dir.parent, data_dir=run.get("data_dir"), exclude_run_id=str(run.get("run_id") or ""), claim_run_dir=run_dir)
        ws_path = f"/ws?token={quote(info['token'])}"
        with contextlib.suppress(Exception):
            t_resp = req_fn("POST", f"{info['base_url']}/api/ws-ticket", headers=headers, json={}, timeout=3.0)
            if int(getattr(t_resp, "status_code", 0)) == 200:
                if ticket := str((t_resp.json() or {}).get("ticket") or "").strip():
                    ws_path = f"/ws?wsTicket={quote(ticket)}"
        short_prompt = f"请读取工单 `{to_posix_path(run_dir / 'task.md')}` 并严格按其契约执行，仅将最终产物写入 `{run['output_path']}`，完成后回复一句摘要即可。"
        (ws_sender or _default_ws_send)(int(info["port"]), ws_path, {"type": "prompt", "text": short_prompt, "sessionId": sid, "sessionPath": spath})
        run.update({"status": "RUNNING", "session_id": sid, "fresh_session": True, "session_path": spath, "hana_base_url": info["base_url"]})
        _save_run(run_dir, run, on_abort=lambda _: req_fn("POST", f"{info['base_url']}/api/sessions/{sid}/abort", headers=headers, timeout=2.0))
        return run

    def poll(self, run: dict[str, Any], *, hana_home: Path | str | None = None, http_request: Callable[..., Any] | None = None) -> dict[str, Any]:
        info, sid = read_hana_server_info(hana_home), str(run.get("session_id") or "").strip()
        if not info or not sid:
            return {"poll_ok": False, "is_streaming": True, "messages_count": 0}
        req_fn, headers = http_request or _default_http_request, {"Authorization": f"Bearer {info['token']}"}
        poll_ok, is_streaming, messages_count = False, True, 0
        try:
            s_resp = req_fn("GET", f"{info['base_url']}/api/sessions?namespace=all", headers=headers, timeout=HANA_PROBE_TIMEOUT_S)
            if int(getattr(s_resp, "status_code", 0)) == 200:
                s_raw = s_resp.json()
                s_list = s_raw if isinstance(s_raw, list) else (s_raw.get("sessions") if isinstance(s_raw, dict) else [])
                hit = next((x for x in (s_list or []) if isinstance(x, dict) and str(x.get("sessionId") or "") == sid), None)
                if hit is not None:
                    list_st = hit.get("listStatus") if isinstance(hit.get("listStatus"), dict) else {}
                    is_streaming = bool(list_st.get("isStreaming")) or bool(hit.get("isStreaming"))
                    poll_ok = True
        except Exception:  # noqa: BLE001
            poll_ok = False
        with contextlib.suppress(Exception):
            m_resp = req_fn("GET", f"{info['base_url']}/api/sessions/messages?sessionId={quote(sid)}", headers=headers, timeout=HANA_PROBE_TIMEOUT_S)
            if int(getattr(m_resp, "status_code", 0)) == 200:
                m_raw = m_resp.json()
                m_list = m_raw if isinstance(m_raw, list) else (m_raw.get("messages") if isinstance(m_raw, dict) else [])
                messages_count = len(m_list or [])
        return {"poll_ok": poll_ok, "is_streaming": is_streaming, "messages_count": messages_count}


class HttpAgentAdapter:
    """自注册本机回环 HTTP 派发适配器（强制回环校验 + trust_env=False + 禁重定向防 SSRF）。"""

    def dispatch(
        self, run: dict[str, Any], run_dir: Path, *, http_url: str, panel_port: int = 8810,
        http_request: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        assert_cwd_not_in_app(run_dir)
        safe_url = validate_loopback_http_url(http_url, panel_port=panel_port)
        payload = {
            "run_id": run["run_id"], "task_type": run["task_type"], "target_id": run["target_id"],
            "agent_key": run["host_id"], "workspace_dir": run["workspace_dir"], "data_dir": run["data_dir"],
            "run_dir": to_posix_path(run_dir), "task_path": to_posix_path(run_dir / "task.md"),
            "output_path": run["output_path"], "sidecar_path": run.get("sidecar_path", ""), "python_exe": run["python_exe"],
        }
        try:
            resp = (http_request or _default_http_request)("POST", safe_url, headers={"Content-Type": "application/json"}, json=payload, timeout=15.0)
            code = int(getattr(resp, "status_code", 0))
        except Exception as exc:  # noqa: BLE001
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "HTTP_DISPATCH_ERROR", "error": redact_text(str(exc), max_len=240)})
            _save_run(run_dir, run); return run
        if code not in (200, 201, 202):
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "HTTP_DISPATCH_FAILED", "error": f"本机 HTTP Agent 返回异常状态 {code}"})
            _save_run(run_dir, run); return run
        ext_sid = ""
        with contextlib.suppress(Exception):
            if hasattr(resp, "json") and isinstance(rdoc := resp.json(), dict):
                ext_sid = str(rdoc.get("session_id") or rdoc.get("threadId") or "").strip()
        if ext_sid:
            assert_fresh_isolated_session(ext_sid, runs_dir=run_dir.parent, data_dir=run.get("data_dir"), exclude_run_id=str(run.get("run_id") or ""), claim_run_dir=run_dir)
        run.update({"status": "RUNNING", "call_mode": "http", "http_url": safe_url, "fresh_session": True, **({"session_id": ext_sid} if ext_sid else {})})
        _save_run(run_dir, run); return run


class CliSubprocessAdapter:
    """订阅制 / 自注册 CLI stdin 管道无头适配器。"""

    def dispatch(
        self, run: dict[str, Any], run_dir: Path, *, executable: str,
        cli_args: list[str] | tuple[str, ...] | None = None,
        timeout_s: float = DEFAULT_CLI_TIMEOUT_S, subprocess_runner: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        assert_cwd_not_in_app(run_dir)
        cmd = build_cli_command(str(run["host_id"]), executable, to_posix_path(run_dir), cli_args=cli_args, allow_custom=True)
        stdin_text = (
            f"请读取工单文件 {to_posix_path(run_dir / 'task.md')} 并严格按要求执行。\n"
            f"请把最终完整产物直接写入物理文件：{run['output_path']}（UTF-8 无 BOM）。\n完成后仅输出一句简短确认。\n"
        )
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        spawn_cmd: str | list[str] = prepare_windows_cmd_args(cmd) if subprocess_runner is None else cmd
        try:
            proc = (subprocess_runner or subprocess.run)(
                spawn_cmd, input=stdin_text, text=True, encoding="utf-8", errors="replace",
                capture_output=True, cwd=str(run_dir), env=env, timeout=timeout_s, shell=False,
            )
        except subprocess.TimeoutExpired:
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "CLI_TIMEOUT", "error": f"CLI 执行超时（>{timeout_s:.0f}s）"})
            _save_run(run_dir, run)
            return run
        except OSError as exc:
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "CLI_SPAWN_ERROR", "error": redact_text(str(exc), max_len=240)})
            _save_run(run_dir, run)
            return run
        rc = int(getattr(proc, "returncode", 1))
        stdout_tail = redact_text(getattr(proc, "stdout", "") or "", max_len=600)
        stderr_tail = redact_text(getattr(proc, "stderr", "") or "", max_len=600)
        out_file = Path(run["output_path"])
        # 铁律：严禁将 CLI stdout 直接当作正式复盘/产物落盘，只认 run_dir/output/ 物理文件
        if not out_file.is_file() or out_file.stat().st_size == 0:
            run.update({
                "status": "FAILED", "finished_at": now_iso(), "exit_code": rc,
                "error_code": "CLI_FAILED" if rc != 0 else "OUTPUT_MISSING",
                "error": f"CLI 未产出物理文件 {out_file.name}（exit={rc}）",
                "error_detail": stderr_tail.strip() or stdout_tail.strip() or "未生成目标产物文件",
            })
            _save_run(run_dir, run)
            return run
        run.update({"status": "RUNNING", "exit_code": rc, "error_code": "", "error": ""})
        _save_run(run_dir, run)
        return run


class LocalWatchAdapter:
    """Tier 2 Workbuddy/Cursor 本地文件半自动适配器。"""

    def dispatch(self, run: dict[str, Any], run_dir: Path) -> dict[str, Any]:
        watch_cmd = "\n".join([
            f"请读取工单：{to_posix_path(run_dir / 'task.md')}",
            f"严格按契约执行并将产物写入：{run['output_path']}",
            "保存完成后无需手动复制，BattlePanel 将自动校验并落盘。",
        ])
        run.update({"status": "WAITING_OUTPUT", "watch_command": watch_cmd})
        _save_run(run_dir, run)
        return run


class ClipboardManualAdapter:
    """Tier 3 豆包/网页端纯剪贴板闭环适配器。"""

    def dispatch(self, run: dict[str, Any], run_dir: Path, task_md: str) -> dict[str, Any]:
        env_tag = format_bp_envelope(run["run_id"], run["task_type"], run["target_id"])
        prompt = "\n\n".join([env_tag, f"请严格保留首尾的 `{env_tag}` 标记，并按以下任务说明输出最终正文：", task_md.strip(), env_tag]) + "\n"
        atomic_write_text(run_dir / "clipboard_prompt.md", prompt)
        run.update({"status": "WAITING_PASTE", "clipboard_prompt": prompt, "envelope": env_tag})
        _save_run(run_dir, run)
        return run


def _kill_proc_tree(proc: subprocess.Popen[str]) -> None:
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        if os.name == "nt": subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=3.0, check=False)  # noqa: S603
        else:
            proc.terminate()
            try: proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired: proc.kill()


def spawn_cli_async(
    run: dict[str, Any], *, executable: str, cli_args: list[str] | tuple[str, ...] | None = None,
    force_overwrite: bool = False, workspace_dir: Path, data_dir: Path, runs_dir: Path,
    on_committed: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    run_id, run_dir = str(run["run_id"]), Path(str(run["run_dir"]))
    assert_cwd_not_in_app(run_dir)
    cmd = prepare_windows_cmd_args(build_cli_command(str(run["host_id"]), executable, to_posix_path(run_dir), cli_args=cli_args, allow_custom=True))
    stdin_text = f"请读取工单文件 {to_posix_path(run_dir / 'task.md')} 并严格按要求执行。\n请把最终完整产物直接写入物理文件：{run['output_path']}（UTF-8 无 BOM）。\n完成后仅输出一句简短确认。\n"
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=str(run_dir), env=env, shell=False)  # noqa: S603
    except OSError as exc:
        run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "CLI_SPAWN_ERROR", "error": redact_text(str(exc), max_len=240)})
        _save_run(run_dir, run); return {"ok": False, **run}
    run.update({"status": "RUNNING", "pid": int(proc.pid), "force_overwrite": bool(force_overwrite)})
    _save_run(run_dir, run, on_abort=lambda _: _kill_proc_tree(proc))
    if str(run.get("status") or "").upper() != "RUNNING": return {"ok": False, **run}
    with _ACTIVE_CLI_LOCK: _ACTIVE_CLI_PROCS[run_id] = proc
    is_cancelled = lambda: str((_load_run_safe(run_dir) or {}).get("status") or "").upper() == "CANCELLED"

    def _wait() -> None:
        try:
            try: out_s, err_s = proc.communicate(input=stdin_text, timeout=DEFAULT_CLI_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                _kill_proc_tree(proc)
                if not is_cancelled(): run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "CLI_TIMEOUT", "error": f"CLI 执行超时（>{DEFAULT_CLI_TIMEOUT_S:.0f}s）"}); _save_run(run_dir, run)
                return
            if is_cancelled(): return
            rc, out_file = int(proc.returncode or 0), Path(str(run["output_path"]))
            if not out_file.is_file() or out_file.stat().st_size == 0:
                run.update({"status": "FAILED", "finished_at": now_iso(), "exit_code": rc, "error_code": "CLI_FAILED" if rc != 0 else "OUTPUT_MISSING", "error": f"CLI 未产出物理文件 {out_file.name}（exit={rc}）", "error_detail": redact_text(err_s or out_s or "未生成目标产物文件", max_len=600)}); return _save_run(run_dir, run)
            c_res = commit_run_output(run_id, allow_formal_overwrite=force_overwrite, runs_dir=runs_dir, workspace_dir=workspace_dir, data_dir=data_dir)
            if on_committed is not None: on_committed(c_res)
        except Exception as exc:  # noqa: BLE001
            if not is_cancelled(): run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "CLI_COMMIT_ERROR", "error": redact_text(str(exc), max_len=240)}); _save_run(run_dir, run)
        finally:
            with _ACTIVE_CLI_LOCK: _ACTIVE_CLI_PROCS.pop(run_id, None)

    threading.Thread(target=_wait, name=f"bp-cli-{run_id[-6:]}", daemon=True).start()
    return {"ok": True, **run}


def create_and_dispatch_run(
    task_type: str, *, requested_host: str = "", date: str = "", concept_name: str = "", target_id: str = "",
    user_prompt: str = "", workspace_dir: Path | str | None = None, data_dir: Path | str | None = None,
    portable_root: Path | str | None = None, runs_dir: Path | str | None = None, auto_dispatch: bool = True,
    auto_commit: bool = True, cli_timeout_s: float = DEFAULT_CLI_TIMEOUT_S, hana_agent_id: str = "",
    hana_home: Path | str | None = None, home_dir: Path | None = None, env: Mapping[str, str] | None = None,
    config_path: Path | str | None = None, registry_path: Path | str | None = None,
    panel_port: int | None = None, now_fn: Callable[[], float] | None = None,
    pid_checker: Callable[[int | None], bool] | None = None,
    http_request: Callable[..., Any] | None = None, http_get: Callable[..., Any] | None = None,
    ws_sender: Callable[..., Any] | None = None, which_fn: Callable[[str], str | None] | None = None,
    subprocess_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """创建 TaskRun 沙箱工单并按选定宿主派发。"""
    policy = get_task_policy(task_type)
    host_res = resolve_active_host(
        requested_host, hana_home=hana_home, home_dir=home_dir, env=env, pid_checker=pid_checker,
        http_get=http_get, which_fn=which_fn, config_path=config_path, registry_path=registry_path,
        portable_root=portable_root, now_fn=now_fn,
    )
    if not host_res.get("ok"):
        return host_res
    host_info = host_res["host"]
    check_host_admission(policy.task_type, host_info)

    eff_ws = resolve_workspace_dir(workspace_dir, portable_root=portable_root)
    eff_dd = resolve_data_dir(data_dir, workspace_dir=eff_ws, portable_root=portable_root)
    eff_runs = resolve_runs_dir(runs_dir, data_dir=eff_dd, portable_root=portable_root)
    eff_runs.mkdir(parents=True, exist_ok=True)
    gc_old_runs(eff_runs, keep=GC_KEEP_FINISHED)

    target = resolve_task_target(policy.task_type, workspace_dir=eff_ws, data_dir=eff_dd, date=date, concept_name=concept_name, target_id=target_id)
    run_id = f"{now_dt().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    if not _acquire_slot_lock(eff_runs, target["slot_key"], run_id):
        return {"ok": False, "error_code": "SLOT_BUSY", "error": f"同槽位 {target['slot_key']} 正在创建工单，请稍后重试", "active_run_id": "", "slot_key": target["slot_key"]}
    try:
        if busy := _check_slot_lease(eff_runs, target["slot_key"], pid_checker=pid_checker):
            return {"ok": False, "error_code": "SLOT_BUSY", "error": f"同槽位 {target['slot_key']} 已有在途工单 {busy['run_id']}", "active_run_id": busy["run_id"], "slot_key": target["slot_key"]}

        run_dir = (eff_runs / run_id).resolve()
        assert_cwd_not_in_app(run_dir)
        (run_dir / "input").mkdir(parents=True, exist_ok=True)
        (run_dir / "output").mkdir(parents=True, exist_ok=True)

        target_path: Path | None = target["target_path"]
        sidecar_path: Path | None = target["sidecar_path"]
        base_sha = compute_file_sha256(target_path) if target_path is not None else ""
        baseline_copy: Path | None = None
        if target_path is not None and target_path.is_file():
            baseline_copy = run_dir / "input" / "baseline.md"
            shutil.copyfile(target_path, baseline_copy)

        output_path = (run_dir / "output" / policy.output_filename).resolve()
        sidecar_out = (run_dir / "output" / "alert_drafts.json").resolve() if sidecar_path is not None else None
        py_exe = resolve_python_exe(portable_root=portable_root)
        task_md = build_task_markdown(
            run_id=run_id, task_type=policy.task_type, target_id=target["target_id"], workspace_dir=eff_ws,
            data_dir=eff_dd, run_dir=run_dir, output_path=output_path, python_exe=py_exe,
            user_prompt=user_prompt, baseline_path=baseline_copy, sidecar_output_path=sidecar_out,
        )
        atomic_write_text(run_dir / "task.md", task_md)
        call_mode = str(host_info.get("call_mode") or ("alma" if host_info["id"].startswith("alma") else ("hana" if host_info["id"] == "hana" else ("cli" if host_info["id"] in ("claude_code", "codex", "gemini_cli") else ("file-semi-auto" if host_info["id"] == "workbuddy" else "clipboard")))))
        run: dict[str, Any] = {
            "run_id": run_id, "task_type": policy.task_type, "target_id": target["target_id"], "slot_key": target["slot_key"],
            "host_id": host_info["id"], "host_tier": int(host_info["tier"]), "call_mode": call_mode, "status": "CREATED", "pid": None,
            "fresh_session": True,
            "workspace_dir": to_posix_path(eff_ws), "data_dir": to_posix_path(eff_dd), "run_dir": to_posix_path(run_dir),
            "output_path": to_posix_path(output_path), "target_path": to_posix_path(target_path) if target_path is not None else "",
            "sidecar_path": to_posix_path(sidecar_path) if sidecar_path is not None else "",
            "base_sha256": base_sha, "python_exe": py_exe, "created_at": now_iso(), "created_ts": time.time(), "updated_at": now_iso(),
        }
        _save_run(run_dir, run)
    finally:
        _release_slot_lock(eff_runs, target["slot_key"], run_id)

    if auto_dispatch:
        trans = host_info.get("transport") if isinstance(host_info.get("transport"), Mapping) else {}
        try:
            if call_mode == "alma":
                bslug = str(host_info.get("alma_bot_slug") or (host_info["id"].split("::", 1)[1] if "::" in host_info["id"] else ""))
                AlmaBotAdapter().dispatch(
                    run, run_dir, bot_slug=bslug, alma_url=str(host_info.get("base_url") or ""),
                    dm_thread_id=str(host_info.get("dm_thread_id") or ""), runs_dir=eff_runs, data_dir=eff_dd, http_request=http_request,
                )
            elif call_mode == "hana":
                eff_agent = hana_agent_id or str(host_info.get("hana_agent_id") or host_res.get("preferred_hana_agent") or "")
                HanaAdapter().dispatch(run, run_dir, hana_home=hana_home, agent_id=eff_agent, http_request=http_request, ws_sender=ws_sender)
            elif call_mode == "http":
                eff_port = int(panel_port or host_info.get("panel_port") or resolve_runtime_port(portable_root=portable_root, default=8810))
                HttpAgentAdapter().dispatch(run, run_dir, http_url=str(trans.get("http_url") or ""), panel_port=eff_port, http_request=http_request)
                if auto_commit and run.get("status") == "RUNNING" and output_path.is_file() and output_path.stat().st_size > 0:
                    commit_res = commit_run_output(run_id, runs_dir=eff_runs, workspace_dir=eff_ws, data_dir=eff_dd)
                    return {"ok": bool(commit_res.get("ok")), **(_load_run_safe(run_dir) or run), "commit_result": commit_res}
            elif call_mode == "cli":
                CliSubprocessAdapter().dispatch(run, run_dir, executable=host_info["executable"], cli_args=trans.get("cli_args") or None, timeout_s=cli_timeout_s, subprocess_runner=subprocess_runner)
                if auto_commit and run.get("status") == "RUNNING" and output_path.is_file() and output_path.stat().st_size > 0:
                    commit_res = commit_run_output(run_id, runs_dir=eff_runs, workspace_dir=eff_ws, data_dir=eff_dd)
                    return {"ok": bool(commit_res.get("ok")), **(_load_run_safe(run_dir) or run), "commit_result": commit_res}
            elif call_mode == "file-semi-auto":
                LocalWatchAdapter().dispatch(run, run_dir)
            else:
                ClipboardManualAdapter().dispatch(run, run_dir, task_md)
        except AgentBridgeError as exc:
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": exc.code, "error": redact_text(exc.message, max_len=240)})
            _save_run(run_dir, run)
            raise
        except Exception as exc:  # noqa: BLE001
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "DISPATCH_ERROR", "error": redact_text(str(exc), max_len=240)})
            _save_run(run_dir, run)
            return {"ok": False, **run}
    return {"ok": run.get("status") != "FAILED", **run}


def get_run_status(
    run_id: str, *, runs_dir: Path | str | None = None, workspace_dir: Path | str | None = None,
    data_dir: Path | str | None = None, auto_commit: bool = True, stability_s: float = 0.8,
    hana_home: Path | str | None = None, http_request: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    eff_runs = resolve_runs_dir(runs_dir, data_dir=data_dir)
    run_dir = (eff_runs / str(run_id or "").strip()).resolve()
    if eff_runs not in run_dir.parents: raise AgentBridgeError("INVALID_RUN_ID", f"非法工单 ID: {run_id!r}")
    if not (run := _load_run_safe(run_dir)): raise AgentBridgeError("RUN_NOT_FOUND", f"未找到工单: {run_id}")
    status, out_file = str(run.get("status") or "").upper(), Path(str(run.get("output_path") or ""))
    mode, hid = str(run.get("call_mode") or ""), str(run.get("host_id") or "")
    if status in (_ACTIVE_STATES | {"CREATED"}):
        created_ts = float(run.get("created_ts") or 0.0)
        if created_ts > 0 and (time.time() - created_ts) > SLOT_LEASE_TTL_S:
            run.update({"status": "EXPIRED", "finished_at": now_iso(), "error_code": "LEASE_EXPIRED", "error": "工单超过 10 分钟租约已自动过期"})
            _save_run(run_dir, run); return {"ok": False, **run}
        if status == "RUNNING" and (pid := run.get("pid")) is not None and not is_pid_alive(pid) and (not out_file.is_file() or out_file.stat().st_size == 0):
            run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "PROCESS_EXITED", "error": f"后台进程已退出且未产出文件 (pid={pid})"})
            _save_run(run_dir, run); return {"ok": False, **run}
    if (status == "WAITING_OUTPUT" or (status == "RUNNING" and mode == "http")) and auto_commit and out_file.is_file() and out_file.stat().st_size > 0:
        if max(0.0, time.time() - out_file.stat().st_mtime) >= stability_s:
            commit_res = commit_run_output(run_id, runs_dir=eff_runs, workspace_dir=workspace_dir, data_dir=data_dir)
            return {"ok": bool(commit_res.get("ok")), **(_load_run_safe(run_dir) or run), "commit_result": commit_res}
    if status == "RUNNING" and (mode == "alma" or hid.startswith("alma")):
        apoll = AlmaBotAdapter().poll(run, http_request=http_request)
        if apoll.get("poll_ok") and not apoll.get("is_streaming"):
            if auto_commit and out_file.is_file() and out_file.stat().st_size > 0:
                commit_res = commit_run_output(run_id, runs_dir=eff_runs, workspace_dir=workspace_dir, data_dir=data_dir)
                return {"ok": bool(commit_res.get("ok")), **(_load_run_safe(run_dir) or run), "alma_poll": apoll, "commit_result": commit_res}
            if apoll.get("state") in ("error", "failed", "stopped", "cancelled"):
                run.update({"status": "FAILED", "finished_at": now_iso(), "error_code": "ALMA_RUN_FAILED", "error": apoll.get("error") or f"Alma 会话异常结束 ({apoll.get('state')})"})
                _save_run(run_dir, run); return {"ok": False, **run, "alma_poll": apoll}
        return {"ok": True, **run, "alma_poll": apoll}
    if status == "RUNNING" and (mode == "hana" or hid == "hana" or hid.startswith("hana::")):
        poll_info = HanaAdapter().poll(run, hana_home=hana_home, http_request=http_request)
        if auto_commit and poll_info.get("poll_ok") and not poll_info.get("is_streaming") and out_file.is_file() and out_file.stat().st_size > 0:
            commit_res = commit_run_output(run_id, runs_dir=eff_runs, workspace_dir=workspace_dir, data_dir=data_dir)
            return {"ok": bool(commit_res.get("ok")), **(_load_run_safe(run_dir) or run), "hana_poll": poll_info, "commit_result": commit_res}
        return {"ok": True, **run, "hana_poll": poll_info}
    return {"ok": status != "FAILED", **run}


def list_runs(*, runs_dir: Path | str | None = None, data_dir: Path | str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    eff_runs = resolve_runs_dir(runs_dir, data_dir=data_dir)
    if not eff_runs.is_dir(): return []
    rows = [doc for child in eff_runs.iterdir() if child.is_dir() and (doc := _load_run_safe(child))]
    rows.sort(key=lambda r: float(r.get("created_ts") or 0.0), reverse=True)
    return rows[:max(1, int(limit))]


def cancel_run(run_id: str, *, runs_dir: Path | str | None = None, data_dir: Path | str | None = None, abort_live: bool = False) -> dict[str, Any]:
    eff_runs = resolve_runs_dir(runs_dir, data_dir=data_dir)
    run_dir = (eff_runs / str(run_id or "").strip()).resolve()
    if eff_runs not in run_dir.parents: raise AgentBridgeError("INVALID_RUN_ID", f"非法工单 ID: {run_id!r}")
    from app.core._file_io import exclusive_lock  # noqa: PLC0415
    with exclusive_lock(run_dir / ".commit.lock", timeout_s=5.0):
        if not (run := _load_run_safe(run_dir)): raise AgentBridgeError("RUN_NOT_FOUND", f"未找到工单: {run_id}")
        if str(run.get("status") or "").upper() in _ACTIVE_STATES | {"CREATED"}:
            run.update({"status": "CANCELLED", "finished_at": now_iso(), "updated_at": now_iso()})
            atomic_write_json(run_dir / "run.json", run)
    if abort_live:
        with _ACTIVE_CLI_LOCK: proc = _ACTIVE_CLI_PROCS.pop(str(run_id), None)
        if proc is not None and proc.poll() is None:
            _kill_proc_tree(proc)
        hid, mode = str(run.get("host_id") or ""), str(run.get("call_mode") or "")
        if (mode == "alma" or hid.startswith("alma")) and run.get("session_id"):
            AlmaBotAdapter().abort(run, ws_sender=_default_ws_send)
        if (mode == "hana" or hid == "hana" or hid.startswith("hana::")) and run.get("session_id") and (info := read_hana_server_info()):
            with contextlib.suppress(Exception):
                with httpx.Client(trust_env=False, timeout=2.0) as cli:
                    cli.post(f"{info['base_url']}/api/sessions/{run['session_id']}/abort", headers={"Authorization": f"Bearer {info['token']}"})
    return {"ok": True, **run}

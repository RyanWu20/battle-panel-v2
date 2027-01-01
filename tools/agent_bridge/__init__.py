# -*- coding: utf-8 -*-
"""tools/agent_bridge · 无 API 订阅制 AI 宿主桥接与动态自注册底座。"""
from __future__ import annotations

from tools.agent_bridge._common import (
    AgentBridgeError, resolve_python_exe, resolve_runtime_port, to_posix_path,
)
from tools.agent_bridge.alma_adapter import AlmaBotAdapter, assert_fresh_isolated_session, probe_alma_host
from tools.agent_bridge.commit import (
    BP_ENVELOPE_RE, clean_model_output, commit_run_output, compute_file_sha256,
    format_bp_envelope, parse_bp_envelope, validate_task_output,
)
from tools.agent_bridge.fast_ask import (
    build_fast_inline_prompt, clear_fast_host_cache, extract_last_assistant_text, resolve_fast_host, stream_fast_ask,
)
from tools.agent_bridge.hosts import (
    HANA_PROBE_TIMEOUT_S, HOST_PRIORITY, HOST_SPECS, detect_hosts, enrich_hosts_snapshot,
    load_host_preferences, probe_host, resolve_active_host, resolve_host_config_path, save_host_preferences,
)
from tools.agent_bridge.locator import (
    inspect_thin_locators, install_thin_locator, remove_thin_locator, resolve_locator_dir,
)
from tools.agent_bridge.policies import (
    TASK_POLICIES, TaskPolicy, assert_commit_path_allowed, check_host_admission, get_task_policy, resolve_task_target,
)
from tools.agent_bridge.registry import (
    BP_PAIR_ENVELOPE_RE, EXPIRED_RETENTION_S, PAIR_TTL_DEFAULT_S, RESERVED_AGENT_KEYS,
    VALID_CALL_MODES, WEB_DEFAULT_AGENT_KEY, build_pairing_prompt, build_runtime_endpoints,
    claim_pairing, confirm_pairing, init_pairing, is_valid_agent_key, load_registry,
    make_agent_key, norm_slug, pair_via_clipboard, reap_expired_pairs,
    remove_registered_agent, resolve_and_sanitize_cli_bin, resolve_registry_path,
    set_registry_active_key, validate_loopback_http_url,
)
from tools.agent_bridge.runner import (
    CliSubprocessAdapter, ClipboardManualAdapter, HanaAdapter, HttpAgentAdapter, LocalWatchAdapter,
    build_cli_command, build_task_markdown, cancel_run, create_and_dispatch_run,
    gc_old_runs, get_run_status, list_runs, resolve_runs_dir, spawn_cli_async,
)

__all__ = [
    "AgentBridgeError", "AlmaBotAdapter", "BP_ENVELOPE_RE", "BP_PAIR_ENVELOPE_RE", "CliSubprocessAdapter",
    "ClipboardManualAdapter", "EXPIRED_RETENTION_S", "HANA_PROBE_TIMEOUT_S", "HOST_PRIORITY",
    "HOST_SPECS", "HanaAdapter", "HttpAgentAdapter", "LocalWatchAdapter", "PAIR_TTL_DEFAULT_S",
    "RESERVED_AGENT_KEYS", "TASK_POLICIES", "TaskPolicy", "VALID_CALL_MODES", "WEB_DEFAULT_AGENT_KEY",
    "assert_commit_path_allowed", "assert_fresh_isolated_session", "build_cli_command", "build_pairing_prompt", "build_runtime_endpoints",
    "build_task_markdown", "cancel_run", "check_host_admission", "claim_pairing", "clean_model_output",
    "commit_run_output", "compute_file_sha256", "confirm_pairing", "create_and_dispatch_run",
    "detect_hosts", "enrich_hosts_snapshot", "format_bp_envelope", "gc_old_runs", "get_run_status",
    "get_task_policy", "init_pairing", "inspect_thin_locators", "install_thin_locator", "is_valid_agent_key",
    "list_runs", "load_host_preferences", "load_registry", "make_agent_key", "norm_slug",
    "pair_via_clipboard", "parse_bp_envelope", "probe_alma_host", "probe_host", "reap_expired_pairs", "remove_registered_agent",
    "remove_thin_locator", "resolve_active_host", "resolve_and_sanitize_cli_bin", "resolve_host_config_path",
    "resolve_locator_dir", "resolve_python_exe", "resolve_registry_path", "resolve_runs_dir",
    "resolve_runtime_port", "resolve_task_target", "save_host_preferences", "set_registry_active_key",
    "spawn_cli_async", "stream_fast_ask", "to_posix_path", "validate_loopback_http_url", "validate_task_output",
]

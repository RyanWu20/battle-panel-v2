#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Alma 专职金融助手统一薄入口 CLI（纯标准库、强制 UTF-8、零 cwd 依赖、看盘房物理门禁）。

物理门禁：
  当环境变量 `$ALMA_THREAD_ID` 命中任何 Agent Arena 绑定看盘房线程（含 `my7lft272aa85ocwpyu`）时，
  在顶部硬拒绝一切命令并返回 Exit Code 2，杜绝看盘房/历史盲测串读实盘或实时盘面。
"""
from __future__ import annotations

import argparse, io, json, math, os, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
_PANEL_V2_ROOT = _THIS_DIR.parents[1]
if str(_PANEL_V2_ROOT) not in sys.path:
    sys.path.insert(0, str(_PANEL_V2_ROOT))

from tools.fin_assistant import fin_paths  # noqa: E402

EXIT_OK = 0
EXIT_ERR = 1
EXIT_WATCHROOM_FORBIDDEN = 2


def _force_utf8_stdio() -> None:
    for attr in ("stdout", "stderr"):
        stream = getattr(sys, attr, None)
        if stream is None:
            continue
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
                continue
            except Exception:  # noqa: BLE001
                pass
        buf = getattr(stream, "buffer", None)
        if buf is not None:
            try:
                setattr(sys, attr, io.TextIOWrapper(buf, encoding="utf-8", errors="replace", line_buffering=True))
            except Exception:  # noqa: BLE001
                pass


def _emit_json(payload: dict[str, Any], *, stream: Any = None) -> None:
    out = stream if stream is not None else sys.stdout
    out.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    out.flush()


def collect_arena_watchroom_threads() -> dict[str, str]:
    """返回 {watchroom_thread_id: seat_label} 映射（静态兜底 + 环境变量 + registry.json 实时绑定）。"""
    protected: dict[str, str] = {tid: "xiatian(pinned)" for tid in fin_paths.PINNED_ARENA_WATCHROOM_THREADS}
    extra_env = os.environ.get("FIN_ARENA_WATCHROOM_THREADS", "").strip()
    if extra_env:
        for raw in extra_env.split(","):
            if tid := raw.strip():
                protected.setdefault(tid, "env_override")
    reg_path = fin_paths.arena_registry_path()
    if reg_path.is_file():
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8-sig"))
            agents = reg.get("agents") if isinstance(reg, dict) else None
            if isinstance(agents, dict):
                for seat_id, seat in agents.items():
                    if not isinstance(seat, dict):
                        continue
                    for field in ("bound_session", "wake_contract", "last_wake_delivery"):
                        sub = seat.get(field)
                        if isinstance(sub, dict):
                            sid = str(sub.get("session_id") or "").strip()
                            if sid:
                                protected[sid] = str(seat_id)
        except Exception:  # noqa: BLE001
            pass
    return protected


def check_watchroom_guard(thread_id: str | None = None) -> dict[str, Any] | None:
    tid = (os.environ.get("ALMA_THREAD_ID", "") if thread_id is None else thread_id).strip()
    if not tid:
        return None
    protected = collect_arena_watchroom_threads()
    if tid not in protected:
        return None
    seat_id = protected[tid]
    return {
        "ok": False,
        "exit_code": EXIT_WATCHROOM_FORBIDDEN,
        "error": "ARENA_WATCHROOM_FORBIDDEN",
        "thread_id": tid,
        "seat_id": seat_id,
        "detail": (
            f"物理门禁拦截：当前线程 ALMA_THREAD_ID={tid} 属于 Agent Arena 专属看盘房（席位 {seat_id}），"
            "硬拒绝执行实盘账本、个股排雷与面板状态查询命令（Exit 2）。看盘房请仅使用 arena_client.py。"
        ),
    }


def _loopback_get_json(url: str, *, timeout: float = 5.0) -> dict[str, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"非对象 JSON 响应: {url}")
    return data


def _resolve_target_seat(seats: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    q = (query or "xiatian").strip().lower()
    aliases = {"summer": "xiatian", "夏天": "xiatian", "夏天猫猫": "xiatian", "bot_8300acc8f9": "xiatian"}
    norm_q = aliases.get(q, q)
    for s in seats:
        if not isinstance(s, dict):
            continue
        aid = str(s.get("agent_id") or "").strip().lower()
        nm = str(s.get("name") or "").strip().lower()
        bs = s.get("bound_session") if isinstance(s.get("bound_session"), dict) else {}
        wc = s.get("wake_contract") if isinstance(s.get("wake_contract"), dict) else {}
        candidates = {
            aid, nm,
            str(bs.get("agent_id") or "").strip().lower(),
            str(bs.get("agent_name") or "").strip().lower(),
            str(wc.get("bot_slug") or "").strip().lower(),
            str(wc.get("bot_id") or "").strip().lower(),
        }
        if q in candidates or norm_q in candidates:
            return s
    return None


def cmd_arena_peek(args: argparse.Namespace) -> int:
    base_url = (args.panel_url or fin_paths.panel_api_base()).rstrip("/")
    target_q = (args.agent or "xiatian").strip()
    try:
        state_doc = _loopback_get_json(f"{base_url}/api/p/agent_arena/state", timeout=args.timeout)
        seats = state_doc.get("seats") if isinstance(state_doc.get("seats"), list) else []
        matched = _resolve_target_seat(seats, target_q)
        seat_id = str(matched.get("agent_id")) if matched else target_q
        if str(state_doc.get("active_agent_id") or "") != seat_id:
            qs = urllib.parse.urlencode({"agent_id": seat_id})
            state_doc = _loopback_get_json(f"{base_url}/api/p/agent_arena/state?{qs}", timeout=args.timeout)
            seats = state_doc.get("seats") if isinstance(state_doc.get("seats"), list) else seats
            matched = _resolve_target_seat(seats, seat_id) or (state_doc.get("seat") if isinstance(state_doc.get("seat"), dict) else None)
    except urllib.error.URLError as exc:
        _emit_json({"ok": False, "error": "PANEL_UNREACHABLE", "panel_url": base_url, "detail": f"无法连接作战面板只读接口: {exc}"})
        return EXIT_ERR
    except Exception as exc:  # noqa: BLE001
        _emit_json({"ok": False, "error": "ARENA_PEEK_FAILED", "panel_url": base_url, "detail": str(exc)})
        return EXIT_ERR

    seat = state_doc.get("seat") if isinstance(state_doc.get("seat"), dict) and str(state_doc["seat"].get("agent_id") or "") == seat_id else (matched or {})
    if not seat:
        _emit_json({"ok": False, "error": "SEAT_NOT_FOUND", "requested_agent": target_q, "available_seats": [s.get("agent_id") for s in seats if isinstance(s, dict)]})
        return EXIT_ERR

    acct = state_doc.get("account") if isinstance(state_doc.get("account"), dict) else {}
    positions = acct.get("positions") if isinstance(acct.get("positions"), list) else []
    cond_orders = acct.get("active_cond_orders") if isinstance(acct.get("active_cond_orders"), list) else []
    wake_rules = state_doc.get("wake_rules") if isinstance(state_doc.get("wake_rules"), list) else []
    inbox = state_doc.get("wake_inbox") if isinstance(state_doc.get("wake_inbox"), list) else []
    latest_ev = inbox[0] if inbox and isinstance(inbox[0], dict) else {}
    bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
    wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else {}
    onboard = seat.get("onboarding") if isinstance(seat.get("onboarding"), dict) else {}
    ap = seat.get("ap") if isinstance(seat.get("ap"), dict) else {}

    equity = acct.get("equity")
    ret_pct = acct.get("return_pct")
    summary_cn = (
        f"【竞技场训练仓 arena_sim · 只读战绩】席位 {seat.get('name') or seat_id}({seat_id})｜"
        f"状态 {seat.get('status') or 'UNKNOWN'} · epoch={seat.get('session_epoch')}｜"
        f"总权益 {equity if equity is not None else '—'}（收益率 {ret_pct if ret_pct is not None else '—'}%）｜"
        f"在持 {len(positions)} 只 · 条件单 {len(cond_orders)} 条 · 活跃哨兵 {len(wake_rules)} 条"
    )
    _emit_json({
        "ok": True,
        "ledger_scope": "arena_sim",
        "isolation_note": "本数据为竞技场模拟训练仓(arena_sim)只读快照，与主人实盘仓(real)物理隔离、严禁混算。",
        "agent_id": seat.get("agent_id") or seat_id,
        "seat_name": seat.get("name") or "",
        "bot_slug": wc.get("bot_slug") or bs.get("agent_id") or "",
        "watchroom_thread_id": wc.get("session_id") or bs.get("session_id") or "",
        "status": seat.get("status") or "",
        "session_epoch": seat.get("session_epoch"),
        "onboarding": {"status": onboard.get("status"), "graduated": onboard.get("graduated"), "badge": onboard.get("badge")},
        "ap": ap,
        "arena_sim_account": {
            "uid": acct.get("uid"),
            "initial_cash": acct.get("initial_cash"),
            "cash": acct.get("cash"),
            "market_value": acct.get("market_value"),
            "equity": equity,
            "return_pct": ret_pct,
            "realized_pnl": acct.get("realized_pnl"),
            "positions_count": len(positions),
            "positions": positions,
            "active_cond_orders_count": len(cond_orders),
        },
        "wake_rules_count": len(wake_rules),
        "wake_rules": [
            {"rule_id": r.get("rule_id"), "type": r.get("type"), "ts_code": r.get("ts_code"), "threshold": r.get("threshold"), "note": r.get("note")}
            for r in wake_rules if isinstance(r, dict)
        ],
        "dojo_count": len(seat.get("dojo_uids") or ()),
        "replay_count": len(seat.get("replay_uids") or ()),
        "latest_pulse": {
            "rule_id": latest_ev.get("rule_id"),
            "ts": latest_ev.get("ts"),
            "trade_date": latest_ev.get("trade_date"),
            "summary": latest_ev.get("summary"),
        } if latest_ev else None,
        "summary_cn": summary_cn,
    })
    return EXIT_OK


def _valid_num(v: Any, *, allow_none: bool = False) -> bool:
    if v is None: return allow_none
    if isinstance(v, bool): return False
    try: return math.isfinite(f := float(v)) and f >= 0
    except (TypeError, ValueError): return False


def _pos_fp(rows: list[dict[str, Any]]) -> list[tuple[str, int, float | None]]:
    return sorted((str(p.get("code6") or str(p.get("code") or "").split(".", 1)[0]).strip(), int(float(p.get("qty") or 0)), round(float(p["cost_price"]), 4) if p.get("cost_price") is not None else None) for p in rows)


def cmd_ledger_status(_args: argparse.Namespace) -> int:
    ssot_path, mirror_path = fin_paths.real_ledger_ssot_path(), fin_paths.real_account_mirror_path()
    if not ssot_path.is_file():
        _emit_json({"ok": False, "ledger_scope": "real", "status": "MISSING", "error": "MISSING", "ledger_missing": True, "ledger_corrupt": False, "ssot_path": fin_paths.to_posix(ssot_path), "mirror_path": fin_paths.to_posix(mirror_path), "detail": f"实盘账本 SSOT 文件缺失（MISSING）：{ssot_path}；严禁静默当空仓处理！"})
        return EXIT_ERR
    try: doc = json.loads(ssot_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        _emit_json({"ok": False, "ledger_scope": "real", "status": "CORRUPT", "error": "CORRUPT", "ledger_missing": False, "ledger_corrupt": True, "ssot_path": fin_paths.to_posix(ssot_path), "detail": f"实盘账本 SSOT JSON 损坏: {exc}"})
        return EXIT_ERR
    bad = ""
    if not isinstance(doc, dict) or not isinstance(doc.get("positions"), list) or not isinstance(doc.get("trades"), list):
        bad = "实盘账本 SSOT 顶层非对象或缺少 positions/trades 列表"
    elif "closed" in doc and not isinstance(doc.get("closed"), list):
        bad = "实盘账本 SSOT closed 字段非列表"
    elif any(not isinstance(p, dict) or not str(p.get("code") or p.get("code6") or "").strip() or "qty" not in p or not _valid_num(p.get("qty")) or not _valid_num(p.get("cost_price"), allow_none=True) for p in doc["positions"]):
        bad = "实盘账本 SSOT 持仓条目结构或数值非法"
    elif any(not isinstance(t, dict) for t in doc["trades"]) or any(not isinstance(c, dict) for c in (doc.get("closed") or ())):
        bad = "实盘账本 SSOT 交割/平仓条目非对象"
    if bad:
        _emit_json({"ok": False, "ledger_scope": "real", "status": "CORRUPT", "error": "CORRUPT", "ledger_missing": False, "ledger_corrupt": True, "ssot_path": fin_paths.to_posix(ssot_path), "detail": bad})
        return EXIT_ERR

    positions = [p for p in doc["positions"] if float(p.get("qty") or 0) > 0]
    trades, closed, updated_at = list(doc["trades"]), list(doc.get("closed") or ()), str(doc.get("updated_at") or "")
    mirror_ok, mirror_status = False, "MISSING"
    if mirror_path.is_file():
        try:
            mdoc = json.loads(mirror_path.read_text(encoding="utf-8-sig"))
            if not isinstance(mdoc, dict) or not isinstance(mdoc.get("positions"), list) or not isinstance(mdoc.get("trades"), list):
                mirror_status = "CORRUPT"
            else:
                mmeta = mdoc.get("meta") if isinstance(mdoc.get("meta"), dict) else {}
                mpos = [p for p in mdoc["positions"] if isinstance(p, dict) and _valid_num(p.get("qty")) and float(p.get("qty") or 0) > 0]
                raw_mst = str(mmeta.get("status") or "UNKNOWN")
                mirror_ok = bool(mmeta.get("is_ledger") is True and raw_mst == "CONFIRMED" and str(mmeta.get("updated_at") or "") == updated_at and len(mdoc["trades"]) == len(trades) and len(mdoc.get("closed") or ()) == len(closed) and _pos_fp(positions) == _pos_fp(mpos))
                mirror_status = "OK" if mirror_ok else ("DRIFT" if raw_mst == "CONFIRMED" else raw_mst)
        except Exception:  # noqa: BLE001
            mirror_status = "CORRUPT"

    eff_status = "CONFIRMED" if mirror_ok else f"MIRROR_{mirror_status}"
    hold_desc = f"在持 {len(positions)} 只" if positions else "已确认空仓（0 只持仓）"
    payload: dict[str, Any] = {
        "ok": mirror_ok, "ledger_scope": "real", "status": eff_status, "ssot_status": "CONFIRMED",
        "ledger_missing": False, "ledger_corrupt": False, "read_only_for_trading": True,
        "ssot_path": fin_paths.to_posix(ssot_path), "mirror_path": fin_paths.to_posix(mirror_path),
        "mirror_status": mirror_status, "mirror_in_sync": mirror_ok, "updated_at": updated_at,
        "counts": {"positions": len(positions), "trades": len(trades)},
        "positions": positions, "recent_trades": trades[-20:],
        "summary_cn": f"【主人实盘仓 real · {eff_status}】{hold_desc} · 累计交割单 {len(trades)} 笔 · 更新于 {updated_at or '—'}（镜像同步={'OK' if mirror_ok else mirror_status}）",
    }
    if not mirror_ok:
        payload["error"], payload["detail"] = eff_status, f"实盘 SSOT 与兼容镜像不一致 ({eff_status}): {mirror_path}"
    _emit_json(payload)
    return EXIT_OK if mirror_ok else EXIT_ERR


def cmd_paths(_args: argparse.Namespace) -> int:
    _emit_json({"ok": True, "paths": fin_paths.snapshot_dict()})
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alma_fin_cli.py", description="Alma 专职金融助手统一薄入口 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_peek = sub.add_parser("arena-peek", help="只读查看竞技场模拟训练仓战绩 (:8810/api/p/agent_arena/state)")
    p_peek.add_argument("--agent", default="xiatian", help="席位 ID 或 Bot 别名（默认 xiatian / summer）")
    p_peek.add_argument("--panel-url", default="", help="作战面板地址（默认 http://127.0.0.1:8810）")
    p_peek.add_argument("--timeout", type=float, default=5.0, help="HTTP 超时秒数")

    p_ledger = sub.add_parser("ledger", help="主人实盘只读账本查询（唯一 SSOT: data/panel_v2/real_ledger/ledger.json）")
    ledger_sub = p_ledger.add_subparsers(dest="ledger_action", required=True)
    ledger_sub.add_parser("status", help="查看实盘账本状态（文件缺失显式报 MISSING Exit 1，绝不静默当空仓）")

    sub.add_parser("paths", help="输出中立路径与现役旧目录脚本唯一映射表")
    return parser


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    # 顶部物理门禁：优先于一切子命令解析，命中看盘房线程即刻 Exit 2 硬拒绝
    if blocked := check_watchroom_guard():
        _emit_json(blocked)
        sys.stderr.write(f"[ALMA_FIN_CLI_GUARD] {blocked['detail']}\n")
        sys.stderr.flush()
        return EXIT_WATCHROOM_FORBIDDEN

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "arena-peek":
        return cmd_arena_peek(args)
    if args.command == "ledger" and args.ledger_action == "status":
        return cmd_ledger_status(args)
    if args.command == "paths":
        return cmd_paths(args)
    return EXIT_ERR


if __name__ == "__main__":
    sys.exit(main())

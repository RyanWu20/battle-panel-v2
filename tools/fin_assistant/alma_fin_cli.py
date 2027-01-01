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

from tools.fin_assistant import fin_diag, fin_ledger_wl, fin_market_intel, fin_paths, fin_review_brief  # noqa: E402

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
    if extra_env := os.environ.get("FIN_ARENA_WATCHROOM_THREADS", "").strip():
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
                        if isinstance(sub, dict) and (sid := str(sub.get("session_id") or "").strip()):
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
        "ok": False, "exit_code": EXIT_WATCHROOM_FORBIDDEN, "error": "ARENA_WATCHROOM_FORBIDDEN",
        "thread_id": tid, "seat_id": seat_id,
        "detail": (
            f"物理门禁拦截：当前线程 ALMA_THREAD_ID={tid} 属于 Agent Arena 专属看盘房（席位 {seat_id}），"
            "硬拒绝执行实盘账本、个股排雷与面板状态查询命令（Exit 2）。看盘房请仅使用 arena_client.py。"
        ),
    }


def _loopback_get_json(url: str, *, timeout: float = 5.0) -> dict[str, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError(f"非对象 JSON 响应: {url}")
    return data


def _resolve_target_seat(seats: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    q = (query or "xiatian").strip().lower()
    norm_q = {"summer": "xiatian", "夏天": "xiatian", "夏天猫猫": "xiatian", "bot_8300acc8f9": "xiatian"}.get(q, q)
    for s in seats:
        if not isinstance(s, dict):
            continue
        bs = s.get("bound_session") if isinstance(s.get("bound_session"), dict) else {}
        wc = s.get("wake_contract") if isinstance(s.get("wake_contract"), dict) else {}
        candidates = {
            str(s.get("agent_id") or "").strip().lower(), str(s.get("name") or "").strip().lower(),
            str(bs.get("agent_id") or "").strip().lower(), str(bs.get("agent_name") or "").strip().lower(),
            str(wc.get("bot_slug") or "").strip().lower(), str(wc.get("bot_id") or "").strip().lower(),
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

    equity, ret_pct = acct.get("equity"), acct.get("return_pct")
    summary_cn = (
        f"【竞技场训练仓 arena_sim · 只读战绩】席位 {seat.get('name') or seat_id}({seat_id})｜"
        f"状态 {seat.get('status') or 'UNKNOWN'} · epoch={seat.get('session_epoch')}｜"
        f"总权益 {equity if equity is not None else '—'}（收益率 {ret_pct if ret_pct is not None else '—'}%）｜"
        f"在持 {len(positions)} 只 · 条件单 {len(cond_orders)} 条 · 活跃哨兵 {len(wake_rules)} 条"
    )
    _emit_json({
        "ok": True, "ledger_scope": "arena_sim",
        "isolation_note": "本数据为竞技场模拟训练仓(arena_sim)只读快照，与主人实盘仓(real)物理隔离、严禁混算。",
        "agent_id": seat.get("agent_id") or seat_id, "seat_name": seat.get("name") or "",
        "bot_slug": wc.get("bot_slug") or bs.get("agent_id") or "",
        "watchroom_thread_id": wc.get("session_id") or bs.get("session_id") or "",
        "status": seat.get("status") or "", "session_epoch": seat.get("session_epoch"),
        "onboarding": {"status": onboard.get("status"), "graduated": onboard.get("graduated"), "badge": onboard.get("badge")},
        "ap": seat.get("ap") if isinstance(seat.get("ap"), dict) else {},
        "arena_sim_account": {
            "uid": acct.get("uid"), "initial_cash": acct.get("initial_cash"), "cash": acct.get("cash"),
            "market_value": acct.get("market_value"), "equity": equity, "return_pct": ret_pct,
            "realized_pnl": acct.get("realized_pnl"), "positions_count": len(positions),
            "positions": positions, "active_cond_orders_count": len(cond_orders),
        },
        "wake_rules_count": len(wake_rules),
        "wake_rules": [{"rule_id": r.get("rule_id"), "type": r.get("type"), "ts_code": r.get("ts_code"), "threshold": r.get("threshold"), "note": r.get("note")} for r in wake_rules if isinstance(r, dict)],
        "dojo_count": len(seat.get("dojo_uids") or ()), "replay_count": len(seat.get("replay_uids") or ()),
        "latest_pulse": {"rule_id": latest_ev.get("rule_id"), "ts": latest_ev.get("ts"), "trade_date": latest_ev.get("trade_date"), "summary": latest_ev.get("summary")} if latest_ev else None,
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


def _dispatch_pair(fn, args: argparse.Namespace) -> int:
    code, payload = fn(args)
    _emit_json(payload)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alma_fin_cli.py", description="Alma 专职金融助手统一薄入口 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sd = sub.add_parser("stock-diag", help="只读单股八维事实诊断与排雷（K线骨架/砖形图DCBP/量比/CYQ/L2四档/主线v3/F10解禁+v6+DNA/实盘联动）")
    p_sd.add_argument("target", nargs="?", default="", help="A 股/ETF 代码或简称（如 600018 / 600018.SH / 上港集团）")
    p_sd.add_argument("--code", default="", help="可选显式指定标的代码或名称")
    p_sd.add_argument("--panel-url", default="", help="作战面板地址（默认 http://127.0.0.1:8810）")
    p_sd.add_argument("--timeout", type=float, default=4.5, help="HTTP 超时秒数")

    p_pd = sub.add_parser("portfolio-diag", help="只读实盘持仓（可选合并自选或指定代码）批量多维诊断与排雷")
    p_pd.add_argument("--codes", action="append", default=[], help="附加诊断代码列表（逗号分隔）")
    p_pd.add_argument("--include-watchlist", action="store_true", help="同时纳入自选股池一并诊断")
    p_pd.add_argument("--max-stocks", type=int, default=20, help="单次最大诊断标的数（默认 20）")
    p_pd.add_argument("--panel-url", default="", help="作战面板地址（默认 http://127.0.0.1:8810）")
    p_pd.add_argument("--timeout", type=float, default=4.5, help="HTTP 超时秒数")

    p_ledger = sub.add_parser("ledger", help="主人实盘账本查询与受控更新（唯一 SSOT: data/panel_v2/real_ledger/ledger.json）")
    ledger_sub = p_ledger.add_subparsers(dest="ledger_action", required=True)
    ledger_sub.add_parser("status", help="只读查看实盘账本状态（文件缺失显式报 MISSING Exit 1，绝不静默当空仓）")

    p_li = ledger_sub.add_parser("import", help="【写操作·仅凭主人口述或交割单】幂等导入实盘成交/持仓并原子同步镜像与「持仓」分组")
    p_li.add_argument("--text", default="", help="主人口述或券商交割单文本（自动剔除逆回购 888880/204*/1318* 与撤单/废单）")
    p_li.add_argument("--file", default="", help="交割单文本或 JSON 文件路径")
    p_li.add_argument("--positions-json", default="", help="结构化持仓 JSON 数组")
    p_li.add_argument("--trades-json", default="", help="结构化交割单 JSON 数组")
    p_li.add_argument("--close-code", action="append", default=[], help="清仓指定代码（qty=0）")
    p_li.add_argument("--replace-positions", action="store_true", help="以本次持仓快照全量替换在持列表")
    p_li.add_argument("--no-sync-holdings", action="store_true", help="跳过同步至自选「持仓」分组")
    p_li.add_argument("--allow-create", action="store_true", help="允许在 SSOT 处于 MISSING 时首次初始化建账")
    p_li.add_argument("--dry-run", action="store_true", help="仅解析预检，不写入磁盘")

    p_ld = ledger_sub.add_parser("delete", help="【写操作·仅凭主人指令】按 trade/position/all 删除实盘账本条目并同步镜像")
    p_ld.add_argument("--scope", choices=["trade", "position", "all"], required=True, help="删除范围")
    p_ld.add_argument("--trade-id", default="", help="当 scope=trade 时必填 trade_id")
    p_ld.add_argument("--code", default="", help="当 scope=position 时必填股票代码")

    p_wl = sub.add_parser("watchlist", help="自选股池查询与识股入池")
    wl_sub = p_wl.add_subparsers(dest="watchlist_action", required=True)
    p_wll = wl_sub.add_parser("list", help="只读查看自选股池与分组")
    p_wll.add_argument("--group", default="", help="按分组 ID 或名称过滤（如 持仓 / 自选 / 0417）")
    p_wla = wl_sub.add_parser("add", help="【写操作·仅凭主人指令】批量识股加入自选分组")
    p_wla.add_argument("--codes", action="append", default=[], help="股票代码列表（逗号或空格分隔）")
    p_wla.add_argument("--text", default="", help="从自由文本自动提取 A 股/ETF 代码或简称入池")
    p_wla.add_argument("--group", default="", help="目标分组名称或 ID（默认「自选」）")
    p_wla.add_argument("--auto-mmdd", action="store_true", help="自动归入当日 MMDD 日期分组")

    p_mp = sub.add_parser("market-pulse", help="只读盘中大盘气象（AMV 体制/动态仓位上限/情绪恐慌/主线v3梯队/宽基估值极差）")
    p_mp.add_argument("--panel-url", default="", help="作战面板地址")
    p_mp.add_argument("--timeout", type=float, default=4.5, help="HTTP 超时秒数")

    p_nw = sub.add_parser("news", help="只读 news.db 快讯与公告检索（自动穿透标注命中实盘持仓与自选股）")
    p_nw.add_argument("-q", "--query", default="", help="关键词、代码或板块过滤")
    p_nw.add_argument("--days", type=int, default=2, help="回溯天数（默认 2 天，锚定库内最新时间戳防跨零点空结果）")
    p_nw.add_argument("--limit", type=int, default=25, help="返回条数上限（默认 25）")
    p_nw.add_argument("--only-hits", action="store_true", help="仅返回穿透命中实盘持仓或自选股的消息")
    p_nw.add_argument("--no-ann", action="store_true", help="仅查快讯，不含公告表 ann_raw")

    p_cp = sub.add_parser("concept", help="只读概念追踪总表与单概念概况摘要（自动标注实盘/自选交叉）")
    p_cp.add_argument("-q", "--query", default="", help="概念名、催化关键词或成分股过滤")
    p_cp.add_argument("--slug", default="", help="查询单个概念详情卡 slug")
    p_cp.add_argument("--tier", choices=["all", "active", "watch", "archived"], default="all", help="概念分层过滤")
    p_cp.add_argument("--panel-url", default="", help="作战面板地址")
    p_cp.add_argument("--timeout", type=float, default=4.5, help="HTTP 超时秒数")

    p_rb = sub.add_parser("review-brief", help="只读最新日复盘核心结论与 story_ledger 在途主线三层证伪状态")
    p_rb.add_argument("--date", default="", help="指定日期 YYYY-MM-DD 或 YYYYMMDD（默认取最新一期）")

    p_peek = sub.add_parser("arena-peek", help="只读查看竞技场模拟训练仓战绩 (:8810/api/p/agent_arena/state)")
    p_peek.add_argument("--agent", default="xiatian", help="席位 ID 或 Bot 别名（默认 xiatian / summer）")
    p_peek.add_argument("--panel-url", default="", help="作战面板地址")
    p_peek.add_argument("--timeout", type=float, default=5.0, help="HTTP 超时秒数")

    sub.add_parser("paths", help="只读输出中立路径与现役旧目录脚本唯一映射表")
    return parser


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    # 顶部物理门禁：优先于一切子命令解析，命中看盘房线程即刻 Exit 2 硬拒绝
    if blocked := check_watchroom_guard():
        _emit_json(blocked)
        sys.stderr.write(f"[ALMA_FIN_CLI_GUARD] {blocked['detail']}\n")
        sys.stderr.flush()
        return EXIT_WATCHROOM_FORBIDDEN

    args = build_parser().parse_args(argv)
    cmd = args.command
    if cmd == "stock-diag": return _dispatch_pair(fin_diag.run_stock_diag, args)
    if cmd == "portfolio-diag": return _dispatch_pair(fin_diag.run_portfolio_diag, args)
    if cmd == "ledger":
        if args.ledger_action == "status": return cmd_ledger_status(args)
        if args.ledger_action == "import": return _dispatch_pair(fin_ledger_wl.run_ledger_import, args)
        if args.ledger_action == "delete": return _dispatch_pair(fin_ledger_wl.run_ledger_delete, args)
    if cmd == "watchlist": return _dispatch_pair(fin_ledger_wl.run_watchlist, args)
    if cmd == "market-pulse": return _dispatch_pair(fin_market_intel.run_market_pulse, args)
    if cmd == "news": return _dispatch_pair(fin_market_intel.run_news, args)
    if cmd == "concept": return _dispatch_pair(fin_market_intel.run_concept, args)
    if cmd == "review-brief": return _dispatch_pair(fin_review_brief.run_review_brief, args)
    if cmd == "arena-peek": return cmd_arena_peek(args)
    if cmd == "paths": return cmd_paths(args)
    return EXIT_ERR


if __name__ == "__main__":
    sys.exit(main())

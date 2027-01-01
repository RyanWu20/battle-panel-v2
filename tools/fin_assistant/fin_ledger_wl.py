# -*- coding: utf-8 -*-
"""fin_ledger_wl.py · 实盘账本写入口（import/delete）与自选股入池（watchlist list/add）CLI 子模块（<=450L）。

唯一写入 SSOT：`app.core.real_ledger`（自动剔除逆回购 888880/204*/1318* 与非成交行，
支持券商表格/JSON 及主人口述解析，确定性 trade_id 幂等去重，默认拒绝覆盖 MISSING，
每次写入/删除逐字节回滚原子派生 `data/panel/real_account.json` 兼容镜像并同步自选「持仓」分组）。
"""
from __future__ import annotations

import argparse, json, re
from pathlib import Path
from typing import Any
from tools.fin_assistant import fin_paths

EXIT_OK, EXIT_ERR = 0, 1
_TIME_COLON_RE = re.compile(r"\b(\d{1,2}:\d{2}(?::\d{2})?)\b")
_CLOSE_ORAL_RE = re.compile(r"(清仓|全部卖出|全卖了|平仓完毕)")
_BUY_ORAL_RE = re.compile(r"(证券买入|融资买入|担保品买入|买入|建仓|加仓|买进)")
_SELL_ORAL_RE = re.compile(r"(证券卖出|融券卖出|担保品卖出|卖出|减仓|止盈|止损)")


def _load_json_arg(raw: str | None, label: str) -> Any:
    if not raw or not str(raw).strip():
        return None
    try:
        return json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{label} 不是合法 JSON: {exc}") from exc


def _parse_oral_narration_lines(text: str, catalog: dict[str, Any], data_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """当文本不含标准表头或 JSON 时，逐行解析主人口述成交/持仓（严格剔除逆回购与撤单/废单）。"""
    from app.core import stock_extract

    positions: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    for raw_ln in str(text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        low = ln.lower()
        if any(sk in low for sk in stock_extract._SKIP_SIDE_KEYWORDS):
            continue
        if any(stock_extract.is_repo_code(m.group(1)) for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", ln)):
            continue
        stks = stock_extract.extract_stocks_from_text(ln, data_dir=data_dir)
        if len(stks) != 1:
            continue
        stk = stks[0]
        if _CLOSE_ORAL_RE.search(ln):
            positions.append({"code": stk["code"], "code6": stk["code6"], "name": stk["name"], "qty": 0, "cost_price": 0.0001})
            continue

        d8 = stock_extract.normalize_date8(ln)
        tm_m = _TIME_COLON_RE.search(ln)
        tm = stock_extract.normalize_time_hm(tm_m.group(1)) if tm_m else ""

        scrub = re.sub(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?", " ", ln)
        scrub = re.sub(r"(?<!\d)\d{8}(?!\d)", " ", scrub)
        if tm_m:
            scrub = scrub.replace(tm_m.group(0), " ")
        scrub = re.sub(r"(?:SH|SZ|BJ)?\s*" + re.escape(stk["code6"]) + r"(?:\.(?:SH|SZ|BJ))?", " ", scrub, flags=re.I)
        if stk["name"]:
            scrub = scrub.replace(stk["name"], " ")

        qty = 0
        if mq := re.search(r"(\d+(?:\.\d+)?)\s*(股|份|手)", scrub):
            mult = 100 if mq.group(2) == "手" else 1
            qty = int(round(float(mq.group(1)) * mult))
            scrub = scrub[:mq.start()] + " " + scrub[mq.end():]

        price: float | None = None
        if mp := re.search(r"(?:成交均价|成交价|均价|成本价|成本|价格|单价|@)\s*[:：=]?\s*(\d+(?:\.\d+)?)", scrub):
            price = float(mp.group(1))
        elif mp2 := re.search(r"(\d+\.\d+)\s*元?", scrub):
            price = float(mp2.group(1))
        elif qty > 0 and (mp3 := re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*元", scrub)):
            price = float(mp3.group(1))

        side = "BUY" if _BUY_ORAL_RE.search(ln) else ("SELL" if _SELL_ORAL_RE.search(ln) else "")
        if side and qty > 0 and price is not None and price > 0:
            tr = stock_extract._normalize_trade_dict(
                {"code": stk["code"], "name": stk["name"], "date": d8, "time": tm, "side": side, "qty": qty, "price": price},
                catalog,
            )
            if tr:
                trades.append(tr)
        elif not side and qty > 0 and any(k in ln for k in ("持仓", "在持", "底仓", "成本")):
            pos = stock_extract._normalize_position_dict(
                {"code": stk["code"], "name": stk["name"], "qty": qty, "cost_price": price},
                catalog,
            )
            if pos:
                positions.append(pos)
    return positions, trades


def _build_import_body(args: argparse.Namespace) -> dict[str, Any]:
    from app.core import stock_extract

    d_dir = fin_paths.data_dir()
    cat = stock_extract.load_stock_catalog(d_dir)
    body: dict[str, Any] = {
        "replace_positions": bool(getattr(args, "replace_positions", False)),
        "sync_holdings": not bool(getattr(args, "no_sync_holdings", False)),
        "allow_create": bool(getattr(args, "allow_create", False)),
    }
    texts: list[str] = []
    if getattr(args, "text", None):
        texts.append(str(args.text).strip())

    positions: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []

    if file_arg := str(getattr(args, "file", "") or "").strip():
        fp = Path(file_arg).expanduser().resolve()
        if not fp.is_file():
            raise FileNotFoundError(f"输入文件不存在: {fp}")
        raw_content = fp.read_text(encoding="utf-8-sig").strip()
        if fp.suffix.lower() == ".json" or raw_content.startswith(("{", "[")):
            doc = json.loads(raw_content)
            if isinstance(doc, dict):
                if isinstance(doc.get("positions"), list): positions.extend(doc["positions"])
                if isinstance(doc.get("trades"), list): trades.extend(doc["trades"])
                if doc.get("text"): texts.append(str(doc["text"]).strip())
            elif isinstance(doc, list):
                trades.extend(doc)
        else:
            texts.append(raw_content)

    if pos_j := _load_json_arg(getattr(args, "positions_json", None), "--positions-json"):
        if not isinstance(pos_j, list): raise ValueError("--positions-json 必须是持仓对象数组")
        positions.extend(pos_j)

    if tr_j := _load_json_arg(getattr(args, "trades_json", None), "--trades-json"):
        if not isinstance(tr_j, list): raise ValueError("--trades-json 必须是交割单对象数组")
        trades.extend(tr_j)

    for raw_close in getattr(args, "close_code", None) or ():
        for tok in str(raw_close).replace("，", ",").split(","):
            if tok := tok.strip():
                ts_code, c6 = stock_extract.normalize_ts_code(tok)
                if c6:
                    # cost_price=0.0001 使 _normalize_position_dict 放行 qty=0，从而在 real_ledger.import_ledger 触发平仓移除
                    positions.append({"code": ts_code or tok, "code6": c6, "qty": 0, "cost_price": 0.0001})

    if texts:
        joined = "\n".join(t for t in texts if t)
        tbl_parsed = stock_extract.parse_broker_records(joined, data_dir=d_dir)
        if tbl_parsed.get("trades") or tbl_parsed.get("positions"):
            body["text"] = joined
        else:
            oral_pos, oral_trs = _parse_oral_narration_lines(joined, cat, d_dir)
            positions.extend(oral_pos)
            trades.extend(oral_trs)
            if not oral_pos and not oral_trs:
                body["text"] = joined

    if positions: body["positions"] = positions
    if trades: body["trades"] = trades
    if not body.get("text") and not body.get("positions") and not body.get("trades"):
        raise ValueError("必须至少提供 --text、--file、--positions-json、--trades-json 或 --close-code 之一")
    return body


def run_ledger_import(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from app.core import real_ledger, stock_extract

    try:
        body = _build_import_body(args)
    except Exception as exc:  # noqa: BLE001
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "error": "INVALID_IMPORT_ARGS", "detail": str(exc)}

    d_dir = fin_paths.data_dir()
    cat = stock_extract.load_stock_catalog(d_dir)
    parsed = real_ledger.parse_input(text=str(body.get("text") or ""), mode="auto") if body.get("text") else {"positions": [], "trades": [], "stocks": []}
    norm_pos = list(parsed.get("positions") or []) + [
        {"code": np["code"], "code6": np["code6"], "qty": 0, "action": "CLOSE"} if int(np.get("qty") or 0) <= 0 else np
        for p in (body.get("positions") or ()) if isinstance(p, dict) and (np := stock_extract._normalize_position_dict(p, cat)) is not None
    ]
    norm_trs = list(parsed.get("trades") or []) + [
        nt for t in (body.get("trades") or ()) if isinstance(t, dict) and (nt := stock_extract._normalize_trade_dict(t, cat)) is not None
    ]

    if getattr(args, "dry_run", False):
        return EXIT_OK, {
            "ok": True, "dry_run": True, "ledger_scope": "real",
            "parsed_positions": norm_pos, "parsed_trades": norm_trs,
            "recognized_stocks": parsed.get("stocks") or [{"code": t["code"], "code6": t["code6"], "name": t["name"]} for t in norm_trs],
            "counts": {"positions": len(norm_pos), "trades": len(norm_trs)},
            "summary_cn": f"【实盘账本导入预检 dry-run · 零写盘】识别有效持仓变更 {len(norm_pos)} 条、有效成交 {len(norm_trs)} 笔（已自动剔除逆回购与非成交项）",
        }

    if not norm_pos and not norm_trs:
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "error": "NO_VALID_RECORDS", "detail": "未识别到有效 A 股/ETF 实盘成交或持仓（逆回购与非成交行已自动剔除）"}

    try:
        res = real_ledger.import_ledger(body)
    except FileNotFoundError as exc:
        return EXIT_ERR, {
            "ok": False, "ledger_scope": "real", "status": "MISSING", "error": "MISSING",
            "ledger_missing": True, "ledger_corrupt": False,
            "ssot_path": fin_paths.to_posix(fin_paths.real_ledger_ssot_path()),
            "detail": f"{exc}（默认拒绝在无底本时盲写覆盖；若确系首次建账请显式传 --allow-create）",
        }
    except ValueError as exc:
        msg = str(exc)
        is_corrupt = "CORRUPT" in msg
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "status": "CORRUPT" if is_corrupt else "INVALID_INPUT", "error": "CORRUPT" if is_corrupt else "INVALID_INPUT", "ledger_missing": False, "ledger_corrupt": is_corrupt, "detail": msg}
    except Exception as exc:  # noqa: BLE001
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "error": type(exc).__name__, "detail": str(exc)}

    active_pos = [p for p in (res.get("positions") or ()) if isinstance(p, dict) and float(p.get("qty") or 0) > 0]
    summary_cn = (
        f"【主人实盘仓 real · 已安全更新】新增成交 {res.get('added_trades', 0)} 笔（幂等跳过重复 {res.get('skipped_trades', 0)} 笔）｜"
        f"当前在持 {len(active_pos)} 只 · 同步自选「持仓」分组 {res.get('synced_holdings', 0)} 只｜real_account.json 镜像已原子同步"
    )
    return EXIT_OK, {
        "ok": True, "ledger_scope": "real", "status": res.get("status", "CONFIRMED"), "prev_status": res.get("prev_status"),
        "created_from_missing": bool(res.get("created_from_missing")),
        "added_trades": res.get("added_trades", 0), "skipped_trades": res.get("skipped_trades", 0), "synced_holdings": res.get("synced_holdings", 0),
        "counts": {"positions": len(active_pos), "trades": len(res.get("trades") or ())},
        "positions": active_pos, "recent_trades": list(res.get("trades") or ())[-15:],
        "ssot_path": fin_paths.to_posix(Path(str(res.get("ledger_path") or fin_paths.real_ledger_ssot_path()))),
        "mirror_path": fin_paths.to_posix(Path(str(res.get("mirror_path") or fin_paths.real_account_mirror_path()))),
        "mirror_in_sync": True, "summary_cn": summary_cn,
    }


def run_ledger_delete(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from app.core import real_ledger

    body = {"scope": str(args.scope or "").strip(), "trade_id": str(getattr(args, "trade_id", "") or "").strip(), "code": str(getattr(args, "code", "") or "").strip()}
    try:
        res = real_ledger.delete_entry(body)
    except FileNotFoundError as exc:
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "status": "MISSING", "error": "MISSING", "ledger_missing": True, "detail": str(exc)}
    except ValueError as exc:
        msg = str(exc); is_corrupt = "CORRUPT" in msg
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "status": "CORRUPT" if is_corrupt else "INVALID_ARGS", "error": "CORRUPT" if is_corrupt else "INVALID_ARGS", "ledger_corrupt": is_corrupt, "detail": msg}
    except Exception as exc:  # noqa: BLE001
        return EXIT_ERR, {"ok": False, "ledger_scope": "real", "error": type(exc).__name__, "detail": str(exc)}

    active_pos = [p for p in (res.get("positions") or ()) if isinstance(p, dict) and float(p.get("qty") or 0) > 0]
    return EXIT_OK, {
        "ok": True, "ledger_scope": "real", "status": "CONFIRMED", "scope": body["scope"], "deleted": res.get("deleted", 0),
        "counts": {"positions": len(active_pos), "trades": len(res.get("trades") or ())},
        "positions": active_pos, "mirror_in_sync": True,
        "summary_cn": f"【主人实盘仓 real · 已删除条目】scope={body['scope']} 共移除 {res.get('deleted', 0)} 条｜当前在持 {len(active_pos)} 只（镜像已同步）",
    }


def _resolve_watchlist_group_id(want_raw: str, groups: list[dict[str, Any]]) -> str:
    w = str(want_raw or "").strip()
    if not w: return ""
    if w in (aliases := {"持仓": "stock_holdings", "自选": "stock_default", "默认": "stock_default"}): return aliases[w]
    for g in groups:
        if isinstance(g, dict) and w in (str(g.get("id") or "").strip(), str(g.get("name") or "").strip()):
            return str(g.get("id") or "").strip()
    return w


def run_watchlist(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from app.core import real_ledger, stock_extract

    action = str(getattr(args, "watchlist_action", "list") or "list").strip()
    wpath = fin_paths.watchlist_path()
    doc: dict[str, Any] = {}
    wl_exists = wpath.is_file()
    if wl_exists:
        try:
            loaded = json.loads(wpath.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict): doc = loaded
        except Exception as exc:  # noqa: BLE001
            return EXIT_ERR, {"ok": False, "error": "WATCHLIST_CORRUPT", "missing_fields": ["watchlist_file"], "detail": f"自选文件解析失败: {exc}"}

    groups = [g for g in (doc.get("groups") or ()) if isinstance(g, dict)]
    items = [it for it in (doc.get("items") or ()) if isinstance(it, dict) and str(it.get("kind") or "stock") == "stock"]

    if action == "list":
        filter_g = _resolve_watchlist_group_id(getattr(args, "group", ""), groups)
        gname_by_id = {str(g.get("id") or ""): str(g.get("name") or g.get("id") or "") for g in groups}
        miss: list[str] = [] if wl_exists else ["watchlist_file"]
        if filter_g and gname_by_id and filter_g not in gname_by_id:
            miss.append(f"unknown_group:{filter_g}")
        filtered = []
        for it in items:
            gs = list(it.get("groups") or ([it["group"]] if it.get("group") else []))
            if filter_g and filter_g not in gs and str(it.get("group") or "") != filter_g:
                continue
            filtered.append({"code": it.get("code"), "name": it.get("name"), "group": it.get("group"), "group_name": gname_by_id.get(str(it.get("group") or ""), str(it.get("group") or "")), "groups": gs, "added_at": it.get("added_at")})
        return EXIT_OK, {
            "ok": True, "watchlist_path": fin_paths.to_posix(wpath), "filter_group": filter_g or None,
            "groups": [{"id": g.get("id"), "name": g.get("name"), "kind": g.get("kind", "stock")} for g in groups if str(g.get("kind") or "stock") == "stock"],
            "count": len(filtered), "items": filtered, "missing_fields": miss,
            "summary_cn": f"【自选股池只读快照】共 {len(filtered)} 只个股（分组过滤={filter_g or '全部'}）",
        }

    codes = [tok.strip() for raw_c in (getattr(args, "codes", None) or ()) for tok in str(raw_c).replace("，", ",").replace(" ", ",").split(",") if tok.strip()]
    parsed_items: list[dict[str, Any]] = []
    if raw_txt := str(getattr(args, "text", "") or "").strip():
        parsed_items.extend(stock_extract.parse_broker_records(raw_txt, data_dir=fin_paths.data_dir()).get("stocks") or [])
    if not codes and not parsed_items:
        return EXIT_ERR, {"ok": False, "error": "EMPTY_STOCKS", "detail": "watchlist add 需提供 --codes 或 --text（未识别到合法 A 股/ETF 代码或名称）"}

    resolved_gid = _resolve_watchlist_group_id(getattr(args, "group", ""), groups)
    try:
        res = real_ledger.batch_add_watchlist({"codes": codes, "items": parsed_items, "group": resolved_gid, "auto_mmdd": bool(getattr(args, "auto_mmdd", False))})
    except Exception as exc:  # noqa: BLE001
        return EXIT_ERR, {"ok": False, "error": type(exc).__name__, "detail": str(exc)}

    return EXIT_OK, {
        **res, "watchlist_path": fin_paths.to_posix(wpath),
        "summary_cn": f"【识股入池完成】目标分组「{res.get('group_name')}」({res.get('group')})：新增 {res.get('added', 0)} 只 · 移入 {res.get('moved', 0)} 只 · 已存在跳过 {res.get('skipped', 0)} 只",
    }

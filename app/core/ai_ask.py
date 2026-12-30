# -*- coding: utf-8 -*-
"""核心极简 AI 随手问引擎：单源只读信号卡装配 + 提示词渲染 + 无Key宿主单轮SSE快车道。"""
from __future__ import annotations

import asyncio, datetime as _dt, json, os, re, sqlite3, threading, time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core import paths, real_ledger, sim_clock, stock_extract
from app.core.contract import get_hook
from app.shared.oracle_ask_fmt import (
    BUILTIN_PROMPTS, GLOBAL_SAFETY_PREAMBLE, MAX_CLIENT_CTX_CHARS as _MAX_CLIENT_CTX_CHARS,
    MAX_HISTORY_CHARS as _MAX_HISTORY_CHARS, MAX_HISTORY_MSGS as _MAX_HISTORY_MSGS,
    MAX_STOCK_CTX_CHARS as _MAX_STOCK_CTX_CHARS, assemble_ask_messages, build_sector_cards,
    merge_stock_cards, pack_oracle_ctx as _pack_ctx, pick_prompt as _pick_prompt,
)

_MAX_NEWS_TEXT_CHARS = 2000
_JSON_MEMO_LOCK = threading.Lock()
_JSON_MEMO: dict[str, tuple[int, int, Any]] = {}
_NEWS_MEMO_LOCK = threading.Lock()
_NEWS_MEMO: dict[tuple[str, str, int], tuple[float, list[dict[str, Any]]]] = {}


def _env_path(key: str, default: Path) -> Path:
    return Path(v).expanduser().resolve() if (v := os.environ.get(key)) else default


def _data_dir() -> Path: return _env_path("PANEL_V2_DATA_DIR", paths.DATA_DIR)
def _out_dir() -> Path: return _env_path("PANEL_V2_OUT_DIR", paths.OUT_DIR)
def _panel_dir() -> Path: return _data_dir() / "panel"
def _news_db_path() -> Path: return _data_dir() / "news" / "news.db"
def _code6(raw: Any) -> str: return m.group(1) if (m := re.search(r"(\d{6})", str(raw or ""))) else ""
def _digits8(raw: Any) -> str:
    d = "".join(c for c in str(raw or "") if c.isdigit())
    return d[:8] if len(d) >= 8 else ""


def _read_json(path: Path) -> Any:
    if not path.is_file(): return None
    try:
        st, key = path.stat(), str(path.resolve())
        with _JSON_MEMO_LOCK:
            if (hit := _JSON_MEMO.get(key)) and hit[0] == st.st_mtime_ns and hit[1] == st.st_size: return hit[2]
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        with _JSON_MEMO_LOCK:
            if len(_JSON_MEMO) > 32: _JSON_MEMO.clear()
            _JSON_MEMO[key] = (st.st_mtime_ns, st.st_size, doc)
        return doc
    except Exception: return None  # noqa: BLE001


def _ro_sqlite(path: Path) -> sqlite3.Connection | None:
    if not path.is_file(): return None
    for args, kw in (((f"{path.resolve().as_uri()}?mode=ro",), {"uri": True, "timeout": 4}), ((str(path),), {"timeout": 4})):
        try:
            conn = sqlite3.connect(*args, **kw)
            if sim_clock.is_replay() and path.name == "news.db": sim_clock.apply_sqlite_time_veil(conn, "news.db")
            conn.execute("PRAGMA query_only=ON")
            return conn
        except sqlite3.Error: continue
    return None


def is_blind_replay() -> bool:
    ctx = sim_clock.get_sim_context()
    return bool(ctx is not None and ctx.mode == "replay" and ctx.blind)


def _read_watchlist() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(wl := _read_json(_panel_dir() / "watchlist.json"), dict): return [], []
    return [g for g in (wl.get("groups") or ()) if isinstance(g, dict)], [it for it in (wl.get("items") or ()) if isinstance(it, dict)]


def get_holding_code6s() -> list[str]:
    from app.shared.watchlist_groups import item_groups as _wl_item_groups
    out: set[str] = set()
    groups, items = _read_watchlist()
    hold_gids = {"stock_holdings"} | {
        str(g.get("id") or "") for g in groups
        if str(g.get("kind") or "stock") == "stock" and (str(g.get("id") or "") == "stock_holdings" or str(g.get("name") or "").strip() == "持仓")
    }
    for it in items:
        if str(it.get("kind") or "stock") == "stock" and (set(_wl_item_groups(it)) & hold_gids):
            if (c6 := _code6(it.get("code"))) and not stock_extract.is_repo_code(c6):
                out.add(c6)
    try:
        ledger = real_ledger.get_ledger()
        for pos in (ledger.get("positions") or ()) if (isinstance(ledger, dict) and ledger.get("ok") and ledger.get("status") == "CONFIRMED") else ():
            if isinstance(pos, dict) and float(pos.get("qty") or 0) > 0:
                if (c6 := _code6(pos.get("code6") or pos.get("code"))) and not stock_extract.is_repo_code(c6): out.add(c6)
    except Exception: pass  # noqa: BLE001
    return sorted(out)


def _watchlist_map() -> dict[str, dict[str, str]]:
    from app.shared.watchlist_groups import item_groups as _wl_item_groups
    groups, items = _read_watchlist()
    gname = {str(g.get("id") or ""): str(g.get("name") or g.get("id") or "") for g in groups}
    res: dict[str, dict[str, str]] = {}
    for it in items:
        if str(it.get("kind") or "stock") == "stock" and (c6 := _code6(it.get("code"))) and c6 not in res:
            gids = _wl_item_groups(it)
            is_hold = any(g == "stock_holdings" or gname.get(g, "").strip() == "持仓" for g in gids)
            res[c6] = {
                "code": str(it.get("code") or c6), "name": str(it.get("name") or ""),
                "group": " / ".join(dict.fromkeys(gname.get(g, g) for g in gids if g)) or "默认",
                "is_holding": "1" if is_hold else "",
            }
    return res


def _load_score_by_c6() -> dict[str, dict[str, Any]]:
    doc = _read_json(_out_dir() / "score" / "latest.json")
    if not isinstance(doc, dict):
        return {}
    if sim_clock.is_replay():
        wm8 = _digits8(sim_clock.daily_watermark())
        sc_d8 = _digits8((doc.get("meta") or {}).get("asof") if isinstance(doc.get("meta"), dict) else "")
        if len(wm8) != 8 or len(sc_d8) != 8 or sc_d8 > wm8:
            return {}
    rows = doc.get("rows")
    if isinstance(rows, dict):
        return {c6: v for k, v in rows.items() if isinstance(v, dict) and (c6 := _code6(k))}
    if isinstance(rows, list):
        return {c6: v for v in rows if isinstance(v, dict) and (c6 := _code6(v.get("code") or v.get("code6")))}
    return {}


def build_market_context() -> dict[str, Any]:
    if sim_clock.is_replay():
        wm8 = _digits8(sim_clock.daily_watermark())
        d_dash = f"{wm8[:4]}-{wm8[4:6]}-{wm8[6:8]}" if len(wm8) == 8 else ""
        return {"ok": True, "trade_date": d_dash, "amv_regime": {"state": "回放隔离"}, "position_cap": {"cap_pct": None, "cap": None, "reason": "回放防未来隔离"}, "mainline_top": [], "panic_summary": {}}
    pdir = _panel_dir()
    amv, cap = _read_json(pdir / "amv_regime_latest.json") or {}, _read_json(pdir / "position_cap_latest.json") or {}
    v3, panic = _read_json(pdir / "amv_mainline_v3_latest.json") or {}, _read_json(pdir / "panic_breadth.json") or {}
    top_sectors: list[dict[str, Any]] = []
    if isinstance(v3, dict) and isinstance(v3.get("by_code"), dict):
        for code, info in v3["by_code"].items():
            if isinstance(info, dict) and (grade := str(info.get("grade") or "")) in ("S", "A", "B"):
                top_sectors.append({"code": str(code), "name": str(info.get("name") or code), "grade": grade, "pct": info.get("pct"), "d1": info.get("d1")})
        top_sectors.sort(key=lambda x: ({"S": 0, "A": 1, "B": 2}.get(x["grade"], 9), -(float(x.get("pct") or 0))))
    return {
        "ok": True, "trade_date": str(amv.get("date") or amv.get("trade_date") or cap.get("date") or ""),
        "amv_regime": {"state": amv.get("state") or amv.get("regime"), "amv": amv.get("amv"), "ma10": amv.get("ma10"), "pct": amv.get("pct")} if isinstance(amv, dict) else {},
        "position_cap": {k: (cap.get(k) if isinstance(cap, dict) else None) for k in ("cap_pct", "cap", "reason")},
        "mainline_top": top_sectors[:10],
        "panic_summary": {"date": panic.get("date"), "up": panic.get("up"), "down": panic.get("down")} if isinstance(panic, dict) and panic else {},
    }


def _recent_news_for_code(c6: str, limit: int = 5, max_d8: str = "") -> list[dict[str, Any]]:
    in_rep = sim_clock.is_replay()
    if in_rep and sim_clock.stream_ts() <= 0:
        return []
    mkey = (c6, f"{sim_clock.cache_scope()}|{max_d8}|{ _news_db_path() }", limit)
    now = time.monotonic()
    with _NEWS_MEMO_LOCK:
        if (hit := _NEWS_MEMO.get(mkey)) and (now - hit[0]) < 20.0:
            return hit[1]
    if (conn := _ro_sqlite(_news_db_path())) is None:
        return []
    try:
        sql = "SELECT r.uid, r.time_text, r.trade_date, r.title, t.usability FROM news_raw r LEFT JOIN news_tag t ON t.uid = r.uid WHERE r.trade_date <> '' AND r.stock_codes LIKE ?"
        params: list[Any] = [f"%{c6}%"]
        if len(max_d8) == 8:
            try:
                lo_d8 = (_dt.datetime.strptime(max_d8, "%Y%m%d") - _dt.timedelta(days=18)).strftime("%Y%m%d")
                sql += " AND r.trade_date >= ? AND r.trade_date <= ?"
                params.extend([lo_d8, max_d8])
            except ValueError:
                sql += " AND r.trade_date <= ?"
                params.append(max_d8)
        rows = conn.execute(sql + " ORDER BY r.source_ts DESC LIMIT ?", (*params, limit)).fetchall()
        res = [{"uid": r[0], "time": r[1] or r[2] or "", "title": str(r[3] or "")[:100], "usability": r[4] or ""} for r in rows]
        with _NEWS_MEMO_LOCK:
            if len(_NEWS_MEMO) > 64:
                _NEWS_MEMO.clear()
            _NEWS_MEMO[mkey] = (now, res)
        return res
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _summarize_bars(bars: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [b for b in (bars or ()) if isinstance(b, dict) and b.get("c") is not None]
    if not valid:
        return {}
    closes = [float(b["c"]) for b in valid]
    highs, lows = [float(b.get("h") or b["c"]) for b in valid], [float(b.get("l") or b["c"]) for b in valid]
    last, prev_c = valid[-1], closes[-2] if len(closes) >= 2 else None
    return {
        "last_date": last.get("t") or last.get("date") or "", "close": round(closes[-1], 3),
        "pct": round((closes[-1] / prev_c - 1) * 100, 2) if prev_c and prev_c > 0 else last.get("pct"),
        "chg_5d_pct": round((closes[-1] / closes[-6] - 1) * 100, 2) if len(closes) >= 6 and closes[-6] > 0 else None,
        "ma5": round(sum(closes[-5:]) / min(len(closes), 5), 3), "ma20": round(sum(closes[-20:]) / min(len(closes), 20), 3),
        "high_20d": round(max(highs), 3), "low_20d": round(min(lows), 3), "bars_count": len(valid),
    }


def build_stock_context(code: str, name: str = "") -> dict[str, Any]:
    resolved = stock_extract.resolve_stock_item(code, name, require_in_catalog=False) or {}
    ts_code = str(resolved.get("code") or code or "").strip().upper()
    c6, stk_name, degraded = str(resolved.get("code6") or _code6(ts_code)), str(resolved.get("name") or name or ts_code), []
    in_rep = sim_clock.is_replay()
    rep_d8 = _digits8(getattr(sim_clock.get_sim_context(), "as_of_date", "")) or _digits8(sim_clock.daily_watermark()) if in_rep else ""
    pdir = _panel_dir()
    amv = (_read_json(pdir / "amv_regime_latest.json") or {}) if not in_rep else {}
    cap = (_read_json(pdir / "position_cap_latest.json") or {}) if not in_rep else {}
    v3 = (_read_json(pdir / "amv_mainline_v3_latest.json") or {}) if not in_rep else {}
    score_map, wl_map = _load_score_by_c6(), _watchlist_map()
    sc = score_map.get(c6) or {}

    deck_doc: dict[str, Any] = {}
    if callable(deck_fn := get_hook("kline.oracle_deck")) and ts_code:
        try:
            deck_doc = deck_fn(ts_code) or {}
        except Exception:  # noqa: BLE001
            degraded.append("kline.oracle_deck")

    kline_summary, dna_summary, f10_summary = {}, dict(deck_doc.get("dna") or {}), dict(deck_doc.get("f10_fast") or {})
    if deck_doc.get("ok"):
        kline_summary = {"last_date": deck_doc.get("asof"), "close": deck_doc.get("close"), "pct": deck_doc.get("chg_1d_pct"), "chg_5d_pct": deck_doc.get("chg_5d_pct"), "skeleton": deck_doc.get("skeleton_brief")}
    elif callable(snap_fn := get_hook("kline.ai_snapshot")) and ts_code:
        try:
            snap = snap_fn(ts_code) or {}
            kline_summary = _summarize_bars(snap.get("bars") or [])
            if isinstance(dna_raw := snap.get("dna"), dict):
                dna_summary = {k: dna_raw[k] for k in ("r3_tox", "grade", "level", "label", "summary", "flags") if dna_raw.get(k) is not None}
        except Exception:  # noqa: BLE001
            degraded.append("kline.ai_snapshot")
    else:
        degraded.append("kline.ai_snapshot")

    if not f10_summary and not in_rep and callable(f10_fn := get_hook("kline.f10_brief")) and ts_code:
        try:
            if isinstance(f10_raw := f10_fn(ts_code), dict):
                f10_summary = {k: f10_raw[k] for k in ("pe_ttm", "pb", "float_mv", "total_mv", "industry", "concepts", "brief", "name") if f10_raw.get(k) not in (None, "", [])}
        except Exception:  # noqa: BLE001
            degraded.append("kline.f10_brief")

    sec_info = deck_doc.get("sector_info") or {}
    sec_name = str(sec_info.get("sector") or ((v3.get("stock_summary") or {}).get(c6) or {}).get("role_sector_name") or f10_summary.get("industry") or "") if isinstance(v3, dict) else str(sec_info.get("sector") or f10_summary.get("industry") or "")
    v3_hit = next((info for info in ((v3.get("by_code") or {}).values() if isinstance(v3, dict) and sec_name else ()) if isinstance(info, dict) and str(info.get("name") or "") == sec_name), {})
    v3_grade = str(v3_hit.get("grade") or sec_info.get("v3_grade") or "")

    wl_info, ledger_info = wl_map.get(c6), {}
    if not in_rep and callable(ledger_fn := get_hook("real_ledger.for_code")) and ts_code:
        try:
            ledger_info = ledger_fn(ts_code) or {}
        except Exception:  # noqa: BLE001
            pass
    pos = ledger_info.get("position") if isinstance(ledger_info, dict) else None
    is_hold = (not in_rep) and (bool(pos and float(pos.get("qty") or 0) > 0) or bool(wl_info and wl_info.get("is_holding")))
    cost_p = pos.get("cost_price") if (not in_rep and isinstance(pos, dict)) else None
    asof_d8 = rep_d8 if in_rep else _digits8(deck_doc.get("asof") or amv.get("date") or "")
    news_list = ([] if (in_rep and len(asof_d8) != 8) else _recent_news_for_code(c6, limit=5, max_d8=asof_d8)) if c6 else []
    amv_st = str(amv.get("state") or amv.get("regime") or "—")
    cap_v = cap.get("cap_pct") if cap.get("cap_pct") is not None else cap.get("cap")
    cards = merge_stock_cards(
        list(deck_doc.get("cards") or ()), amv_date=str(amv.get("date") or deck_doc.get("asof") or ""),
        amv_st=amv_st, cap_v=cap_v, sec_name=sec_name, v3_grade=v3_grade, kline_summary=kline_summary,
        sc=sc, dna_summary=dna_summary, is_hold=is_hold, cost_p=cost_p, news_list=news_list, stk_name=stk_name,
    )
    facts = {
        "code": ts_code, "code6": c6, "name": stk_name, "kline": kline_summary, "f10": f10_summary,
        "score_risk": {"score": sc.get("score") or sc.get("total"), "grade": sc.get("grade"), "dna_r3_tox": sc.get("dna_r3_tox") if sc.get("dna_r3_tox") is not None else dna_summary.get("r3_tox"), "stealth_dist": False, "dna": dna_summary},
        "sector_mainline": {"sector": sec_name, "v3_grade": v3_grade},
        "market": {"date": amv.get("date") or amv.get("trade_date") or deck_doc.get("asof") or "", "amv_state": amv_st, "position_cap": cap_v},
        "user_position": {"is_holding": is_hold, "ledger_status": ledger_info.get("status", "CONFIRMED") if isinstance(ledger_info, dict) else "CONFIRMED", "watchlist_group": wl_info.get("group") if (not in_rep and wl_info) else None, "qty": pos.get("qty") if (not in_rep and isinstance(pos, dict)) else None, "cost_price": cost_p},
        "recent_news": news_list,
    }
    return _pack_ctx("stock", f"{stk_name} · {ts_code}" if stk_name != ts_code else ts_code, facts, [{"code": ts_code, "code6": c6, "name": stk_name}] if c6 else [], degraded, cards=cards, in_replay=in_rep, asof=str(deck_doc.get("asof") or rep_d8))


def build_sector_context(code: str, name: str = "") -> dict[str, Any]:
    in_rep = sim_clock.is_replay()
    pdir = _panel_dir()
    amv = (_read_json(pdir / "amv_regime_latest.json") or {}) if not in_rep else {"state": "回放隔离"}
    v3 = (_read_json(pdir / "amv_mainline_v3_latest.json") or {}) if not in_rep else {}
    sec_info: dict[str, Any] = {}
    if isinstance(v3, dict) and isinstance(v3.get("by_code"), dict):
        sec_info = v3["by_code"].get(code) or next((dict(v, code=k) for k, v in v3["by_code"].items() if name and isinstance(v, dict) and str(v.get("name") or "") == name), {})
    sec_name = str(sec_info.get("name") or name or code)
    facts = {"code": code, "name": sec_name, "mainline_v3": sec_info, "market_amv": {"date": amv.get("date") or amv.get("trade_date") or "", "state": amv.get("state") or amv.get("regime"), "pct": amv.get("pct")}}
    return _pack_ctx("sector", f"{sec_name} · {code}" if sec_name != code else code, facts, [], ["replay_live_panel_sealed"] if in_rep else [], cards=build_sector_cards(code, sec_name, sec_info, amv), in_replay=in_rep, asof=str(sim_clock.daily_watermark() or "") if in_rep else "")


def build_news_context(uid: str = "", fallback_title: str = "", fallback_text: str = "") -> dict[str, Any]:
    clean_uid, item, degraded, in_rep = str(uid or "").strip(), {}, [], sim_clock.is_replay()
    if clean_uid:
        if (conn := _ro_sqlite(_news_db_path())) is not None:
            try:
                if row := conn.execute(
                    "SELECT r.uid, r.source, r.time_text, r.trade_date, r.title, r.content, r.stock_codes, r.stock_names, t.usability, t.usability_reason "
                    "FROM news_raw r LEFT JOIN news_tag t ON t.uid = r.uid WHERE r.uid = ? LIMIT 1", (clean_uid,)
                ).fetchone():
                    item = {
                        "uid": row[0], "source": row[1] or "", "time": row[2] or row[3] or "",
                        "title": str(row[4] or ""), "content": str(row[5] or "")[:_MAX_NEWS_TEXT_CHARS],
                        "stock_codes": str(row[6] or ""), "stock_names": str(row[7] or ""),
                        "usability": row[8] or "", "usability_reason": row[9] or "", "source_authority": "news.db",
                    }
            except sqlite3.Error:
                degraded.append("news.db")
            finally:
                conn.close()
        else:
            degraded.append("news.db")
    if not item and not (in_rep and clean_uid):
        item = {"uid": clean_uid, "title": str(fallback_title or "").strip()[:300], "content": str(fallback_text or "").strip()[:_MAX_NEWS_TEXT_CHARS], "source_authority": "前端页面摘录"}

    cat, entities, seen_c6 = stock_extract.load_stock_catalog(), [], set()

    def _add_ent(raw_c: Any, raw_n: Any = None) -> None:
        if (stk := stock_extract.resolve_stock_item(raw_c, raw_n, catalog=cat, require_in_catalog=bool(cat.get("code_to_name")))) and stk["code6"] not in seen_c6 and not stock_extract.is_repo_code(stk["code6"]):
            seen_c6.add(stk["code6"])
            entities.append({"code": stk["code"], "code6": stk["code6"], "name": stk["name"]})

    raw_codes = [x for x in re.split(r"[\s,;]+", str(item.get("stock_codes") or "")) if x]
    raw_names = [x for x in re.split(r"[\s,;]+", str(item.get("stock_names") or "")) if x]
    for i, rc in enumerate(raw_codes):
        _add_ent(rc, raw_names[i] if i < len(raw_names) else None)
    for stk in stock_extract.extract_stocks_from_text(f"{item.get('title', '')}\n{item.get('content', '')}"):
        _add_ent(stk["code"], stk["name"])

    holdings, wl_map = (set(), {}) if in_rep else (set(get_holding_code6s()), _watchlist_map())
    facts = {
        "news": item, "linked_stocks": entities[:12],
        "hit_holdings": [e for e in entities if e["code6"] in holdings],
        "hit_watchlist": [e for e in entities if e["code6"] in wl_map and e["code6"] not in holdings],
        "market": build_market_context().get("amv_regime") or {},
    }
    return _pack_ctx("news", str(item.get("title") or item.get("content") or "快讯分析")[:32], facts, entities[:12], degraded, in_replay=in_rep, asof=str(sim_clock.daily_watermark() or "") if in_rep else "")


def build_compare_context(codes: list[str]) -> dict[str, Any]:
    rows = []
    for c in [str(c or "").strip() for c in (codes or ()) if str(c or "").strip()][:8]:
        f = build_stock_context(c)["facts"]
        rows.append({
            "code": f["code"], "name": f["name"], "kline": f["kline"], "sector_mainline": f["sector_mainline"],
            "score_risk": {k: f["score_risk"].get(k) for k in ("score", "grade", "dna_r3_tox", "stealth_dist")},
            "f10": {k: f["f10"][k] for k in ("pe_ttm", "pb", "float_mv", "industry") if f["f10"].get(k) is not None},
            "is_holding": f["user_position"].get("is_holding"),
        })
    return {"ok": True, "count": len(rows), "market": build_market_context(), "stocks": rows}


def build_ask_bundle(body: dict[str, Any]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    scope = s if (s := str(body.get("scope") or "stock").strip().lower()) in ("stock", "sector", "news") else "stock"
    prompt_spec = _pick_prompt(scope, str(body.get("prompt_id") or "").strip())
    if scope == "news":
        ctx = build_news_context(str(body.get("uid") or body.get("news_uid") or ""), str(body.get("fallback_title") or body.get("name") or ""), str(body.get("fallback_text") or ""))
    elif scope == "sector":
        ctx = build_sector_context(str(body.get("code") or ""), str(body.get("name") or ""))
    else:
        ctx = build_stock_context(str(body.get("code") or ""), str(body.get("name") or ""))
    return assemble_ask_messages(scope, prompt_spec, ctx, body)


async def _parse_ask_request(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    if is_blind_replay():
        return None, JSONResponse({"ok": False, "error": "sim_blind_blocked", "detail": "双盲训练模式禁止调用 AI，避免剧透历史走势"}, status_code=409)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return None, JSONResponse({"ok": False, "detail": "需要 JSON 体"}, status_code=400)
    return (body, None) if isinstance(body, dict) else (None, JSONResponse({"ok": False, "detail": "需要 JSON 对象"}, status_code=400))


router = APIRouter(prefix="/api/ai", tags=["ai-ask"])


@router.get("/ask/prompts")
def ai_ask_prompts() -> dict[str, Any]:
    from app.core import ai_mcp, ai_review  # noqa: PLC0415
    try:
        h = ai_review.get_hosts_snapshot()
        ai_review.prewarm_bridge_fast_ask()
    except Exception:  # noqa: BLE001
        h = {"active_host": None, "active_host_id": "web_ai", "preferred_host": "", "recommended_host": "web_ai", "hosts": []}
    return {
        "ok": True,
        "prompts": [{"id": p["id"], "scope": p["scope"], "title": p["title"], "default": bool(p.get("default")), "requires_holding": bool(p.get("requires_holding"))} for p in BUILTIN_PROMPTS],
        "holding_codes": get_holding_code6s(), "ledger_status": real_ledger.get_ledger().get("status"), "active_host_id": h.get("active_host_id"), "active_host": h.get("active_host"),
        "preferred_host": h.get("preferred_host"), "recommended_host": h.get("recommended_host"), "hosts": h.get("hosts") or [], "mcp": ai_mcp.mcp_status(),
    }


@router.post("/ask/prompt")
async def ai_ask_render_prompt(request: Request) -> JSONResponse:
    body, err = await _parse_ask_request(request)
    if err is not None: return err
    try: _, meta = await asyncio.to_thread(build_ask_bundle, body)
    except ValueError as exc: return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
    from app.core import ai_review  # noqa: PLC0415
    ai_review.prewarm_bridge_fast_ask()
    return JSONResponse({"ok": True, "prompt_text": meta["copy_prompt"], "meta": {k: v for k, v in meta.items() if k != "copy_prompt"}})


@router.post("/ask/fast")
async def ai_ask_fast_sse(request: Request) -> Any:
    body, err = await _parse_ask_request(request)
    if err is not None: return err
    try: messages, meta = await asyncio.to_thread(build_ask_bundle, body)
    except ValueError as exc: return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
    from app.core import ai_review  # noqa: PLC0415
    req_host = str(body.get("requested_host") or body.get("host_id") or "").strip().lower()
    return StreamingResponse(ai_review.stream_bridge_fast_ask(messages, meta, requested_host=req_host, panel_port=int(request.url.port or 8810)), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

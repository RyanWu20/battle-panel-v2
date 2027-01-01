# -*- coding: utf-8 -*-
"""fin_market_intel.py · 盘中大盘气象、快讯持仓/自选穿透与概念追踪只读子模块（<=450L）。

所有路径统一通过 `fin_paths.py` 解析，零旧目录硬编码；未查到的数据诚实标 missing_fields。
"""
from __future__ import annotations

import argparse, concurrent.futures, datetime as dt, json, math, re, sqlite3, urllib.parse, urllib.request
from typing import Any
from tools.fin_assistant import fin_paths

EXIT_OK, EXIT_ERR = 0, 1
_SH_TZ = dt.timezone(dt.timedelta(hours=8))


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return f if math.isfinite(f := float(v)) else None
    except (TypeError, ValueError):
        return None


def _http_get_json(url: str, *, timeout: float = 4.0) -> dict[str, Any] | None:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _load_user_stock_pools() -> tuple[str, dict[str, str], dict[str, dict[str, Any]]]:
    """返回 (real_ledger_status, {code6: name} 实盘在持, {code6: {name, group}} 自选池)。"""
    from app.core import real_ledger

    res = real_ledger.get_ledger()
    real_st = str(res.get("status") or ("CONFIRMED" if res.get("ok") else "MISSING"))
    real_holdings: dict[str, str] = {}
    if res.get("ok"):
        for p in (res.get("positions") or ()):
            if isinstance(p, dict) and (_num(p.get("qty")) or 0) > 0:
                c6 = str(p.get("code6") or str(p.get("code") or "").split(".", 1)[0]).strip()
                if len(c6) == 6 and c6.isdigit():
                    real_holdings[c6] = str(p.get("name") or c6).strip()

    watchlist: dict[str, dict[str, Any]] = {}
    wp = fin_paths.watchlist_path()
    if wp.is_file():
        try:
            wdoc = json.loads(wp.read_text(encoding="utf-8-sig"))
            gmap = {str(g.get("id") or ""): str(g.get("name") or "") for g in (wdoc.get("groups") or ()) if isinstance(g, dict)}
            for it in (wdoc.get("items") or ()):
                if isinstance(it, dict) and str(it.get("kind") or "stock") == "stock":
                    c6 = str(it.get("code") or "").split(".", 1)[0].strip()
                    if len(c6) == 6 and c6.isdigit():
                        gid = str(it.get("group") or "")
                        watchlist[c6] = {"name": str(it.get("name") or c6).strip(), "group": gmap.get(gid, gid)}
        except Exception:  # noqa: BLE001
            pass
    return real_st, real_holdings, watchlist


def _match_pools_in_blob(blob: str, real_holdings: dict[str, str], watchlist: dict[str, dict[str, Any]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    hit_real = [{"code6": c6, "name": nm} for c6, nm in real_holdings.items() if c6 in blob or (len(nm) >= 2 and nm in blob)]
    hit_wl = [{"code6": c6, "name": info["name"], "group": info["group"]} for c6, info in watchlist.items() if c6 in blob or (len(info["name"]) >= 2 and info["name"] in blob)]
    return hit_real, hit_wl


def run_market_pulse(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    base_url = (getattr(args, "panel_url", "") or fin_paths.panel_api_base()).rstrip("/")
    timeout = float(getattr(args, "timeout", 4.5) or 4.5)
    endpoints = {"amv": f"{base_url}/api/p/amv/summary", "emotion": f"{base_url}/api/p/emotion/meta", "mainline": f"{base_url}/api/p/sector/mainline"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = {k: pool.submit(_http_get_json, u, timeout=timeout) for k, u in endpoints.items()}
        fetched = {k: fut.result() for k, fut in futs.items()}

    missing: list[str] = []
    amv_doc = fetched.get("amv")
    if not isinstance(amv_doc, dict) or not (amv_doc.get("trade_date") or amv_doc.get("regime") or amv_doc.get("amv") is not None):
        amv_doc = None; missing.append("amv_summary")

    emo_doc = fetched.get("emotion")
    if not isinstance(emo_doc, dict) or (emo_doc.get("score") is None and not emo_doc.get("band")):
        emo_doc = None; missing.append("emotion_meta")

    ml_doc = fetched.get("mainline")
    if ml_doc is None and fin_paths.mainline_v3_latest_path().is_file():
        try:
            loaded = json.loads(fin_paths.mainline_v3_latest_path().read_text(encoding="utf-8-sig"))
            ml_doc = loaded if isinstance(loaded, dict) else None
        except Exception:  # noqa: BLE001
            ml_doc = None

    ml_snap: dict[str, Any] | None = None
    if isinstance(ml_doc, dict):
        secs = [s for s in (ml_doc.get("sectors") or ml_doc.get("rows") or ()) if isinstance(s, dict)]
        top_sa = [
            {"name": s.get("name") or s.get("sector_name"), "grade": s.get("grade"), "lifecycle_cn": s.get("lifecycle_cn"), "crowd_score": _num(s.get("crowd_score")), "crowd_warn": bool(s.get("crowd_warn")), "ex_top1_yi": _num(s.get("ex_top1_yi"))}
            for s in secs if str(s.get("grade") or "").upper()[:1] in ("S", "A", "B")
        ][:10]
        crowded = [str(s.get("name") or s.get("sector_name")) for s in secs if s.get("crowd_warn")][:8]
        ml_snap = {"mkt_state3": ml_doc.get("mkt_state3") or ml_doc.get("market_state"), "counts": ml_doc.get("counts"), "macro_themes": (ml_doc.get("macro_themes") or [])[:6], "top_echelon": top_sa, "crowd_warnings": crowded}
    else:
        missing.append("sector_mainline")

    daxiao_snap: dict[str, Any] | None = None
    if fin_paths.daxiao_latest_path().is_file():
        try:
            dx = json.loads(fin_paths.daxiao_latest_path().read_text(encoding="utf-8-sig"))
            b1 = dx.get("branch1") if isinstance(dx, dict) and isinstance(dx.get("branch1"), dict) else {}
            b2_rows = dx.get("branch2", {}).get("rows") if isinstance(dx, dict) and isinstance(dx.get("branch2"), dict) else []
            valid_t = [r for r in (b2_rows or ()) if isinstance(r, dict) and _num(r.get("temp")) is not None]
            hot = max(valid_t, key=lambda r: float(r["temp"])) if valid_t else None
            cold = min(valid_t, key=lambda r: float(r["temp"])) if valid_t else None
            daxiao_snap = {
                "as_of": b1.get("as_of") or dx.get("run_date"), "hs300_temp": _num(b1.get("temp")), "hs300_zone": b1.get("zone"), "hs300_act": b1.get("act"),
                "hottest_index": {"name": hot.get("name"), "temp": _num(hot.get("temp")), "zone": hot.get("zone")} if hot else None,
                "coldest_index": {"name": cold.get("name"), "temp": _num(cold.get("temp")), "zone": cold.get("zone")} if cold else None,
                "valuation_spread_deg": round(float(hot["temp"]) - float(cold["temp"]), 1) if (hot and cold) else None,
            }
        except Exception:  # noqa: BLE001
            missing.append("daxiao_valuation")
    else:
        missing.append("daxiao_valuation")

    ok = any(x is not None for x in (amv_doc, emo_doc, ml_snap, daxiao_snap))
    reg_s = f"AMV={amv_doc.get('amv')}({amv_doc.get('regime')})·仓位上限={amv_doc.get('position_cap')}" if amv_doc else "AMV缺失"
    emo_s = f"情绪={emo_doc.get('score')}({emo_doc.get('band')}/{emo_doc.get('stage')})" if emo_doc else "情绪缺失"
    ml_s = f"主线态={ml_snap.get('mkt_state3')}·前排={[x['name'] for x in ml_snap.get('top_echelon', [])[:4]]}" if ml_snap else "主线缺失"
    dx_s = f"沪深300温度={daxiao_snap.get('hs300_temp')}°({daxiao_snap.get('hs300_zone')},宽基极差={daxiao_snap.get('valuation_spread_deg')}°)" if daxiao_snap else "估值温度缺失"
    miss_s = f"｜缺失:{','.join(missing)}" if missing else ""

    return (EXIT_OK if ok else EXIT_ERR), {
        "ok": ok, "amv": amv_doc, "emotion": emo_doc, "mainline_v3": ml_snap,
        "daxiao_valuation": daxiao_snap, "missing_fields": missing,
        "summary_cn": f"【盘中大盘气象】{reg_s}｜{emo_s}｜{ml_s}｜{dx_s}{miss_s}",
    }


def run_news(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    dbp = fin_paths.news_db_path()
    real_st, real_holdings, watchlist = _load_user_stock_pools()
    missing: list[str] = [f"real_ledger({real_st})"] if real_st != "CONFIRMED" else []
    if not dbp.is_file():
        return EXIT_ERR, {"ok": False, "error": "NEWS_DB_MISSING", "news_db_path": fin_paths.to_posix(dbp), "ledger_status": real_st, "missing_fields": ["news_db", *missing], "detail": f"快讯数据库缺失: {dbp}"}

    q_kw = str(getattr(args, "query", "") or "").strip().lower()
    days = max(1, int(getattr(args, "days", 2) or 2))
    limit = max(1, min(100, int(getattr(args, "limit", 25) or 25)))
    only_hits = bool(getattr(args, "only_hits", False))
    include_ann = not bool(getattr(args, "no_ann", False))

    items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    try:
        with sqlite3.connect(f"file:{dbp.resolve().as_posix()}?mode=ro", uri=True, timeout=3.0) as con:
            con.row_factory = sqlite3.Row
            has_news = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='news_raw'").fetchone())
            has_tag = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='news_tag'").fetchone())
            has_ann = include_ann and bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ann_raw'").fetchone())
            max_ts = 0
            if has_news:
                max_ts = max(max_ts, int((con.execute("SELECT MAX(source_ts) FROM news_raw").fetchone() or [0])[0] or 0))
            if has_ann:
                max_ts = max(max_ts, int((con.execute("SELECT MAX(pub_ts) FROM ann_raw").fetchone() or [0])[0] or 0))
            ts_floor, fetch_cap = (max(0, max_ts - days * 86400) if max_ts > 0 else 0), max(limit * 12, 240)

            raw_candidates: list[dict[str, Any]] = []
            if has_news:
                cols = {r[1] for r in con.execute("PRAGMA table_info(news_raw)").fetchall()}
                sc_e, sn_e = ("r.stock_codes" if "stock_codes" in cols else "''"), ("r.stock_names" if "stock_names" in cols else "''")
                ct_e, tm_e = ("r.content" if "content" in cols else "''"), ("r.time_text" if "time_text" in cols else "''")
                sql_n = (
                    f"SELECT r.uid, r.source_ts AS ts, {tm_e} AS tm, r.title, {ct_e} AS content, {sc_e} AS scodes, {sn_e} AS snames, "
                    + ("COALESCE(t.usability, 'U1') AS usability FROM news_raw r LEFT JOIN news_tag t ON t.uid = r.uid " if has_tag else "'U1' AS usability FROM news_raw r ")
                    + "WHERE r.source_ts >= ? ORDER BY r.source_ts DESC LIMIT ?"
                )
                for r in con.execute(sql_n, (ts_floor, fetch_cap)).fetchall():
                    raw_candidates.append({"kind": f"快讯/{r['usability']}", "ts": int(r["ts"] or 0), "time_hint": str(r["tm"] or ""), "title": " ".join(str(r["title"] or "").split()), "snippet": " ".join(str(r["content"] or "").split())[:140], "stocks_meta": f"{r['scodes'] or ''} {r['snames'] or ''}".strip()})
            if has_ann:
                for r in con.execute("SELECT pub_ts AS ts, pub_time AS tm, event_kind, code, name, title FROM ann_raw WHERE pub_ts >= ? ORDER BY pub_ts DESC LIMIT ?", (ts_floor, fetch_cap // 2)).fetchall():
                    raw_candidates.append({"kind": f"公告/{r['event_kind'] or '其他'}", "ts": int(r["ts"] or 0), "time_hint": str(r["tm"] or ""), "title": " ".join(str(r["title"] or "").split()), "snippet": "", "stocks_meta": f"{r['code'] or ''} {r['name'] or ''}".strip()})

            raw_candidates.sort(key=lambda x: x["ts"], reverse=True)
            for cand in raw_candidates:
                if not (title := cand["title"]):
                    continue
                dedup_k = re.sub(r"\W+", "", title.lower())[:26]
                if not dedup_k or dedup_k in seen_titles:
                    continue
                blob = f"{title} {cand['snippet']} {cand['stocks_meta']}"
                if q_kw and q_kw not in blob.lower():
                    continue
                hit_real, hit_wl = _match_pools_in_blob(blob, real_holdings, watchlist)
                if only_hits and not (hit_real or hit_wl):
                    continue
                seen_titles.add(dedup_k)
                t_str = dt.datetime.fromtimestamp(cand["ts"], tz=_SH_TZ).strftime("%Y-%m-%d %H:%M") if cand["ts"] > 0 else cand["time_hint"][:16]
                hit_tags = [*(f"实盘持仓:{h['name']}({h['code6']})" for h in hit_real), *(f"自选:{h['name']}({h['code6']})" for h in hit_wl)]
                items.append({"time": t_str, "kind": cand["kind"], "title": title[:120], "stocks_meta": cand["stocks_meta"][:60], "pool_hit": bool(hit_real or hit_wl), "hit_real_holdings": hit_real, "hit_watchlist": hit_wl, "hit_tags": hit_tags})
                if len(items) >= limit:
                    break
    except Exception as exc:  # noqa: BLE001
        return EXIT_ERR, {"ok": False, "error": "NEWS_QUERY_FAILED", "detail": str(exc)}

    hits_cnt = sum(1 for it in items if it["pool_hit"])
    return EXIT_OK, {
        "ok": True, "query": q_kw or None, "days": days, "only_hits": only_hits, "ledger_status": real_st,
        "pools_monitored": {"real_holdings_count": len(real_holdings), "watchlist_count": len(watchlist)},
        "count": len(items), "pool_hits_count": hits_cnt, "items": items, "missing_fields": missing,
        "summary_cn": f"【快讯/公告穿透检索】近 {days} 日共命中 {len(items)} 条（穿透命中实盘/自选 {hits_cnt} 条｜监控实盘 {len(real_holdings)} 只·自选 {len(watchlist)} 只·账本状态={real_st}）",
    }


def run_concept(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    base_url = (getattr(args, "panel_url", "") or fin_paths.panel_api_base()).rstrip("/")
    timeout = float(getattr(args, "timeout", 4.5) or 4.5)
    slug = str(getattr(args, "slug", "") or "").strip()
    q_kw = str(getattr(args, "query", "") or "").strip().lower()
    tier = str(getattr(args, "tier", "all") or "all").strip().lower()
    real_st, real_holdings, watchlist = _load_user_stock_pools()

    route = f"{base_url}/api/concept.json?slug={urllib.parse.quote(slug)}" if slug else f"{base_url}/api/concept.json"
    doc = _http_get_json(route, timeout=timeout)
    missing: list[str] = [f"real_ledger({real_st})"] if real_st != "CONFIRMED" else []

    if slug and isinstance(doc, dict):
        hit_real, hit_wl = _match_pools_in_blob(json.dumps(doc, ensure_ascii=False), real_holdings, watchlist)
        return EXIT_OK, {"ok": True, "mode": "detail", "slug": slug, "concept": doc, "hit_real_holdings": hit_real, "hit_watchlist": hit_wl, "missing_fields": missing, "summary_cn": f"【概念追踪详情 · {slug}】命中实盘 {len(hit_real)} 只 · 命中自选 {len(hit_wl)} 只"}

    buckets: dict[str, list[dict[str, Any]]] = {"active": [], "watch": [], "archived": []}
    updated = None
    if isinstance(doc, dict) and any(isinstance(doc.get(k), list) for k in buckets):
        updated = doc.get("updated")
        for k in buckets:
            for row in (doc.get(k) or ()):
                if isinstance(row, dict):
                    blob = json.dumps(row, ensure_ascii=False)
                    if q_kw and q_kw not in blob.lower():
                        continue
                    hr, hw = _match_pools_in_blob(blob, real_holdings, watchlist)
                    buckets[k].append({"slug": row.get("slug") or row.get("name"), "name": row.get("name") or row.get("slug"), "stage": row.get("stage") or row.get("status"), "catalyst": row.get("catalyst") or row.get("next_event") or row.get("event"), "mainline": row.get("mainline"), "leaders": row.get("leaders") or row.get("core_stocks"), "hit_real_holdings": hr, "hit_watchlist": hw})
    else:
        missing.append("panel_concept_api")
        md_idx = fin_paths.legacy_concept_dir() / "00-全量概念追踪总表.md"
        if md_idx.is_file():
            for ln in md_idx.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("|") and "---" not in ln and "概念" not in ln[:15] and (not q_kw or q_kw in ln.lower()):
                    cols = [c.strip() for c in ln.strip("|").split("|")]
                    hr, hw = _match_pools_in_blob(ln, real_holdings, watchlist)
                    buckets["active"].append({"name": cols[0] if cols else ln, "raw_cols": cols[:6], "hit_real_holdings": hr, "hit_watchlist": hw})
        else:
            return EXIT_ERR, {"ok": False, "error": "CONCEPT_UNAVAILABLE", "missing_fields": [*missing, "concept_markdown"], "detail": "无法连接 :8810/api/concept.json 且本地概念总表不存在"}

    if tier in buckets:
        buckets = {tier: buckets[tier]}
    total = sum(len(v) for v in buckets.values())
    return EXIT_OK, {
        "ok": True, "mode": "index", "updated": updated, "filter_tier": tier, "query": q_kw or None,
        "counts": {k: len(v) for k, v in buckets.items()}, "concepts": buckets, "missing_fields": missing,
        "summary_cn": f"【概念追踪只读摘要】更新于 {updated or '本地总表'}｜共 {total} 条概念（" + " · ".join(f"{k}={len(v)}" for k, v in buckets.items()) + "）",
    }

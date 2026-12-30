# -*- coding: utf-8 -*-
"""fin_diag.py · 个股与实盘持仓八维事实诊断排雷子模块（<=450L）。

整合 :8810 作战面板与本地因果底座：K 线双轨骨架与空间共振、砖形图 DCBP+TSI(6,6) 真假翻红、
分时量比、CYQ 套牢筹码穿透、L2 四档主力资金、主线 v3 板块、F10 解禁/公告+v6+DNA 排雷、实盘持仓联动。
未查到的数据诚实标 missing_fields，严禁静默脑补。
"""
from __future__ import annotations

import argparse, concurrent.futures, json, math, re, sqlite3, urllib.parse, urllib.request
from typing import Any
from tools.fin_assistant import fin_brick_cyq, fin_paths

EXIT_OK, EXIT_ERR = 0, 1
_RISK_ANN_RE = re.compile(r"(减持|解禁|立案|留置|警示|预亏|亏损|退市|停牌核查|破产|违约|冻结|诉讼|问询函)")
_FW_MAP = {**{ord(c): ord(c) - 0xFEE0 for c in "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ０１２３４５６７８９"}, 0x3000: 0x20}


def _norm_nm(s: str) -> str:
    return re.sub(r"\s+", "", str(s or "").translate(_FW_MAP)).upper()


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


def resolve_stock_query(raw: str) -> tuple[str, str, str] | None:
    from app.core import stock_extract

    q = str(raw or "").strip()
    if not q:
        return None
    names_map: dict[str, str] = {}
    sn_path = fin_paths.stock_names_path()
    if sn_path.is_file():
        try:
            doc = json.loads(sn_path.read_text(encoding="utf-8-sig"))
            for bucket in ("names", "etfs"):
                sub = doc.get(bucket) if isinstance(doc, dict) else None
                if isinstance(sub, dict):
                    for k, v in sub.items():
                        if len(str(k)) == 6 and str(k).isdigit() and v:
                            names_map[str(k)] = str(v).strip()
        except Exception:  # noqa: BLE001
            pass

    ts_code, c6 = stock_extract.normalize_ts_code(q)
    if c6 and ts_code:
        return ts_code, c6, names_map.get(c6, "")
    qn = _norm_nm(q)
    exact = [(c, nm) for c, nm in names_map.items() if _norm_nm(nm) == qn]
    if len(exact) == 1:
        ts, _ = stock_extract.normalize_ts_code(exact[0][0])
        return (ts or exact[0][0]), exact[0][0], exact[0][1]
    partial = [(c, nm) for c, nm in names_map.items() if len(qn) >= 2 and qn in _norm_nm(nm)]
    if len(partial) == 1:
        ts, _ = stock_extract.normalize_ts_code(partial[0][0])
        return (ts or partial[0][0]), partial[0][0], partial[0][1]
    return None


def _load_score_map() -> dict[str, dict[str, Any]] | None:
    sp = fin_paths.score_latest_path()
    if not sp.is_file():
        return None
    try:
        doc = json.loads(sp.read_text(encoding="utf-8-sig"))
        rows = doc.get("rows") if isinstance(doc, dict) else None
        if not isinstance(rows, list):
            return None
        return {str(r.get("code6") or str(r.get("ts_code") or "").split(".", 1)[0]): r for r in rows if isinstance(r, dict) and (r.get("code6") or r.get("ts_code"))}
    except Exception:  # noqa: BLE001
        return None


def _load_mainline_index(base_url: str, timeout: float) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    doc = _http_get_json(f"{base_url}/api/p/sector/mainline", timeout=timeout)
    if doc is None and fin_paths.mainline_v3_latest_path().is_file():
        try:
            loaded = json.loads(fin_paths.mainline_v3_latest_path().read_text(encoding="utf-8-sig"))
            doc = loaded if isinstance(loaded, dict) else None
        except Exception:  # noqa: BLE001
            doc = None
    if not isinstance(doc, dict):
        return None, None
    sectors = doc.get("sectors") if isinstance(doc.get("sectors"), list) else (doc.get("rows") if isinstance(doc.get("rows"), list) else [])
    idx: dict[str, dict[str, Any]] = {}
    for s in sectors:
        if isinstance(s, dict):
            for key in (s.get("name"), s.get("sector_name"), s.get("board"), s.get("code"), s.get("sector_code")):
                if ks := str(key or "").strip():
                    idx[ks] = s
    return idx, str(doc.get("mkt_state3") or doc.get("market_state") or "") or None


def _query_stock_announcements(code6: str, limit: int = 5) -> list[dict[str, Any]] | None:
    dbp = fin_paths.news_db_path()
    if not dbp.is_file():
        return None
    try:
        with sqlite3.connect(f"file:{dbp.resolve().as_posix()}?mode=ro", uri=True, timeout=2.5) as con:
            con.row_factory = sqlite3.Row
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ann_raw'").fetchone():
                return None
            rows = con.execute(
                "SELECT pub_time, event_kind, title FROM ann_raw WHERE code = ? OR code LIKE ? ORDER BY pub_ts DESC LIMIT ?",
                (code6, f"{code6}.%", limit),
            ).fetchall()
            return [{"pub_time": str(r["pub_time"] or "")[:19], "event_kind": str(r["event_kind"] or "其他"), "title": " ".join(str(r["title"] or "").split())[:110]} for r in rows]
    except Exception:  # noqa: BLE001
        return None


def _load_real_positions_map() -> tuple[str, dict[str, dict[str, Any]]]:
    from app.core import real_ledger

    res = real_ledger.get_ledger()
    st = str(res.get("status") or ("CONFIRMED" if res.get("ok") else "MISSING"))
    if not res.get("ok"):
        return st, {}
    pmap = {
        str(p.get("code6") or str(p.get("code") or "").split(".", 1)[0]).strip(): p
        for p in (res.get("positions") or ()) if isinstance(p, dict) and (_num(p.get("qty")) or 0) > 0
    }
    pmap.pop("", None)
    return "CONFIRMED", pmap


def _rank_grade(g: Any) -> int:
    return {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(str(g or "").strip().upper()[:1], 0)


def diagnose_one_stock(
    ts_code: str, code6: str, fallback_name: str, *, base_url: str, timeout: float,
    score_map: dict[str, dict[str, Any]] | None, mainline_idx: dict[str, dict[str, Any]] | None,
    mkt_state3: str | None, real_status: str, real_map: dict[str, dict[str, Any]],
    pre_intraday: dict[str, Any] | None = None,
) -> dict[str, Any]:
    q_ts = urllib.parse.quote(ts_code)
    urls: dict[str, tuple[str, float]] = {
        "kline": (f"{base_url}/api/kline/{q_ts}?limit=260&include_mf=1&include_chips_meta=1", timeout),
        "skeleton": (f"{base_url}/api/p/kline/skeleton/{q_ts}?limit=260", timeout),
        "dna": (f"{base_url}/api/p/kline/dna/{q_ts}", timeout),
        "overview": (f"{base_url}/api/p/kline/overview/{q_ts}", max(timeout, 4.5)),
        "tianyan": (f"{base_url}/api/p/kline/tianyan/{q_ts}", timeout),
    }
    if pre_intraday is None:
        urls["intraday"] = (f"{base_url}/api/p/intraday/watch-metrics?codes={q_ts}", timeout)

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(urls)) as pool:
        futs = {k: pool.submit(_http_get_json, u, timeout=t) for k, (u, t) in urls.items()}
        fetched = {k: fut.result() for k, fut in futs.items()}

    missing: list[str] = []
    kdoc = fetched.get("kline") or {}
    bars = kdoc.get("bars") if isinstance(kdoc.get("bars"), list) else []
    boards = [b for b in (kdoc.get("boards") or ()) if isinstance(b, dict)]
    sc_row = score_map.get(code6) if isinstance(score_map, dict) else None
    name = str(kdoc.get("name") or (sc_row or {}).get("name") or fallback_name or code6).strip()

    # 1) K线与双轨骨架 + 空间共振
    last_bar = bars[-1] if bars and isinstance(bars[-1], dict) else {}
    close, pct_chg = _num(last_bar.get("close")), _num(last_bar.get("pct_chg"))
    asof_raw = str(last_bar.get("time") or last_bar.get("date") or "").strip()
    asof_d8 = "".join(ch for ch in asof_raw if ch.isdigit())[:8]
    if not bars:
        missing.append("kline_bars")

    sk = fetched.get("skeleton")
    if isinstance(sk, dict) and (sk.get("regime") or sk.get("fastLine") or sk.get("verdict")):
        kline_skeleton: dict[str, Any] | None = {
            "regime": sk.get("regime"), "pair_state": sk.get("pairState"), "winner_label": sk.get("winnerLabel"),
            "fast_line": sk.get("fastLine"), "slow_line": sk.get("slowLine"), "levels": sk.get("levels"),
            "spatial_resonance": sk.get("spatial_resonance"), "spatial_badge": sk.get("spatial_badge"), "verdict": sk.get("verdict"),
        }
    else:
        kline_skeleton = None
        missing.append("kline_skeleton")

    # 2) 砖形图 DCBP + TSI(6,6)
    brick_dcbp = fin_brick_cyq.calc_brick_snapshot(bars) if bars else None
    if brick_dcbp is None:
        missing.append("brick_dcbp")

    # 3) 分时量比与 5m 涨速
    intra_doc = pre_intraday if pre_intraday is not None else fetched.get("intraday")
    intra_map = intra_doc.get("metrics") if isinstance(intra_doc, dict) and isinstance(intra_doc.get("metrics"), dict) else {}
    im = intra_map.get(ts_code) or intra_map.get(code6)
    if isinstance(im, dict) and (_num(im.get("vol_ratio")) is not None or _num(im.get("pct_5m")) is not None):
        intraday: dict[str, Any] | None = {
            "trade_date": intra_doc.get("trade_date") if isinstance(intra_doc, dict) else None,
            "asof": intra_doc.get("asof") if isinstance(intra_doc, dict) else None,
            "frozen": intra_doc.get("frozen") if isinstance(intra_doc, dict) else None,
            "vol_ratio": _num(im.get("vol_ratio")), "pct_5m": _num(im.get("pct_5m")),
        }
    else:
        intraday = None
        missing.append("intraday_vol_ratio")

    # 4) 套牢筹码穿透 (CYQ)
    chips_meta = kdoc.get("chips_meta") if isinstance(kdoc.get("chips_meta"), dict) else None
    cyq_chips = fin_brick_cyq.calc_cyq_snapshot(bars, chips_meta) if bars else None
    if cyq_chips is None:
        missing.append("cyq_chips")

    # 5) L2 四档主力资金 (.cah + kline.mf + tianyan)
    mf = kdoc.get("mf") if isinstance(kdoc.get("mf"), dict) and kdoc.get("mf") else None
    if mf is None:
        missing.append("l2_mf")
    cah_4t = fin_brick_cyq.read_cah_four_tier(ts_code, asof_d8 or None, fin_paths.l2_mf_cache_dir())
    if cah_4t is None:
        missing.append("l2_four_tier_cah")
    ty = fetched.get("tianyan")
    if isinstance(ty, dict) and ty.get("available") and isinstance(ty.get("values"), list) and ty["values"]:
        dr = ty.get("daily_ratio") if isinstance(ty.get("daily_ratio"), list) and ty["daily_ratio"] else []
        ty_snap: dict[str, Any] | None = {"asof_date": ty.get("asof_date"), "score_60d": _num(ty["values"][-1]), "latest_daily_ratio": _num(dr[-1]) if dr else None}
    else:
        ty_snap = None
        missing.append("l2_tianyan")
    l2_capital = {"mf_summary": mf, "four_tier_cah": cah_4t, "tianyan": ty_snap}

    # 6) 主线 v3 板块状态
    dna_doc = fetched.get("dna")
    dna_sum = dna_doc.get("summary") if isinstance(dna_doc, dict) and dna_doc.get("available") and isinstance(dna_doc.get("summary"), dict) else None
    cand_boards = [str(b.get("name") or "").strip() for b in boards if b.get("name")]
    if dna_sum and dna_sum.get("sector_name"):
        cand_boards.append(str(dna_sum["sector_name"]).strip())
    hits = [mainline_idx[bn] for bn in cand_boards if isinstance(mainline_idx, dict) and bn in mainline_idx]
    matched_sec = max(hits, key=lambda s: (_rank_grade(s.get("grade")), _num(s.get("ex_top1_yi")) or -999.0)) if hits else None
    if matched_sec is not None or (sc_row and sc_row.get("mainline_grade")):
        mainline_v3: dict[str, Any] | None = {
            "mkt_state3": mkt_state3,
            "sector_name": (matched_sec or {}).get("name") or (dna_sum or {}).get("sector_name") or (cand_boards[0] if cand_boards else None),
            "grade": (matched_sec or {}).get("grade") or (sc_row or {}).get("mainline_grade"),
            "lifecycle_cn": (matched_sec or {}).get("lifecycle_cn") or (sc_row or {}).get("mainline_state"),
            "crowd_score": _num((matched_sec or {}).get("crowd_score")), "crowd_warn": (matched_sec or {}).get("crowd_warn"),
            "ex_top1_yi": _num((matched_sec or {}).get("ex_top1_yi")), "stock_role": (sc_row or {}).get("stock_role"),
            "boards": [b.get("name") for b in boards[:6] if b.get("name")],
        }
    else:
        mainline_v3 = None
        missing.append("mainline_v3")

    # 7) F10 公告/解禁 + v6 评分 + DNA 排雷
    ov = fetched.get("overview")
    if isinstance(ov, dict) and (ov.get("report_date") or ov.get("main_biz") or ov.get("positioning") or "next_unlock" in ov):
        f10_overview: dict[str, Any] | None = {
            "positioning": ov.get("positioning"), "main_biz": ov.get("main_biz"), "report_date": ov.get("report_date"),
            "roe": _num(ov.get("roe")), "deduct_yoy": _num(ov.get("deduct_yoy")), "rev_yoy": _num(ov.get("rev_yoy")),
            "debt_ratio": _num(ov.get("debt_ratio")), "pe_ttm_fb": _num(ov.get("pe_ttm_fb")), "pb_fb": _num(ov.get("pb_fb")),
            "div_plan": ov.get("div_plan"), "smart_tags": ov.get("smart_tags"), "next_unlock": ov.get("next_unlock"),
        }
    else:
        f10_overview = None
        missing.append("f10_overview")

    anns = _query_stock_announcements(code6, limit=5)
    if anns is None:
        missing.append("announcements")

    if isinstance(sc_row, dict):
        v6_snap: dict[str, Any] | None = {
            "score": _num(sc_row.get("score")), "score_in_sector": _num(sc_row.get("score_in_sector")),
            "grade": sc_row.get("grade"), "grade_reason": sc_row.get("grade_reason"),
            "pos_tag": sc_row.get("pos_tag"), "action_tag": sc_row.get("action_tag"),
            "risk_flags": sc_row.get("risk_flags") or [], "p02_hard_red": bool(sc_row.get("p02_hard_red")),
            "rank": sc_row.get("rank"), "rank_in_sector": sc_row.get("rank_in_sector"), "mcap_yi": _num(sc_row.get("mcap_yi")),
        }
    else:
        v6_snap = None
        missing.append("v6_score")

    if dna_sum is not None:
        dna_snap: dict[str, Any] | None = {
            "r3_tox": dna_sum.get("r3_tox"), "r3_score": _num(dna_sum.get("r3_score")),
            "badge": dna_sum.get("badge"), "level": dna_sum.get("level"), "drift_alarm": dna_sum.get("drift_alarm"),
            "idio_akill_120": dna_sum.get("idio_akill_120"), "idio_fbrk_250": dna_sum.get("idio_fbrk_250"),
            "verdict": dna_sum.get("verdict"), "box250": dna_doc.get("box250") if isinstance(dna_doc, dict) else None,
        }
    else:
        dna_snap = None
        missing.append("dna_radar")

    red_flags: list[str] = []
    if v6_snap and v6_snap.get("p02_hard_red"):
        red_flags.append("v6硬红牌(p02_hard_red)")
    red_flags.extend(f"v6风险:{rf}" for rf in ((v6_snap or {}).get("risk_flags") or ()) if rf)
    if dna_snap:
        if str(dna_snap.get("level") or "").upper() in ("HIGH", "DANGER", "TOXIC") or (_num(dna_snap.get("r3_score")) or 0) >= 65:
            red_flags.append(f"DNA高毒({dna_snap.get('badge') or dna_snap.get('r3_tox')})")
        if dna_snap.get("drift_alarm"):
            red_flags.append(f"DNA漂移警报({dna_snap.get('drift_alarm')})")
    if f10_overview and f10_overview.get("next_unlock"):
        red_flags.append(f"180日内限售解禁:{f10_overview['next_unlock']}")
    if brick_dcbp and brick_dcbp.get("today_reversal_label") == "b":
        red_flags.append("砖形图b假翻红(TSI动量未拐头)")
    if cyq_chips and (_num(cyq_chips.get("overhead_10pct_mass")) or 0) >= 35.0:
        red_flags.append(f"上方10%重度套牢压制({cyq_chips['overhead_10pct_mass']}%)")
    if mainline_v3 and mainline_v3.get("crowd_warn"):
        red_flags.append(f"主线板块拥挤预警({mainline_v3.get('sector_name')})")
    for a in (anns or ()):
        if m := _RISK_ANN_RE.search(str(a.get("title") or "")):
            red_flags.append(f"近期公告排雷({m.group(1)}):{a.get('title')[:36]}")
            break

    # 8) 实盘持仓成本联动
    if real_status != "CONFIRMED":
        missing.append("real_ledger")
        real_holding: dict[str, Any] = {"ledger_status": real_status, "in_real_portfolio": None, "warning": f"实盘账本状态={real_status}，严禁静默当作空仓或未持仓"}
    elif code6 in real_map:
        pos = real_map[code6]
        qty, cost_p = float(_num(pos.get("qty")) or 0.0), _num(pos.get("cost_price"))
        mv = round(qty * close, 2) if (close is not None and qty > 0) else None
        pnl = round(qty * (close - cost_p), 2) if (close is not None and cost_p is not None and cost_p > 0) else None
        pnl_pct = round((close / cost_p - 1.0) * 100.0, 2) if (close is not None and cost_p is not None and cost_p > 0) else None
        real_holding = {
            "ledger_status": "CONFIRMED", "in_real_portfolio": True, "qty": int(qty) if qty.is_integer() else qty,
            "cost_price": cost_p, "latest_price": close, "market_value": mv, "unrealized_pnl": pnl, "unrealized_pnl_pct": pnl_pct,
        }
    else:
        real_holding = {"ledger_status": "CONFIRMED", "in_real_portfolio": False, "qty": 0}

    px_s = f"{close:.2f}({pct_chg:+.2f}%)" if (close is not None and pct_chg is not None) else "行情缺失"
    sk_s = f"{kline_skeleton.get('regime') or '—'}/{kline_skeleton.get('spatial_badge') or kline_skeleton.get('pair_state') or '—'}" if kline_skeleton else "骨架缺失"
    br_s = f"{brick_dcbp['direction']}(TSI={brick_dcbp['tsi_6_6']},翻红={brick_dcbp['today_reversal_label'] or '无'})" if brick_dcbp else "砖图缺失"
    vr_s = f"量比{intraday['vol_ratio']}" if (intraday and intraday.get("vol_ratio") is not None) else "量比缺失"
    cyq_s = f"获利盘{cyq_chips['winner_pct']}%/上方10%套牢{cyq_chips['overhead_10pct_mass']}%" if cyq_chips else "筹码缺失"
    l2_s = f"四档主力{cah_4t['main_2tier_net_wan']:+.1f}万" if cah_4t else (f"主力{(mf or {}).get('主力资金')}万" if mf else "L2缺失")
    ml_s = f"{mainline_v3.get('sector_name')}[{mainline_v3.get('grade') or '—'}]" if mainline_v3 else "主线缺失"
    hold_s = f"实盘在持{real_holding['qty']}股(成本{real_holding.get('cost_price')},浮盈{real_holding.get('unrealized_pnl_pct')}%)" if real_holding.get("in_real_portfolio") is True else ("实盘未持仓" if real_holding.get("in_real_portfolio") is False else f"实盘账本{real_status}")
    rf_s = f"⚠排雷:{'；'.join(red_flags[:4])}" if red_flags else "排雷:无硬红灯"
    miss_s = f"｜缺失字段:{','.join(missing)}" if missing else ""

    return {
        "ok": bool(bars or v6_snap or f10_overview), "ts_code": ts_code, "code6": code6, "name": name,
        "asof": asof_raw or (v6_snap and "score_cached") or None,
        "quote": {"close": close, "pct_chg": pct_chg, "turnover": _num(last_bar.get("turnover")), "amount": _num(last_bar.get("amount")), "amv": _num(last_bar.get("amv"))} if bars else None,
        "kline_skeleton": kline_skeleton, "brick_dcbp": brick_dcbp, "intraday": intraday, "cyq_chips": cyq_chips,
        "l2_capital": l2_capital, "mainline_v3": mainline_v3,
        "f10_and_risk": {"f10_overview": f10_overview, "announcements": anns, "v6_score": v6_snap, "dna_radar": dna_snap, "red_flags": red_flags},
        "real_holding": real_holding, "missing_fields": missing,
        "summary_cn": f"【{name}({ts_code})】{px_s}｜骨架:{sk_s}｜砖图:{br_s}｜{vr_s}｜{cyq_s}｜{l2_s}｜主线:{ml_s}｜{hold_s}｜{rf_s}{miss_s}",
    }


def run_stock_diag(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    target = str(getattr(args, "target", "") or getattr(args, "code", "") or "").strip()
    resolved = resolve_stock_query(target)
    if resolved is None:
        return EXIT_ERR, {"ok": False, "error": "STOCK_NOT_FOUND", "query": target, "detail": f"无法解析 A 股/ETF 代码或名称: {target}"}
    base_url = (getattr(args, "panel_url", "") or fin_paths.panel_api_base()).rstrip("/")
    timeout = float(getattr(args, "timeout", 4.5) or 4.5)
    ml_idx, mkt_state3 = _load_mainline_index(base_url, timeout)
    real_st, real_map = _load_real_positions_map()
    diag = diagnose_one_stock(resolved[0], resolved[1], resolved[2], base_url=base_url, timeout=timeout, score_map=_load_score_map(), mainline_idx=ml_idx, mkt_state3=mkt_state3, real_status=real_st, real_map=real_map)
    return (EXIT_OK if diag["ok"] else EXIT_ERR), diag


def run_portfolio_diag(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    base_url = (getattr(args, "panel_url", "") or fin_paths.panel_api_base()).rstrip("/")
    timeout = float(getattr(args, "timeout", 4.5) or 4.5)
    real_st, real_map = _load_real_positions_map()
    explicit_codes = [tok.strip() for raw in (getattr(args, "codes", None) or ()) for tok in str(raw).replace("，", ",").split(",") if tok.strip()]

    if not explicit_codes and not getattr(args, "include_watchlist", False) and real_st != "CONFIRMED":
        return EXIT_ERR, {
            "ok": False, "ledger_scope": "real", "status": real_st, "error": real_st,
            "ledger_missing": real_st == "MISSING", "ledger_corrupt": real_st == "CORRUPT",
            "detail": f"实盘账本状态为 {real_st}，拒绝静默按空仓诊断；请先修复账本或显式传 --codes / --include-watchlist。",
        }

    targets: list[tuple[str, str, str]] = []
    seen_c6: set[str] = set()
    for c6, pos in sorted(real_map.items()):
        if (r := resolve_stock_query(str(pos.get("code") or c6))) and r[1] not in seen_c6:
            seen_c6.add(r[1]); targets.append((r[0], r[1], str(pos.get("name") or r[2])))
    if getattr(args, "include_watchlist", False) and fin_paths.watchlist_path().is_file():
        try:
            wdoc = json.loads(fin_paths.watchlist_path().read_text(encoding="utf-8-sig"))
            for it in (wdoc.get("items") or ()):
                if isinstance(it, dict) and str(it.get("kind") or "stock") == "stock" and (r := resolve_stock_query(str(it.get("code") or ""))) and r[1] not in seen_c6:
                    seen_c6.add(r[1]); targets.append((r[0], r[1], str(it.get("name") or r[2])))
        except Exception:  # noqa: BLE001
            pass
    for raw_c in explicit_codes:
        if (r := resolve_stock_query(raw_c)) and r[1] not in seen_c6:
            seen_c6.add(r[1]); targets.append(r)

    if not targets:
        return EXIT_OK, {
            "ok": True, "ledger_scope": "real", "ledger_status": real_st, "count": 0, "items": [], "missing_fields": [],
            "portfolio_metrics": {"real_positions_count": 0, "total_market_value": 0.0, "total_unrealized_pnl": 0.0},
            "summary_cn": "【主人实盘仓诊断 · 已确认空仓(0只)】当前无在持实盘标的（未附加自选或指定代码）。",
        }

    targets = targets[: int(getattr(args, "max_stocks", 20) or 20)]
    score_map = _load_score_map()
    ml_idx, mkt_state3 = _load_mainline_index(base_url, timeout)
    pre_intra = _http_get_json(f"{base_url}/api/p/intraday/watch-metrics?codes={urllib.parse.quote(','.join(t[0] for t in targets))}", timeout=timeout)
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
        futs = [pool.submit(diagnose_one_stock, ts, c6, nm, base_url=base_url, timeout=timeout, score_map=score_map, mainline_idx=ml_idx, mkt_state3=mkt_state3, real_status=real_st, real_map=real_map, pre_intraday=pre_intra) for ts, c6, nm in targets]
        items = [f.result() for f in futs]

    real_its = [it for it in items if it["real_holding"].get("in_real_portfolio")]
    mv_miss = any(it["real_holding"].get("market_value") is None for it in real_its)
    pnl_miss = any(it["real_holding"].get("unrealized_pnl") is None for it in real_its)
    tot_mv = None if mv_miss else round(sum(float(it["real_holding"]["market_value"]) for it in real_its), 2)
    tot_pnl = None if pnl_miss else round(sum(float(it["real_holding"]["unrealized_pnl"]) for it in real_its), 2)
    top_missing = [*(["portfolio_total_market_value"] if mv_miss else []), *(["portfolio_total_unrealized_pnl"] if pnl_miss else []), *sorted({f"{it['code6']}:{mf}" for it in items for mf in it["missing_fields"]})]
    flagged = [f"{it['name']}({len(it['f10_and_risk']['red_flags'])}项)" for it in items if it["f10_and_risk"]["red_flags"]]
    mv_s = f"{tot_mv:.2f}" if tot_mv is not None else "缺失"
    pnl_s = f"{tot_pnl:+.2f}" if tot_pnl is not None else "缺失"
    return EXIT_OK, {
        "ok": True, "ledger_scope": "real", "ledger_status": real_st, "mkt_state3": mkt_state3, "count": len(items),
        "portfolio_metrics": {"real_positions_count": len(real_map), "total_market_value": tot_mv, "total_unrealized_pnl": tot_pnl, "flagged_stocks": flagged},
        "missing_fields": top_missing, "items": items,
        "summary_cn": f"【持仓/股票池多维诊断】共诊断 {len(items)} 只（实盘在持 {len(real_map)} 只 · 总市值 {mv_s} · 合计浮盈 {pnl_s}）｜排雷预警标的：{('、'.join(flagged)) if flagged else '0只'}",
    }

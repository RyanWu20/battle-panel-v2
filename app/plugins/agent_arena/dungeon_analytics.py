# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/dungeon_analytics.py · 5→500+ 场双层 Master-Detail 超额 Alpha 进化统计与窗口编排（零 import tools.*）。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.shared.plugin_kit import load_sibling_module

_STORE = load_sibling_module(__file__, __package__ or "", "agent_arena", "store")
_PERF = load_sibling_module(__file__, __package__ or "", "agent_arena", "performance")
_RDUN = load_sibling_module(__file__, __package__ or "", "agent_arena", "random_dungeon")


def _sf(v: Any) -> float | None:
    if v is None or isinstance(v, bool) or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _d8(raw: Any) -> str:
    s = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return s[:8] if len(s) >= 8 else ""


def _fmt_d8(d8: str) -> str:
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}" if (len(d8) == 8 and d8.isdigit()) else str(d8 or "")


def extract_campaign_points(sim_dir: Path, uid: str, rec: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """抽取单场战役逐日净值序列、元数据、期末持仓与真实成交流水。"""
    u_dir = sim_dir / "universes" / uid
    st = _STORE.read_json_safe(u_dir / "state.json", None) or {}
    rm = ((st.get("meta") or {}).get("replay") or {}) if isinstance(st.get("meta"), dict) else {}
    fs = rec.get("final_summary") if isinstance(rec.get("final_summary"), dict) else {}
    init_cash = _sf(st.get("initial_cash")) or _sf(rec.get("initial_cash")) or 500000.0
    start_d8 = _d8(rec.get("start_date") or rm.get("start_date") or st.get("trade_date"))

    by_d: dict[str, float] = {}
    for pt in (st.get("equity_curve") or []):
        if isinstance(pt, dict) and _d8(pt.get("date") or pt.get("trade_date")) and (_sf(pt.get("equity")) or 0) > 0:
            by_d[_d8(pt.get("date") or pt.get("trade_date"))] = float(_sf(pt.get("equity")) or init_cash)
    for dh in (rm.get("day_history") or []):
        if isinstance(dh, dict) and _d8(dh.get("trade_date")) and (_sf(dh.get("end_equity")) or 0) > 0:
            by_d[_d8(dh.get("trade_date"))] = float(_sf(dh.get("end_equity")) or init_cash)

    positions: list[dict[str, Any]] = []
    pos_mv = 0.0
    for code, pos in (st.get("positions") or {}).items():
        if not isinstance(pos, dict) or (qty := int(pos.get("qty") or 0)) <= 0:
            continue
        cost = _sf(pos.get("avg_cost")) or 0.0
        lp = _sf(pos.get("last_price")) or cost
        mv = round(qty * lp, 2)
        pos_mv += mv
        positions.append({
            "ts_code": str(code), "name": str(pos.get("name") or code), "qty": qty,
            "avg_cost": round(cost, 3), "last_price": round(lp, 3),
            "pnl_pct": round((lp / cost - 1.0) * 100.0, 2) if cost > 0 else 0.0,
            "stop_loss_1r": _sf(pos.get("stop_loss_1r")),
        })

    cur_eq = _sf(fs.get("final_equity"))
    if cur_eq is None and st:
        cur_eq = round((_sf(st.get("cash")) or 0.0) + pos_mv, 2)
    if cur_eq is None:
        cur_eq = _sf(rec.get("equity")) or init_cash

    cur_d8 = _d8(fs.get("end_date") or st.get("trade_date") or rec.get("trade_date") or start_d8)
    if cur_d8 and cur_eq > 0:
        by_d[cur_d8] = round(cur_eq, 2)
    if start_d8 and start_d8 not in by_d:
        by_d[start_d8] = round(init_cash, 2)

    pts = [
        {"date": d8, "label": _fmt_d8(d8), "equity": eq, "ret_pct": round((eq / init_cash - 1.0) * 100.0, 2) if init_cash > 0 else 0.0}
        for d8, eq in sorted(by_d.items())
    ]
    execs = _STORE.read_jsonl_safe(u_dir / "executions.jsonl")
    win = _PERF._compute_closed_win_stats(execs)
    mdd = _sf(fs.get("max_drawdown_pct"))
    if mdd is None:
        mdd = _PERF._calc_max_drawdown([p["equity"] for p in pts])
    ret_pct = _sf(fs.get("return_pct"))
    if ret_pct is None and init_cash > 0:
        ret_pct = round((cur_eq / init_cash - 1.0) * 100.0, 2)

    preset_id = str(rec.get("preset_id") or ((st.get("meta") or {}).get("preset_id") if isinstance(st.get("meta"), dict) else "") or "").strip()
    cohort_id = str(rec.get("cohort_id") or "").strip()
    title = str(rec.get("name") or st.get("name") or "全景模拟战役")
    is_random = bool(rec.get("is_random_dungeon") or preset_id.startswith("rnd_") or ("随机" in title))

    meta = {
        "replay_uid": uid,
        "title": title,
        "preset_id": preset_id,
        "cohort_id": cohort_id,
        "is_random": is_random,
        "status": str(rec.get("status") or "ACTIVE").upper(),
        "blind_mode": bool(rec.get("blind_mode")),
        "blind_spec": rec.get("blind_spec") if isinstance(rec.get("blind_spec"), dict) else None,
        "start_date": start_d8,
        "end_date": cur_d8,
        "day_index": int(rm.get("day_index") or rec.get("day_index") or 1),
        "days_completed": int(fs.get("days_completed") or rm.get("day_index") or rec.get("day_index") or 1),
        "campaign_days": int(rm.get("campaign_days") or rec.get("campaign_days") or 5),
        "sim_time": str(st.get("sim_time") or rec.get("sim_time") or "15:00")[:5],
        "phase_label": str(rec.get("phase_label") or "推演中"),
        "initial_cash": round(init_cash, 2),
        "equity": round(cur_eq, 2),
        "return_pct": ret_pct,
        "max_drawdown_pct": mdd,
        "trade_count": int(fs.get("trade_count") if fs.get("trade_count") is not None else len(execs)),
        "win_rate_pct": _sf(fs.get("win_rate")) if fs.get("win_rate") is not None else win["win_rate_pct"],
        "started_at": str(rec.get("started_at") or rec.get("ended_at") or st.get("updated_at") or ""),
        "ended_at": str(rec.get("ended_at") or rec.get("updated_at") or st.get("updated_at") or ""),
    }
    return pts, meta, positions, execs


def _bench_stats_for_span(
    bench_dates: list[str], bench_closes: list[float], bench_idx: dict[str, int], start_d8: str, end_d8: str, camp_days: int,
) -> dict[str, Any]:
    """基于基准日线计算任意副本区间的同期基准收益与四桶行情体制。"""
    if not bench_dates or not start_d8:
        return {"bench_ret_pct": None, "regime_tag": "range_rotation", "regime_label": "震荡轮动"}
    i0 = bench_idx.get(start_d8)
    if i0 is None:
        later = [idx for idx, d in enumerate(bench_dates) if d >= start_d8]
        i0 = later[0] if later else None
    if i0 is None:
        return {"bench_ret_pct": None, "regime_tag": "range_rotation", "regime_label": "震荡轮动"}

    if end_d8 and end_d8 in bench_idx and bench_idx[end_d8] >= i0:
        i1 = bench_idx[end_d8]
    else:
        i1 = min(len(bench_dates) - 1, i0 + max(1, camp_days) - 1)
    span_len = max(1, i1 - i0 + 1)
    if i0 == 0:
        base_px = bench_closes[0]
        end_px = bench_closes[i1]
        ret_pct = round((end_px / base_px - 1.0) * 100.0, 2) if base_px > 0 else 0.0
        tag = _RDUN.classify_regime_metrics(ret_pct, min(0.0, ret_pct), 0.0)
        return {"bench_ret_pct": ret_pct, "regime_tag": tag, "regime_label": _RDUN.REGIME_META[tag]["label"]}
    reg = _RDUN.compute_window_regime(bench_closes, i0, span_len)
    return {"bench_ret_pct": reg["ret_pct"], "regime_tag": reg["regime_tag"], "regime_label": reg["regime_label"]}


def _has_window_crossfire(entries_by_seat: dict[str, tuple[Any, dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]]) -> bool:
    """快速判定该副本场次是否存在多宠真实同票交锋（>=2 宠同标的真实成交或期末共持）。"""
    if len(entries_by_seat) < 2:
        return False
    code_owners: dict[str, set[str]] = {}
    for aid, (_, _, pos_list, exec_list) in entries_by_seat.items():
        for ex in exec_list:
            if not isinstance(ex, dict):
                continue
            if str(ex.get("status") or "").strip().upper() in ("CANCELLED", "CANCELED", "REJECTED", "PENDING", "NEEDS_CONFIRM", "EXPIRED"):
                continue
            fq = ex.get("filled_qty") if ex.get("filled_qty") is not None else ex.get("qty")
            if int(_sf(fq) or 0) > 0:
                c = str(ex.get("ts_code") or ex.get("code") or "").strip().upper()
                if c:
                    code_owners.setdefault(c, set()).add(aid)
        for p in pos_list:
            if isinstance(p, dict) and int(p.get("qty") or 0) > 0:
                c = str(p.get("ts_code") or "").strip().upper()
                if c:
                    code_owners.setdefault(c, set()).add(aid)
    return any(len(owners) >= 2 for owners in code_owners.values())


def _rolling_mean(vals: list[float], win: int = 10) -> list[float]:
    out: list[float] = []
    for i in range(len(vals)):
        seg = vals[max(0, i - win + 1) : i + 1]
        out.append(round(sum(seg) / len(seg), 2))
    return out


def build_dungeon_windows_and_progression(
    ctx: Any,
    store: Any,
    seats: list[dict[str, Any]],
    *,
    sim_dir: Path,
    window_key: str = "",
    agent_filter: str = "all",
) -> dict[str, Any]:
    """构建支持 500+ 场的 cohort 独立窗口字典、活跃战役清单与 Tier A 双层超额 Alpha 进化曲线。"""
    rnd_doc = _RDUN.load_random_dungeons(store).get("dungeons") or {}
    sh_raw = _PERF._load_benchmark_series(ctx, "000001.SH")
    if not sh_raw:
        sh_raw = _PERF._load_benchmark_series(ctx, "880008.SH")
    bench_dates = [d for d, _ in sh_raw]
    bench_closes = [float(c) for _, c in sh_raw]
    bench_idx = {d: i for i, d in enumerate(bench_dates)}

    campaigns_by_win: dict[str, dict[str, tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]]] = {}
    active_replay_by_seat: dict[str, dict[str, Any]] = {}
    active_campaigns: list[dict[str, Any]] = []
    career_by_seat: dict[str, dict[str, Any]] = {}
    seat_meta_map = {str(s["agent_id"]): (idx, s) for idx, s in enumerate(seats)}

    for slot_idx, s in enumerate(seats):
        aid = str(s["agent_id"])
        aname = str(s.get("name") or aid)
        cdoc = store.load_replay_campaigns(aid).get("campaigns") or {}
        act_uid = str(s.get("active_replay_uid") or "").strip()
        all_uids = list(dict.fromkeys(list(cdoc.keys()) + [str(u) for u in (s.get("replay_uids") or []) if u]))
        fin_rets: list[float] = []
        act_cnt = 0
        fin_cnt = 0
        uncohorted_seen: dict[str, int] = {}

        for uid in all_uids:
            rec = cdoc.get(uid) or {"replay_uid": uid}
            pts, meta, pos, execs = extract_campaign_points(sim_dir, uid, rec)
            cid = meta["cohort_id"]
            sd = meta["start_date"]
            if not sd and not cid:
                continue
            if cid:
                wkey = cid
            else:
                cnt_sd = uncohorted_seen.get(sd, 0)
                uncohorted_seen[sd] = cnt_sd + 1
                wkey = sd if cnt_sd == 0 else f"{sd}_{cnt_sd + 1}"

            rnd_rec = rnd_doc.get(cid) if cid else None
            if isinstance(rnd_rec, dict):
                meta["is_random"] = True
                meta["dungeon_code"] = str(rnd_rec.get("dungeon_code") or "")

            if meta["status"] == "ACTIVE":
                act_cnt += 1
            else:
                fin_cnt += 1
                if meta.get("return_pct") is not None:
                    fin_rets.append(float(meta["return_pct"]))

            if uid == act_uid and meta["status"] == "ACTIVE":
                is_blind_act = bool(meta["blind_mode"])
                sealed_active = bool(is_blind_act and meta["is_random"])
                m_code = re.search(r"#(\d{4})\b", str(meta.get("title") or ""))
                code_act = str(meta.get("dungeon_code") or (m_code.group(1) if m_code else "")).strip()
                if sealed_active:
                    disp_title = f"神秘随机副本 #{code_act}" if code_act else "神秘随机副本（盲测中）"
                elif is_blind_act:
                    disp_title = re.sub(r"(顺风主升|震荡轮动|急跌逆风|冰点修复|\b20\d{2}(?:[-/.]\d{2}[-/.]\d{2}|\d{4})\b)", "盲测保密", str(meta["title"])).strip() or "全景模拟战役（盲测中）"
                else:
                    disp_title = meta["title"]
                act_entry = {k: v for k, v in meta.items() if k != "blind_spec"}
                if is_blind_act:
                    act_entry["title"] = disp_title
                    act_entry["start_date"] = ""
                    act_entry["end_date"] = ""
                act_entry.update({
                    "window_key": wkey, "agent_id": aid, "agent_name": aname, "slot_idx": slot_idx,
                    "chibi_skin": str(s.get("chibi_skin") or ""), "theme_color": str(s.get("theme_color") or ""),
                    "display_title": disp_title,
                    "display_date": "盲测保密中" if is_blind_act else _fmt_d8(meta["end_date"] or sd),
                    "position_count": len(pos),
                })
                active_replay_by_seat[aid] = act_entry
                active_campaigns.append(act_entry)

            prev = campaigns_by_win.setdefault(wkey, {}).get(aid)
            if prev is None or (meta["status"] == "ACTIVE" and prev[1]["status"] != "ACTIVE") or uid == all_uids[-1]:
                campaigns_by_win[wkey][aid] = (pts, meta, pos, execs)

        career_by_seat[aid] = {
            "total_count": len(all_uids),
            "finished_count": fin_cnt,
            "active_count": act_cnt,
            "avg_return_pct": round(sum(fin_rets) / len(fin_rets), 2) if fin_rets else None,
            "best_return_pct": round(max(fin_rets), 2) if fin_rets else None,
            "dojo_count": len(s.get("dojo_uids") or []),
        }

    eff_agent = str(agent_filter or "all").strip().lower()
    if eff_agent != "all" and eff_agent not in seat_meta_map:
        eff_agent = "all"

    windows_all: list[dict[str, Any]] = []
    for wk, m in campaigns_by_win.items():
        metas = [t[1] for t in m.values()]
        first_m = metas[0]
        sd = max((x["start_date"] for x in metas if x["start_date"]), default="")
        ed = max((x["end_date"] for x in metas if x["end_date"]), default=sd)
        camp_days = max((int(x["campaign_days"] or 5) for x in metas), default=5)
        act_c = sum(1 for x in metas if x["status"] == "ACTIVE")
        is_blind = any(bool(x.get("blind_mode")) for x in metas)
        cid = next((x["cohort_id"] for x in metas if x.get("cohort_id")), "")
        rnd_rec = rnd_doc.get(cid) if cid else None
        is_random = bool(rnd_rec or any(x.get("is_random") for x in metas))

        if isinstance(rnd_rec, dict) and rnd_rec.get("regime_tag") in _RDUN.REGIME_META:
            reg_tag = str(rnd_rec["regime_tag"])
            reg_lbl = _RDUN.REGIME_META[reg_tag]["label"]
            bench_ret = _sf(rnd_rec.get("bench_ret_pct"))
        else:
            b_info = _bench_stats_for_span(bench_dates, bench_closes, bench_idx, sd, ed, camp_days)
            reg_tag, reg_lbl, bench_ret = b_info["regime_tag"], b_info["regime_label"], b_info["bench_ret_pct"]

        sealed = bool(act_c > 0 and is_blind)
        raw_title = str((rnd_rec or {}).get("title") or first_m["title"] or "历史模拟副本")
        m_wcode = re.search(r"#(\d{4})\b", raw_title)
        code4 = str((rnd_rec or {}).get("dungeon_code") or first_m.get("dungeon_code") or (m_wcode.group(1) if m_wcode else "")).strip()
        if not sealed and isinstance(rnd_rec, dict) and rnd_rec.get("dungeon_code"):
            disp_title = f"随机副本 #{rnd_rec['dungeon_code']} · {reg_lbl}"
        elif sealed and is_random:
            disp_title = f"神秘随机副本 #{code4}" if code4 else "神秘随机副本"
        elif sealed:
            disp_title = re.sub(r"(顺风主升|震荡轮动|急跌逆风|冰点修复|\b20\d{2}(?:[-/.]\d{2}[-/.]\d{2}|\d{4})\b)", "盲测保密", raw_title).strip() or "历史模拟副本（盲测中）"
        else:
            disp_title = raw_title

        seat_replays: list[dict[str, Any]] = []
        alphas_all: list[float] = []
        rets_all: list[float] = []
        daily_alphas_all: list[float] = []
        for aid_k, (_, cm, _, _) in sorted(m.items(), key=lambda kv: seat_meta_map.get(kv[0], (99, {}))[0]):
            s_idx, s_obj = seat_meta_map.get(aid_k, (0, {"name": aid_k}))
            r_val = _sf(cm.get("return_pct"))
            ex_val = round(r_val - (bench_ret if bench_ret is not None else 0.0), 2) if r_val is not None else None
            d_comp = max(1, int(cm.get("days_completed") or camp_days or 1))
            d_ex = round(ex_val / d_comp, 2) if ex_val is not None else None
            if cm["status"] != "ACTIVE" and r_val is not None and ex_val is not None:
                rets_all.append(r_val)
                alphas_all.append(ex_val)
                daily_alphas_all.append(d_ex if d_ex is not None else 0.0)
            seat_replays.append({
                "agent_id": aid_k,
                "name": str(s_obj.get("name") or aid_k),
                "slot_idx": s_idx,
                "chibi_skin": str(s_obj.get("chibi_skin") or ""),
                "theme_color": str(s_obj.get("theme_color") or ""),
                "replay_uid": cm["replay_uid"],
                "status": cm["status"],
                "return_pct": r_val,
                "excess_alpha_pct": ex_val,
                "daily_excess_pct": d_ex,
            })

        has_cf = _has_window_crossfire(m)
        sort_chron_raw = max((x.get("ended_at") or x.get("started_at") or sd for x in metas), default=sd)
        raw_sort_key = f"{sd}_{sort_chron_raw}_{wk}"
        windows_all.append({
            "window_key": wk,
            "cohort_id": cid,
            "_raw_sd": sd,
            "_raw_sort": raw_sort_key,
            "start_date_d8": "" if sealed else sd,
            "start_date": "盲测保密中" if sealed else _fmt_d8(sd),
            "end_date": "" if sealed else _fmt_d8(ed),
            "campaign_days": camp_days,
            "title": disp_title if sealed else raw_title,
            "display_title": disp_title,
            "blind_mode": is_blind,
            "sealed": sealed,
            "regime_tag": "sealed" if sealed else reg_tag,
            "regime_label": "完赛揭晓" if sealed else reg_lbl,
            "bench_return_pct": None if sealed else bench_ret,
            "seat_count": len(m),
            "active_count": act_c,
            "is_multi_pk": len(m) >= 2,
            "is_random": is_random,
            "is_classic": not is_random,
            "has_crossfire": has_cf,
            "participating_agents": [sr["agent_id"] for sr in seat_replays],
            "seat_replays": seat_replays,
            "avg_return_pct": round(sum(rets_all) / len(rets_all), 2) if rets_all else None,
            "avg_excess_alpha_pct": round(sum(alphas_all) / len(alphas_all), 2) if alphas_all else None,
            "avg_daily_excess_pct": round(sum(daily_alphas_all) / len(daily_alphas_all), 2) if daily_alphas_all else None,
            "sort_chron": f"sealed_{sort_chron_raw}_{wk}" if sealed else raw_sort_key,
            "label": (
                f"{disp_title}（{len(m)}宠参训中）" if sealed
                else f"{_fmt_d8(sd)} 起 · {disp_title}（{len(m)}宠参赛）"
            ),
        })

    if eff_agent != "all":
        campaign_windows = [w for w in windows_all if eff_agent in w["participating_agents"]]
    else:
        campaign_windows = list(windows_all)

    campaign_windows.sort(
        key=lambda w: (w["active_count"] > 0, w["_raw_sd"], w["_raw_sort"], w["seat_count"]),
        reverse=True,
    )

    req_wk = str(window_key or "").strip()
    req_d8 = _d8(req_wk)
    valid_keys = {w["window_key"] for w in campaign_windows}
    if req_wk and req_wk in valid_keys:
        sel_win = req_wk
    elif req_d8 and req_d8 in valid_keys:
        sel_win = req_d8
    elif req_d8:
        by_sd = next((w["window_key"] for w in campaign_windows if not w["sealed"] and w["start_date_d8"] == req_d8), "")
        sel_win = by_sd or (campaign_windows[0]["window_key"] if campaign_windows else "")
    else:
        sel_win = campaign_windows[0]["window_key"] if campaign_windows else ""

    # Tier A：按完赛时间升序构建跨副本超额 Alpha 柱 + 近 10 场 Rolling MA 进化曲线 + 四桶胜率摘要
    finished_chron = sorted(
        [w for w in campaign_windows if w["active_count"] == 0 and w.get("avg_excess_alpha_pct") is not None],
        key=lambda w: w["_raw_sort"],
    )
    for w in windows_all:
        w.pop("_raw_sd", None)
        w.pop("_raw_sort", None)
    runs_out: list[dict[str, Any]] = []
    pet_hist: dict[str, list[tuple[int, float, float, float]]] = {}
    reg_stats: dict[str, list[float]] = {"tailwind": [], "range": [], "adversity": []}
    sample_alphas: list[float] = []

    for idx_c, w in enumerate(finished_chron):
        sr_map = {sr["agent_id"]: sr for sr in w["seat_replays"] if sr["status"] != "ACTIVE" and sr["excess_alpha_pct"] is not None}
        if eff_agent != "all":
            sr = sr_map.get(eff_agent)
            if not sr:
                continue
            a_val = float(sr["excess_alpha_pct"])
            r_val = float(sr["return_pct"] or 0.0)
            d_val = float(sr["daily_excess_pct"] or 0.0)
            sample_alphas.append(a_val)
            rtag = w["regime_tag"]
            b_key = "tailwind" if rtag == "tailwind_rally" else ("range" if rtag == "range_rotation" else "adversity")
            reg_stats[b_key].append(a_val)
        else:
            a_val = float(w["avg_excess_alpha_pct"])
            r_val = float(w["avg_return_pct"] or 0.0)
            d_val = float(w["avg_daily_excess_pct"] or 0.0)
            for sr in sr_map.values():
                sa = float(sr["excess_alpha_pct"])
                sample_alphas.append(sa)
                rtag = w["regime_tag"]
                b_key = "tailwind" if rtag == "tailwind_rally" else ("range" if rtag == "range_rotation" else "adversity")
                reg_stats[b_key].append(sa)

        run_pos = len(runs_out)
        for aid_k, sr in sr_map.items():
            pet_hist.setdefault(aid_k, []).append((
                run_pos, float(sr["excess_alpha_pct"]), float(sr["return_pct"] or 0.0), float(sr["daily_excess_pct"] or 0.0),
            ))
        runs_out.append({
            "run_index": run_pos + 1,
            "window_key": w["window_key"],
            "title": w["display_title"],
            "start_date": w["start_date"],
            "end_date": w["end_date"],
            "campaign_days": w["campaign_days"],
            "regime_tag": w["regime_tag"],
            "regime_label": w["regime_label"],
            "seat_count": w["seat_count"],
            "bench_return_pct": w["bench_return_pct"],
            "excess_alpha_pct": round(a_val, 2),
            "return_pct": round(r_val, 2),
            "daily_excess_pct": round(d_val, 2),
        })

    alpha_ma10 = _rolling_mean([r["excess_alpha_pct"] for r in runs_out], 10)
    ret_ma10 = _rolling_mean([r["return_pct"] for r in runs_out], 10)
    daily_ma10 = _rolling_mean([r["daily_excess_pct"] for r in runs_out], 10)
    for i, r in enumerate(runs_out):
        r["rolling_alpha_10"] = alpha_ma10[i]
        r["rolling_return_10"] = ret_ma10[i]
        r["rolling_daily_10"] = daily_ma10[i]

    pet_ma_lines: list[dict[str, Any]] = []
    target_seat_ids = [eff_agent] if eff_agent != "all" else [str(s["agent_id"]) for s in seats]
    for aid_k in target_seat_ids:
        pts_h = pet_hist.get(aid_k) or []
        if not pts_h:
            continue
        s_idx, s_obj = seat_meta_map.get(aid_k, (0, {"name": aid_k}))
        ma_a = _rolling_mean([p[1] for p in pts_h], 10)
        ma_r = _rolling_mean([p[2] for p in pts_h], 10)
        ma_d = _rolling_mean([p[3] for p in pts_h], 10)
        pet_ma_lines.append({
            "agent_id": aid_k,
            "name": str(s_obj.get("name") or aid_k),
            "slot_idx": s_idx,
            "theme_color": str(s_obj.get("theme_color") or ""),
            "theme_color_var": str(s_obj.get("theme_color_var") or ""),
            "chibi_skin": str(s_obj.get("chibi_skin") or ""),
            "points": [
                {"x_idx": pts_h[j][0], "alpha_ma": ma_a[j], "return_ma": ma_r[j], "daily_ma": ma_d[j]}
                for j in range(len(pts_h))
            ],
        })

    def _win_rate(arr: list[float]) -> float | None:
        return round(sum(1 for v in arr if v > 0) / len(arr) * 100.0, 1) if arr else None

    progression = {
        "agent_filter": eff_agent,
        "summary": {
            "finished_runs": len(runs_out),
            "sample_count": len(sample_alphas),
            "avg_excess_alpha_pct": round(sum(sample_alphas) / len(sample_alphas), 2) if sample_alphas else None,
            "tailwind_win_rate_pct": _win_rate(reg_stats["tailwind"]),
            "tailwind_count": len(reg_stats["tailwind"]),
            "range_win_rate_pct": _win_rate(reg_stats["range"]),
            "range_count": len(reg_stats["range"]),
            "adversity_win_rate_pct": _win_rate(reg_stats["adversity"]),
            "adversity_count": len(reg_stats["adversity"]),
        },
        "runs": runs_out,
        "pet_ma_lines": pet_ma_lines,
    }

    return {
        "agent_filter": eff_agent,
        "campaigns_by_win": campaigns_by_win,
        "active_replay_by_seat": active_replay_by_seat,
        "active_campaigns": active_campaigns,
        "career_by_seat": career_by_seat,
        "campaign_windows": campaign_windows,
        "selected_window": sel_win,
        "progression": progression,
    }

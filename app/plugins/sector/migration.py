# -*- coding: utf-8 -*-
"""sector 插件 v3.0：0-100 同层分位跃迁、双锚水位尺与 PIT 零穿越近 60 日效度引擎（纯只读）。"""
from __future__ import annotations

import contextlib
import copy
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from fastapi import HTTPException

from app.core.contract import get_sim_context
from app.shared.plugin_kit import load_sibling_module

_store, _live_pct, _crowding = (
    load_sibling_module(__file__, __package__ or "", "sector", n)
    for n in ("store", "live_pct", "crowding_v3")
)

MIG_LEVELS = ("ALL", "L2", "L3", "CONCEPT")
BOARD_LEVELS = ("L2", "L3", "CONCEPT")
VAL_LEVELS = ("IND", "L2", "L3")
HORIZONS = (1, 3, 5)
GOLDEN_HORIZONS = (5, 10)
SCORE_WINS: Tuple[Tuple[int, float], ...] = ((1, 0.15), (3, 0.20), (5, 0.25), (10, 0.25), (20, 0.15))
BUCKETS_4 = ("0-25", "25-50", "50-75", "75-100")
VALIDITY_DISCLAIMER = (
    "仅采用成分稳定的同花顺二/三级行业与 board_flow.pct 因果序列回算，剔除静态概念后视偏差；"
    "未扣交易滑点，供监控近期市场轮动风格（追强 vs 潜伏 vs 避坑）参考"
)

_MIG_CACHE: Dict[tuple, Dict[str, Any]] = {}
_VAL_CACHE: Dict[tuple, Dict[str, Any]] = {}
_CACHE_MAX = 48


def clear_caches() -> None:
    with _store._CACHE_LOCK:
        _MIG_CACHE.clear()
        _VAL_CACHE.clear()
        _crowding._V3_SNAP_CACHE.clear()


def _bucket4(p: Optional[float]) -> Optional[int]:
    if p is None or not math.isfinite(p):
        return None
    return 0 if p < 25.0 else (1 if p < 50.0 else (2 if p < 75.0 else 3))


def _norm_req_date(date: Optional[str]) -> Optional[str]:
    if date is None or str(date).strip() == "":
        return None
    if not (d8 := _live_pct.norm_date8(date)):
        raise HTTPException(status_code=400, detail="date 格式无效，需 YYYY-MM-DD 或 YYYYMMDD")
    return _live_pct.fmt_date_dash(d8)


def _pit_ceiling_dash(ctx: Any) -> Tuple[Optional[str], bool]:
    if not _store._is_sim_replay(ctx):
        return None, False
    dw_raw = _store._sim_call(ctx, "daily_watermark") or getattr(get_sim_context(), "daily_watermark", "")
    if dw_d8 := _live_pct.norm_date8(dw_raw):
        return _live_pct.fmt_date_dash(dw_d8), False
    eff_dt = _store._sim_call(ctx, "effective_now")
    if eff_dt is not None and hasattr(eff_dt, "strftime"):
        rev = bool(_store._sim_call(ctx, "is_revealed") or getattr(get_sim_context(), "reveal", False))
        return eff_dt.strftime("%Y-%m-%d"), ((eff_dt.hour, eff_dt.minute) < (15, 0) and not rev)
    if ctx_d8 := _live_pct.norm_date8(getattr(get_sim_context(), "as_of_date", "")):
        sim_dt = _store._sim_now(ctx)
        rev = bool(_store._sim_call(ctx, "is_revealed") or getattr(get_sim_context(), "reveal", False))
        return _live_pct.fmt_date_dash(ctx_d8), ((sim_dt.hour, sim_dt.minute) < (15, 0) and not rev)
    raise HTTPException(status_code=503, detail="SimReplay 回放水位未就绪（fail-closed）")


def _resolve_pit_date_latest(ctx: Any, conn: Any, date: Optional[str], owner: Any = None) -> Tuple[Optional[str], bool]:
    req_dash = _norm_req_date(date)
    ceiling, strict_lt = _pit_ceiling_dash(ctx)
    if ceiling:
        op = "<" if strict_lt else "<="
        rows = _store._fetch(conn, f"SELECT MAX(date) AS d FROM daily_total WHERE date{op}?", (ceiling,), owner=owner)
        latest_pit = rows[0]["d"] if (rows and rows[0].get("d")) else None
        if latest_pit is None and strict_lt:
            r2 = _store._fetch(conn, "SELECT MAX(date) AS d FROM daily_total WHERE date<=?", (ceiling,), owner=owner)
            latest_pit = r2[0]["d"] if (r2 and r2[0].get("d")) else None
    else:
        latest_pit = _store._resolve_date(conn, None, owner=owner)
    if not latest_pit:
        return None, False
    if req_dash is None or req_dash >= latest_pit:
        return latest_pit, True
    r_req = _store._fetch(conn, "SELECT MAX(date) AS d FROM daily_total WHERE date<=?", (req_dash,), owner=owner)
    ds = r_req[0]["d"] if (r_req and r_req[0].get("d")) else None
    return ds, bool(ds and ds == latest_pit)


def _peer_percentiles(val_map: Dict[str, float]) -> Dict[str, float]:
    items = sorted(((k, float(v)) for k, v in val_map.items() if v is not None and math.isfinite(float(v))), key=lambda x: x[1])
    if not (n := len(items)):
        return {}
    if n == 1:
        return {items[0][0]: 50.0}
    out, i, denom = {}, 0, float(n - 1)
    while i < n:
        j, vi = i, items[i][1]
        while j + 1 < n and items[j + 1][1] == vi:
            j += 1
        pct = round((0.5 * (i + j)) / denom * 100.0, 1)
        for idx in range(i, j + 1):
            out[items[idx][0]] = pct
        i = j + 1
    return out


def _load_board_matrices(conn: Any, dates: Sequence[str], levels: Sequence[str], owner: Any = None):
    meta_by_lv: Dict[str, Dict[str, Dict[str, Any]]] = {k: {} for k in levels}
    ph = ",".join("?" for _ in levels)
    for m in _store._fetch(conn, f"SELECT level, code, name, l1, exclude, is_unmap, ord FROM sector_meta WHERE level IN ({ph}) ORDER BY ord", levels, owner=owner):
        if not m.get("exclude") and not m.get("is_unmap") and m["level"] in meta_by_lv:
            meta_by_lv[m["level"]][m["code"]] = m
    share_by_lv = {k: {d: {} for d in dates} for k in levels}
    amv_by_lv = {k: {d: {} for d in dates} for k in levels}
    for r in _store._fetch(conn, "SELECT date, level, code, amv, share FROM sector_daily WHERE date>=? AND date<=?", (dates[0], dates[-1]), owner=owner):
        lv_r, c_r, d_r = r["level"], r["code"], r["date"]
        if lv_r in meta_by_lv and c_r in meta_by_lv[lv_r] and d_r in share_by_lv[lv_r]:
            if r["share"] is not None:
                share_by_lv[lv_r][d_r][c_r] = float(r["share"])
            if r["amv"] is not None:
                amv_by_lv[lv_r][d_r][c_r] = float(r["amv"])
    return meta_by_lv, share_by_lv, amv_by_lv


def _compute_amv_pct_series(dates: Sequence[str], valid_codes: Iterable[str], share_by_day: Dict[str, Dict[str, float]], start_idx: int) -> Dict[int, Dict[str, float]]:
    codes, out = list(valid_codes), {}
    for ti in range(max(1, start_idx), len(dates)):
        sh_cur = share_by_day.get(dates[ti]) or {}
        avail = [(w, wt) for w, wt in SCORE_WINS if ti - w >= 0]
        if not avail or not sh_cur:
            out[ti] = {}
            continue
        acc: Dict[str, float] = {}
        w_sum: Dict[str, float] = {}
        for w, wt in avail:
            sh_base = share_by_day.get(dates[ti - w]) or {}
            deltas = {c: sh_cur[c] - sh_base[c] for c in codes if c in sh_cur and c in sh_base}
            for c, p_val in _peer_percentiles(deltas).items():
                acc[c] = acc.get(c, 0.0) + p_val * wt
                w_sum[c] = w_sum.get(c, 0.0) + wt
        out[ti] = _peer_percentiles({c: acc[c] / w_sum[c] for c in acc if w_sum.get(c, 0.0) > 0})
    return out


def _compute_flow_pct_series(dates: Sequence[str], valid_codes: Iterable[str], flow_by_day: Dict[str, Dict[str, float]], start_idx: int) -> Dict[int, Dict[str, float]]:
    codes, out = list(valid_codes), {}
    for ti in range(max(0, start_idx), len(dates)):
        fm_1d, fm_3d, fl_cur, lo3 = {}, {}, (flow_by_day.get(dates[ti]) or {}), max(0, ti - 2)
        for c in codes:
            if (v1 := fl_cur.get(c)) is not None and math.isfinite(v1):
                fm_1d[c] = float(v1)
            if vals3 := [float(v) for k in range(lo3, ti + 1) if (v := (flow_by_day.get(dates[k]) or {}).get(c)) is not None and math.isfinite(v)]:
                fm_3d[c] = sum(vals3)
        p1, p3 = _peer_percentiles(fm_1d), _peer_percentiles(fm_3d)
        blended = {c: (0.6 * p1[c] + 0.4 * p3[c]) if (c in p1 and c in p3) else p1.get(c, p3.get(c, 0.0)) for c in (set(p1) | set(p3))}
        out[ti] = _peer_percentiles(blended)
    return out


def _classify_state(prev_pct: Optional[float], cur_pct: Optional[float], amv_pct: Optional[float], real_pct: Optional[float], *, pos_driver: Optional[float] = None) -> Tuple[str, Dict[str, bool]]:
    if cur_pct is None or prev_pct is None:
        return "uncomparable", {"is_new_main": False, "is_keep_strong": False, "is_latent": False, "is_exit_main": False}
    drv = amv_pct if pos_driver is None else pos_driver
    is_new = prev_pct < 75.0 and cur_pct >= 75.0 and (drv is not None and drv > 0)
    is_keep = prev_pct >= 75.0 and cur_pct >= 75.0
    is_latent = cur_pct >= 75.0 and (real_pct is not None and -1.5 <= real_pct <= 2.5)
    is_exit = prev_pct >= 75.0 and cur_pct < 50.0
    tag = (
        "exit_main" if is_exit
        else "latent" if (is_latent and (not is_new or (amv_pct is not None and real_pct is not None and (amv_pct - real_pct) >= 1.5)))
        else "new_main" if is_new
        else "keep_strong" if is_keep
        else "normal"
    )
    return tag, {"is_new_main": is_new, "is_keep_strong": is_keep, "is_latent": is_latent, "is_exit_main": is_exit}


def _summarize_rows(rows: Sequence[Dict[str, Any]], mode: str = "amv") -> Tuple[Dict[str, int], Dict[str, Any], List[List[int]]]:
    is_fl = mode == "flow"
    ck, pk, dk, tk, pbk, cbk = (
        ("flow_cur_pct", "flow_prev_pct", "flow_delta_pct", "flow_state_tag", "flow_prev_bucket", "flow_cur_bucket")
        if is_fl else ("cur_pct", "prev_pct", "delta_pct", "state_tag", "prev_bucket", "cur_bucket")
    )
    counts = {"all": len(rows), "new_main": 0, "keep_strong": 0, "latent": 0, "exit_main": 0, "normal": 0, "uncomparable": 0}
    mat = [[0, 0, 0, 0] for _ in range(4)]
    new_l, keep_l, weak_l = [], [], []
    for r in rows:
        tg = str(r.get(tk) or "uncomparable")
        counts[tg] = counts.get(tg, 0) + 1
        if (pb := r.get(pbk)) is not None and (cb := r.get(cbk)) is not None:
            mat[int(pb)][int(cb)] += 1
        pv, cv = r.get(pk), r.get(ck)
        if pv is None or cv is None:
            continue
        drv = r.get("flow_main") if is_fl else r.get("amv_pct")
        if pv < 75.0 and cv >= 75.0 and (drv is None or drv > 0):
            new_l.append(r)
        elif pv >= 75.0 and cv >= 75.0:
            keep_l.append(r)
        elif pv >= 75.0 and cv < 50.0:
            weak_l.append(r)
    new_l.sort(key=lambda x: (-(x.get(dk) or 0.0), -(x.get(ck) or 0.0), x["code"]))
    keep_l.sort(key=lambda x: (-(x.get(ck) or 0.0), -(x.get(dk) or 0.0), x["code"]))
    weak_l.sort(key=lambda x: ((x.get(dk) or 0.0), (x.get(ck) or 0.0), x["code"]))
    pick3 = lambda arr: [{"code": x["code"], "name": x["name"], "level": x["level"], "prev_pct": x.get(pk), "cur_pct": x.get(ck), "delta_pct": x.get(dk)} for x in arr[:3]]  # noqa: E731
    return counts, {
        "new_strong": {"count": len(new_l), "top3": pick3(new_l)},
        "keep_strong": {"count": len(keep_l), "top3": pick3(keep_l)},
        "turn_weak": {"count": len(weak_l), "top3": pick3(weak_l)},
    }, mat


def _summarize_v3(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    c = {"TRUE_HOT": 0, "HIGH_COOLING": 0, "TRUE_COLD": 0, "NORMAL": 0, "golden_zone": 0, "single_leader_trap": 0}
    for r in rows:
        st = str(r.get("crowd_state") or "NORMAL")
        c[st] = c.get(st, 0) + 1
        if r.get("is_golden_zone"):
            c["golden_zone"] += 1
        if r.get("single_leader_trap"):
            c["single_leader_trap"] += 1
    return c


def _pack_panel(base_doc: Dict[str, Any], lv: str) -> Dict[str, Any]:
    rows = [dict(r) for r in base_doc["rows"] if lv == "ALL" or r["level"] == lv]
    ac, ab, am = _summarize_rows(rows, "amv")
    fc, fb, fm = _summarize_rows(rows, "flow")
    return {
        "ok": True, "date": base_doc["date"], "prev_dates": list(base_doc["prev_dates"]),
        "trail_dates": list(base_doc["trail_dates"]), "level": lv, "win": base_doc["win"], "n": len(rows),
        "flow_metric_source": base_doc.get("flow_metric_source") or "L2",
        "state_counts": ac, "flow_state_counts": fc, "crowding_counts": _summarize_v3(rows),
        "switch_banner": ab, "flow_switch_banner": fb,
        "matrix_4x4": {"buckets": list(BUCKETS_4), "amv": am, "flow": fm}, "rows": rows,
    }


def _overlay_live_migration(ctx: Any, panel: Dict[str, Any], ds: str, owner: Any = None) -> Dict[str, Any]:
    if not (rows := panel.get("rows") or []):
        return panel
    board_pct, phase, live_meta = _live_pct.get_board_live_pct(ctx, ds, extra_codes=[r["code"] for r in rows], owner=owner)
    board_amv = (live_meta.get("board_amv_pct") or {}) if isinstance(live_meta, dict) else {}
    if not live_meta or (not board_pct and not board_amv):
        return panel
    applied = False
    for r in rows:
        bc, chg = r["code"], False
        if bc in board_amv and board_amv[bc] is not None:
            r["amv_pct"], chg, applied = round(float(board_amv[bc]), 2), True, True
        if bc in board_pct and board_pct[bc] is not None:
            r["real_pct"], chg, applied = round(float(board_pct[bc]), 2), True, True
        if chg:
            ap, rp = r.get("amv_pct"), r.get("real_pct")
            r["diverge"] = round(ap - rp, 2) if (ap is not None and rp is not None) else None
            st_tag, flags = _classify_state(r.get("prev_pct"), r.get("cur_pct"), ap, rp)
            r["state_tag"] = st_tag
            r.update(flags)
            r["flow_state_tag"] = _classify_state(r.get("flow_prev_pct"), r.get("flow_cur_pct"), ap, rp, pos_driver=r.get("flow_main"))[0]
    if not applied:
        return panel
    ac, ab, am = _summarize_rows(rows, "amv")
    fc, fb, fm = _summarize_rows(rows, "flow")
    panel.update(
        state_counts=ac, flow_state_counts=fc, switch_banner=ab, flow_switch_banner=fb,
        matrix_4x4={"buckets": list(BUCKETS_4), "amv": am, "flow": fm},
        real_pct_live=True, real_pct_date=live_meta.get("date"), real_pct_asof=live_meta.get("asof"), live_phase=phase,
    )
    return panel


def build_migration_panel(ctx: Any, date: Optional[str] = None, level: str = "ALL", win: int = 3, owner: Any = None) -> Dict[str, Any]:
    lv = str(level or "ALL").strip().upper()
    if lv not in MIG_LEVELS:
        raise HTTPException(status_code=400, detail=f"level 必须是 {'/'.join(MIG_LEVELS)} 之一")
    win_n, lock = _store._clamp(win, 3, 2, 20), _store._cache_lock(owner)
    prev_k = win_n - 1
    with _store._db_conn(ctx, _store.AMV_DB, owner=owner) as conn:
        ds, is_latest = _resolve_pit_date_latest(ctx, conn, date, owner=owner)
        if not ds:
            return {"ok": False, "error": "no data", "rows": []}
        ck = _store._cache_key(ctx, ("mig_all_v3", ds, win_n, _store._db_stamp(conn, owner=owner)))
        base_doc = _store._cache_get(_MIG_CACHE, ck, lock)
        if base_doc is None:
            dates = list(reversed(_store._window_dates(conn, ds, max(5, prev_k + 1) + 20, owner=owner)))
            if not dates or dates[-1] != ds:
                return {"ok": False, "error": "no data", "date": ds, "rows": []}
            meta_by_lv, share_by_lv, amv_by_lv = _load_board_matrices(conn, dates, BOARD_LEVELS, owner=owner)
            bf_lo = max(0, len(dates) - max(5, prev_k + 1) - 3)
            l2_by_day: Dict[str, Dict[str, float]] = {d: {} for d in dates[bf_lo:]}
            calc_by_day: Dict[str, Dict[str, float]] = {d: {} for d in dates[bf_lo:]}
            pct_ds: Dict[str, float] = {}
            bf_cols = _crowding._table_cols(conn, "board_flow")
            fc_sel = "flow_calc" if "flow_calc" in bf_cols else "NULL AS flow_calc"
            for r in _store._fetch(conn, f"SELECT date, board_code, pct, flow_main, {fc_sel} FROM board_flow WHERE date>=? AND date<=?", (dates[bf_lo], ds), owner=owner):
                d_r, bc = r["date"], r["board_code"]
                if d_r in l2_by_day:
                    if r["flow_main"] is not None: l2_by_day[d_r][bc] = float(r["flow_main"])
                    if r["flow_calc"] is not None: calc_by_day[d_r][bc] = float(r["flow_calc"]) / 10000.0
                if d_r == ds and r["pct"] is not None:
                    pct_ds[bc] = round(float(r["pct"]), 2)
            flow_by_day = {d_r: (l2_m if len(l2_m) >= 20 else calc_by_day[d_r]) for d_r, l2_m in l2_by_day.items()}
            flow_src_ds = "L2" if len(l2_by_day.get(ds) or ()) >= 20 else ("OHLCV代理" if (calc_by_day.get(ds) or {}) else "")
            t_last = len(dates) - 1
            eval_start = max(0, t_last - max(4, prev_k))
            prev_idx, trail_idx = list(range(max(0, t_last - prev_k), t_last)), [t_last - k for k in range(4, -1, -1)]
            d_prev1 = dates[t_last - 1] if t_last >= 1 else None
            all_rows: List[Dict[str, Any]] = []
            peer_map: Dict[str, Optional[float]] = {}
            for lv_cur in BOARD_LEVELS:
                if not (m_map := meta_by_lv[lv_cur]):
                    continue
                vcodes = list(m_map.keys())
                amv_ser = _compute_amv_pct_series(dates, vcodes, share_by_lv[lv_cur], max(1, eval_start))
                fl_ser = _compute_flow_pct_series(dates, vcodes, flow_by_day, eval_start)
                amv_c, amv_p = amv_by_lv[lv_cur].get(ds) or {}, ((amv_by_lv[lv_cur].get(d_prev1) or {}) if d_prev1 else {})
                sh_c = share_by_lv[lv_cur].get(ds) or {}
                for c_code, mi in m_map.items():
                    if c_code not in amv_c and c_code not in sh_c:
                        continue
                    cur_p = (amv_ser.get(t_last) or {}).get(c_code)
                    peer_map[c_code] = cur_p
                    p_vals = [v for idx in prev_idx if (v := (amv_ser.get(idx) or {}).get(c_code)) is not None]
                    prev_p = round(sum(p_vals) / len(p_vals), 1) if p_vals else None
                    delta_p = round(cur_p - prev_p, 1) if (cur_p is not None and prev_p is not None) else None
                    f_cur = (fl_ser.get(t_last) or {}).get(c_code)
                    fp_vals = [v for idx in prev_idx if (v := (fl_ser.get(idx) or {}).get(c_code)) is not None]
                    f_prev = round(sum(fp_vals) / len(fp_vals), 1) if fp_vals else None
                    f_delta = round(f_cur - f_prev, 1) if (f_cur is not None and f_prev is not None) else None
                    a1, a0 = amv_c.get(c_code), amv_p.get(c_code)
                    ap, rp, fm_1d = _store._pct(a1, a0), pct_ds.get(c_code), (flow_by_day.get(ds) or {}).get(c_code)
                    fm3 = [v for idx in range(max(0, t_last - 2), t_last + 1) if (v := (flow_by_day.get(dates[idx]) or {}).get(c_code)) is not None]
                    fm_3d = round(sum(fm3), 1) if fm3 else None
                    st_tag, flags = _classify_state(prev_p, cur_p, ap, rp)
                    fl_tag, _ = _classify_state(f_prev, f_cur, ap, rp, pos_driver=fm_1d)
                    sh_v = sh_c.get(c_code)
                    all_rows.append({
                        "code": c_code, "name": mi["name"], "level": lv_cur, "l1": mi.get("l1"),
                        "amv": _store._amv_int(a1), "amv_yi": round(a1 / 1e8, 2) if a1 is not None else None,
                        "weight": _store._weight_int(sh_v), "share_pct": round(sh_v * 100.0, 3) if sh_v is not None else None,
                        "amv_pct": ap, "real_pct": rp, "diverge": round(ap - rp, 2) if (ap is not None and rp is not None) else None,
                        "flow_main": round(fm_1d, 1) if fm_1d is not None else None,
                        "flow_main_yi": round(fm_1d / 10000.0, 2) if fm_1d is not None else None,
                        "flow_main_3d": fm_3d, "flow_main_3d_yi": round(fm_3d / 10000.0, 2) if fm_3d is not None else None,
                        "cur_pct": cur_p, "prev_pct": prev_p, "delta_pct": delta_p,
                        "trail_5d": [(amv_ser.get(idx) or {}).get(c_code) if idx >= 1 else None for idx in trail_idx],
                        "prev_bucket": _bucket4(prev_p), "cur_bucket": _bucket4(cur_p),
                        "flow_cur_pct": f_cur, "flow_prev_pct": f_prev, "flow_delta_pct": f_delta,
                        "flow_trail_5d": [(fl_ser.get(idx) or {}).get(c_code) if idx >= 0 else None for idx in trail_idx],
                        "flow_prev_bucket": _bucket4(f_prev), "flow_cur_bucket": _bucket4(f_cur),
                        "state_tag": st_tag, "flow_state_tag": fl_tag, **flags,
                    })
            v3_map = _crowding.build_board_v3_map(ctx, conn, ds, peer_map.keys(), amv_peer_map=peer_map, owner=owner)
            for row in all_rows:
                if v3 := v3_map.get(row["code"]):
                    row.update(v3)
            base_doc = {"date": ds, "prev_dates": [dates[idx] for idx in prev_idx], "trail_dates": [dates[idx] if idx >= 0 else None for idx in trail_idx], "win": win_n, "flow_metric_source": flow_src_ds, "rows": all_rows}
            _store._cache_put(_MIG_CACHE, ck, base_doc, lock, _CACHE_MAX)
    panel = _pack_panel(copy.deepcopy(base_doc), lv)
    return _overlay_live_migration(ctx, panel, ds, owner=owner) if (is_latest and win_n <= 3) else panel


def _market_non_bear_map(ctx: Any, conn: Any, ds: str, owner: Any = None) -> Dict[str, bool]:
    rows = list(reversed(_store._fetch(conn, "SELECT date, total FROM daily_total WHERE date<=? ORDER BY date DESC LIMIT 520", (ds,), owner=owner)))
    if not rows:
        return {}
    dts, vals, states = [r["date"] for r in rows], [float(r["total"]) for r in rows], None
    with contextlib.suppress(Exception):
        states = ctx.lib(_store.REGIME_LIB).compute_regime(dts, vals).get("state")
    if states and len(states) == len(dts):
        return {d: (st != "空") for d, st in zip(dts, states)}
    return {d: (v >= m) for d, v, m in zip(dts, vals, _store._rolling_ma(vals, _store.MA_N))}


def _build_golden_compare(
    conn: Any, ds: str, dates: Sequence[str], sig_start: int, t_last: int,
    meta_by_lv: Dict[str, List[str]], pct_ser: Dict[str, Dict[int, Dict[str, float]]],
    fwd_ret: Dict[int, Dict[int, Dict[Tuple[str, str], float]]], bench_by_lv: Dict[int, Dict[int, Dict[str, float]]],
    owner: Any = None,
) -> Dict[str, Any]:
    """严格 PIT 闭合计算近 60 日「主升黄金区」对比「原始 0AMV>=75 基准」的 5d/10d 超额、胜率与大跌率（<=-5%）。"""
    all_codes = sorted({c for ks in meta_by_lv.values() for c in ks})
    n_win = t_last - sig_start + 1
    mats = _crowding.compute_v3_matrices(conn, ds, all_codes, trail_eval_days=n_win, owner=owner)
    m_dates = mats["dates"]
    m_d2i = {d: i for i, d in enumerate(m_dates)}
    c2j = mats.get("c_to_j") or {}
    eval_m, fl_m = mats.get("eval") or {}, mats.get("flow") or {}

    base_hits: List[Tuple[int, str, str]] = []
    gold_hits: List[Tuple[int, str, str]] = []
    l2_cnt, proxy_cnt = 0, 0

    for ti in range(sig_start, t_last + 1):
        mi = m_d2i.get(dates[ti])
        ev_row = eval_m.get(mi) if mi is not None else None
        states = ev_row[5] if ev_row is not None else None
        f_cur_map = (fl_m.get(mi) or {}) if mi is not None else {}
        for lv_k, codes_k in meta_by_lv.items():
            cur_m = pct_ser[lv_k].get(ti) or {}
            for c_code in codes_k:
                cur_v = cur_m.get(c_code)
                if cur_v is None or cur_v < 75.0:
                    continue
                base_hits.append((ti, lv_k, c_code))
                sj = c2j.get(c_code)
                st = states[sj] if (states is not None and sj is not None) else "NORMAL"
                fc = f_cur_map.get(c_code) or {}
                gate = _crowding.evaluate_ex_top1_gate(
                    amv_peer_pct=cur_v, crowd_state=st,
                    flow_main_1d=fc.get("flow_main"), flow_main_ex_top1_1d=fc.get("flow_main_ex_top1"),
                    flow_main_inflow_ratio=fc.get("flow_main_inflow_ratio"),
                    flow_calc_1d=fc.get("flow_calc"), flow_calc_ex_top1_1d=fc.get("flow_calc_ex_top1"),
                    flow_calc_inflow_ratio=fc.get("flow_calc_inflow_ratio"),
                )
                if gate["flow_source"] == "L2": l2_cnt += 1
                elif gate["flow_source"] == "OHLCV代理": proxy_cnt += 1
                if gate["is_golden_zone"]:
                    gold_hits.append((ti, lv_k, c_code))

    def _agg(hits: List[Tuple[int, str, str]], title: str) -> Dict[str, Any]:
        out_g: Dict[str, Any] = {"name": title, "signal_n": len(hits)}
        for h in GOLDEN_HORIZONS:
            abs_r, ex_r = [], []
            for ti, lv_k, c_code in hits:
                if ti + h > t_last:
                    continue
                rv = (fwd_ret[h].get(ti) or {}).get((lv_k, c_code))
                bv = (bench_by_lv[h].get(ti) or {}).get(lv_k)
                if rv is not None and bv is not None:
                    abs_r.append(rv)
                    ex_r.append(rv - bv)
            n_h = len(ex_r)
            out_g[f"n_{h}d"] = n_h
            out_g[f"ex{h}_pp"] = round(sum(ex_r) / n_h, 2) if n_h else None
            out_g[f"win{h}_pct"] = round(sum(1 for x in ex_r if x > 0) / n_h * 100.0, 1) if n_h else None
            out_g[f"crash{h}_pct"] = round(sum(1 for r in abs_r if r <= -5.0) / n_h * 100.0, 1) if n_h else None
        return out_g

    tot_src = l2_cnt + proxy_cnt
    fl_src = "L2" if (l2_cnt > 0 and proxy_cnt == 0) else ("OHLCV代理" if (l2_cnt == 0 and proxy_cnt > 0) else ("L2+OHLCV混合" if tot_src > 0 else ""))
    return {
        "available": tot_src > 0, "flow_source": fl_src, "l2_coverage_pct": round(l2_cnt / tot_src * 100.0, 1) if tot_src > 0 else 0.0,
        "golden_zone": _agg(gold_hits, "主升黄金区 (0AMV≥75×未过热×去首位>0)"),
        "baseline_75": _agg(base_hits, "原始 0AMV≥75 基准"),
    }


def build_validity_60d(ctx: Any, date: Optional[str] = None, days: int = 60, level: str = "IND", owner: Any = None) -> Dict[str, Any]:
    lv = str(level or "IND").strip().upper()
    if lv not in VAL_LEVELS:
        raise HTTPException(status_code=400, detail=f"level 必须是 {'/'.join(VAL_LEVELS)} 之一")
    win_days, lock = _store._clamp(days, 60, 20, 120), _store._cache_lock(owner)
    target_lvs = ("L2", "L3") if lv == "IND" else (lv,)
    with _store._db_conn(ctx, _store.AMV_DB, owner=owner) as conn:
        ds, _ = _resolve_pit_date_latest(ctx, conn, date, owner=owner)
        if not ds:
            return {"ok": False, "error": "no data", "rules": [], "disclaimer": VALIDITY_DISCLAIMER}
        ck = _store._cache_key(ctx, ("val60_v3", ds, win_days, lv, _store._db_stamp(conn, owner=owner)))
        if (cached := _store._cache_get(_VAL_CACHE, ck, lock)) is not None:
            return copy.deepcopy(cached)
        dates = list(reversed(_store._window_dates(conn, ds, win_days + 25, owner=owner)))
        if len(dates) < 4 or dates[-1] != ds:
            return {"ok": True, "date": ds, "from_date": dates[0] if dates else None, "days": win_days, "actual_window_days": len(dates), "level": lv, "horizons": list(HORIZONS), "pit_closed_through": ds, "rules": [], "disclaimer": VALIDITY_DISCLAIMER}
        meta_dicts, share_by_lv, amv_by_lv = _load_board_matrices(conn, dates, target_lvs, owner=owner)
        meta_by_lv = {k: list(meta_dicts[k].keys()) for k in target_lvs}
        valid_codes = {c for ks in meta_by_lv.values() for c in ks}
        pct_by_day: Dict[str, Dict[str, float]] = {d: {} for d in dates}
        for r in _store._fetch(conn, "SELECT date, board_code, pct FROM board_flow WHERE date>=? AND date<=?", (dates[0], ds), owner=owner):
            d_r, bc = r["date"], r["board_code"]
            if d_r in pct_by_day and bc in valid_codes and r["pct"] is not None and math.isfinite(float(r["pct"])):
                pct_by_day[d_r][bc] = float(r["pct"])
        non_bear_map = _market_non_bear_map(ctx, conn, ds, owner=owner)

        t_last, sig_start = len(dates) - 1, max(2, len(dates) - win_days)
        pct_ser = {lv_k: _compute_amv_pct_series(dates, codes_k, share_by_lv[lv_k], max(1, sig_start - 2)) for lv_k, codes_k in meta_by_lv.items()}

        all_hz = tuple(dict.fromkeys((*HORIZONS, *GOLDEN_HORIZONS)))
        fwd_ret: Dict[int, Dict[int, Dict[Tuple[str, str], float]]] = {h: {} for h in all_hz}
        bench_ret: Dict[int, Dict[int, float]] = {h: {} for h in all_hz}
        bench_by_lv: Dict[int, Dict[int, Dict[str, float]]] = {h: {} for h in all_hz}
        for h in all_hz:
            for ti in range(sig_start, t_last + 1):
                if ti + h > t_last:
                    continue
                day_rets: Dict[Tuple[str, str], float] = {}
                lv_bm: Dict[str, float] = {}
                for lv_k, codes_k in meta_by_lv.items():
                    lv_vals = []
                    for c_code in codes_k:
                        prod, ok_all = 1.0, True
                        for step in range(1, h + 1):
                            if (p_step := pct_by_day[dates[ti + step]].get(c_code)) is None:
                                ok_all = False
                                break
                            prod *= 1.0 + p_step / 100.0
                        if ok_all:
                            rv = (prod - 1.0) * 100.0
                            day_rets[(lv_k, c_code)] = rv
                            lv_vals.append(rv)
                    if lv_vals:
                        lv_bm[lv_k] = sum(lv_vals) / len(lv_vals)
                if day_rets:
                    fwd_ret[h][ti] = day_rets
                    bench_ret[h][ti] = sum(day_rets.values()) / len(day_rets)
                    bench_by_lv[h][ti] = lv_bm

        golden_cmp = _build_golden_compare(conn, ds, dates, sig_start, t_last, meta_by_lv, pct_ser, fwd_ret, bench_by_lv, owner=owner)

    rule_defs = (
        ("keep_strong_top5", "0AMV 持续强势·前五", "prev >= 75 且 cur >= 75（每日取强度 Top 5 等权）", False),
        ("new_breakout_top5", "0AMV 新晋突围·前五", "prev < 75 且 cur >= 75（每日取强度 Top 5 等权）", False),
        ("latent_top5", "0AMV 量价潜伏·前五", "cur >= 75 且当日涨幅 <= 2.5%（活跃聚集未高潮 Top 5）", False),
        ("diffuse_2d_top5", "连续 2 日高分位扩散", "连续 2 日 cur >= 80 且活跃涨跌 > 指数涨跌（Top 5）", False),
        ("non_bear_strong_top5", "大盘非空态·强势前五", "全 A AMV 双轨非空过滤 + cur >= 75（Top 5）", False),
        ("collapse_exit_top5", "高位瓦解退潮组（反向避坑检验）", "prev >= 75 且 cur < 45（负超额验证退潮信号避坑有效性）", True),
    )
    picks_by_rule: Dict[str, Dict[int, List[Tuple[str, str]]]] = {rd[0]: {} for rd in rule_defs}
    for ti in range(sig_start, t_last + 1):
        d_cur, d_p1, non_bear = dates[ti], dates[ti - 1], bool(non_bear_map.get(dates[ti], True))
        cands: Dict[str, List[Tuple[float, str, str]]] = {rd[0]: [] for rd in rule_defs}
        for lv_k, codes_k in meta_by_lv.items():
            ser, amv_c, amv_p, bf_c = pct_ser[lv_k], (amv_by_lv[lv_k].get(d_cur) or {}), (amv_by_lv[lv_k].get(d_p1) or {}), (pct_by_day.get(d_cur) or {})
            cur_m, p1_m, p2_m = (ser.get(ti) or {}), (ser.get(ti - 1) or {}), (ser.get(ti - 2) or {})
            for c_code in codes_k:
                cur_v, p1_v, p2_v = cur_m.get(c_code), p1_m.get(c_code), p2_m.get(c_code)
                if cur_v is None or p1_v is None:
                    continue
                prev_v = 0.5 * (p1_v + p2_v) if p2_v is not None else p1_v
                rp, a1, a0 = bf_c.get(c_code), amv_c.get(c_code), amv_p.get(c_code)
                ap = ((a1 / a0 - 1.0) * 100.0) if (a1 and a0 and a0 > 0) else None
                if prev_v >= 75.0 and cur_v >= 75.0: cands["keep_strong_top5"].append((cur_v, lv_k, c_code))
                if prev_v < 75.0 and cur_v >= 75.0: cands["new_breakout_top5"].append((cur_v, lv_k, c_code))
                if cur_v >= 75.0 and rp is not None and rp <= 2.5: cands["latent_top5"].append((cur_v, lv_k, c_code))
                if cur_v >= 80.0 and p1_v >= 80.0 and ap is not None and rp is not None and ap > rp: cands["diffuse_2d_top5"].append((cur_v, lv_k, c_code))
                if non_bear and cur_v >= 75.0: cands["non_bear_strong_top5"].append((cur_v, lv_k, c_code))
                if prev_v >= 75.0 and cur_v < 45.0: cands["collapse_exit_top5"].append((prev_v - cur_v, lv_k, c_code))
        for r_id, items in cands.items():
            if items:
                items.sort(key=lambda x: (-x[0], x[1], x[2]))
                picks_by_rule[r_id][ti] = [(lv_k, c_code) for _, lv_k, c_code in items[:5]]

    rules_out: List[Dict[str, Any]] = []
    for r_id, r_name, r_desc, is_inv in rule_defs:
        day_picks, hz_map = picks_by_rule[r_id], {}
        for h in HORIZONS:
            ports, benchs, excesses, unclosed, last_closed = [], [], [], 0, None
            for ti in sorted(day_picks):
                if ti + h > t_last:
                    unclosed += 1
                    continue
                d_map, b_val = fwd_ret[h].get(ti), bench_ret[h].get(ti)
                if not d_map or b_val is None or not (p_vals := [d_map[k] for k in day_picks[ti] if k in d_map]):
                    continue
                p_mean = sum(p_vals) / len(p_vals)
                ports.append(p_mean); benchs.append(b_val); excesses.append(p_mean - b_val); last_closed = dates[ti]
            n_eval = len(excesses)
            pos_cnt = sum(1 for ex in excesses if ex > 0)
            win_cnt = sum(1 for ex in excesses if (ex < 0 if is_inv else ex > 0))
            hz_map[str(h)] = {
                "horizon": h, "signal_days": len(day_picks), "eval_days": n_eval, "unclosed_excluded_days": unclosed,
                "port_mean_pct": round(sum(ports) / n_eval, 2) if n_eval else None,
                "bench_mean_pct": round(sum(benchs) / n_eval, 2) if n_eval else None,
                "excess_pp": round(sum(excesses) / n_eval, 2) if n_eval else None,
                "pos_excess_rate": round(pos_cnt / n_eval * 100.0, 1) if n_eval else None,
                "effective_hit_rate": round(win_cnt / n_eval * 100.0, 1) if n_eval else None,
                "last_closed_signal_date": last_closed,
            }
        rules_out.append({"id": r_id, "name": r_name, "desc": r_desc, "is_inverse": is_inv, "horizons": hz_map})

    res = {
        "ok": True, "date": ds, "from_date": dates[sig_start], "days": win_days,
        "actual_window_days": t_last - sig_start + 1, "level": lv, "horizons": list(HORIZONS),
        "pit_closed_through": ds, "rules": rules_out, "golden_zone_compare": golden_cmp, "disclaimer": VALIDITY_DISCLAIMER,
    }
    _store._cache_put(_VAL_CACHE, ck, res, lock, _CACHE_MAX)
    return copy.deepcopy(res)

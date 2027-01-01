# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.7 — PIT 4-Ecology Stock Style Slicing & Contrast Ledger (<= 600 lines).

Splits the PIT >=40亿 tradable universe into 4 mutually exclusive A-share trader style pools
(`红利低波 / 绩优白马 / 机构成长 / 游资弹性`, plus `全池` baseline) with strict dual-track
`ann_date + 1d` causality, within-size-bucket neutralization, and 1x MTM MaxDD contrast billing.
"""
from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")

STYLE_SCHEMA_VER = "style_v17_4"
_STYLE_CACHE = TTLCache(max_size=6)

STYLE_POOL_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("all", "全池", "全市场可交易池（PIT总市值≥40亿非ST）"),
    ("dividend", "🛡️ 红利低波", "真分红高股息+低波动，险资社保收息防守池"),
    ("whitehorse", "🏛️ 绩优白马", "机构重仓+高ROE厚现金流，成熟核心底仓池"),
    ("growth", "🚀 机构成长", "机构抱团+营收净利高增长，景气趋势主升池"),
    ("hotmoney", "⚡ 游资弹性", "机构持仓轻+换手活跃，游资散户合力进攻池"),
)
STYLE_POOL_IDS: Tuple[str, ...] = tuple(s[0] for s in STYLE_POOL_SPECS)
STYLE_POOL_LABELS: Dict[str, str] = {s[0]: s[1] for s in STYLE_POOL_SPECS}

STYLE_NORM_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("size_neutral", "同盘子比", "按同市值分位桶内比机构重仓度，大中小盘公平入池"),
    ("raw_share", "原始重仓", "直接按全市场机构持仓分位切分，偏向传统大市值抱团票"),
)
STYLE_NORM_IDS: Tuple[str, ...] = tuple(s[0] for s in STYLE_NORM_SPECS)

STYLE_UNLOCK_GUIDE: Dict[str, str] = {
    "artifact": "data/track_pool.db :: inst_holding_pit",
    "summary": "尚未同步 PIT 买方机构持仓与季报分红底座，当前仅开放「全池」默认模式。",
    "steps": "运行 `envs\\qmt312\\Scripts\\python.exe tools/data_sources/build_inst_holdings.py` 后点击顶栏「同步数据」即可解锁四大股性池。",
}


def _pct_rank_1d(vals: np.ndarray) -> np.ndarray:
    n = len(vals)
    if n <= 1:
        return np.full(n, 50.0, dtype=np.float64)
    return (_math._avg_ranks_1d(vals) - 1.0) / float(n - 1) * 100.0


def _size_bucket_pct_1d(vals: np.ndarray, log_mc: np.ndarray) -> np.ndarray:
    n = len(vals)
    if n < 12:
        return _pct_rank_1d(vals)
    k_bins = 5 if n >= 75 else (3 if n >= 30 else 2)
    order = np.argsort(log_mc, kind="mergesort")
    out = np.empty(n, dtype=np.float64)
    for grp in np.array_split(order, k_bins):
        if len(grp):
            vg, xg = vals[grp], log_mc[grp] - float(np.mean(log_mc[grp]))
            vx = float(np.dot(xg, xg))
            adj = (vg - (float(np.dot(xg, vg - float(np.mean(vg)))) / vx) * xg) if vx > 1e-12 else vg
            out[grp] = _pct_rank_1d(adj)
    return out


def _build_next_sellable(can_sell_open: np.ndarray) -> np.ndarray:
    t_len, n_len = can_sell_open.shape
    nxt = np.empty((t_len, n_len), dtype=np.int32)
    cur = np.full(n_len, t_len - 1, dtype=np.int32)
    for u in range(t_len - 1, -1, -1):
        cur = np.where(can_sell_open[u], u, cur)
        nxt[u] = cur
    return nxt


def _align_dual_track_pit(
    conn: Any, codes: List[str], dates_d8: List[str], cutoff_d8: str, raw_close: np.ndarray, log_mktcap: np.ndarray,
) -> Tuple[bool, Dict[str, np.ndarray]]:
    t_len, n_len = len(dates_d8), len(codes)
    fin_keys = ("roe_ttm", "rev_yoy", "net_yoy", "ocf_ttm", "np_ttm", "payout_ratio", "long_ff_pct", "buyside_ff_pct", "inst_q_rank", "div_yield_ttm")
    mats = {k: np.full((t_len, n_len), np.nan, dtype=np.float64) for k in fin_keys}
    tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
    if "inst_holding_pit" not in tables or not codes or not dates_d8:
        return False, mats

    c_to_j = {c: j for j, c in enumerate(codes)}
    fin_evs: Dict[int, List[Tuple[str, str, float, float, float, float, float, float, float]]] = {}
    inst_evs: Dict[int, List[Tuple[str, str, float, float]]] = {}
    div_evs: Dict[int, List[Tuple[int, float, float]]] = {}

    for b0 in range(0, n_len, 750):
        sub = codes[b0 : b0 + 750]
        ph = ",".join("?" for _ in sub)
        sql = (
            f"SELECT ts_code, report_date, stock_ann_date, eff_ann_date, buyside_ff_pct, long_ff_pct, inst_q_rank, "
            f"roe_ttm, rev_yoy, net_yoy, ocf_ttm, np_ttm, payout_ratio FROM inst_holding_pit "
            f"WHERE ts_code IN ({ph}) AND stock_ann_date <= ?"
        )
        for r in conn.execute(sql, [*sub, cutoff_d8]):
            j = c_to_j.get(str(r[0] or "").upper())
            rep8, s_ann, e_ann = norm_d8(r[1]), norm_d8(r[2]), norm_d8(r[3])
            if j is None or len(rep8) != 8 or len(s_ann) != 8:
                continue
            fin_evs.setdefault(j, []).append((
                s_ann, rep8, float(r[7] or 0.0), float(r[8] or 0.0), float(r[9] or 0.0),
                float(r[10] or 0.0), float(r[11] or 0.0), float(r[12] or 0.0), float(r[5] or 0.0),
            ))
            eff8 = e_ann if len(e_ann) == 8 else s_ann
            if eff8 <= cutoff_d8:
                inst_evs.setdefault(j, []).append((eff8, rep8, float(r[4] or 0.0), float(r[6] or 0.0)))

        if "corp_action" in tables:
            with contextlib.suppress(Exception):
                ca_sql = f"SELECT ts_code, event_date, m, c FROM corp_action WHERE ts_code IN ({ph}) AND event_date <= ? AND (c > 0 OR m > 0)"
                for r in conn.execute(ca_sql, [*sub, int(cutoff_d8)]):
                    j = c_to_j.get(str(r[0] or "").upper())
                    ev_d8 = norm_d8(r[1])
                    if j is not None and len(ev_d8) == 8:
                        div_evs.setdefault(j, []).append((int(ev_d8), max(0.0, float(r[2] or 0.0)), max(0.0, float(r[3] or 0.0))))

    min_req = min(10, max(3, n_len // 4))
    if len(inst_evs) < min_req:
        return False, mats

    # Track 1: Company-disclosed financials & top-10 long money (`trade_date > stock_ann_date`, monotonic `rep8`)
    for j, rows in fin_evs.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        ptr, cur_rep, cur_vals = 0, "", None
        for t, d8 in enumerate(dates_d8):
            while ptr < len(rows) and d8 > rows[ptr][0]:
                if rows[ptr][1] >= cur_rep:
                    cur_rep, cur_vals = rows[ptr][1], rows[ptr][2:]
                ptr += 1
            if cur_vals is not None:
                mats["roe_ttm"][t, j], mats["rev_yoy"][t, j], mats["net_yoy"][t, j] = cur_vals[0], cur_vals[1], cur_vals[2]
                mats["ocf_ttm"][t, j], mats["np_ttm"][t, j], mats["payout_ratio"][t, j], mats["long_ff_pct"][t, j] = cur_vals[3], cur_vals[4], cur_vals[5], cur_vals[6]

    # Track 2: Public-fund-inclusive buy-side total (`trade_date > eff_ann_date`, monotonic `rep8`)
    for j, rows in inst_evs.items():
        rows.sort(key=lambda x: (x[0], x[1]))
        ptr, cur_rep, cur_bs, cur_qr = 0, "", np.nan, np.nan
        for t, d8 in enumerate(dates_d8):
            while ptr < len(rows) and d8 > rows[ptr][0]:
                if rows[ptr][1] >= cur_rep:
                    cur_rep, cur_bs, cur_qr = rows[ptr][1], rows[ptr][2], rows[ptr][3]
                ptr += 1
            mats["buyside_ff_pct"][t, j], mats["inst_q_rank"][t, j] = cur_bs, cur_qr

    # Trailing-365d cash dividend yield (vectorized per-stock searchsorted + split adjustment)
    d_ints = np.array([int(d) for d in dates_d8], dtype=np.int32)
    lo_ints = d_ints - 10000
    mats["div_yield_ttm"].fill(0.0)
    for j, evs in div_evs.items():
        evs.sort(key=lambda x: x[0])
        ev_d = np.array([e[0] for e in evs], dtype=np.int32)
        hi_arr = np.searchsorted(ev_d, d_ints, side="right")
        lo_arr = np.searchsorted(ev_d, lo_ints, side="right")
        active_t = np.flatnonzero((hi_arr > lo_arr) & np.isfinite(raw_close[:, j]) & (raw_close[:, j] > 0.5))
        for t in active_t:
            c_adj, split_acc = 0.0, 1.0
            for k in range(int(hi_arr[t]) - 1, int(lo_arr[t]) - 1, -1):
                _, m_v, c_v = evs[k]
                if c_v > 0.0:
                    c_adj += c_v / split_acc
                if m_v > 0.0:
                    split_acc *= (1.0 + m_v)
            if c_adj > 0.0:
                mats["div_yield_ttm"][t, j] = min(25.0, (c_adj / float(raw_close[t, j])) * 100.0)

    fb_mask = (mats["div_yield_ttm"] <= 0.0) & (mats["payout_ratio"] > 0.0) & (mats["np_ttm"] > 0.0) & np.isfinite(log_mktcap)
    if np.any(fb_mask):
        mc = np.exp(np.clip(log_mktcap[fb_mask], 15.0, 32.0))
        mats["div_yield_ttm"][fb_mask] = np.clip((mats["payout_ratio"][fb_mask] * 0.01 * mats["np_ttm"][fb_mask]) / mc * 100.0, 0.0, 25.0)
    return True, mats


def _probe_inst_db_sig(conn: Any, cutoff_d8: str) -> Tuple[int, str]:
    tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
    if "inst_holding_pit" not in tables:
        return 0, ""
    row = conn.execute("SELECT COUNT(*), COALESCE(MAX(eff_ann_date), '') FROM inst_holding_pit WHERE stock_ann_date <= ?", (cutoff_d8,)).fetchone()
    return (int(row[0] or 0), str(row[1] or "")) if row else (0, "")


def get_or_build_style_pools(ctx: Any, cube: Dict[str, Any], *, force_rebuild: bool = False) -> Dict[str, Any]:
    """Build or retrieve cached PIT daily boolean `[T, N]` masks for all 5 style pools & 2 norm modes."""
    eff_d8, in_rep = str(cube["cutoff_d8"]), bool(cube.get("is_replay"))
    univ = cube["universe_mask"]
    t_len, n_len = univ.shape
    if force_rebuild:
        _STYLE_CACHE.clear()

    conn_sig = ctx.db_read("track_pool.db")
    try:
        db_cnt, db_max_eff = _probe_inst_db_sig(conn_sig, eff_d8)
    finally:
        conn_sig.close()
    db_sig = f"{db_cnt}:{db_max_eff}"
    ckey = (str(ctx.data_dir), STYLE_SCHEMA_VER, cube.get("cache_scope"), eff_d8, t_len, n_len, db_sig)
    if not force_rebuild and (hit := _STYLE_CACHE.get(ckey, ttl=300.0)) is not None:
        return hit

    npz_fp = Path(ctx.data_dir) / "cache" / f"style_pools_{eff_d8}_{t_len}_{n_len}.npz"
    if not in_rep and not force_rebuild and db_cnt > 0 and npz_fp.is_file():
        with contextlib.suppress(Exception), np.load(npz_fp, allow_pickle=False) as z:
            if str(z["schema_ver"][0]) == STYLE_SCHEMA_VER and str(z["db_sig"][0]) == db_sig and list(z["codes"].tolist()) == list(cube["codes"]):
                loaded: Dict[str, Dict[str, np.ndarray]] = {}
                for nm in STYLE_NORM_IDS:
                    loaded[nm] = {"all": univ.copy()}
                    for pid in ("dividend", "whitehorse", "growth", "hotmoney"):
                        loaded[nm][pid] = np.unpackbits(z[f"{nm}_{pid}"], axis=1)[:, :n_len].astype(bool) & univ
                res = {"style_ready": True, "masks": loaded, "unlock_guide": None, "summary_by_norm": _summarize_pools(loaded, True)}
                _STYLE_CACHE.set(ckey, res)
                return res

    raw_close = cube.get("raw_close") if isinstance(cube.get("raw_close"), np.ndarray) else cube["open_prices"]
    log_mc = cube["log_mktcap"]
    conn = ctx.db_read("track_pool.db")
    try:
        ready, mats = _align_dual_track_pit(conn, list(cube["codes"]), list(cube["dates"]), eff_d8, raw_close, log_mc)
    finally:
        conn.close()

    empty = np.zeros((t_len, n_len), dtype=bool)
    masks_by_norm: Dict[str, Dict[str, np.ndarray]] = {
        nm: {"all": univ.copy(), "dividend": empty.copy(), "whitehorse": empty.copy(), "growth": empty.copy(), "hotmoney": empty.copy()}
        for nm in STYLE_NORM_IDS
    }
    if not ready:
        res = {"style_ready": False, "masks": masks_by_norm, "unlock_guide": dict(STYLE_UNLOCK_GUIDE), "summary_by_norm": _summarize_pools(masks_by_norm, False)}
        _STYLE_CACHE.set(ckey, res)
        return res

    fidx = cube.get("factor_idx") or {}
    lowvol_raw = cube["tensor"][:, :, fidx["vol_atr_norm_14"]].astype(np.float64) if "vol_atr_norm_14" in fidx else (
        cube["tensor"][:, :, fidx["vol_downside_20d"]].astype(np.float64) if "vol_downside_20d" in fidx else np.zeros((t_len, n_len))
    )
    turn_raw = cube["turn_20d"].astype(np.float64) if isinstance(cube.get("turn_20d"), np.ndarray) else (
        -cube["tensor"][:, :, fidx["pv_amihud_20d"]].astype(np.float64) if "pv_amihud_20d" in fidx else np.full((t_len, n_len), 0.025)
    )
    inst_score = np.where(
        np.isfinite(mats["inst_q_rank"]),
        mats["inst_q_rank"] + 0.15 * np.minimum(np.nan_to_num(mats["long_ff_pct"], nan=0.0), 30.0),
        np.nan,
    )

    for t in range(t_len):
        u = univ[t]
        if int(np.sum(u)) < 8:
            continue
        lv_pct, tr_pct, dv_pct = np.full(n_len, 50.0), np.full(n_len, 50.0), np.zeros(n_len)
        if np.any(vl := (u & np.isfinite(lowvol_raw[t]))):
            lv_pct[vl] = _pct_rank_1d(lowvol_raw[t, vl])
        if np.any(vt := (u & np.isfinite(turn_raw[t]))):
            tr_pct[vt] = _pct_rank_1d(turn_raw[t, vt])
        if np.any(vd := (u & np.isfinite(mats["div_yield_ttm"][t]))):
            dv_pct[vd] = _pct_rank_1d(mats["div_yield_ttm"][t, vd])

        vi = u & np.isfinite(inst_score[t])
        if int(np.sum(vi)) < 4:
            continue
        raw_ipct, neut_ipct = np.full(n_len, np.nan), np.full(n_len, np.nan)
        raw_ipct[vi] = _pct_rank_1d(inst_score[t, vi])
        vm = vi & np.isfinite(log_mc[t])
        neut_ipct[vm] = _size_bucket_pct_1d(inst_score[t, vm], log_mc[t, vm])

        roe, rev, net = mats["roe_ttm"][t], mats["rev_yoy"][t], mats["net_yoy"][t]
        ocf, npt, lgf, dy = mats["ocf_ttm"][t], mats["np_ttm"][t], np.nan_to_num(mats["long_ff_pct"][t], nan=0.0), mats["div_yield_ttm"][t]
        has_fin = np.isfinite(roe) & np.isfinite(rev) & np.isfinite(net)
        div_cand = (
            u & has_fin & ((dy >= 3.0) | ((dy >= 2.2) & (dv_pct >= 82.0)))
            & (roe >= 6.0) & ((ocf > 0.0) | (lgf >= 15.0)) & (lv_pct >= 45.0) & (rev < 25.0) & (net < 30.0)
        )
        for norm_id, ipct in (("size_neutral", neut_ipct), ("raw_share", raw_ipct)):
            hi_ok = np.isfinite(ipct)
            m_gro = u & hi_ok & (ipct >= 52.0) & (((rev >= 20.0) & (net >= 0.0)) | ((net >= 25.0) & (rev >= 8.0))) & (roe >= 5.0)
            rem1 = u & (~m_gro)
            # 超级高ROE核心资产（如茅台/美的：ROE>=15.5%且股息非超高收息煤矿银行）优先归入绩优白马
            wh_core = rem1 & hi_ok & (ipct >= 52.0) & (roe >= 15.5) & ((ocf > 0.0) | (npt >= 5e8)) & (net > -20.0) & (dy < 5.2) & (lgf < 25.0)
            m_div = rem1 & (~wh_core) & div_cand
            rem2 = rem1 & (~m_div)
            m_wh = wh_core | (rem2 & hi_ok & (ipct >= 50.0) & (roe >= 10.5) & ((ocf > 0.0) | (npt >= 5e8)) & (net > -25.0))
            rem3 = rem2 & (~m_wh)
            m_hot = rem3 & hi_ok & (ipct < 50.0) & ((tr_pct >= 42.0) | (np.nan_to_num(turn_raw[t], nan=0.0) >= 0.022))
            dst = masks_by_norm[norm_id]
            dst["dividend"][t], dst["growth"][t], dst["whitehorse"][t], dst["hotmoney"][t] = m_div, m_gro, m_wh, m_hot

    if not in_rep:
        with contextlib.suppress(Exception):
            npz_fp.parent.mkdir(parents=True, exist_ok=True)
            packed = {
                f"{nm}_{pid}": np.packbits(masks_by_norm[nm][pid].astype(np.uint8), axis=1)
                for nm in STYLE_NORM_IDS for pid in ("dividend", "whitehorse", "growth", "hotmoney")
            }
            np.savez_compressed(npz_fp, schema_ver=np.array([STYLE_SCHEMA_VER], dtype="U16"), db_sig=np.array([db_sig], dtype="U32"), codes=np.array(cube["codes"], dtype="U12"), **packed)

    res = {"style_ready": True, "masks": masks_by_norm, "unlock_guide": None, "summary_by_norm": _summarize_pools(masks_by_norm, True)}
    _STYLE_CACHE.set(ckey, res)
    return res


def _summarize_pools(masks_by_norm: Dict[str, Dict[str, np.ndarray]], ready: bool) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for norm_id, pmap in masks_by_norm.items():
        rows: List[Dict[str, Any]] = []
        for pid, label, desc in STYLE_POOL_SPECS:
            m = pmap[pid]
            cnt_asof = int(np.sum(m[-1])) if m.shape[0] else 0
            avg_cnt = int(round(float(np.mean(np.sum(m, axis=1))))) if m.shape[0] else 0
            rows.append({
                "pool_id": pid, "label": label, "desc": desc,
                "available": True if pid == "all" else bool(ready and avg_cnt >= 5),
                "active_on_asof": cnt_asof, "avg_daily_stocks": avg_cnt,
            })
        out[norm_id] = rows
    return out


def resolve_effective_universe(
    cube: Dict[str, Any], style_data: Dict[str, Any], *, mainline_only: bool = False, style_slice: str = "all", style_norm: str = "size_neutral",
) -> Tuple[np.ndarray, str, str]:
    pid = style_slice if style_slice in STYLE_POOL_IDS else "all"
    nid = style_norm if style_norm in STYLE_NORM_IDS else "size_neutral"
    if pid != "all" and not style_data.get("style_ready"):
        raise ValueError(f"当前本地尚未同步机构与分红股性库（{STYLE_UNLOCK_GUIDE['steps']}），请先切回「全池」或完成同步。")
    base = style_data["masks"][nid][pid]
    eff = (base & cube["mainline_mask"]) if mainline_only else base
    if pid != "all" and int(np.max(np.sum(eff, axis=1))) < 5:
        raise ValueError(f"【{STYLE_POOL_LABELS[pid]}】在当前筛选下每日有效股票不足 5 只，请关闭「仅主线板块」或切换其他股性池。")
    return eff, pid, nid


def evaluate_style_contrast(
    sig_or_mask: np.ndarray,
    cube: Dict[str, Any],
    style_data: Dict[str, Any],
    *,
    is_continuous_sig: bool,
    horizon_days: int,
    active_day_mask: Optional[np.ndarray] = None,
    mainline_only: bool = False,
    style_norm: str = "size_neutral",
) -> Dict[str, Any]:
    """Evaluate identical strategy across all 5 pools with unfiltered sub-pool benchmark & true 1x H-slot MTM MaxDD."""
    nid = style_norm if style_norm in STYLE_NORM_IDS else "size_neutral"
    op, cb, cs = cube["open_prices"], cube["can_buy_open"], cube["can_sell_open"]
    t_len, n_len = op.shape
    h = max(1, int(horizon_days))
    valid_end = max(0, t_len - h - 1)
    dmask = active_day_mask if active_day_mask is not None else np.ones(t_len, dtype=bool)
    nxt_s = _build_next_sellable(cs)

    oo = np.zeros((max(1, t_len - 1), n_len), dtype=np.float64)
    if t_len > 1:
        ok_o = (op[:-1] > 0) & (op[1:] > 0) & np.isfinite(op[:-1]) & np.isfinite(op[1:])
        oo[ok_o] = op[1:][ok_o] / op[:-1][ok_o] - 1.0

    half_fee, cost_rt = 0.0009, 0.0018
    n_bars = max(1, t_len - 1)
    rows: List[Dict[str, Any]] = []
    ready = bool(style_data.get("style_ready"))

    for pid, label, _ in STYLE_POOL_SPECS:
        pmask = style_data["masks"][nid][pid]
        eff_u = (pmask & cube["mainline_mask"]) if mainline_only else pmask
        cnt_asof = int(np.sum(eff_u[-1])) if t_len else 0
        if pid != "all" and not ready:
            rows.append({
                "pool_id": pid, "label": label, "available": False, "stock_count_asof": 0,
                "active_days": 0, "hit_count": 0, "win_rate_pct": 0.0, "mean_excess_pct": 0.0,
                "ann_excess_pct": 0.0, "max_dd_1x_mtm_pct": 0.0, "excess_max_dd_pct": 0.0,
            })
            continue

        min_stks = 5 if (pid != "all" or mainline_only or n_len < 60) else 15
        act_days, hits, wins = 0, 0, 0
        ex_trades: List[float] = []
        slot_ret = np.zeros(n_bars, dtype=np.float64)
        slot_wt = np.zeros(n_bars, dtype=np.float64)
        bm_oo_slot = np.zeros(n_bars, dtype=np.float64)

        for t in range(valid_end):
            if not dmask[t]:
                continue
            u_in, u_nom = t + 1, t + 1 + h
            b_pool = eff_u[t] & (op[u_in] > 0) & (op[u_nom] > 0) & np.isfinite(op[u_in]) & np.isfinite(op[u_nom])
            if not np.any(b_pool):
                continue
            bm_h = float(np.mean(op[u_nom, b_pool] / op[u_in, b_pool] - 1.0))

            if is_continuous_sig:
                v = eff_u[t] & np.isfinite(sig_or_mask[t]) & (sig_or_mask[t] > -6.0)
                cnt_v = int(np.sum(v))
                if cnt_v < min_stks:
                    continue
                k_top = max(1, int(round(cnt_v * 0.20)))
                iv = np.flatnonzero(v)
                top_j = iv[np.argpartition(sig_or_mask[t, iv], -k_top)[-k_top:]]
                cand = np.zeros(n_len, dtype=bool)
                cand[top_j] = True
            else:
                cand = sig_or_mask[t] & eff_u[t]
                if not np.any(cand):
                    continue

            js = np.flatnonzero(cand & cb[u_in] & (op[u_in] > 0) & np.isfinite(op[u_in]))
            if len(js) == 0:
                continue
            u_acts = nxt_s[u_nom, js]
            ok_px = (op[u_acts, js] > 0) & np.isfinite(op[u_acts, js])
            if not np.any(ok_px):
                continue
            js, u_acts = js[ok_px], u_acts[ok_px]
            net_r = (op[u_acts, js] / op[u_in, js] - 1.0) - cost_rt
            ex_r = net_r - bm_h
            act_days += 1
            hits += int(len(net_r))
            wins += int(np.sum(ex_r > 0.0))
            ex_trades.append(float(np.mean(ex_r)))

            w_each = 1.0 / float(h * len(js))
            b_js = np.flatnonzero(b_pool)
            max_u = min(n_bars, int(np.max(u_acts)))
            if int(np.min(u_acts)) == u_nom and int(np.max(u_acts)) == u_nom and u_nom <= n_bars:
                w_all = w_each * float(len(js))
                slot_ret[u_in:u_nom] += w_each * np.sum(oo[u_in:u_nom][:, js], axis=1)
                slot_ret[u_in] -= w_all * half_fee
                slot_ret[u_nom - 1] -= w_all * half_fee
                slot_wt[u_in:u_nom] += w_all
                bm_oo_slot[u_in:u_nom] += w_all * np.mean(oo[u_in:u_nom][:, b_js], axis=1)
            else:
                for u in range(u_in, max_u):
                    alive = u_acts > u
                    if not np.any(alive):
                        break
                    j_al, ua_al = js[alive], u_acts[alive]
                    r_step = oo[u, j_al].copy()
                    if u == u_in:
                        r_step -= half_fee
                    r_step[ua_al == (u + 1)] -= half_fee
                    w_step = w_each * float(len(j_al))
                    slot_ret[u] += w_each * float(np.sum(r_step))
                    slot_wt[u] += w_step
                    bm_oo_slot[u] += w_step * float(np.mean(oo[u, b_js]))

        if act_days == 0 or hits == 0:
            rows.append({
                "pool_id": pid, "label": label, "available": True, "stock_count_asof": cnt_asof,
                "active_days": 0, "hit_count": 0, "win_rate_pct": 0.0, "mean_excess_pct": 0.0,
                "ann_excess_pct": 0.0, "max_dd_1x_mtm_pct": 0.0, "excess_max_dd_pct": 0.0,
            })
            continue

        scale = np.where(slot_wt > 1.0, 1.0 / np.maximum(slot_wt, 1e-8), 1.0)
        p_1x = np.clip(slot_ret * scale, -0.25, 0.25)[1:]
        ex_1x = np.clip((slot_ret - bm_oo_slot) * scale, -0.25, 0.25)[1:]
        nav_1x = np.cumprod(1.0 + p_1x)
        pk_1x = np.maximum.accumulate(np.insert(nav_1x, 0, 1.0))[1:]
        dd_1x = float(np.min(nav_1x / pk_1x - 1.0)) if len(nav_1x) else 0.0

        nav_ex = np.cumprod(1.0 + ex_1x)
        pk_ex = np.maximum.accumulate(np.insert(nav_ex, 0, 1.0))[1:]
        dd_ex = float(np.min(nav_ex / pk_ex - 1.0)) if len(nav_ex) else 0.0
        ann_ex = float((1.0 + float(np.mean(ex_1x))) ** 242.0 - 1.0) if len(ex_1x) else 0.0

        rows.append({
            "pool_id": pid, "label": label, "available": True, "stock_count_asof": cnt_asof,
            "active_days": act_days, "hit_count": hits,
            "win_rate_pct": round((wins / float(hits)) * 100.0, 1),
            "mean_excess_pct": round(float(np.mean(ex_trades)) * 100.0, 2),
            "ann_excess_pct": round(ann_ex * 100.0, 1),
            "max_dd_1x_mtm_pct": round(dd_1x * 100.0, 2),
            "excess_max_dd_pct": round(dd_ex * 100.0, 2),
        })

    sub_valid = [r for r in rows if r["pool_id"] != "all" and r["active_days"] >= 10 and r["hit_count"] >= 15]
    best_pool = max(sub_valid, key=lambda r: (r["mean_excess_pct"], r["win_rate_pct"])) if sub_valid else None
    worst_pool = min(sub_valid, key=lambda r: r["mean_excess_pct"]) if len(sub_valid) >= 2 else None
    if best_pool and best_pool["mean_excess_pct"] > 0.0:
        verdict = f"最吃香股性：【{best_pool['label']}】（单笔扣费超额 {best_pool['mean_excess_pct']:+.2f}%，胜率 {best_pool['win_rate_pct']:.1f}%，1x实盘最大回撤 {best_pool['max_dd_1x_mtm_pct']:.1f}%）"
        if worst_pool and worst_pool["pool_id"] != best_pool["pool_id"] and worst_pool["mean_excess_pct"] <= 0.0:
            verdict += f"；避开【{worst_pool['label']}】（单笔 {worst_pool['mean_excess_pct']:+.2f}%）"
    elif sub_valid:
        verdict = "当前策略在四大股性池均未跑出显著正超额，建议调整选股条件或叠加环境总闸门。"
    else:
        verdict = "当前子池有效触发天数偏少，仅作参考。"

    return {"style_ready": ready, "style_norm": nid, "horizon_days": h, "best_pool_id": best_pool["pool_id"] if (best_pool and best_pool["mean_excess_pct"] > 0) else "", "verdict": verdict, "rows": rows}

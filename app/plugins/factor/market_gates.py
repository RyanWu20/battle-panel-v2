# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.6 — Shelf 5 Market/AMV/Sentiment-Proxy/Panic Gates & Unlock Guides (<= 600 lines).

Builds 100% PIT-causal (`<= cutoff_d8`, SimReplay memory-isolated) daily market environment series
from `amv_board.db`, `track_pool.db`, `panic_breadth`, and `ctx.lib('amv_regime')`.
"""
from __future__ import annotations

from collections import defaultdict
import contextlib
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import TTLCache, load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_TAPE_CACHE = TTLCache(max_size=6)

MARKET_GATE_STALL = {
    "id": "market_gate",
    "icon": "🚦",
    "title": "大盘与情绪总闸门",
    "hint": "决定哪天允许出手、哪天强制空仓（不选=默认全天候测试）",
}

# (gate_id, plain_name, plain_note, category_tag)
MARKET_GATE_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("gate_amv_bull", "全A·AMV处于多头区", "全市场活跃市值双轨确认多头且站上10日线，增量资金进场", "amv"),
    ("gate_amv_non_bear", "全A·AMV非空头区", "多头或震荡期可做，跌入AMV空头区自动空仓防阴跌", "amv"),
    ("gate_l2_breadth50", "行业多头广度过半", "过半L2二级行业活跃资金在10日线上方，拒绝只拉权重的假行情", "amv"),
    ("gate_thermo_comfort", "情绪综合温度适温区", "涨跌接力综合温度(代理)处于 38°～78° 且广度分<90，不冰封也不过热", "thermo"),
    ("gate_thermo_no_heat", "避开情绪高潮过热", "过滤综合温度 ≥85° 或广度分 ≥88 的一致高潮日，防高位追涨吃大面", "thermo"),
    ("gate_panic_turn", "恐慌杀透右侧回拐", "极冰放量出清或广度分单日右拐脱离(Δ≥12)，专配回踩/超跌低吸", "panic"),
    ("gate_up_gt3000", "全市场普涨≥3000家", "当日上涨家数 ≥3000（或涨跌比 ≥56%），场内赚钱效应扩散", "panic"),
    ("gate_idx_ma20", "大盘站上20日均线", "全A基准指数收盘站稳20日均线，短期趋势未走坏", "index"),
    ("gate_idx_ma5_20", "大盘5/20日线多头金叉", "5日线在20日线上方且20日线走平向上，右侧趋势顺风", "index"),
    ("gate_idx_macd_water", "大盘MACD处于水上", "全A基准指数 MACD 的 DIF>0，处于中期多头水区", "index"),
)
MARKET_GATE_IDS = tuple(g[0] for g in MARKET_GATE_SPECS)

UNLOCK_GUIDES: Dict[str, Dict[str, str]] = {
    "twin_mae": {
        "badge": "🔒 待挂载孪生包",
        "artifact": "data/panel_v2/factor/twin_mae_ref.npz",
        "summary": "需全市场 16 维历史相似 K 线离线矩阵包（本地轻薄本实时现算会卡顿，设计为离线预制包）。",
        "steps": "① 用 Colab 云端显卡加载 OH_Colab_Datasets 日线面板跑历史孪生检索；② 导出 twin_mae_ref.npz 放入 data/panel_v2/factor/ 后点顶栏「同步数据」即自动点亮。",
    },
    "intraday_5m": {
        "badge": "🔒 待挂载5分钟包",
        "artifact": "data/panel_v2/factor/panel_5m_compact.npz",
        "summary": "需 5 分钟 K 线提炼的日频微观摘要包（早尾盘抢筹 / 上攻放量占比 / 脉冲偏度）。",
        "steps": "① 从本机 qmt312 五分钟库或云端 5m 缓存按日聚合出无未来函数的日频摘要；② 存为 data/panel_v2/factor/panel_5m_compact.npz 后点「同步数据」即点亮。",
    },
    "pit_fundamental": {
        "badge": "🔒 待补财报明细列",
        "artifact": "data/track_pool.db :: fundamental (ep_ttm / bp_lf / ocf_to_np / debt_ratio)",
        "summary": "当前本地 track_pool.db 财务表仅含 ROE 与毛利率，缺少估值倒数、现金流含金量与负债率列（为守零造假红线未用假数填充）。",
        "steps": "① 运行本地财报补齐脚本从 F10/QMT 财务库回填上述 4 列（必须带真实 announce_time 公告日以执行次日生效）；② 点「同步数据」即可全部解锁。",
    },
    "default": {
        "badge": "🔒 待补数据源",
        "artifact": "data/amv_board.db :: sector_daily",
        "summary": "当前数据窗口缺少对应板块映射或历史样本。",
        "steps": "确认本地板块数据库同步至最新交易日后点击顶栏「同步数据」重新扫描。",
    },
}


def get_unlock_guide(family: str) -> Dict[str, str]:
    return dict(UNLOCK_GUIDES.get(family) or UNLOCK_GUIDES["default"])


def _ema_1d(arr: np.ndarray, span: int) -> np.ndarray:
    out = np.zeros(len(arr), dtype=np.float64)
    if not len(arr):
        return out
    alpha = 2.0 / (float(span) + 1.0)
    cur = float(arr[0])
    out[0] = cur
    for i in range(1, len(arr)):
        v = float(arr[i]) if np.isfinite(arr[i]) else cur
        cur = alpha * v + (1.0 - alpha) * cur
        out[i] = cur
    return out


def _sma_1d(arr: np.ndarray, win: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) < win or win < 1:
        return out
    csum = np.insert(np.cumsum(arr, dtype=np.float64), 0, 0.0)
    out[win - 1 :] = (csum[win:] - csum[:-win]) / float(win)
    return out


def _compute_amv_series_pit(ctx: Any, dates_d8: List[str], cutoff_d8: str) -> Tuple[List[str], List[str], np.ndarray]:
    """Return `(amv_dual, amv_state3, l2_breadth)` aligned to `dates_d8`, strictly `<= cutoff_d8`."""
    t_len = len(dates_d8)
    d0_dt = datetime.strptime(dates_d8[0], "%Y%m%d")
    warm_iso = (d0_dt - timedelta(days=420)).strftime("%Y-%m-%d")
    l2_warm_iso = (d0_dt - timedelta(days=75)).strftime("%Y-%m-%d")
    cut_iso = _store.d8_to_iso(cutoff_d8)

    dt_dates, dt_vals = [], []
    l2_by_code: Dict[str, List[Tuple[str, float]]] = defaultdict(list)
    excl_codes: set[str] = set()
    with contextlib.suppress(Exception):
        ab = ctx.db_read("amv_board.db")
        try:
            for r in ab.execute("SELECT date, total FROM daily_total WHERE date >= ? AND date <= ? ORDER BY date ASC", (warm_iso, cut_iso)):
                if r[0] and r[1] is not None:
                    dt_dates.append(str(r[0])[:10])
                    dt_vals.append(float(r[1]) / 1e8)
            tbls = {str(r[0]) for r in ab.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "sector_meta" in tbls:
                excl_codes = {str(r[0]) for r in ab.execute("SELECT code FROM sector_meta WHERE COALESCE(exclude, 0)=1")}
            if "sector_daily" in tbls:
                for ds, cd, av in ab.execute(
                    "SELECT date, code, amv FROM sector_daily WHERE date >= ? AND date <= ? AND level = 'L2' AND amv IS NOT NULL ORDER BY date ASC",
                    (l2_warm_iso, cut_iso),
                ):
                    if str(cd) not in excl_codes:
                        l2_by_code[str(cd)].append((norm_d8(ds), float(av)))
        finally:
            ab.close()

    dual_by_d8: Dict[str, str] = {}
    st4_by_d8: Dict[str, str] = {}
    ma_ok_by_d8: Dict[str, bool] = {}
    if dt_dates:
        amv_mod = None
        with contextlib.suppress(Exception):
            amv_mod = ctx.lib("amv_regime")
        if amv_mod is not None:
            reg = amv_mod.compute_regime(dt_dates, dt_vals)
            st4 = amv_mod.stock_state_series(dt_vals)
            ma10 = reg.get("ma") or [None] * len(dt_vals)
            for ds, v, s_dual, s_4, mv in zip(dt_dates, dt_vals, reg.get("state") or [], st4, ma10):
                d8 = norm_d8(ds)
                if d8:
                    dual_by_d8[d8] = str(s_dual or "")
                    st4_by_d8[d8] = str(s_4 or "")
                    ma_ok_by_d8[d8] = bool(mv is not None and v >= float(mv))
        else:
            arr_v = np.asarray(dt_vals, dtype=np.float64)
            ma_v = _sma_1d(arr_v, 10)
            for i, ds in enumerate(dt_dates):
                d8 = norm_d8(ds)
                ok_m = bool(np.isfinite(ma_v[i]) and arr_v[i] >= ma_v[i]) if i >= 9 else (arr_v[i] >= arr_v[max(0, i - 1)])
                dual_by_d8[d8] = "多" if ok_m else "空"
                ma_ok_by_d8[d8] = ok_m

    # Compute L2 breadth ratio per d8 (`amv >= MA10(amv)`)
    bull_cnt: Dict[str, int] = defaultdict(int)
    tot_cnt: Dict[str, int] = defaultdict(int)
    for seq in l2_by_code.values():
        if len(seq) < 10:
            continue
        rsum = 0.0
        for idx, (d8, val) in enumerate(seq):
            rsum += val - (seq[idx - 10][1] if idx >= 10 else 0.0)
            if idx >= 9 and d8:
                tot_cnt[d8] += 1
                if val >= rsum / 10.0:
                    bull_cnt[d8] += 1

    amv_dual, amv_state3, l2_b = [], [], np.full(t_len, 0.5, dtype=np.float64)
    last_dual, last_st3 = "震", "震"
    for t, d8 in enumerate(dates_d8):
        if tot_cnt.get(d8, 0) >= 3:
            l2_b[t] = bull_cnt[d8] / float(tot_cnt[d8])
        sd = dual_by_d8.get(d8, "")
        s4 = st4_by_d8.get(d8, "")
        m_ok = ma_ok_by_d8.get(d8)
        if sd in ("多", "空"):
            last_dual = sd
        amv_dual.append(last_dual)
        if s4 in ("偏多", "偏空"):
            last_st3 = "震"
        elif last_dual == "多":
            last_st3 = "多" if (m_ok is not False) else "震"
        elif last_dual == "空":
            last_st3 = "空" if (m_ok is False) else "震"
        amv_state3.append(last_st3)
    return amv_dual, amv_state3, l2_b


def get_or_build_market_tape(ctx: Any, cube: Dict[str, Any]) -> Dict[str, Any]:
    """Return cached PIT-causal daily market environment tape & 10 gate masks aligned to `cube['dates']`."""
    dates_d8: List[str] = list(cube["dates"])
    cutoff_d8: str = str(cube["cutoff_d8"])
    t_len = len(dates_d8)
    ckey = (str(ctx.data_dir), cube.get("cache_scope"), cutoff_d8, t_len)
    if (hit := _TAPE_CACHE.get(ckey, ttl=300.0)) is not None:
        return hit

    amv_dual, amv_state3, l2_breadth = _compute_amv_series_pit(ctx, dates_d8, cutoff_d8)

    # Load PIT-filtered panic_breadth (`date <= cutoff_d8` is strictly causal) + track_pool sentiment/index
    panic_by_d8: Dict[str, Dict[str, Any]] = {}
    with contextlib.suppress(Exception):
        if isinstance(raw_p := ctx.panel_json("panic_breadth"), dict):
            for r in (raw_p.get("series") or []):
                if isinstance(r, dict) and (d8 := norm_d8(r.get("date") or r.get("trade_date"))) and d8 <= cutoff_d8:
                    panic_by_d8[d8] = r

    sent_by_d8: Dict[str, Dict[str, Any]] = {}
    idx_px_by_d8: Dict[str, float] = {}
    min_idx_d8 = (datetime.strptime(dates_d8[0], "%Y%m%d") - timedelta(days=130)).strftime("%Y%m%d")
    with contextlib.suppress(Exception):
        conn = ctx.db_read("track_pool.db")
        try:
            tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'")}
            if "sentiment" in tbls:
                for r in conn.execute(
                    "SELECT trade_date, zt_total, dt_total, up_cnt, down_cnt FROM sentiment WHERE trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC",
                    (min_idx_d8, cutoff_d8),
                ):
                    if d8 := norm_d8(r[0]):
                        sent_by_d8[d8] = {"zt": float(r[1] or 0.0), "dt": float(r[2] or 0.0), "up": float(r[3] or 0.0), "dn": float(r[4] or 0.0)}
            for r in conn.execute(
                "SELECT trade_date, close FROM kline WHERE ts_code = '000001.SH' AND trade_date >= ? AND trade_date <= ? ORDER BY trade_date ASC",
                (min_idx_d8, cutoff_d8),
            ):
                if (d8 := norm_d8(r[0])) and r[1] is not None and float(r[1]) > 0:
                    idx_px_by_d8[d8] = float(r[1])
        finally:
            conn.close()

    # Build continuous equal-weight PIT benchmark close series from `cube['open_prices']` + `000001.SH` warmup
    op, um = cube["open_prices"], cube["universe_mask"]
    eq_nav = np.ones(t_len, dtype=np.float64)
    for t in range(1, t_len):
        ok = um[t - 1] & (op[t - 1] > 0) & (op[t] > 0) & np.isfinite(op[t - 1]) & np.isfinite(op[t])
        r_d = float(np.mean(op[t, ok] / op[t - 1, ok] - 1.0)) if np.any(ok) else 0.0
        eq_nav[t] = eq_nav[t - 1] * (1.0 + r_d)

    warm_sorted = sorted((d, p) for d, p in idx_px_by_d8.items() if d < dates_d8[0])
    if len(idx_px_by_d8) >= int(t_len * 0.85) and dates_d8[-1] in idx_px_by_d8:
        warm_px = [p for _, p in warm_sorted]
        cur_p = warm_px[-1] if warm_px else idx_px_by_d8.get(dates_d8[0], 3000.0)
        ev_px = []
        for d8 in dates_d8:
            cur_p = idx_px_by_d8.get(d8, cur_p)
            ev_px.append(cur_p)
        full_idx = np.asarray([*warm_px, *ev_px], dtype=np.float64)
        ev_offset = len(warm_px)
    else:
        full_idx = eq_nav * 1000.0
        ev_offset = 0

    ma5_full, ma20_full = _sma_1d(full_idx, 5), _sma_1d(full_idx, 20)
    dif_full = _ema_1d(full_idx, 12) - _ema_1d(full_idx, 26)
    ma5_ev = ma5_full[ev_offset : ev_offset + t_len]
    ma20_ev = ma20_full[ev_offset : ev_offset + t_len]
    idx_ev = full_idx[ev_offset : ev_offset + t_len]
    dif_ev = dif_full[ev_offset : ev_offset + t_len]
    ma20_prev3 = np.concatenate([ma20_ev[:3], ma20_ev[:-3]]) if t_len > 3 else ma20_ev

    panic_val = np.full(t_len, 50.0, dtype=np.float64)
    thermo_val = np.full(t_len, 50.0, dtype=np.float64)
    up_cnt_arr = np.zeros(t_len, dtype=np.float64)
    up_ratio_arr = np.full(t_len, 0.5, dtype=np.float64)
    amt_ratio_arr = np.ones(t_len, dtype=np.float64)

    sent_degraded = False
    for t, d8 in enumerate(dates_d8):
        pr = panic_by_d8.get(d8) or {}
        sr = sent_by_d8.get(d8) or {}
        has_raw_sent = (pr.get("panic") is not None) or bool(sr)
        if t == t_len - 1 and not has_raw_sent:
            sent_degraded = True
        u_c = float(pr["up"]) if pr.get("up") is not None else float(sr.get("up") or 0.0)
        d_c = float(pr["down"]) if pr.get("down") is not None else float(sr.get("dn") or 0.0)
        if u_c + d_c > 0:
            up_r = u_c / (u_c + d_c)
        elif t >= 1:
            ok_u = um[t - 1] & (op[t] > 0) & (op[t - 1] > 0)
            up_r = float(np.mean(op[t, ok_u] > op[t - 1, ok_u])) if np.any(ok_u) else 0.5
        else:
            up_r = 0.5
        up_cnt_arr[t] = u_c if (u_c + d_c > 0) else (up_r * 5000.0)
        up_ratio_arr[t] = up_r
        if pr.get("amount_ratio") is not None:
            amt_ratio_arr[t] = float(pr["amount_ratio"])
        pv = float(pr["panic"]) if pr.get("panic") is not None else float(np.clip(up_r * 100.0, 2.0, 98.0))
        panic_val[t] = pv
        zt_v, dt_v = float(sr.get("zt") or pr.get("limit_up") or 30.0), float(sr.get("dt") or pr.get("limit_down") or 8.0)
        relay_sc = np.clip(50.0 + (zt_v - dt_v * 1.5) * 0.45, 5.0, 98.0)
        thermo_val[t] = 0.55 * pv + 0.45 * relay_sc

    panic_turn = np.zeros(t_len, dtype=bool)
    for t in range(1, t_len):
        rt = (panic_val[t - 1] < 10.0 and panic_val[t] >= 10.0 and (panic_val[t] - panic_val[t - 1]) >= 12.0)
        vol_out = (panic_val[t] < 12.0 and amt_ratio_arr[t] >= 1.0)
        ice_bounce = (thermo_val[t - 1] < 28.0 and (thermo_val[t] - thermo_val[t - 1]) >= 9.0)
        panic_turn[t] = bool(rt or vol_out or ice_bounce)

    st3_arr = np.asarray(amv_state3, dtype="U4")
    ma20_valid = np.isfinite(ma20_ev)
    ma5_valid = np.isfinite(ma5_ev) & ma20_valid
    gate_masks: Dict[str, np.ndarray] = {
        "gate_amv_bull": st3_arr == "多",
        "gate_amv_non_bear": st3_arr != "空",
        "gate_l2_breadth50": l2_breadth >= 0.50,
        "gate_thermo_comfort": (thermo_val >= 38.0) & (thermo_val <= 78.0) & (panic_val < 90.0),
        "gate_thermo_no_heat": (thermo_val < 85.0) & (panic_val < 88.0),
        "gate_panic_turn": panic_turn,
        "gate_up_gt3000": (up_cnt_arr >= 3000.0) | (up_ratio_arr >= 0.56),
        "gate_idx_ma20": np.where(ma20_valid, idx_ev >= ma20_ev, st3_arr != "空"),
        "gate_idx_ma5_20": np.where(ma5_valid, (ma5_ev >= ma20_ev) & (ma20_ev >= ma20_prev3 * 0.999), st3_arr == "多"),
        "gate_idx_macd_water": dif_ev > 0.0,
    }

    gates_meta: List[Dict[str, Any]] = []
    for gid, gname, gnote, gcat in MARKET_GATE_SPECS:
        msk = gate_masks[gid]
        gates_meta.append({
            "gate_id": gid,
            "name": gname,
            "note": gnote,
            "category": gcat,
            "trigger_days": int(np.sum(msk)),
            "total_days": t_len,
            "active_on_asof": bool(msk[-1]) if t_len else False,
        })

    tape = {
        "dates": dates_d8,
        "amv_dual": amv_dual,
        "amv_state3": amv_state3,
        "l2_breadth": l2_breadth,
        "panic_val": panic_val,
        "thermo_val": thermo_val,
        "panic_turn": panic_turn,
        "up_cnt": up_cnt_arr,
        "gate_masks": gate_masks,
        "gates_meta": gates_meta,
        "current_summary": {
            "amv_state": amv_state3[-1] if t_len else "震",
            "l2_breadth_pct": round(float(l2_breadth[-1]) * 100.0, 1) if t_len else 50.0,
            "thermo_score": round(float(thermo_val[-1]), 1) if t_len else 50.0,
            "thermo_source": "universe_up_ratio_fallback" if sent_degraded else "pit_breadth_relay_proxy",
            "sentiment_degraded": sent_degraded,
            "panic_score": round(float(panic_val[-1]), 1) if t_len else 50.0,
            "up_count": int(round(float(up_cnt_arr[-1]))) if t_len else 0,
            "macd_above_water": bool(gate_masks["gate_idx_macd_water"][-1]) if t_len else False,
            "above_ma20": bool(gate_masks["gate_idx_ma20"][-1]) if t_len else False,
        },
    }
    _TAPE_CACHE.set(ckey, tape)
    return tape


def build_combined_gate_mask(tape: Dict[str, Any], selected_gates: Optional[Sequence[str]]) -> np.ndarray:
    t_len = len(tape["dates"])
    valid_ids = [g for g in dict.fromkeys(selected_gates or ()) if g in tape["gate_masks"]]
    if not valid_ids:
        return np.ones(t_len, dtype=bool)
    out = np.ones(t_len, dtype=bool)
    for gid in valid_ids:
        out = out & tape["gate_masks"][gid]
    return out


def diagnose_market_gates(selected_gates: Sequence[str], tape: Dict[str, Any]) -> List[Dict[str, str]]:
    g_list = [g for g in dict.fromkeys(selected_gates or ()) if g in tape["gate_masks"]]
    if not g_list:
        return []
    name_map = {g[0]: g[1] for g in MARKET_GATE_SPECS}
    notes: List[Dict[str, str]] = []
    for i in range(len(g_list)):
        for j in range(i + 1, len(g_list)):
            ga, gb = g_list[i], g_list[j]
            ma, mb = tape["gate_masks"][ga], tape["gate_masks"][gb]
            uni = int(np.sum(ma | mb))
            inter = int(np.sum(ma & mb))
            if inter == 0 or inter < 8:
                notes.append({"level": "warn", "text": f"大盘开关互斥：【{name_map[ga]}】与【{name_map[gb]}】同时满足的日子仅 {inter} 天，叠在一起几乎全年不开仓！"})
            elif uni > 0 and (inter / float(uni)) >= 0.75:
                pct = int(round((inter / float(uni)) * 100))
                notes.append({"level": "warn", "text": f"大盘开关重叠：【{name_map[ga]}】与【{name_map[gb]}】有 {pct}% 的触发日重叠，保留一道开关更清爽。"})
    comb_days = int(np.sum(build_combined_gate_mask(tape, g_list)))
    if 0 < comb_days < 60 and not any("互斥" in n["text"] for n in notes):
        notes.append({"level": "warn", "text": f"开仓天数偏少：当前所选大盘总闸门全年仅放行 N={comb_days} 天（不足 60 天招牌门槛），注意防范薄样本巧合。"})
    return notes

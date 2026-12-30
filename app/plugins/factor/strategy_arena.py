# -*- coding: utf-8 -*-
"""panel-v2 Factor Workbench V1.9 — Strategy Regime & Peer Benchmark Arena (`strategy_arena.py`, <= 420 lines).

Evaluates user-built factor strategies, purified base-strategy recipes (`base_strategy_id` + `selected_gates`),
built-in playbooks, or pasted `(date, code)` historical signals across AMV 3-state (`多 / 震 / 空`) &
Thermometer/Panic slices against single-source causal peer playbooks (`selection_playbooks.py`)
under identical PIT universe, T+1 limit-up block, limit-down exit delay, and 18.0 bps round-trip friction.
"""
from __future__ import annotations

import contextlib
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.arena_qfq import norm_d8
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")
_playbooks = _load_sibling(__file__, __package__ or "", "factor", "selection_playbooks")
_rm = _load_sibling(__file__, __package__ or "", "factor", "reaction_metrics")
_usr = _load_sibling(__file__, __package__ or "", "factor", "user_strategies")
_exits = _load_sibling(__file__, __package__ or "", "factor", "exit_rules")

_CODE6_RE = re.compile(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4})(?:\.(?:SZ|SH))?(?!\d)", re.IGNORECASE)
_DATE_RE = re.compile(r"(20\d{2}[-/]?\d{2}[-/]?\d{2})")

PEER_SPECS: Tuple[Dict[str, str], ...] = (
    {"id": "peer_b2", "name": "B2 放量突破", "niche": "offensive", "home_zone": "多", "desc": "均线多头+放量阳线突破，顺风增量资金标杆"},
    {"id": "peer_needle", "name": "单针急洗", "niche": "offensive", "home_zone": "多", "desc": "长周期强势+短周期急杀洗盘，强势股分歧标杆"},
    {"id": "peer_brick", "name": "砖形图转强", "niche": "balanced", "home_zone": "震", "desc": "多头趋势下绿砖缩量转红砖反包，震荡底仓标杆"},
    {"id": "peer_b1", "name": "B1 缩量低吸", "niche": "balanced", "home_zone": "震", "desc": "双线多头+缩量回踩支撑且J值低位，回踩低吸标杆"},
    {"id": "peer_defense", "name": "关键K缩量防守", "niche": "defensive", "home_zone": "空", "desc": "低波动+极致缩量下影承接，逆风空头抗跌标杆"},
)
PEER_IDS = tuple(p["id"] for p in PEER_SPECS)

_build_next_sellable_idx = _rm.build_next_sellable_idx


def apply_factor_roles(
    clean_factors: Dict[str, np.ndarray],
    eff_univ: np.ndarray,
    factor_roles: Optional[Dict[str, str]] = None,
    *,
    combine_mode: str = "equal",
    fwd_returns_for_icir: Optional[np.ndarray] = None,
    horizon_days: int = 5,
    custom_weights: Optional[Dict[str, float]] = None,
    tightness: str = "standard",
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Combine factors supporting `score` (rank/Z average), `filter` (top 35% P65 gate), and `veto` (drop worst 20% P20)."""
    roles = {k: v for k, v in (factor_roles or {}).items() if k in clean_factors and v in ("filter", "veto")}
    if not roles:
        return _math.combine_factors(
            clean_factors, eff_univ, mode=combine_mode,
            fwd_returns_for_icir=fwd_returns_for_icir, horizon_days=horizon_days, custom_weights=custom_weights,
        )
    score_mats = {k: m for k, m in clean_factors.items() if k not in roles}
    if score_mats:
        base_sig, sc_w = _math.combine_factors(
            score_mats, eff_univ, mode=combine_mode,
            fwd_returns_for_icir=fwd_returns_for_icir, horizon_days=horizon_days,
            custom_weights={k: v for k, v in (custom_weights or {}).items() if k in score_mats} or None,
        )
        weights = {k: float(sc_w.get(k, 0.0)) for k in clean_factors}
    else:
        base_sig, weights = _math.combine_factors(clean_factors, eff_univ, mode="equal")
    cuts = _rm.ROLE_TIGHTNESS_CUTOFFS.get(tightness, _rm.ROLE_TIGHTNESS_CUTOFFS["standard"])
    gated = np.where(np.isfinite(base_sig), np.clip(base_sig, -5.0, 5.0), np.nan)
    for fid, rk in roles.items():
        mat = clean_factors[fid]
        q_cut = cuts["filter"] if rk == "filter" else cuts["veto"]
        pen = 12.0 if rk == "filter" else 25.0
        for t in range(eff_univ.shape[0]):
            valid = eff_univ[t] & np.isfinite(mat[t]) & np.isfinite(gated[t])
            if int(np.sum(valid)) >= 10:
                fail = valid & (mat[t] < float(np.percentile(mat[t, valid], q_cut)))
                if np.any(fail):
                    gated[t, fail] = gated[t, fail] - pen + 0.01 * np.clip(mat[t, fail], -3.0, 3.0)
    return gated, weights


def get_or_build_peer_signals(ctx: Any, cube: Dict[str, Any]) -> Dict[str, np.ndarray]:
    """Single-source causal peer masks delegated to `selection_playbooks` (zero `buy_signal.db` pollution)."""
    pmasks = _playbooks.get_or_build_playbook_masks(ctx, cube)
    return {pid: pmasks[pid] for pid in PEER_IDS}


def evaluate_signal_mask_on_regime(
    sig_mask: np.ndarray,
    day_mask: np.ndarray,
    cube: Dict[str, Any],
    horizon_days: int,
    *,
    mainline_only: bool = False,
    next_sell: Optional[np.ndarray] = None,
    custom_univ: Optional[np.ndarray] = None,
    u_out_mat: Optional[np.ndarray] = None,
    bm_dur: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Fair T+1 open execution with limit-up block, limit-down exit delay, 18.0 bps cost, and unfiltered benchmark."""
    op = cube["open_prices"]
    eff_univ = custom_univ if custom_univ is not None else ((cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"])
    cb, cs = cube["can_buy_open"], cube["can_sell_open"]
    t_len, _ = op.shape
    h = max(1, int(horizon_days))
    nxt_s = next_sell if next_sell is not None else _build_next_sellable_idx(cs)
    cost_rt = _rm.COST_RT_REALISTIC
    valid_t_end = max(0, t_len - h - 1)

    env_days = int(np.sum(day_mask[:valid_t_end]))
    active_days, hit_count, blocked_cnt = 0, 0, 0
    day_excess_list: List[float] = []
    day_net_list: List[float] = []
    win_hits, crash_hits = 0, 0

    for t in range(valid_t_end):
        if not day_mask[t]:
            continue
        u_in, u_nom = t + 1, t + 1 + h
        b_pool = eff_univ[t] & (op[u_in] > 0) & (op[u_nom] > 0) & np.isfinite(op[u_in]) & np.isfinite(op[u_nom])
        if not np.any(b_pool):
            continue
        bm_ret = float(np.mean(op[u_nom, b_pool] / op[u_in, b_pool] - 1.0))

        raw_cand = sig_mask[t] & eff_univ[t]
        if not np.any(raw_cand):
            continue
        blocked_cnt += int(np.sum(raw_cand & ~cb[u_in]))
        buy_ok = raw_cand & cb[u_in] & (op[u_in] > 0) & np.isfinite(op[u_in])
        js = np.flatnonzero(buy_ok)
        if len(js) == 0:
            continue
        u_acts = u_out_mat[t, js] if u_out_mat is not None else nxt_s[u_nom, js]
        p_in, p_out = op[u_in, js], op[u_acts, js]
        ok_px = (p_out > 0) & np.isfinite(p_out)
        if not np.any(ok_px):
            continue
        net_rets = (p_out[ok_px] / p_in[ok_px] - 1.0) - cost_rt
        if u_out_mat is not None and bm_dur is not None:
            taus = np.clip(u_acts[ok_px] - u_in, 1, bm_dur.shape[1] - 1)
            ex_rets = net_rets - bm_dur[t, taus]
        else:
            ex_rets = net_rets - bm_ret
        active_days += 1
        hit_count += int(len(net_rets))
        win_hits += int(np.sum(ex_rets > 0.0))
        crash_hits += int(np.sum(net_rets <= -0.07))
        day_net_list.append(float(np.mean(net_rets)))
        day_excess_list.append(float(np.mean(ex_rets)))

    if active_days == 0 or hit_count == 0:
        return {
            "env_days": env_days, "active_days": 0, "hit_count": 0,
            "mean_excess_pct": 0.0, "ann_excess_pct": 0.0, "mean_net_pct": 0.0,
            "win_rate_pct": 0.0, "crash_rate_pct": 0.0, "max_dd_pct": 0.0, "blocked_buy_pct": 0.0,
        }
    ex_arr = np.asarray(day_excess_list, dtype=np.float64)
    daily_eq = np.clip(ex_arr / float(h), -0.25, 0.25)
    ann_ex = float((1.0 + float(np.mean(daily_eq))) ** 242.0 - 1.0)
    nav = np.cumprod(1.0 + daily_eq)
    peaks = np.maximum.accumulate(np.insert(nav, 0, 1.0))[1:]
    max_dd = float(np.min(nav / peaks - 1.0)) if len(nav) else 0.0
    return {
        "env_days": env_days, "active_days": active_days, "hit_count": hit_count,
        "mean_excess_pct": round(float(np.mean(ex_arr)) * 100.0, 2),
        "ann_excess_pct": round(ann_ex * 100.0, 1),
        "mean_net_pct": round(float(np.mean(day_net_list)) * 100.0, 2),
        "win_rate_pct": round((win_hits / float(hit_count)) * 100.0, 1),
        "crash_rate_pct": round((crash_hits / float(hit_count)) * 100.0, 1),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "blocked_buy_pct": round((blocked_cnt / float(max(1, hit_count + blocked_cnt))) * 100.0, 2),
    }


def _parse_custom_signals(raw_text: str, codes: List[str], dates_d8: List[str]) -> Tuple[np.ndarray, set[str], List[str]]:
    t_len, n_len = len(dates_d8), len(codes)
    mask = np.zeros((t_len, n_len), dtype=bool)
    d_map = {d: i for i, d in enumerate(dates_d8)}
    c6_map = {c[:6]: j for j, c in enumerate(codes)}
    matched_dates: set[str] = set()
    matched_c6: List[str] = []
    for line in str(raw_text or "").splitlines():
        c_hits = _CODE6_RE.findall(line)
        if not c_hits:
            continue
        d_m = _DATE_RE.search(line)
        d8 = norm_d8(d_m.group(1)) if d_m else ""
        for c6 in c_hits:
            j = c6_map.get(c6[:6])
            if j is None:
                continue
            if c6[:6] not in matched_c6:
                matched_c6.append(c6[:6])
            if d8 in d_map:
                mask[d_map[d8], j] = True
                matched_dates.add(d8)
    return mask, matched_dates, matched_c6


def _diagnose_today_snapshot(ctx: Any, cube: Dict[str, Any], tape: Dict[str, Any], c6_list: List[str], date_cnt: int = 0) -> Dict[str, Any]:
    """Honest non-lookahead factor profile diagnosis when user pastes undated current stock picks."""
    codes = cube["codes"]
    c6_to_j = {c[:6]: j for j, c in enumerate(codes)}
    js = [c6_to_j[c6] for c6 in c6_list if c6 in c6_to_j]
    stock_names: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        if isinstance(nm := ctx.json_read("stock_names"), dict):
            src = nm.get("names") if isinstance(nm.get("names"), dict) else nm
            stock_names = {str(k)[:6]: str(v) for k, v in src.items() if not _CODE6_RE.search(str(v))}
    names_sample = [stock_names[c6] for c6 in c6_list[:6] if c6 in stock_names]

    def _avg_pct(fid: str) -> float:
        if fid not in cube["factor_idx"] or not js:
            return 50.0
        row = cube["tensor"][-1, :, cube["factor_idx"][fid]].astype(np.float64)
        um = cube["universe_mask"][-1] & np.isfinite(row)
        if int(np.sum(um)) < 10:
            return 50.0
        pool_v = row[um]
        vals = [float(np.mean(pool_v <= row[j]) * 100.0) for j in js if np.isfinite(row[j])]
        return round(float(np.mean(vals)), 1) if vals else 50.0

    p_trend = _avg_pct("dl_fast_slow_spread")
    p_lowvol = _avg_pct("vol_atr_norm_14")
    p_sec = _avg_pct("sec_0amv_pct")
    p_safe_turn = _avg_pct("pv_turnover_z20")
    cur = tape["current_summary"]
    amv_st = cur["amv_state"]
    is_aggressive = (p_trend >= 62.0) or (p_lowvol <= 40.0) or (p_safe_turn <= 38.0)

    date_reason = "未提供历史选股日期" if date_cnt == 0 else f"仅识别到 {date_cnt} 个历史选股日（不足 5 个交易日最低统计门槛）"
    if is_aggressive and amv_st == "空":
        verdict = "🔴 体质与当前大盘相冲：高弹性进攻池遇上 AMV 空头区"
        advice = f"这批股票（共匹配 {len(js)} 只{('，含 ' + '、'.join(names_sample[:3])) if names_sample else ''}）整体偏高波动/追涨进攻体质（低波稳健分位仅 {p_lowvol}%），但当前大盘处于【AMV 空头区】（综合温度 {cur['thermo_score']}°），硬上极易遭遇高位补跌闷棍！（注：{date_reason}，按防后视镜铁律仅做截止日截面诊断。）"
    elif not is_aggressive and amv_st == "空":
        verdict = "🟢 防守抗跌体质：契合当前 AMV 空头防守环境"
        advice = f"这批股票（共匹配 {len(js)} 只）低波稳健分位达 {p_lowvol}%、不扎堆爆炒换手（{p_safe_turn}%），属于抗跌防守型底仓体质，贴合当前【AMV 空头区】轻仓避险纪律。（注：{date_reason}，仅做截止日截面诊断。）"
    else:
        verdict = f"🟢 顺风匹配：当前大盘处于 AMV【{amv_st}】区（综合温度 {cur['thermo_score']}°）"
        advice = f"已对这 {len(js)} 只股票做截止日横截面体质扫描（趋势强度分位 {p_trend}% · 主线板块分位 {p_sec}% · 低波抗跌分位 {p_lowvol}%）。注：{date_reason}，按防后视镜铁律严禁倒推历史胜率；如需和同行战法做历史环境 PK，请粘贴 ≥5 个交易日的「日期 股票代码」记录。"
    return {
        "ok": True, "arena_kind": "SNAPSHOT_DIAGNOSIS", "asof": cube["cutoff_iso"], "matched_stocks": len(js),
        "verdict_title": verdict, "advice": advice, "current_market": cur,
        "profile_percentiles": {"趋势进攻度": p_trend, "主线板块度": p_sec, "低波稳健度": p_lowvol, "换手冷静度": p_safe_turn},
    }


def run_strategy_arena(
    ctx: Any,
    *,
    strategy_source: str,
    factors: Sequence[str],
    factor_roles: Optional[Dict[str, str]],
    builtin_peer_id: str,
    custom_signals_text: str,
    peer_benchmark_id: str,
    horizon_days: int,
    mainline_only: bool,
    style_slice: str = "all",
    style_norm: str = "size_neutral",
    base_strategy_id: str = "",
    selected_gates: Sequence[str] = (),
    selected_exits: Sequence[str] = (),
    asof: str = "",
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    has_base = (strategy_source == "basket") and bool(base_strategy_id and base_strategy_id != "universe_default")
    eval_d = 680 if has_base else _store.DEFAULT_EVAL_DAYS
    cube, fmap = _store.get_or_build_cube(ctx, asof=asof, eval_days=eval_d), _reg.get_factor_map()
    tape, peers = _gates.get_or_build_market_tape(ctx, cube), get_or_build_peer_signals(ctx, cube)
    style_data = _styles.get_or_build_style_pools(ctx, cube)
    eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=mainline_only, style_slice=style_slice, style_norm=style_norm)
    all_univ = (cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"]
    is_sliced, ctag = (s_slice != "all"), f"{s_slice}:{s_norm}"
    t_len, n_codes = eff_univ.shape
    clean_gates = [str(g) for g in dict.fromkeys(selected_gates or ()) if g in _gates.MARKET_GATE_IDS]
    clean_exits = _exits.normalize_exit_rules(selected_exits) if has_base else []
    user_gate_mask = _gates.build_combined_gate_mask(tape, clean_gates) if clean_gates else None
    my_ex_kw: Dict[str, Any] = {}

    if strategy_source == "custom_signals":
        my_mask_raw, matched_dates, matched_c6 = _parse_custom_signals(custom_signals_text, cube["codes"], cube["dates"])
        if not matched_c6:
            raise ValueError("未在输入中识别到当前股票池（PIT市值≥40亿非ST）内的有效股票，请粘贴「YYYY-MM-DD 股票代码」格式记录")
        if len(matched_dates) < 5:
            return _diagnose_today_snapshot(ctx, cube, tape, matched_c6, date_cnt=len(matched_dates))
        uncond_mask = my_mask_raw
        my_mask = (my_mask_raw & user_gate_mask[:, None]) if user_gate_mask is not None else my_mask_raw
        full_mask, strat_label = my_mask, f"外部导入选股单（{len(matched_dates)}个交易日）"
    elif strategy_source == "builtin_peer":
        pid = builtin_peer_id if builtin_peer_id in peers else "peer_b2"
        uncond_mask = peers[pid].copy()
        my_mask = uncond_mask
        full_mask, strat_label = my_mask, f"面板内置 · {next(p['name'] for p in PEER_SPECS if p['id'] == pid)}"
    else:
        f_list = [f for f in dict.fromkeys(factors or ()) if f in fmap]
        if not f_list and not has_base:
            raise ValueError("请先在当前配方里挑选至少 1 项选股条件，或挂载一项底盘战法")
        clean_f, all_cf = {}, {}
        eff_roles: Dict[str, str] = {}
        for fid in f_list:
            if fid not in cube["factor_idx"]:
                raise ValueError(f"条件【{fmap[fid].cn_name}】尚未挂载数据，请先点亮解锁或移除")
            bcf = _store.get_clean_factor_matrix(cube, fid, fmap[fid].default_neutralize, mainline_only=mainline_only)
            all_cf[fid] = bcf
            clean_f[fid] = _store.get_clean_factor_matrix(cube, fid, fmap[fid].default_neutralize, mainline_only=mainline_only, custom_univ=eff_univ, cache_tag=ctag) if is_sliced else bcf
            rk = (factor_roles or {}).get(fid) or _reg.DEFAULT_FACTOR_ROLES.get(fid, "score")
            eff_roles[fid] = rk if rk in ("score", "filter", "veto") else "score"

        if has_base:
            bs = _usr.resolve_user_strategy(ctx, cube, base_strategy_id, custom_text=custom_signals_text)
            if bs["mode"] == "SNAPSHOT_REACTION":
                c6s = [c[:6] for c in (bs.get("snapshot_codes") or ()) if len(c) >= 6]
                return _diagnose_today_snapshot(ctx, cube, tape, c6s, date_cnt=int(bs.get("trigger_days") or 0))
            keep_eff = _rm.build_factor_keep_mask(clean_f, eff_univ, eff_roles)
            keep_all = _rm.build_factor_keep_mask(all_cf, all_univ, eff_roles) if is_sliced else keep_eff
            uncond_mask = bs["signal_mask"] & eff_univ & keep_eff
            uncond_full = (bs["signal_mask"] & all_univ & keep_all) if is_sliced else uncond_mask
            my_mask = (uncond_mask & user_gate_mask[:, None]) if user_gate_mask is not None else uncond_mask
            full_mask = (uncond_full & user_gate_mask[:, None]) if user_gate_mask is not None else uncond_full
            f_sfx = f" + {len(f_list)}项因子提纯" if f_list else "（裸战法）"
            ex_sfx = f" + {'/'.join(_exits.EXIT_RULE_NAMES[e] for e in clean_exits)}" if clean_exits else ""
            strat_label = f"{bs['label']}{f_sfx}{ex_sfx}"
            if clean_exits and int(horizon_days) in (5, 10, 20):
                pre_ar = _rm.precompute_trade_outcomes(cube, bench_univ=eff_univ)
                exit_ctx = _exits.get_or_build_exit_context(ctx, cube, tape)
                u_ar, _ = _exits.build_exit_u_out_matrix(exit_ctx, uncond_mask, pre_ar, int(horizon_days), clean_exits)
                my_ex_kw = {"u_out_mat": u_ar, "bm_dur": _exits.precompute_matched_benchmarks(cube, bench_univ=eff_univ)}
        else:
            def _top_mask(cf_map: Dict[str, np.ndarray], u_mat: np.ndarray) -> np.ndarray:
                csig, _ = apply_factor_roles(cf_map, u_mat, factor_roles)
                msk, m_pass = np.zeros_like(u_mat, dtype=bool), (3 if n_codes < 100 else 6)
                for ti in range(t_len):
                    v = u_mat[ti] & np.isfinite(csig[ti]) & (csig[ti] > -6.0)
                    if (cnt := int(np.sum(v))) >= m_pass:
                        k_top = min(cnt, max(3 if n_codes < 100 else 5, min(25, max(1, cnt // 10))))
                        iv = np.flatnonzero(v)
                        msk[ti, iv[np.argpartition(csig[ti, iv], -k_top)[-k_top:]]] = True
                return msk

            uncond_mask = _top_mask(clean_f, eff_univ)
            uncond_full = _top_mask(all_cf, all_univ) if is_sliced else uncond_mask
            my_mask = (uncond_mask & user_gate_mask[:, None]) if user_gate_mask is not None else uncond_mask
            full_mask = (uncond_full & user_gate_mask[:, None]) if user_gate_mask is not None else uncond_full
            strat_label = f"我的自建合成策略（{len(f_list)}项条件）"

    if is_sliced:
        strat_label = f"{strat_label} · {_styles.STYLE_POOL_LABELS[s_slice]}"
    if clean_gates and strategy_source != "builtin_peer":
        strat_label = f"{strat_label}（含{len(clean_gates)}道闸门）"

    nxt_s = _build_next_sellable_idx(cube["can_sell_open"])
    focus_peer_id = peer_benchmark_id if peer_benchmark_id in peers else "peer_b2"
    focus_peer_name = next(p["name"] for p in PEER_SPECS if p["id"] == focus_peer_id)
    st3, gm = np.asarray(tape["amv_state3"], dtype="U4"), tape["gate_masks"]
    zone_defs = [
        ("amv_bull", "AMV 多头区（增量进攻场）", st3 == "多", "peer_b2", "gate_amv_bull"),
        ("amv_chop", "AMV 震荡区（存量轮动场）", st3 == "震", "peer_brick", "gate_amv_non_bear"),
        ("amv_bear", "AMV 空头区（抽血防守场）", st3 == "空", "peer_defense", ""),
    ]
    zone_rows: List[Dict[str, Any]] = []
    for zid, ztitle, zmask, role_pid, map_gate in zone_defs:
        my_ev = evaluate_signal_mask_on_regime(my_mask, zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
        role_name = next(p["name"] for p in PEER_SPECS if p["id"] == role_pid)
        role_ev = evaluate_signal_mask_on_regime(peers[role_pid], zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        foc_ev = role_ev if focus_peer_id == role_pid else evaluate_signal_mask_on_regime(peers[focus_peer_id], zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        thin = (my_ev["active_days"] < 10) or (my_ev["hit_count"] < 15)
        beat_role, beat_focus = (my_ev["mean_excess_pct"] >= role_ev["mean_excess_pct"]), (my_ev["mean_excess_pct"] >= foc_ev["mean_excess_pct"])
        if thin:
            stamp, tone = "⚪ 样本偏少 · 待观察", "neutral"
        elif my_ev["mean_excess_pct"] <= 0.0 or my_ev["crash_rate_pct"] >= 14.0:
            stamp, tone = "🔴 亏钱禁区 · 必须锁仓", "bad"
        elif beat_role and beat_focus:
            stamp, tone = "🏆 击败同行 · 主场舒适区", "good"
        else:
            stamp, tone = f"🙂 能赚但略逊【{role_name if not beat_role else focus_peer_name}】", "mild"
        zone_rows.append({
            "zone_id": zid, "zone_title": ztitle, "mapped_gate": map_gate, "my": my_ev,
            "role_peer": {"peer_id": role_pid, "peer_name": role_name, **role_ev},
            "focus_peer": {"peer_id": focus_peer_id, "peer_name": focus_peer_name, **foc_ev},
            "stamp": stamp, "tone": tone,
        })

    sent_defs = [
        ("panic_turn", "恐慌杀透右侧拐头", gm["gate_panic_turn"], "peer_b1"),
        ("thermo_comfort", "综合温度适温区 (38~78°)", gm["gate_thermo_comfort"], "peer_b2"),
        ("thermo_overheat", "情绪高潮过热 (温度≥85°或广度≥88)", ~gm["gate_thermo_no_heat"], "peer_needle"),
        ("ice_slump", "极冰缩量未拐头", (tape["thermo_val"] < 28.0) & (~gm["gate_panic_turn"]), "peer_defense"),
    ]
    sent_rows: List[Dict[str, Any]] = []
    for sid, stitle, smask, spid in sent_defs:
        me = evaluate_signal_mask_on_regime(my_mask, smask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
        pe = evaluate_signal_mask_on_regime(peers[spid], smask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
        pname = next(p["name"] for p in PEER_SPECS if p["id"] == spid)
        sent_rows.append({"slice_id": sid, "title": stitle, "my": me, "peer_name": pname, "peer_mean_excess_pct": pe["mean_excess_pct"]})

    # Strictly causal lock discovery on FIRST half `[0..disc_end)` using `uncond_mask` -> evaluated on unseen `[t_mid..T)`!
    t_mid, disc_end = max(20, t_len // 2), max(12, max(20, t_len // 2) - horizon_days - 1)
    disc_half, oos_half = np.zeros(t_len, dtype=bool), np.zeros(t_len, dtype=bool)
    disc_half[:disc_end], oos_half[t_mid:] = True, True
    disc_good = [
        zid for zid, _, zmask, _, _ in zone_defs
        if (de := evaluate_signal_mask_on_regime(uncond_mask, disc_half & zmask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ))["active_days"] >= 4
        and de["mean_excess_pct"] > 0.0 and de["crash_rate_pct"] < 14.0
    ]
    disc_heat = evaluate_signal_mask_on_regime(uncond_mask, disc_half & (~gm["gate_thermo_no_heat"]), cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ)
    rec_gates: List[str] = []
    if "amv_bull" in disc_good and "amv_chop" not in disc_good and "amv_bear" not in disc_good:
        rec_gates.append("gate_amv_bull")
    elif "amv_bear" not in disc_good and ("amv_bull" in disc_good or "amv_chop" in disc_good):
        rec_gates.append("gate_amv_non_bear")
    if disc_heat["active_days"] >= 2 and disc_heat["mean_excess_pct"] < 0.0:
        rec_gates.append("gate_thermo_no_heat")
    if not rec_gates:
        rec_gates = ["gate_amv_non_bear", "gate_thermo_no_heat"]

    rec_mask = _gates.build_combined_gate_mask(tape, rec_gates)
    uncond = evaluate_signal_mask_on_regime(uncond_mask, np.ones(t_len, dtype=bool), cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
    gated_ev = evaluate_signal_mask_on_regime(uncond_mask, rec_mask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
    oos_uncond = evaluate_signal_mask_on_regime(uncond_mask, oos_half, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
    oos_gated = evaluate_signal_mask_on_regime(uncond_mask, oos_half & rec_mask, cube, horizon_days, mainline_only=mainline_only, next_sell=nxt_s, custom_univ=eff_univ, **my_ex_kw)
    g_names = [g[1] for g in _gates.MARKET_GATE_SPECS if g[0] in rec_gates]
    oos_ok = (oos_gated["active_days"] >= 5) and (oos_gated["mean_excess_pct"] > 0.0) and (oos_gated["mean_excess_pct"] >= oos_uncond["mean_excess_pct"])
    thin_note = f"（注：全周期加锁有效开仓 N={gated_ev['active_days']} 天，回合成台入库仍须满足有效样本与防过拟合门槛）" if gated_ev["active_days"] < 60 else ""
    summary_text = (
        f"后半程纯盲测期对比：全天候出手（N={oos_uncond['active_days']}天）单笔扣费超额 {oos_uncond['mean_excess_pct']:+.2f}%、暴雷率 {oos_uncond['crash_rate_pct']:.1f}% → "
        f"焊上前半程发现的【{' + '.join(g_names)}】环境锁后（盲测 N={oos_gated['active_days']}天），"
        f"盲测单笔超额 {oos_gated['mean_excess_pct']:+.2f}%、暴雷率 {oos_gated['crash_rate_pct']:.1f}%"
        f"（全样本参考：N={uncond['active_days']}→{gated_ev['active_days']}天，超额 {uncond['mean_excess_pct']:+.2f}%→{gated_ev['mean_excess_pct']:+.2f}%）{thin_note}。"
    )
    contrast = _styles.evaluate_style_contrast(full_mask, cube, style_data, is_continuous_sig=False, horizon_days=horizon_days, mainline_only=mainline_only, style_norm=s_norm)
    return {
        "ok": True, "arena_kind": "HISTORICAL_PK", "asof": cube["cutoff_iso"], "is_replay": cube["is_replay"],
        "base_strategy_id": base_strategy_id if has_base else "",
        "selected_gates": clean_gates,
        "selected_exits": clean_exits,
        "style_slice": s_slice, "style_norm": s_norm, "style_label": _styles.STYLE_POOL_LABELS[s_slice], "style_contrast": contrast,
        "strategy_label": strat_label, "horizon_days": horizon_days, "focus_peer_id": focus_peer_id, "focus_peer_name": focus_peer_name,
        "peers_catalog": list(PEER_SPECS), "current_market": tape["current_summary"], "amv_zones": zone_rows, "sentiment_slices": sent_rows,
        "discipline_ledger": {
            "recommended_gates": rec_gates, "recommended_gate_names": g_names,
            "unconditional": uncond, "gated": gated_ev,
            "oos_unconditional": oos_uncond, "oos_gated": oos_gated,
            "oos_unconditional_excess_pct": oos_uncond["mean_excess_pct"], "oos_gated_excess_pct": oos_gated["mean_excess_pct"],
            "oos_active_days": oos_gated["active_days"], "oos_verified": oos_ok, "summary_text": summary_text,
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }

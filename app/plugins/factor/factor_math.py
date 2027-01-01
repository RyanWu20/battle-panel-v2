"""panel-v2 Quantitative Factor Workbench V1 — Deterministic Cross-Sectional Engine.

100% pure NumPy + Python stdlib (zero scipy dependency, compatible with lightweight qmt312 / portable builds).
Strictly zero lookahead, true buy-and-hold H-cohort A-share T+1 simulation, limit-up/down masks, and Newey-West HAC t-stats.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal, Optional, Sequence, Tuple
import numpy as np

NeutralizeMode = Literal["none", "size_only", "ind_and_size"]
CombineMode = Literal["equal", "icir_weighted", "rank_average"]


@dataclass(frozen=True)
class CostConfig:
    """A-share realistic execution friction (basis points, 1 bp = 0.01%)."""
    stamp_duty_sell_bps: float = 5.0     # 0.05% sell-side stamp duty (since 2023-08-28)
    commission_each_way_bps: float = 1.5
    slippage_each_way_bps: float = 5.0

    @property
    def buy_rate(self) -> float:
        return (self.commission_each_way_bps + self.slippage_each_way_bps) * 1e-4

    @property
    def sell_rate(self) -> float:
        return (
            self.stamp_duty_sell_bps
            + self.commission_each_way_bps
            + self.slippage_each_way_bps
        ) * 1e-4

    @property
    def round_trip_bps(self) -> float:
        return (
            self.stamp_duty_sell_bps
            + 2.0 * (self.commission_each_way_bps + self.slippage_each_way_bps)
        )


def _avg_ranks_1d(arr: np.ndarray) -> np.ndarray:
    """Exact 1-based tie-averaged ranks in pure NumPy (matches scipy.stats.rankdata('average'))."""
    n = len(arr)
    order = np.argsort(arr, kind="mergesort")
    sorted_arr = arr[order]
    diff = np.empty(n + 1, dtype=bool)
    diff[0] = True
    diff[-1] = True
    if n > 1:
        diff[1:-1] = sorted_arr[1:] != sorted_arr[:-1]
    idx = np.flatnonzero(diff)
    avg_block_ranks = 0.5 * (idx[:-1] + idx[1:] + 1.0)
    counts = idx[1:] - idx[:-1]
    ranks_sorted = np.repeat(avg_block_ranks, counts)
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = ranks_sorted
    return ranks


def _spearman_1d(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 2:
        return 0.0
    ra = _avg_ranks_1d(a)
    rb = _avg_ranks_1d(b)
    ra -= np.mean(ra)
    rb -= np.mean(rb)
    den = float(np.sqrt(np.dot(ra, ra) * np.dot(rb, rb)))
    return float(np.dot(ra, rb) / den) if den > 1e-12 else 0.0


def _moments_skew_kurt(x: np.ndarray) -> Tuple[float, float]:
    """Sample skewness and raw kurtosis (Normal = 3.0) in pure NumPy."""
    n = len(x)
    if n <= 5:
        return 0.0, 3.0
    c = x - np.mean(x)
    m2 = float(np.mean(c ** 2))
    if m2 <= 1e-16:
        return 0.0, 3.0
    m3 = float(np.mean(c ** 3))
    m4 = float(np.mean(c ** 4))
    return float(m3 / (m2 ** 1.5)), float(m4 / (m2 ** 2))


def _rankdata_2d(mat: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Compute cross-sectional [0, 1] tie-averaged percentile ranks per row over valid entries."""
    t_len, n_len = mat.shape
    out = np.full((t_len, n_len), np.nan, dtype=np.float64)
    for t in range(t_len):
        v = valid_mask[t] & np.isfinite(mat[t])
        cnt = int(np.sum(v))
        if cnt < 2:
            continue
        ranks = _avg_ranks_1d(mat[t, v])
        out[t, v] = (ranks - 1.0) / (cnt - 1.0)
    return out


def preprocess_cross_section(
    raw_factor: np.ndarray,
    universe_mask: np.ndarray,
    neutralize_mode: NeutralizeMode = "ind_and_size",
    log_mktcap: Optional[np.ndarray] = None,
    industry_codes: Optional[np.ndarray] = None,
    mad_k: float = 5.0,
    min_stocks: int = 30,
) -> np.ndarray:
    """Per-date cross-sectional MAD winsorization -> optional OLS neutralization -> residual MAD -> Z-score."""
    if raw_factor.ndim != 2 or raw_factor.shape != universe_mask.shape:
        raise ValueError("raw_factor and universe_mask must share 2D shape [T, N].")
    if neutralize_mode in ("size_only", "ind_and_size") and log_mktcap is None:
        raise ValueError(f"log_mktcap required for neutralize_mode={neutralize_mode!r}.")
    if neutralize_mode == "ind_and_size" and industry_codes is None:
        raise ValueError("industry_codes required for neutralize_mode='ind_and_size'.")

    t_len, n_len = raw_factor.shape
    clean = np.full((t_len, n_len), np.nan, dtype=np.float64)

    for t in range(t_len):
        valid = universe_mask[t].astype(bool) & np.isfinite(raw_factor[t])
        if log_mktcap is not None and neutralize_mode != "none":
            valid &= np.isfinite(log_mktcap[t])
        if industry_codes is not None and neutralize_mode == "ind_and_size":
            ind_row = industry_codes[t] if industry_codes.ndim == 2 else industry_codes
            valid &= ind_row >= 0

        m = int(np.sum(valid))
        if m < min_stocks:
            continue

        vals = raw_factor[t, valid].astype(np.float64, copy=True)
        med = float(np.median(vals))
        mad = float(np.median(np.abs(vals - med)))
        if mad > 1e-12:
            bound = mad_k * 1.4826 * mad
            vals = np.clip(vals, med - bound, med + bound)

        if neutralize_mode != "none":
            cap_v = log_mktcap[t, valid].astype(np.float64)
            cap_z = (cap_v - np.mean(cap_v)) / max(float(np.std(cap_v)), 1e-8)
            if neutralize_mode == "size_only":
                y_til = vals - float(np.mean(vals))
                beta_c = float(np.dot(cap_z, y_til)) / (float(np.dot(cap_z, cap_z)) + 1e-6)
                vals = y_til - beta_c * cap_z
            else:
                ind_row = industry_codes[t] if industry_codes.ndim == 2 else industry_codes
                ind_v = ind_row[valid].astype(np.int64)
                uniq, inv = np.unique(ind_v, return_inverse=True)
                if len(uniq) > 1:
                    cnts = np.bincount(inv).astype(np.float64)
                    y_til = vals - (np.bincount(inv, weights=vals) / cnts)[inv]
                    x_til = cap_z - (np.bincount(inv, weights=cap_z) / cnts)[inv]
                    beta_c = float(np.dot(x_til, y_til)) / (float(np.dot(x_til, x_til)) + 1e-6)
                    vals = y_til - beta_c * x_til
                else:
                    y_til = vals - float(np.mean(vals))
                    beta_c = float(np.dot(cap_z, y_til)) / (float(np.dot(cap_z, cap_z)) + 1e-6)
                    vals = y_til - beta_c * cap_z
            res_med = float(np.median(vals))
            res_mad = float(np.median(np.abs(vals - res_med)))
            if res_mad > 1e-12:
                res_bound = mad_k * 1.4826 * res_mad
                vals = np.clip(vals, res_med - res_bound, res_med + res_bound)

        mu = float(np.mean(vals))
        sd = float(np.std(vals, ddof=1)) if m > 1 else 0.0
        clean[t, valid] = (vals - mu) / sd if sd > 1e-12 else 0.0

    return clean


def newey_west_tstat(series: np.ndarray, max_lags: int) -> float:
    """Newey-West HAC t-statistic for overlapping H-day IC / return series."""
    x = series[np.isfinite(series)]
    n = len(x)
    if n < max(10, max_lags + 2):
        return 0.0
    mu = float(np.mean(x))
    u = x - mu
    gamma0 = float(np.dot(u, u) / n)
    if gamma0 <= 1e-16:
        return 0.0
    l_max = max(0, min(int(max_lags), n - 2))
    hac_var = gamma0
    for lag in range(1, l_max + 1):
        weight = 1.0 - lag / (l_max + 1.0)
        hac_var += 2.0 * weight * float(np.dot(u[lag:], u[:-lag]) / n)
    se = np.sqrt(max(hac_var, 1e-16) / n)
    return float(mu / se)


def evaluate_factor_ic(
    factor: np.ndarray,
    fwd_returns: np.ndarray,
    universe_mask: np.ndarray,
    horizon_days: int = 5,
    regime_states: Optional[Sequence[str]] = None,
    min_stocks: int = 30,
) -> Dict[str, object]:
    """Compute daily cross-sectional Spearman RankIC, ICIR, NW t-stat, and regime slice."""
    if factor.shape != fwd_returns.shape or factor.shape != universe_mask.shape:
        raise ValueError("factor, fwd_returns, and universe_mask must have identical [T, N] shape.")

    t_len, _ = factor.shape
    valid_joint = universe_mask.astype(bool) & np.isfinite(factor) & np.isfinite(fwd_returns)
    f_rank = _rankdata_2d(factor, valid_joint)
    r_rank = _rankdata_2d(fwd_returns, valid_joint)

    daily_ic = np.full(t_len, np.nan, dtype=np.float64)
    for t in range(t_len):
        v = valid_joint[t]
        if int(np.sum(v)) < min_stocks:
            continue
        fr_c = f_rank[t, v] - np.mean(f_rank[t, v])
        rr_c = r_rank[t, v] - np.mean(r_rank[t, v])
        denom = float(np.sqrt(np.dot(fr_c, fr_c) * np.dot(rr_c, rr_c)))
        if denom > 1e-12:
            daily_ic[t] = float(np.dot(fr_c, rr_c) / denom)

    valid_ic = daily_ic[np.isfinite(daily_ic)]
    if len(valid_ic) == 0:
        return {
            "daily_ic": daily_ic, "valid_days": 0, "ic_mean": 0.0, "ic_std": 0.0,
            "icir": 0.0, "icir_ann": 0.0, "nw_t_stat": 0.0, "ic_pos_rate": 0.0, "regime_ic": {},
        }

    ic_mean = float(np.mean(valid_ic))
    ic_std = float(np.std(valid_ic, ddof=1)) if len(valid_ic) > 1 else 0.0
    icir = float(ic_mean / ic_std) if ic_std > 1e-12 else 0.0
    ann_scale = float(np.sqrt(242.0 / max(1, horizon_days)))
    nw_t = newey_west_tstat(daily_ic, max_lags=max(1, horizon_days - 1))
    pos_rate = float(np.mean(valid_ic > 0.0)) if ic_mean >= 0 else float(np.mean(valid_ic < 0.0))

    regime_ic: Dict[str, Dict[str, float]] = {}
    if regime_states is not None:
        if len(regime_states) != t_len:
            raise ValueError("regime_states length must equal T.")
        arr_reg = np.asarray(regime_states)
        for st in sorted(set(regime_states)):
            sub = daily_ic[(arr_reg == st) & np.isfinite(daily_ic)]
            if len(sub) >= 5:
                s_mean = float(np.mean(sub))
                s_std = float(np.std(sub, ddof=1)) if len(sub) > 1 else 0.0
                regime_ic[str(st)] = {
                    "days": int(len(sub)),
                    "ic_mean": round(s_mean, 5),
                    "icir": round(float(s_mean / s_std) if s_std > 1e-12 else 0.0, 4),
                }

    return {
        "daily_ic": daily_ic,
        "valid_days": int(len(valid_ic)),
        "ic_mean": ic_mean,
        "ic_std": ic_std,
        "icir": icir,
        "icir_ann": icir * ann_scale,
        "nw_t_stat": nw_t,
        "ic_pos_rate": pos_rate,
        "regime_ic": regime_ic,
    }


def simulate_quantile_backtest(
    signal: np.ndarray,
    open_prices: np.ndarray,
    universe_mask: np.ndarray,
    can_buy_open: np.ndarray,
    can_sell_open: np.ndarray,
    benchmark_open: Optional[np.ndarray] = None,
    horizon_days: int = 5,
    n_quantiles: int = 5,
    cost: CostConfig = CostConfig(),
    active_regime_mask: Optional[np.ndarray] = None,
    min_stocks: int = 30,
) -> Dict[str, object]:
    """True buy-and-hold staggered H-cohort A-share T+1 open-to-open 5-quantile backtest."""
    t_len, n_len = signal.shape
    if open_prices.shape != (t_len, n_len):
        raise ValueError("open_prices must have shape [T, N].")
    if horizon_days < 1 or t_len <= horizon_days + 2:
        raise ValueError("Insufficient time length T for given horizon_days.")

    oo_ret = np.zeros((t_len - 1, n_len), dtype=np.float64)
    vp = (open_prices[:-1] > 0) & (open_prices[1:] > 0) & np.isfinite(open_prices[:-1]) & np.isfinite(open_prices[1:])
    oo_ret[vp] = open_prices[1:][vp] / open_prices[:-1][vp] - 1.0

    if benchmark_open is not None:
        if len(benchmark_open) != t_len:
            raise ValueError("benchmark_open length must equal T.")
        bench_oo = np.zeros(t_len - 1, dtype=np.float64)
        vp_b = (benchmark_open[:-1] > 0) & (benchmark_open[1:] > 0)
        bench_oo[vp_b] = benchmark_open[1:][vp_b] / benchmark_open[:-1][vp_b] - 1.0
    else:
        bench_oo = np.zeros(t_len - 1, dtype=np.float64)
        for u in range(t_len - 1):
            m_u = universe_mask[u] & vp[u]
            if np.any(m_u):
                bench_oo[u] = float(np.mean(oo_ret[u, m_u]))

    cohorts = np.zeros((n_quantiles, horizon_days, n_len), dtype=np.float64)
    q_daily_net = np.zeros((n_quantiles, t_len - 1), dtype=np.float64)
    top_daily_turnover = np.zeros(t_len - 1, dtype=np.float64)
    top_invested_share = np.zeros(t_len - 1, dtype=np.float64)

    blocked_buys = desired_buys = delayed_sells = desired_sells = 0

    for u in range(1, t_len - 1):
        sig_day = u - 1
        cohort_slot = u % horizon_days
        gate_on = True if active_regime_mask is None else bool(active_regime_mask[sig_day])

        valid_sig = universe_mask[sig_day].astype(bool) & np.isfinite(signal[sig_day]) & (open_prices[u] > 0)
        ranks = np.full(n_len, np.nan)
        m_valid = int(np.sum(valid_sig))
        if gate_on and m_valid >= min_stocks:
            order = np.argsort(signal[sig_day, valid_sig], kind="mergesort")
            ord_ranks = np.empty(m_valid, dtype=np.float64)
            ord_ranks[order] = np.arange(m_valid, dtype=np.float64) / m_valid
            ranks[valid_sig] = ord_ranks

        for q in range(n_quantiles):
            old_w = cohorts[q, cohort_slot].copy()
            new_w = np.zeros(n_len, dtype=np.float64)

            held_idx = np.flatnonzero(old_w > 1e-12)
            locked_mask = held_idx[~can_sell_open[u, held_idx].astype(bool)]
            if q == n_quantiles - 1:
                desired_sells += len(held_idx)
                delayed_sells += len(locked_mask)
            if len(locked_mask) > 0:
                new_w[locked_mask] = old_w[locked_mask]
            locked_weight = float(np.sum(new_w))
            avail_capital = max(0.0, 1.0 - locked_weight)

            if avail_capital > 1e-9 and np.any(np.isfinite(ranks)):
                lo, hi = q / n_quantiles, (q + 1) / n_quantiles
                in_b = np.isfinite(ranks) & (ranks >= lo) & (ranks < hi if q < n_quantiles - 1 else ranks <= 1.0)
                cand_idx = np.flatnonzero(in_b)
                tradable_cand = cand_idx[can_buy_open[u, cand_idx].astype(bool)]
                if q == n_quantiles - 1:
                    desired_buys += len(cand_idx)
                    blocked_buys += len(cand_idx) - len(tradable_cand)
                if len(tradable_cand) > 0:
                    new_w[tradable_cand] += avail_capital / len(tradable_cand)

            delta = new_w - old_w
            buy_turn = float(np.sum(np.maximum(delta, 0.0)))
            sell_turn = float(np.sum(np.maximum(-delta, 0.0)))
            cohort_fee = buy_turn * cost.buy_rate + sell_turn * cost.sell_rate
            cohorts[q, cohort_slot] = new_w

            book_w = np.mean(cohorts[q], axis=0)
            gross_r = float(np.dot(book_w, oo_ret[u]))
            q_daily_net[q, u] = gross_r - cohort_fee / horizon_days

            if q == n_quantiles - 1:
                top_daily_turnover[u] = 0.5 * (buy_turn + sell_turn) / horizon_days
                top_invested_share[u] = float(np.sum(book_w))

            for c in range(horizon_days):
                cw = cohorts[q, c]
                c_sum = float(np.sum(cw))
                if c_sum > 1e-12:
                    cash_w = max(0.0, 1.0 - c_sum)
                    grown = cw * (1.0 + oo_ret[u])
                    denom = cash_w + float(np.sum(grown))
                    if denom > 1e-12:
                        cohorts[q, c] = grown / denom

    ev = slice(1, t_len - 1)
    q_navs = np.cumprod(1.0 + q_daily_net[:, ev], axis=1)
    bench_r = bench_oo[ev]
    bench_nav = np.cumprod(1.0 + bench_r)

    top_net_r = q_daily_net[-1, ev]
    bot_net_r = q_daily_net[0, ev]
    inv_share = top_invested_share[ev]
    excess_r = top_net_r - inv_share * bench_r
    full_vs_bench_r = top_net_r - bench_r

    n_days = max(1, len(top_net_r))
    ann_factor = 242.0 / n_days
    excess_nav = np.cumprod(1.0 + excess_r)
    ann_excess = float(excess_nav[-1] ** ann_factor - 1.0) if excess_nav[-1] > 0 else -1.0
    ann_top_net = float(q_navs[-1, -1] ** ann_factor - 1.0) if q_navs[-1, -1] > 0 else -1.0

    ex_std = float(np.std(excess_r, ddof=1)) if n_days > 2 else 0.0
    excess_sharpe = float(np.mean(excess_r) / ex_std * np.sqrt(242.0)) if ex_std > 1e-12 else 0.0

    peaks = np.maximum.accumulate(np.insert(excess_nav, 0, 1.0))[1:]
    max_dd = float(np.min(excess_nav / peaks - 1.0)) if len(excess_nav) else 0.0

    q_term = q_navs[:, -1] - 1.0
    monotonicity = _spearman_1d(np.arange(n_quantiles, dtype=np.float64), q_term)
    skew_val, kurt_raw = _moments_skew_kurt(excess_r) if ex_std > 1e-12 else (0.0, 3.0)

    return {
        "q_navs": q_navs,
        "bench_nav": bench_nav,
        "excess_nav": excess_nav,
        "excess_daily_returns": excess_r,
        "full_vs_bench_daily_returns": full_vs_bench_r,
        "ls_spread_daily_returns": top_net_r - bot_net_r,
        "q_terminal_returns": [round(float(x), 5) for x in q_term],
        "ann_top_net_return": ann_top_net,
        "ann_excess_return": ann_excess,
        "excess_sharpe": excess_sharpe,
        "excess_max_dd": max_dd,
        "monotonicity": monotonicity,
        "one_way_daily_turnover": float(np.mean(top_daily_turnover[ev])),
        "ann_one_way_turnover": float(np.mean(top_daily_turnover[ev]) * 242.0),
        "skewness": skew_val,
        "raw_kurtosis": kurt_raw,
        "tradability_audit": {
            "blocked_buy_ratio": round(blocked_buys / max(1, desired_buys), 4),
            "delayed_sell_ratio": round(delayed_sells / max(1, desired_sells), 4),
            "avg_invested_share": round(float(np.mean(inv_share)), 4),
            "cost_round_trip_bps": cost.round_trip_bps,
        },
    }


def combine_factors(
    factors: Dict[str, np.ndarray],
    universe_mask: np.ndarray,
    mode: CombineMode = "equal",
    fwd_returns_for_icir: Optional[np.ndarray] = None,
    horizon_days: int = 5,
    min_train_days: int = 60,
    custom_weights: Optional[Dict[str, float]] = None,
) -> Tuple[np.ndarray, Dict[str, float]]:
    """Combine clean 2D factor matrices with strict purge_lag >= H + 1 anti-lookahead."""
    if not factors:
        raise ValueError("factors dict cannot be empty.")
    names = list(factors.keys())
    if len({factors[k].shape for k in names}) != 1:
        raise ValueError("All factor arrays must share identical [T, N] shape.")
    t_len, n_len = factors[names[0]].shape

    if custom_weights is not None:
        w_vec = np.array([float(custom_weights.get(k, 0.0)) for k in names], dtype=np.float64)
        w_vec = w_vec / (float(np.sum(np.abs(w_vec))) or 1.0)
        stack = np.stack([factors[k] for k in names], axis=0)
        valid_any = np.any(np.isfinite(stack), axis=0) & universe_mask.astype(bool)
        comp = np.tensordot(w_vec, np.where(np.isfinite(stack), stack, 0.0), axes=([0], [0]))
        comp[~valid_any] = np.nan
        return comp, {k: round(float(w), 4) for k, w in zip(names, w_vec)}

    if mode in ("equal", "rank_average"):
        mats = (
            [_rankdata_2d(factors[k], universe_mask.astype(bool)) for k in names]
            if mode == "rank_average"
            else [factors[k] for k in names]
        )
        stack = np.stack(mats, axis=0)
        fin = np.isfinite(stack)
        cnt = np.sum(fin, axis=0)
        comp = np.full((t_len, n_len), np.nan, dtype=np.float64)
        has_any = cnt > 0
        if np.any(has_any):
            comp[has_any] = np.sum(np.where(fin, stack, 0.0), axis=0)[has_any] / cnt[has_any]
        comp[~universe_mask.astype(bool)] = np.nan
        w_eq = round(1.0 / len(names), 4)
        return comp, {k: w_eq for k in names}

    if mode == "icir_weighted":
        if fwd_returns_for_icir is None:
            raise ValueError("fwd_returns_for_icir required for mode='icir_weighted'.")
        ic_mat = np.column_stack([
            evaluate_factor_ic(factors[k], fwd_returns_for_icir, universe_mask, horizon_days=horizon_days)["daily_ic"]
            for k in names
        ])
        stack = np.stack([factors[k] for k in names], axis=0)
        comp = np.full((t_len, n_len), np.nan, dtype=np.float64)
        last_w = np.ones(len(names), dtype=np.float64) / len(names)
        purge_lag = horizon_days + 1

        for t in range(t_len):
            cutoff = t - purge_lag
            if cutoff >= min_train_days:
                hist = ic_mat[: cutoff + 1]
                w_raw = np.zeros(len(names), dtype=np.float64)
                for j in range(len(names)):
                    col = hist[:, j][np.isfinite(hist[:, j])]
                    if len(col) >= 20:
                        sd = float(np.std(col, ddof=1))
                        w_raw[j] = float(np.mean(col) / sd) if sd > 1e-12 else 0.0
                norm = float(np.sum(np.abs(w_raw)))
                if norm > 1e-9:
                    last_w = w_raw / norm

            row_vals = stack[:, t, :]
            valid_any = np.any(np.isfinite(row_vals), axis=0) & universe_mask[t].astype(bool)
            row_comp = last_w @ np.where(np.isfinite(row_vals), row_vals, 0.0)
            row_comp[~valid_any] = np.nan
            comp[t] = row_comp

        return comp, {k: round(float(w), 4) for k, w in zip(names, last_w)}

    raise ValueError(f"Unsupported combine mode: {mode!r}")


def check_zoo_redundancy(
    candidate: np.ndarray,
    zoo: Dict[str, np.ndarray],
    universe_mask: np.ndarray,
    max_corr: float = 0.70,
    min_stocks: int = 30,
) -> Dict[str, object]:
    """Compute mean daily cross-sectional Spearman correlation against admitted factor zoo."""
    corrs: Dict[str, float] = {}
    t_len, _ = candidate.shape
    for name, ref in zoo.items():
        if ref.shape != candidate.shape:
            continue
        joint = universe_mask.astype(bool) & np.isfinite(candidate) & np.isfinite(ref)
        c_rank = _rankdata_2d(candidate, joint)
        r_rank = _rankdata_2d(ref, joint)
        daily_r = []
        for t in range(t_len):
            v = joint[t]
            if int(np.sum(v)) < min_stocks:
                continue
            a = c_rank[t, v] - np.mean(c_rank[t, v])
            b = r_rank[t, v] - np.mean(r_rank[t, v])
            den = float(np.sqrt(np.dot(a, a) * np.dot(b, b)))
            if den > 1e-12:
                daily_r.append(float(np.dot(a, b) / den))
        corrs[name] = round(float(np.mean(daily_r)), 4) if daily_r else 0.0

    worst_name = max(corrs, key=lambda k: abs(corrs[k])) if corrs else None
    worst_abs = abs(corrs[worst_name]) if worst_name is not None else 0.0
    return {
        "passed": bool(worst_abs < max_corr),
        "max_abs_corr": round(worst_abs, 4),
        "conflict_factor": worst_name if worst_abs >= max_corr else None,
        "correlations": corrs,
    }

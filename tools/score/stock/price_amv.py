# -*- coding: utf-8 -*-
"""量价/黄白线/AMV去偏残差/冷静分与 Stock-DNA R3 综合计算（profile 面板源适配）"""
from __future__ import annotations

import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .mainline import load_board_10d_returns, load_board_daily_pct_20d
from .paths import _load_kline_panel_ro, _load_prod_panel, _load_ywl_fn, log, ro
from .primitives import compute_cs_ols_neg_resid_pct_rank_by_mcap, compute_dim_calm_v7_by_mcap, pct_rank
from .stock_features import compute_single_stock_v3_features

def compute_price_amv_dims(
    uni: pd.DataFrame, ml_df: pd.DataFrame, asof: str, cfg: Dict[str, Any]
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """计算黄白线趋势、去偏 AMV 筹码健康、单边防过热冷静、硬红灯与零权重标签。"""

    codes_ts = uni["ts_code"].tolist()
    code6_list = uni["code6"].tolist()
    sec_map = dict(zip(uni["code6"], uni["sector_code"]))
    t0 = time.time()

    v6_cfg = (cfg or {}).get("v6") or DEFAULT_CONFIG["v6"]
    lookback_days = int(v6_cfg.get("kline_lookback_days", KLINE_LOOKBACK_DAYS))
    p02_cool_days = int(v6_cfg.get("p02_s1_cool_days", 15))
    p02_s2_cool_days = int(v6_cfg.get("p02_s2_cool_days", 10))
    zg_cfg_p = (cfg or {}).get("zg_v4") or DEFAULT_CONFIG["zg_v4"]
    cent_pstd_10cm = float(zg_cfg_p.get("centipede_pstd_10cm", 2.0))
    cent_pstd_20cm = float(zg_cfg_p.get("centipede_pstd_20cm", 3.2))

    conn_tr = ro(DB_TRACK)
    try:
        cal = [
            r[0]
            for r in conn_tr.execute(
                "SELECT DISTINCT trade_date FROM kline WHERE ts_code='000001.SZ' "
                "AND trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
                (asof.replace("-", ""), lookback_days),
            )
        ]
    finally:
        conn_tr.close()
    if not cal:
        return pd.DataFrame(index=pd.Index(code6_list, name="code6")), {"error": "no kline"}
    cal = sorted(cal)
    start_ymd, end_ymd = cal[0], cal[-1]
    stale_cut = cal[-STALE_BARS] if len(cal) >= STALE_BARS else cal[0]

    panel = (
        _load_prod_panel(start_ymd, end_ymd, codes_ts)
        if _paths.PROFILE == "production"
        else _load_kline_panel_ro(DB_TRACK, start_ymd, end_ymd, codes_ts)
    )
    log("get_panel %d 只 / %d 行 / %.1fs" % (len(codes_ts), len(panel), time.time() - t0))

    # 读取 stock_amv（5 日变化用于现网 v6；20 日份额对数变化用于 ortho_v7 影子列）+ 板块 10 日涨幅（仅 pct 累乘）
    c_amv = ro(DB_AMV)
    try:
        dt_cols = {r[1] for r in c_amv.execute("PRAGMA table_info(daily_total)").fetchall()}
        tot_col = "total" if "total" in dt_cols else ("total_amv" if "total_amv" in dt_cols else "NULL")
        amv_tot_rows = c_amv.execute(
            f"SELECT date, {tot_col} FROM daily_total WHERE date <= ? ORDER BY date DESC LIMIT 25",
            (asof,),
        ).fetchall()
        amv_dates = [str(r[0]) for r in amv_tot_rows]
        d0_iso = amv_dates[0] if amv_dates else asof
        d5_iso = amv_dates[min(5, len(amv_dates) - 1)] if amv_dates else asof
        tot0 = float(amv_tot_rows[0][1]) if (amv_tot_rows and amv_tot_rows[0][1] is not None) else 0.0
        d20_iso = amv_dates[20] if len(amv_dates) > 20 else ""
        tot20 = float(amv_tot_rows[20][1]) if (len(amv_tot_rows) > 20 and amv_tot_rows[20][1] is not None) else 0.0
        samv_cur = dict(c_amv.execute("SELECT stock, amv FROM stock_amv WHERE date = ?", (d0_iso,)).fetchall())
        samv_prev = dict(c_amv.execute("SELECT stock, amv FROM stock_amv WHERE date = ?", (d5_iso,)).fetchall())
        samv_prev20 = (
            dict(c_amv.execute("SELECT stock, amv FROM stock_amv WHERE date = ?", (d20_iso,)).fetchall())
            if d20_iso
            else {}
        )
    finally:
        c_amv.close()

    board_ret10, all_ret10 = load_board_10d_returns(asof)
    board_daily_20d = load_board_daily_pct_20d(asof, lookback=25)
    ywl_fn = _load_ywl_fn()
    amv_ols = cfg.get("amv_ols") or DEFAULT_CONFIG["amv_ols"]
    ols_a, ols_b = float(amv_ols["a"]), float(amv_ols["b"])

    rows_dict: Dict[str, Dict[str, Any]] = {}
    for ts_code, grp in panel.groupby("ts_code", sort=False):
        c6 = ts_code.split(".")[0]
        dates = grp["trade_date"].tolist()
        if not dates or dates[-1] < stale_cut:
            rows_dict[c6] = {"valid_bars": False}
            continue
        fsh_col = grp["float_shares"].to_numpy(dtype=np.float64) if "float_shares" in grp.columns else None
        craw_col = grp["close_raw"].to_numpy(dtype=np.float64) if "close_raw" in grp.columns else None
        amt_col = grp["amount"].to_numpy(dtype=np.float64) if "amount" in grp.columns else None
        p_code_for_f18 = sec_map.get(c6, "")
        sec_pct_map = board_daily_20d.get(p_code_for_f18) or {}
        rec = compute_single_stock_v3_features(
            grp["open"].to_numpy(dtype=np.float64),
            grp["high"].to_numpy(dtype=np.float64),
            grp["low"].to_numpy(dtype=np.float64),
            grp["close"].to_numpy(dtype=np.float64),
            grp["vol"].to_numpy(dtype=np.float64),
            ywl_fn=ywl_fn,
            fsh=fsh_col,
            c_raw=craw_col,
            dates=dates,
            sec_pct_by_date=sec_pct_map,
            code6=c6,
            p02_cool_days=p02_cool_days,
            p02_s2_cool_days=p02_s2_cool_days,
            centipede_pstd_10cm=cent_pstd_10cm,
            centipede_pstd_20cm=cent_pstd_20cm,
            amt=amt_col,
        )
        # 去偏 AMV 残差（IS 冻结 OLS）
        a1, a0 = samv_cur.get(c6), samv_prev.get(c6)
        r5 = rec.get("ret_5d", np.nan)
        if a1 and a0 and a0 > 0 and np.isfinite(r5):
            amv_5d = (float(a1) / float(a0) - 1.0) * 100.0
            rec["neg_amv_resid"] = -(amv_5d - (ols_a + ols_b * r5))
        else:
            rec["neg_amv_resid"] = np.nan
        # ortho_v7 影子列专用：20 日全市场份额对数变化（严格因果）
        a20 = samv_prev20.get(c6) if d20_iso else None
        if a1 and a20 and float(a1) > 0.0 and float(a20) > 0.0 and tot0 > 0.0 and tot20 > 0.0:
            rec["amv_log20"] = float(np.log((float(a1) / tot0) / (float(a20) / tot20)))
        else:
            rec["amv_log20"] = np.nan

        # SR3b 弱板块孤立暴涨（与 ablation.py L1985-1993 对齐）
        bg = str(ml_df.at[c6, "mainline_grade"]) if c6 in ml_df.index else "D"
        b_code = str(ml_df.at[c6, "best_ml_code"]) if c6 in ml_df.index else sec_map.get(c6, "")
        p_code = sec_map.get(c6, "")
        sec_r10 = board_ret10.get(b_code if bg in ("S", "A", "B") else p_code, np.nan)
        r10 = rec.get("ret_10d", np.nan)
        if np.isfinite(sec_r10) and np.isfinite(r10):
            sec_ex_all = sec_r10 - all_ret10
            ex_sec10 = r10 - sec_r10
            sec_weak = (bg == "C") or (sec_ex_all <= -2.0)
            rec["sr3b_iso_spike"] = bool(sec_weak and ex_sec10 >= 5.0 and rec["above_ma20"] and r10 > 15.0)
        else:
            rec["sr3b_iso_spike"] = False

        rows_dict[c6] = rec

    df = pd.DataFrame.from_dict(rows_dict, orient="index").reindex(code6_list)
    df.index.name = "code6"
    df["valid_bars"] = df["valid_bars"].fillna(False).astype(bool)

    # 仅在有效沪深 A 上做当日横截面百分位（dim_amv_health）
    valid_mask = df["valid_bars"]
    amv_ser = df["neg_amv_resid"].where(valid_mask)
    df["dim_amv_health"] = pct_rank(amv_ser)

    # 单边过热冷静分（bias_atr <= 0 恒 100，仅 bias_atr > 0 线性扣分）
    ba = pd.to_numeric(df["bias_atr_w"], errors="coerce")
    df["dim_pos_calm"] = np.where(
        valid_mask & np.isfinite(ba),
        100.0 * (1.0 - np.clip(ba / 3.0, 0.0, 1.0)),
        np.nan,
    )

    # 白线乖离软扣 M2a
    bs = cfg.get("bias_soft") or DEFAULT_CONFIG["bias_soft"]
    lo_b, hi_b, max_pen = float(bs["lo"]), float(bs["hi"]), float(bs["max_pen"])
    bw = pd.to_numeric(df["bias_w"], errors="coerce")
    df["delta_bias"] = np.where(
        np.isfinite(bw),
        max_pen * np.clip((bw - lo_b) / max(1e-6, hi_b - lo_b), 0.0, 1.0),
        0.0,
    )

    # ortho_v7 影子支柱：分市值档当日截面 OLS AMV + 分市值档正交冷静分（绝不改动 v6 原列）
    ortho_cfg = v6_cfg.get("ortho_v7") or DEFAULT_CONFIG["v6"]["ortho_v7"]
    min_n_mcap = int(ortho_cfg.get("mcap_group_min_n", 15))
    mcap_ser = (
        pd.to_numeric(df["mcap_tier"], errors="coerce").fillna(MCAP_TIER_SMALL).astype(int)
        if "mcap_tier" in df.columns
        else pd.Series(MCAP_TIER_SMALL, index=df.index, dtype="int64")
    )
    mcap_valid_ser = (
        pd.to_numeric(df["mcap_yi"], errors="coerce").gt(0.0)
        if "mcap_yi" in df.columns
        else pd.Series(True, index=df.index, dtype=bool)
    )
    amv20_ser = pd.to_numeric(df["amv_log20"], errors="coerce") if "amv_log20" in df.columns else pd.Series(np.nan, index=df.index)
    ret20_ser = pd.to_numeric(df["ret_20d"], errors="coerce") if "ret_20d" in df.columns else pd.Series(np.nan, index=df.index)
    df["dim_amv_cs_ols20_mcap"] = compute_cs_ols_neg_resid_pct_rank_by_mcap(
        amv20_ser, ret20_ser, valid_mask, mcap_ser, min_n=min_n_mcap, mcap_valid=mcap_valid_ser, winsor=True
    )
    _, df["dim_calm_v7_mcap"] = compute_dim_calm_v7_by_mcap(
        df["dim_pos_calm"],
        df["delta_bias"],
        valid_mask,
        mcap_ser,
        alpha=float(ortho_cfg.get("calm_alpha", 0.45)),
        min_n=min_n_mcap,
        mcap_valid=mcap_valid_ser,
        rank_method="max",
        clean_fallback=True,
    )

    # Stock-DNA R3（复用已拉取的 350d panel，零额外 DB 查询；仅附加只读列，绝不改打分）
    t_dna = time.time()
    from .. import stock_dna_core  # noqa: E402

    dna_dates = sorted(panel["trade_date"].astype(str).unique().tolist()) if len(panel) else []
    T_dna, S_dna = len(dna_dates), len(code6_list)
    if T_dna > 0 and S_dna > 0:
        d_map_dna = {d: i for i, d in enumerate(dna_dates)}
        s_map_dna = {c: i for i, c in enumerate(code6_list)}
        c6_ser = panel["ts_code"].astype(str).str.slice(0, 6)
        s_idx_arr = c6_ser.map(s_map_dna)
        t_idx_arr = panel["trade_date"].astype(str).map(d_map_dna)
        ok_p = s_idx_arr.notna() & t_idx_arr.notna()
        ti_p = t_idx_arr[ok_p].to_numpy(dtype=np.int32)
        si_p = s_idx_arr[ok_p].to_numpy(dtype=np.int32)
        p_ok = panel.loc[ok_p]

        O_g = np.full((T_dna, S_dna), np.nan, dtype=np.float32)
        H_g = np.full((T_dna, S_dna), np.nan, dtype=np.float32)
        L_g = np.full((T_dna, S_dna), np.nan, dtype=np.float32)
        C_g = np.full((T_dna, S_dna), np.nan, dtype=np.float32)
        V_g = np.full((T_dna, S_dna), np.nan, dtype=np.float32)
        O_g[ti_p, si_p] = p_ok["open"].to_numpy(dtype=np.float32)
        H_g[ti_p, si_p] = p_ok["high"].to_numpy(dtype=np.float32)
        L_g[ti_p, si_p] = p_ok["low"].to_numpy(dtype=np.float32)
        C_g[ti_p, si_p] = p_ok["close"].to_numpy(dtype=np.float32)
        V_g[ti_p, si_p] = p_ok["vol"].to_numpy(dtype=np.float32)

        sec_codes_uniq = sorted({str(sec_map.get(c) or "") for c in code6_list if sec_map.get(c)})
        sec_to_id = {sc: i for i, sc in enumerate(sec_codes_uniq)}
        l2_id_arr = np.array(
            [sec_to_id.get(str(sec_map.get(c) or ""), -1) for c in code6_list],
            dtype=np.int32,
        )
        dna_res = stock_dna_core.compute_dna_r3(
            O_g,
            H_g,
            L_g,
            C_g,
            V_g,
            l2_id_arr,
            dates=dna_dates,
            codes=code6_list,
            valid_stocks=valid_mask.to_numpy(dtype=bool),
            min_bars=MIN_BARS,
            event_lookback=260,
        )
        dna_df = pd.DataFrame.from_dict(dna_res["summary"], orient="index").reindex(code6_list)
        for col_dna in dna_df.columns:
            df[col_dna] = dna_df[col_dna]
        dna_payload = {
            "ver": dna_res["ver"],
            "mkt_ctx": dna_res["mkt_ctx"],
            "events": dna_res["events"],
        }
        log("stock_dna_core R3 %d 只 / %.2fs" % (S_dna, time.time() - t_dna))
    else:
        dna_payload = {
            "ver": stock_dna_core.DNA_VER,
            "mkt_ctx": {
                "dates": [],
                "mkt_ret1": [],
                "mkt_ret5": [],
                "mkt_gb": [],
                "mkt_fade_share": [],
                "mkt_fy_share": [],
            },
            "events": {},
        }

    meta = {
        "kline_last": f"{end_ymd[:4]}-{end_ymd[4:6]}-{end_ymd[6:8]}",
        "n_rows": int(len(panel)),
        "n_valid": int(valid_mask.sum()),
        "n_amv_health": int(df["dim_amv_health"].notna().sum()),
        "n_amv_cs_ols20_mcap": int(df["dim_amv_cs_ols20_mcap"].notna().sum()),
        "dna_payload": dna_payload,
    }
    return df, meta

from . import paths as _paths
_paths.register_module(sys.modules[__name__])

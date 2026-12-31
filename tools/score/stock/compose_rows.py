# -*- coding: utf-8 -*-
"""compose 逐股汇总循环阶段（原主循环原序完整封装）"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .primitives import is_st_name
from .row_scores import assign_grade_v4, compute_v5_row_scores

def _compose_rows_loop(
    action_tags, advisory_flags_col, amt_c_cap, amt_warn, c_mode,
    cap_counts, caps, cfg, codes, dbl_mode,
    df_mode, final_scores, grade_a_bull_gate, grades_col, inner_raw,
    is_st_col, left_side_high_col, ml_df, n_dims_arr, names,
    ortho_full_raw, ortho_grades, ortho_inner_raw, ortho_inner_scores, ortho_scores,
    p02_cap_o, pf_df, pos_tags, px_c_cap, px_d_cap,
    px_warn, q_raw, q_scores, reasons_col, risk_flags_col,
    rs_in_sec, st_cap_en, t10d_cap, t1d_cap, t1d_warn,
    th, total_raw, trap_mode, turn_mode, v5_enabled,
    v5_f14_left_col, v5_quick_tags_col, v5_sec_pinch, v5_sec_scores, v5_sec_tags,
    v5_strat_scores, v5_strat_tags, v6_clean_grades, v6_clean_scores, v6_new5_cap_val,
    v6_new5_capped_cnt, v6_new5_soft_cap, valid_bars, zg_flags_col,
):
    """逐股汇总阶段：原主循环原序执行，累计各评级/标签/策略分/盖帽结果列表"""

    for idx_i, c in enumerate(codes):
        sc_val = float(total_raw[idx_i])
        st_flag = is_st_name(names.get(c, ""))
        is_st_col.append(st_flag)
        brk = bool(ml_df.at[c, "broken_cap"])
        m2b = bool(pf_df.at[c, "m2b_bias18"]) if pd.notna(pf_df.at[c, "m2b_bias18"]) else False
        m3a = bool(pf_df.at[c, "m3a_highpos"]) if pd.notna(pf_df.at[c, "m3a_highpos"]) else False
        f4c = bool(pf_df.at[c, "f4c_stall3d"]) if pd.notna(pf_df.at[c, "f4c_stall3d"]) else False
        sr3b = bool(pf_df.at[c, "sr3b_iso_spike"]) if pd.notna(pf_df.at[c, "sr3b_iso_spike"]) else False
        low_d = bool(n_dims_arr[idx_i] < 3)

        is_cent = bool(pf_df.at[c, "is_centipede"]) if pd.notna(pf_df.at[c, "is_centipede"]) else False
        is_df = bool(pf_df.at[c, "is_dead_fish"]) if pd.notna(pf_df.at[c, "is_dead_fish"]) else False
        lvt = bool(pf_df.at[c, "is_low_vol_trend"]) if ("is_low_vol_trend" in pf_df.columns and pd.notna(pf_df.at[c, "is_low_vol_trend"])) else False
        is_y34_3d = bool(pf_df.at[c, "is_34_yin_trap_3d"]) if pd.notna(pf_df.at[c, "is_34_yin_trap_3d"]) else False
        is_f17_3d = bool(pf_df.at[c, "f17_34_yin_locked_3d"]) if ("f17_34_yin_locked_3d" in pf_df.columns and pd.notna(pf_df.at[c, "f17_34_yin_locked_3d"])) else False
        is_s1_3d = bool(pf_df.at[c, "is_s1_top_bear_3d"]) if pd.notna(pf_df.at[c, "is_s1_top_bear_3d"]) else False
        is_s1_5d = bool(pf_df.at[c, "is_s1_top_bear_5d"]) if pd.notna(pf_df.at[c, "is_s1_top_bear_5d"]) else False
        t10_ok = bool(pf_df.at[c, "turn_ok_38"]) if pd.notna(pf_df.at[c, "turn_ok_38"]) else True
        ty3_ok = bool(pf_df.at[c, "turn_yang3_ok"]) if pd.notna(pf_df.at[c, "turn_yang3_ok"]) else True
        nd60 = bool(pf_df.at[c, "not_doubled_60d"]) if pd.notna(pf_df.at[c, "not_doubled_60d"]) else True
        dbl60 = not nd60
        if is_y34_3d and valid_bars[idx_i]:
            cap_counts["yin34_broad_3d"] += 1

        cap649_rsn: List[str] = []
        cap699_rsn: List[str] = []
        cap779_rsn: List[str] = []
        st_cap_hit = bool(st_cap_en and st_flag)
        if st_cap_hit and valid_bars[idx_i]:
            cap_counts["st"] += 1
        if m2b:
            cap649_rsn.append("白线乖离>18%")
            if valid_bars[idx_i]:
                cap_counts["m2b_bias18"] += 1
        if m3a:
            cap649_rsn.append("ZG高位红线")
            if valid_bars[idx_i]:
                cap_counts["m3a_highpos"] += 1
        if f4c:
            cap649_rsn.append("高位放量滞涨")
            if valid_bars[idx_i]:
                cap_counts["f4c_stall3d"] += 1
        if sr3b:
            cap649_rsn.append("弱板孤立暴涨")
            if valid_bars[idx_i]:
                cap_counts["sr3b_iso_spike"] += 1
        if low_d:
            cap649_rsn.append("有效维<3")
            if valid_bars[idx_i]:
                cap_counts["low_dims"] += 1
        if brk and valid_bars[idx_i]:
            cap_counts["broken"] += 1

        # v4 Z 哥新增闸门（接入惯犯型蜈蚣拆分：高位蜈蚣出货 / 蜈蚣做T）
        is_cent_habit = bool(pf_df.at[c, "is_centipede_habit"]) if ("is_centipede_habit" in pf_df.columns and pd.notna(pf_df.at[c, "is_centipede_habit"])) else False
        is_cent_eff = bool(is_cent or is_cent_habit)
        cent_lbl = str(pf_df.at[c, "centipede_label"]) if ("centipede_label" in pf_df.columns and pd.notna(pf_df.at[c, "centipede_label"]) and str(pf_df.at[c, "centipede_label"])) else "蜈蚣图"
        cent_cap = bool(c_mode == "cap649" and is_cent_eff)
        if cent_cap:
            cap649_rsn.append(cent_lbl)
            if valid_bars[idx_i]:
                cap_counts["centipede"] += 1

        trap_cap = False
        active_yin34 = False
        if trap_mode == "f17_locked3d_649":
            if is_f17_3d:
                cap649_rsn.append("突破口3/4阴量假突破")
                trap_cap = True
                active_yin34 = True
                if valid_bars[idx_i]:
                    cap_counts["yin34_3d"] += 1
            if is_s1_3d:
                cap649_rsn.append("高位放量长阴")
                trap_cap = True
                if valid_bars[idx_i]:
                    cap_counts["s1_bear"] += 1
        elif trap_mode == "union3d_649":
            if is_y34_3d:
                cap649_rsn.append("3/4阴量假突破")
                trap_cap = True
                active_yin34 = True
                if valid_bars[idx_i]:
                    cap_counts["yin34_3d"] += 1
            if is_s1_3d:
                cap649_rsn.append("高位放量长阴")
                trap_cap = True
                if valid_bars[idx_i]:
                    cap_counts["s1_bear"] += 1
        elif trap_mode == "s1_5d_649" and is_s1_5d:
            cap649_rsn.append("高位放量长阴")
            trap_cap = True
            if valid_bars[idx_i]:
                cap_counts["s1_bear"] += 1

        dbl_cap = bool(dbl_mode == "cap649" and dbl60)
        if dbl_cap:
            cap649_rsn.append("60日翻倍高位")
            if valid_bars[idx_i]:
                cap_counts["doubled_60d"] += 1

        if df_mode == "cap699" and is_df:
            cap699_rsn.append("低波稳爬（低弹性）" if lvt else "低波死鱼")
            if valid_bars[idx_i]:
                cap_counts["dead_fish"] += 1
        elif df_mode == "cap779" and is_df:
            cap779_rsn.append("低波死鱼")
            if valid_bars[idx_i]:
                cap_counts["dead_fish"] += 1

        turn_reg = str(pf_df.at[c, "turn_regime"]) if ("turn_regime" in pf_df.columns and pd.notna(pf_df.at[c, "turn_regime"])) else ""
        turn_cap = False
        if turn_reg != "LOW_ACTIVATE" and turn_mode == "turn10d_779" and (not t10_ok):
            cap779_rsn.append("10日换手>=38%")
            turn_cap = True
            if valid_bars[idx_i]:
                cap_counts["turn_high"] += 1
        elif turn_reg != "LOW_ACTIVATE" and turn_mode == "ty3_779" and (not ty3_ok):
            cap779_rsn.append("3阳换手>=38%")
            turn_cap = True
            if valid_bars[idx_i]:
                cap_counts["turn_high"] += 1

        # 2026-12-15 Exp2 实锤 A 股制度红线（严守回测结论：仅 <1000万硬封，1000-3000万仅提醒不杀小盘alpha）
        d_cap_rsn: List[str] = []
        c_cap_rsn: List[str] = []
        adv_flags: List[str] = []
        cr_v = float(pf_df.at[c, "close_raw"]) if ("close_raw" in pf_df.columns and pd.notna(pf_df.at[c, "close_raw"])) else np.nan
        a5_v = float(pf_df.at[c, "amt_5d_wan"]) if ("amt_5d_wan" in pf_df.columns and pd.notna(pf_df.at[c, "amt_5d_wan"])) else np.nan
        dt_hit = bool(pf_df.at[c, "is_limit_down"]) if ("is_limit_down" in pf_df.columns and pd.notna(pf_df.at[c, "is_limit_down"])) else False
        yz_zt = bool(pf_df.at[c, "is_yizi_zt"]) if ("is_yizi_zt" in pf_df.columns and pd.notna(pf_df.at[c, "is_yizi_zt"])) else False
        fg_zt = bool(pf_df.at[c, "is_feng_zt"]) if ("is_feng_zt" in pf_df.columns and pd.notna(pf_df.at[c, "is_feng_zt"])) else False
        short_ipo = bool(pf_df.at[c, "is_short_ipo"]) if ("is_short_ipo" in pf_df.columns and pd.notna(pf_df.at[c, "is_short_ipo"])) else False
        zb5_hit = bool(pf_df.at[c, "zhaban_5d"]) if ("zhaban_5d" in pf_df.columns and pd.notna(pf_df.at[c, "zhaban_5d"])) else False
        ak_hit = bool(pf_df.at[c, "akill_now"]) if ("akill_now" in pf_df.columns and pd.notna(pf_df.at[c, "akill_now"])) else False
        yg_hit = bool(pf_df.at[c, "f20_yaogu_ashar"]) if ("f20_yaogu_ashar" in pf_df.columns and pd.notna(pf_df.at[c, "f20_yaogu_ashar"])) else False
        t1d_v = float(pf_df.at[c, "turn_1d_frac"]) if ("turn_1d_frac" in pf_df.columns and pd.notna(pf_df.at[c, "turn_1d_frac"])) else np.nan
        t10f_v = float(pf_df.at[c, "turn_10d_frac"]) if ("turn_10d_frac" in pf_df.columns and pd.notna(pf_df.at[c, "turn_10d_frac"])) else np.nan
        p02_s1_c = bool(pf_df.at[c, "p02_s1_cool_20d"]) if ("p02_s1_cool_20d" in pf_df.columns and pd.notna(pf_df.at[c, "p02_s1_cool_20d"])) else False
        p02_s2_c = bool(pf_df.at[c, "p02_s2_cool_10d"]) if ("p02_s2_cool_10d" in pf_df.columns and pd.notna(pf_df.at[c, "p02_s2_cool_10d"])) else False
        p02_s4_c = bool(pf_df.at[c, "p02_s4_double_top_yin"]) if ("p02_s4_double_top_yin" in pf_df.columns and pd.notna(pf_df.at[c, "p02_s4_double_top_yin"])) else False
        rev_c30 = bool(pf_df.at[c, "rev_cannon_cool_30d"]) if ("rev_cannon_cool_30d" in pf_df.columns and pd.notna(pf_df.at[c, "rev_cannon_cool_30d"])) else False
        dist_c20 = bool(pf_df.at[c, "dist_cool_20d"]) if ("dist_cool_20d" in pf_df.columns and pd.notna(pf_df.at[c, "dist_cool_20d"])) else False
        ov_hi = bool(pf_df.at[c, "overhead_high"]) if ("overhead_high" in pf_df.columns and pd.notna(pf_df.at[c, "overhead_high"])) else False
        p02_hr_c = bool(
            (bool(pf_df.at[c, "p02_hard_red"]) if ("p02_hard_red" in pf_df.columns and pd.notna(pf_df.at[c, "p02_hard_red"])) else False)
            or p02_s1_c
            or p02_s2_c
            or p02_s4_c
            or rev_c30
        )
        p02_hit_early = p02_hr_c
        if np.isfinite(cr_v) and cr_v > 0:
            if cr_v < px_d_cap:
                d_cap_rsn.append("面值退市红线")
            elif cr_v < px_c_cap:
                c_cap_rsn.append("低价面值风险")
            elif cr_v < px_warn:
                adv_flags.append("低价警惕")
        if dt_hit:
            d_cap_rsn.append("跌停锁死")
        if np.isfinite(a5_v) and a5_v > 0:
            if a5_v < amt_c_cap:
                c_cap_rsn.append("流动性枯竭")
            elif a5_v < amt_warn:
                adv_flags.append("低流动性提示")
        if p02_s1_c:
            cap649_rsn.append("出货冷却期")
        if p02_s2_c:
            cap649_rsn.append("次高点巨阴")
        if p02_s4_c:
            cap649_rsn.append("双头巨量阴")
        if rev_c30:
            cap649_rsn.append("反向重炮30d冷却")
        if dist_c20:
            cap649_rsn.append("高位派发20d冷却")
        if p02_hit_early and not (p02_s1_c or p02_s2_c or p02_s4_c or rev_c30):
            cap649_rsn.append("出货冷却期")
        if yz_zt:
            cap649_rsn.append("一字不可买")
            adv_flags.append("一字不可买")
        elif fg_zt:
            adv_flags.append("涨停慎追")
        if short_ipo:
            cap649_rsn.append("次新样本不足")
        if turn_reg == "HIGH_DIST":
            cap649_rsn.append("高位天量派发")
        elif turn_reg == "HIGH_OVERHEAT":
            adv_flags.append("高位换手过热")
        elif turn_reg == "LOW_ACTIVATE":
            adv_flags.append("低位换手激活")
        elif not turn_reg:
            if (np.isfinite(t1d_v) and t1d_v >= t1d_cap) or (np.isfinite(t10f_v) and t10f_v >= t10d_cap):
                cap649_rsn.append("天量换手派发")
            elif np.isfinite(t1d_v) and t1d_v >= t1d_warn:
                adv_flags.append("换手过热")
        if ov_hi:
            adv_flags.append("上方重套牢")
        if zb5_hit:
            cap649_rsn.append("近5日炸板")
        if yg_hit:
            cap649_rsn.append("连板妖股防A杀")
        if ak_hit:
            cap649_rsn.append("短期A杀中")

        brk_concept_soft = bool(ml_df.at[c, "broken_concept_soft"]) if "broken_concept_soft" in ml_df.columns else False
        brk_c_names = list(ml_df.at[c, "broken_c_names"]) if ("broken_c_names" in ml_df.columns and isinstance(ml_df.at[c, "broken_c_names"], list)) else []
        ywl_now_v = float(pf_df.at[c, "dim_ywl_trend"]) if ("dim_ywl_trend" in pf_df.columns and pd.notna(pf_df.at[c, "dim_ywl_trend"])) else np.nan

        g, sc_fin, rsn = assign_grade_v4(
            sc_val,
            str(ml_df.at[c, "mainline_grade"]),
            brk,
            bool(pf_df.at[c, "above_ma20"]) if pd.notna(pf_df.at[c, "above_ma20"]) else False,
            float(pf_df.at[c, "close"]) if pd.notna(pf_df.at[c, "close"]) else np.nan,
            float(pf_df.at[c, "lt_t1"]) if pd.notna(pf_df.at[c, "lt_t1"]) else np.nan,
            float(pf_df.at[c, "st_t1"]) if pd.notna(pf_df.at[c, "st_t1"]) else np.nan,
            cap649_rsn,
            th,
            caps,
            cap699_reasons=cap699_rsn,
            cap779_reasons=cap779_rsn,
            st_cap=st_cap_hit,
            d_cap_reasons=d_cap_rsn,
            c_cap_reasons=c_cap_rsn,
            broken_concept_soft=brk_concept_soft,
            broken_c_names=brk_c_names,
            dim_ywl_trend=ywl_now_v,
            grade_a_requires_ywl_pos=grade_a_bull_gate,
        )
        grades_col.append(g)
        final_scores.append(sc_fin)
        reasons_col.append(rsn)
        left_side_high_col.append(bool("左侧超跌分高" in rsn))
        advisory_flags_col.append(adv_flags)

        qv = float(q_raw[idx_i])
        if np.isfinite(qv):
            if st_cap_hit or brk:
                qv = min(qv, float(caps.get("broken", 49.9)))
            if low_d:
                qv = min(qv, float(caps.get("risk", 64.9)))
            q_scores.append(round(qv, 2))
        else:
            q_scores.append(np.nan)

        # 零权重 7 态位置标签（2026-12-15 修复 and not brk 静默抹 X 的 bug + 门控 P/S/B）
        s2_b = bool(pf_df.at[c, "s2_valid_breakout"]) if pd.notna(pf_df.at[c, "s2_valid_breakout"]) else False
        s3_p = bool(pf_df.at[c, "s3_breakout_pullback"]) if pd.notna(pf_df.at[c, "s3_breakout_pullback"]) else False
        s1_r = bool(pf_df.at[c, "s1_near_resist"]) if pd.notna(pf_df.at[c, "s1_near_resist"]) else False
        m4_s = bool(pf_df.at[c, "m4_ywl_pullback"]) if pd.notna(pf_df.at[c, "m4_ywl_pullback"]) else False
        c_now_i = float(pf_df.at[c, "close"]) if pd.notna(pf_df.at[c, "close"]) else np.nan
        lt_now_i = float(pf_df.at[c, "lt_t1"]) if pd.notna(pf_df.at[c, "lt_t1"]) else np.nan
        above_lt_i = bool(np.isfinite(c_now_i) and np.isfinite(lt_now_i) and c_now_i >= lt_now_i)
        usr_i = float(pf_df.at[c, "usr_now"]) if ("usr_now" in pf_df.columns and pd.notna(pf_df.at[c, "usr_now"])) else 0.0
        zb_td_i = bool(pf_df.at[c, "zhaban_today"]) if ("zhaban_today" in pf_df.columns and pd.notna(pf_df.at[c, "zhaban_today"])) else False
        psb_ok = above_lt_i and (not p02_hit_early) and (usr_i < 0.45) and (not zb_td_i)
        hard_x_hit = bool(st_cap_hit or bool(d_cap_rsn) or f4c or sr3b or cent_cap or trap_cap or rev_c30 or dist_c20)
        if not valid_bars[idx_i]:
            pt, at = "", ""
        elif m2b or m3a or dbl_cap:
            pt, at = "O", "O"
        elif brk or hard_x_hit:
            pt = "X"
            at = "X" if hard_x_hit else ""
        elif s2_b and psb_ok:
            pt, at = "B", "B"
        elif s3_p and psb_ok:
            pt, at = "P", "P"
        elif s1_r:
            pt, at = "R", "R"
        elif m4_s and psb_ok:
            pt, at = "S", "S"
        else:
            pt, at = "N", ""
        pos_tags.append(pt)
        action_tags.append(at)

        rflags: List[str] = []
        zflags: List[str] = []
        if st_flag:
            rflags.append("ST股")
            zflags.append("ST")
        for _rf in d_cap_rsn + c_cap_rsn:
            if _rf not in rflags:
                rflags.append(_rf)
        if f4c:
            rflags.append("高位放量滞涨")
        if sr3b:
            rflags.append("弱板孤立暴涨")
        for _rf in ("高位天量派发", "天量换手派发", "反向重炮30d冷却", "高位派发20d冷却", "近5日炸板", "连板妖股防A杀", "短期A杀中", "次新样本不足"):
            if _rf in cap649_rsn and _rf not in rflags:
                rflags.append(_rf)
        if is_cent_eff:
            rflags.append(cent_lbl)
            zflags.append("蜈")
        if rev_c30 and "炮" not in zflags:
            zflags.append("炮")
        if dist_c20 and "派" not in zflags:
            zflags.append("派")
        if active_yin34:
            rflags.append("突破口3/4阴量假突破" if trap_mode == "f17_locked3d_649" else "3/4阴量假突破")
            zflags.append("假")
        if is_s1_3d or (trap_mode == "s1_5d_649" and is_s1_5d):
            rflags.append("高位放量长阴")
            if "假" not in zflags:
                zflags.append("假")
        if dbl60:
            rflags.append("60日翻倍高位")
            zflags.append("高")
        if turn_cap and turn_reg not in ("HIGH_DIST", "HIGH_OVERHEAT", "LOW_ACTIVATE"):
            rflags.append("换手发散>=38%")
            zflags.append("散")
        if is_df:
            rflags.append("低波稳爬" if lvt else "低波死鱼")
            zflags.append("慢")
        if bool(pf_df.at[c, "v1_unreclaimed"]) if pd.notna(pf_df.at[c, "v1_unreclaimed"]) else False:
            rflags.append("V1巨阴未复")
        risk_flags_col.append(rflags)
        zg_flags_col.append(zflags)

        # v5/v6 分策略专属分 + 板块掐头去尾核心分 + 精纯池软封顶 + 独立左侧底背离灰度（复用上方含 S1/S2/S4 的 p02_hr_c）
        if v6_new5_soft_cap and valid_bars[idx_i] and np.isfinite(sc_fin) and p02_hr_c:
            sc_clean = round(min(float(sc_fin), v6_new5_cap_val), 2)
            if g in ("S", "A"):
                g_clean = "B" if sc_clean >= th["B"] else ("C" if sc_clean >= th["C"] else "D")
            else:
                g_clean = g
            if sc_clean < float(sc_fin):
                v6_new5_capped_cnt += 1
        else:
            sc_clean = sc_fin
            g_clean = g
        v6_clean_scores.append(sc_clean)
        v6_clean_grades.append(g_clean)

        # ortho_v7 影子分（全口径 25/75 + 纯内生 20/40/40，同步风险封顶 + P02 64.9 软封顶）
        g_o, sc_o, _ = assign_grade_v4(
            float(ortho_full_raw[idx_i]),
            str(ml_df.at[c, "mainline_grade"]),
            brk,
            bool(pf_df.at[c, "above_ma20"]) if pd.notna(pf_df.at[c, "above_ma20"]) else False,
            float(pf_df.at[c, "close"]) if pd.notna(pf_df.at[c, "close"]) else np.nan,
            float(pf_df.at[c, "lt_t1"]) if pd.notna(pf_df.at[c, "lt_t1"]) else np.nan,
            float(pf_df.at[c, "st_t1"]) if pd.notna(pf_df.at[c, "st_t1"]) else np.nan,
            cap649_rsn,
            th,
            caps,
            cap699_reasons=cap699_rsn,
            cap779_reasons=cap779_rsn,
            st_cap=st_cap_hit,
        )
        if valid_bars[idx_i] and np.isfinite(sc_o) and p02_hr_c:
            sc_o = round(min(float(sc_o), p02_cap_o), 2)
            if g_o in ("S", "A"):
                g_o = "B" if sc_o >= th["B"] else ("C" if sc_o >= th["C"] else "D")
        ortho_scores.append(sc_o)
        ortho_grades.append(g_o)

        sc_o_in = float(ortho_inner_raw[idx_i])
        if valid_bars[idx_i] and np.isfinite(sc_o_in):
            if st_cap_hit:
                sc_o_in = min(sc_o_in, float(caps.get("st", 49.9)))
            if cap649_rsn or p02_hr_c:
                sc_o_in = min(sc_o_in, p02_cap_o)
            if cap699_rsn:
                sc_o_in = min(sc_o_in, float(caps.get("dead_fish", 69.9)))
            if cap779_rsn:
                sc_o_in = min(sc_o_in, float(caps.get("no_s", 77.9)))
            ortho_inner_scores.append(round(float(np.clip(sc_o_in, 0.0, 100.0)), 2))
        else:
            ortho_inner_scores.append(np.nan)

        if v5_enabled and valid_bars[idx_i] and np.isfinite(sc_fin):
            dip_v = float(ml_df.at[c, "days_in_pool"]) if ("days_in_pool" in ml_df.columns and pd.notna(ml_df.at[c, "days_in_pool"])) else 0.0
            ml_st_v = str(ml_df.at[c, "mainline_state"])
            rs_s_v = float(rs_in_sec.at[c]) if pd.notna(rs_in_sec.at[c]) else np.nan
            ws_v = int(pf_df.at[c, "f02_wave_stage"]) if ("f02_wave_stage" in pf_df.columns and pd.notna(pf_df.at[c, "f02_wave_stage"])) else 0
            f19_lg = bool((dip_v > 25.0 or ml_st_v == "BROKEN_EXIT") and ws_v <= 1 and np.isfinite(rs_s_v) and rs_s_v < 0.40)
            f14_hit = bool(pf_df.at[c, "f14_macd_bot_div"]) if ("f14_macd_bot_div" in pf_df.columns and pd.notna(pf_df.at[c, "f14_macd_bot_div"])) else False
            dna_t_c = float(pf_df.at[c, "dna_r3_tox"]) if ("dna_r3_tox" in pf_df.columns and pd.notna(pf_df.at[c, "dna_r3_tox"])) else np.nan
            if f14_hit and (yg_hit or p02_hr_c or (np.isfinite(dna_t_c) and dna_t_c >= 0.90)):
                f14_hit = False
            row_f = {
                "v5_base": sc_fin,
                "inner_base": float(inner_raw[idx_i]) if np.isfinite(inner_raw[idx_i]) else sc_fin,
                "above_lt": above_lt_i,
                "dim_ywl_trend": ywl_now_v,
                "zhaban_3d": bool(pf_df.at[c, "zhaban_3d"]) if ("zhaban_3d" in pf_df.columns and pd.notna(pf_df.at[c, "zhaban_3d"])) else False,
                "turn_1d_frac": t1d_v,
                "f07_stop_sweet_v61": bool(pf_df.at[c, "f07_stop_sweet_v61"]) if ("f07_stop_sweet_v61" in pf_df.columns and pd.notna(pf_df.at[c, "f07_stop_sweet_v61"])) else False,
                "f04_break_qual_v61": bool(pf_df.at[c, "f04_break_qual_v61"]) if ("f04_break_qual_v61" in pf_df.columns and pd.notna(pf_df.at[c, "f04_break_qual_v61"])) else False,
                "support_flip_hold": bool(pf_df.at[c, "support_flip_hold"]) if ("support_flip_hold" in pf_df.columns and pd.notna(pf_df.at[c, "support_flip_hold"])) else False,
                "f02_wave_stage": ws_v,
                "f02_wave_gain_pct": pf_df.at[c, "f02_wave_gain_pct"] if "f02_wave_gain_pct" in pf_df.columns else np.nan,
                "f04_break_quality": pf_df.at[c, "f04_break_quality"] if "f04_break_quality" in pf_df.columns else np.nan,
                "f05_overhang_turn": pf_df.at[c, "f05_overhang_turn"] if "f05_overhang_turn" in pf_df.columns else np.nan,
                "f06_ignite_dist_mid": pf_df.at[c, "f06_ignite_dist_mid"] if "f06_ignite_dist_mid" in pf_df.columns else np.nan,
                "f06_ignite_hold_open": pf_df.at[c, "f06_ignite_hold_open"] if "f06_ignite_hold_open" in pf_df.columns else -1,
                "f07_room_to_nh": pf_df.at[c, "f07_room_to_nh"] if "f07_room_to_nh" in pf_df.columns else np.nan,
                "f07_stop_sweet": bool(pf_df.at[c, "f07_stop_sweet"]) if ("f07_stop_sweet" in pf_df.columns and pd.notna(pf_df.at[c, "f07_stop_sweet"])) else False,
                "f09_breath_ratio": pf_df.at[c, "f09_breath_ratio"] if "f09_breath_ratio" in pf_df.columns else np.nan,
                "f10_down_clv_10d": pf_df.at[c, "f10_down_clv_10d"] if "f10_down_clv_10d" in pf_df.columns else np.nan,
                "f11_bear_exhaust": pf_df.at[c, "f11_bear_exhaust"] if "f11_bear_exhaust" in pf_df.columns else np.nan,
                "f15_macd_top_div_3d": bool(pf_df.at[c, "f15_macd_top_div_3d"]) if ("f15_macd_top_div_3d" in pf_df.columns and pd.notna(pf_df.at[c, "f15_macd_top_div_3d"])) else False,
                "f16_dn_vol_dump": bool(pf_df.at[c, "f16_dn_vol_dump"]) if ("f16_dn_vol_dump" in pf_df.columns and pd.notna(pf_df.at[c, "f16_dn_vol_dump"])) else False,
                "f17_34_yin_locked_3d": is_f17_3d,
                "f18_sec_beat_resilience": pf_df.at[c, "f18_sec_beat_resilience"] if "f18_sec_beat_resilience" in pf_df.columns else np.nan,
                "f19_late_laggard": f19_lg,
                "f20_yaogu_ashar": bool(pf_df.at[c, "f20_yaogu_ashar"]) if ("f20_yaogu_ashar" in pf_df.columns and pd.notna(pf_df.at[c, "f20_yaogu_ashar"])) else False,
                "mcap_tier": int(pf_df.at[c, "mcap_tier"]) if ("mcap_tier" in pf_df.columns and pd.notna(pf_df.at[c, "mcap_tier"])) else MCAP_TIER_SMALL,
                "ml_is_sa": str(ml_df.at[c, "mainline_grade"]) in ("S", "A"),
                "is_dead_fish": is_df,
                "is_centipede": is_cent,
                "is_s1_top_bear_3d": is_s1_3d,
                "broken_cap": brk,
                "is_st": st_cap_hit,
                "any_cap649_v3": (m2b or m3a or f4c or sr3b or low_d),
                "not_doubled_60d": nd60,
                "ret_20d": pf_df.at[c, "ret_20d"] if "ret_20d" in pf_df.columns else np.nan,
                "rs_in_sec_rank": rs_s_v,
                "p02_s1_cool_20d": p02_s1_c,
                "p02_s2_cool_10d": p02_s2_c,
                "p02_s4_double_top_yin": p02_s4_c,
                "p02_hard_red": p02_hr_c,
                "dna_r3_tox": dna_t_c,
                "cap649_hit": bool(cap649_rsn),
                "c_cap_hit": bool(c_cap_rsn),
                "d_cap_hit": bool(d_cap_rsn),
            }
            v5_res = compute_v5_row_scores(row_f, cfg)
            v5_sec_scores.append(v5_res["score_in_sector_v5"])
            v5_sec_pinch.append(v5_res["sector_pinch"])
            v5_sec_tags.append(v5_res["sector_tags"])
            v5_strat_scores.append(v5_res["strat_scores"])
            v5_strat_tags.append(v5_res["strat_tags"])
            v5_quick_tags_col.append(v5_res["v5_quick_tags"])
            v5_f14_left_col.append(bool(f14_hit and (not st_flag)))
        else:
            v5_sec_scores.append(np.nan)
            v5_sec_pinch.append("")
            v5_sec_tags.append([])
            v5_strat_scores.append({})
            v5_strat_tags.append({})
            v5_quick_tags_col.append([])
            v5_f14_left_col.append(False)
    return v6_new5_capped_cnt

from . import paths as _paths
_paths.register_module(sys.modules[__name__])

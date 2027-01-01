# -*- coding: utf-8 -*-
"""v5/v6 分策略与板块核心分、v6.1 动态评级（生产口径唯一正本）及别名"""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

def _v5_norm_scalar(val: Any, p: Dict[str, Any]) -> float:
    if val is None:
        return 0.0
    try:
        x = float(val)
    except (TypeError, ValueError):
        return 0.0
    if not np.isfinite(x):
        return 0.0
    sign = float(p.get("sign", 1.0))
    clip_v = float(p.get("clip", 2.0))
    if p.get("type") == "binary":
        return float(np.clip(x * sign, -clip_v, clip_v))
    med = float(p.get("med", 0.0))
    scale = max(float(p.get("scale", 1.0)), 1e-6)
    return float(np.clip(sign * (x - med) / scale, -clip_v, clip_v))


def compute_v5_row_scores(row_feats: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """纯函数：根据单股特征字典与 v5 冻结配置计算 6 策略分、板块掐头去尾分与大白话速览标签。"""
    v5_cfg = (cfg or {}).get("v5") or DEFAULT_CONFIG["v5"]
    v6_cfg = (cfg or {}).get("v6") or {}
    v6_en = bool(v6_cfg.get("enabled", False))
    norm_p = v5_cfg.get("normalization_is_params") or DEFAULT_CONFIG["v5"]["normalization_is_params"]
    strats_cfg = v5_cfg.get("strategies") or DEFAULT_CONFIG["v5"]["strategies"]
    sec_cfg = v5_cfg.get("sector_core") or DEFAULT_CONFIG["v5"]["sector_core"]

    base = row_feats.get("v5_base")
    if base is None or not np.isfinite(float(base)):
        return {
            "strat_scores": {},
            "strat_tags": {},
            "score_in_sector_v5": np.nan,
            "sector_pinch": "",
            "sector_tags": [],
            "v5_quick_tags": [],
        }
    base_f = float(base)
    ws = int(row_feats.get("f02_wave_stage") or 0)
    mt = int(row_feats.get("mcap_tier") or 0)
    ml_sa = bool(row_feats.get("ml_is_sa"))
    f17_3d = bool(row_feats.get("f17_34_yin_locked_3d"))
    f15_3d = bool(row_feats.get("f15_macd_top_div_3d"))
    f16_dn = bool(row_feats.get("f16_dn_vol_dump"))
    f20_yg = bool(row_feats.get("f20_yaogu_ashar"))
    f19_lg = bool(row_feats.get("f19_late_laggard"))
    is_df = bool(row_feats.get("is_dead_fish"))
    is_cent = bool(row_feats.get("is_centipede"))
    is_s1_3d = bool(row_feats.get("is_s1_top_bear_3d"))
    brk = bool(row_feats.get("broken_cap"))
    st_flag = bool(row_feats.get("is_st"))
    any_cap649_v3 = bool(row_feats.get("any_cap649_v3"))
    nd60 = bool(row_feats.get("not_doubled_60d", True))
    r20 = row_feats.get("ret_20d")
    rs_sec = row_feats.get("rs_in_sec_rank")
    # 2026-12-19 漏风口1 输入：独立恶庄高危（dna_r3_tox>=0.90）与主分硬红灯家族（cap649 / c / d 封顶）
    _dna_v = row_feats.get("dna_r3_tox")
    dna_tox = bool(_dna_v is not None and np.isfinite(float(_dna_v)) and float(_dna_v) >= 0.90)
    cap649_hit = bool(row_feats.get("cap649_hit"))
    c_cap_hit = bool(row_feats.get("c_cap_hit"))
    d_cap_hit = bool(row_feats.get("d_cap_hit"))

    fmap = {
        "f02_wave_gain": row_feats.get("f02_wave_gain_pct"),
        "f02_is_stage2": 1.0 if ws == 2 else 0.0,
        "f04_break_qual": row_feats.get("f04_break_quality"),
        "f05_overhang": row_feats.get("f05_overhang_turn"),
        "f06_ignite_mid": row_feats.get("f06_ignite_dist_mid"),
        "f07_stop_sweet": 1.0 if row_feats.get("f07_stop_sweet") else 0.0,
        "f09_breath": row_feats.get("f09_breath_ratio"),
        "f10_down_clv": row_feats.get("f10_down_clv_10d"),
        "f11_bear_exh": row_feats.get("f11_bear_exhaust"),
        "f18_resil": row_feats.get("f18_sec_beat_resilience"),
    }

    strat_scores: Dict[str, float] = {}
    strat_tags: Dict[str, List[str]] = {}
    for sk, scfg in strats_cfg.items():
        bw = float(scfg.get("base_weight", 1.0))
        anchor = float(scfg.get("base_anchor", 0.0))
        dlo, dhi = scfg.get("delta_clip", [-12.0, 12.0])
        delta = 0.0
        for fk, fw in (scfg.get("factors") or {}).items():
            if fk in norm_p:
                delta += float(fw) * _v5_norm_scalar(fmap.get(fk), norm_p[fk])
        delta = float(np.clip(delta, float(dlo), float(dhi)))
        bonus = float(scfg.get("ml_sa_bonus", 0.0)) if ml_sa else 0.0
        val = (bw * base_f + (1.0 - bw) * anchor) + delta + bonus

        caps_s = scfg.get("caps") or {}
        if st_flag or brk:
            val = min(val, 49.9)
        if "f17" in caps_s and f17_3d:
            val = min(val, float(caps_s["f17"]))
        if "small_mid_w3" in caps_s and ws == 3 and mt in (MCAP_TIER_SMALL, MCAP_TIER_MID_SMALL):
            val = min(val, float(caps_s["small_mid_w3"]))
        if "any_w3" in caps_s and ws == 3:
            val = min(val, float(caps_s["any_w3"]))
        if "large_top_div" in caps_s and mt == MCAP_TIER_LARGE_CORE and f15_3d:
            val = min(val, float(caps_s["large_top_div"]))
        if "yaogu" in caps_s and f20_yg:
            val = min(val, float(caps_s["yaogu"]))
        if "dn_vol_dump" in caps_s and f16_dn:
            val = min(val, float(caps_s["dn_vol_dump"]))
        if is_df:
            val = min(val, 69.9)
        if is_cent:
            val = min(val, 64.9)
        if v6_en and bool(v6_cfg.get("old5_p02_soft_cap_enabled", True)):
            if (
                bool(row_feats.get("p02_hard_red"))
                or bool(row_feats.get("p02_s1_cool_20d"))
                or bool(row_feats.get("p02_s2_cool_10d"))
                or bool(row_feats.get("p02_s4_double_top_yin"))
            ):
                val = min(val, float(v6_cfg.get("new5_p02_soft_cap", 64.9)))
        # 2026-12-15 Exp2/4b 实锤剧毒红线接入右侧策略软封顶 64.9
        if sk != "F14_LEFT":
            t1_f = row_feats.get("turn_1d_frac")
            if f20_yg or bool(row_feats.get("zhaban_3d")) or (t1_f is not None and np.isfinite(float(t1_f)) and float(t1_f) >= 0.20):
                val = min(val, 64.9)
        # 2026-12-19 漏风口1：主分硬红灯 / 恶庄高危穿透封顶全部 6 个策略分（D 封顶=49.9 最重；其余=64.9）
        if d_cap_hit:
            val = min(val, 49.9)
        elif dna_tox or cap649_hit or c_cap_hit:
            val = min(val, 64.9)

        strat_scores[sk] = round(float(np.clip(val, 0.0, 100.0)), 1)

        # 1–2 个大白话速览标签（按优先级取前 2）
        tags_s: List[str] = ["独立恶庄高危"] if dna_tox else []
        ov_hi_f = bool(row_feats.get("overhead_high"))
        f05_v = row_feats.get("f05_overhang_turn")
        thin_ov = (not ov_hi_f) and (f05_v is not None and np.isfinite(float(f05_v)) and float(f05_v) <= 15.0)
        f18_v = row_feats.get("f18_sec_beat_resilience")
        f09_v = row_feats.get("f09_breath_ratio")
        f10_v = row_feats.get("f10_down_clv_10d")
        f11_v = row_feats.get("f11_bear_exhaust")
        f07_r = row_feats.get("f07_room_to_nh")
        if f20_yg:
            tags_s.append("连板妖股防A杀")
        elif sk != "F14_LEFT" and ws == 3 and mt in (MCAP_TIER_SMALL, MCAP_TIER_MID_SMALL):
            tags_s.append("中小盘冲刺防A杀")
        elif sk != "F14_LEFT" and mt == MCAP_TIER_LARGE_CORE and f15_3d:
            tags_s.append("右肩顶背离警惕")
        if is_df and len(tags_s) < 2:
            tags_s.append("低波死鱼")
        if sk == "B1":
            if ws == 2:
                tags_s.append("拉升鱼身回调")
            if thin_ov:
                tags_s.append("上方阻力薄")
            if f18_v is not None and np.isfinite(float(f18_v)) and float(f18_v) > 0.5:
                tags_s.append("板块挨打抗跌")
        elif sk == "B2":
            if f09_v is not None and np.isfinite(float(f09_v)) and float(f09_v) >= 1.25:
                tags_s.append("红肥绿瘦呼吸顺")
            if f10_v is not None and np.isfinite(float(f10_v)) and float(f10_v) >= 0.55:
                tags_s.append("下影暗接强")
            if f18_v is not None and np.isfinite(float(f18_v)) and float(f18_v) > 0.5:
                tags_s.append("板块挨打抗跌")
        elif sk == "BRICK":
            if ws == 2:
                tags_s.append("拉升波鱼身")
            if int(row_feats.get("f06_ignite_hold_open") or 0) == 1:
                tags_s.append("守住点火大阳")
            if bool(row_feats.get("f04_break_qual_v61")):
                tags_s.append("蓄势过前高")
        elif sk == "B3":
            if ws == 2:
                tags_s.append("拉升鱼身蓄势")
            if f09_v is not None and np.isfinite(float(f09_v)) and float(f09_v) >= 1.25:
                tags_s.append("红肥绿瘦")
            if thin_ov:
                tags_s.append("上方阻力薄")
        elif sk == "NEEDLE":
            if bool(row_feats.get("support_flip_hold")):
                tags_s.append("顶底互换")
            if bool(row_feats.get("f07_stop_sweet_v61")):
                tags_s.append("止损防线舒服")
            if ws == 2:
                tags_s.append("拉升波急洗")
            if thin_ov:
                tags_s.append("上方阻力薄")
        elif sk == "F14_LEFT":
            if f11_v is not None and np.isfinite(float(f11_v)) and float(f11_v) >= 0.65:
                tags_s.append("地量空头衰竭")
            if thin_ov:
                tags_s.append("上方阻力薄")
            if f07_r is not None and np.isfinite(float(f07_r)) and float(f07_r) >= 10.0:
                tags_s.append("距前高空间足")
        # 去重保序限 2 条
        uniq_t: List[str] = []
        for t in tags_s:
            if t not in uniq_t:
                uniq_t.append(t)
            if len(uniq_t) >= 2:
                break
        if uniq_t:
            strat_tags[sk] = uniq_t

    # 用途 B · 板块内掐头去尾排序分 score_in_sector_v5
    # 2026-12-15 Exp4c 深度回测大胜修复：用未封顶内生分 inner_base + 单一最重扣分(禁叠加砸穿归零)，
    # 归零率 21.3%->0.23%, 板块内 OOS IC5 +0.0299->+0.0371, Top3 Sharpe +0.15->+0.39。
    sdlo, sdhi = sec_cfg.get("delta_clip", [-12.0, 12.0])
    s_delta = 0.0
    for fk, fw in (sec_cfg.get("factors") or {}).items():
        if fk in norm_p:
            s_delta += float(fw) * _v5_norm_scalar(fmap.get(fk), norm_p[fk])
    s_delta = float(np.clip(s_delta, float(sdlo), float(sdhi)))
    inner_b = row_feats.get("inner_base")
    sec_base = float(inner_b) if (inner_b is not None and np.isfinite(float(inner_b))) else base_f
    sc_sec_raw = float(np.clip(sec_base + s_delta, 0.0, 100.0))

    p_cfg = sec_cfg.get("pinch") or DEFAULT_CONFIG["v5"]["sector_core"]["pinch"]
    tail_hit = is_df or f19_lg or (rs_sec is not None and np.isfinite(float(rs_sec)) and float(rs_sec) < 0.30)
    head_hit = f20_yg or (ws == 3) or (not nd60) or (r20 is not None and np.isfinite(float(r20)) and float(r20) >= 40.0)
    # 仅真实硬红灯(ST/主行业C/硬排雷/蜈蚣/假突破/跌停/面值/独立恶庄高危)记 red_hit，宽泛概念软扣不再打成红灯
    red_hit = st_flag or brk or any_cap649_v3 or is_cent or f17_3d or is_s1_3d or dna_tox
    p02_s1_cool = bool(row_feats.get("p02_s1_cool_20d"))
    p02_s2_cool = bool(row_feats.get("p02_s2_cool_10d"))
    p02_s4_dbl = bool(row_feats.get("p02_s4_double_top_yin"))
    p02_hard_red = bool(row_feats.get("p02_hard_red")) or p02_s1_cool or p02_s2_cool or p02_s4_dbl

    pen_cands: List[Tuple[float, float]] = []
    pinch = ""
    sec_tags: List[str] = []
    if tail_hit:
        pen_cands.append((float(p_cfg.get("tail_penalty", -20.0)), float(p_cfg.get("tail_cap", 49.9))))
        pinch = "tail"
        sec_tags.append("后排杂毛/死鱼")
    if head_hit:
        pen_cands.append((float(p_cfg.get("head_penalty", -25.0)), float(p_cfg.get("head_cap", 44.9))))
        pinch = "head"
        sec_tags = ["妖股/冲刺防A杀"]
    if v6_en and bool(v6_cfg.get("sector_p02_enabled", True)) and p02_hard_red:
        pen_cands.append((float(v6_cfg.get("sector_p02_penalty", -20.0)), float(v6_cfg.get("sector_p02_cap", 44.9))))
        if not red_hit:
            pinch = "red"
            sec_tags = ["出货冷却期" if p02_s1_cool else ("次高点巨阴" if p02_s2_cool else "双头巨量阴")]
    if red_hit:
        pen_cands.append((float(p_cfg.get("hard_red_penalty", -30.0)), float(p_cfg.get("hard_red_cap", 39.9))))
        pinch = "red"
        sec_tags = ["独立恶庄高危"] if dna_tox else ["硬排雷红灯"]

    if pen_cands:
        # 取最重一档扣分与封顶（禁止多档叠加把 24% 股票砸到 0.0）
        worst_pen = min(p for p, _c in pen_cands)
        worst_cap = min(c_v for _p, c_v in pen_cands)
        sc_sec = min(sc_sec_raw + worst_pen, worst_cap)
    else:
        sc_sec = sc_sec_raw

    above_lt_v = bool(row_feats.get("above_lt", False))
    ywl_v = row_feats.get("dim_ywl_trend")
    core_bull_ok = (ws in (1, 2)) or (above_lt_v and ywl_v is not None and np.isfinite(float(ywl_v)) and float(ywl_v) >= 60.0)
    if not pinch and core_bull_ok:
        if ws == 2:
            pinch = "core"
            sec_tags.append("流畅拉升中军")
        elif (not bool(row_feats.get("overhead_high"))) and row_feats.get("f05_overhang_turn") is not None and np.isfinite(float(row_feats["f05_overhang_turn"])) and float(row_feats["f05_overhang_turn"]) <= 15.0:
            pinch = "core"
            sec_tags.append("上方阻力薄")
        elif row_feats.get("f18_sec_beat_resilience") is not None and np.isfinite(float(row_feats["f18_sec_beat_resilience"])) and float(row_feats["f18_sec_beat_resilience"]) > 0.5:
            pinch = "core"
            sec_tags.append("板块挨打抗跌")

    sc_sec = round(float(np.clip(sc_sec, 0.0, 100.0)), 2)

    # 通用 1–2 个大白话速览标签
    q_tags: List[str] = []
    if ws in (1, 2, 3):
        q_tags.append(V5_WAVE_LABELS[ws])
    if sec_tags and sec_tags[0] not in q_tags:
        q_tags.append(sec_tags[0])

    return {
        "strat_scores": strat_scores,
        "strat_tags": strat_tags,
        "score_in_sector_v5": sc_sec,
        "sector_pinch": pinch,
        "sector_tags": sec_tags[:2],
        "v5_quick_tags": q_tags[:2],
    }


compute_v6_row_scores = compute_v5_row_scores


def assign_grade_v3(
    score: float,
    ml_grade: str,
    broken_cap: bool,
    above_ma20: bool,
    close: float,
    lt_t1: float,
    st_t1: float,
    cap649_reasons: List[str],
    th: Dict[str, float],
    caps: Dict[str, float],
    cap699_reasons: Optional[List[str]] = None,
    cap779_reasons: Optional[List[str]] = None,
    st_cap: bool = False,
    d_cap_reasons: Optional[List[str]] = None,
    c_cap_reasons: Optional[List[str]] = None,
    broken_concept_soft: bool = False,
    broken_c_names: Optional[List[str]] = None,
    dim_ywl_trend: Optional[float] = None,
    grade_a_requires_ywl_pos: bool = False,
) -> Tuple[Optional[str], float, str]:
    """v6.1 动态评级（2026-12-15 深度回测锁定：D级单调封顶34.9，主行业C柔和-15/封顶49.9，聚焦概念C柔和-8不硬封，A级须趋势非全空）。"""
    if not np.isfinite(score):
        return None, np.nan, ""

    c_d = float(caps.get("d_hard", 34.9))
    c_st = float(caps.get("st", c_d))
    c_brk = float(caps.get("broken", 49.9))
    c_rsk = float(caps.get("risk", 64.9))
    c_df = float(caps.get("dead_fish", 69.9))
    c_nos = float(caps.get("no_s", 77.9))
    s = float(np.clip(score, 0.0, 100.0))

    # 聚焦概念走坏（非主行业C且无S/A/B主线）：柔和扣 -8，不制造 49.9 堵车
    soft_note = ""
    if broken_concept_soft and not broken_cap:
        s = max(0.0, s - 8.0)
        c_nm = "、".join((broken_c_names or [])[:2])
        soft_note = f"（关联概念走坏：{c_nm}）" if c_nm else "（关联概念走坏）"

    if st_cap:
        capped = round(min(s, c_st, c_d), 2)
        return "D", capped, "ST股风控封顶"

    if d_cap_reasons:
        capped = round(min(s, c_d), 2)
        return "D", capped, "D级硬红线封顶：" + "、".join(d_cap_reasons)

    if broken_cap:
        # 主行业 C 级走坏：柔和 -15 且封顶 49.9(站上MA20) / 34.9(跌破MA20)
        s_adj = max(0.0, s - 15.0)
        if above_ma20:
            capped = round(min(s_adj, c_brk), 2)
            if capped >= th["C"]:
                return "C", capped, "所属行业走坏(C级)降级封顶"
            return "D", round(min(capped, c_d), 2), "所属行业走坏(C级)分低降D"
        return "D", round(min(s_adj, c_d), 2), "所属行业走坏(C级)且跌破MA20"

    if c_cap_reasons:
        capped = round(min(s, c_brk), 2)
        rsn = "C级红线封顶：" + "、".join(c_cap_reasons)
        if capped >= th["C"]:
            return "C", capped, rsn
        return "D", round(min(capped, c_d), 2), rsn

    if cap649_reasons:
        capped = round(min(s, c_rsk), 2)
        rsn = "硬红灯禁入S/A：" + "、".join(cap649_reasons) + soft_note
        if capped >= th["B"]:
            return "B", capped, rsn
        if capped >= th["C"]:
            return "C", capped, rsn
        return "D", capped, rsn

    if cap699_reasons:
        capped = round(min(s, c_df), 2)
        rsn = "禁入S级封顶：" + "、".join(cap699_reasons) + soft_note
        if capped >= th["A"]:
            if grade_a_requires_ywl_pos and dim_ywl_trend is not None and np.isfinite(float(dim_ywl_trend)) and float(dim_ywl_trend) <= 0.0:
                return "B", capped, "左侧超跌分高(空头趋势限B级)" + soft_note
            return "A", capped, rsn
        if capped >= th["B"]:
            return "B", capped, rsn
        if capped >= th["C"]:
            return "C", capped, rsn
        return "D", capped, rsn

    if cap779_reasons:
        capped = round(min(s, c_nos), 2)
        rsn = "禁入S级封顶：" + "、".join(cap779_reasons) + soft_note
        if capped >= th["A"]:
            if grade_a_requires_ywl_pos and dim_ywl_trend is not None and np.isfinite(float(dim_ywl_trend)) and float(dim_ywl_trend) <= 0.0:
                return "B", capped, "左侧超跌分高(空头趋势限B级)" + soft_note
            return "A", capped, rsn
        if capped >= th["B"]:
            return "B", capped, rsn
        if capped >= th["C"]:
            return "C", capped, rsn
        return "D", capped, rsn

    s_fin = round(s, 2)
    above_lt = np.isfinite(lt_t1) and close >= lt_t1
    near_st = np.isfinite(st_t1) and close >= 0.98 * st_t1
    if s_fin >= th["S"] and ml_grade in ("S", "A") and above_lt and near_st:
        return "S", s_fin, "主线(S/A)+黄白线多头+锁仓冷静"
    if s_fin >= th["A"]:
        if grade_a_requires_ywl_pos and dim_ywl_trend is not None and np.isfinite(float(dim_ywl_trend)) and float(dim_ywl_trend) <= 0.0:
            return "B", s_fin, "左侧超跌分高(空头趋势限B级)" + soft_note
        return "A", s_fin, "多维正交强势(无硬红灯)" + soft_note
    if s_fin >= th["B"]:
        return "B", s_fin, "中性观察" + soft_note
    if s_fin >= th["C"]:
        return "C", s_fin, "偏弱警戒" + soft_note
    return "D", s_fin, "弱势回避" + soft_note


assign_grade_v4 = assign_grade_v3

from . import paths as _paths
_paths.register_module(sys.modules[__name__])

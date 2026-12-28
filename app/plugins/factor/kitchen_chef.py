# -*- coding: utf-8 -*-
"""panel-v2 Factor Market & Kitchen Synthesis V1.5 (`kitchen_chef.py`, <= 600 lines).

Translates the 32 PIT factors into 4 plain-Chinese market stalls, diagnoses basket ingredient
synergies/clashes, and cooks 3 distinct recipes (Fast Stir-Fry 5d, Slow Stew 20d, and Causal
Weather-Picked Special) on top of the untouched `factor_math` + `pet_evolution_gate` engine.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
_io = _load_sibling(__file__, __package__ or "", "factor", "fpack_io")
_gate = _load_sibling(__file__, __package__ or "", "factor", "pet_evolution_gate")
_store = _load_sibling(__file__, __package__ or "", "factor", "tensor_store")
_gates = _load_sibling(__file__, __package__ or "", "factor", "market_gates")
_arena = _load_sibling(__file__, __package__ or "", "factor", "strategy_arena")
_styles = _load_sibling(__file__, __package__ or "", "factor", "style_pools")

EMOTION_V2_REGIMES = _reg.EMOTION_V2_REGIMES
EMOTION_REGIME_LABELS = _reg.EMOTION_REGIME_LABELS
PET_PERSONA_REGISTRY = _gate.PET_PERSONA_REGISTRY

MIN_SIGNATURE_SAMPLE_DAYS = 60
WEATHER_TRIAL_PENALTY = 8


def compute_recipe_trial_penalty(recipe_mode: str, user_regime_count: int, user_gate_count: int = 0, style_sliced: bool = False) -> int:
    g_pen = (2 if user_gate_count > 0 else 0) + (1 if style_sliced else 0)
    if recipe_mode == "weather_special":
        return WEATHER_TRIAL_PENALTY + g_pen
    manual = (2 if user_regime_count < len(EMOTION_V2_REGIMES) else 0) + g_pen
    return (1 + manual) if recipe_mode == "slow_stew" else manual

MARKET_STALLS: Tuple[Dict[str, str], ...] = (
    {"id": "main_meat", "icon": "", "title": "趋势与买点", "hint": "决定选股大方向与低吸位置"},
    {"id": "broth_base", "icon": "", "title": "板块与主力资金", "hint": "紧跟热门主线板块与筹码成本线"},
    {"id": "side_shield", "icon": "", "title": "防大跌与稳回撤", "hint": "压住剧烈波动，少坐过山车"},
    {"id": "tonic_herb", "icon": "", "title": "财报真业绩底子", "hint": "公告次日才生效的真实盈利与现金流"},
)

# factor_id -> (stall_id, plain_condition_name, plain_flavor_note, role_kind)
INGREDIENT_META: Dict[str, Tuple[str, str, str, str]] = {
    "dl_quadrant_score": ("main_meat", "双线共振主升", "快慢双线同时朝上，顺势做多头主升段", "trend"),
    "dl_fast_slow_spread": ("main_meat", "双线加速开口", "快线甩开慢线向上冲，挑势头最猛的票", "aggressive"),
    "dl_pullback_elasticity": ("main_meat", "回踩双线能弹", "以前回踩双线总能弹起来的股性记忆", "pullback"),
    "dl_dist_to_fast": ("main_meat", "贴着快线低吸", "多头趋势里贴近快线买，不追高更踏实", "stabilizer"),
    "b1_trigger_strength": ("main_meat", "B1缩量回踩", "缩量回踩关键支撑位不破的低吸买点", "pullback"),
    "sp_skel_chip_res": ("main_meat", "骨架筹码强共振", "双轨/通道下沿与120日筹码主峰同踩托底，买在踏实支撑位", "pullback"),
    "mom_ret_20_skip5": ("main_meat", "近一月稳步领跑", "过去一个月持续走强，剔除近5天追高虚火", "trend"),
    "mom_ret_60_skip5": ("main_meat", "近一季长跑领涨", "一个季度都在走强的耐力型选手", "trend"),
    "mom_slope_20d": ("main_meat", "上涨正在提速", "近20天上涨斜率加快的右侧拐点", "aggressive"),
    "twin_exp_ret5": ("main_meat", "相似K线看涨", "历史上走势相似的图形随后5天平均表现", "trend"),
    "sec_0amv_pct": ("broth_base", "前排热门板块", "处在全市场成交最活跃的前排主线板块", "broth"),
    "sec_0amv_vel5": ("broth_base", "板块资金升温", "近5天资金正往所在板块加速流入", "aggressive"),
    "sec_stealth_accum": ("broth_base", "板块主力暗吸", "板块还没大涨，但主力资金已悄悄进场打底", "broth"),
    "chip_waterline_bias": ("broth_base", "站稳三年成本线", "股价站上三年筹码平均成本，上方套牢盘轻", "stabilizer"),
    "m5_open_close_imb": ("broth_base", "尾盘资金抢筹", "尾盘真金白银承接比早盘冲动盘更强", "broth"),
    "m5_up_vol_share_10d": ("broth_base", "分时涨放跌缩", "5分钟级别上涨放量、下跌缩量的内盘底气", "broth"),
    "vol_atr_norm_14": ("side_shield", "走势平稳低波动", "避开上蹿下跳的妖股，稳住组合回撤", "stabilizer"),
    "vol_downside_20d": ("side_shield", "少出大阴线抗跌", "专防大阴线急跌、不拦向上突破", "stabilizer"),
    "sec_crowding_60d": ("side_shield", "避开过热拥挤板块", "绕开人满为患的抱团板块，防高位踩踏", "stabilizer"),
    "kline_lower_shadow_5d": ("side_shield", "急跌下影有接盘", "盘中急跌总有买盘在底下托住", "pullback"),
    "rev_ret_5d": ("side_shield", "连跌五天博反弹", "短线急跌后的超跌反弹，单用波动较大", "reversal"),
    "rev_vol_shrink_5d": ("side_shield", "下跌缩量抛压轻", "下跌时成交量缩干，想卖的人快卖完了", "reversal"),
    "pv_turnover_z20": ("side_shield", "避开天量爆炒票", "避开散户一窝蜂扎堆爆炒的高换手烫手票", "stabilizer"),
    "pv_corr_10d": ("side_shield", "日线量价齐升", "涨时放量、跌时缩量的健康量价配合", "pullback"),
    "pv_amihud_20d": ("side_shield", "盘子轻容易拉升", "不用天量资金就能推着走的轻盈弹性", "broth"),
    "twin_mae_5d_guard": ("side_shield", "相似图形少挨跌", "参考历史相似图形的最大回撤做保护", "stabilizer"),
    "sp_anti_chase_brk": ("side_shield", "防半空追高破轨", "拦截半空悬空追高与放量跌穿下沿外轨飞刀（默认作排雷）", "stabilizer"),
    "m5_excess_skew_10d": ("side_shield", "过滤盘中冲高诱多", "避开盘中突然拉尖又砸回来的钓鱼线", "stabilizer"),
    "fund_roe_ttm": ("tonic_herb", "高ROE真盈利", "财报公告次日才生效的持续赚钱能力", "stabilizer"),
    "fund_gm_yoy": ("tonic_herb", "毛利率同比提升", "产品涨价或成本下降带来的业绩改善", "tonic"),
    "fund_ep_ttm": ("tonic_herb", "市盈率便宜划算", "股价相对于真实盈利有估值安全垫", "stabilizer"),
    "fund_bp_lf": ("tonic_herb", "净资产家底厚实", "账面净资产厚实，下跌有底线支撑", "stabilizer"),
    "fund_ocf_to_np": ("tonic_herb", "利润真收到现金", "赚到的利润有经营现金流落袋，非纸面白条", "stabilizer"),
    "fund_debt_guard": ("tonic_herb", "低负债财务轻装", "借钱少负担轻，避开高负债爆雷体质", "stabilizer"),
}


def enrich_catalog_factor(item: Dict[str, Any]) -> Dict[str, Any]:
    fid = str(item.get("factor_id") or "")
    stall_id, ing_name, note, role = INGREDIENT_META.get(
        fid, ("side_shield", item.get("cn_name", fid), item.get("description", ""), "pullback")
    )
    avail = bool(item.get("available"))
    ic60 = float(item.get("ic_60d") or 0.0)
    if not avail:
        fresh_id, fresh_label = "oos", "暂未挂载"
    elif ic60 >= 0.035:
        fresh_id, fresh_label = "hot", "近期强势"
    elif ic60 >= 0.008:
        fresh_id, fresh_label = "fresh", "近期有效"
    elif ic60 >= -0.015:
        fresh_id, fresh_label = "mild", "近期平淡"
    else:
        fresh_id, fresh_label = "stale", "近期逆风"
    return {
        **item,
        "stall_id": stall_id,
        "ingredient_name": ing_name,
        "flavor_note": note,
        "role_kind": role,
        "freshness_id": fresh_id,
        "freshness_label": fresh_label,
        "default_role": _reg.DEFAULT_FACTOR_ROLES.get(fid, "score"),
        "unlock_guide": None if avail else _gates.get_unlock_guide(str(item.get("family") or "")),
    }


def match_taster_pets(factor_ids: Sequence[str], fmap: Dict[str, Any]) -> List[Dict[str, Any]]:
    f_list = list(dict.fromkeys(factor_ids))
    if not f_list or len(f_list) > 3:
        return []
    fams = {fmap[f].family for f in f_list if f in fmap}
    fset = set(f_list)
    matched: List[Dict[str, Any]] = []
    for pet_name, spec in PET_PERSONA_REGISTRY.items():
        if fams.issubset(spec.allowed_families) and not (fset & spec.forbidden_factors):
            matched.append({"pet_name": pet_name, "style_title": spec.style_title, "preferred_slot": spec.preferred_slot})
    return matched


def diagnose_basket(
    factor_ids: Sequence[str],
    fmap: Dict[str, Any],
    clean_factors: Dict[str, np.ndarray],
    eff_univ: np.ndarray,
    *,
    selected_gates: Sequence[str] = (),
    tape: Optional[Dict[str, Any]] = None,
    factor_roles: Optional[Dict[str, str]] = None,
) -> List[Dict[str, str]]:
    """Return plain-Chinese market basket warnings & pairing guidance."""
    f_list = [f for f in dict.fromkeys(factor_ids) if f in fmap]
    notes: List[Dict[str, str]] = []
    if tape is not None and selected_gates:
        notes.extend(_gates.diagnose_market_gates(selected_gates, tape))
    if not f_list:
        return [*notes, {"level": "tip", "text": "篮子还是空的，从左侧挑 1～3 项顺眼的条件放进来，点「开始合成」即可回测。"}]

    if len(f_list) > 3:
        notes.append({
            "level": "warn",
            "text": f"条件偏多：篮子里塞了 {len(f_list)} 项条件，凑太多容易变成凑巧过拟合；且宠物试训只收 ≤3 项的精简配方。",
        })
    if factor_roles and all(factor_roles.get(f, "score") in ("filter", "veto") for f in f_list):
        notes.append({"level": "tip", "text": "当前条件全部设为了【门槛/排雷】，系统将按综合分位兜底排序；建议留 1 项设为【打分】主轴。"})

    # Pairwise empirical overlap (cross-sectional correlation on recent 60 bars)
    tail = slice(max(0, eff_univ.shape[0] - 60), eff_univ.shape[0], 2)
    u_sub = eff_univ[tail]
    flagged_pairs = set()
    for i in range(len(f_list)):
        for j in range(i + 1, len(f_list)):
            fa, fb = f_list[i], f_list[j]
            na = INGREDIENT_META.get(fa, ("", fmap[fa].cn_name, "", ""))[1]
            nb = INGREDIENT_META.get(fb, ("", fmap[fb].cn_name, "", ""))[1]
            if fa in clean_factors and fb in clean_factors:
                ma, mb = clean_factors[fa][tail], clean_factors[fb][tail]
                corrs = []
                for t in range(ma.shape[0]):
                    m = u_sub[t] & np.isfinite(ma[t]) & np.isfinite(mb[t])
                    if int(np.sum(m)) >= 20:
                        xa, xb = ma[t, m] - np.mean(ma[t, m]), mb[t, m] - np.mean(mb[t, m])
                        den = float(np.sqrt(np.sum(xa * xa) * np.sum(xb * xb)))
                        if den > 1e-12:
                            corrs.append(abs(float(np.sum(xa * xb)) / den))
                if corrs and float(np.mean(corrs)) >= 0.65:
                    pct = int(round(float(np.mean(corrs)) * 100))
                    notes.append({"level": "warn", "text": f"高度重合：【{na}】与【{nb}】实测选股重合了 {pct}%，等于重复加了两次同类条件，换掉一项效果更好。"})
                    flagged_pairs.add((fa, fb))
            if (fa, fb) not in flagged_pairs and fmap[fa].family == fmap[fb].family:
                notes.append({"level": "warn", "text": f"同类重复：【{na}】与【{nb}】属于同一细分维度，建议换一项其他分区的条件互补。"})

    roles = {INGREDIENT_META.get(f, ("", "", "", "pullback"))[3] for f in f_list}
    if "reversal" in roles and ("aggressive" in roles or "trend" in roles):
        notes.append({"level": "warn", "text": "方向打架：一边追强势领跑、一边抄短线急跌，放在一起容易互相抵消变成白开水。"})
    if "stabilizer" not in roles:
        notes.append({"level": "tip", "text": "稳回撤建议：篮子里全是进攻条件，回撤容易颠簸；搭一项【走势平稳低波动】或【贴着快线低吸】会稳很多。"})
    elif len(f_list) <= 3 and len({INGREDIENT_META.get(f, ("side_shield", "", "", ""))[0] for f in f_list}) >= 2 and not notes:
        notes.append({"level": "ok", "text": "搭配均衡：进攻主线与防跌保护互补、互不重叠，正是容易合成过关好配方的组合。"})
    return notes


def _discover_causal_weather_regimes(
    comp_sig: np.ndarray,
    open_prices: np.ndarray,
    eff_univ: np.ndarray,
    regimes: Sequence[str],
    horizon_days: int,
    min_stocks: int,
    *,
    mkt_gate_mask: Optional[np.ndarray] = None,
) -> Tuple[List[str], int, int]:
    """Strictly discover favorable regimes on FIRST half `[0..disc_end)` so `[t_mid..T)` is 100% pure OOS."""
    t_len = len(regimes)
    t_mid = max(20, t_len // 2)
    disc_end = max(12, t_mid - horizon_days - 1)
    fwd_disc = _store.compute_forward_open_returns(open_prices[:t_mid], horizon_days)
    u_disc = (eff_univ[:disc_end] & mkt_gate_mask[:disc_end, None]) if mkt_gate_mask is not None else eff_univ[:disc_end]
    ic_disc = _math.evaluate_factor_ic(
        comp_sig[:disc_end], fwd_disc[:disc_end], u_disc,
        horizon_days=horizon_days, regime_states=regimes[:disc_end], min_stocks=min_stocks,
    )
    reg_ic = ic_disc.get("regime_ic") or {}
    ranked = sorted(
        ((st, float(info.get("ic_mean", -1.0))) for st, info in reg_ic.items() if int(info.get("days", 0)) >= 5),
        key=lambda kv: kv[1],
        reverse=True,
    )
    picked = [st for st, val in ranked if val >= 0.015][:4]
    if not picked:
        picked = [st for st, _ in ranked[:2]] or ["STATE_TREND", "STATE_DIVERGE"]
    picked_ordered = [r for r in EMOTION_V2_REGIMES if r in set(picked)]
    disc_days = sum(int(reg_ic[r]["days"]) for r in picked_ordered if r in reg_ic)
    return picked_ordered, t_mid, int(disc_days)


def _classify_dish(
    *,
    recipe_id: str,
    active_days: int,
    total_days: int,
    dsr: float,
    n_trials_eff: int,
    ic_mean: float,
    icir_ann: float,
    ann_excess: float,
    max_dd: float,
    turnover: float,
    blocked_buy: float,
    max_corr: float,
    disc_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Classify dish into honest plain-Chinese grades; NEVER promote thin-sample or low-DSR dishes to SIGNATURE.

    For `weather_special`, all passed metrics (`active_days`, `dsr`, `ic_mean`, `icir_ann`, `ann_excess`, `max_dd`)
    MUST already be computed strictly on the unseen second-half OOS slice `[t_mid..T)` (zero in-sample mixing).
    """
    conf_pct = int(round(float(dsr) * 100)) if np.isfinite(dsr) else 0
    act_n = int(active_days) if np.isfinite(active_days) else 0
    tot_n = max(1, int(total_days) if np.isfinite(total_days) else 1)
    share_pct = int(round((act_n / tot_n) * 100))
    is_weather = recipe_id == "weather_special"
    sample_prefix = f"纯盲测样本 N={act_n}天(占后半程{share_pct}%)" if is_weather else f"有效样本 N={act_n}天(占{share_pct}%)"

    disc_ok = (disc_days is not None) and np.isfinite(disc_days) and int(disc_days) >= 10
    thin_sample = (act_n < MIN_SIGNATURE_SAMPLE_DAYS) or (is_weather and not disc_ok)
    dsr_ok = bool(np.isfinite(dsr) and float(dsr) >= 0.90)
    corr_finite = np.isfinite(max_corr)
    core_alpha_ok = (
        np.isfinite(ic_mean) and np.isfinite(icir_ann) and np.isfinite(ann_excess) and corr_finite
        and ic_mean >= 0.03 and abs(icir_ann) >= 0.50 and ann_excess > 0.0 and max_corr < 0.70
    )

    if not np.isfinite(ann_excess) or not np.isfinite(ic_mean) or ann_excess <= 0.0 or ic_mean < 0.01:
        ex_disp = float(ann_excess) if np.isfinite(ann_excess) else 0.0
        if is_weather and (not np.isfinite(ann_excess) or ann_excess <= 0.0 or ic_mean < 0.01):
            title, tag = "合成失败 · 盲测翻车", "后半程盲测亏钱"
            story = f"前半程挑出来的顺手行情，放到后半程未见盲测期（{sample_prefix}）扣费年化 {ex_disp*100:+.1f}%，证实属于历史看图巧合。"
        elif ic_mean >= 0.02 and ex_disp <= 0.0 and turnover >= 9.0:
            title, tag = "合成失败 · 给券商打工", "手续费吃光利润"
            story = f"选股方向其实对路，但换手太勤（年换手 {turnover:.1f} 倍），扣完 18bps 印花税滑点倒贴 {abs(ex_disp)*100:.1f}%，利润全交手续费了。"
        elif blocked_buy >= 0.08:
            title, tag = "合成失败 · 涨停买不进", "一字涨停买不进"
            story = f"看着热闹，结果 {blocked_buy*100:.1f}% 的目标票开盘直接涨停封死买不进去，实盘吃不到。"
        elif np.isfinite(max_dd) and max_dd <= -0.15:
            title, tag = "合成失败 · 回撤太伤钱", "回撤过深伤本金"
            story = f"中途最惨一口气回吐 {abs(max_dd)*100:.1f}%，波动太剧烈，建议搭一项【走势平稳低波动】压回撤。"
        elif ic_mean <= -0.01 and ex_disp < -0.025:
            title, tag = "合成失败 · 反向买亏", "越买越跑输"
            story = f"这组条件跟当前市场节奏完全拧着干，扣费年化跑输基准 {abs(ex_disp)*100:.1f}%，直接换一组条件吧。"
        else:
            title, tag = "合成失败 · 互相抵消", "条件抵消无超额"
            story = f"几项条件放在一起力道互相抵消（扣费年化 {ex_disp*100:+.1f}%），跟闭眼抓阄差不多，没合成出真超额。"
        return {
            "grade": "DARK_CUISINE",
            "status_gate": "FAIL",
            "badge_text": f"💥 {title}",
            "guard_badge": f"{sample_prefix} · 第{n_trials_eff}次合成置信 {conf_pct}% · 合成失败已拦截",
            "guard_passed": False,
            "story": story,
            "failure_tag": tag,
        }

    if thin_sample:
        return {
            "grade": "THIN_SAMPLE",
            "status_gate": "FAIL",
            "badge_text": "⚠️ 样本太少 · 禁封招牌",
            "guard_badge": f"⚠️ 薄样本 {sample_prefix}(不足{MIN_SIGNATURE_SAMPLE_DAYS}天硬门槛) · 第{n_trials_eff}次置信 {conf_pct}% · 严禁标为招牌",
            "guard_passed": False,
            "story": f"触发交易的 {act_n} 天虽有 {ann_excess*100:+.1f}% 年化超额，但有效样本不足 {MIN_SIGNATURE_SAMPLE_DAYS} 天硬门槛，极易是挑行情撞上的幸存者偏差，严禁当成招牌配方。",
            "failure_tag": "薄样本未达门槛",
        }

    if not dsr_ok:
        return {
            "grade": "OVERFIT_SUSPECT",
            "status_gate": "WARN_OVERFIT",
            "badge_text": "⚠️ 疑似凑巧 · 未过校验",
            "guard_badge": f"⚠️ {sample_prefix} · 第{n_trials_eff}次试错惩罚后置信 {conf_pct}%(需≥90%) · 未过防过拟合校验",
            "guard_passed": False,
            "story": f"扣费年化 {ann_excess*100:+.1f}% 看着诱人，但计入第 {n_trials_eff} 次试错/挑行情自由度惩罚后，防过拟合置信度仅 {conf_pct}%（未过 90% DSR 线），严禁标成招牌。",
            "failure_tag": "未过DSR防过拟合",
        }

    if not corr_finite or max_corr >= 0.70:
        c_pct = int(max_corr * 100) if corr_finite else 100
        return {
            "grade": "HOMESTYLE",
            "status_gate": "FAIL",
            "badge_text": "🙂 与单条件雷同",
            "guard_badge": f"{sample_prefix} · 防过拟合置信 {conf_pct}% · 与库内单条件重合 {c_pct}%(未封新招牌)",
            "guard_passed": False,
            "story": f"能赚钱（年化 {ann_excess*100:+.1f}%），但跟现成单个条件重合度 ≥70%，没产生 1+1>2 的新增益，未封招牌配方。",
            "failure_tag": "与单因子高度共线",
        }

    if core_alpha_ok:
        oos_txt = "（100%基于未参与挑行情的后半程纯盲测段计分）" if is_weather else ""
        return {
            "grade": "SIGNATURE",
            "status_gate": "PASS",
            "badge_text": "🏆 招牌好配方",
            "guard_badge": f"✓ {sample_prefix} · 第{n_trials_eff}次防过拟合校验通过(置信 {conf_pct}%)",
            "guard_passed": True,
            "story": f"真材实料过关！在 {sample_prefix} 里扣完 18bps 摩擦仍年化多赚 {ann_excess*100:+.1f}%（最大回吐 {max_dd*100:.1f}%）{oos_txt}，可存配方或喂给宠物盲测。",
            "failure_tag": None,
        }

    return {
        "grade": "HOMESTYLE",
        "status_gate": "FAIL",
        "badge_text": "🙂 普通可用版",
        "guard_badge": f"{sample_prefix} · 第{n_trials_eff}次置信 {conf_pct}%(选股区分度未达招牌门槛)",
        "guard_passed": False,
        "story": f"扣费后年化小赚 {ann_excess*100:+.1f}%、样本 N={act_n} 天也够数，但选股区分度离招牌门槛还差一口气（RankIC<0.03），可再搭一项趋势主条件试试。",
        "failure_tag": None,
    }


def cook_basket(
    ctx: Any, *, factors: Sequence[str], enabled_regimes: Sequence[str], selected_gates: Sequence[str] = (),
    factor_roles: Optional[Dict[str, str]] = None, mainline_only: bool, style_slice: str = "all", style_norm: str = "size_neutral",
    owner_pet: Optional[str], slot: Optional[str], asof: str, bump_trials_fn: Any, safe_pack_id_fn: Any,
) -> Dict[str, Any]:
    """Cook 3 dishes (Fast 5d, Slow 20d, Causal Weather-Picked 5d) from the market basket."""
    t0 = time.perf_counter()
    cube, fmap = _store.get_or_build_cube(ctx, asof=asof), _reg.get_factor_map()
    f_list = list(dict.fromkeys(factors))
    if not (user_regs := [r for r in enabled_regimes if r in EMOTION_V2_REGIMES]):
        raise ValueError("至少需要保留 1 种开火天气（情绪状态）")
    if not f_list:
        raise ValueError("条件篮不能为空，请至少挑 1 项选股条件")
    clean_gates: List[str] = []
    for gid in dict.fromkeys(selected_gates or ()):
        if gid not in _gates.MARKET_GATE_IDS:
            raise ValueError(f"未知大盘总闸门 ID: {gid}")
        clean_gates.append(gid)

    style_data = _styles.get_or_build_style_pools(ctx, cube)
    eff_univ, s_slice, s_norm = _styles.resolve_effective_universe(cube, style_data, mainline_only=mainline_only, style_slice=style_slice, style_norm=style_norm)
    is_sliced = s_slice != "all"
    ctag = f"{s_slice}:{s_norm}" if is_sliced else ""
    clean_factors, all_clean, uses_fund, neut_set = {}, {}, is_sliced, set()
    for fid in f_list:
        if (sp := fmap.get(fid)) is None:
            raise ValueError(f"未知选股条件 ID: {fid}")
        if fid not in cube["factor_idx"]:
            raise ValueError(f"条件【{sp.cn_name}】尚未挂载：{cube['unavailable'].get(fid, '暂缺数据')}")
        neut_set.add(sp.default_neutralize)
        uses_fund = uses_fund or (sp.tier == "C_PIT_FUNDAMENTAL")
        base_cf = _store.get_clean_factor_matrix(cube, fid, sp.default_neutralize, mainline_only=mainline_only)
        all_clean[fid] = base_cf
        clean_factors[fid] = _store.get_clean_factor_matrix(cube, fid, sp.default_neutralize, mainline_only=mainline_only, custom_univ=eff_univ, cache_tag=ctag) if is_sliced else base_cf

    clean_roles = {k: str(v) for k, v in (factor_roles or {}).items() if k in clean_factors and v in ("filter", "veto")}
    tape = _gates.get_or_build_market_tape(ctx, cube)
    mkt_mask_full = _gates.build_combined_gate_mask(tape, clean_gates)
    gate_label_map = {g[0]: g[1] for g in _gates.MARKET_GATE_SPECS}
    gate_labels = [gate_label_map[g] for g in clean_gates]

    _, eff_ts14, _ = _store.resolve_effective_clock(ctx, asof)
    f_key, ml_bit = ",".join(sorted(f_list)), int(bool(mainline_only))
    v16_ext = (f"|g:{','.join(sorted(clean_gates))}" if clean_gates else "") + (f"|r:{','.join(f'{k}:{v}' for k, v in sorted(clean_roles.items()))}" if clean_roles else "") + (f"|s:{ctag}" if is_sliced else "")
    trial_sig = f"{f_key}|{','.join(sorted(user_regs))}|{ml_bit}{v16_ext}"
    weather_sig = f"weather|{f_key}|{ml_bit}{v16_ext}"
    base_trials = int(bump_trials_fn(ctx, cube["is_replay"], cube["cutoff_d8"], eff_ts14, trial_sig, (weather_sig,)))

    min_stks = 10 if (is_sliced or mainline_only or len(cube["codes"]) < 60) else 30
    comp_sig, weights = _arena.apply_factor_roles(clean_factors, eff_univ, clean_roles)
    all_univ = (cube["universe_mask"] & cube["mainline_mask"]) if mainline_only else cube["universe_mask"]
    all_sig = _arena.apply_factor_roles(all_clean, all_univ, clean_roles)[0] if is_sliced else comp_sig
    basket_notes = diagnose_basket(f_list, fmap, clean_factors, eff_univ, selected_gates=clean_gates, tape=tape, factor_roles=clean_roles)
    matched_pets = match_taster_pets(f_list, fmap)

    tail = slice(max(0, len(cube["dates"]) - 60), len(cube["dates"]), 3)
    ref_zoo = {fid: cube["tensor"][tail, :, idx].astype(np.float64) for fid, idx in cube["factor_idx"].items() if fid not in clean_factors}
    red_res = _math.check_zoo_redundancy(comp_sig[tail], ref_zoo, eff_univ[tail], max_corr=0.70, min_stocks=min_stks)
    neut_tag = next(iter(neut_set)) if len(neut_set) == 1 else "ind_and_size"

    weather_regs, t_mid, disc_days = _discover_causal_weather_regimes(
        comp_sig, cube["open_prices"], eff_univ, cube["regimes"], 5, min_stks,
        mkt_gate_mask=mkt_mask_full if clean_gates else None,
    )
    t_len, g_cnt = len(cube["dates"]), len(clean_gates)
    g_sub = f"（已叠加大盘锁：{'+'.join(gate_labels)}）" if gate_labels else ""

    s_lbl = _styles.STYLE_POOL_LABELS[s_slice]
    s_sub = f" · 仅做【{s_lbl}】" if is_sliced else ""
    recipe_specs = [
        ("fast_stir", "⚡ 短线快做版", f"T+1 开盘拿 5 天，测短线爆发力{s_sub}{g_sub}", 5, user_regs, base_trials + compute_recipe_trial_penalty("fast_stir", len(user_regs), g_cnt, is_sliced), slice(0, t_len), None),
        ("slow_stew", "🛡️ 波段慢拿版", f"T+1 开盘拿 20 天，少换手省手续费{s_sub}{g_sub}", 20, user_regs, base_trials + compute_recipe_trial_penalty("slow_stew", len(user_regs), g_cnt, is_sliced), slice(0, t_len), None),
        ("weather_special", "🌤️ 挑天特调版", f"前半程选顺手行情、仅用后半程未见盲测期计分{s_sub}（含+{compute_recipe_trial_penalty('weather_special', len(user_regs), g_cnt, is_sliced)}次惩罚）", 5, weather_regs, base_trials + compute_recipe_trial_penalty("weather_special", len(user_regs), g_cnt, is_sliced), slice(t_mid, t_len), disc_days),
    ]

    has_pet = owner_pet in PET_PERSONA_REGISTRY
    eff_pet = owner_pet if has_pet else (matched_pets[0]["pet_name"] if matched_pets else None)
    eff_slot = slot or (PET_PERSONA_REGISTRY[eff_pet].preferred_slot if eff_pet in PET_PERSONA_REGISTRY else "pool_filter")
    dishes: List[Dict[str, Any]] = []

    for r_id, r_title, r_sub, h_days, regs, n_tr_eff, sl_ev, w_disc_days in recipe_specs:
        sig_s, op_s, univ_s = comp_sig[sl_ev], cube["open_prices"][sl_ev], eff_univ[sl_ev]
        cb_s, cs_s, regs_s, dates_s = cube["can_buy_open"][sl_ev], cube["can_sell_open"][sl_ev], cube["regimes"][sl_ev], cube["dates"][sl_ev]
        sl_dec = slice(max(0, len(dates_s) - 130), len(dates_s))
        ic_decay: Dict[str, float] = {}
        for dh in (1, 5, 10, 20):
            if len(dates_s[sl_dec]) > dh + 5:
                fd_dec = _store.compute_forward_open_returns(op_s[sl_dec], dh)
                ic_decay[str(dh)] = round(float(_math.evaluate_factor_ic(sig_s[sl_dec], fd_dec, univ_s[sl_dec], horizon_days=dh, min_stocks=min_stks)["ic_mean"]), 5)
            else:
                ic_decay[str(dh)] = 0.0
        fwd_s = _store.compute_forward_open_returns(op_s, h_days)
        gate_mask = np.array([r in set(regs) for r in regs_s], dtype=bool) & mkt_mask_full[sl_ev]
        ic_all = _math.evaluate_factor_ic(sig_s, fwd_s, univ_s, horizon_days=h_days, regime_states=regs_s, min_stocks=min_stks)
        gated_univ = univ_s & gate_mask[:, None]
        ic_gated = _math.evaluate_factor_ic(sig_s, fwd_s, gated_univ, horizon_days=h_days, min_stocks=min_stks)
        reg_ic_map = ic_all["regime_ic"]
        active_ic_days = int(ic_gated["valid_days"])
        eff_ic_mean = float(ic_gated["ic_mean"])
        eff_icir_ann = float(ic_gated["icir_ann"])
        bt_res = _math.simulate_quantile_backtest(
            sig_s, op_s, univ_s, cb_s, cs_s,
            horizon_days=h_days, active_regime_mask=gate_mask, min_stocks=min_stks,
        )
        total_seg_days = max(1, len(dates_s) - 2)
        active_bt_days = int(np.sum(gate_mask[1:-1])) if len(gate_mask) > 2 else active_ic_days
        sample_n = min(active_bt_days, active_ic_days) if active_ic_days > 0 else 0
        dsr_full = _gate.compute_deflated_sharpe_ratio(
            float(bt_res["excess_sharpe"]),
            max(20, len(bt_res["excess_daily_returns"])),
            int(n_tr_eff),
            skewness=float(bt_res["skewness"]),
            raw_kurtosis=float(bt_res["raw_kurtosis"]),
        )
        ex_r = np.asarray(bt_res["excess_daily_returns"], dtype=np.float64)
        act_r = ex_r[np.abs(ex_r) > 1e-12]
        if sample_n < MIN_SIGNATURE_SAMPLE_DAYS or (r_id == "weather_special" and (w_disc_days is None or w_disc_days < 10)):
            dsr_val = 0.0
        elif bool(clean_gates) or len(regs) < len(EMOTION_V2_REGIMES) or r_id == "weather_special":
            if len(act_r) >= 5 and float(np.std(act_r, ddof=1)) > 1e-12 and sample_n > 0:
                sr_act = float(np.mean(act_r) / np.std(act_r, ddof=1) * np.sqrt(242.0))
                dsr_act = _gate.compute_deflated_sharpe_ratio(sr_act, max(20, sample_n), int(n_tr_eff))
                dsr_val = min(dsr_full, dsr_act)
            else:
                dsr_val = 0.0
        else:
            dsr_val = dsr_full

        verdict = _classify_dish(
            recipe_id=r_id,
            active_days=sample_n,
            total_days=total_seg_days,
            dsr=dsr_val,
            n_trials_eff=int(n_tr_eff),
            ic_mean=float(eff_ic_mean),
            icir_ann=float(eff_icir_ann),
            ann_excess=float(bt_res["ann_excess_return"]),
            max_dd=float(bt_res["excess_max_dd"]),
            turnover=float(bt_res["ann_one_way_turnover"]),
            blocked_buy=float(bt_res["tradability_audit"]["blocked_buy_ratio"]),
            max_corr=float(red_res["max_abs_corr"]),
            disc_days=w_disc_days,
        )
        f_hash = _io.compute_formula_hash(weights, neut_tag, h_days, clean_roles, clean_gates, s_slice, s_norm)
        full_hash = hashlib.sha256(f"{r_id}|{f_hash}|{','.join(sorted(regs))}|{int(bool(mainline_only))}{v16_ext}".encode("utf-8")).hexdigest()[:12]
        pack_id = safe_pack_id_fn(cube["cutoff_d8"], full_hash)
        muted_regs = [r for r in EMOTION_V2_REGIMES if r not in set(regs)]
        metrics = {
            "valid_days": int(sample_n), "total_window_days": int(total_seg_days), "recipe_mode": r_id,
            "selected_gates": clean_gates, "factor_roles": clean_roles, "style_slice": s_slice, "style_norm": s_norm,
            "ic_mean": round(float(eff_ic_mean), 5), "ic_std": round(float(ic_gated["ic_std"]), 5),
            "icir": round(float(ic_gated["icir"]), 4), "icir_ann": round(float(eff_icir_ann), 4),
            "nw_t_stat": round(float(ic_gated["nw_t_stat"]), 3), "ic_pos_rate": round(float(ic_gated["ic_pos_rate"]), 4),
            "ann_top_net_return": round(float(bt_res["ann_top_net_return"]), 5),
            "ann_excess_return": round(float(bt_res["ann_excess_return"]), 5),
            "excess_sharpe": round(float(bt_res["excess_sharpe"]), 4),
            "excess_max_dd": round(float(bt_res["excess_max_dd"]), 5),
            "monotonicity": round(float(bt_res["monotonicity"]), 4),
            "ann_one_way_turnover": round(float(bt_res["ann_one_way_turnover"]), 3),
            "skewness": round(float(bt_res["skewness"]), 4), "raw_kurtosis": round(float(bt_res["raw_kurtosis"]), 4),
            "n_trials": int(n_tr_eff), "dsr": round(float(dsr_val), 4),
            "max_zoo_corr": round(float(red_res["max_abs_corr"]), 4),
            "cost_round_trip_bps": float(bt_res["tradability_audit"]["cost_round_trip_bps"]),
            "regime_ic": reg_ic_map, "discovery_days": w_disc_days,
        }
        pet_md = _io.render_pet_card_md(
            pack_id, "local_fast", verdict["status_gate"], cube["cutoff_iso"], h_days,
            metrics["cost_round_trip_bps"], weights, metrics, regs, muted_regs,
            owner_pet=eff_pet, slot=eff_slot if eff_pet else None,
            factor_roles=clean_roles, selected_gates=clean_gates, style_slice=s_slice, style_norm=s_norm,
        )
        dishes.append({
            "dish_id": r_id, "title": r_title, "subtitle": r_sub, "pack_id": pack_id,
            "dish_factors": f_list, "factor_roles": clean_roles, "selected_gates": clean_gates, "selected_gate_labels": gate_labels,
            "style_slice": s_slice, "style_norm": s_norm, "style_label": s_lbl,
            "horizon_days": h_days, "neutralize_mode": neut_tag, "enabled_regimes": regs,
            "enabled_regime_labels": [EMOTION_REGIME_LABELS.get(r, r) for r in regs],
            "muted_regimes": muted_regs, "sample_days": int(sample_n), "total_days": int(total_seg_days),
            "discovery_days": w_disc_days, **verdict, "weights": weights,
            "metrics": metrics, "q_terminal_returns": bt_res["q_terminal_returns"],
            "tradability_audit": bt_res["tradability_audit"], "ic_decay": ic_decay,
            "redundancy": {"passed": red_res["passed"], "max_abs_corr": red_res["max_abs_corr"], "conflict_factor": red_res["conflict_factor"]},
            "curves": {
                "dates": [_store.d8_to_iso(d) for d in dates_s[1:-1]],
                "q_navs": [[round(float(v), 5) for v in row] for row in bt_res["q_navs"]],
                "bench_nav": [round(float(v), 5) for v in bt_res["bench_nav"]],
                "excess_nav": [round(float(v), 5) for v in bt_res["excess_nav"]],
            },
            "pet_card_md": pet_md,
        })

    rank_order = {"SIGNATURE": 0, "HOMESTYLE": 1, "OVERFIT_SUSPECT": 2, "THIN_SAMPLE": 3, "DARK_CUISINE": 4}
    best = min(dishes, key=lambda d: (rank_order.get(d["grade"], 9), -float(d["metrics"]["ann_excess_return"])))
    best_gmask = np.array([r in set(best["enabled_regimes"]) for r in cube["regimes"]], dtype=bool) & mkt_mask_full
    contrast = _styles.evaluate_style_contrast(
        all_sig, cube, style_data, is_continuous_sig=True, horizon_days=int(best["horizon_days"]),
        active_day_mask=best_gmask, mainline_only=mainline_only, style_norm=s_norm,
    )
    return {
        "ok": True, "asof": cube["cutoff_iso"], "is_replay": cube["is_replay"], "mainline_only": mainline_only,
        "style_slice": s_slice, "style_norm": s_norm, "style_label": s_lbl, "style_contrast": contrast,
        "basket_factors": f_list, "selected_gates": clean_gates, "factor_roles": clean_roles,
        "basket_notes": basket_notes, "matched_pets": matched_pets,
        "recommended_dish_id": best["dish_id"], "dishes": dishes,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }

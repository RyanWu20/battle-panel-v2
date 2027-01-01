"""panel-v2 Quantitative Factor Workbench V1 — 3-Tier 32-Factor Orthogonal Registry."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Literal, Tuple

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_math = _load_sibling(__file__, __package__ or "", "factor", "factor_math")
NeutralizeMode = _math.NeutralizeMode

FactorTier = Literal["A_NATIVE_STRUCTURAL", "B_CLEAN_PV_5M", "C_PIT_FUNDAMENTAL"]


@dataclass(frozen=True)
class FactorSpec:
    factor_id: str
    cn_name: str
    tier: FactorTier
    family: str
    direction: int
    default_neutralize: NeutralizeMode
    pit_source: str
    description: str


FACTOR_ZOO_CATALOG: Tuple[FactorSpec, ...] = (
    # Tier A: panel-v2 Native Structural Alpha (12 factors)
    FactorSpec("dl_quadrant_score", "双线四象限状态分", "A_NATIVE_STRUCTURAL", "dual_line", 1, "none",
               "kline_v0.9.75::skeleton", "多头共振/多头回档/震荡包络/空头反抽/空头压制有序编码(4快x4慢共识池)"),
    FactorSpec("dl_fast_slow_spread", "双线快慢张口度", "A_NATIVE_STRUCTURAL", "dual_line", 1, "size_only",
               "kline_v0.9.75::skeleton", "(快线-慢线)/慢线，衡量自适应主升趋势斜率与发散度"),
    FactorSpec("dl_pullback_elasticity", "双线历史回踩弹性", "A_NATIVE_STRUCTURAL", "dual_line", 1, "none",
               "kline_v0.9.75::swingPct", "过去320根K线有效快踩/慢撑后的因果反弹幅度均值"),
    FactorSpec("dl_dist_to_fast", "收盘偏离自适应快线", "A_NATIVE_STRUCTURAL", "dual_line", -1, "none",
               "kline_v0.9.75::fastLine", "多头状态下贴近快线的低吸安全垫度量"),
    FactorSpec("sec_0amv_pct", "板块同级活跃市值分位", "A_NATIVE_STRUCTURAL", "sector_0amv", 1, "none",
               "amv_board.db::sector_daily", "所属L2/L3主板块0–100同级分位(查询强制date前缀过滤)"),
    FactorSpec("sec_0amv_vel5", "板块5日分位迁移速度", "A_NATIVE_STRUCTURAL", "sector_0amv", 1, "none",
               "amv_board.db::board_flow.pct", "基于board_flow.pct复利连乘的5日分位跃迁斜率(避开2025-08-27断层)"),
    FactorSpec("sec_stealth_accum", "板块暗中吸筹溢价", "A_NATIVE_STRUCTURAL", "sector_0amv", 1, "none",
               "sector_v2.1::ranking", "板块amv_pct相对real_pct的正向背离度(主力资金先行吸筹)"),
    FactorSpec("sec_crowding_60d", "板块60日四因子拥挤度", "A_NATIVE_STRUCTURAL", "sector_crowding", -1, "none",
               "sector_v2.0::mainline", "60日PIT滚动拥挤度百分位，>90分位触发高危预警"),
    FactorSpec("chip_waterline_bias", "三年筹码活水线偏离", "A_NATIVE_STRUCTURAL", "chip_waterline", 1, "size_only",
               "kline::chip_waterline_3y", "现价相对3年筹码活水线的突破/支撑净空间"),
    FactorSpec("b1_trigger_strength", "B1结构低吸强度分", "A_NATIVE_STRUCTURAL", "b1_structure", 1, "none",
               "panel_v2::screener_b1", "缩量回踩关键均线结构且多头未破位的B1综合触发强度"),
    FactorSpec("twin_exp_ret5", "16维历史孪生期望收益", "A_NATIVE_STRUCTURAL", "twin_mae", 1, "size_only",
               "twin_mae_ref.npz", "历史相似K线簇未来5日经验超额收益中位数"),
    FactorSpec("twin_mae_5d_guard", "历史孪生5日最大逆向波动", "A_NATIVE_STRUCTURAL", "twin_mae", -1, "size_only",
               "twin_mae_ref.npz::mae_5d_o", "T+1开盘入场后5日内最大回撤分位(赔率分母与风控止损锚)"),
    FactorSpec("sp_skel_chip_res", "骨架筹码强共振", "A_NATIVE_STRUCTURAL", "spatial_resonance", 1, "none",
               "kline_v0.9.79::skeleton_x_cyq120", "因果双轨/通道下沿与120日换手衰减筹码主峰静态共振度(支持打分/门槛)"),
    FactorSpec("sp_anti_chase_brk", "防半空追高破轨", "A_NATIVE_STRUCTURAL", "spatial_guard", 1, "none",
               "kline_v0.9.79::anti_midair_g4", "拦截半空悬空追高与当日放量跌穿骨架外轨/空头压制飞刀(默认排雷)"),

    # Tier B: Clean Price-Volume & 5m Microstructure (14 factors)
    FactorSpec("rev_ret_5d", "5日短期反转", "B_CLEAN_PV_5M", "reversal_short", -1, "ind_and_size",
               "arena_qfq::daily", "剔除行业市值共性后的5日超跌均值回归"),
    FactorSpec("rev_vol_shrink_5d", "5日缩量回撤比", "B_CLEAN_PV_5M", "reversal_short", -1, "ind_and_size",
               "arena_qfq::daily", "下跌日成交量相对20日均量萎缩程度(抛压枯竭信号)"),
    FactorSpec("mom_ret_20_skip5", "20日动量(剔近5日)", "B_CLEAN_PV_5M", "momentum_clean", 1, "ind_and_size",
               "arena_qfq::daily", "跳过近5日反转噪音后的中期纯粹趋势动量"),
    FactorSpec("mom_ret_60_skip5", "60日中期趋势动量", "B_CLEAN_PV_5M", "momentum_clean", 1, "ind_and_size",
               "arena_qfq::daily", "季度级别强势股趋势延续因子"),
    FactorSpec("mom_slope_20d", "20日动量加速度斜率", "B_CLEAN_PV_5M", "momentum_clean", 1, "ind_and_size",
               "arena_qfq::daily", "动量变化率，识别右侧加速拐点"),
    FactorSpec("pv_turnover_z20", "20日异常换手率Z值", "B_CLEAN_PV_5M", "pv_clean", -1, "ind_and_size",
               "arena_qfq::daily", "度量散户过度交易与彩票型追高热度"),
    FactorSpec("pv_corr_10d", "10日量价秩相关", "B_CLEAN_PV_5M", "pv_clean", 1, "ind_and_size",
               "arena_qfq::daily", "价涨量增/价跌量缩的健康量价配合度"),
    FactorSpec("pv_amihud_20d", "20日非流动性补偿", "B_CLEAN_PV_5M", "pv_clean", 1, "ind_and_size",
               "arena_qfq::daily", "单位成交额推动的价格冲击弹性(市值中性化后)"),
    FactorSpec("vol_atr_norm_14", "14日标准化真实波幅", "B_CLEAN_PV_5M", "low_vol", -1, "ind_and_size",
               "arena_qfq::daily", "A股低波动异象核心度量，规避暴涨暴跌妖股"),
    FactorSpec("vol_downside_20d", "20日下行半方差波动", "B_CLEAN_PV_5M", "low_vol", -1, "ind_and_size",
               "arena_qfq::daily", "仅惩罚负收益波动，保留向上突破弹性"),
    FactorSpec("kline_lower_shadow_5d", "5日下影线承接比", "B_CLEAN_PV_5M", "kline_shadow", 1, "ind_and_size",
               "arena_qfq::daily", "盘中急跌后下方买盘真实承接力度"),
    FactorSpec("m5_open_close_imb", "早尾盘30分钟资金失衡", "B_CLEAN_PV_5M", "intraday_5m", 1, "ind_and_size",
               "panel_5m_compact.npz", "尾盘机构定价资金相对早盘情绪资金的净超额强度"),
    FactorSpec("m5_excess_skew_10d", "10日五分钟超额偏度", "B_CLEAN_PV_5M", "intraday_5m", -1, "ind_and_size",
               "panel_5m_compact.npz", "识别日内脉冲诱多型右偏分布与稳步推升分布"),
    FactorSpec("m5_up_vol_share_10d", "10日五分钟放量上攻占比", "B_CLEAN_PV_5M", "intraday_5m", 1, "ind_and_size",
               "panel_5m_compact.npz", "上涨5分钟K线成交量占全天总成交量比例"),

    # Tier C: Announcement-Date PIT Fundamentals (6 factors)
    FactorSpec("fund_ep_ttm", "市盈率倒数(EP_TTM)", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "严格按财报实际公告日次日生效的滚动盈利收益率"),
    FactorSpec("fund_bp_lf", "市净率倒数(BP_LF)", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "行业市值中性化后的个股真实账面安全垫"),
    FactorSpec("fund_roe_ttm", "净资产收益率(ROE_TTM)", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "核心盈利质量锚，公告日PIT对齐杜绝提前4个月泄密"),
    FactorSpec("fund_gm_yoy", "毛利率同比改善", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "反映产品竞争格局与景气拐点的边际毛利扩张"),
    FactorSpec("fund_ocf_to_np", "经营现金流净利含金量", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "剔除纸面应收账款虚增利润后的真实现金回款质量"),
    FactorSpec("fund_debt_guard", "有息负债财务安全分", "C_PIT_FUNDAMENTAL", "pit_fundamental", 1, "ind_and_size",
               "financial_pit::ann_date+1d", "资产负债率逆向安全垫，过滤高杠杆信用尾部风险"),
)

EMOTION_V2_REGIMES: Tuple[str, ...] = (
    "STATE_FREEZE",
    "STATE_RECOVERY",
    "STATE_TREND",
    "STATE_HEAT",
    "STATE_DIVERGE",
    "STATE_CHAOS",
)

EMOTION_REGIME_LABELS: Dict[str, str] = {
    "STATE_FREEZE": "冰点观望",
    "STATE_RECOVERY": "试错修复",
    "STATE_TREND": "主升顺风",
    "STATE_HEAT": "亢奋锁盈",
    "STATE_DIVERGE": "分歧回踩",
    "STATE_CHAOS": "逆风混沌",
}


DEFAULT_FACTOR_ROLES: Dict[str, str] = {
    "sp_anti_chase_brk": "veto",
}


def get_factor_map() -> Dict[str, FactorSpec]:
    return {f.factor_id: f for f in FACTOR_ZOO_CATALOG}


def list_factors_for_family(family: str) -> List[FactorSpec]:
    return [f for f in FACTOR_ZOO_CATALOG if f.family == family]

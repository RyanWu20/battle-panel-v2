// factor 工作台 V1.5 · 零术语零菜名污染的选股条件映射、篮子实时互补/冲突导购与推荐组合（纯前端零副作用 · <= 140 行）
export const DEFAULT_STALLS = [
  { id: 'main_meat', icon: '', title: '趋势与买点', hint: '决定选股大方向与低吸位置' },
  { id: 'broth_base', icon: '', title: '板块与主力资金', hint: '紧跟热门主线板块与筹码成本线' },
  { id: 'side_shield', icon: '', title: '防大跌与稳回撤', hint: '压住剧烈波动，少坐过山车' },
  { id: 'tonic_herb', icon: '', title: '财报真业绩底子', hint: '公告次日才生效的真实盈利与现金流' },
];

export const FALLBACK_ING = {
  dl_quadrant_score: ['main_meat', '双线共振主升', '快慢双线同时朝上，顺势做多头主升段', 'trend'],
  dl_fast_slow_spread: ['main_meat', '双线加速开口', '快线甩开慢线向上冲，挑势头最猛的票', 'aggressive'],
  dl_pullback_elasticity: ['main_meat', '回踩双线能弹', '以前回踩双线总能弹起来的股性记忆', 'pullback'],
  dl_dist_to_fast: ['main_meat', '贴着快线低吸', '多头趋势里贴近快线买，不追高更踏实', 'stabilizer'],
  b1_trigger_strength: ['main_meat', 'B1缩量回踩', '缩量回踩关键支撑位不破的低吸买点', 'pullback'],
  mom_ret_20_skip5: ['main_meat', '近一月稳步领跑', '过去一个月持续走强，剔除近5天追高虚火', 'trend'],
  mom_ret_60_skip5: ['main_meat', '近一季长跑领涨', '一个季度都在走强的耐力型选手', 'trend'],
  mom_slope_20d: ['main_meat', '上涨正在提速', '近20天上涨斜率加快的右侧拐点', 'aggressive'],
  twin_exp_ret5: ['main_meat', '相似K线看涨', '历史上走势相似的图形随后5天平均表现', 'trend'],
  sec_0amv_pct: ['broth_base', '前排热门板块', '处在全市场成交最活跃的前排主线板块', 'broth'],
  sec_0amv_vel5: ['broth_base', '板块资金升温', '近5天资金正往所在板块加速流入', 'aggressive'],
  sec_stealth_accum: ['broth_base', '板块主力暗吸', '板块还没大涨，但主力资金已悄悄进场打底', 'broth'],
  chip_waterline_bias: ['broth_base', '站稳三年成本线', '股价站上三年筹码平均成本，上方套牢盘轻', 'stabilizer'],
  m5_open_close_imb: ['broth_base', '尾盘资金抢筹', '尾盘真金白银承接比早盘冲动盘更强', 'broth'],
  m5_up_vol_share_10d: ['broth_base', '分时涨放跌缩', '5分钟级别上涨放量、下跌缩量的内盘底气', 'broth'],
  vol_atr_norm_14: ['side_shield', '走势平稳低波动', '避开上蹿下跳的妖股，稳住组合回撤', 'stabilizer'],
  vol_downside_20d: ['side_shield', '少出大阴线抗跌', '专防大阴线急跌、不拦向上突破', 'stabilizer'],
  sec_crowding_60d: ['side_shield', '避开过热拥挤板块', '绕开人满为患的抱团板块，防高位踩踏', 'stabilizer'],
  kline_lower_shadow_5d: ['side_shield', '急跌下影有接盘', '盘中急跌总有买盘在底下托住', 'pullback'],
  rev_ret_5d: ['side_shield', '连跌五天博反弹', '短线急跌后的超跌反弹，单用波动较大', 'reversal'],
  rev_vol_shrink_5d: ['side_shield', '下跌缩量抛压轻', '下跌时成交量缩干，想卖的人快卖完了', 'reversal'],
  pv_turnover_z20: ['side_shield', '避开天量爆炒票', '避开散户一窝蜂扎堆爆炒的高换手烫手票', 'stabilizer'],
  pv_corr_10d: ['side_shield', '日线量价齐升', '涨时放量、跌时缩量的健康量价配合', 'pullback'],
  pv_amihud_20d: ['side_shield', '盘子轻容易拉升', '不用天量资金就能推着走的轻盈弹性', 'broth'],
  twin_mae_5d_guard: ['side_shield', '相似图形少挨跌', '参考历史相似图形的最大回撤做保护', 'stabilizer'],
  m5_excess_skew_10d: ['side_shield', '过滤盘中冲高诱多', '避开盘中突然拉尖又砸回来的钓鱼线', 'stabilizer'],
  fund_roe_ttm: ['tonic_herb', '高ROE真盈利', '财报公告次日才生效的持续赚钱能力', 'stabilizer'],
  fund_gm_yoy: ['tonic_herb', '毛利率同比提升', '产品涨价或成本下降带来的业绩改善', 'tonic'],
  fund_ep_ttm: ['tonic_herb', '市盈率便宜划算', '股价相对于真实盈利有估值安全垫', 'stabilizer'],
  fund_bp_lf: ['tonic_herb', '净资产家底厚实', '账面净资产厚实，下跌有底线支撑', 'stabilizer'],
  fund_ocf_to_np: ['tonic_herb', '利润真收到现金', '赚到的利润有经营现金流落袋，非纸面白条', 'stabilizer'],
  fund_debt_guard: ['tonic_herb', '低负债财务轻装', '借钱少负担轻，避开高负债爆雷体质', 'stabilizer'],
};

export const CHEF_PRESETS = [
  { label: '稳健低吸三件套（鲸鱼娘偏好）', factors: ['dl_dist_to_fast', 'vol_atr_norm_14', 'fund_roe_ttm'] },
  { label: '缩量站稳轻盘组（Kimi娘偏好）', factors: ['b1_trigger_strength', 'chip_waterline_bias', 'pv_amihud_20d'] },
  { label: '超跌承接潜伏组（小狐狸偏好）', factors: ['rev_ret_5d', 'kline_lower_shadow_5d', 'sec_stealth_accum'] },
  { label: '双线抗跌绩优组（GPT娘偏好）', factors: ['dl_quadrant_score', 'vol_downside_20d', 'fund_roe_ttm'] },
];

export function resolveIngredient(f) {
  const fb = FALLBACK_ING[f.factor_id] || ['side_shield', f.cn_name || f.factor_id, f.description || '', 'pullback'];
  const ic = Number(f.ic_60d) || 0;
  let freshId = f.freshness_id;
  let freshLbl = f.freshness_label;
  if (!freshId) {
    if (!f.available) { freshId = 'oos'; freshLbl = '暂未挂载'; }
    else if (ic >= 0.035) { freshId = 'hot'; freshLbl = '近期强势'; }
    else if (ic >= 0.008) { freshId = 'fresh'; freshLbl = '近期有效'; }
    else if (ic >= -0.015) { freshId = 'mild'; freshLbl = '近期平淡'; }
    else { freshId = 'stale'; freshLbl = '近期逆风'; }
  }
  return {
    ...f,
    stall_id: f.stall_id || fb[0],
    ingredient_name: f.ingredient_name || fb[1],
    flavor_note: f.flavor_note || fb[2],
    role_kind: f.role_kind || fb[3],
    freshness_id: freshId,
    freshness_label: freshLbl,
  };
}

export function analyzeBasketClient(selectedIds, factorsCatalog) {
  const fmap = new Map((factorsCatalog || []).map((raw) => {
    const it = resolveIngredient(raw);
    return [it.factor_id, it];
  }));
  const picked = (selectedIds || []).map((id) => fmap.get(id)).filter(Boolean);
  if (!picked.length) {
    return [{ level: 'tip', text: '篮子还是空的，点左侧卡片把 1～3 项顺眼的条件放进来就能自动合成测试。' }];
  }
  const notes = [];
  if (picked.length > 3) {
    notes.push({ level: 'warn', text: `条件偏多：已放 ${picked.length} 项条件，凑太多容易变成凑巧过拟合；且宠物试训只收 ≤3 项的精简配方。` });
  }
  const famSeen = new Map();
  for (const it of picked) {
    if (famSeen.has(it.family)) {
      notes.push({ level: 'warn', text: `同类重复：【${famSeen.get(it.family)}】与【${it.ingredient_name}】同属一类维度，白占一个位置，换一项其他分区条件互补更好。` });
    } else {
      famSeen.set(it.family, it.ingredient_name);
    }
  }
  const roles = new Set(picked.map((x) => x.role_kind));
  if (roles.has('reversal') && (roles.has('aggressive') || roles.has('trend'))) {
    notes.push({ level: 'warn', text: '方向打架：一边追强势领跑、一边抄短线急跌，放在一起容易互相抵消变成白开水。' });
  }
  if (!roles.has('stabilizer')) {
    notes.push({ level: 'tip', text: '稳回撤建议：篮子里全是进攻条件，回撤容易颠簸；搭一项【走势平稳低波动】或【贴着快线低吸】会稳很多。' });
  } else if (picked.length <= 3 && notes.length === 0 && new Set(picked.map((x) => x.stall_id)).size >= 2) {
    notes.push({ level: 'ok', text: '搭配均衡：进攻主线与防跌保护互补、互不重叠，正是容易合成招牌好配方的组合。' });
  }
  return notes;
}

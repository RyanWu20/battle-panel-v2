// factor 工作台 V1.9 · 股性池/底盘战法/大盘闸门/34项选股条件元数据与零工程师碎碎念配伍导购（<= 280 行）
export const DEFAULT_STYLE_POOLS = [
  { pool_id: 'all', label: '全池', desc: '全市场可交易池（总市值≥40亿非ST）', available: true },
  { pool_id: 'dividend', label: '🛡️ 红利低波', desc: '真分红高股息+低波动，险资社保收息防守池', available: true },
  { pool_id: 'whitehorse', label: '🏛️ 绩优白马', desc: '机构重仓+高ROE厚现金流，成熟核心底仓池', available: true },
  { pool_id: 'growth', label: '🚀 机构成长', desc: '机构抱团+营收净利高增长，景气趋势主升池', available: true },
  { pool_id: 'hotmoney', label: '⚡ 游资弹性', desc: '机构持仓轻+换手活跃，游资散户合力进攻池', available: true },
];

export const DEFAULT_STYLE_NORMS = [
  { id: 'size_neutral', label: '同市值档', desc: '在同市值档位内比机构持仓，大中小盘公平入池（推荐）' },
  { id: 'raw_share', label: '原始重仓', desc: '按全市场机构持仓分位切分，偏向传统大市值核心票' },
];

export const BUILTIN_PLAYBOOK_SHELF = [
  { strategy_id: 'universe_default', label: '全市场自由合成', htag: '自由', default_horizon: 5, desc: '不限底盘战法，在股票池内直接合成短线、波段与挑天 3 套方案' },
  { strategy_id: 'sel:b1', label: 'B1 缩量低吸', htag: '10日', default_horizon: 10, desc: '双线多头+缩量回踩支撑且J值低位转强' },
  { strategy_id: 'sel:b2', label: 'B2 放量突破', htag: '20日', default_horizon: 20, desc: '多头趋势+放量实体阳线突破起跳' },
  { strategy_id: 'sel:b3', label: 'B3 强势中继', htag: '5日', default_horizon: 5, desc: 'B2放量突破次日缩量企稳不破阳线实体的右侧中继' },
  { strategy_id: 'sel:brick', label: '砖形图转强', htag: '10日', default_horizon: 10, desc: '均线多头下绿砖缩量转红砖反包确立' },
  { strategy_id: 'sel:needle', label: '单针急洗', htag: '5日', default_horizon: 5, desc: '长周期强势+短周期RSV急杀洗盘承接' },
  { strategy_id: 'sel:p35_def', label: 'P35 倍量防守', htag: '10日', default_horizon: 10, desc: '倍量重炮阳柱后缩量回踩砖形/单针与关键K下影防守' },
  { strategy_id: 'sel:pc_sa', label: '多战法共振', htag: '20日', default_horizon: 20, desc: '双战法同日触发或趋势量价高分截面因果共振' },
];

export const TIGHTNESS_META = {
  loose: { id: 'loose', label: '宽松排雷', tip: '门槛前50% · 排雷剔后12%' },
  standard: { id: 'standard', label: '标准提纯', tip: '门槛前35% · 排雷剔后20%' },
  strict: { id: 'strict', label: '严选掐尖', tip: '门槛前25% · 排雷剔后30%' },
};

export const SLOT_LABELS = [
  { id: 'pool_filter', label: '股票池初筛' },
  { id: 'wake_trigger', label: '触发唤醒器' },
  { id: 'size_multiplier', label: '仓位加减器' },
  { id: 'risk_veto', label: '风控一票否决' },
];

export function resolvePlaybookDefaultHorizon(strategyId, userStrategies = []) {
  const sid = String(strategyId || 'universe_default');
  const hitShelf = BUILTIN_PLAYBOOK_SHELF.find((p) => p.strategy_id === sid);
  if (hitShelf) return hitShelf.default_horizon;
  const hitUs = (userStrategies || []).find((s) => s.strategy_id === sid);
  if (hitUs && [5, 10, 20].includes(Number(hitUs.default_horizon))) return Number(hitUs.default_horizon);
  return sid === 'universe_default' ? 5 : 10;
}

export function resolveBaseStrategyLabel(strategyId, userStrategies = []) {
  const sid = String(strategyId || 'universe_default');
  const hitShelf = BUILTIN_PLAYBOOK_SHELF.find((p) => p.strategy_id === sid);
  if (hitShelf) return hitShelf.label;
  if (sid === 'ext:custom_paste') return '导入历史信号';
  const hitUs = (userStrategies || []).find((s) => s.strategy_id === sid);
  if (hitUs?.label) return String(hitUs.label).replace(/^面板选股\s*·\s*/, '');
  return sid.startsWith('fpack:') ? `已存配方 · ${sid.slice(6)}` : sid;
}

export function resolveStylePools(catalog, styleNorm = 'size_neutral') {
  const byNorm = catalog?.style_pools_by_norm?.[styleNorm];
  if (Array.isArray(byNorm) && byNorm.length) return byNorm;
  if (Array.isArray(catalog?.style_pools) && catalog.style_pools.length) return catalog.style_pools;
  return DEFAULT_STYLE_POOLS;
}

export const DEFAULT_STALLS = [
  { id: 'main_meat', icon: '', title: '趋势与买点', hint: '决定选股大方向与低吸位置' },
  { id: 'broth_base', icon: '', title: '板块与主力资金', hint: '紧跟热门主线板块与筹码成本线' },
  { id: 'side_shield', icon: '', title: '防大跌与稳回撤', hint: '压住剧烈波动，少坐过山车' },
  { id: 'tonic_herb', icon: '', title: '财报真业绩底子', hint: '公告次日才生效的真实盈利与现金流' },
];

export const DEFAULT_GATE_STALL = {
  id: 'market_gate',
  icon: '🚦',
  title: '大盘开仓总闸门',
  hint: '决定哪天允许出手、哪天强制空仓',
};

export const DEFAULT_MARKET_GATES = [
  { gate_id: 'gate_amv_bull', name: '全A·AMV处于多头区', note: '全市场活跃市值双轨确认多头且站上10日线，增量资金进场', category: 'amv' },
  { gate_id: 'gate_amv_non_bear', name: '全A·AMV非空头区', note: '多头或震荡期可做，跌入AMV空头区自动空仓防阴跌', category: 'amv' },
  { gate_id: 'gate_l2_breadth50', name: '行业多头广度过半', note: '过半二级行业活跃资金在10日线上方，拒绝只拉权重的假行情', category: 'amv' },
  { gate_id: 'gate_thermo_comfort', name: '情绪综合温度适温区', note: '涨跌接力综合温度处于 38°～78° 且广度分<90，不冰封也不过热', category: 'thermo' },
  { gate_id: 'gate_thermo_no_heat', name: '避开情绪高潮过热', note: '过滤综合温度 ≥85° 或广度分 ≥88 的一致高潮日，防高位追涨吃面', category: 'thermo' },
  { gate_id: 'gate_panic_turn', name: '恐慌杀透右侧回拐', note: '极冰放量出清或广度分单日右拐脱离，专配回踩与超跌低吸', category: 'panic' },
  { gate_id: 'gate_up_gt3000', name: '全市场普涨≥3000家', note: '当日上涨家数 ≥3000（或涨跌比 ≥56%），场内赚钱效应扩散', category: 'panic' },
  { gate_id: 'gate_idx_ma20', name: '大盘站上20日均线', note: '全A基准指数收盘站稳20日均线，短期趋势未走坏', category: 'index' },
  { gate_id: 'gate_idx_ma5_20', name: '大盘5/20日线多头金叉', note: '5日线在20日线上方且20日线走平向上，右侧趋势顺风', category: 'index' },
  { gate_id: 'gate_idx_macd_water', name: '大盘MACD处于水上', note: '全A基准指数 MACD 的 DIF>0，处于中期多头水区', category: 'index' },
];

export const DEFAULT_EXIT_GROUPS = [
  { id: 'shield', title: '止损护盾', cap_hint: '最多选 1 项', desc: '截断破位深套，守住单笔本金底线' },
  { id: 'protect', title: '止盈避险', cap_hint: '最多选 1 项', desc: '主升顺势护航、高位放量兑现与大盘转空撤退' },
];

export const DEFAULT_EXIT_RULES = [
  { exit_id: 'stop_atr2', group: 'shield', name: '2倍ATR硬止损', short_name: '2倍ATR止损', note: '买入后收盘跌破开仓价 2 倍真实波幅，次日开盘止损' },
  { exit_id: 'stop_struct35', group: 'shield', name: '破35日结构底', short_name: '破35日结构底', note: '收盘跌穿前 35 个交易日最低下影支撑位，结构走坏离场' },
  { exit_id: 'trail_atr3', group: 'shield', name: '3倍ATR移动吊灯', short_name: '3倍ATR吊灯', note: '保护线随持仓收盘新高上移，回撤达 3 倍真实波幅落袋' },
  { exit_id: 'trend_st2', group: 'protect', name: '双日破快线护航', short_name: '双日破快线', note: '持仓满 2 天后连续两日收盘跌破双线快线，趋势走弱离场' },
  { exit_id: 'tp_climax', group: 'protect', name: '高位巨量见顶', short_name: '高位巨量见顶', note: '冲高段爆 1.8 倍量长上影、大阴反包或炸板回落，次日兑现' },
  { exit_id: 'circuit_amv_bear', group: 'protect', name: 'AMV转空避险', short_name: 'AMV转空避险', note: '非空头日进场后遇全市场活跃市值掉入空头区，次日撤退避险' },
];

export function normalizeExitSelection(selectedExits = [], rulesCatalog = DEFAULT_EXIT_RULES) {
  const rmap = new Map((rulesCatalog || DEFAULT_EXIT_RULES).map((r) => [r.exit_id, r]));
  const byGrp = {};
  for (const raw of (selectedExits || [])) {
    const sp = rmap.get(String(raw || '').trim());
    if (sp) byGrp[sp.group] = sp.exit_id;
  }
  return ['shield', 'protect'].map((g) => byGrp[g]).filter(Boolean);
}

export function toggleExitSelection(selectedExits, targetId, action = 'left', rulesCatalog = DEFAULT_EXIT_RULES) {
  const rules = Array.isArray(rulesCatalog) && rulesCatalog.length ? rulesCatalog : DEFAULT_EXIT_RULES;
  const rmap = new Map(rules.map((r) => [r.exit_id, r]));
  const cur = normalizeExitSelection(selectedExits, rules);
  const spec = rmap.get(targetId);
  if (!spec) return { next: cur, replacedName: '' };
  if (action === 'right') {
    if (cur.length === 1 && cur[0] === targetId) return { next: [], replacedName: '' };
    return { next: [targetId], replacedName: '' };
  }
  if (cur.includes(targetId)) return { next: cur.filter((x) => x !== targetId), replacedName: '' };
  const prevSameGrp = cur.find((x) => rmap.get(x)?.group === spec.group);
  const next = normalizeExitSelection([...cur.filter((x) => x !== prevSameGrp), targetId], rules);
  return { next, replacedName: prevSameGrp ? (rmap.get(prevSameGrp)?.short_name || rmap.get(prevSameGrp)?.name || '') : '' };
}

export const DEFAULT_PEERS = [
  { id: 'peer_b2', name: 'B2 放量突破', home_zone: '多', desc: '均线多头+放量阳线突破，顺风增量资金标杆' },
  { id: 'peer_needle', name: '单针急洗', home_zone: '多', desc: '长周期强势+短周期急杀洗盘，强势股分歧标杆' },
  { id: 'peer_brick', name: '砖形图转强', home_zone: '震', desc: '多头趋势下绿砖缩量转红砖反包，震荡底仓标杆' },
  { id: 'peer_b1', name: 'B1 缩量低吸', home_zone: '震', desc: '双线多头+缩量回踩支撑且J值低位，回踩低吸标杆' },
  { id: 'peer_defense', name: '关键K缩量防守', home_zone: '空', desc: '低波动+极致缩量下影承接，逆风空头抗跌标杆' },
];

export const UNLOCK_GUIDES = {
  twin_mae: {
    badge: '🔒 待点亮孪生形态',
    artifact: '16维历史相似K线离线预制数据',
    summary: '需全市场历史相似 K 线形态检索预制数据，启用后可按历史相似走势评估胜率与回撤。',
    steps: '① 在云端算力完成全市场历史相似图形离线预计算；② 同步至面板数据目录后点顶栏「同步数据」即可点亮。',
  },
  intraday_5m: {
    badge: '🔒 待点亮分时微观',
    artifact: '5分钟K线日频微观资金摘要',
    summary: '需 5 分钟级别提炼的尾盘抢筹、涨放跌缩与冲高诱多日频摘要数据。',
    steps: '① 按日汇总无未来函数的 5 分钟微观量价摘要；② 同步完成后点顶栏「同步数据」即可点亮。',
  },
  pit_fundamental: {
    badge: '🔒 待补齐财报明细',
    artifact: '估值安全垫、现金流含金量与资产负债率',
    summary: '当前财务数据已启用 ROE 与毛利率，估值倒数、经营现金流与负债率待补齐真实公告日明细。',
    steps: '① 补齐带真实财报公告日（次日生效）的估值与现金流明细；② 点顶栏「同步数据」即可全部点亮。',
  },
  default: {
    badge: '🔒 待同步数据源',
    artifact: '行业板块日频映射与历史样本',
    summary: '当前时间窗口缺少对应板块映射或历史行情样本。',
    steps: '确认行情与板块数据更新至最新交易日后，点顶栏「同步数据」重新加载。',
  },
};

export const ROLE_ORDER = ['score', 'filter', 'veto'];
export const DEFAULT_FACTOR_ROLE_MAP = { sp_anti_chase_brk: 'veto' };
export const defaultFactorRole = (fid, spec = null) => spec?.default_role || DEFAULT_FACTOR_ROLE_MAP[fid] || 'score';
export const ROLE_META = {
  score: { icon: '🎯', label: '打分', tip: '参与综合排名打分（点此切换为门槛/排雷）' },
  filter: { icon: '🚪', label: '门槛', tip: '硬卡前 35% 优等生才准入围（点此切换）' },
  veto: { icon: '🛡️', label: '排雷', tip: '一票否决踢掉最差 20% 后排票（点此切换）' },
};
export const nextFactorRole = (cur) => ROLE_ORDER[(ROLE_ORDER.indexOf(cur || 'score') + 1) % ROLE_ORDER.length];

export const THEATER_STEPS = [
  '① 对齐合格股票范围、开仓总闸门与 T+1 涨跌停可交易截面…',
  '② 推演扣费净收益、逐日盯市最大回撤与历史盲测分段表现…',
  '③ 核算万 18 实盘摩擦与多次试错防过拟合置信度…',
];

export const PET_QUIPS = {
  鲸鱼娘: '正在帮主人筛掉上蹿下跳的虚火票，算算扣完万18摩擦还剩多少真肉～',
  千问娘: '正在核对财报公告次日生效口径与行业轮动节奏，绝不偷看未来一天！',
  小狐狸: '嗅嗅恐慌洗盘后的下影承接力道，看看是不是真金白银在托底～',
  Claude娘: '正在做冻结盲测期独立校验，凑巧蒙对的孤峰配方一律拦在门外。',
  Gemini娘: '双线结构与板块风口正在熔炉里碰撞，马上翻出成绩单！',
  GPT娘: '正在平衡趋势进攻与下行波动保护，检查回撤有没有超标。',
  Kimi娘: '正在核查三年筹码成本线与缩量回踩支撑，挑上方套牢盘最轻的票～',
  Grok娘: '正在测试右侧突破加速斜率，顺便盯死一字涨停买不进的假热闹！',
};

export const FALLBACK_ING = {
  dl_quadrant_score: ['main_meat', '双线共振主升', '快慢双线同时朝上，顺势做多头主升段', 'trend'],
  dl_fast_slow_spread: ['main_meat', '双线加速开口', '快线甩开慢线向上冲，挑势头最猛的票', 'aggressive'],
  dl_pullback_elasticity: ['main_meat', '回踩双线能弹', '以前回踩双线总能弹起来的股性记忆', 'pullback'],
  dl_dist_to_fast: ['main_meat', '贴着快线低吸', '多头趋势里贴近快线买，不追高更踏实', 'stabilizer'],
  b1_trigger_strength: ['main_meat', 'B1缩量回踩', '缩量回踩关键支撑位不破的低吸买点', 'pullback'],
  sp_skel_chip_res: ['main_meat', '骨架筹码强共振', '双轨与120日筹码主峰同踩托底，买在扎实支撑位', 'pullback'],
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
  pv_turnover_z20: ['side_shield', '避开天量爆炒票', '避开散户扎堆爆炒的高换手烫手票', 'stabilizer'],
  pv_corr_10d: ['side_shield', '日线量价齐升', '涨时放量、跌时缩量的健康量价配合', 'pullback'],
  pv_amihud_20d: ['side_shield', '盘子轻容易拉升', '不用天量资金就能推着走的轻盈弹性', 'broth'],
  twin_mae_5d_guard: ['side_shield', '相似图形少挨跌', '参考历史相似图形的最大回撤做保护', 'stabilizer'],
  sp_anti_chase_brk: ['side_shield', '防半空追高破轨', '拦截半空悬空追高与放量跌穿外轨飞刀（默认排雷）', 'stabilizer'],
  m5_excess_skew_10d: ['side_shield', '过滤盘中冲高诱多', '避开盘中突然拉尖又砸回来的钓鱼线', 'stabilizer'],
  fund_roe_ttm: ['tonic_herb', '高ROE真盈利', '财报公告次日才生效的持续赚钱能力', 'stabilizer'],
  fund_gm_yoy: ['tonic_herb', '毛利率同比提升', '产品涨价或成本下降带来的业绩改善', 'tonic'],
  fund_ep_ttm: ['tonic_herb', '市盈率便宜划算', '股价相对于真实盈利有估值安全垫', 'stabilizer'],
  fund_bp_lf: ['tonic_herb', '净资产家底厚实', '账面净资产厚实，下跌有底线支撑', 'stabilizer'],
  fund_ocf_to_np: ['tonic_herb', '利润真收到现金', '赚到的利润有经营现金流落袋，非纸面白条', 'stabilizer'],
  fund_debt_guard: ['tonic_herb', '低负债财务轻装', '借钱少负担轻，避开高负债爆雷体质', 'stabilizer'],
};

export const CHEF_PRESETS = [
  { label: '稳健低吸三件套（鲸鱼娘偏好）', factors: ['dl_dist_to_fast', 'vol_atr_norm_14', 'fund_roe_ttm'], gates: ['gate_amv_non_bear'] },
  { label: '多头主升顺风组（Grok娘偏好）', factors: ['dl_quadrant_score', 'sec_0amv_pct', 'vol_downside_20d'], gates: ['gate_amv_bull', 'gate_thermo_no_heat'] },
  { label: '缩量站稳轻盘组（Kimi娘偏好）', factors: ['b1_trigger_strength', 'chip_waterline_bias', 'pv_amihud_20d'], gates: ['gate_thermo_comfort'] },
  { label: '恐慌回拐抄底组（小狐狸偏好）', factors: ['rev_ret_5d', 'kline_lower_shadow_5d', 'sec_stealth_accum'], gates: ['gate_amv_non_bear'] },
];

export function resolveIngredient(f) {
  const fb = FALLBACK_ING[f.factor_id] || ['side_shield', f.cn_name || f.factor_id, f.description || '', 'pullback'];
  const ic = Number(f.ic_60d) || 0;
  let freshId = f.freshness_id, freshLbl = f.freshness_label;
  if (!freshId) {
    if (!f.available) { freshId = 'oos'; freshLbl = '待点亮'; }
    else if (ic >= 0.035) { freshId = 'hot'; freshLbl = '近期强势'; }
    else if (ic >= 0.008) { freshId = 'fresh'; freshLbl = '近期有效'; }
    else if (ic >= -0.015) { freshId = 'mild'; freshLbl = '近期平淡'; }
    else { freshId = 'stale'; freshLbl = '近期逆风'; }
  }
  // Clean trader-facing unlock guide always overrides raw backend .npz/.db file paths!
  const cleanGuide = UNLOCK_GUIDES[f.family] || UNLOCK_GUIDES.default;
  const guide = f.available ? null : cleanGuide;
  return {
    ...f, stall_id: f.stall_id || fb[0], ingredient_name: f.ingredient_name || fb[1],
    flavor_note: f.flavor_note || fb[2], role_kind: f.role_kind || fb[3],
    default_role: f.default_role || DEFAULT_FACTOR_ROLE_MAP[f.factor_id] || 'score',
    freshness_id: freshId, freshness_label: freshLbl, unlock_guide: guide,
  };
}

export function analyzeBasketClient(selectedIds, factorsCatalog, selectedGates = [], factorRoles = [], baseStrategyId = '', selectedExits = [], styleSlice = 'all') {
  const hasBase = Boolean(baseStrategyId && baseStrategyId !== 'universe_default');
  const fmap = new Map((factorsCatalog || []).map((raw) => { const it = resolveIngredient(raw); return [it.factor_id, it]; }));
  const picked = (selectedIds || []).map((id) => fmap.get(id)).filter(Boolean);
  const gSet = new Set(selectedGates || []);
  const exSet = new Set(hasBase ? normalizeExitSelection(selectedExits) : []);
  const notes = [];
  if (gSet.has('gate_amv_bull') && gSet.has('gate_amv_non_bear')) {
    notes.push({ level: 'warn', text: '大盘开关重叠：【全A·AMV处于多头区】已包含在【非空头区】之内，保留一道即可。' });
  }
  if (gSet.has('gate_panic_turn') && (gSet.has('gate_amv_bull') || gSet.has('gate_up_gt3000') || gSet.has('gate_idx_ma5_20'))) {
    notes.push({ level: 'warn', text: '大盘开关互斥：【恐慌杀透右侧回拐】多出现在急跌冰点，与多头普涨开关同时勾选会导致全年几乎不开仓。' });
  }
  if (hasBase && exSet.has('trend_st2') && (baseStrategyId === 'sel:b1' || styleSlice === 'dividend')) {
    notes.push({ level: 'warn', text: '离场配伍提示：【双日破快线护航】适合右侧突破主升票；配回踩低吸或红利慢牛易在洗盘段提前下车，建议改配【2倍ATR硬止损】或【AMV转空避险】。' });
  }
  if (gSet.size >= 3) {
    notes.push({ level: 'tip', text: `已叠 ${gSet.size} 道大盘总闸门：开关叠太多会让开仓天数偏少，留意合成后的样本天数。` });
  }
  if (!picked.length) {
    if (hasBase && exSet.size > 0) {
      return [...notes, {
        level: notes.length ? 'tip' : 'ok',
        text: '已挂载离场与风控规则：可直接点「测试战法提纯反应」查看五步瀑布与离场风控体检，或再挑 1～3 项选股条件联合提纯。',
      }];
    }
    return [...notes, {
      level: 'tip',
      text: hasBase
        ? '已选好底盘战法：可直接点「测试战法提纯反应」扫描全货架最佳拍档，或从左侧挑 1～3 项选股条件 / 离场风控规则一起测试。'
        : '从左侧挑 1～3 项顺眼的选股条件，点下方「开始合成 3 套方案」即可检验扣费超额。',
    }];
  }
  if (picked.length > 3) {
    notes.push({ level: 'warn', text: `条件偏多：已选 ${picked.length} 项条件，叠太多容易凑巧过拟合；且宠物试训最多收 3 项精简条件。` });
  }
  if (!hasBase && picked.every((it) => ['filter', 'veto'].includes(factorRoles?.[it.factor_id] || 'score'))) {
    notes.push({ level: 'tip', text: '角色提示：当前条件全设为了【门槛/排雷】，建议点角标留 1 项作为【打分】主轴。' });
  }
  const famSeen = new Map();
  for (const it of picked) {
    if (famSeen.has(it.family)) notes.push({ level: 'warn', text: `同类重复：【${famSeen.get(it.family)}】与【${it.ingredient_name}】同属一类维度，换一项其他分区条件互补更好。` });
    else famSeen.set(it.family, it.ingredient_name);
  }
  const roles = new Set(picked.map((x) => x.role_kind));
  if (roles.has('reversal') && (roles.has('aggressive') || roles.has('trend'))) {
    notes.push({ level: 'warn', text: '方向打架：一边追强势领跑、一边抄短线急跌，放在一起容易互相抵消。' });
  }
  if (hasBase) {
    if (notes.length === 0) notes.push({ level: 'ok', text: '底盘与提纯条件搭配就绪，点下方按钮查看四步提纯瀑布与三列对照账单。' });
    return notes;
  }
  if (!roles.has('stabilizer')) {
    notes.push({ level: 'tip', text: '稳回撤建议：当前全是进攻条件，回撤容易颠簸；搭一项【走势平稳低波动】或【贴着快线低吸】更稳。' });
  } else if (picked.length <= 3 && notes.length === 0 && new Set(picked.map((x) => x.stall_id)).size >= 2) {
    notes.push({ level: 'ok', text: '搭配均衡：进攻主线与防跌保护互补、互不重叠。' });
  }
  return notes;
}

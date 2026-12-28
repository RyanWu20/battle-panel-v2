// factor 工作台 V1.7 · 选股条件/大盘总闸门/四大股性池元数据、角色积木、解锁指引与 0ms 纯前端配伍导购（<= 600 行）
export const DEFAULT_STYLE_POOLS = [
  { pool_id: 'all', label: '全池', desc: '全市场可交易池（PIT总市值≥40亿非ST）', available: true },
  { pool_id: 'dividend', label: '🛡️ 红利低波', desc: '真分红高股息+低波动，险资社保收息防守池', available: true },
  { pool_id: 'whitehorse', label: '🏛️ 绩优白马', desc: '机构重仓+高ROE厚现金流，成熟核心底仓池', available: true },
  { pool_id: 'growth', label: '🚀 机构成长', desc: '机构抱团+营收净利高增长，景气趋势主升池', available: true },
  { pool_id: 'hotmoney', label: '⚡ 游资弹性', desc: '机构持仓轻+换手活跃，游资散户合力进攻池', available: true },
];

export const DEFAULT_STYLE_NORMS = [
  { id: 'size_neutral', label: '同盘子比', desc: '在同市值档位内比机构持仓，大中小盘公平入池（推荐）' },
  { id: 'raw_share', label: '原始重仓', desc: '直接按全市场机构持仓分位切分，偏向传统大市值抱团票' },
];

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
  title: '大盘与情绪总闸门',
  hint: '决定哪天允许出手、哪天强制空仓（不选=默认全天候测试）',
};

export const DEFAULT_MARKET_GATES = [
  { gate_id: 'gate_amv_bull', name: '全A·AMV处于多头区', note: '全市场活跃市值双轨确认多头且站上10日线，增量资金进场', category: 'amv' },
  { gate_id: 'gate_amv_non_bear', name: '全A·AMV非空头区', note: '多头或震荡期可做，跌入AMV空头区自动空仓防阴跌', category: 'amv' },
  { gate_id: 'gate_l2_breadth50', name: '行业多头广度过半', note: '过半L2二级行业活跃资金在10日线上方，拒绝只拉权重的假行情', category: 'amv' },
  { gate_id: 'gate_thermo_comfort', name: '情绪综合温度适温区', note: '涨跌接力综合温度(代理)处于 38°～78° 且广度分<90，不冰封也不过热', category: 'thermo' },
  { gate_id: 'gate_thermo_no_heat', name: '避开情绪高潮过热', note: '过滤综合温度 ≥85° 或广度分 ≥88 的一致高潮日，防高位追涨吃大面', category: 'thermo' },
  { gate_id: 'gate_panic_turn', name: '恐慌杀透右侧回拐', note: '极冰放量出清或广度分单日右拐脱离(Δ≥12)，专配回踩/超跌低吸', category: 'panic' },
  { gate_id: 'gate_up_gt3000', name: '全市场普涨≥3000家', note: '当日上涨家数 ≥3000（或涨跌比 ≥56%），场内赚钱效应扩散', category: 'panic' },
  { gate_id: 'gate_idx_ma20', name: '大盘站上20日均线', note: '全A基准指数收盘站稳20日均线，短期趋势未走坏', category: 'index' },
  { gate_id: 'gate_idx_ma5_20', name: '大盘5/20日线多头金叉', note: '5日线在20日线上方且20日线走平向上，右侧趋势顺风', category: 'index' },
  { gate_id: 'gate_idx_macd_water', name: '大盘MACD处于水上', note: '全A基准指数 MACD 的 DIF>0，处于中期多头水区', category: 'index' },
];

export const DEFAULT_PEERS = [
  { id: 'peer_b2', name: 'B2 放量突破', home_zone: '多', desc: '均线多头+放量阳线突破，顺风增量资金标杆' },
  { id: 'peer_needle', name: '单针急洗', home_zone: '多', desc: '长周期强势+短周期急杀洗盘，强势股分歧标杆' },
  { id: 'peer_brick', name: '砖形图转强', home_zone: '震', desc: '多头趋势下绿砖缩量转红砖反包，震荡底仓标杆' },
  { id: 'peer_b1', name: 'B1 缩量低吸', home_zone: '震', desc: '双线多头+缩量回踩支撑且J值低位，回踩低吸标杆' },
  { id: 'peer_defense', name: '关键K缩量防守', home_zone: '空', desc: '低波动+极致缩量下影承接，逆风空头抗跌标杆' },
];

export const UNLOCK_GUIDES = {
  twin_mae: {
    badge: '🔒 待挂载孪生包',
    artifact: 'data/panel_v2/factor/twin_mae_ref.npz',
    summary: '需全市场 16 维历史相似 K 线离线矩阵包（本地轻薄本实时现算会卡顿，设计为离线预制包）。',
    steps: '① 用 Colab 云端显卡加载 OH_Colab_Datasets 日线面板跑历史孪生检索；② 导出 twin_mae_ref.npz 放入 data/panel_v2/factor/ 后点顶栏「同步数据」即自动点亮。',
  },
  intraday_5m: {
    badge: '🔒 待挂载5分钟包',
    artifact: 'data/panel_v2/factor/panel_5m_compact.npz',
    summary: '需 5 分钟 K 线提炼的日频微观摘要包（早尾盘抢筹 / 上攻放量占比 / 脉冲偏度）。',
    steps: '① 从本机 qmt312 五分钟库或云端 5m 缓存按日聚合出无未来函数的日频摘要；② 存为 data/panel_v2/factor/panel_5m_compact.npz 后点「同步数据」即点亮。',
  },
  pit_fundamental: {
    badge: '🔒 待补财报明细列',
    artifact: 'data/track_pool.db :: fundamental (ep_ttm / bp_lf / ocf_to_np / debt_ratio)',
    summary: '当前本地 track_pool.db 财务表仅含 ROE 与毛利率，缺少估值倒数、现金流含金量与负债率列（严守零造假红线未用假数填充）。',
    steps: '① 运行本地财报补齐脚本回填上述 4 列（必须带真实 announce_time 公告日以执行次日生效）；② 点「同步数据」即可全部解锁。',
  },
  default: {
    badge: '🔒 待补数据源',
    artifact: 'data/amv_board.db :: sector_daily',
    summary: '当前数据窗口缺少对应板块映射或历史样本。',
    steps: '确认本地数据库同步至最新交易日后点击顶栏「同步数据」重新扫描。',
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
  '① 正在对齐 PIT 市值池、大盘总闸门与 T+1 涨跌停可交易截面…',
  '② 正在并行推演「短线 5 天 / 波段 20 天 / 前半程挑天盲测」3 套方案…',
  '③ 正在核算万 18 交易摩擦与 DSR 多次试错防过拟合门禁…',
];

export const PET_QUIPS = {
  鲸鱼娘: '正在帮主人滤掉上蹿下跳的妖股，算算扣完万18手续费还剩多少真肉～',
  千问娘: '正在核对财报公告次日生效口径与行业轮动节奏，绝不偷看未来一天！',
  小狐狸: '嗅嗅恐慌洗盘后的下影承接力道，看看是不是真金白银在托底～',
  Claude娘: '正在做后半程未见样本盲测校验，凑巧蒙对的伪招牌一律拦在门外。',
  Gemini娘: '双线结构与板块风口正在熔炉里碰撞，马上翻出三张成绩单！',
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
  sp_skel_chip_res: ['main_meat', '骨架筹码强共振', '双轨/通道下沿与120日筹码主峰同踩托底，买在踏实支撑位', 'pullback'],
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
  sp_anti_chase_brk: ['side_shield', '防半空追高破轨', '拦截半空悬空追高与放量跌穿下沿外轨飞刀（默认作排雷）', 'stabilizer'],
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
    if (!f.available) { freshId = 'oos'; freshLbl = '暂未挂载'; }
    else if (ic >= 0.035) { freshId = 'hot'; freshLbl = '近期强势'; }
    else if (ic >= 0.008) { freshId = 'fresh'; freshLbl = '近期有效'; }
    else if (ic >= -0.015) { freshId = 'mild'; freshLbl = '近期平淡'; }
    else { freshId = 'stale'; freshLbl = '近期逆风'; }
  }
  const guide = f.available ? null : (f.unlock_guide || UNLOCK_GUIDES[f.family] || UNLOCK_GUIDES.default);
  return {
    ...f, stall_id: f.stall_id || fb[0], ingredient_name: f.ingredient_name || fb[1],
    flavor_note: f.flavor_note || fb[2], role_kind: f.role_kind || fb[3],
    default_role: f.default_role || DEFAULT_FACTOR_ROLE_MAP[f.factor_id] || 'score',
    freshness_id: freshId, freshness_label: freshLbl, unlock_guide: guide,
  };
}

export function analyzeBasketClient(selectedIds, factorsCatalog, selectedGates = [], factorRoles = {}, baseStrategyId = '') {
  const hasBase = Boolean(baseStrategyId && baseStrategyId !== 'universe_default');
  const fmap = new Map((factorsCatalog || []).map((raw) => { const it = resolveIngredient(raw); return [it.factor_id, it]; }));
  const picked = (selectedIds || []).map((id) => fmap.get(id)).filter(Boolean);
  const gSet = new Set(selectedGates || []);
  const notes = [];
  if (gSet.has('gate_amv_bull') && gSet.has('gate_amv_non_bear')) {
    notes.push({ level: 'warn', text: '大盘开关重叠：【全A·AMV处于多头区】已包含在【非空头区】之内，保留一道即可。' });
  }
  if (gSet.has('gate_panic_turn') && (gSet.has('gate_amv_bull') || gSet.has('gate_up_gt3000') || gSet.has('gate_idx_ma5_20'))) {
    notes.push({ level: 'warn', text: '大盘开关互斥：【恐慌杀透右侧回拐】多出现在急跌冰点，与多头普涨开关同时勾选会导致全年几乎不开仓！' });
  }
  if (gSet.size >= 3) {
    notes.push({ level: 'tip', text: `已叠 ${gSet.size} 道大盘总闸门：开关叠太多容易让开仓天数跌破 60 天招牌门槛，注意看合成后的样本天数 N。` });
  }
  if (!picked.length) {
    return [...notes, {
      level: 'tip',
      text: hasBase
        ? '已挂载底盘选股策略：可直接点下方「⚗️ 测试策略×因子反应」扫描全货架最佳拍档，或先挑 1～3 项门槛/排雷因子一起提纯！'
        : '选股条件篮还是空的，从左侧挑 1～3 项顺眼的条件放进来，再点「开始合成 3 套方案」即可回测。',
    }];
  }
  if (picked.length > 3) {
    notes.push({ level: 'warn', text: `条件偏多：已放 ${picked.length} 项条件，凑太多容易变成凑巧过拟合；且宠物试训只收 ≤3 项的精简配方。` });
  }
  if (!hasBase && picked.every((it) => ['filter', 'veto'].includes(factorRoles?.[it.factor_id] || 'score'))) {
    notes.push({ level: 'tip', text: '角色提示：当前条件全设为了【门槛/排雷】，建议点卡片角标留 1 项作为【打分】主轴。' });
  }
  const famSeen = new Map();
  for (const it of picked) {
    if (famSeen.has(it.family)) notes.push({ level: 'warn', text: `同类重复：【${famSeen.get(it.family)}】与【${it.ingredient_name}】同属一类维度，换一项其他分区条件互补更好。` });
    else famSeen.set(it.family, it.ingredient_name);
  }
  const roles = new Set(picked.map((x) => x.role_kind));
  if (roles.has('reversal') && (roles.has('aggressive') || roles.has('trend'))) {
    notes.push({ level: 'warn', text: '方向打架：一边追强势领跑、一边抄短线急跌，放在一起容易互相抵消变成白开水。' });
  }
  if (hasBase) {
    if (notes.length === 0) {
      notes.push({ level: 'ok', text: '底盘配伍就绪：增删因子与切换底盘 0ms 零自动跑算力，点下方「⚗️ 测试策略×因子反应」即可输出三列提纯对照账单！' });
    }
    return notes;
  }
  if (!roles.has('stabilizer')) {
    notes.push({ level: 'tip', text: '稳回撤建议：篮子里全是进攻条件，回撤容易颠簸；搭一项【走势平稳低波动】或【贴着快线低吸】会稳很多。' });
  } else if (picked.length <= 3 && notes.length === 0 && new Set(picked.map((x) => x.stall_id)).size >= 2) {
    notes.push({ level: 'ok', text: '搭配均衡：进攻主线与防跌保护互补、互不重叠，点下方按钮开始合成吧！' });
  }
  return notes;
}

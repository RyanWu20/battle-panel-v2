// factor 工作台 V1.10 · 前端主入口（左货架双子微舱联动、手动点击合成、🔬深度高原验真、.fpack真回放与 SimReplay 隔离 · <= 600 行）
import { ensureFactorCss } from './frontend/css.js';
import { DEFAULT_EXIT_RULES, normalizeExitSelection } from './frontend/market_meta.js';
import { bindWorkbenchEvents, esc, renderMasterPane, renderTopbar } from './frontend/workbench_view.js';
import { buildDefaultHypothesis, renderInspectorPane } from './frontend/inspector_view.js';

const toast = (text) => {
  try { if (typeof document !== 'undefined' && typeof CustomEvent === 'function') document.dispatchEvent(new CustomEvent('panel:toast', { detail: { text } })); } catch { /* ignore */ }
};

export default {
  cards: [{
    id: 'factor.main', title: '量化因子工作台', slot: 'main', order: 65,

    async mount(host, ctx) {
      Object.assign(this, {
        host, ctx, destroyed: false, _seq: 0, _evalSeq: 0, _arenaSeq: 0, _deepSeq: 0, _packSeq: 0,
        _debounceTimer: null, _theaterTimer: null, _presetIdx: 0,
        mode: 'fast', vizTab: 'nav', catalog: null, fpacks: [], petCards: [],
        selectedFactors: [], selectedGates: [], selectedExits: [], exitDrawerOpen: false,
        factorRoles: {}, unlockFid: '', fpackMenuOpen: false,
        basketDirty: true, theaterStep: 0, justRevealed: false,
        horizonDays: 5, reactTightness: 'standard', neutralizeMode: 'default', combineMode: 'equal',
        mainlineOnly: false, styleSlice: 'all', styleNorm: 'size_neutral', enabledRegimes: [],
        collapsedTiers: new Set(['market_gate']),
        ownerPet: '鲸鱼娘', equipSlot: 'size_multiplier', hypothesis: '', hypothesisDirty: false,
        cookResult: null, evalResult: null, activeDishId: '', activePackId: '', showNutrition: false,
        baseStrategyId: 'universe_default', userStrategies: [], reactCustomText: '',
        reactionResult: null, reactScope: 'full', reactScanTab: 'factor', showReactOrtho: false,
        deepVerifyLoading: false, deepVerifyResult: null,
        arenaSource: 'basket', arenaBuiltinId: 'peer_b2', arenaCustomText: '',
        arenaPeerId: 'peer_b2', arenaHorizon: 5, arenaLoading: false, arenaResult: null, arenaDirty: false,
        loadingCube: false, evaluating: false, savingPack: false, sendingDojo: false,
      });
      ensureFactorCss(typeof document !== 'undefined' ? document : null);
      this._onThemeChange = () => { if (!this.destroyed && this.host) this._paint(); };
      if (typeof document !== 'undefined') document.addEventListener('panel:theme-change', this._onThemeChange);
      bindWorkbenchEvents(this, toast, buildDefaultHypothesis);
      await this._loadAll(false);
    },

    _stopTheater() {
      if (this._theaterTimer) { clearInterval(this._theaterTimer); this._theaterTimer = null; }
    },

    _cancelEval() {
      if (this._debounceTimer) { clearTimeout(this._debounceTimer); this._debounceTimer = null; }
      this._stopTheater();
      this._evalSeq += 1; this._arenaSeq += 1; this._deepSeq += 1; this._packSeq += 1;
      this.evaluating = false; this.arenaLoading = false; this.deepVerifyLoading = false;
    },

    _markDirty() {
      this._cancelEval();
      this.basketDirty = true; this.justRevealed = false;
      if (this.arenaResult && this.arenaSource === 'basket') this.arenaDirty = true;
      if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
      this._paint();
    },

    _markArenaDirty(repaint = true) {
      this._arenaSeq += 1; this.arenaLoading = false;
      if (this.arenaResult) this.arenaDirty = true;
      if (repaint) this._paint();
    },

    async unmount() {
      this.destroyed = true; this._seq += 1; this._cancelEval();
      if (this._onThemeChange && typeof document !== 'undefined') { document.removeEventListener('panel:theme-change', this._onThemeChange); this._onThemeChange = null; }
      if (this.host) this.host.innerHTML = '';
      this.host = this.ctx = this.catalog = this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = this.deepVerifyResult = null;
    },

    async refresh() { if (!this.destroyed) await this._loadAll(false); },

    async onSimClockChange(ev) {
      const modeFlip = Boolean(ev?.session) !== Boolean(ev?.prev);
      if (!this.destroyed && (!ev || ev.dateChanged || ev.timeChanged || ev.revealChanged || modeFlip)) {
        this._cancelEval();
        this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = this.deepVerifyResult = null;
        await this._loadAll(false);
      }
    },

    async _loadAll(forceRebuild) {
      const seq = ++this._seq;
      this._cancelEval();
      this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = this.deepVerifyResult = null;
      this.arenaDirty = false; this.fpackMenuOpen = false;
      this.activePackId = ''; this.activeDishId = ''; this.justRevealed = false;
      this.loadingCube = true; this._paint();
      try {
        const [cat, fpRes, pcRes, usRes] = await Promise.all([
          this.ctx.api.get(forceRebuild ? '/catalog?refresh=true' : '/catalog'),
          this.ctx.api.get('/fpacks').catch(() => ({ items: [] })),
          this.ctx.api.get('/pet_cards').catch(() => ({ cards: [] })),
          this.ctx.api.get('/user_strategies').catch(() => ({ strategies: [] })),
        ]);
        if (this.destroyed || seq !== this._seq) return;
        this.catalog = cat; this.fpacks = fpRes?.items || []; this.petCards = pcRes?.cards || [];
        this.userStrategies = Array.isArray(usRes?.strategies) && usRes.strategies.length
          ? usRes.strategies
          : (Array.isArray(cat?.user_strategies) ? cat.user_strategies : []);
        if (this.baseStrategyId !== 'universe_default' && this.userStrategies.length && !this.userStrategies.some((s) => s.strategy_id === this.baseStrategyId)) {
          this.baseStrategyId = 'universe_default';
          this.horizonDays = 5;
          this.exitDrawerOpen = false;
        }
        const exitRules = cat?.exit_catalog?.rules || DEFAULT_EXIT_RULES;
        this.selectedExits = normalizeExitSelection(this.selectedExits || [], exitRules);
        if (cat.style_ready === false && this.styleSlice !== 'all') this.styleSlice = 'all';
        const allRegs = (cat.regimes || []).map((r) => r.id);
        this.enabledRegimes = this.enabledRegimes.filter((r) => allRegs.includes(r));
        if (!this.enabledRegimes.length) this.enabledRegimes = allRegs;
        const gateSet = new Set((cat.market_gates || []).map((g) => g.gate_id));
        if (gateSet.size) this.selectedGates = (this.selectedGates || []).filter((g) => gateSet.has(g));
        const availSet = new Set((cat.factors || []).filter((f) => f.available).map((f) => f.factor_id));
        this.selectedFactors = this.selectedFactors.filter((id) => availSet.has(id));
        if (!this.selectedFactors.length) {
          this.selectedFactors = ['dl_dist_to_fast', 'vol_atr_norm_14', 'fund_roe_ttm'].filter((id) => availSet.has(id));
          if (!this.selectedFactors.length) this.selectedFactors = [...availSet].slice(0, 2);
        }
        this.basketDirty = true;
        if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        this.loadingCube = false; this._paint();
      } catch (err) {
        if (this.destroyed || seq !== this._seq) return;
        this.loadingCube = false;
        this.host.innerHTML = `<div class="fw-root"><div class="fw-card fw-warn">因子合成台加载失败：${esc(err?.message || err)}</div></div>`;
      }
    },

    _getActiveDish() {
      const ds = this.cookResult?.dishes || [];
      return ds.find((d) => d.dish_id === this.activeDishId) || ds.find((d) => d.dish_id === this.cookResult?.recommended_dish_id) || ds[0] || null;
    },

    _activeExits() {
      const hasBase = Boolean(this.baseStrategyId && this.baseStrategyId !== 'universe_default');
      if (!hasBase) return [];
      return normalizeExitSelection(this.selectedExits || [], this.catalog?.exit_catalog?.rules || DEFAULT_EXIT_RULES);
    },

    _cleanFactorRoles(fIds) {
      const out = {};
      for (const id of (fIds || this.selectedFactors || [])) {
        const r = this.factorRoles?.[id];
        if (r === 'filter' || r === 'veto') out[id] = r;
      }
      return out;
    },

    _buildReqPayload() {
      return {
        factors: this.selectedFactors, selected_gates: this.selectedGates || [],
        factor_roles: this._cleanFactorRoles(this.selectedFactors),
        horizon_days: Number(this.horizonDays) || 5, neutralize_mode: 'default',
        combine_mode: 'equal', enabled_regimes: this.enabledRegimes, mainline_only: this.mainlineOnly,
        style_slice: this.styleSlice || 'all', style_norm: this.styleNorm || 'size_neutral',
        owner_pet: this.ownerPet, slot: this.equipSlot,
      };
    },

    _buildDishPayload(dish) {
      const rMode = ['fast_stir', 'slow_stew', 'weather_special'].includes(dish?.dish_id)
        ? dish.dish_id
        : (dish?.metrics?.recipe_mode || 'standard');
      const dFactors = dish?.dish_factors?.length ? dish.dish_factors : this.selectedFactors;
      return {
        ...this._buildReqPayload(),
        factors: dFactors,
        selected_gates: Array.isArray(dish?.selected_gates) ? dish.selected_gates : (this.selectedGates || []),
        factor_roles: dish?.factor_roles || this._cleanFactorRoles(dFactors),
        style_slice: dish?.style_slice || this.styleSlice || 'all',
        style_norm: dish?.style_norm || this.styleNorm || 'size_neutral',
        horizon_days: Number(dish?.horizon_days) || 5,
        enabled_regimes: dish?.enabled_regimes?.length ? dish.enabled_regimes : this.enabledRegimes,
        recipe_mode: rMode,
      };
    },

    _buildReactionSavePayload() {
      return {
        ...this._buildReqPayload(),
        factors: this.selectedFactors,
        selected_exits: this._activeExits(),
        horizon_days: Number(this.horizonDays) || 10,
        tightness: this.reactTightness || 'standard',
        recipe_mode: 'strategy_reaction',
        base_strategy_id: this.baseStrategyId,
        custom_signals_text: this.reactCustomText || '',
      };
    },

    async _runReaction() {
      if (!this.baseStrategyId || this.baseStrategyId === 'universe_default') { await this._runEval(); return; }
      const catSeq = this._seq, eseq = ++this._evalSeq, expAsof = this.catalog?.asof || '';
      const hDays = [5, 10, 20].includes(Number(this.horizonDays)) ? Number(this.horizonDays) : 10;
      this._stopTheater();
      this.evaluating = true; this.theaterStep = 0; this.justRevealed = false; this._paint();
      const localTimer = setInterval(() => {
        if (!this.destroyed && this.evaluating && catSeq === this._seq && eseq === this._evalSeq) {
          this.theaterStep = Math.min(2, this.theaterStep + 1);
          this._paint();
        }
      }, 170);
      this._theaterTimer = localTimer;
      try {
        const res = await this.ctx.api.post('/react', {
          base_strategy_id: this.baseStrategyId,
          factors: this.selectedFactors || [],
          factor_roles: this._cleanFactorRoles(this.selectedFactors),
          selected_gates: this.selectedGates || [],
          selected_exits: this._activeExits(),
          custom_signals_text: this.reactCustomText || '',
          horizon_days: hDays,
          tightness: this.reactTightness || 'standard',
          mainline_only: this.mainlineOnly,
          style_slice: this.styleSlice || 'all',
          style_norm: this.styleNorm || 'size_neutral',
        });
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq && (!expAsof || !res?.asof || res.asof === expAsof)) {
          this.reactionResult = res;
          this.basketDirty = false;
          this.justRevealed = true;
          if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        }
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) toast('战法提纯回测失败：' + (err?.message || err));
      } finally {
        clearInterval(localTimer);
        if (this._theaterTimer === localTimer) this._theaterTimer = null;
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) { this.evaluating = false; this._paint(); }
      }
    },

    async _runDeepVerify() {
      const activeExits = this._activeExits();
      if (!(this.selectedFactors || []).length && !activeExits.length) { toast('请先从左侧挑至少 1 项选股条件（或挂载离场风控规则），再启动深度验真'); return; }
      const catSeq = this._seq, dseq = ++this._deepSeq, expAsof = this.catalog?.asof || '';
      const hasBase = Boolean(this.baseStrategyId && this.baseStrategyId !== 'universe_default');
      const hDays = [5, 10, 20].includes(Number(this.horizonDays)) ? Number(this.horizonDays) : (hasBase ? 10 : 5);
      this.deepVerifyLoading = true; this._paint();
      try {
        const res = await this.ctx.api.post('/deep_verify', {
          base_strategy_id: hasBase ? this.baseStrategyId : '',
          factors: this.selectedFactors || [],
          factor_roles: this._cleanFactorRoles(this.selectedFactors),
          selected_gates: this.selectedGates || [],
          selected_exits: activeExits,
          enabled_regimes: this.enabledRegimes || [],
          custom_signals_text: this.reactCustomText || '',
          horizon_days: hDays,
          tightness: this.reactTightness || 'standard',
          mainline_only: this.mainlineOnly,
          style_slice: this.styleSlice || 'all',
          style_norm: this.styleNorm || 'size_neutral',
        });
        if (!this.destroyed && catSeq === this._seq && dseq === this._deepSeq && (!expAsof || !res?.asof || res.asof === expAsof)) {
          this.deepVerifyResult = res;
        }
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && dseq === this._deepSeq) toast('深度验真失败：' + (err?.message || err));
      } finally {
        if (!this.destroyed && catSeq === this._seq && dseq === this._deepSeq) { this.deepVerifyLoading = false; this._paint(); }
      }
    },

    async _runEval() {
      if (!this.selectedFactors.length) { toast('请先从左侧挑至少 1 项已点亮的选股条件'); return; }
      const catSeq = this._seq, eseq = ++this._evalSeq, expAsof = this.catalog?.asof || '';
      this._stopTheater();
      this.evaluating = true; this.theaterStep = 0; this.justRevealed = false; this._paint();
      const localTimer = setInterval(() => {
        if (!this.destroyed && this.evaluating && catSeq === this._seq && eseq === this._evalSeq) {
          this.theaterStep = Math.min(2, this.theaterStep + 1);
          this._paint();
        }
      }, 170);
      this._theaterTimer = localTimer;
      try {
        const res = await this.ctx.api.post('/cook', this._buildReqPayload());
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq && (!expAsof || !res?.asof || res.asof === expAsof)) {
          if (Array.isArray(res?.dishes)) {
            this.cookResult = res; this.evalResult = null;
            const keepCur = this.activeDishId && res.dishes.some((d) => d.dish_id === this.activeDishId);
            this.activeDishId = keepCur ? this.activeDishId : (res.recommended_dish_id || res.dishes[0]?.dish_id || '');
            if (res.matched_pets?.length && !res.matched_pets.some((p) => p.pet_name === this.ownerPet)) {
              this.ownerPet = res.matched_pets[0].pet_name;
              this.equipSlot = res.matched_pets[0].preferred_slot || this.equipSlot;
            }
          } else {
            this.evalResult = res; this.cookResult = null;
          }
          this.basketDirty = false; this.justRevealed = true;
          if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        }
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) toast('合成回测失败：' + (err?.message || err));
      } finally {
        clearInterval(localTimer);
        if (this._theaterTimer === localTimer) this._theaterTimer = null;
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) { this.evaluating = false; this._paint(); }
      }
    },

    async _openSavedPack(packId, loadToShelf = false) {
      const baseItem = (this.fpacks || []).find((x) => x.pack_id === packId);
      if (!baseItem) return;
      const catSeq = this._seq, pseq = ++this._packSeq;
      let pk = baseItem;
      try {
        const det = await this.ctx.api.get(`/fpacks/${encodeURIComponent(packId)}`);
        if (!this.destroyed && catSeq === this._seq && pseq === this._packSeq && det?.item) pk = det.item;
      } catch { /* fallback to list item */ }
      if (this.destroyed || catSeq !== this._seq || pseq !== this._packSeq) return;

      const availSet = new Set(((this.catalog?.factors) || []).filter((f) => f.available).map((f) => f.factor_id));
      const pFactors = Object.keys(pk.weights || {}).filter((f) => !availSet.size || availSet.has(f));
      if (loadToShelf) {
        this._cancelEval();
        this.styleSlice = pk.style_slice || 'all';
        this.styleNorm = pk.style_norm || 'size_neutral';
        this.mainlineOnly = Boolean(pk.mainline_only);
        const bsId = pk.base_strategy?.strategy_id || 'universe_default';
        const validStrat = bsId === 'universe_default' || (this.userStrategies || []).some((s) => s.strategy_id === bsId);
        this.baseStrategyId = validStrat ? bsId : `fpack:${pk.pack_id}`;
        this.horizonDays = [5, 10, 20].includes(Number(pk.horizon_days)) ? Number(pk.horizon_days) : 10;
        this.reactTightness = ['loose', 'standard', 'strict'].includes(pk.tightness) ? pk.tightness : 'standard';
        this.selectedGates = [...(pk.selected_gates || [])].slice(0, 3);
        this.selectedExits = normalizeExitSelection(pk.selected_exits || [], this.catalog?.exit_catalog?.rules || DEFAULT_EXIT_RULES);
        this.reactCustomText = this.baseStrategyId === 'ext:custom_paste' ? String(pk.restored_signals_text || '') : '';
        this.exitDrawerOpen = false;
        this.selectedFactors = pFactors.slice(0, 5);
        this.factorRoles = { ...(pk.factor_roles || {}) };
        this.mode = 'fast';
        toast(`✓ 已将配方 ${pk.pack_id} 完整还原至左货架`);
        this._markDirty();
        return;
      }

      this._cancelEval();
      this.activePackId = pk.pack_id; this.showNutrition = true; this.basketDirty = false;
      const nDays = Number(pk.metrics?.valid_days ?? 0), dsrVal = Number(pk.dsr ?? pk.metrics?.dsr ?? 0);
      const isPurify = Boolean(pk.base_strategy) || pk.curve_kind === 'purify3col';
      const passOk = pk.status_gate === 'PASS' && (isPurify ? nDays >= 30 : (nDays >= 60 && dsrVal >= 0.90));
      this.cookResult = {
        asof: pk.cutoff_date, basket_factors: pFactors, basket_notes: [], matched_pets: [],
        recommended_dish_id: 'saved_pack',
        dishes: [{
          dish_id: 'saved_pack', title: `📖 已存配方 · ${pk.pack_id}`, subtitle: `T+1 持有 ${pk.horizon_days} 日`,
          pack_id: pk.pack_id, dish_factors: pFactors, factor_roles: pk.factor_roles || {},
          selected_gates: pk.selected_gates || [], style_slice: pk.style_slice || 'all', style_norm: pk.style_norm || 'size_neutral',
          horizon_days: pk.horizon_days, enabled_regimes: pk.enabled_regimes || [], enabled_regime_labels: pk.enabled_regimes || [],
          sample_days: nDays, grade: passOk ? 'SIGNATURE' : 'HOMESTYLE', status_gate: passOk ? 'PASS' : 'FAIL',
          badge_text: passOk ? '🏆 已存过关配方' : '🙂 已存试验配方',
          guard_badge: `${passOk ? '✓' : '⚠️'} 有效样本 N=${nDays || '—'}天 · 防过拟合置信 ${Math.round(dsrVal * 100)}%`,
          guard_passed: passOk, story: pk.base_strategy?.label ? `基于底盘战法【${pk.base_strategy.label}】提纯归档。` : '来自私房配方架的历史存档记录。',
          metrics: { ...(pk.metrics || {}), dsr: dsrVal }, pet_card_md: pk.pet_card_md || '', curves: pk.curves || null,
        }],
      };
      this.activeDishId = 'saved_pack'; this._paint();
    },

    async _submitPackOrDojo(isDojo = false) {
      const hasBase = Boolean(this.baseStrategyId && this.baseStrategyId !== 'universe_default');
      if (this.basketDirty) {
        toast(hasBase ? '配方已修改，请先点击「测试战法提纯反应」刷新后再操作' : '配方已修改，请先点击「重新合成 3 套方案」刷新后再操作');
        return;
      }
      if (hasBase) {
        const pv = this.reactionResult?.pack_preview;
        if (!pv || !pv.guard_passed) { toast('仅通过提纯正增益校验的战法×因子组合可归档或试训'); return; }
        if (isDojo) this.sendingDojo = true; else this.savingPack = true;
        this._paint();
        try {
          if (isDojo) {
            const out = await this.ctx.api.post('/pet_cards/propose', {
              ...this._buildReactionSavePayload(), owner_pet: this.ownerPet,
              hypothesis: (this.hypothesis || buildDefaultHypothesis(this)).trim(), trigger_source: 'post_dojo',
            });
            const stCard = out?.card?.status || '';
            toast(stCard === 'AWAITING_HUMAN_APPROVAL' ? `✓ ${this.ownerPet} 3场盲测全部过关，等主人拍板挂载！` : `盲测结果：${stCard}（${out?.card?.reject_reason || '见试训台'}）`);
            this.mode = 'pets';
          } else {
            const out = await this.ctx.api.post('/fpacks', this._buildReactionSavePayload());
            toast(`✓ 已存入私房配方架 (${out.pack_id})`);
          }
          await this._loadAll(false);
        } catch (err) { toast((isDojo ? '送去试训失败：' : '存入配方失败：') + (err?.message || err)); }
        finally { this.savingPack = false; this.sendingDojo = false; this._paint(); }
        return;
      }
      const dish = this._getActiveDish?.();
      if (!dish || !dish.guard_passed || dish.grade !== 'SIGNATURE') { toast('仅通过样本数与防过拟合校验的招牌配方可归档或试训'); return; }
      if (isDojo) this.sendingDojo = true; else this.savingPack = true;
      this._paint();
      try {
        if (isDojo) {
          const out = await this.ctx.api.post('/pet_cards/propose', {
            ...this._buildDishPayload(dish), owner_pet: this.ownerPet,
            hypothesis: (this.hypothesis || buildDefaultHypothesis(this)).trim(), trigger_source: 'post_dojo',
          });
          const stCard = out?.card?.status || '';
          toast(stCard === 'AWAITING_HUMAN_APPROVAL' ? `✓ ${this.ownerPet} 3场盲测全部过关，等主人拍板挂载！` : `盲测结果：${stCard}（${out?.card?.reject_reason || '见试训台'}）`);
          this.mode = 'pets';
        } else {
          const out = await this.ctx.api.post('/fpacks', this._buildDishPayload(dish));
          toast(`✓ 已将【${dish.title}】存入私房配方架 (${out.pack_id})`);
        }
        await this._loadAll(false);
      } catch (err) { toast((isDojo ? '送去试训失败：' : '存入配方失败：') + (err?.message || err)); }
      finally { this.savingPack = false; this.sendingDojo = false; this._paint(); }
    },

    async _runArena() {
      const hasBase = Boolean(this.baseStrategyId && this.baseStrategyId !== 'universe_default');
      if (this.arenaSource === 'basket' && !this.selectedFactors.length && !hasBase) {
        toast('当前配方未选条件，请先选条件、挂载底盘战法或切换为面板内置战法'); return;
      }
      const catSeq = this._seq, aseq = ++this._arenaSeq, expAsof = this.catalog?.asof || '';
      this.arenaLoading = true; this._paint();
      try {
        const res = await this.ctx.api.post('/arena', {
          strategy_source: this.arenaSource,
          factors: this.selectedFactors,
          factor_roles: this._cleanFactorRoles(this.selectedFactors),
          base_strategy_id: this.arenaSource === 'basket' && hasBase ? this.baseStrategyId : '',
          selected_gates: this.arenaSource === 'basket' ? (this.selectedGates || []) : [],
          selected_exits: this.arenaSource === 'basket' ? this._activeExits() : [],
          builtin_peer_id: this.arenaBuiltinId,
          custom_signals_text: this.arenaSource === 'basket' ? (this.reactCustomText || '') : (this.arenaCustomText || ''),
          peer_benchmark_id: this.arenaPeerId,
          horizon_days: this.arenaHorizon,
          mainline_only: this.mainlineOnly,
          style_slice: this.styleSlice || 'all',
          style_norm: this.styleNorm || 'size_neutral',
        });
        if (!this.destroyed && catSeq === this._seq && aseq === this._arenaSeq && (!expAsof || !res?.asof || res.asof === expAsof)) {
          this.arenaResult = res; this.arenaDirty = false;
        }
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && aseq === this._arenaSeq) toast('环境比武失败：' + (err?.message || err));
      } finally {
        if (!this.destroyed && catSeq === this._seq && aseq === this._arenaSeq) { this.arenaLoading = false; this._paint(); }
      }
    },

    _applyArenaLock() {
      if (this.arenaDirty) { toast('参赛参数已变更，请先点「开始同场比武」刷新结果后再焊锁'); return; }
      const rec = this.arenaResult?.discipline_ledger?.recommended_gates || [];
      if (!rec.length) return;
      this.selectedGates = [...new Set(rec)].slice(0, 3);
      this.mode = 'fast';
      toast('✓ 已将推荐大盘环境锁焊回配方检查单');
      this._markDirty();
    },

    _paint() {
      if (!this.destroyed && this.host) this.host.innerHTML = `<div class="fw-root">${renderTopbar(this)}<div class="fw-grid">${renderMasterPane(this)}${renderInspectorPane(this)}</div></div>`;
    },
  }],
};

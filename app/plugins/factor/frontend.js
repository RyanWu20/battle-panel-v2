// factor 工作台 V1.6 · 前端主入口（手动点击合成、原位合成微剧场定时器、策略环境擂台与 SimReplay 隔离 · <= 600 行）
import { ensureFactorCss } from './frontend/css.js';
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
        host, ctx, destroyed: false, _seq: 0, _evalSeq: 0, _arenaSeq: 0,
        _debounceTimer: null, _theaterTimer: null, _presetIdx: 0,
        mode: 'fast', vizTab: 'nav', catalog: null, fpacks: [], petCards: [],
        selectedFactors: [], selectedGates: [], factorRoles: {}, unlockFid: '',
        basketDirty: true, theaterStep: 0, justRevealed: false,
        horizonDays: 5, neutralizeMode: 'default', combineMode: 'equal',
        mainlineOnly: false, styleSlice: 'all', styleNorm: 'size_neutral', enabledRegimes: [], collapsedTiers: new Set(),
        ownerPet: '鲸鱼娘', equipSlot: 'size_multiplier', hypothesis: '', hypothesisDirty: false,
        cookResult: null, evalResult: null, activeDishId: '', activePackId: '', showNutrition: false,
        baseStrategyId: 'universe_default', userStrategies: [], reactCustomText: '',
        reactionResult: null, reactScope: 'full', showReactOrtho: false,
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
      this._evalSeq += 1; this._arenaSeq += 1;
      this.evaluating = false; this.arenaLoading = false;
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
      this.host = this.ctx = this.catalog = this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = null;
    },

    async refresh() { if (!this.destroyed) await this._loadAll(false); },

    async onSimClockChange(ev) {
      const modeFlip = Boolean(ev?.session) !== Boolean(ev?.prev);
      if (
        !this.destroyed && (!ev || ev.dateChanged || ev.timeChanged || ev.revealChanged || modeFlip)
      ) {
        this._cancelEval();
        this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = null;
        await this._loadAll(false);
      }
    },

    async _loadAll(forceRebuild) {
      const seq = ++this._seq;
      this._cancelEval();
      this.cookResult = this.evalResult = this.arenaResult = this.reactionResult = null; this.arenaDirty = false;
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
        }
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
        horizon_days: this.horizonDays, neutralize_mode: 'default',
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
        horizon_days: dish?.horizon_days || 5,
        enabled_regimes: dish?.enabled_regimes?.length ? dish.enabled_regimes : this.enabledRegimes,
        recipe_mode: rMode,
      };
    },

    _buildReactionSavePayload() {
      return {
        ...this._buildReqPayload(),
        factors: this.selectedFactors,
        horizon_days: 20,
        recipe_mode: 'strategy_reaction',
        base_strategy_id: this.baseStrategyId,
        custom_signals_text: this.reactCustomText || '',
      };
    },

    async _runReaction() {
      if (!this.baseStrategyId || this.baseStrategyId === 'universe_default') { await this._runEval(); return; }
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
        const res = await this.ctx.api.post('/react', {
          base_strategy_id: this.baseStrategyId,
          factors: this.selectedFactors || [],
          factor_roles: this._cleanFactorRoles(this.selectedFactors),
          selected_gates: this.selectedGates || [],
          custom_signals_text: this.reactCustomText || '',
          horizon_days: 20,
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
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) toast('策略×因子反应回测失败：' + (err?.message || err));
      } finally {
        clearInterval(localTimer);
        if (this._theaterTimer === localTimer) this._theaterTimer = null;
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) { this.evaluating = false; this._paint(); }
      }
    },

    async _runEval() {
      if (!this.selectedFactors.length) { toast('请先从左侧挑至少 1 项已点亮的选股条件放进篮子'); return; }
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

    async _runArena() {
      if (this.arenaSource === 'basket' && !this.selectedFactors.length) {
        toast('当前合成篮为空，请先选条件或切换为测试面板内置战法'); return;
      }
      const catSeq = this._seq, aseq = ++this._arenaSeq, expAsof = this.catalog?.asof || '';
      this.arenaLoading = true; this._paint();
      try {
        const res = await this.ctx.api.post('/arena', {
          strategy_source: this.arenaSource, factors: this.selectedFactors,
          factor_roles: this._cleanFactorRoles(this.selectedFactors),
          builtin_peer_id: this.arenaBuiltinId, custom_signals_text: this.arenaCustomText || '',
          peer_benchmark_id: this.arenaPeerId, horizon_days: this.arenaHorizon,
          mainline_only: this.mainlineOnly,
          style_slice: this.styleSlice || 'all', style_norm: this.styleNorm || 'size_neutral',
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
      toast('✓ 已将推荐大盘环境锁焊回合成篮，点「开始合成 3 套方案」即可检验 DSR 门禁');
      this._markDirty();
    },

    _paint() {
      if (!this.destroyed && this.host) this.host.innerHTML = `<div class="fw-root">${renderTopbar(this)}<div class="fw-grid">${renderMasterPane(this)}${renderInspectorPane(this)}</div></div>`;
    },
  }],
};

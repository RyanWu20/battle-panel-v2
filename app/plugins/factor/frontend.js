// factor 工作台 V1.5 · 因子合成台前端主入口（标准 mount/unmount、主题切换订阅、SimReplay 时钟同步与防抖合成 · <= 160 行）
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
        host, ctx, destroyed: false, _seq: 0, _evalSeq: 0, _debounceTimer: null, _presetIdx: 0,
        mode: 'fast', vizTab: 'nav', catalog: null, fpacks: [], petCards: [],
        selectedFactors: [], horizonDays: 5, neutralizeMode: 'default', combineMode: 'equal',
        mainlineOnly: false, enabledRegimes: [], collapsedTiers: new Set(),
        ownerPet: '鲸鱼娘', equipSlot: 'size_multiplier', hypothesis: '', hypothesisDirty: false,
        cookResult: null, evalResult: null, activeDishId: '', activePackId: '', showNutrition: false, showUnavailable: false,
        loadingCube: false, evaluating: false, savingPack: false, sendingDojo: false,
      });
      ensureFactorCss(typeof document !== 'undefined' ? document : null);
      this._onThemeChange = () => { if (!this.destroyed && this.host) this._paint(); };
      if (typeof document !== 'undefined') document.addEventListener('panel:theme-change', this._onThemeChange);
      bindWorkbenchEvents(this, toast, buildDefaultHypothesis);
      await this._loadAll(false);
    },

    _cancelEval() {
      if (this._debounceTimer) { clearTimeout(this._debounceTimer); this._debounceTimer = null; }
      this._evalSeq += 1; this.evaluating = false;
    },

    async unmount() {
      this.destroyed = true; this._seq += 1; this._cancelEval();
      if (this._onThemeChange && typeof document !== 'undefined') { document.removeEventListener('panel:theme-change', this._onThemeChange); this._onThemeChange = null; }
      if (this.host) this.host.innerHTML = '';
      this.host = this.ctx = this.catalog = this.cookResult = this.evalResult = null;
    },

    async refresh() { if (!this.destroyed) await this._loadAll(false); },

    async onSimClockChange(ev) {
      const modeFlip = Boolean(ev?.session) !== Boolean(ev?.prev);
      if (!this.destroyed && (!ev || ev.dateChanged || ev.timeChanged || ev.revealChanged || modeFlip)) {
        this._cancelEval(); this.cookResult = this.evalResult = null; await this._loadAll(false);
      }
    },

    async _loadAll(forceRebuild) {
      const seq = ++this._seq;
      this._cancelEval(); this.cookResult = this.evalResult = null; this.activePackId = ''; this.activeDishId = '';
      this.loadingCube = true; this._paint();
      try {
        const [cat, fpRes, pcRes] = await Promise.all([
          this.ctx.api.get(forceRebuild ? '/catalog?refresh=true' : '/catalog'),
          this.ctx.api.get('/fpacks').catch(() => ({ items: [] })),
          this.ctx.api.get('/pet_cards').catch(() => ({ cards: [] })),
        ]);
        if (this.destroyed || seq !== this._seq) return;
        this.catalog = cat; this.fpacks = fpRes?.items || []; this.petCards = pcRes?.cards || [];
        const allRegs = (cat.regimes || []).map((r) => r.id);
        this.enabledRegimes = this.enabledRegimes.filter((r) => allRegs.includes(r));
        if (!this.enabledRegimes.length) this.enabledRegimes = allRegs;
        const availSet = new Set((cat.factors || []).filter((f) => f.available).map((f) => f.factor_id));
        this.selectedFactors = this.selectedFactors.filter((id) => availSet.has(id));
        if (!this.selectedFactors.length) {
          this.selectedFactors = ['dl_dist_to_fast', 'vol_atr_norm_14', 'fund_roe_ttm'].filter((id) => availSet.has(id));
          if (!this.selectedFactors.length) this.selectedFactors = [...availSet].slice(0, 2);
        }
        if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        this.loadingCube = false; this._paint();
        if (this.selectedFactors.length) await this._runEval();
      } catch (err) {
        if (this.destroyed || seq !== this._seq) return;
        this.loadingCube = false;
        this.host.innerHTML = `<div class="fw-root"><div class="fw-card fw-warn">因子合成台加载失败：${esc(err?.message || err)}</div></div>`;
      }
    },

    _scheduleEval() {
      if (this._debounceTimer) { clearTimeout(this._debounceTimer); this._debounceTimer = null; }
      this._evalSeq += 1; this.evaluating = false;
      if (!this.selectedFactors.length) { this.cookResult = this.evalResult = null; this.activeDishId = ''; this._paint(); return; }
      if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
      this._paint();
      this._debounceTimer = setTimeout(() => { if (!this.destroyed) this._runEval(); }, 160);
    },

    _getActiveDish() {
      const ds = this.cookResult?.dishes || [];
      return ds.find((d) => d.dish_id === this.activeDishId) || ds.find((d) => d.dish_id === this.cookResult?.recommended_dish_id) || ds[0] || null;
    },

    _buildReqPayload() {
      return {
        factors: this.selectedFactors, horizon_days: this.horizonDays, neutralize_mode: 'default',
        combine_mode: 'equal', enabled_regimes: this.enabledRegimes, mainline_only: this.mainlineOnly,
        owner_pet: this.ownerPet, slot: this.equipSlot,
      };
    },

    _buildDishPayload(dish) {
      const rMode = ['fast_stir', 'slow_stew', 'weather_special'].includes(dish?.dish_id)
        ? dish.dish_id
        : (dish?.metrics?.recipe_mode || 'standard');
      return {
        ...this._buildReqPayload(),
        factors: dish?.dish_factors?.length ? dish.dish_factors : this.selectedFactors,
        horizon_days: dish?.horizon_days || 5,
        enabled_regimes: dish?.enabled_regimes?.length ? dish.enabled_regimes : this.enabledRegimes,
        recipe_mode: rMode,
      };
    },

    async _runEval() {
      if (!this.selectedFactors.length) return;
      const catSeq = this._seq, eseq = ++this._evalSeq, expAsof = this.catalog?.asof || '';
      this.evaluating = true; this._paint();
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
          if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        }
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) toast('合成回测失败：' + (err?.message || err));
      } finally {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) { this.evaluating = false; this._paint(); }
      }
    },

    _paint() {
      if (!this.destroyed && this.host) this.host.innerHTML = `<div class="fw-root">${renderTopbar(this)}<div class="fw-grid">${renderMasterPane(this)}${renderInspectorPane(this)}</div></div>`;
    },
  }],
};

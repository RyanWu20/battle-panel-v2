// factor 工作台 V1 · 前端主入口（标准 mount/unmount、主题切换订阅、SimReplay 时钟同步与防抖快验 · <= 120 行）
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
        host, ctx, destroyed: false, _seq: 0, _evalSeq: 0, _debounceTimer: null,
        mode: 'fast', vizTab: 'nav', catalog: null, fpacks: [], petCards: [],
        selectedFactors: [], horizonDays: 5, neutralizeMode: 'default', combineMode: 'equal',
        mainlineOnly: false, enabledRegimes: [], collapsedTiers: new Set(),
        ownerPet: '鲸鱼娘', equipSlot: 'size_multiplier', hypothesis: '', hypothesisDirty: false,
        evalResult: null, activePackId: '', loadingCube: false, evaluating: false,
        savingPack: false, sendingDojo: false,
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
      this.host = this.ctx = this.catalog = this.evalResult = null;
    },
    async refresh() { if (!this.destroyed) await this._loadAll(false); },
    async onSimClockChange(ev) {
      const modeFlip = Boolean(ev?.session) !== Boolean(ev?.prev);
      if (!this.destroyed && (!ev || ev.dateChanged || ev.timeChanged || ev.revealChanged || modeFlip)) { this._cancelEval(); this.evalResult = null; await this._loadAll(false); }
    },

    async _loadAll(forceRebuild) {
      const seq = ++this._seq;
      this._cancelEval(); this.evalResult = null; this.activePackId = '';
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
          this.selectedFactors = ['dl_quadrant_score', 'chip_waterline_bias', 'vol_atr_norm_14'].filter((id) => availSet.has(id));
          if (!this.selectedFactors.length) this.selectedFactors = [...availSet].slice(0, 2);
        }
        if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
        this.loadingCube = false; this._paint();
        if (this.selectedFactors.length) await this._runEval();
      } catch (err) {
        if (this.destroyed || seq !== this._seq) return;
        this.loadingCube = false;
        this.host.innerHTML = `<div class="fw-root"><div class="fw-card fw-warn">因子工作台加载失败：${esc(err?.message || err)}</div></div>`;
      }
    },

    _scheduleEval() {
      if (this._debounceTimer) clearTimeout(this._debounceTimer);
      if (!this.hypothesisDirty) this.hypothesis = buildDefaultHypothesis(this);
      if (!this.selectedFactors.length) { this.evalResult = null; this._paint(); return; }
      this._paint();
      this._debounceTimer = setTimeout(() => { if (!this.destroyed) this._runEval(); }, 160);
    },

    _buildReqPayload() {
      return {
        factors: this.selectedFactors, horizon_days: this.horizonDays, neutralize_mode: this.neutralizeMode,
        combine_mode: this.combineMode, enabled_regimes: this.enabledRegimes, mainline_only: this.mainlineOnly,
        owner_pet: this.ownerPet, slot: this.equipSlot,
      };
    },

    async _runEval() {
      if (!this.selectedFactors.length) return;
      const catSeq = this._seq, eseq = ++this._evalSeq, expAsof = this.catalog?.asof || '';
      this.evaluating = true; this._paint();
      try {
        const res = await this.ctx.api.post('/eval_fast', this._buildReqPayload());
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq && (!expAsof || !res?.asof || res.asof === expAsof)) this.evalResult = res;
      } catch (err) {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) toast('快验失败：' + (err?.message || err));
      } finally {
        if (!this.destroyed && catSeq === this._seq && eseq === this._evalSeq) { this.evaluating = false; this._paint(); }
      }
    },

    _paint() {
      if (!this.destroyed && this.host) this.host.innerHTML = `<div class="fw-root">${renderTopbar(this)}<div class="fw-grid">${renderMasterPane(this)}${renderInspectorPane(this)}</div></div>`;
    },
  }],
};

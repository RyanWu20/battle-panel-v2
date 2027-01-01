// 情绪温度计 · 前端入口（projects/panel-v2，import 期零 DOM 副作用；恐慌分直读上游 panic_score 口径零重算）
import { injectStyle } from './frontend/css.js';
import {
  EMOTION_WINDOW, HISTORY_FETCH_DAYS, num, pctRank, burstRate, splitSegments, decide, decide_v2, isPanicRightTurn, bandOf,
  heroZoneOf, buildGaugeGeometry, buildDimRulerModel, buildPrevComparisonModel,
  normDate8, fmtSignedPct, resolveLiveState, el,
} from './frontend/helpers.js';
import { extractZtLiveProgress, resolveBurstState } from './frontend/live_panels.js';
import { renderThermometer } from './frontend/sections.js';

export {
  HISTORY_FETCH_DAYS, num, pctRank, burstRate, splitSegments, decide, decide_v2, isPanicRightTurn, bandOf,
  heroZoneOf, buildGaugeGeometry, buildDimRulerModel, buildPrevComparisonModel,
  normDate8, fmtSignedPct, resolveLiveState, extractZtLiveProgress, resolveBurstState,
  snapshotSignature, buildGuideModel,
};

const LIVE_POLL_MS = 60000, SYNC_POLL_MS = 1500, SYNC_TIMEOUT_MS = 30000;
let activeCleanup = null;

function snapshotSignature(meta) {
  const files = (meta && meta.snapshots && meta.snapshots.files) || {};
  return ['index_880008', 'margin_market', 'dragon_market'].map((k) => { const f = files[k] || {}; return `${k}:${f.exists ? '1' : '0'}:${String(f.mtime || 0)}`; }).join('|');
}

function buildGuideModel(meta, dims, today) {
  const missingSnaps = (meta && meta.snapshots && Array.isArray(meta.snapshots.missing)) ? meta.snapshots.missing : [];
  const snapLabels = missingSnaps.map((x) => x && (x.label || x.file || x.key)).filter(Boolean);
  const rows = dims && num(dims.sentiment_rows), shortHistory = !today || (rows !== null && rows < 20);
  if (!shortHistory && !snapLabels.length) return null;
  const parts = [];
  if (snapLabels.length) parts.push(`缺少温度计轻快照（${snapLabels.join('、')}），点「补齐轻快照」约 1–4 秒自动联网补齐。`);
  if (shortHistory) parts.push(`${rows !== null ? `当前仅 ${rows} 日样本` : '当前缺少全市场历史日线'}，完整 250 日分位请在引导页执行「联网初始化」或在右下角托盘执行「立即执行盘后日更」。`);
  return { title: snapLabels.length ? '轻快照待补齐' : '历史样本不足', message: parts.join(' '), canSync: Boolean((meta && meta.refresh_script) || snapLabels.length), missingSnaps: snapLabels, shortHistory };
}

function emitToast(text) {
  if (typeof document === 'undefined') return;
  const CE = (typeof window !== 'undefined' && typeof window.CustomEvent === 'function') ? window.CustomEvent : (typeof CustomEvent === 'function' ? CustomEvent : null);
  if (CE) try { document.dispatchEvent(new CE('panel:toast', { detail: { text } })); } catch (_) {}
}

export default {
  cards: [{
    id: 'thermometer.main', title: '情绪温度计', slot: 'main', order: 74,
    async mount(host, ctx) {
      if (this._thm && typeof this._thm.dispose === 'function') { this._thm.dispose(); this._thm = null; }
      injectStyle();
      const root = el('div', 'thm-root notranslate');
      root.setAttribute('translate', 'no');
      host.append(root);

      const bar = el('div', 'thm-bar'), stamp = el('span', 'thm-bar-stamp', '读数读取中…'), hint = el('span', null, '');
      const btn = Object.assign(el('button', 'thm-btn', '刷新'), { type: 'button' });
      const syncBtn = Object.assign(el('button', 'thm-btn is-ghost', '补齐轻快照'), { type: 'button', title: '联网补齐全A指数日线、全市场两融与龙虎榜轻快照（约 1–4 秒，不重拉全 A K 线）' });
      bar.append(stamp, hint, el('span', 'thm-grow'), btn, syncBtn);
      root.append(bar);

      let hasPainted = false, loadSeq = 0, alive = true, inFlight = false;
      let pollTimer = null, snapPollTimer = null, syncBusy = false, latestMeta = null;
      const clearPoll = () => { if (pollTimer !== null) { clearInterval(pollTimer); pollTimer = null; } };
      const clearSync = () => { if (snapPollTimer !== null) { clearInterval(snapPollTimer); snapPollTimer = null; } };
      const setSyncState = (busy, text) => { syncBusy = busy; syncBtn.disabled = busy; syncBtn.textContent = text || (busy ? '补齐中…' : '补齐轻快照'); };

      function mountGuideBar(guide) {
        root.querySelector('.thm-guide-bar')?.remove();
        if (!guide) return;
        const box = el('div', 'thm-guide-bar'), txt = el('div', 'thm-guide-text');
        txt.append(el('b', null, guide.title + '：'), document.createTextNode(guide.message));
        box.append(txt);
        if (guide.canSync) {
          const qb = Object.assign(el('button', 'thm-btn is-ghost', syncBusy ? '补齐中…' : '立即补齐轻快照'), { type: 'button', disabled: syncBusy });
          qb.addEventListener('click', triggerSyncSnapshots); box.append(qb);
        }
        bar.insertAdjacentElement('afterend', box);
      }

      async function triggerSyncSnapshots() {
        if (!alive || syncBusy) return;
        const scriptKey = (latestMeta && latestMeta.refresh_script) || 'thermometer_refresh', baseSig = snapshotSignature(latestMeta), startedAt = Date.now();
        setSyncState(true, '补齐中…'); hint.textContent = '正在联网补齐温度计轻快照…';
        let r = null;
        try { r = await ctx.api.post('/api/shell/run-script', { name: scriptKey }); }
        catch (err) { setSyncState(false, '补齐轻快照'); hint.textContent = ''; return emitToast('轻快照补齐不可用：' + (err && err.message ? err.message : String(err))); }
        if (!r || !r.ok) {
          if (r && r.reason === 'busy') emitToast('轻快照正在后台补齐中，请稍候…');
          else { setSyncState(false, '补齐轻快照'); hint.textContent = ''; return emitToast('轻快照补齐未启动：' + ((r && r.detail) || '请求失败')); }
        }
        clearSync();
        snapPollTimer = setInterval(async () => {
          if (!alive) return clearSync();
          const elapsed = Date.now() - startedAt;
          let m = null; try { m = await ctx.api.get('/meta'); } catch (_) {}
          const changed = Boolean(m && snapshotSignature(m) !== baseSig);
          if (changed || elapsed >= SYNC_TIMEOUT_MS) {
            clearSync(); setSyncState(false, '补齐轻快照'); await load({ silent: true });
            return emitToast(changed ? '温度计轻快照已补齐并刷新' : '已重新读取温度计快照（若仍缺失请检查网络或日更日志）');
          }
          setSyncState(true, `补齐中 ${Math.max(1, Math.round(elapsed / 1000))}s`);
        }, SYNC_POLL_MS);
      }

      const syncPollTimer = (shouldPoll) => {
        clearPoll();
        if (alive && shouldPoll) pollTimer = setInterval(() => { if (!alive) clearPoll(); else if (!inFlight) load({ silent: true }); }, LIVE_POLL_MS);
      };

      async function load(opts) {
        if (!alive) return;
        const silent = !!(opts && opts.silent), manual = !!(opts && opts.manual), seq = ++loadSeq;
        inFlight = true;
        if (hasPainted) { if (!silent) hint.textContent = '刷新读数中…'; }
        else if (!silent) {
          const box = el('div', 'thm-loading'); box.append(el('i', 'thm-spin'), el('span', null, '正在读取市场情绪与恐慌分位…'));
          root.textContent = ''; root.append(bar, box);
        }
        try {
          let emotion = null, panic = null, meta = null, regime = null, emotionErr = null, panicErr = null;
          await Promise.all([
            ctx.api.get('/api/p/emotion/payload?history_days=' + HISTORY_FETCH_DAYS).then((v) => { emotion = v; }).catch((e) => { emotionErr = e; }),
            ctx.api.get('/api/panic').then((v) => { panic = v; }).catch((e) => { panicErr = e; }),
            ctx.api.get('/meta').then((v) => { meta = v; }).catch(() => { meta = null; }),
            ctx.api.get('/api/p/amv/regime').then((v) => { regime = v; }).catch(() => { regime = null; }),
          ]);
          if (!alive || seq !== loadSeq) { if (!alive) clearPoll(); return; }

          let dims = null, dimsErr = null;
          try {
            const params = new URLSearchParams(), set = (k, v) => { const n = num(v); if (n !== null) params.set(k, String(n)); };
            const todayDate = emotion && emotion.today ? normDate8(emotion.today.date || emotion.asof) : '';
            if (emotion && emotion.today) {
              const t = emotion.today, lv = resolveLiveState(emotion, t);
              set('promo_rate', t.promotion_2b); set('promo_base', t.promotion_base);
              if (t.promotion_label) params.set('promo_label', String(t.promotion_label));
              if (todayDate && (lv.isLive || t.is_live)) {
                params.set('live_date', todayDate);
                if (lv.livePhase) params.set('live_phase', String(lv.livePhase));
                [['live_up', t.up_cnt], ['live_down', t.down_cnt], ['live_zt', t.zt_total], ['live_dt', t.dt_total], ['live_zt_ever', t.zt_ever], ['live_height', t.height], ['live_lb2plus', t.lb2plus]].forEach(([k, v]) => set(k, v));
              }
            }
            if (panic && todayDate && normDate8(panic.trade_date) === todayDate) {
              const items = Object.fromEntries((panic.items || []).map((it) => [it.key, it]));
              if (items.median) { set('panic_median', items.median.value); set('panic_median_q', items.median.percentile); }
              if (items.amount) { set('panic_amount', items.amount.value); set('panic_amount_q', items.amount.percentile); }
            }
            dims = await ctx.api.get('/dims' + (params.toString() ? '?' + params.toString() : ''));
          } catch (err) { dimsErr = err; }
          if (!alive || seq !== loadSeq) { if (!alive) clearPoll(); return; }

          latestMeta = meta;
          const today = (emotion && emotion.today) || null;
          if (!today) {
            clearPoll(); root.textContent = '';
            root.append(bar, el('div', 'thm-msg',
              `情绪指数暂未就绪，缺数据时不填零。\n原因：${emotionErr ? String(emotionErr.message || emotionErr) : '当日读数暂未生成'}\n请确认日线与情绪快照已同步，或在右下角托盘点击「立即执行盘后日更」。`));
            return mountGuideBar(buildGuideModel(meta, dims, null));
          }
          const fullHist = Array.isArray(emotion.history) ? emotion.history : [], hist = fullHist.slice(-EMOTION_WINDOW);
          const pdates = {};
          for (const p of ((panic && panic.series) || [])) {
            if (p && p.date) { pdates[p.date] = p; const k8 = normDate8(p.date); if (k8) pdates[k8] = p; }
          }
          if (panic && normDate8(panic.trade_date) === normDate8(today.date) && num(panic.value) !== null) {
            const pRatio = panic.volume ? num(panic.volume.ratio) : null;
            [today.date, panic.trade_date, normDate8(today.date)].filter(Boolean).forEach((d) => {
              pdates[d] = { ...(pdates[d] || {}), date: d, value: panic.value, ...(pRatio !== null ? { amount_ratio: pRatio } : {}) };
            });
          }
          const prev = hist.length > 1 ? hist[hist.length - 2] : null, live = resolveLiveState(emotion, today);
          hasPainted = true;
          activeCleanup = renderThermometer({ root, bar, stamp, hint, d: { emotion, panic, meta, regime, today, hist, fullHist, prev, pdates, panicErr, dims, dimsErr }, calm: () => { if (activeCleanup) { activeCleanup(); activeCleanup = null; } } });
          mountGuideBar(buildGuideModel(meta, dims, today));
          syncPollTimer(Boolean(live.isLive || live.livePhase === 'PREOPEN'));
          if (manual) emitToast(live.isLive ? '情绪温度计已刷新（实时）' : '情绪温度计已刷新');
        } finally { if (seq === loadSeq) inFlight = false; }
      }

      syncBtn.addEventListener('click', triggerSyncSnapshots);
      btn.addEventListener('click', () => load({ manual: true }));
      this._thm = { load, dispose() { alive = false; clearPoll(); clearSync(); } };
      await load();
    },
    async refresh() { if (this._thm && typeof this._thm.load === 'function') await this._thm.load({ silent: true }); },
    async onSimClockChange(ev) {
      const pitTier = (t) => (!t ? -1 : (t >= '17:30:00' ? 2 : (t >= '15:00:00' ? 1 : 0)));
      const curT = ev && ev.session && ev.session.as_of_time, prevT = ev && ev.prev && ev.prev.as_of_time;
      const pitChanged = Boolean(curT && prevT && pitTier(curT) !== pitTier(prevT));
      if (ev && (ev.dateChanged || ev.revealChanged || pitChanged) && this._thm && typeof this._thm.load === 'function') await this._thm.load({ silent: true });
    },
    async unmount() { if (this._thm) { this._thm.dispose(); this._thm = null; } if (activeCleanup) { activeCleanup(); activeCleanup = null; } },
  }],
};

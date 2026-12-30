// 概念追踪二期：每周定时配置 + 绑定专家新会话「立即运行」控制浮层单测
import assert from 'node:assert/strict';
import test from 'node:test';
import { JSDOM } from 'jsdom';

import {
  WEEKDAY_NAMES,
  createWeeklyController,
  filterSelectableExperts,
  formatWeeklyPill,
  weeklyPopoverHtml,
} from '../../frontend/weekly.js';

function makeDom() {
  const dom = new JSDOM(`<!doctype html><html><body>
    <button type="button" data-k="wkBtn"><span data-k="wkLabel"></span></button>
    <div data-k="wkPop" hidden></div>
  </body></html>`);
  const doc = dom.window.document;
  return {
    dom,
    el: {
      wkBtn: doc.querySelector('[data-k="wkBtn"]'),
      wkLabel: doc.querySelector('[data-k="wkLabel"]'),
      wkPop: doc.querySelector('[data-k="wkPop"]'),
    },
  };
}

test('formatWeeklyPill reflects running, paused, failed, and active weekly schedule', () => {
  assert.equal(WEEKDAY_NAMES.length, 7);
  assert.deepEqual(formatWeeklyPill({ enabled: true, weekday: 4, time_hm: '20:30' }, { status: 'idle' }), {
    text: '每周五 20:30',
    cls: 'is-on',
  });
  assert.deepEqual(formatWeeklyPill({ enabled: false, weekday: 4, time_hm: '20:30' }, { status: 'idle' }), {
    text: '自动追踪已暂停',
    cls: 'is-paused',
  });
  assert.deepEqual(formatWeeklyPill({ enabled: true, weekday: 1, time_hm: '19:00' }, { status: 'running' }), {
    text: '追踪运行中…',
    cls: 'is-running',
  });
  assert.deepEqual(formatWeeklyPill({ enabled: true, weekday: 2, time_hm: '21:15' }, { status: 'failed' }), {
    text: '每周三 21:15',
    cls: 'is-warn',
  });
});

test('filterSelectableExperts excludes default butler alma and offline/non-tier1 hosts', () => {
  const list = filterSelectableExperts({
    ui_hosts: [
      { id: 'alma', label: 'Alma', tier: 1, available: true },
      { id: 'alma::alma', label: 'Alma · 总管家', tier: 1, available: true },
      { id: 'alma::summer', label: 'Alma · 夏天', tier: 1, available: true },
      { id: 'alma::xiaoqiao', label: 'Alma · 小乔', tier: 1, available: true },
      { id: 'codex', label: 'Codex CLI', tier: 1, available: false },
      { id: 'cursor', label: 'Cursor', tier: 2, available: true },
    ],
  });
  assert.deepEqual(list, [
    { id: 'alma::summer', label: 'Alma · 夏天' },
    { id: 'alma::xiaoqiao', label: 'Alma · 小乔' },
  ]);
});

test('weeklyPopoverHtml renders isolated session badge, gate summary, and replay readonly lock', () => {
  const html = weeklyPopoverHtml({
    replay: false,
    schedule: { enabled: true, weekday: 4, time_hm: '20:30', requested_host: 'alma::summer' },
    status: {
      status: 'done',
      trigger: 'manual',
      host_label: 'Alma · 夏天',
      session_id: 'thr_fresh_20261230_abcd',
      fresh_session: true,
      finished_at: '2026-12-30T20:35:00',
      detail: '总表与事件轴更新完成',
      event_gate_summary: { admitted_hard: 2, folded_secondary: 1, merged_duplicates: 3, dropped_noise: 4 },
    },
    experts: [{ id: 'alma::summer', label: 'Alma · 夏天' }],
    draftEnabled: true,
    draftWeekday: 4,
    draftTime: '20:30',
    draftHost: 'alma::summer',
  });
  assert.match(html, /独立新会话/);
  assert.match(html, /事件闸门：主轴 \+2 · 折叠 1 · 合并重讯 3 · 滤噪 4/);
  assert.match(html, /Alma · 夏天/);

  const replayHtml = weeklyPopoverHtml({
    replay: true,
    schedule: { enabled: true, weekday: 4, time_hm: '20:30' },
    status: { status: 'idle' },
    experts: [],
    draftEnabled: true,
    draftWeekday: 4,
    draftTime: '20:30',
    draftHost: '',
  });
  assert.match(replayHtml, /回放只读/);
  assert.match(replayHtml, /data-cpact="wk-run-now" disabled/);
});

test('createWeeklyController saves schedule, triggers fresh-session run, and refreshes on completion', async () => {
  const { el } = makeDom();
  const postCalls = [];
  let pollStep = 0;
  let completedCount = 0;

  const api = {
    async get(url) {
      if (url === '/api/concept.json?weekly=1') {
        pollStep += 1;
        if (pollStep <= 2) {
          return {
            ok: true,
            replay: false,
            schedule: { enabled: true, weekday: 4, time_hm: '20:30', requested_host: '' },
            status: { status: 'idle' },
          };
        }
        return {
          ok: true,
          replay: false,
          schedule: { enabled: true, weekday: 2, time_hm: '21:00', requested_host: 'alma::summer' },
          status: {
            status: pollStep === 3 ? 'running' : 'done',
            trigger: 'manual',
            host_id: 'alma::summer',
            session_id: 'thr_isolated_998877',
            fresh_session: true,
          },
        };
      }
      if (url === '/api/ai/hosts') {
        return {
          ui_hosts: [
            { id: 'alma::alma', label: 'Alma Butler', tier: 1, available: true },
            { id: 'alma::summer', label: 'Alma · 夏天', tier: 1, available: true },
          ],
        };
      }
      throw new Error('unexpected GET ' + url);
    },
    async post(url, body) {
      postCalls.push({ url, body });
      if (url === '/api/ops/tasks/concept_weekly/schedule') {
        return { ok: true, schedule: { ...body } };
      }
      if (url === '/api/ops/tasks/concept_weekly/run') {
        return { ok: true, status: 'running', message: '已启动独立新会话执行概念追踪' };
      }
      throw new Error('unexpected POST ' + url);
    },
  };

  let alive = true;
  const ctrl = createWeeklyController({
    api,
    el,
    isAlive: () => alive,
    onCompleted: () => { completedCount += 1; },
  });

  await ctrl.syncOnMount();
  assert.equal(el.wkLabel.textContent, '每周五 20:30');

  ctrl.toggle();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(el.wkPop.hidden, false);
  assert.equal(ctrl.state.draftHost, 'alma::summer');

  ctrl.pickDay(2);
  const tInp = el.wkPop.querySelector('[data-wk-input="time"]');
  tInp.value = '21:00';
  ctrl.onInputChange(tInp);
  await ctrl.saveSchedule();

  assert.equal(postCalls[0].url, '/api/ops/tasks/concept_weekly/schedule');
  assert.deepEqual(postCalls[0].body, {
    enabled: true,
    weekday: 2,
    weekdays: [2],
    time_hm: '21:00',
    requested_host: 'alma::summer',
  });
  assert.equal(el.wkLabel.textContent, '每周三 21:00');

  await ctrl.runNow();
  assert.equal(postCalls[1].url, '/api/ops/tasks/concept_weekly/run');
  assert.deepEqual(postCalls[1].body, {
    async_run: true,
    force: true,
    requested_host: 'alma::summer',
  });
  assert.equal(el.wkLabel.textContent, '追踪运行中…');

  ctrl.destroy();
  alive = false;
  assert.equal(completedCount, 0);
});

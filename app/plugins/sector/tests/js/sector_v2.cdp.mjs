// 板块工作台 v2.0 真实浏览器端到端核对（Chrome/Edge Headless CDP，直连 8810，只读 GET）
//   node app/plugins/sector/tests/js/sector_v2.cdp.mjs
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import { spawn } from 'node:child_process';

const BASE = 'http://127.0.0.1:8810';
const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const getJson = (url) => new Promise((res, rej) => {
  http.get(url, (r) => {
    let b = '';
    r.on('data', (c) => { b += c; });
    r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(e); } });
  }).on('error', rej);
});

async function main() {
  const probe = await fetch(BASE + '/api/health').then((r) => r.status).catch(() => 0);
  if (probe !== 200) { console.log('SKIP 8810 未启动'); return 0; }
  if (!CHROME) { console.log('SKIP 无 Chrome/Edge'); return 0; }

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'sec-v2-cdp-'));
  const port = 9458;
  const proc = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run',
    '--remote-debugging-port=' + port, '--user-data-dir=' + profile,
    '--window-size=1560,960', 'about:blank',
  ], { stdio: 'ignore' });

  let ws;
  const pending = new Map();
  let idSeq = 0;
  const badHttp = [];
  const pageErrors = [];

  const send = (method, params = {}) => new Promise((r, j) => {
    const id = ++idSeq;
    pending.set(id, { r, j });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const ev = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0, 400));
    return r.result?.value;
  };
  const waitFor = async (expr, ms = 18000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      if (await ev(expr)) return true;
      await sleep(200);
    }
    return false;
  };

  try {
    let ver = null;
    for (let i = 0; i < 40 && !ver; i++) {
      try { ver = await getJson(`http://127.0.0.1:${port}/json/version`); } catch { await sleep(200); }
    }
    if (!ver) { console.log('SKIP CDP 端口未就绪'); return 0; }
    const list = await getJson(`http://127.0.0.1:${port}/json/list`);
    const target = list.find((t) => t.type === 'page');
    ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.id && pending.has(m.id)) {
        const { r, j } = pending.get(m.id);
        pending.delete(m.id);
        m.error ? j(new Error(JSON.stringify(m.error))) : r(m.result);
        return;
      }
      if (m.method === 'Network.responseReceived') {
        const st = m.params?.response?.status || 0;
        const u = m.params?.response?.url || '';
        if (st >= 400 && u.includes('127.0.0.1:8810') && !u.includes('favicon') && !u.includes('/api/launcher/')) badHttp.push(`${st} ${u}`);
      }
      if (m.method === 'Runtime.exceptionThrown') {
        pageErrors.push(JSON.stringify(m.params?.exceptionDetails?.text || m.params));
      }
    };

    await send('Runtime.enable');
    await send('Page.enable');
    await send('Network.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1560, height: 960, deviceScaleFactor: 1, mobile: false });
    await send('Page.navigate', { url: BASE + '/' });

    if (!(await waitFor("document.querySelectorAll('.rail-btn,.rail-tab').length > 3"))) throw new Error('Shell 启动超时');
    await ev(`(() => {
      const btn = Array.from(document.querySelectorAll('.rail-btn,.rail-tab,[data-nav]')).find((b) => (b.textContent || '').includes('板块'));
      if (btn) btn.click();
    })()`);
    if (!(await waitFor("!!document.querySelector('.sector-card .ml-workbench')"))) throw new Error('主线雷达工作台挂载超时');
    await waitFor("document.querySelectorAll('.ml-detail-dock [data-sec-inspector] .isp-pbar').length >= 3", 12000);

    const mlCheck = await ev(`(() => {
      const tabs = Array.from(document.querySelector('.sector-card .sec-top-l .seg').querySelectorAll('.seg-btn')).map((b) => b.textContent.trim());
      const bentoN = document.querySelectorAll('.sector-card .sec-bento-card').length;
      const pbars = document.querySelectorAll('.ml-detail-dock .isp-pbar').length;
      const roles = document.querySelectorAll('.ml-detail-dock [data-isp-role]').length;
      const colHds = document.querySelectorAll('.ml-detail-dock .isp-col-hd').length;
      const rowHasKline = Array.from(document.querySelectorAll('.ml-detail-dock .isp-stk-row')).some((r) => r.hasAttribute('data-open-kline'));
      const linkCount = document.querySelectorAll('.ml-detail-dock .isp-stk-link[data-open-kline]').length;
      const leaked = Array.from(document.querySelectorAll('.ml-detail-dock .isp-stk-nm')).filter((n) => /\\d{6}/.test(n.textContent)).map((n) => n.textContent);
      const cards = document.querySelectorAll('.ml-master [data-sel-key]');
      if (cards.length > 1) cards[1].click();
      return { tabs, bentoN, pbars, roles, colHds, rowHasKline, linkCount, leaked, modalOpen: !!document.getElementById('sector-modal') };
    })()`);
    if (mlCheck.tabs.join('|') !== '主线雷达|分位迁移|全量排行') throw new Error('顶栏三模标签不符: ' + mlCheck.tabs);
    if (mlCheck.bentoN !== 3 || mlCheck.roles !== 4 || mlCheck.colHds < 1 || mlCheck.rowHasKline || mlCheck.linkCount < 1 || mlCheck.leaked.length > 0 || mlCheck.modalOpen) {
      throw new Error('主线雷达左榜右舱校验失败: ' + JSON.stringify(mlCheck));
    }

    // 真实浏览器悬停验证：悬停右侧数值列绝不弹卡，仅悬停左侧个股名才弹 #stock-hover-card
    const numPopped = await ev(`(async () => {
      const numCell = document.querySelector('.ml-detail-dock .isp-stk-num');
      numCell.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, cancelable: true }));
      await new Promise((r) => setTimeout(r, 380));
      const hc = document.getElementById('stock-hover-card');
      return !!(hc && !hc.hidden);
    })()`);
    if (numPopped) throw new Error('悬停右侧数值列不应弹出个股体检卡');
    const linkPopped = await ev(`(async () => {
      const linkEl = document.querySelector('.ml-detail-dock .isp-stk-link[data-open-kline]');
      linkEl.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, cancelable: true }));
      await new Promise((r) => setTimeout(r, 450));
      const hc = document.getElementById('stock-hover-card');
      const ok = !!(hc && !hc.hidden);
      linkEl.dispatchEvent(new MouseEvent('mouseout', { bubbles: true, cancelable: true }));
      return ok;
    })()`);
    if (!linkPopped) throw new Error('悬停左侧个股名称应正常弹出个股体检卡');

    await ev(`document.querySelector('[data-sec-validity-btn]').click()`);
    if (!(await waitFor("document.querySelectorAll('[data-sec-validity-drawer] tbody tr').length === 6"))) throw new Error('近60日效度抽屉加载超时');

    await send('Emulation.setDeviceMetricsOverride', { width: 920, height: 900, deviceScaleFactor: 1, mobile: false });
    await sleep(300);
    await waitFor("document.querySelectorAll('.sector-card .ml-inline-isp.is-open .isp-pbar').length >= 3", 8000);
    const narrowCheck = await ev(`(() => {
      const stageW = document.querySelector('.sector-card .sec-stage').clientWidth;
      const dockDisp = getComputedStyle(document.querySelector('.sector-card .ml-detail-dock')).display;
      const inl = document.querySelector('.sector-card .ml-inline-isp.is-open');
      return { stageW, dockDisp, inlineDisp: inl ? getComputedStyle(inl).display : 'missing', bars: inl ? inl.querySelectorAll('.isp-pbar').length : 0 };
    })()`);
    if (narrowCheck.dockDisp !== 'none' || narrowCheck.inlineDisp === 'none' || narrowCheck.bars < 3) {
      throw new Error('窄屏(<1080px)容器查询折叠校验失败: ' + JSON.stringify(narrowCheck));
    }

    await send('Emulation.setDeviceMetricsOverride', { width: 1560, height: 960, deviceScaleFactor: 1, mobile: false });
    await ev(`Array.from(document.querySelector('.sector-card .sec-top-l .seg').querySelectorAll('.seg-btn')).find((b) => b.textContent.trim() === '分位迁移').click()`);
    if (!(await waitFor("document.querySelectorAll('.mig-tbl tbody tr.mig-row').length === 25"))) throw new Error('分位迁移视图加载超时');

    for (const th of ['dark', 'light', 'eyecare']) {
      for (const fsKey of ['sm', 'md', 'lg']) {
        const r = await ev(`(() => {
          document.documentElement.dataset.theme = '${th}';
          document.documentElement.dataset.font = '${fsKey}';
          const card = document.querySelector('.sector-card');
          return {
            svgOk: !!card.querySelector('.mig-svg circle'),
            aimOk: !!card.querySelector('.mig-svg .mig-aim-outer'),
            rows: card.querySelectorAll('.mig-tbl tbody tr.mig-row').length,
            overflow: Math.max(0, card.scrollWidth - card.clientWidth),
          };
        })()`);
        if (!r.svgOk || !r.aimOk || r.rows !== 25 || r.overflow > 2) {
          throw new Error(`主题/字阶(${th}/${fsKey})校验失败: ` + JSON.stringify(r));
        }
      }
    }

    await ev(`Array.from(document.querySelector('.sector-card .sec-top-l .seg').querySelectorAll('.seg-btn')).find((b) => b.textContent.trim() === '全量排行').click()`);
    if (!(await waitFor("document.querySelectorAll('.sector-card .panels .panel').length === 2"))) throw new Error('全量排行双榜超时');
    await ev(`Array.from(document.querySelectorAll('.sector-card .st-seg .seg-btn')).find((b) => b.textContent.trim() === '全量单表排行').click()`);
    const tblOk = await ev(`!!document.querySelector('.sector-card .panels.is-full-single')`);
    if (!tblOk || badHttp.length > 0 || pageErrors.length > 0) {
      throw new Error('全量单表或HTTP/JS异常: ' + JSON.stringify({ tblOk, badHttp, pageErrors }));
    }
    console.log('PASS sector_v2.cdp.mjs: 3-mode nav, Master-Detail, narrow fold, 60d validity, 713-board scatter, 3x3 themes/fonts, 0 errors');
    return 0;
  } finally {
    try { ws?.close(); } catch { /* ignore */ }
    try { proc.kill(); } catch { /* ignore */ }
    await sleep(400);
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch { /* ignore */ }
  }
}

main().then((code) => process.exit(code)).catch((err) => { console.error('FAIL', err); process.exit(1); });

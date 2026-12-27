import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const WEB = join(dirname(dirname(HERE)), 'web');
const read = (f) => readFileSync(join(WEB, f), 'utf-8');

test('shell AI frontend files contain no retired API-key endpoints', () => {
  const retired = ['/api/ai/config', '/api/ai/test', '/api/ai/models', '/api/ai/recognize', '/api/ai/review/generate', '/api/ai/ask/stream'];
  for (const name of ['shell.html', 'shell_ai.js', 'shell_ai_concept.js', 'shell_ai_settings.js', 'shell_ai_drawer.js', 'shell_ledger.js']) {
    const src = read(name);
    for (const ep of retired) {
      assert.equal(src.includes(ep), false, `${name} must not reference retired endpoint ${ep}`);
    }
  }
});

test('shell AI bridge wires new host/run endpoints, review event, and theme guards', () => {
  const html = read('shell.html');
  assert.match(html, /AI 协作宿主（免 API Key）/);
  assert.equal(html.includes('id="ai-api-key"'), false);
  assert.equal(html.includes('id="ai-hana-agent-wrap"'), false);
  assert.equal(html.includes('id="btn-ai-locator"'), false);
  assert.match(html, /id="btn-ai-pair-open"/);
  assert.match(html, /id="ai-pair-box"/);
  assert.match(html, /id="ai-mcp-url"/);

  const settings = read('shell_ai_settings.js');
  assert.match(settings, /\/api\/ai\/hosts/);
  assert.match(settings, /\/api\/ai\/hosts\/select/);
  assert.match(settings, /\/api\/ai\/hosts\/pair\/init/);
  assert.match(settings, /\/api\/ai\/hosts\/pair\/clipboard/);
  assert.match(settings, /panel:ai-hosts-updated/);
  assert.doesNotMatch(settings, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(settings, /\b(?:rgba?|hsla?)\s*\(/);

  const workshop = read('shell_ai.js');
  assert.match(workshop, /\/api\/ai\/runs/);
  assert.match(workshop, /\/commit/);
  assert.match(workshop, /\/cancel/);
  assert.match(workshop, /panel:review-generated/);
  assert.equal(workshop.includes('API 一键生成'), false);
  assert.equal(workshop.includes("activeRun?.host_id === 'web_ai'"), false);
  assert.match(workshop, /Boolean\(activeRun\?\.clipboard_prompt\)\s*\|\|\s*activeRun\?\.status\s*===\s*'WAITING_PASTE'/);
  assert.doesNotMatch(workshop, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(workshop, /\b(?:rgba?|hsla?)\s*\(/);

  const drawer = read('shell_ai_drawer.js');
  assert.match(drawer, /\/api\/ai\/ask\/prompt/);
  assert.match(drawer, /snapshot_preview/);
  assert.match(drawer, /data-open-kline/);
  assert.equal(drawer.includes('一键复制含实时快照提示词'), false);
  assert.equal(drawer.includes('输入追问'), false);
  assert.equal(drawer.includes('工单深挖'), false);
  assert.match(drawer, /data-aid="copy-prompt"[^>]*>📋 提示词</);

  const ledger = read('shell_ledger.js');
  assert.match(ledger, /复制提示词给外部 AI 识图/);
  assert.match(ledger, /本地识股 \/ OCR（免 AI）/);

  const css = read('shell_ai_drawer.css');
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(css, /\b(?:rgba?|hsla?)\s*\(/);
  assert.equal(css.includes('::-webkit-scrollbar'), false);

  const conceptAi = read('shell_ai_concept.js');
  assert.match(conceptAi, /\/api\/ai\/concept\/prompt/);
  assert.match(conceptAi, /concept_master/);
  assert.match(conceptAi, /concept_card/);
  assert.match(conceptAi, /panel:concept-updated/);
  assert.equal(conceptAi.includes("activeRun?.host_id === 'web_ai'"), false);
  assert.match(conceptAi, /Boolean\(activeRun\?\.clipboard_prompt\)\s*\|\|\s*activeRun\?\.status\s*===\s*'WAITING_PASTE'/);
  assert.doesNotMatch(conceptAi, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(conceptAi, /\b(?:rgba?|hsla?)\s*\(/);
});

test('hostStatusMeta maps yellow CONNECTING, gray EXPIRED, and green MOUNTED states', async () => {
  const { hostStatusMeta } = await import('../../web/shell_ai_settings.js');
  const yellow = hostStatusMeta({ label: 'Hermes', status: 'CONNECTING', expires_in_s: 142 });
  assert.equal(yellow.dot, '🟡');
  assert.equal(yellow.cls, 'is-warn');
  assert.match(yellow.text, /142s/);

  const gray = hostStatusMeta({ label: 'Hermes', status: 'EXPIRED' });
  assert.equal(gray.dot, '⚪');
  assert.equal(gray.cls, 'is-exp');
  assert.match(gray.text, /超时/);

  const greenHttp = hostStatusMeta({ label: 'Hermes · quant_v1', status: 'MOUNTED', call_mode: 'http', available: true });
  assert.equal(greenHttp.dot, '🟢');
  assert.equal(greenHttp.cls, 'is-ok');
  assert.match(greenHttp.text, /HTTP/);
});

test('groupHostRoster collapses multi-subagent hosts into 1 card with primary selection', async () => {
  const { groupHostRoster } = await import('../../web/shell_ai_settings.js');
  const hosts = [
    { id: 'hana::agent-1', host_name: 'HANA', sub_agent_name: 'agent-1', locator_host: 'hana', status: 'MOUNTED', available: true },
    { id: 'hana::hanako', host_name: 'HANA', sub_agent_name: 'hanako', locator_host: 'hana', status: 'MOUNTED', available: true },
    { id: 'hana::data', host_name: 'HANA', sub_agent_name: 'data', locator_host: 'hana', status: 'MOUNTED', available: true },
    { id: 'hermes::alpha', host_name: 'Hermes', sub_agent_name: 'alpha', status: 'MOUNTED', available: true },
    { id: 'hermes::beta', host_name: 'Hermes', sub_agent_name: 'beta', status: 'MOUNTED', available: true },
    { id: 'clipboard::web_default', host_name: '网页端', sub_agent_name: 'web_default', status: 'MOUNTED', available: true },
  ];
  const def = groupHostRoster(hosts);
  assert.equal(def.length, 3);
  assert.equal(def[0].key, 'hana');
  assert.equal(def[0].multi, true);
  assert.equal(def[0].primary.id, 'hana::hanako');
  assert.equal(def[0].siblings.length, 2);
  assert.equal(def[1].key, 'hermes');
  assert.equal(def[1].multi, true);
  assert.equal(def[1].primary.id, 'hermes::alpha');
  assert.equal(def[2].multi, false);

  const custom = groupHostRoster(hosts, { primaryByGroup: { hana: 'hana::data', hermes: 'hermes::beta' } });
  assert.equal(custom[0].primary.id, 'hana::data');
  assert.equal(custom[1].primary.id, 'hermes::beta');
});

test('renderSafeMarkdown strips internal mood/think tags, renders financial tables, and links stock chips', async () => {
  const { renderSafeMarkdown } = await import('../../web/shell_ai_drawer.js');
  const md = [
    '<mood>',
    'Vibe: 好公司但估值偏贵',
    '</mood>',
    '<think>internal reasoning</think>',
    '### 财务体检',
    '| 指标 | 2024年 | 2025Q3 |',
    '| --- | --- | --- |',
    '| 营业收入 | 298.38亿 | **273.01亿** |',
    '关注 002371.SZ 关键支撑。',
  ].join('\n');
  const html = renderSafeMarkdown(md, [{ code: '002371.SZ', code6: '002371', name: '北方华创' }]);
  assert.equal(html.includes('Vibe:'), false);
  assert.equal(html.includes('internal reasoning'), false);
  assert.match(html, /<table class="aid-tbl">/);
  assert.match(html, /<th>2025Q3<\/th>/);
  assert.match(html, /<td><strong>273\.01亿<\/strong><\/td>/);
  assert.match(html, /data-open-kline="002371\.SZ"/);
});

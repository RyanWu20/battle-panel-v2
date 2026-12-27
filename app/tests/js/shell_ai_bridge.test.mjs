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

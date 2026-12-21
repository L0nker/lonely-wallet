'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf("const API_SETUP_RECOMMENDATION_STORAGE_KEY=");
const end = html.indexOf("async function saveDistribution()", start);
assert.ok(start >= 0 && end > start, 'API setup recommendation helper must exist');
const helper = html.slice(start, end);

const values = new Map();
const pages = [];
let promptCount = 0;
let promptTitle = '';
let promptMessage = '';
let acceptLabel = '';
const cancel = {textContent: 'Cancelar'};
const accept = {textContent: 'Salvar distribuição', className: 'danger'};
const document = {
  getElementById(id) {
    if (id === 'appConfirmCancel') return cancel;
    if (id === 'appConfirmAccept') return accept;
    return null;
  }
};
const context = {
  document,
  localStorage: {
    getItem(key) { return values.get(key) ?? null; },
    setItem(key, value) { values.set(key, String(value)); }
  },
  appConfirm(title, message, label) {
    promptCount++;
    promptTitle = title;
    promptMessage = message;
    acceptLabel = label;
    return Promise.resolve(false);
  },
  showPage(page) { pages.push(page); }
};
vm.runInNewContext(helper + '\nthis.offer=recommendApiSetupAfterFirstDistributionSave;', context, {timeout: 3000});

(async () => {
  await context.offer();
  assert.equal(promptCount, 1);
  assert.equal(promptTitle, 'Configure as APIs da carteira');
  assert.match(promptMessage, /cotações, os indicadores e a atualização automática/);
  assert.equal(acceptLabel, 'Configurar APIs');
  assert.equal(cancel.textContent, 'Cancelar');
  assert.equal(accept.className, 'danger');
  assert.equal(values.get('lonelyWalletApiSetupRecommendationShownV1'), '1');
  assert.deepEqual(pages, []);

  await context.offer();
  assert.equal(promptCount, 1, 'API recommendation must be shown only once');
  assert.deepEqual(pages, []);
  console.log('First-run Distribution API recommendation checks passed.');
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

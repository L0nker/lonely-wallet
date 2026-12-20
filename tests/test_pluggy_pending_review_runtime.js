const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('function pluggyMovimentacoesPendentes(rows){');
const end = html.indexOf('\nasync function loadPluggyState(){', start);
assert.ok(start >= 0 && end > start, 'renderer and resolve handler must exist');
const source = html.slice(start, end);

let activeCards = [];
const host = {
  innerHTML: '',
  querySelector(selector) {
    assert.equal(selector, '.pluggy-pending-row');
    return activeCards.length ? activeCards[0] : null;
  },
};
const context = {
  document: {
    getElementById(id) {
      assert.equal(id, 'pluggyMovimentacoesPendentes');
      return host;
    },
    createElement(tag) {
      return {
        tagName: tag,
        className: '',
        hidden: false,
        textContent: '',
        innerHTML: '',
        attributes: {},
        setAttribute(name, value) { this.attributes[name] = value; },
      };
    },
  },
  escapeHTML(value) {
    return String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
  },
  encodeURIComponent,
  async api(url, options) {
    assert.equal(url, '/api/pluggy/pending/tx-1/resolve');
    assert.equal(options.method, 'POST');
    assert.equal(options.skipAutoRefresh, true);
    return {ok: true};
  },
};
vm.createContext(context);
vm.runInContext(source, context);

context.pluggyMovimentacoesPendentes([{
  transaction_id: 'tx-1', ticker: '<ITSA4>', operacao: 'Compra',
  data: '2026-12-04', quantidade: 8, preco_unitario: 12.68, total: 101.44,
  motivo: '<preço não informado>',
}]);
assert.ok(host.innerHTML.includes('data-transaction-id="tx-1"'));
assert.ok(host.innerHTML.includes('>Já corrigi</button>'));
assert.ok(host.innerHTML.includes('&lt;ITSA4&gt;'));
assert.ok(host.innerHTML.includes('&lt;preço não informado&gt;'));

let removed = false;
const card = {
  querySelector(selector) {
    assert.equal(selector, '.pluggy-pending-error');
    return null;
  },
  remove() {
    removed = true;
    activeCards = [];
  },
};
activeCards = [card];
const button = {
  disabled: false,
  closest(selector) {
    assert.equal(selector, '.pluggy-pending-row');
    return card;
  },
};
(async () => {
  const result = await context.markPluggyPendingResolved('tx-1', button);
  assert.equal(result, true, 'successful review must resolve the action');
  assert.equal(button.disabled, true, 'the action is disabled while completing');
  assert.equal(removed, true, 'the resolved card must leave the DOM');
  assert.equal(host.innerHTML,
    '<div class="mini">Nenhuma movimentação pendente de importação.</div>',
    'the empty-state message must appear after the final card is removed');
  console.log('Pluggy pending review runtime checks passed.');
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

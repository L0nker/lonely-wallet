const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
function extract(name, next) {
  const start = html.indexOf(`function ${name}(`);
  assert(start >= 0, `${name} must exist`);
  const end = next ? html.indexOf(`function ${next}(`, start) : html.indexOf('\n}', start) + 2;
  assert(end > start, `${name} end must exist`);
  return html.slice(start, end);
}

const calls = { pages: [], selected: [], statuses: {}, inputs: {} };
const methods = ['bazin', 'graham'];
const calculatorAutoState = Object.fromEntries(methods.map(method => [method, {
  timer: null, request: 0, controller: null, items: [], selected: { ticker: 'OLD' }, detail: { old: true }
}]));
const sandbox = {
  calculatorAutoState,
  calculatorAllowedAssetTypes: { bazin: ['acao', 'fii'], graham: ['acao'] },
  calculatorAssetTypeNames: { acao: 'Ações', fii: 'FIIs', etf: 'ETFs' },
  document: { getElementById(id) { if (id === 'page-favoritos') return { classList: { contains() { return true; } } }; if (id === 'favoritesCalculatorSection') return { scrollIntoView() { calls.scrolled = true; } }; return calls.inputs[id] || null; } },
  window: { location: { search: '?page=resumo' }, history: { pushState() { calls.historyPushed = true; } }, setTimeout(callback) { callback(); } },
  URLSearchParams,
  showPage(...args) { calls.pages.push(args); },
  selectCalculatorAsset(...args) { calls.selected.push(args); },
  closeCalculatorAssetSuggestions() {},
  resetCalculatorAutomaticDisplay() {},
  calculatorAutoStatus(method, value) { calls.statuses[method] = value; },
  clearTimeout() {}
};
for (const method of methods) calls.inputs[`${method}AutoSearch`] = { value: '' };
vm.createContext(sandbox);
vm.runInContext([
  extract('prefillUnsupportedCalculatorAsset', 'openCalculatorInFavorites'),
  extract('openCalculatorInFavorites', 'openFavoriteAssetInCalculator'),
  extract('openFavoriteAssetInCalculator', 'updateDocumentIdentity'),
  'this.openFavoriteAssetInCalculator=openFavoriteAssetInCalculator;'
].join('\n'), sandbox);

// Equities load both automatic calculators.
sandbox.openFavoriteAssetInCalculator('acao', 'PETR4', 'Petrobras');
assert.deepStrictEqual(calls.pages[0], ['favoritos', 'push']);
assert.strictEqual(calls.scrolled, true);
assert.deepStrictEqual(calls.selected, [
  ['bazin', 'acao', 'PETR4', 'Petrobras'],
  ['graham', 'acao', 'PETR4', 'Petrobras']
]);

// FIIs load Bazin and still prefill Graham with an explicit scope warning.
calls.selected.length = 0;
sandbox.openFavoriteAssetInCalculator('fii', 'HGLG11', 'Pátria Logística');
assert.deepStrictEqual(calls.selected, [['bazin', 'fii', 'HGLG11', 'Pátria Logística']]);
assert.strictEqual(calls.inputs.grahamAutoSearch.value, 'Pátria Logística · HGLG11');
assert.match(calls.statuses.graham, /somente para Ações/);
assert.strictEqual(calculatorAutoState.graham.selected, null);

// Unsupported ETF entries still appear in both fields but do not run invalid formulas.
calls.selected.length = 0;
sandbox.openFavoriteAssetInCalculator('etf', 'BOVA11', 'iShares Ibovespa');
assert.strictEqual(calls.selected.length, 0);
assert.strictEqual(calls.inputs.bazinAutoSearch.value, 'iShares Ibovespa · BOVA11');
assert.strictEqual(calls.inputs.grahamAutoSearch.value, 'iShares Ibovespa · BOVA11');
assert.match(calls.statuses.bazin, /Ações e FIIs/);
assert.match(calls.statuses.graham, /somente para Ações/);

console.log('v7.0.29 runtime: calculator embedded in Favorites, section navigation, dual prefill and method-scope handling passed.');

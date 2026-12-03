const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf("const calculatorAllowedAssetTypes={");
const end = html.indexOf('\nfunction changeCalculatorAssetType(', start);
assert(start >= 0 && end > start, 'automatic calculator allowlist and visibility helper must exist');

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(`${html.slice(start, end)}\nthis.supports=favoriteAssetSupportsAutomaticCalculator;`, sandbox);

for (const type of ['acao', 'fii']) assert.strictEqual(sandbox.supports(type), true, `${type} should show the shortcut`);
for (const type of ['etf', 'internacional', 'bdr', 'stocks', 'reit', 'cripto', 'renda_fixa', 'tesouro_direto', 'fiagro', 'outros']) {
  assert.strictEqual(sandbox.supports(type), false, `${type} should hide the shortcut`);
}
assert.strictEqual(sandbox.supports(' AÇÃO '), false, 'unsupported aliases must not be guessed');
console.log('v7.0.28 runtime: calculator shortcut visibility follows Bazin/Graham automatic calculator scope.');

// Verify the real Favorites renderer only emits the button for eligible classes.
const host = { innerHTML: '' };
const count = { textContent: '' };
const items = [
  ['acao', 'PETR4'], ['fii', 'HGLG11'], ['etf', 'BOVA11'],
  ['internacional', 'IVVB11'], ['bdr', 'AAPL34'], ['stocks', 'AAPL'],
  ['reit', 'O'], ['cripto', 'BTC']
].map(([tipo, ticker]) => ({ tipo, ticker, nome: ticker }));
const renderSandbox = {
  FAVORITE_ASSET_ORDER: ['acao', 'fii', 'etf', 'internacional', 'bdr', 'stocks', 'reit', 'cripto'],
  FAVORITE_ASSET_TYPES: { acao:'Ações', fii:'FIIs', etf:'ETFs', internacional:'ETFs Internacionais', bdr:'BDRs', stocks:'Stocks', reit:'REITs', cripto:'Criptomoedas' },
  favoritePageState: { items, quotes: {} },
  calculatorAllowedAssetTypes: { bazin: ['acao', 'fii'], graham: ['acao'] },
  document: { getElementById(id) { return id === 'favoriteAssetGroups' ? host : id === 'favoriteAssetCount' ? count : null; } },
  escapeHTML(value) { return String(value ?? ''); },
  jsArg(value) { return JSON.stringify(value); },
  assetLogoMarkup() { return '<span class="logo"></span>'; },
  favoriteInvestidor10NameMarkup(item) { return `<strong>${item.ticker}</strong>`; },
  favoriteMetricsMarkup() { return '<div class="favorite-metrics-grid"></div>'; },
  favoritePriceMarkup() { return '<div class="favorite-asset-quote"></div>'; }
};
vm.createContext(renderSandbox);
const calculatorStart = html.indexOf('const calculatorAllowedAssetTypes={');
const calculatorEnd = html.indexOf('\nfunction changeCalculatorAssetType(', calculatorStart);
const renderStart = html.indexOf('function renderFavoriteGroups(){');
const renderEnd = html.indexOf('function applyFavoriteQuoteBatch(', renderStart);
assert(calculatorStart >= 0 && calculatorEnd > calculatorStart && renderStart >= 0 && renderEnd > renderStart);
vm.runInContext(`${html.slice(calculatorStart, calculatorEnd)}\n${html.slice(renderStart, renderEnd)}\nthis.render=renderFavoriteGroups;`, renderSandbox);
renderSandbox.render();
assert.strictEqual((host.innerHTML.match(/favorite-calculator-button/g) || []).length, 2, 'only Ações and FIIs should render calculator buttons');
assert.match(host.innerHTML, /favorite-asset-card favorite-no-calculator/, 'unsupported classes use a no-button layout');
const cards = host.innerHTML.split('<article class="favorite-asset-card').slice(1).map(value => '<article class="favorite-asset-card' + value.split('</article>')[0] + '</article>');
function cardFor(ticker) { return cards.find(card => card.includes(`>${ticker}</strong>`) || card.includes(`>${ticker}</span>`)); }
for (const ticker of ['PETR4', 'HGLG11']) {
  const card = cardFor(ticker);
  assert(card && card.includes('favorite-calculator-button'), `${ticker} should render a calculator button`);
}
for (const ticker of ['BOVA11', 'IVVB11', 'AAPL34', 'AAPL', 'O', 'BTC']) {
  const card = cardFor(ticker);
  assert(card && !card.includes('favorite-calculator-button') && card.includes('favorite-no-calculator'), `${ticker} should not render a calculator button`);
}
console.log('v7.0.28 runtime: actual Favorites render shows calculator only for Ações and FIIs.');

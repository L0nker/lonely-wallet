const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('function variationMoneyHint(item,change){');
assert(start >= 0, 'variationMoneyHint must exist');
const end = html.indexOf('\nwindow.hideVariationMoneyTooltip', start);
assert(end > start, 'category tooltip helpers must be complete');
const code = html.slice(start, end) + [
  'this.variationMoneyHint=variationMoneyHint;',
  'this.categoryVariationSummary=categoryVariationSummary;',
  'this.categoryVariationMoneyHint=categoryVariationMoneyHint;',
  'this.profitabilityMoneyHint=profitabilityMoneyHint;',
  'this.categoryProfitabilitySummary=categoryProfitabilitySummary;',
  'this.categoryProfitabilityMoneyHint=categoryProfitabilityMoneyHint;'
].join('\n');
const sandbox = {
  brl(value) { return `R$ ${Number(value).toFixed(2).replace('.', ',')}`; },
  pct(value) { return `${Number(value).toFixed(2).replace('.', ',')}%`; },
  Number
};
vm.createContext(sandbox);
vm.runInContext(code, sandbox);

const items = [
  { ticker: 'PETR4', investido: 1000, variacao_pct: 10, lucro_pct: 12 },
  { ticker: 'VALE3', investido: 500, variacao_pct: -4, lucro_pct: -2 },
  { ticker: 'BBDC4', investido: 250, variacao_pct: 2, lucro_pct: 4 },
  { ticker: 'HGLG11', investido: 200, variacao_pct: null, lucro_pct: null }
];
const variation = sandbox.categoryVariationSummary(items);
assert.strictEqual(variation.amount, 85);
assert.strictEqual(variation.invested, 1750);
assert.match(sandbox.categoryVariationMoneyHint(items, variation), /Quanto uma variação de 4,86% representa\?/);
assert.match(sandbox.categoryVariationMoneyHint(items, variation), /R\$ 85,00/);
assert.strictEqual(sandbox.categoryVariationMoneyHint(items, variation), 'Quanto uma variação de 4,86% representa?\nR$ 85,00');
assert.match(sandbox.variationMoneyHint(items[0], items[0].variacao_pct), /R\$ 100,00/);

const profitability = sandbox.categoryProfitabilitySummary(items);
assert.strictEqual(profitability.amount, 120);
assert.strictEqual(profitability.invested, 1750);
const profitabilityHint = sandbox.categoryProfitabilityMoneyHint(items, profitability, profitability.percentage);
assert.match(profitabilityHint, /Quanto uma rentabilidade de 6,86% representa\?/);
assert.match(profitabilityHint, /R\$ 120,00/);
assert.strictEqual(profitabilityHint, 'Quanto uma rentabilidade de 6,86% representa?\nR$ 120,00');
assert.match(sandbox.profitabilityMoneyHint(items[0], items[0].lucro_pct), /R\$ 120,00/);

const noData = sandbox.categoryVariationSummary([{ investido: 0, variacao_pct: null }]);
assert.strictEqual(noData.percentage, null);
assert.match(sandbox.categoryVariationMoneyHint([], noData), /Dados insuficientes/);
console.log('v7.0.29 runtime: class variation and profitability tooltips show only the percentage question and monetary amount.');

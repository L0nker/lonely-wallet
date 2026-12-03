const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('function categoryVariationMoneyHint(items){');
assert(start >= 0, 'categoryVariationMoneyHint must exist');
const end = html.indexOf('\n}', start) + 2;
assert(end > start, 'categoryVariationMoneyHint must be complete');
const code = html.slice(start, end) + '\nthis.categoryVariationMoneyHint=categoryVariationMoneyHint;';
const sandbox = {
  brl(value) { return `R$ ${Number(value).toFixed(2).replace('.', ',')}`; }
};
vm.createContext(sandbox);
vm.runInContext(code, sandbox);

const items = [
  { ticker: 'PETR4', investido: 1000, variacao_pct: 10 },
  { ticker: 'VALE3', investido: 500, variacao_pct: -4 },
  { ticker: 'BBDC4', investido: 250, variacao_pct: 2 },
  { ticker: 'HGLG11', investido: 200, variacao_pct: null }
];
const hint = sandbox.categoryVariationMoneyHint(items);
assert.match(hint, /R\$ 85,00/);
assert.match(hint, /3 de 4/);
assert.match(hint, /Variação em reais das posições avaliadas/);

const noData = sandbox.categoryVariationMoneyHint([{ investido: 0, variacao_pct: null }]);
assert.match(noData, /R\$ 0,00/);
assert.match(noData, /0 de 1/);

console.log('v7.0.29 runtime: summary class variation tooltip returns the evaluated cash variation and coverage count.');

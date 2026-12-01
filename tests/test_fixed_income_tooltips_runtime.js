const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
function extractFunction(name, nextMarker) {
  const start = html.indexOf(`function ${name}(`);
  assert.notStrictEqual(start, -1, `${name} must exist`);
  const end = html.indexOf(nextMarker, start);
  assert.notStrictEqual(end, -1, `end marker for ${name} must exist`);
  return html.slice(start, end).trim();
}

const currency = value => `R$ ${Number(value).toFixed(2).replace('.', ',')}`;
const percentage = value => `${Number(value).toFixed(2).replace('.', ',')}%`;
const sandbox = { brl: currency, pct: percentage, Number };
const snippets = [
  extractFunction('variationMoneyHint', '\nfunction profitabilityMoneyHint'),
  extractFunction('profitabilityMoneyHint', '\nwindow.hideVariationMoneyTooltip')
].join('\n');
vm.runInNewContext(`${snippets}\nthis.variationMoneyHint=variationMoneyHint;this.profitabilityMoneyHint=profitabilityMoneyHint;`, sandbox);

const fixedIncome = {
  tipo: 'renda_fixa',
  investido: 20000,
  variacao_valor: 1920.26,
  saldo_com_descontos: 21541.81
};
assert.strictEqual(
  sandbox.variationMoneyHint(fixedIncome, 9.64),
  'Quanto uma variação de 9,64% representa?\nR$ 1928,00'
);
assert.strictEqual(
  sandbox.profitabilityMoneyHint(fixedIncome, 7.71),
  'Quanto uma rentabilidade de 7,71% representa?\nR$ 1542,00'
);
console.log('2 fixed-income tooltip runtime tests passed');

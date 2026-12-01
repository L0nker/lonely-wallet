const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('function getFixedIncomeDiscountSummary(');
const end = html.indexOf('\n}\n', html.indexOf('function calculatePatrimonyWithDiscountedFixedIncome(', start));
assert.ok(start >= 0 && end > start, 'fixed-income discount helpers must exist');
const source = html.slice(start, end + 2);
const context = { Number, String, Array };
vm.runInNewContext(`${source}\nthis.calculatePatrimonyWithDiscountedFixedIncome = calculatePatrimonyWithDiscountedFixedIncome;`, context);
const calculate = context.calculatePatrimonyWithDiscountedFixedIncome;

const positions = [
  { tipo: 'renda_fixa', valor_atual: 21927.27, saldo_com_descontos: 21541.81 },
  { tipo: 'renda_fixa', valor_atual: 8576.24, saldo_com_descontos: 8576.24 },
  { tipo: 'acao', valor_atual: 8261.93, saldo_com_descontos: null },
  { tipo: 'fii', valor_atual: 8349.88, saldo_com_descontos: null }
];

// The discounted portfolio replaces only fixed-income gross balances with net balances.
assert.equal(calculate(positions, 47115.32), 46729.86);

// Portfolios without fixed income retain the original total.
assert.equal(calculate([{ tipo: 'acao', valor_atual: 1000 }], 1234.56), 1234.56);

// No positions is a valid empty fixed-income total.
assert.equal(calculate([], 5000), 5000);

// Unknown net balance must not produce a partial discounted patrimony.
assert.equal(calculate([
  { tipo: 'renda_fixa', valor_atual: 1000, saldo_com_descontos: 990 },
  { tipo: 'renda_fixa', valor_atual: 500, saldo_com_descontos: null }
], 1500), null);

// A missing gross balance also makes the adjusted total unavailable.
assert.equal(calculate([{ tipo: 'renda_fixa', valor_atual: null, saldo_com_descontos: 990 }], 1500), null);

// Numeric strings from JSON are accepted and output is rounded to cents.
assert.equal(calculate([{ tipo: 'renda_fixa', valor_atual: '1000.10', saldo_com_descontos: '990.05' }], '1000.10'), 990.05);

console.log('6 discounted patrimony runtime checks passed');

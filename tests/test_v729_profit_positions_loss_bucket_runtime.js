'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('let profitPositionsFilter=');
const end = html.indexOf('function renderProfitPositionsModal()', start);
assert.ok(start >= 0 && end > start, 'profit position filtering source must exist');
const source = html.slice(start, end);
const context = {
  state: { itens: [
    {ticker:'PETR4', tipo:'acao', investido:100, valor_atual:110, lucro_pct:10, variacao_pct:8},
    {ticker:'VALE3', tipo:'acao', investido:100, valor_atual:90, lucro_pct:-10, variacao_pct:-8},
    {ticker:'ITSA4', tipo:'acao', investido:100, valor_atual:100, lucro_pct:0, variacao_pct:0},
  ]},
  isVariableAssetForInsights: item => item.tipo !== 'renda_fixa',
  profitPositionReturnPct: item => item && item.lucro_pct !== null && item.lucro_pct !== undefined ? Number(item.lucro_pct) : null,
  Number, Boolean, String, Math,
};
vm.runInNewContext(`${source}\nthis.getRows=getProfitPositionRows;this.setFilter=(v)=>{profitPositionsFilter=v};`, context);
context.setFilter('lucro');
assert.deepEqual(Array.from(context.getRows(), x=>x.ticker), ['PETR4']);
context.setFilter('prejuizo');
assert.deepEqual(Array.from(context.getRows(), x=>x.ticker), ['VALE3','ITSA4']);
context.setFilter('neutro');
assert.deepEqual(Array.from(context.getRows(), x=>x.ticker), ['VALE3','ITSA4'], 'legacy neutral values do not produce a separate filter');
assert.doesNotMatch(html, /id="profitNeutralTab"/);
assert.match(html, /const losers=negativeRows\+unchanged;/);
assert.match(html, /const negativePct=countableRows\.length\?\(negativeRows\/countableRows\.length\)\*100:0;/);
console.log('Profit positions loss bucket runtime checks passed.');

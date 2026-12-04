'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('function profitPositionReturnPct(item){');
const end = html.indexOf('function isVariableQuotedPosition(item){', start);
assert.ok(start >= 0 && end > start, 'profit position helpers must be present');
const context = {
  Number,
  positionReturnPercentage: item => Number(item?.pluggy_retorno_pct ?? 999),
};
require('node:vm').runInNewContext(`${html.slice(start, end)}\nthis.profitPositionReturnPct=profitPositionReturnPct;this.profitPositionVariationPct=profitPositionVariationPct;this.profitPositionTone=profitPositionTone;`, context);
const klbn4 = { ticker: 'KLBN4', variacao_pct: -8.68, lucro_pct: -8.68, pluggy_retorno_pct: -9.18 };
assert.equal(context.profitPositionVariationPct(klbn4), -8.68, 'variation must match Meus ativos');
assert.equal(context.profitPositionReturnPct(klbn4), -8.68, 'profitability must match Meus ativos, not the alternate Pluggy total-return field');
assert.equal(context.profitPositionTone(-8.68), 'negative');
const neutral = { variacao_pct: 0, lucro_pct: 0, pluggy_retorno_pct: 0 };
assert.equal(context.profitPositionTone(context.profitPositionVariationPct(neutral)), 'neutral');
assert.equal(context.profitPositionTone(context.profitPositionReturnPct(neutral)), 'neutral');
assert.doesNotMatch(html, /id="profitNeutralTab"/);
assert.match(html, /return value<=0\.000001;/, 'zero-return and unchanged variable positions must be included in the loss list');
assert.match(html, /value-pill neutral/, 'zero or missing variation must keep the blue neutral indicator');
assert.match(html, /openProfitPositionsModal\('prejuizo'\)/, 'loss filter includes positions without variation');
assert.match(html, /class="value-pill \$\{variationTone\}/);
assert.match(html, /class="value-pill \$\{profitabilityTone\}/);
console.log('profit positions runtime: exact Meus ativos source values and modal zero-state validated');

'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const match = html.match(/function buildRecentPurchasedAssets\(operations\)\s*\{[\s\S]*?\n\}/);
assert.ok(match, 'buildRecentPurchasedAssets must exist');
const context = { Array, Map, Number, String };
vm.runInNewContext(`${match[0]}\nthis.buildRecentPurchasedAssets=buildRecentPurchasedAssets;`, context);

const rows = context.buildRecentPurchasedAssets([
  { id: 1, ticker: 'CPTS11', tipo: 'fii', lado: 'compra', quantidade: 100, preco: 7.00, data: '2026-11-20', status: 'executada' },
  { id: 2, ticker: 'CPTS11', tipo: 'fii', lado: 'compra', quantidade: 40, preco: 7.20, custos: 0.20, data_execucao: '2026-11-29T10:15:00-03:00', status: 'executada' },
  { id: 3, ticker: 'CPTS11', tipo: 'fii', lado: 'compra', quantidade: 71, preco: 7.25, custos: 0.30, data: '2026-11-29', status: 'executada' },
  { id: 4, ticker: 'CPTS11', tipo: 'fii', lado: 'venda', quantidade: 20, preco: 7.30, data: '2026-11-30', status: 'executada' },
  { id: 5, ticker: 'CPTS11', tipo: 'fii', lado: 'compra', quantidade: 90, preco: 7.40, data: '2026-12-01', status: 'agendada' },
  { id: 6, ticker: 'KLBN4', tipo: 'acao', lado: 'compra', quantidade: 144, preco: 3.20, custos: 0.40, data: '2026-11-29', status: 'executada' },
  { id: 7, ticker: 'VALE3', tipo: 'acao', lado: 'venda', quantidade: 10, preco: 60, data: '2026-12-02', status: 'executada' },
]);

assert.equal(rows.length, 2, 'only assets with executed purchase operations should appear');
assert.deepEqual(JSON.parse(JSON.stringify(rows[0])), {
  ticker: 'CPTS11', tipo: 'fii', date: '2026-11-29', purchasedQuantity: 111, purchasedValue: 803.25
}, 'same-day purchase quantities and transaction totals (including costs) are summed for the latest purchase date, not the holding total');
assert.deepEqual(JSON.parse(JSON.stringify(rows[1])), {
  ticker: 'KLBN4', tipo: 'acao', date: '2026-11-29', purchasedQuantity: 144, purchasedValue: 461.2
});

const tooltipStart = html.indexOf('function recentPurchasedAssetQuantityLabel(asset){');
const tooltipEnd = html.indexOf('\nfunction syncAssetTypeOptions', tooltipStart);
assert.ok(tooltipStart >= 0 && tooltipEnd > tooltipStart, 'recent purchase tooltip formatter must exist');
const tooltipContext = {
  Number,
  String,
  brl: value => `R$ ${Number(value).toFixed(2).replace('.', ',')}`,
};
vm.runInNewContext(`${html.slice(tooltipStart, tooltipEnd)}\nthis.recentPurchasedAssetTooltipText=recentPurchasedAssetTooltipText;`, tooltipContext);
assert.equal(
  tooltipContext.recentPurchasedAssetTooltipText(rows[0]),
  'Qtd. comprada: 111\nValor do lançamento: R$ 803,25',
  'the launch-date tooltip must carry the exact quantity and purchase value for the latest purchase day'
);
assert.match(html, /<time class="insight-recent-date-tooltip" tabindex="0"[^>]*data-app-tooltip="\$\{recentTooltipLabel\(asset\)\}"/);
assert.match(html, /\.insight-recent-date-tooltip[\s\S]*?cursor:default!important;/);

console.log('recent purchased assets runtime: same-day quantity/value tooltip formatting and date trigger validated');

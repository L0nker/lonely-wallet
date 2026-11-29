'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
function extract(start, end) { const a=html.indexOf(start); assert.notEqual(a,-1,start); const b=html.indexOf(end,a); assert.notEqual(b,-1,end); return html.slice(a,b); }
const num = extract('function stockNum(value){', 'function stockFmtMoney');
const pct = extract('function stockFmtPercentPoints', 'function stockFmtDate');
const context = {Math, Number, String, Date, encodeURIComponent};
vm.runInNewContext(`${num};${pct};this.stockNum=stockNum;this.stockFmtPercentPoints=stockFmtPercentPoints;`, context);
const cases = [[42.15,42.15],['42,15',42.15],['R$ 1.234,56',1234.56],['1,234.56',1234.56],[{raw:98.7,fmt:'R$ 98,70'},98.7],[{fmt:'R$ 98,70'},98.7],['—',null],['',null],[null,null]];
for (const [input, expected] of cases) { const actual=context.stockNum(input); if(expected===null)assert.equal(actual,null);else assert.equal(actual,expected); }
assert.equal(context.stockFmtPercentPoints(-1.25), '-1,25%');

const ranges = extract('function stockRangeStartDate', 'function stockRenderChart');
vm.runInNewContext(`${ranges};this.stockRangeStartDate=stockRangeStartDate;this.stockHistoryForRange=stockHistoryForRange;`, context);
const history=[];
const end=new Date('2026-11-27T12:00:00Z');
for(let i=2200;i>=0;i--){const d=new Date(end);d.setUTCDate(d.getUTCDate()-i);history.push({date:d.toISOString().slice(0,10),close:100+i/10});}
const oneMonth=context.stockHistoryForRange(history,'1mo');
const threeMonths=context.stockHistoryForRange(history,'3mo');
const sixMonths=context.stockHistoryForRange(history,'6mo');
const oneYear=context.stockHistoryForRange(history,'1y');
const fiveYears=context.stockHistoryForRange(history,'5y');
const maximum=context.stockHistoryForRange(history,'max');
assert.ok(oneMonth.length < threeMonths.length);
assert.ok(threeMonths.length < sixMonths.length);
assert.ok(sixMonths.length < oneYear.length);
assert.ok(oneYear.length < fiveYears.length);
assert.ok(fiveYears.length < maximum.length);
assert.equal(maximum.length, history.length);

const urls=extract('function investidor10AssetUrl', 'function openAssetResearch');
vm.runInNewContext(`${urls};this.investidor10AssetUrl=investidor10AssetUrl;`, context);
assert.equal(context.investidor10AssetUrl('PETR4','acao'),'https://investidor10.com.br/acoes/petr4/');
assert.equal(context.investidor10AssetUrl('HGLG11','fii'),'https://investidor10.com.br/fiis/hglg11/');
assert.equal(context.investidor10AssetUrl('AAPL','stocks'),'https://investidor10.com.br/stocks/aapl/');
assert.equal(context.investidor10AssetUrl('PLD','reit'),'https://investidor10.com.br/reits/pld/');
assert.equal(context.investidor10AssetUrl('BOVA11','etf'),'https://investidor10.com.br/etfs/bova11/');
assert.equal(context.investidor10AssetUrl('AAPL34','bdr'),'https://investidor10.com.br/bdrs/aapl34/');
assert.equal(context.investidor10AssetUrl('BTC','cripto'),'https://investidor10.com.br/criptomoedas/bitcoin/');

assert.match(html, /loadStockPerformance\(assetType,symbol,data\.quote\|\|\{\},data\.updated_at\|\|''\)/);
assert.match(html, /params\.set\('current_price',String\(currentPrice\)\)/);
assert.match(html, /params\.set\('quote_date',String\(quoteDate\)\)/);
assert.match(html, /data\.updated_at\|\|''/);
assert.match(html, /field==='real'\?\(item\.real_reason\|\|item\.reason\)/);
console.log('Consulta de ativos: parsing, rentabilidade, períodos do gráfico e links Investidor10 aprovados.');


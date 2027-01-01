
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = source.indexOf('function buildPortfolioAnalysisModel(');
assert.notEqual(start, -1, 'analysis model must exist');
const end = source.indexOf('\nfunction analysisStatusLabel(', start);
assert.notEqual(end, -1, 'analysis model must have a stable end marker');
const modelSource = source.slice(start, end);

function categoryKeyFromName(name) {
  const key = String(name || '').toLowerCase().replace(/-/g, '_');
  const allowed = ['acao','fii','renda_fixa','tesouro','stocks','reit','etf','bdr','internacional','cripto','fundo','outros'];
  return allowed.includes(key) ? key : 'outros';
}
function positionReturnPercentage(item) {
  if (item.rentabilidade_parcial === true) return null;
  if (item.pluggy_retorno_pct !== null && item.pluggy_retorno_pct !== undefined) return Number(item.pluggy_retorno_pct);
  if (item.cotacao_referencia_disponivel || item.cotacao_disponivel || item.pluggy_snapshot) {
    const value = Number(item.lucro_pct);
    return Number.isFinite(value) ? value : null;
  }
  return null;
}
function build(payload) {
  const sandbox = { payload, categoryKeyFromName, positionReturnPercentage, Number, Math, String, Array, Map, Boolean };
  vm.runInNewContext(modelSource + '\nthis.result = buildPortfolioAnalysisModel(payload, new Date("2027-01-01T12:00:00-03:00"));', sandbox);
  return sandbox.result;
}
const sample = {
  itens: [
    {ticker:'AAA3',tipo:'acao',valor_atual:300,investido:250,preco_atual:15,preco_teto_bazin:18,cotacao_disponivel:true,cotacao_referencia_disponivel:true,lucro_pct:10,avaliacao:{score:8,details:['ROE 8.4%']}},
    {ticker:'BBB11',tipo:'fii',valor_atual:200,investido:150,preco_atual:20,preco_teto_bazin:19,cotacao_disponivel:true,cotacao_referencia_disponivel:true,lucro_pct:-3,avaliacao:{score:7,details:[]}},
    {ticker:'CDB-A',tipo:'renda_fixa',valor_atual:300,investido:280,calculo_indexador:true,rentabilidade_parcial:false},
    {ticker:'NTNB',tipo:'tesouro',valor_atual:200,investido:190,calculo_indexador:true,rentabilidade_parcial:false}
  ],
  proventos_dashboard:{total_12m:60},
  rentabilidade_historica:{rentabilidade_12m:12}
};
const model = build(sample);
assert.equal(model.classCount,4);
assert.equal(model.totalValue,1000);
assert.equal(model.cashYield,6);
assert.equal(model.fixedShare,50);
assert.equal(model.riskProfile,'Equilibrado');
assert.equal(model.opportunities.length,1);
assert.equal(model.opportunities[0].item.ticker,'AAA3');
assert.equal(model.opportunities[0].upside,20);
assert.equal(build({itens:[{ticker:'ROUND',tipo:'acao',valor_atual:100,preco_atual:3,preco_teto_bazin:4}]}).opportunities[0].upside,33.33);
assert.equal(model.qualityAverage,7.6);
assert.equal(model.qualityScore,76);
assert.equal(model.roeAlerts[0].roe,8.4);
assert.equal(model.fundamentalCoverage,50);
assert.equal(model.roeAlerts.length,1);
assert.equal(model.roeAlerts[0].ticker,'AAA3');
assert.equal(model.best[0].item.ticker,'AAA3');
assert.equal(model.worst[0].item.ticker,'BBB11');
assert.equal(model.historyReturn,12);
assert.ok(model.groups.some(group=>group.title==='Diversificação'));
assert.ok(model.groups.some(group=>group.title==='Qualidade dos ativos'));
assert.ok(model.groups.some(group=>group.title==='Performance de dividendos'));
assert.ok(model.groups.some(group=>group.title==='Rentabilidade'));

const partial = build({
  itens:[{ticker:'XYZ',tipo:'acao',valor_atual:100,investido:100,rentabilidade_parcial:true,avaliacao:{score:null,details:[]}}],
  proventos_dashboard:{total_12m:0}
});
assert.equal(partial.weightedPositionReturn,null);
assert.equal(partial.historyReturn,null);
assert.equal(partial.opportunities.length,0);
assert.ok(partial.groups.some(group=>group.items.some(item=>item.title==='Superar o CDI em 12 meses' && item.status==='pending')));

const empty = build({itens:[]});
assert.equal(empty.healthScore,null);
assert.equal(empty.classCount,0);

const moneyStart = source.indexOf('function analysisMoney(');
const moneyEnd = source.indexOf('\nfunction renderPortfolioAnalysis(', moneyStart);
assert.notEqual(moneyStart, -1, 'analysis currency formatter must exist');
assert.notEqual(moneyEnd, -1, 'analysis currency formatter must precede renderer');
const moneySource = source.slice(moneyStart, moneyEnd);
const moneySandbox = {Intl, Number, String, brl: value => 'R$ ' + Number(value).toFixed(2)};
vm.runInNewContext(moneySource + '\nthis.format = analysisMoney;', moneySandbox);
assert.equal(moneySandbox.format(123.45, {currency:'USD'}), new Intl.NumberFormat('pt-BR',{style:'currency',currency:'USD'}).format(123.45));
assert.equal(moneySandbox.format(123.45, {currency:'BRL'}), new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(123.45));
assert.equal(moneySandbox.format(123.45, {}), new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(123.45));

console.log('Portfolio analysis runtime checks passed.');

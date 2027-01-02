const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(path.join(__dirname,'..','app','templates','index.html'),'utf8');
const code=html.slice(html.indexOf('const ANALYSIS_FIXED_TYPES'),html.indexOf('function returnMonthlyRows(performance){'));
const context={console,labels:{acao:'Ações',fii:'FIIs',renda_fixa:'Renda Fixa'},
 pct:v=>`${Number(v).toFixed(2)}%`,brl:v=>`R$ ${Number(v).toFixed(2)}`,
 positionCategoryKey:item=>item.tipo,positionReturnPercentage:item=>item.lucro_pct??null};
vm.createContext(context);vm.runInContext(code,context);
const {buildPortfolioAnalysis,analysisReturnWindow}=context;
const today=new Date(2027,0,2);
const months=Array.from({length:12},(_,i)=>`2026-${String(i+1).padStart(2,'0')}`);
const cumulative=step=>months.map((mes,i)=>({mes,valor:(Math.pow(1+step,i+1)-1)*100}));
const performance={series_total:[...cumulative(0.02),{mes:'2027-01',valor:999}]};

// o mês em andamento fica de fora e a comparação usa a mesma janela
const window12=analysisReturnWindow(performance,{CDI:cumulative(0.01)},'CDI',today,12);
assert.strictEqual(window12.fim,'2026-12');
assert.ok(Math.abs(window12.carteira-(Math.pow(1.02,12)-1)*100)<1e-6);
assert.ok(Math.abs(window12.indice-(Math.pow(1.01,12)-1)*100)<1e-6);
assert.strictEqual(analysisReturnWindow({series_total:cumulative(0.02).slice(6)},{},null,today,12),null);
// índice de preço sem o fechamento anterior não permite medir os 12 meses
assert.strictEqual(analysisReturnWindow(performance,{IBOV:cumulative(0.01)},'IBOV',today,12),null);

const stock=(ticker,value,extra={})=>({ticker,tipo:'acao',valor_atual:value,lucro_pct:5,preco_atual:20,pl:5,pvp:1,
 avaliacao:{score:8,details:['ROE 15.0%','Margem 12.0%','Margem operacional -3.0%','Dívida/PL 40.0','Payout 50.0%']},...extra});
const data={itens:[stock('AAAA3',100),stock('BBBB3',100,{lucro_pct:-35,pl:50,pvp:4,avaliacao:{score:4,details:['ROE 5.0%']}}),
 {ticker:'CDB',tipo:'renda_fixa',valor_atual:800}],rentabilidade_historica:performance,variacao_ativos_12m:{AAAA3:10,BBBB3:-20},
 proventos_dashboard:{recebidos:[{ticker:'AAAA3',data_pagamento:'2026-06-10',valor_total:12},{ticker:'AAAA3',data_pagamento:'2027-03-01',valor_total:500}]}};
const model=buildPortfolioAnalysis(data,{CDI:cumulative(0.01)},today);
assert.strictEqual(model.profile,'Conservador');
const item=title=>model.groups.flatMap(g=>g.items).find(i=>i.title.includes(title));
assert.strictEqual(item('superar o CDI no período').status,'ok');
assert.strictEqual(item('inflação').status,'na');
assert.strictEqual(item('ROE de 10%').status,'pending');
assert.strictEqual(item('margem líquida').status,'ok');
// provento com data futura não conta
assert.ok(item('Dividend Yield').diagnosis.startsWith('6.00%'));
assert.strictEqual(item('Dividend Yield').status,'ok');
assert.strictEqual(item('6 anteriores').status,'pending');
assert.strictEqual(item('12 meses anteriores').status,'na');
assert.deepStrictEqual(model.opportunities.map(o=>o.ticker),['AAAA3']);
assert.ok(Math.abs(model.opportunities[0].fair-20*Math.sqrt(4.5))<1e-9);
assert.ok(model.attention.some(a=>a.text.includes('BBBB3')&&a.text.includes('ROE')));
const ranking=model.ranking('12m');
assert.deepStrictEqual([ranking.best[0].ticker,ranking.worst[0].ticker],['AAAA3','BBBB3']);
for(const group of model.groups){assert.strictEqual(group.done+group.pending+group.missing,group.items.length);}

const empty=buildPortfolioAnalysis({itens:[]},{},today);
assert.strictEqual(empty.score,null);
console.log('OK');

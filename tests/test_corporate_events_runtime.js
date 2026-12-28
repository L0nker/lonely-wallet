const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync('app/templates/index.html','utf8');
const start=html.indexOf('function operationGroupTotals(rows){');
const end=html.indexOf('function renderOperationsByType(allOps){',start);
assert.ok(start>=0&&end>start,'totals helper must exist');
const context={Number,String,Array,JSON,Math};
vm.createContext(context);
vm.runInContext(html.slice(start,end),context);
const totals=context.operationGroupTotals([
 {lado:'compra',quantidade:10,preco:10,custos:0,detalhes:'{"origem":"Manual"}'},
 {lado:'venda',quantidade:2,preco:12,custos:0,detalhes:'{"origem":"Manual"}'},
 {lado:'compra',quantidade:97,preco:80,custos:0,detalhes:'{"origem":"EventoCorporativo","event_key":"rbrr"}'},
 {lado:'venda',quantidade:100,preco:100,custos:0,detalhes:'{"origem":"EventoCorporativo","event_key":"rbrr"}'},
]);
assert.equal(totals.buys,100);
assert.equal(totals.sells,24);
assert.equal(totals.net,76);
for(const token of ['id="corporateEventNotice"','id="corporateEventsSettings"','id="corporateEventModalBack"',
 'Revisar conversão','Aplicar conversão','Desfazer','Fração (não vira lançamento)',
 'O Lonely Wallet não oferece orientação tributária.'])assert.ok(html.includes(token),'UI token missing: '+token);
console.log('Corporate events UI/runtime checks passed.');

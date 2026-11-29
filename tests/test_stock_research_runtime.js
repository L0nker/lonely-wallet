'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
function extract(start, end) { const a=html.indexOf(start); assert.notEqual(a,-1,start); const b=html.indexOf(end,a); assert.notEqual(b,-1,end); return html.slice(a,b); }
const num = extract('function stockNum(value){', 'function stockFmtMoney');
const pct = extract('function stockFmtPercentPoints', 'function stockFmtDate');
const context = {Math, Number, String};
vm.runInNewContext(`${num};${pct};this.stockNum=stockNum;this.stockFmtPercentPoints=stockFmtPercentPoints;`, context);
const cases = [[42.15,42.15],['42,15',42.15],['R$ 1.234,56',1234.56],['1,234.56',1234.56],[{raw:98.7,fmt:'R$ 98,70'},98.7],[{fmt:'R$ 98,70'},98.7],['—',null],['',null],[null,null]];
for (const [input, expected] of cases) { const actual=context.stockNum(input); if(expected===null)assert.equal(actual,null);else assert.equal(actual,expected); }
assert.equal(context.stockFmtPercentPoints(-1.25), '-1,25%');
console.log('Consulta de ativos: parsing numérico e percentuais aprovados.');

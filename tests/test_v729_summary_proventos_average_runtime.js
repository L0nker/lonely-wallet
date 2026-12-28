const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('function receivedProventosMonthlyAverage(dashboard){');
assert(start >= 0, 'monthly average helper exists');
const end = html.indexOf('\nfunction renderProventosDashboard(){', start);
assert(end > start, 'monthly average helper is complete');
const code = html.slice(start, end) + '\nthis.receivedProventosMonthlyAverage=receivedProventosMonthlyAverage;';
const sandbox = { Number, Math };
vm.createContext(sandbox);
vm.runInContext(code, sandbox);

let result = sandbox.receivedProventosMonthlyAverage({
  total_12m: 90,
  mensal: [
    { mes: '2026-01', recebido: 30 },
    { mes: '2026-02', recebido: 0 },
    { mes: '2026-03', recebido: 60 },
    { mes: '2026-04', recebido: 0 },
  ]
});
assert.deepStrictEqual(JSON.parse(JSON.stringify(result)), {value:45, months:2, total:90});

result = sandbox.receivedProventosMonthlyAverage({
  total_12m: 0,
  mensal: [{mes:'2026-01',recebido:0},{mes:'2026-02',recebido:0}]
});
assert.deepStrictEqual(JSON.parse(JSON.stringify(result)), {value:0, months:0, total:0});

result = sandbox.receivedProventosMonthlyAverage({
  total_12m: 120,
  media_mensal_meses: 3,
  mensal: []
});
assert.deepStrictEqual(JSON.parse(JSON.stringify(result)), {value:40, months:3, total:120});
console.log('v7.0.29 monthly average runtime tests passed');

// O painel chama resize() ao abrir "Ver todos" em Proventos; o gráfico reserva precisa ter a função.
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const window = {};
vm.runInNewContext(fs.readFileSync('app/static/vendor/chart-fallback.js', 'utf8'), { window, document: {}, console });
const chart = new window.Chart(null, { type: 'doughnut', data: { labels: [], datasets: [] } });
assert.strictEqual(typeof chart.resize, 'function');
chart.resize();
console.log('ok');

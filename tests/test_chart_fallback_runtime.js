const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const operations = [];
const context2d = {
  setTransform: (...args) => operations.push(['setTransform', ...args]),
  clearRect: (...args) => operations.push(['clearRect', ...args]),
  fillText: (...args) => operations.push(['fillText', ...args]),
  beginPath: () => operations.push(['beginPath']),
  moveTo: (...args) => operations.push(['moveTo', ...args]),
  lineTo: (...args) => operations.push(['lineTo', ...args]),
  stroke: () => operations.push(['stroke']),
  fill: () => operations.push(['fill']),
  arc: (...args) => operations.push(['arc', ...args]),
  closePath: () => operations.push(['closePath']),
  rect: (...args) => operations.push(['rect', ...args]),
  fillRect: (...args) => operations.push(['fillRect', ...args]),
  measureText: text => ({ width: String(text).length * 6 }),
};
function flushAnimations() {
  let steps = 0;
  while (animationQueue.length && steps < 20) {
    const callback = animationQueue.shift();
    callback(steps * 100);
    steps += 1;
  }
  return steps;
}
function canvas(id, left = 0, top = 0) {
  const handlers = {};
  return {
    id, width: 0, height: 0, clientWidth: 420, clientHeight: 240,
    parentElement: {},
    addEventListener: (name, fn) => { handlers[name] = fn; },
    removeEventListener: name => { delete handlers[name]; },
    getBoundingClientRect: () => ({ width: 420, height: 240, left, top }),
    getContext: () => context2d,
    _handlers: handlers,
  };
}

const tooltipElements = [];
const body = {
  appendChild(element) { element.parentNode = this; tooltipElements.push(element); },
  removeChild(element) {
    const index = tooltipElements.indexOf(element);
    if (index >= 0) tooltipElements.splice(index, 1);
    element.parentNode = null;
  },
};
const document = {
  body,
  documentElement: { clientWidth: 500, clientHeight: 360 },
  createElement(tag) {
    return {
      tagName: tag.toUpperCase(), style: {}, attributes: {}, textContent: '', parentNode: null,
      children: [], hidden: false, className: '',
      setAttribute(name, value) { this.attributes[name] = value; },
      appendChild(child) { this.children.push(child); child.parentNode = this; },
      replaceChildren() { this.children = []; this.textContent = ''; },
      getBoundingClientRect() { return { width: 220, height: 76, left: Number.parseFloat(this.style.left) || 0, top: Number.parseFloat(this.style.top) || 0 }; },
    };
  },
};
const animationQueue = [];
let animationId = 0;
const window = {
  devicePixelRatio: 1, innerWidth: 500, innerHeight: 360,
  addEventListener() {},
  requestAnimationFrame(callback) { animationQueue.push(callback); return ++animationId; },
  cancelAnimationFrame() {},
};
const sandbox = {
  window,
  document,
  getComputedStyle: () => ({ backgroundColor: 'rgb(32, 35, 44)' }),
  console,
  Math,
  Number,
  String,
  Array,
  Object,
};
vm.createContext(sandbox);
const fallbackSource = fs.readFileSync('app/static/vendor/chart-fallback.js', 'utf8');
vm.runInContext(fallbackSource, sandbox);
assert.strictEqual(typeof window.Chart, 'function');

// Reproduce the browser's separate fallback script after the primary script 404s.
const html = fs.readFileSync('app/templates/index.html', 'utf8');
const primaryScriptIndex = html.indexOf("filename='vendor/chart.umd.min.js'");
const fallbackScriptIndex = html.indexOf("filename='vendor/chart-fallback.js'");
assert.ok(primaryScriptIndex >= 0 && fallbackScriptIndex > primaryScriptIndex,
  'fallback must be a separate script after the optional Chart.js script');
const scriptTags = html.slice(primaryScriptIndex - 80, fallbackScriptIndex + 100);
assert.ok(!/onerror\s*=/.test(scriptTags), 'fallback must not rely on reassigning the failed script src');

const barCanvas = canvas('stacked-bar');
const bar = new window.Chart(barCanvas, {
  type: 'bar',
  data: { labels: ['Nov', 'Dez'], datasets: [
    { label: 'Recebido', data: [20, 30], backgroundColor: '#477bd0' },
    { label: 'A receber', data: [40, 50], backgroundColor: '#b9c9e8' },
  ] },
  options: { scales: { x: { stacked: true }, y: { stacked: true } } },
});
flushAnimations();
assert.ok(bar._hits.length === 4, 'stacked bar fallback should render every dataset item');
assert.ok(operations.some(item => item[0] === 'rect' || item[0] === 'fillRect'), 'bar geometry should be drawn');

const line = new window.Chart(canvas('line'), {
  type: 'line',
  data: { labels: ['Jan', 'Fev'], datasets: [{ label: 'Rentabilidade', data: [-2, 4], borderColor: '#78b7f5' }] },
  options: { animation: { duration: 300 } },
});
const animationSteps = flushAnimations();
assert.ok(line._hits.length === 2, 'line fallback should create hit targets');
assert.ok(animationSteps >= 3, 'fallback should animate chart appearance when requestAnimationFrame is available');

const tooltipCanvas = canvas('tooltip-chart');
const tooltipChart = new window.Chart(tooltipCanvas, {
  type: 'bar',
  data: { labels: ['PETR4'], datasets: [{ label: 'Valor', data: [10], backgroundColor: '#477bd0' }] },
  options: {
    animation: false,
    plugins: { tooltip: { callbacks: { label: context => `Valor formatado: ${context.raw}` } } },
  },
});
flushAnimations();
const firstHit = tooltipChart._hits[0];
tooltipCanvas._handlers.mousemove({ clientX: firstHit.x + 2, clientY: firstHit.y + 2 });
assert.ok(tooltipElements.length === 1, 'hover should create a visible tooltip');
assert.ok(tooltipElements[0].textContent.includes('Valor formatado: 10'), 'tooltip should honor Chart.js label callbacks');
tooltipCanvas._handlers.mouseleave();
assert.strictEqual(tooltipElements.length, 0, 'tooltip should hide when pointer leaves the canvas');

const combinedTooltipCanvas = canvas('combined-tooltip-chart');
const combinedTooltipChart = new window.Chart(combinedTooltipCanvas, {
  type: 'bar',
  data: { labels: ['10/2026', '11/2026', '12/2026'], datasets: [
    { label: 'Proventos recebidos', data: [58.90, 106.55, 0], backgroundColor: '#477bd0' },
    { label: 'Proventos a receber', data: [46.60, 0, 118.86], backgroundColor: '#b9c9e8' },
  ] },
  options: {
    animation: false, interaction: { mode: 'index', intersect: false },
    plugins: { tooltip: { mode: 'index', sort: (a,b) => b.datasetIndex-a.datasetIndex,
      callbacks: { title: items => items[0].label,
        label: context => Number(context.raw||0)>0 ? `${context.dataset.label}: R$ ${context.raw.toFixed(2)}` : null,
        footer: items => { const received=Number(items.find(item=>item.datasetIndex===0)?.raw||0), upcoming=Number(items.find(item=>item.datasetIndex===1)?.raw||0); return received>0&&upcoming>0 ? `Total: R$ ${(received+upcoming).toFixed(2)}` : ''; } } }
    },
  },
});
flushAnimations();
function hoverMonthlyTooltip(index, datasetIndex) {
  const segment = combinedTooltipChart._hits.find(hit => hit.index === index && hit.datasetIndex === datasetIndex);
  assert.ok(segment, `month index ${index} should have a hit target for dataset ${datasetIndex}`);
  combinedTooltipCanvas._handlers.mousemove({
    clientX: segment.x + Math.max(2, segment.width / 2),
    clientY: segment.y + Math.max(2, segment.height / 2),
  });
  return tooltipElements[0].textContent;
}
const mixedTooltip = hoverMonthlyTooltip(0, 0);
assert.ok(mixedTooltip.includes('10/2026'), 'index-mode tooltip should show the month title');
assert.ok(mixedTooltip.includes('Proventos a receber: R$ 46.60'), 'months with both categories should show upcoming income');
assert.ok(mixedTooltip.includes('Proventos recebidos: R$ 58.90'), 'months with both categories should show received income');
assert.ok(mixedTooltip.includes('Total: R$ 105.50'), 'mixed tooltip should show the combined monthly total');

const receivedOnlyTooltip = hoverMonthlyTooltip(1, 0);
assert.ok(receivedOnlyTooltip.includes('Proventos recebidos: R$ 106.55'), 'received-only months should show received income');
assert.ok(!receivedOnlyTooltip.includes('Proventos a receber:'), 'received-only months should hide the zero upcoming series');
assert.ok(!receivedOnlyTooltip.includes('Total:'), 'received-only tooltip should not repeat its value as a total');

const upcomingOnlyTooltip = hoverMonthlyTooltip(2, 1);
assert.ok(upcomingOnlyTooltip.includes('Proventos a receber: R$ 118.86'), 'upcoming-only months should show upcoming income');
assert.ok(!upcomingOnlyTooltip.includes('Proventos recebidos:'), 'upcoming-only months should hide the zero received series');
assert.ok(!upcomingOnlyTooltip.includes('Total:'), 'upcoming-only tooltip should not repeat its value as a total');
assert.strictEqual(combinedTooltipChart._hoverIndex, 2, 'index-mode hover should mark the whole monthly column as active');
combinedTooltipCanvas._handlers.mouseleave();
assert.strictEqual(combinedTooltipChart._hoverIndex, undefined, 'leaving the chart should clear whole-column hover state');

const donut = new window.Chart(canvas('donut'), {
  type: 'doughnut',
  data: { labels: ['Ações', 'FIIs'], datasets: [{ data: [60, 40], backgroundColor: ['#20bd82', '#78b7f5'] }] },
  options: { cutout: '62%', animation: false },
});
assert.ok(donut._hits.length === 2, 'doughnut fallback should render slices');

// Doughnut charts use the same external body-level tooltip even when Chart.js is unavailable.
const floatingTooltipRuntime = html.match(/<script id="v7-0-29-floating-doughnut-tooltip-runtime">([\s\S]*?)<\/script>/);
assert.ok(floatingTooltipRuntime, 'index template should define the shared floating doughnut tooltip runtime');
vm.runInContext(floatingTooltipRuntime[1], sandbox);
const externalDonutCanvas = canvas('external-donut', 0, 100);
const externalDonut = new window.Chart(externalDonutCanvas, {
  type: 'doughnut',
  data: { labels: ['Ações', 'FIIs'], datasets: [{ data: [60, 40], backgroundColor: ['#20bd82', '#78b7f5'] }] },
  options: { cutout: '62%', animation: false, plugins: { tooltip: { enabled: false, external: sandbox.renderFloatingDoughnutTooltip,
    callbacks: { label: context => `Valor: R$ ${Number(context.raw).toFixed(2)}` } } } },
});
flushAnimations();
externalDonutCanvas._handlers.mousemove({ clientX: 210, clientY: 310 });
const floatingTooltip = tooltipElements.find(element => element.id === 'lwChartFloatingTooltip');
assert.ok(floatingTooltip && !floatingTooltip.hidden, 'fallback doughnut must render the shared external tooltip');
assert.ok(floatingTooltip.children.some(child => child.textContent === 'Ações'), 'external tooltip should show the slice title');
assert.ok(floatingTooltip.children.some(child => (child.children || []).some(nested => nested.textContent.includes('Valor: R$ 60.00'))), 'external tooltip should preserve value callback text');
const tooltipTop = Number.parseFloat(floatingTooltip.style.top);
assert.ok(tooltipTop >= 10 && tooltipTop + 76 <= 350, 'external tooltip should stay fully inside the viewport near the lower chart edge');
externalDonutCanvas._handlers.mouseleave();
assert.strictEqual(floatingTooltip.hidden, true, 'external doughnut tooltip should hide after leaving the chart');

// If the real Chart.js was loaded successfully, the fallback must leave it untouched.
const existingChart = function ExistingChart() {};
const successWindow = { Chart: existingChart };
vm.runInNewContext(fallbackSource, { window: successWindow, document, Math, Number, String, Array, Object });
assert.strictEqual(successWindow.Chart, existingChart, 'fallback must not replace a valid Chart.js global');

bar.destroy();
assert.strictEqual(window.Chart.instances['stacked-bar'], undefined);
console.log('Chart loader + fallback runtime: verificações aprovadas.');

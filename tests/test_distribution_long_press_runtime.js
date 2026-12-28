const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const minus = html.match(/<button type="button" aria-label="Diminuir \$\{escapeHTML\(item\.nome\)\}"[^>]*>/);
const plus = html.match(/<button type="button" aria-label="Aumentar \$\{escapeHTML\(item\.nome\)\}"[^>]*>/);
assert(minus && plus, 'distribution plus/minus controls must be rendered');
assert(/\.distribution-row button:disabled\{opacity:\.35;cursor:default\}/.test(html), 'disabled distribution buttons must not show a blocked cursor');
assert(minus[0].includes('onpointerdown="beginDistributionHold(event,\${i},-1)"'));
assert(plus[0].includes('onpointerdown="beginDistributionHold(event,\${i},1)"'));
assert(minus[0].includes('onclick="handleDistributionClick(event,\${i},-1)"'));
assert(plus[0].includes('onclick="handleDistributionClick(event,\${i},1)"'));
assert(/\.distribution-row button\{[^}]*-webkit-user-select:none!important;[^}]*user-select:none!important;[^}]*-webkit-touch-callout:none!important;[^}]*touch-action:manipulation;/s.test(html), 'mobile long-press must not select plus/minus button symbols');

const start = html.indexOf('let distributionHoldTimer=null;');
const end = html.indexOf('function adjustDistribution(index,delta){', start);
assert(start >= 0 && end > start, 'long-press distribution handlers must exist');
const source = html.slice(start, end);

let clock = 1000;
let nextId = 1;
const timeouts = new Map();
const intervals = new Map();
const listeners = new Map();
const document = {
  addEventListener(type, callback, capture) {
    const entries = listeners.get(type) || [];
    entries.push({callback, capture: !!capture});
    listeners.set(type, entries);
  },
  removeEventListener(type, callback, capture) {
    listeners.set(type, (listeners.get(type) || []).filter(entry => entry.callback !== callback || entry.capture !== !!capture));
  },
  dispatch(type, event) {
    for (const entry of [...(listeners.get(type) || [])]) entry.callback(event);
  }
};
const calls = [];
const toastMessages = [];
const sandbox = {
  document,
  Date: {now: () => clock},
  setTimeout(callback, delay) {
    const id = nextId++;
    timeouts.set(id, {callback, delay});
    return id;
  },
  clearTimeout(id) { timeouts.delete(id); },
  setInterval(callback, delay) {
    const id = nextId++;
    intervals.set(id, {callback, delay});
    return id;
  },
  clearInterval(id) { intervals.delete(id); },
  distributionItems: [{nome: 'Ações', percentual: 50}],
  distributionSum() {
    return sandbox.distributionItems.reduce((sum, item) => sum + Number(item.percentual || 0), 0);
  },
  adjustDistribution(index, amount) {
    calls.push(amount);
    sandbox.distributionItems[index].percentual = Math.max(0, Math.min(100, sandbox.distributionItems[index].percentual + amount));
  },
  toast(message) { toastMessages.push(message); }
};
vm.createContext(sandbox);
vm.runInContext(source + '\nthis.beginHold=beginDistributionHold;this.endHold=endDistributionHold;this.clickStep=handleDistributionClick;', sandbox);

function runTimeoutByDelay(delay) {
  const entry = [...timeouts.entries()].find(([, value]) => value.delay === delay);
  assert(entry, 'expected timeout of ' + delay + 'ms');
  timeouts.delete(entry[0]);
  clock += delay;
  entry[1].callback();
}

// A normal tap still changes exactly one percentage point.
sandbox.beginHold({button: 0}, 0, 1);
sandbox.endHold();
sandbox.clickStep({preventDefault(){}}, 0, 1);
assert.deepStrictEqual(calls, [1]);

// Holding plus starts after the short delay, then repeats in five-point steps.
calls.length = 0;
sandbox.beginHold({button: 0}, 0, 1);
runTimeoutByDelay(450);
assert.deepStrictEqual(calls, [5]);
const plusInterval = [...intervals.entries()][0];
assert(plusInterval, 'plus hold should start a repeat timer');
assert.strictEqual(plusInterval[1].delay, 300, 'plus hold should repeat every 300ms');
plusInterval[1].callback();
assert.deepStrictEqual(calls, [5, 5]);

// Releasing stops repetition and blocks the synthetic click from adding an extra 1%.
document.dispatch('pointerup', {});
assert.strictEqual((listeners.get('pointerup') || []).length, 0);
assert.strictEqual((listeners.get('pointercancel') || []).length, 0);
assert.strictEqual(intervals.size, 0);
let prevented = false, stopped = false;
const plusButton = {dataset: {distributionIndex: '0', distributionDelta: '1'}};
document.dispatch('click', {
  target: {closest: selector => selector === '[data-distribution-step]' ? plusButton : null},
  preventDefault() { prevented = true; },
  stopImmediatePropagation() { stopped = true; }
});
assert(prevented && stopped, 'long-press synthetic click should be suppressed');
assert.deepStrictEqual(calls, [5, 5]);

// Holding minus repeats in five-point decrements.
calls.length = 0;
sandbox.beginHold({button: 0}, 0, -1);
runTimeoutByDelay(450);
const minusInterval = [...intervals.entries()][0];
assert(minusInterval, 'minus hold should start a repeat timer');
assert.strictEqual(minusInterval[1].delay, 300, 'minus hold should repeat every 300ms');
minusInterval[1].callback();
document.dispatch('pointerup', {});
assert.deepStrictEqual(calls, [-5, -5]);
assert.strictEqual(intervals.size, 0);

// A five-point increase that would exceed 100% is blocked once, without toast spam.
calls.length = 0;
sandbox.distributionItems[0].percentual = 98;
sandbox.beginHold({button: 0}, 0, 1);
runTimeoutByDelay(450);
assert.deepStrictEqual(calls, []);
assert.strictEqual(toastMessages.length, 1);
assert.strictEqual(intervals.size, 0);

console.log('Distribution long press: tap ±1%, hold repeats ±5%, release stops and synthetic click is suppressed.');

const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('const SUMMARY_ALLOCATION_LEGEND_VISIBLE_ROWS=5;');
const end = html.indexOf('function renderAllocationChart(){', start);
assert.ok(start >= 0 && end > start, 'summary allocation legend scroll helpers must exist');
const source = html.slice(start, end);

let resizeHandler = null;
let resizeBindings = 0;
const legend = {children: [], style: {}};
const context = {
  document: { getElementById(id) { assert.equal(id, 'allocationLegend'); return legend; } },
  window: { addEventListener(type, handler, options) {
    assert.equal(type, 'resize');
    assert.equal(options.passive, true);
    resizeHandler = handler;
    resizeBindings += 1;
  } },
  Array, Number, Math,
};
vm.createContext(context);
vm.runInContext(source, context);

function rows(count, height = 20, gap = 8) {
  return Array.from({length: count}, (_, index) => {
    const top = index * (height + gap);
    return {
      matches(selector) { return selector === '.allocation-legend-row'; },
      getBoundingClientRect() { return {top, bottom: top + height}; },
    };
  });
}

// Up to five entries remain fully expanded and do not get a scroll viewport.
legend.children = rows(5);
context.applySummaryAllocationLegendScrollLimits();
assert.equal(legend.style.maxHeight, '');
assert.equal(legend.style.overflowY, 'visible');
assert.equal(legend.style.overflowX, '');
assert.equal(resizeBindings, 1);

// Six entries show exactly five complete rows; spacing between rows is included.
legend.children = rows(6);
context.applySummaryAllocationLegendScrollLimits();
assert.equal(legend.style.maxHeight, '132px');
assert.equal(legend.style.overflowY, 'auto');
assert.equal(legend.style.overflowX, 'hidden');
assert.equal(resizeBindings, 1, 'resize handler must be bound only once');

// Resizing recalculates the visible height and does not add another listener.
legend.children = rows(6, 24, 8);
resizeHandler();
assert.equal(legend.style.maxHeight, '152px');
assert.equal(resizeBindings, 1);

// When the filter reduces the result to five or fewer entries, remove the cap.
legend.children = rows(3);
context.applySummaryAllocationLegendScrollLimits();
assert.equal(legend.style.maxHeight, '');
assert.equal(legend.style.overflowY, 'visible');
assert.equal(legend.style.overflowX, '');

console.log('Summary allocation legend scroll runtime checks passed.');

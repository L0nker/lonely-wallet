'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const helperStart = html.indexOf('function dismissPageTooltips(){');
const helperEnd = html.indexOf("\nlet activeMarketHubTab='rankings';", helperStart);
assert.ok(helperStart >= 0 && helperEnd > helperStart, 'navigation tooltip cleanup helper must exist');
const helper = html.slice(helperStart, helperEnd);

let themedTooltipHidden = false;
const floatingTooltip = {hidden: false};
let chartActiveElements = [{datasetIndex: 0, index: 2}];
let tooltipActiveElements = [{datasetIndex: 0, index: 2}];
let tooltipEventPosition = null;
let updateMode = null;
const activeChart = {
  getActiveElements() { return chartActiveElements; },
  setActiveElements(elements) { chartActiveElements = elements; },
  tooltip: {
    opacity: 1,
    setActiveElements(elements, position) {
      tooltipActiveElements = elements;
      tooltipEventPosition = position;
      this.opacity = elements.length ? 1 : 0;
    }
  },
  update(mode) { updateMode = mode; }
};
let idleChartUpdated = false;
const idleChart = {
  getActiveElements() { return []; },
  tooltip: {opacity: 0},
  update() { idleChartUpdated = true; }
};

const context = {
  window: {
    __lonelyWalletHideThemedTooltip() { themedTooltipHidden = true; }
  },
  lwChartFloatingTooltip: floatingTooltip,
  charts: {active: activeChart, idle: idleChart}
};
vm.runInNewContext(`${helper}
dismissPageTooltips();`, context, {timeout: 3000});

assert.equal(themedTooltipHidden, true, 'global themed tooltip must be dismissed');
assert.equal(floatingTooltip.hidden, true, 'detached doughnut tooltip must be hidden');
assert.deepEqual(Array.from(chartActiveElements), [], 'active chart elements must be cleared');
assert.deepEqual(Array.from(tooltipActiveElements), [], 'active tooltip elements must be cleared');
assert.deepEqual(JSON.parse(JSON.stringify(tooltipEventPosition)), {x: 0, y: 0});
assert.equal(updateMode, 'none', 'active chart should update without animation');
assert.equal(idleChartUpdated, false, 'inactive charts should not be redrawn');

const marketStart = html.indexOf('function selectMarketHubTab(');
const marketEnd = html.indexOf('function resetPageFilterDefaults(', marketStart);
assert.ok(marketStart >= 0 && marketEnd > marketStart, 'market tab navigation must exist');
assert.match(html.slice(marketStart, marketEnd), /if\(tab!==activeMarketHubTab\)dismissPageTooltips\(\)/);

const pageStart = html.indexOf('function showPage(name,');
const pageEnd = html.indexOf("document.getElementById('nav').addEventListener", pageStart);
assert.ok(pageStart >= 0 && pageEnd > pageStart, 'page navigation must exist');
assert.match(html.slice(pageStart, pageEnd), /dismissPageTooltips\(\);/);

console.log('Mobile navigation tooltip cleanup runtime checks passed.');

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const runtime = html.match(/<script id="v7-0-38-responsive-table-layout">([\s\S]*?)<\/script>/);
assert.ok(runtime, 'responsive table runtime must be included in the main template');

function makeCell(text, colSpan = 1) {
  const attrs = {};
  return {
    textContent: text,
    colSpan,
    hasAttribute(name) { return Object.prototype.hasOwnProperty.call(attrs, name); },
    setAttribute(name, value) { attrs[name] = String(value); },
    getAttribute(name) { return attrs[name]; },
  };
}

function makeTable(headers, rows, { wrapped = false, classes = [] } = {}) {
  const wrapper = wrapped ? makeWrapper() : null;
  const parent = {
    insertBefore(node) { node.parentElement = this; },
  };
  const table = {
    attrs: {},
    headers: headers.map(makeCell),
    rows: rows.map(cells => ({
      cells: cells.map(cell => typeof cell === 'string' ? makeCell(cell) : cell),
      querySelectorAll(selector) {
        return selector === ':scope > td' ? this.cells : [];
      },
    })),
    classList: { contains(name) { return classes.includes(name); } },
    parentElement: parent,
    wrapper,
    closest(selector) { return selector === '.tablewrap' ? this.wrapper : null; },
    hasAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name); },
    setAttribute(name, value) { this.attrs[name] = String(value); },
    getAttribute(name) { return this.attrs[name]; },
    querySelector(selector) {
      if (selector === 'thead tr:last-child') {
        return { querySelectorAll: () => this.headers };
      }
      return null;
    },
    querySelectorAll(selector) {
      return selector === 'tbody tr' ? this.rows : [];
    },
  };
  if (wrapper) wrapper.appendChild(table);
  return table;
}

function makeWrapper() {
  return {
    attrs: {},
    setAttribute(name, value) { this.attrs[name] = String(value); },
    getAttribute(name) { return this.attrs[name]; },
    appendChild(table) { this.table = table; table.wrapper = this; },
  };
}

const mobileTable = makeTable(
  ['Ativo', 'Tipo', 'Status', 'Data de pagamento', 'Quantidade', 'Valor total'],
  [['PETR4', 'Ações', 'Pago', '06/12/2026', '10', 'R$ 50,00']],
);
const yearlyTable = makeTable(
  ['Ano', 'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez', 'Total'],
  [['2026', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '78']],
  { wrapped: true },
);
const proportionalTable = makeTable(
  ['Ativo', 'Quantidade', 'Preço médio', 'Preço atual', 'Valor atual'],
  [['PETR4', '10', '30', '35', '350']],
  { wrapped: true, classes: ['data', 'proportional-assets-table'] },
);

const tables = [mobileTable, yearlyTable, proportionalTable];
const document = {
  readyState: 'complete',
  body: {},
  querySelectorAll(selector) { return selector === 'table.data' ? tables : []; },
  createElement(tag) {
    assert.equal(tag, 'div');
    const wrapper = makeWrapper();
    wrapper.className = '';
    return wrapper;
  },
};
let observerCreated = false;
class MutationObserver {
  constructor(callback) { this.callback = callback; observerCreated = true; }
  observe(target, options) {
    assert.equal(target, document.body);
    assert.equal(options.childList, true);
    assert.equal(options.subtree, true);
  }
}
const window = {
  MutationObserver,
  requestAnimationFrame(callback) { callback(); },
};

vm.runInNewContext(runtime[1], { document, window });

assert.equal(mobileTable.getAttribute('data-mobile-layout'), 'cards',
  'regular records tables should use the mobile card layout');
assert.equal(mobileTable.wrapper.getAttribute('data-mobile-table-layout'), 'cards',
  'tables without a wrapper should receive a responsive wrapper');
assert.equal(mobileTable.rows[0].cells[0].getAttribute('data-mobile-title'), 'true',
  'the first cell should become the row card title');
assert.deepEqual(
  mobileTable.rows[0].cells.map(cell => cell.getAttribute('data-label')),
  ['Ativo', 'Tipo', 'Status', 'Data de pagamento', 'Quantidade', 'Valor total'],
  'each cell should receive its matching column label',
);

assert.equal(yearlyTable.getAttribute('data-mobile-layout'), 'scroll',
  'wide yearly matrices should stay horizontally scrollable');
assert.equal(yearlyTable.wrapper.getAttribute('data-mobile-table-layout'), 'scroll');
assert.equal(proportionalTable.getAttribute('data-mobile-layout'), 'scroll',
  'proportional position tables should stay horizontally scrollable even with fewer columns');
assert.equal(observerCreated, true,
  'the runtime must observe dynamically rendered tables as the user changes pages and filters');

console.log('Responsive table runtime: mobile cards, data labels, wide-table scrolling and dynamic table observation passed.');

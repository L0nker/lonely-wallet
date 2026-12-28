const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
assert.ok(html.includes('oninput="setOperationGroupAssetFilter(this)"'),
  'each class search field must pass its own input element to the handler');

const start = html.indexOf('function operationsForGroup(key){');
const end = html.indexOf('function operationGroupPagination(', start);
assert.ok(start >= 0 && end > start, 'per-class filter helpers must exist');
const source = html.slice(start, end);

const operations = [
  {id: 1, tipo: 'acao', ticker: 'BBSE3'},
  {id: 2, tipo: 'acao', ticker: 'ITSA4'},
  {id: 3, tipo: 'acao', ticker: 'BBAS3'},
  {id: 4, tipo: 'fii', ticker: 'MXRF11'},
  {id: 5, tipo: 'fii', ticker: 'BTLG11'},
];
const filters = {};
const pages = {};
let operationGroupsData = operations.slice();
let filteredActions = [];
let filteredFiis = [];
let replacementInput = null;
let rendered = 0;

const document = {
  querySelectorAll(selector) {
    assert.equal(selector, '#operationGroups .operation-group-filter-input');
    return replacementInput ? [replacementInput] : [];
  },
};

const context = {
  operationGroupAssetFilters: filters,
  operationGroupPages: pages,
  operationGroupsData,
  OPERATION_GROUP_PAGE_SIZE: 15,
  document,
  decodeURIComponent,
  Math,
  Number,
  String,
  Array,
  renderOperationsByType(allOps) {
    operationGroupsData = allOps.slice();
    context.operationGroupsData = operationGroupsData;
    filteredActions = context.operationsForGroup('acao');
    filteredFiis = context.operationsForGroup('fii');
    rendered += 1;
    replacementInput = {
      dataset: {operationGroupKey: 'acao'},
      value: filters.acao || '',
      focused: false,
      selection: null,
      focus() { this.focused = true; },
      setSelectionRange(from, to) { this.selection = [from, to]; },
    };
  },
  scrollPaginatedCardIntoView() {},
};
vm.createContext(context);
vm.runInContext(source, context);

const input = {
  dataset: {operationGroupKey: 'acao'},
  value: 'bbse3',
  selectionStart: 5,
  selectionEnd: 5,
};
context.setOperationGroupAssetFilter(input);

assert.equal(filters.acao, 'bbse3', 'handler must store the entered ticker for its class');
assert.equal(pages.acao, 1, 'typing resets only that class pagination');
assert.equal(rendered, 1, 'typing rerenders the filtered results');
assert.deepEqual(Array.from(filteredActions, row => row.ticker), ['BBSE3'],
  'Ações must show only the matching ticker');
assert.deepEqual(Array.from(filteredFiis, row => row.ticker), ['MXRF11', 'BTLG11'],
  'filtering Ações must leave FIIs untouched');
assert.equal(replacementInput.focused, true, 'rerender must return focus to the input');
assert.deepEqual(replacementInput.selection, [5, 5], 'rerender must preserve cursor position');

replacementInput.value = 'bb';
replacementInput.selectionStart = 2;
replacementInput.selectionEnd = 2;
context.setOperationGroupAssetFilter(replacementInput);
assert.deepEqual(Array.from(filteredActions, row => row.ticker), ['BBSE3', 'BBAS3'],
  'partial text must match tickers within the selected class');

console.log('Per-class launch filter runtime checks passed.');

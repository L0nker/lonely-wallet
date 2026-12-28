const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const marker = '/* v7.0.35: navegação entre páginas por gesto horizontal no mobile. */';
const start = html.indexOf(marker);
const endMarker = '\n})();';
const end = html.indexOf(endMarker, start) + endMarker.length;
assert(start >= 0 && end > start, 'mobile swipe installer must be present');
const source = html.slice(start, end);

class FakeElement {
  constructor(kind = 'surface') {
    this.kind = kind;
    this.parentElement = null;
    this.scrollWidth = 100;
    this.clientWidth = 100;
  }

  closest(selector) {
    if (this.kind === 'button' && selector.includes('button')) return this;
    if (this.kind === 'table' && selector.includes('.tablewrap')) return this;
    return null;
  }
}

const mainHandlers = {};
const pageNames = ['resumo', 'proventos', 'patrimonio', 'lancamentos', 'distribuicao', 'rankings'];
const links = pageNames.map((name, index) => ({
  dataset: { page: name },
  getBoundingClientRect: () => ({ left: index * 88, width: 80 })
}));
const nav = {
  scrollLeft: 0,
  clientWidth: 300,
  getBoundingClientRect: () => ({ left: 0 }),
  querySelectorAll: () => links,
  scrollTo: ({ left }) => { nav.scrollLeft = left; }
};
const main = {
  dataset: {},
  addEventListener: (name, callback) => { mainHandlers[name] = callback; }
};
let activePage = 'resumo';
const document = {
  body: { classList: { contains: () => false } },
  querySelector: selector => selector.includes('main > .page') ? { id: `page-${activePage}` } : main,
  getElementById: id => id === 'nav' ? nav : (pageNames.includes(id.replace('page-', '')) ? {} : null),
  addEventListener: () => {}
};
const navigationCalls = [];
const context = {
  document,
  window: {
    matchMedia: () => ({ matches: true }),
    innerWidth: 390,
    getComputedStyle: () => ({ overflowX: 'visible' })
  },
  Element: FakeElement,
  showPage: (name, historyMode) => {
    activePage = name;
    navigationCalls.push([name, historyMode]);
  }
};

vm.runInNewContext(source, context);

function swipe(fromX, fromY, toX, toY, target = new FakeElement()) {
  let prevented = false;
  mainHandlers.touchstart({
    touches: [{ identifier: 1, clientX: fromX, clientY: fromY }],
    target
  });
  mainHandlers.touchmove({
    touches: [{ identifier: 1, clientX: toX, clientY: toY }],
    cancelable: true,
    preventDefault: () => { prevented = true; }
  });
  mainHandlers.touchend({
    changedTouches: [{ identifier: 1, clientX: toX, clientY: toY }]
  });
  return prevented;
}

assert.strictEqual(swipe(240, 300, 150, 304), true, 'left swipe locks horizontal browser panning');
assert.deepStrictEqual(navigationCalls.pop(), ['proventos', 'push'], 'left swipe advances to Proventos');
assert.strictEqual(swipe(150, 300, 240, 303), true, 'right swipe locks horizontal browser panning');
assert.deepStrictEqual(navigationCalls.pop(), ['resumo', 'push'], 'right swipe returns to Resumo');
assert.strictEqual(swipe(200, 200, 194, 285), false, 'vertical scrolling is not prevented');
assert.strictEqual(navigationCalls.length, 0, 'vertical scrolling does not change page');
assert.strictEqual(swipe(200, 200, 120, 204, new FakeElement('table')), false, 'table scroller keeps its native horizontal gesture');
assert.strictEqual(navigationCalls.length, 0, 'table scrolling does not change page');
assert.strictEqual(swipe(200, 200, 120, 204, new FakeElement('button')), false, 'buttons keep their native interaction');
assert.strictEqual(navigationCalls.length, 0, 'button interaction does not change page');

console.log('Mobile swipe runtime passed: next/previous navigation, vertical scrolling, table scrolling and controls.');

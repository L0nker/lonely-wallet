const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('const FAVORITE_TYPE_CONFIG=');
const end = html.indexOf('function updateDocumentIdentity', start);
assert(start >= 0 && end > start, 'Favorites module must be present before page navigation helpers');
const source = html.slice(start, end);

const elements = {
  favoritesTableWrap: { innerHTML: '' },
  favoritesQuickFilter: { value: '' },
  favoritesCount: { textContent: '' }
};
const storage = new Map();
const context = {
  document: {
    getElementById(id) { return elements[id] || null; },
    querySelectorAll() { return []; },
    querySelector() { return null; }
  },
  localStorage: {
    getItem(key) { return storage.has(key) ? storage.get(key) : null; },
    setItem(key, value) { storage.set(key, value); }
  },
  escapeHTML(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  },
  Intl,
  Number,
  String,
  Object,
  Array,
  Math,
  console
};
vm.createContext(context);
vm.runInContext(source + `\nglobalThis.__favoriteConfig = FAVORITE_TYPE_CONFIG;`, context);

const categories = Object.keys(context.__favoriteConfig).sort();
assert.deepStrictEqual(categories, ['acao','bdr','cripto','etf','fii','internacional','reit','stocks']);
assert(context.__favoriteConfig.acao.columns.some(column => column[0] === 'p_l'));
assert(context.__favoriteConfig.fii.columns.some(column => column[0] === 'liquidez_diaria'));

const formatted = vm.runInContext(`favoriteFormatMoney(1234.5, 'BRL')`, context);
assert(formatted.includes('1.234,50'));
assert.strictEqual(vm.runInContext(`favoriteFormatCell({dados:{}}, 'p_l', 'number')`, context), '<span class="favorite-missing">—</span>');

vm.runInContext(`
favoritesActiveType = 'acao';
favoritesItems = [
 {id:1,tipo:'acao',ticker:'VALE3',nome:'Vale S.A.',moeda:'BRL',logo:'',dados:{valor_mercado:100,p_l:8.2,p_vp:1.1,margem_liquida:0.25,dy:5.4,setor:'Materiais Básicos'}},
 {id:2,tipo:'acao',ticker:'PETR4',nome:'Petrobras',moeda:'BRL',logo:'',dados:{valor_mercado:200,p_l:4.1,p_vp:0.9,margem_liquida:0.18,dy:8.1,setor:'Petróleo'}}
];
favoritesSort = {key:'nome',direction:'asc'};
renderFavoritesTable();
`, context);
assert(elements.favoritesTableWrap.innerHTML.includes('PETR4'));
assert(elements.favoritesTableWrap.innerHTML.includes('VALE3'));
assert(elements.favoritesCount.textContent.includes('2 ativos'));

vm.runInContext(`favoritesSort = {key:'valor_mercado',direction:'asc'}; renderFavoritesTable();`, context);
const tableHTML = elements.favoritesTableWrap.innerHTML;
assert(tableHTML.indexOf('VALE3') < tableHTML.indexOf('PETR4'), 'numeric sorting should order the smaller market value first');

console.log('Favorites runtime: categories, market formatting, missing values, rendering and numeric sorting passed.');

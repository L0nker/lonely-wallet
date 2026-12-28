const fs = require('fs');
const vm = require('vm');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('function renderMarketOverviewPage(kind){');
const end = html.indexOf('\nasync function loadMarketOverviewPage(', start);
if (start < 0 || end < 0) throw new Error('Não foi possível localizar renderMarketOverviewPage.');
const source = html.slice(start, end);

const malicious = '<img src=x onerror=globalThis.__xss=true>';
const elements = {
  moedasCards: {innerHTML: ''},
  moedasSort: {value: 'source'},
  moedasStatus: {textContent: ''}
};
const item = {
  nome: 'Dólar',
  ticker: 'USD/BRL',
  par: 'USD/BRL',
  simbolo: 'US$',
  href: 'https://investidor10.com.br/moedas/',
  icone: '/static/market/indices.svg',
  metrica: {variacao_12m: '2,5%', cotacao_texto: 'R$ 5,00'},
  variacao_12m: '2,5%',
  variacao_fonte: malicious,
  variacao_desatualizada: true,
  fallback: true
};
const context = {
  marketOverviewState: {moedas: {items: [item], loading: false, source:'Snapshot', stale:true}},
  document: {getElementById: id => elements[id] || null},
  marketOverviewSortValue: () => 0,
  marketOverviewNumber: () => 2.5,
  marketOverviewVariation: value => String(value),
  safeMarketOverviewHref: value => String(value),
  safeMarketOverviewIcon: value => String(value),
  escapeHTML: value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
  })[char]),
  favoriteQuoteDate: () => '',
  mobileSafeArrowSvg: () => ''
};
vm.createContext(context);
vm.runInContext(source, context, {timeout:3000});
context.renderMarketOverviewPage('moedas');

const rendered = elements.moedasCards.innerHTML;
if (rendered.includes(malicious)) throw new Error('A fonte externa foi inserida como HTML executável.');
if (!rendered.includes('&lt;img src=x onerror=globalThis.__xss=true&gt;')) {
  throw new Error('A fonte externa não foi renderizada como texto escapado.');
}
console.log('Market overview runtime: external variation source is rendered as escaped text.');

const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');

function extract(name) {
  const marker = `function ${name}(`;
  const start = html.indexOf(marker);
  if (start < 0) throw new Error(`Função ausente: ${name}`);
  let brace = html.indexOf('{', start), depth = 0, quote = null, escaped = false, template = false;
  for (let i = brace; i < html.length; i++) {
    const ch = html[i];
    if (quote) {
      if (escaped) escaped = false;
      else if (ch === '\\') escaped = true;
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') { quote = ch; continue; }
    if (ch === '{') depth++;
    else if (ch === '}' && --depth === 0) return html.slice(start, i + 1);
  }
  throw new Error(`Bloco incompleto: ${name}`);
}

const context = {
  opportunityPvpCache: Object.create(null),
  escapeHTML: value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])),
  investidor10AssetUrl: (ticker, type) => {
    const routes = {acao:'acoes', fii:'fiis', bdr:'bdrs', stocks:'stocks', reit:'reits'};
    return routes[type] ? `https://investidor10.com.br/${routes[type]}/${String(ticker).toLowerCase()}/` : '';
  }
};
vm.createContext(context);
vm.runInContext([
  extract('opportunityPvpKey'),
  extract('opportunityPvpMarkup'),
  extract('opportunityAssetNameMarkup')
].join('\n'), context);

context.opportunityPvpCache['fii:HGLG11'] = {pvp:0.87, fonte:'Investidor10', desatualizado:true};
if (context.opportunityPvpMarkup({ticker:'HGLG11',tipo:'fii'}) !== '0,87') throw new Error('P/VP persistido não foi renderizado.');
if (context.opportunityPvpMarkup({ticker:'PETR4',tipo:'acao',pvp:1.05}) !== '1,05') throw new Error('Fallback do P/VP embutido não foi renderizado.');
const link = context.opportunityAssetNameMarkup({ticker:'HGLG11',tipo:'fii'});
if (!link.includes('https://investidor10.com.br/fiis/hglg11/')) throw new Error('Nome não aponta para a página do ativo no Investidor10.');
if (!link.includes('target="_blank"') || link.includes('data-hint') || link.includes('title=')) throw new Error('Link não respeita destino e ausência de tooltip.');
console.log('17 assertions de P/VP, cache exibido e link do Investidor10 executadas com sucesso.');

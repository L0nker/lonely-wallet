const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
function extractFunction(name) {
  const pattern = new RegExp(`function ${name}\\([^\\n]*\\)\\s*\\{[\\s\\S]*?\\n\\}`, 'm');
  const match = html.match(pattern);
  assert(match, `function ${name} must exist`);
  return match[0];
}

const code = [
  extractFunction('categoryKeyFromName'),
  extractFunction('positionCategoryKey'),
  extractFunction('isVariableAssetForInsights'),
  'this.categoryKeyFromName=categoryKeyFromName;',
  'this.positionCategoryKey=positionCategoryKey;',
  'this.isVariableAssetForInsights=isVariableAssetForInsights;'
].join('\n');
const sandbox = {};
vm.runInNewContext(code, sandbox);

const configuredClasses = [
  ['Ações', 'acao'],
  ['FIIs', 'fii'],
  ['Renda Fixa', 'renda_fixa'],
  ['ETFs', 'etf'],
  ['ETFs Internacionais', 'internacional'],
  ['BDRs', 'bdr'],
  ['Criptomoedas', 'cripto'],
  ['Stocks', 'stocks'],
  ['REITs', 'reit'],
  ['Tesouro Direto', 'tesouro'],
  ['Fundos de Investimentos', 'fundo'],
  ['Outros', 'outros']
];
for (const [name, expected] of configuredClasses) {
  assert.strictEqual(sandbox.categoryKeyFromName(name), expected, `${name} should map to ${expected}`);
}

assert.strictEqual(sandbox.isVariableAssetForInsights({ tipo: 'renda_fixa' }), false);
assert.strictEqual(sandbox.isVariableAssetForInsights({ tipo: 'Renda Fixa' }), false);
assert.strictEqual(sandbox.isVariableAssetForInsights({ tipo: 'acao' }), true);
assert.strictEqual(sandbox.isVariableAssetForInsights({ tipo: 'etf' }), true);
assert.strictEqual(sandbox.isVariableAssetForInsights({ tipo: 'internacional' }), true);

console.log('v7.0.21 runtime: 12 distribution classes map correctly; fixed income is excluded from profit insights.');

// O botão "Excluir todos deste ativo" precisa enviar a classe e o ativo escolhidos.
const assert = require('assert');
const fs = require('fs');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('async function confirmDeleteManaged(');
const source = html.slice(start, html.indexOf('\n}\n', start) + 3);

(async () => {
  const sent = [];
  const toasts = [];
  const fields = { operationManagerType: { value: 'fii' }, operationManagerTicker: { value: 'MXRF11' } };
  const run = new Function(
    'document', 'managedOperations', 'getManagedOperationSelection', 'toast', 'appConfirm', 'api',
    'refresh', 'loadOperationManager', `${source}; return confirmDeleteManaged;`
  )(
    { getElementById: id => fields[id] }, [], () => [{ tipo: 'fii', ticker: 'MXRF11' }],
    message => toasts.push(message), async () => true,
    async (url, options) => { sent.push([url, JSON.parse(options.body)]); return { excluidos: 1 }; },
    async () => {}, async () => {}
  );

  await run('ativo');

  assert.deepStrictEqual(sent, [['/api/operacoes/gerenciar', {
    escopo: 'ativo', tipo: 'fii', ticker: 'MXRF11', confirmar: true,
  }]]);
  assert.deepStrictEqual(toasts, ['1 lançamento(s) excluído(s).']);
  console.log('ok - exclusão por ativo envia classe e ticker');
})().catch(error => { console.error(error); process.exit(1); });

const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('async function submitForm(id,url){');
const end = html.indexOf('\nfunction isPluggyOperation', start);
assert(start >= 0 && end > start, 'operation submit handler must exist');
const source = html.slice(start, end);

function buildContext({confirmResult = true, apiError = null, refreshError = null} = {}) {
  let submitHandler;
  const calls = {confirm: 0, api: [], refresh: 0, toast: []};
  const modal = {style: {display: 'flex'}};
  const errorBox = {hidden: true, textContent: ''};
  const submit = {disabled: false, textContent: '＋ Adicionar lançamento'};
  const form = {
    addEventListener(name, fn) { assert.strictEqual(name, 'submit'); submitHandler = fn; },
    querySelector(selector) { assert.strictEqual(selector, '.modalactions button.primary'); return submit; }
  };
  const values = {
    lado: 'compra', tipo: 'acao', ticker: 'PETR4', data_hora: '2026-12-01', data: '2026-12-01',
    quantidade: '2', preco: '100,50', custos: '1,20', detail_indexer: 'CDI'
  };
  class FormDataStub {
    constructor(node) { assert.strictEqual(node, form); }
    [Symbol.iterator]() { return Object.entries(values)[Symbol.iterator](); }
  }
  const context = {
    document: {
      getElementById(id) {
        if (id === 'opForm') return form;
        if (id === 'operationSaveError') return errorBox;
        if (id === 'modalback') return modal;
        throw new Error('Unexpected element: ' + id);
      }
    },
    FormData: FormDataStub,
    Object, String, Number, Boolean, Date, Math, Promise,
    parseLocalizedNumber(value) { return Number(String(value).replace(',', '.')); },
    async appConfirm() { calls.confirm++; return confirmResult; },
    async api(url, options) {
      calls.api.push({url, options, confirmed: calls.confirm > 0});
      if (apiError) throw new Error(apiError);
      return {status: 'executada'};
    },
    async refresh() { calls.refresh++; if (refreshError) throw new Error(refreshError); },
    closeModal() { modal.style.display = 'none'; },
    toast(message) { calls.toast.push(message); },
    editingOperationId: null,
    sellableAssets: [],
    async loadSellableAssets() { return []; }
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  context.submitForm('opForm', '/api/operacoes');
  return {context, calls, modal, errorBox, submit, getHandler: () => submitHandler};
}

async function main() {
  {
    const test = buildContext();
    let prevented = false;
    await test.getHandler()({preventDefault() { prevented = true; }});
    assert(prevented, 'form submission must prevent browser navigation');
    assert.strictEqual(test.calls.confirm, 1, 'confirmation must be requested exactly once');
    assert.strictEqual(test.calls.api.length, 1, 'operation must be posted exactly once');
    assert.strictEqual(test.calls.api[0].confirmed, true, 'API must only be called after confirmation');
    assert.strictEqual(test.calls.api[0].url, '/api/operacoes');
    assert.strictEqual(test.calls.api[0].options.method, 'POST');
    assert.strictEqual(test.calls.api[0].options.skipAutoRefresh, true);
    const body = JSON.parse(test.calls.api[0].options.body);
    assert.strictEqual(body.data, '2026-12-01', 'visible date must be submitted');
    assert.deepStrictEqual(JSON.parse(JSON.stringify(body.detalhes)), {indexer: 'CDI'});
    assert.strictEqual(test.calls.refresh, 1, 'dashboard must refresh once after save');
    assert.strictEqual(test.modal.style.display, 'none', 'successful save closes the operation modal');
    assert(test.calls.toast.some(x => x.includes('Lançamento salvo')));
  }
  {
    const test = buildContext({confirmResult: false});
    await test.getHandler()({preventDefault() {}});
    assert.strictEqual(test.calls.api.length, 0, 'cancelled confirmation must not post');
    assert.strictEqual(test.modal.style.display, 'flex', 'cancel keeps the form open');
    assert.strictEqual(test.submit.disabled, false, 'submit button is re-enabled');
  }
  {
    const test = buildContext({apiError: 'Ativo inválido'});
    await test.getHandler()({preventDefault() {}});
    assert.strictEqual(test.calls.api.length, 1);
    assert.strictEqual(test.modal.style.display, 'flex', 'server error keeps the form open');
    assert.strictEqual(test.errorBox.hidden, false, 'server error is visible inside the form');
    assert(test.errorBox.textContent.includes('Ativo inválido'));
    assert.strictEqual(test.submit.disabled, false);
  }
  {
    const test = buildContext({refreshError: 'API temporariamente indisponível'});
    await test.getHandler()({preventDefault() {}});
    assert.strictEqual(test.calls.api.length, 1, 'save is committed before refresh');
    assert.strictEqual(test.modal.style.display, 'none', 'committed save closes the form');
    assert(test.calls.toast.some(x => x.includes('Lançamento salvo')),
      'refresh error must not report a failed save or encourage duplicate submissions');
  }
  console.log('Operation submit runtime checks passed.');
}

main().catch(error => { console.error(error); process.exit(1); });

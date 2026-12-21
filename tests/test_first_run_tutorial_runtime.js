'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const match = html.match(/<script id="lw-getting-started-tutorial-runtime">([\s\S]*?)<\/script>/);
assert.ok(match, 'tutorial runtime script must be present');

function element(id) {
  return {
    id, hidden: false, textContent: '', style: {}, dataset: {}, attrs: {}, handlers: {},
    classList: {
      values: new Set(),
      add(name) { this.values.add(name); },
      remove(name) { this.values.delete(name); }
    },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    setAttribute(name, value) { this.attrs[name] = value; },
    querySelector(selector) { return selector === '.lw-onboarding-dialog' ? dialog : null; },
    focus() {},
    click(event = {}) { this.handlers.click?.({target: this, preventDefault(){}, ...event}); }
  };
}
const ids = {};
for (const id of ['lwGettingStarted','lwGettingStartedTitle','lwGettingStartedCopy',
  'lwGettingStartedProgress','lwGettingStartedStep','lwGettingStartedPrevious',
  'lwGettingStartedNext','lwGettingStartedFinish','lwGettingStartedSkip','lwGettingStartedClose']) {
  ids[id] = element(id);
}
const dialog = element('dialog');
ids.lwGettingStarted.querySelector = selector => selector === '.lw-onboarding-dialog' ? dialog : null;
const bodyClasses = new Set();
const storage = new Map();
const documentHandlers = {};
const windowHandlers = {};
const openedPages = [];
const context = {
  document: {
    body: {classList: {
      add(name){bodyClasses.add(name);},
      remove(name){bodyClasses.delete(name);}
    }},
    documentElement: {classList: {
      add(name){bodyClasses.add(name);},
      remove(name){bodyClasses.delete(name);}
    }},
    getElementById(id){return ids[id] || null;},
    addEventListener(type, handler){documentHandlers[type]=handler;}
  },
  localStorage: {
    getItem(key){return storage.get(key) ?? null;},
    setItem(key,value){storage.set(key,String(value));}
  },
  window: {
    setTimeout(callback){callback();return 1;},
    addEventListener(type,handler){windowHandlers[type]=handler;},
    showPage(page){openedPages.push(page);}
  }
};
vm.runInNewContext(match[1], context, {timeout:3000});

context.window.maybeShowGettingStartedTutorial();
assert.equal(ids.lwGettingStarted.hidden, false, 'tutorial should open after first successful dashboard load');
assert.equal(ids.lwGettingStartedTitle.textContent, 'Conheça o Resumo');
assert.equal(ids.lwGettingStartedStep.textContent, 'Etapa 1 de 5');
assert.equal(bodyClasses.has('lw-onboarding-open'), true);

ids.lwGettingStartedNext.click();
assert.equal(ids.lwGettingStartedTitle.textContent, 'Registre compras e vendas');
assert.equal(ids.lwGettingStartedPrevious.hidden, false);
ids.lwGettingStartedPrevious.click();
assert.equal(ids.lwGettingStartedStep.textContent, 'Etapa 1 de 5');

ids.lwGettingStartedSkip.click();
assert.equal(ids.lwGettingStarted.hidden, true, 'skip must close the tutorial');
assert.deepEqual(openedPages, ['distribuicao'], 'first-run skip must direct the user to Distribution');
assert.equal(storage.get('lonelyWalletGettingStartedCompletedV1'), '1');
assert.equal(bodyClasses.has('lw-onboarding-open'), false);

context.window.maybeShowGettingStartedTutorial();
assert.equal(ids.lwGettingStarted.hidden, true, 'completed tutorial must not auto-open again');

context.window.openGettingStartedTutorial();
assert.equal(ids.lwGettingStarted.hidden, false, 'user must be able to reopen the tutorial');
for (let i = 0; i < 4; i++) ids.lwGettingStartedNext.click();
assert.equal(ids.lwGettingStartedTitle.textContent, 'Conecte e proteja seus dados');
assert.equal(ids.lwGettingStartedFinish.hidden, false);
ids.lwGettingStartedFinish.click();
assert.equal(ids.lwGettingStarted.hidden, true, 'finishing must close the tutorial');
assert.deepEqual(openedPages, ['distribuicao'], 'manually replaying the tutorial must not redirect again');

const settings = html.slice(html.indexOf('<section id="page-seguranca"'), html.indexOf('<section id="page-seguranca"') + 700);
assert.match(settings, /onclick="openGettingStartedTutorial\(\)"/);
assert.match(html, /maybeShowGettingStartedTutorial\(\);/);
assert.match(html, /@media\(max-width:560px\)/);
console.log('Getting-started tutorial runtime checks passed.');

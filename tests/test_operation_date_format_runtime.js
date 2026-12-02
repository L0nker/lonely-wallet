const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const match = html.match(/^function dateBR\(value\)\{.*\}$/m);
assert.ok(match, 'dateBR helper must exist in the application template');

const context = {};
vm.runInNewContext(`${match[0]}; this.dateBR = dateBR;`, context);

assert.equal(context.dateBR('2026-12-02T09:21:00'), '02/12/2026');
assert.equal(context.dateBR('2026-11-27 23:59:59'), '27/11/2026');
assert.equal(context.dateBR('2026-11-27'), '27/11/2026');
assert.equal(context.dateBR(''), '—');
console.log('Operation date-only formatting runtime checks passed.');

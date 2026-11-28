'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const match = html.match(/function stockNum\(value\)\{[\s\S]*?\n\}/);
assert.ok(match, 'stockNum must exist in the stock research page');
const context = {};
vm.runInNewContext(`${match[0]}; this.stockNum=stockNum;`, context);

const cases = [
  [42.15, 42.15],
  ['42,15', 42.15],
  ['R$ 1.234,56', 1234.56],
  ['1,234.56', 1234.56],
  [{raw: 98.7, fmt: 'R$ 98,70'}, 98.7],
  [{fmt: 'R$ 98,70'}, 98.7],
  ['—', null],
  ['', null],
  [null, null],
];
for (const [input, expected] of cases) {
  const actual = context.stockNum(input);
  if (expected === null) assert.equal(actual, null, `input ${JSON.stringify(input)}`);
  else assert.equal(actual, expected, `input ${JSON.stringify(input)}`);
}
console.log('stockNum locale/currency parsing: 9 cases passed');

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('function calculatePatrimonyDiscountReturn(');
const end = html.indexOf('\n}', start);
assert.ok(start >= 0 && end > start, 'discounted patrimony percentage helper must exist');
const source = html.slice(start, end + 2);
const context = { Number };
vm.runInNewContext(`${source}\nthis.calculatePatrimonyDiscountReturn = calculatePatrimonyDiscountReturn;`, context);
const calculate = context.calculatePatrimonyDiscountReturn;

// The percentage compares the discounted patrimony with the total invested capital.
assert.equal(calculate(46729.86, 45860.87), 1.89);
assert.equal(calculate(45000, 45860.87), -1.88);
assert.equal(calculate(45860.87, 45860.87), 0);

// An unavailable discounted balance or invalid/zero invested capital has no percentage.
assert.equal(calculate(null, 45860.87), null);
assert.equal(calculate(undefined, 45860.87), null);
assert.equal(calculate('', 45860.87), null);
assert.equal(calculate(47000, 0), null);
assert.equal(calculate(47000, -1), null);
assert.equal(calculate('invalid', 1000), null);

console.log('9 discounted patrimony percentage checks passed');

'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const helper = html.match(/function csvSafeCell\(value\)\s*\{[\s\S]*?\n\}/);
assert.ok(helper, 'csvSafeCell must exist');
const download = html.match(/function downloadTaxCSV\(filename,rows\)\s*\{[\s\S]*?\n\}/);
assert.ok(download, 'downloadTaxCSV must use the safe cell formatter');

const context = { String, RegExp };
vm.runInNewContext(`${helper[0]}\nthis.csvSafeCell=csvSafeCell;`, context);

assert.equal(context.csvSafeCell('=HYPERLINK("https://attacker.example","click")'),
  `"'=HYPERLINK(""https://attacker.example"",""click"")"`,
  'formula-like text must be prefixed with an apostrophe and CSV quotes escaped');
assert.equal(context.csvSafeCell('  =1+1'), `"'  =1+1"`,
  'leading whitespace must not bypass formula detection');
assert.equal(context.csvSafeCell('\\t@SUM(1,2)'), `"'\\t@SUM(1,2)"`,
  'leading control whitespace must not bypass formula detection');
assert.equal(context.csvSafeCell('+cmd|/C calc!A0'), `"'+cmd|/C calc!A0"`);
assert.equal(context.csvSafeCell('-2+3'), `"'-2+3"`,
  'text values beginning with minus are treated as untrusted labels');
assert.equal(context.csvSafeCell(-125.5), '"-125.5"',
  'negative numeric values remain unchanged');
assert.equal(context.csvSafeCell(0), '"0"');
assert.equal(context.csvSafeCell('PETR4'), '"PETR4"');
assert.ok(download[0].includes('row.map(csvSafeCell)'),
  'every CSV cell must use the safe formatter');
const exportStart = html.indexOf('function exportCSV(){');
const exportEnd = html.indexOf('\nfunction toast(', exportStart);
assert.ok(exportStart >= 0 && exportEnd > exportStart, 'positions CSV export must exist');
assert.ok(html.slice(exportStart, exportEnd).includes('r.map(csvSafeCell)'),
  'IRPF positions CSV must use the same formula-safe cell formatter');


console.log('Tax CSV formula-injection runtime checks passed.');

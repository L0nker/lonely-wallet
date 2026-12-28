const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const match = html.match(/function hydrateDashboardDistributionTargets\(payload\)\s*\{[\s\S]*?\n\}/);
assert(match, 'dashboard distribution hydration helper must exist');

let distributionItems = [];
let distributionDirty = false;
let pageVisible = false;
const document = {
  getElementById(id) {
    if (id !== 'page-distribuicao') return null;
    return { classList: { contains: () => !pageVisible } };
  }
};
const sandbox = { distributionItems, distributionDirty, document };
vm.createContext(sandbox);
vm.runInContext(`${match[0]}\nthis.hydrate=hydrateDashboardDistributionTargets;`, sandbox);

const targets = [
  { nome: 'Renda Fixa', percentual: 40 },
  { nome: 'Ações', percentual: 20 },
  { nome: 'FIIs', percentual: 20 },
  { nome: 'ETFs', percentual: 10 },
  { nome: 'ETFs Internacionais', percentual: 10 }
];
assert.strictEqual(sandbox.hydrate({ summary_distribution_targets: targets }), true);
assert.deepStrictEqual(JSON.parse(JSON.stringify(sandbox.distributionItems)), targets);

// An unsaved edit on the Distribution page must not be overwritten by a
// background dashboard refresh.
sandbox.distributionDirty = true;
pageVisible = true;
assert.strictEqual(sandbox.hydrate({ summary_distribution_targets: [{ nome: 'Ações', percentual: 100 }] }), false);
assert.strictEqual(sandbox.distributionItems.length, 5);

sandbox.distributionDirty = false;
assert.strictEqual(sandbox.hydrate({ summary_distribution_targets: [{ nome: 'Ações', percentual: 100 }] }), true);
assert.deepStrictEqual(JSON.parse(JSON.stringify(sandbox.distributionItems)), [{ nome: 'Ações', percentual: 100 }]);
console.log('v7.0.23 distribution runtime: dashboard hydration, configured targets and unsaved-edit protection passed.');

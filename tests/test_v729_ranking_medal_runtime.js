'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '../app/templates/index.html'), 'utf8');
const match = html.match(/function assetRankingPositionMeta\(item,rowIndex\)\s*\{[\s\S]*?\n\}/);
assert.ok(match, 'helper de medalhas deve existir no código de produção');

const escapeHTML = value => String(value).replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[char]));
const createHelper = new Function('escapeHTML', `${match[0]}\nreturn assetRankingPositionMeta;`);
const assetRankingPositionMeta = createHelper(escapeHTML);

const first = assetRankingPositionMeta({ posicao: 1 }, 0);
assert.equal(first.rankPos, 1);
assert.match(first.markup, /class="asset-ranking-position rank-first"/);
assert.match(first.markup, /color:var\(--gold\) !important/);

const second = assetRankingPositionMeta({ posicao: '2' }, 1);
assert.equal(second.rankPos, 2);
assert.match(second.markup, /class="asset-ranking-position rank-second"/);
assert.match(second.markup, /color:var\(--ranking-medal-silver\) !important/);
assert.match(second.markup, /-webkit-text-fill-color:var\(--ranking-medal-silver\) !important/);

const third = assetRankingPositionMeta({ posicao: '3º' }, 2);
assert.equal(third.rankPos, 3);
assert.match(third.markup, /class="asset-ranking-position rank-third"/);
assert.match(third.markup, /color:var\(--ranking-medal-bronze\) !important/);
assert.match(third.markup, /-webkit-text-fill-color:var\(--ranking-medal-bronze\) !important/);

const fourth = assetRankingPositionMeta({ posicao: 4 }, 3);
assert.equal(fourth.rankPos, 4);
assert.match(fourth.markup, /class="asset-ranking-position "\>#4/);
assert.doesNotMatch(fourth.markup, /style=/);

const fallbackSecond = assetRankingPositionMeta({}, 1);
assert.equal(fallbackSecond.rankPos, 2);
assert.match(fallbackSecond.markup, /rank-second/);

const sourcePriority = assetRankingPositionMeta({ posicao: '4º' }, 0);
assert.equal(sourcePriority.rankPos, 4, 'posição publicada tem prioridade sobre a ordem local');
assert.match(html, /const rankMeta=assetRankingPositionMeta\(item,rowIndex\);/);
assert.match(html, /\$\{rankMeta\.markup\}/);

console.log('Ranking medal production runtime: 17 assertions passed');

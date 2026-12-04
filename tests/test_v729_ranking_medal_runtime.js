'use strict';
const assert = require('node:assert/strict');

function rankingMedalClass(item, rowIndex) {
  const rankPos = Number.parseInt(String(item.posicao || '').replace(/\D/g, ''), 10) || rowIndex + 1;
  return rankPos === 1 ? 'rank-first' : rankPos === 2 ? 'rank-second' : rankPos === 3 ? 'rank-third' : '';
}

assert.equal(rankingMedalClass({ posicao: 1 }, 0), 'rank-first', '1º lugar deve usar ouro');
assert.equal(rankingMedalClass({ posicao: '2' }, 1), 'rank-second', '2º lugar deve usar prata');
assert.equal(rankingMedalClass({ posicao: '3º' }, 2), 'rank-third', '3º lugar deve usar bronze');
assert.equal(rankingMedalClass({ posicao: 5 }, 3), '', '4º lugar em diante permanecem neutros');
assert.equal(rankingMedalClass({}, 0), 'rank-first', 'posição ausente deve usar a ordem da lista');
assert.equal(rankingMedalClass({}, 1), 'rank-second', 'fallback de ordem deve reconhecer segundo lugar');
assert.equal(rankingMedalClass({}, 2), 'rank-third', 'fallback de ordem deve reconhecer terceiro lugar');
assert.equal(rankingMedalClass({ posicao: 4 }, 0), '', 'posição publicada tem prioridade sobre o índice');

console.log('Ranking medal runtime: 8 assertions passed');

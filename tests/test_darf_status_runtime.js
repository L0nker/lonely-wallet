const fs = require('fs');
const vm = require('vm');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'templates', 'index.html'), 'utf8');
const start = html.indexOf('function renderDARFs(){');
const end = html.indexOf('\nfunction editDARF(', start);
if (start < 0 || end < 0) throw new Error('Não foi possível localizar renderDARFs.');
const monthStart = html.indexOf('function monthBR(');\nconst monthEnd = html.indexOf('\\nfunction csvSafeCell(', monthStart);\nif (monthStart < 0 || monthEnd < 0) throw new Error('Não foi possível localizar monthBR.');\nconst source = html.slice(monthStart, monthEnd) + '\\n' + html.slice(start, end);

const maliciousStatus = 'pendente" onmouseover="globalThis.__xss = true';\nconst maliciousCompetencia = '<img src=x onerror=globalThis.__xss=true>';
const elements = {
  darfStatusFilter: {value: 'todos'},
  darfStats: {innerHTML: ''},
  darfRows: {innerHTML: ''}
};
const context = {
  darfItems: [{
    id: 1,
    competencia: maliciousCompetencia,
    codigo: '0561',
    valor: 120.5,
    vencimento: '2026-12-31',
    pago_em: '',
    status: maliciousStatus,
    observacoes: 'Registro legado'
  }],
  document: {getElementById: id => elements[id] || null},
  localISODate: () => '2026-12-21',
  brl: value => 'R$ ' + Number(value || 0).toFixed(2),
  monthBR: value => String(value || ''),
  dateBR: value => String(value || ''),
  escapeHTML: value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
  })[char]),
  rowEmpty: () => '<tr><td>Vazio</td></tr>'
};
vm.createContext(context);
vm.runInContext(source, context, {timeout: 3000});
context.renderDARFs();

const rendered = elements.darfRows.innerHTML;
if (rendered.includes('onmouseover')) throw new Error('Status não confiável foi injetado em atributo HTML.');
if (rendered.includes(maliciousStatus)) throw new Error('Status malicioso foi refletido no HTML.');\nif (rendered.includes(maliciousCompetencia)) throw new Error('Competência maliciosa foi refletida no HTML.');\nif (!rendered.includes('<td>—</td>')) throw new Error('Competência inválida deve ser substituída por placeholder seguro.');
if (!rendered.includes('class="tax-status pendente"')) throw new Error('Classe segura de fallback não foi aplicada.');
if (!rendered.includes('>Pendente</span>')) throw new Error('Rótulo seguro de status não foi exibido.');
console.log('DARF status runtime: classes de status não confiáveis são normalizadas com segurança.');

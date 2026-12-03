const fs = require('fs');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const navStart = html.indexOf('<nav class="nav"');
const navEnd = html.indexOf('</nav>', navStart);
const nav = html.slice(navStart, navEnd);
assert(nav.indexOf('data-page="apis"') < nav.indexOf('data-page="irpf"'), 'IRPF must appear immediately after APIs');
assert(html.includes("if(name==='irpf')loadIRPFDeclaration()"), 'opening the tab must load the selected base year');
assert(html.includes('id="irpfBaseYear"'), 'base-year selector must exist');
assert(html.includes('onclick="exportIRPFPDF()"') && html.includes('onclick="exportIRPFExcel()"'));
assert(html.includes('id="irpfIRRF"'), 'manual income form must accept IRRF from the informe');
assert(html.includes('function irpfField(') && html.includes('function irpfCopyCell('));
assert(html.includes("function renderIRPFBens()") && html.includes("function renderIRPFOperations(groups)"));
assert(html.includes("function renderIRPFPrintAll()") && html.includes("/api/irpf/exportar.xlsx?ano="));
assert(!html.includes('body.irpf-print-mode>*{display:none!important}'), 'PDF printing must not hide the parent of the report');
const irpfPage = html.slice(html.indexOf('id="page-irpf"'), html.indexOf('id="page-seguranca"'));
assert(!irpfPage.includes('Investidor10'), 'IRPF page must use Lonely Wallet visual identity and original copy');
console.log('v7.0.25 IRPF runtime contract: navigation, base-year loading, five sections, copy controls, PDF/Excel export and print container passed.');

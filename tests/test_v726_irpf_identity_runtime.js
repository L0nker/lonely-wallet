const fs = require('fs');
const assert = require('assert');

const html = fs.readFileSync('app/templates/index.html', 'utf8');
const main = fs.readFileSync('app/main.py', 'utf8');
const navStart = html.indexOf('<nav class="nav"');
const navEnd = html.indexOf('</nav>', navStart);
const nav = html.slice(navStart, navEnd);

assert(nav.indexOf('data-page="irpf"') >= 0, 'IRPF tab must remain available');
assert(html.includes('id="irpfHolderIdentityStatus"'), 'holder identity status must be visible');
assert(html.includes('onclick="loadIRPFHolderIdentity(true)"'), 'manual Pluggy refresh must be available');
assert(html.includes('onclick="copyIRPFHolderCPF()"'), 'CPF must only be revealed on an explicit copy action');
assert(html.includes("/api/irpf/identidade?reveal=1"), 'raw CPF may be requested only for explicit copy');
assert(html.includes('cpf_mascarado'), 'ordinary identity response must use a masked CPF');
assert(html.includes('id="irpfMetaLookupCnpjButton"'), 'asset metadata must expose public CNPJ lookup');
assert(html.includes('onclick="lookupIRPFAssetCNPJ()"'), 'CNPJ lookup action must be wired');
assert(html.includes('/api/irpf/ativos/${encodeURIComponent(ticker)}/consultar-cnpj'), 'CNPJ lookup must use the backend registry route');
assert(html.includes('O CNPJ manual nunca é sobrescrito'), 'existing/manual CNPJ must remain protected');
assert(main.includes("_pluggy_request('GET', '/identity', params={'itemId': item_id})"), 'Pluggy Identity API must use itemId query');
assert(main.includes("_pluggy_results('/accounts', {'itemId': item_id})"), 'Accounts taxNumber fallback must be available');
assert(main.includes("if reveal:\n            result['cpf'] = candidate['cpf']"), 'raw CPF must only be revealed when explicitly requested');
assert(main.includes("if endpoint == 'etfs':") && main.includes("headers['X-API-Key'] = token"), 'ETF CNPJ lookup must pass the saved Dados B3 API key');
assert(main.includes("WHERE ticker=? AND (cnpj IS NULL OR trim(cnpj)='')"), 'CNPJ lookup must never overwrite a saved value');
console.log('v7.0.26 IRPF identity runtime: Pluggy CPF masking/copy, CNPJ lookup, API-key handling and no-overwrite contract passed.');

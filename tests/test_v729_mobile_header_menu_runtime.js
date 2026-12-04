'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf('function closeMobileHeaderMenu(){');
const end = html.indexOf("window.addEventListener('resize'", start);
assert.ok(start >= 0 && end > start, 'mobile header menu handlers must exist');
const source = html.slice(start, end);
const classes = new Set();
const attrs = {};
const header = { classList: {
  add(name){classes.add(name)},
  remove(name){classes.delete(name)},
  toggle(name){if(classes.has(name)){classes.delete(name);return false;}classes.add(name);return true;}
}};
const button = {setAttribute(name,value){attrs[name]=value}};
const context = {document:{querySelector(){return header},getElementById(){return button}}};
vm.runInNewContext(`${source}\nthis.toggle=toggleMobileHeaderMenu;this.close=closeMobileHeaderMenu;`, context);
context.toggle();
assert(classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'true');
context.close();
assert(!classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'false');
assert.match(html, /id="mobileHeaderMenuToggle"[^>]*aria-controls="topActions"/);
assert.match(html, /onclick="closeMobileHeaderMenu\(\);openB3Import\(\)"/);
assert.match(html, /onclick="closeMobileHeaderMenu\(\);openModal\('op'\)"/);
console.log('Mobile header menu runtime checks passed.');

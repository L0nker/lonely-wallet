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
const viewport = {innerWidth:390, matchMedia(query){return {matches:query.includes('orientation: landscape') && viewport.innerWidth===844};}};
const context = {document:{querySelector(){return header},getElementById(){return button}},window:viewport};
vm.runInNewContext(`${source}\nthis.toggle=toggleMobileHeaderMenu;this.close=closeMobileHeaderMenu;this.isCompact=isCompactMobileHeaderViewport;`, context);
context.toggle();
assert(classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'true');
context.close();
assert(!classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'false');
assert.equal(context.isCompact(),true,'portrait phone width should use compact header');
viewport.innerWidth=844;
assert.equal(context.isCompact(),true,'landscape touch phone should use compact header');
viewport.innerWidth=1200;
assert.equal(context.isCompact(),false,'desktop width should not use compact header');
assert.match(html, /id="mobileHeaderMenuToggle"[^>]*aria-controls="topActions"/);
assert.doesNotMatch(html.slice(html.indexOf('<header class=\"top\">'), html.indexOf('</header>', html.indexOf('<header class=\"top\">'))), /openB3Import/);
assert.match(html, /onclick="openB3Import\(\)"/);
assert.match(html, /onclick="closeMobileHeaderMenu\(\);openModal\('op'\)"/);
console.log('Mobile header menu runtime checks passed.');

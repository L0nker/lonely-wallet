'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('app/templates/index.html', 'utf8');
const start = html.indexOf("const MOBILE_HEADER_MENU_STORAGE_KEY='lonelyWalletMobileHeaderMenuOpenV1';");
const end = html.indexOf("window.addEventListener('resize'", start);
assert.ok(start >= 0 && end > start, 'mobile header menu handlers must exist');
const source = html.slice(start, end);
const classes = new Set();
const attrs = {};
const documentHandlers = {};
const windowHandlers = {};
const stored = {};
const header = { classList: {
  add(name){classes.add(name)},
  remove(name){classes.delete(name)},
  toggle(name,force){
    if(force!==undefined){
      if(force)classes.add(name);else classes.delete(name);
      return Boolean(force);
    }
    if(classes.has(name)){classes.delete(name);return false;}
    classes.add(name);return true;
  }
}};
const button = {setAttribute(name,value){attrs[name]=value}};
const viewport = {innerWidth:390, matchMedia(query){return {matches:query.includes('orientation: landscape') && viewport.innerWidth===844};},addEventListener(name,handler){windowHandlers[name]=handler;}};
const context = {
  document:{querySelector(){return header},getElementById(){return button},addEventListener(name,handler){documentHandlers[name]=handler}},
  window:viewport,
  localStorage:{getItem(key){return stored[key]??null},setItem(key,value){stored[key]=value}}
};
vm.runInNewContext(`${source}\nthis.toggle=toggleMobileHeaderMenu;this.close=closeMobileHeaderMenu;this.isCompact=isCompactMobileHeaderViewport;`, context);
context.toggle();
assert(classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'true');
assert.equal(typeof documentHandlers.click,'function','menu must react to action clicks');
documentHandlers.click({target:{closest(){return null;}}});
assert(classes.has('mobile-header-menu-open'),'clicks outside the menu actions must not close it');
documentHandlers.click({target:{closest(selector){return selector==='#topActions button'?{}:null;}}});
assert(!classes.has('mobile-header-menu-open'),'selecting an action must close the menu');
assert.equal(attrs['aria-expanded'],'false');
assert.equal(stored['lonelyWalletMobileHeaderMenuOpenV1'],'0','closed state must be persisted after action click');
context.toggle();
context.close();
assert(!classes.has('mobile-header-menu-open'));
assert.equal(attrs['aria-expanded'],'false');
documentHandlers.click({target:{closest(){return {};}}});
assert(!classes.has('mobile-header-menu-open'),'a closed menu must not reopen after unrelated clicks');
assert.equal(context.isCompact(),true,'portrait phone width should use compact header');
viewport.innerWidth=844;
assert.equal(context.isCompact(),true,'landscape touch phone should use compact header');
viewport.innerWidth=1200;
assert.equal(context.isCompact(),false,'desktop width should not use compact header');
assert.match(html, /id="mobileHeaderMenuToggle"[^>]*aria-controls="topActions"/);
assert.doesNotMatch(html.slice(html.indexOf('<header class=\"top\">'), html.indexOf('</header>', html.indexOf('<header class=\"top\">'))), /openB3Import/);
assert.doesNotMatch(html, /openB3Import|openB3ImportsManager/);
const topActions = html.slice(html.indexOf('<div class="topright" id="topActions">'), html.indexOf('</header>', html.indexOf('<header class="top">')));
assert.match(topActions, /onclick="openModal\('op'\)"/);
assert.doesNotMatch(topActions, /closeMobileHeaderMenu\(\);openModal/);
console.log('Mobile header menu runtime checks passed.');

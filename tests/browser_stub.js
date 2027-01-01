/* Just enough of a browser to run the real page scripts under Node (see test_page_scripts.py):
 * one inert element per selector, recorded listeners, and scripted fetch replies. */
'use strict';
const fs = require('fs');
const elements = new Map();
function element(name) {
  const listeners = {}, classes = new Set();
  return {
    name, listeners, dataset: {}, style: {}, children: [], innerHTML: '', textContent: '', value: '', hidden: false, disabled: false, open: false,
    classList: {add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on = !classes.has(c)) => on ? classes.add(c) : classes.delete(c)},
    rect: {left: 0, right: 0, top: 0, bottom: 0}, getBoundingClientRect() { return this.rect; },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    querySelector: s => find(s), querySelectorAll: () => [], closest: () => null, contains: () => true,
    setAttribute() {}, appendChild() {}, prepend() {}, insertAdjacentHTML() {}, focus() {}, scrollIntoView() {},
    showModal() { this.open = true; }, close() { this.open = false; },
  };
}
function find(selector) {
  if (!elements.has(selector)) elements.set(selector, element(selector));
  return elements.get(selector);
}
const settle = async () => { for (let i = 0; i < 20; i += 1) await new Promise(r => setImmediate(r)); };
const doc = {...element('document'), body: element('body'), visibilityState: 'visible', getElementById: id => find('#' + id), createElement: element};
const calls = [];
const store = new Map();
globalThis.window = globalThis;
Object.assign(globalThis, {
  document: doc, scrollY: 0, listeners: {}, addEventListener(type, fn) { (globalThis.listeners[type] ||= []).push(fn); }, scrollTo() {}, requestAnimationFrame: fn => fn(),
  location: {pathname: '/', origin: 'http://t', search: '', hash: '', assign() {}, reload() {}},
  history: {replaceState() {}, pushState() {}},
  sessionStorage: {getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k)},
});
module.exports = {
  find, settle, calls, store,
  /** replies: {"GET /path": body}; the query string is ignored. */
  serve(replies) {
    globalThis.fetch = async (path, {method = 'GET', body} = {}) => {
      const key = method + ' ' + path.split('?')[0];
      calls.push({key, body: body ? JSON.parse(body) : null});
      return {ok: key in replies, status: key in replies ? 200 : 404, json: async () => structuredClone(replies[key] ?? {})};
    };
  },
  load(...files) { for (const file of files) (0, eval)(fs.readFileSync(file, 'utf8')); return settle(); },
  async fire(target, type, event = {}) {
    for (const fn of target.listeners[type] || []) await fn({preventDefault() {}, target, ...event});
    await settle();
  },
  /** A click on a button carrying data-<attribute>; `near` answers its other closest() lookups. */
  click(attribute, dataset, near = {}) {
    const button = {...element('button'), dataset};
    button.closest = s => s === `[data-${attribute}]` ? button : near[s] ?? null;
    return module.exports.fire(doc, 'click', {target: button});
  },
};

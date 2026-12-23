import test from 'node:test';
import assert from 'node:assert/strict';
import { createDismissibleLayerManager } from '../src/dismissibleLayers.js';

class Document {
  constructor() { this.listeners = new Map(); this.body = new Element(this); this.activeElement = this.body; }
  addEventListener(name, listener) { if (!this.listeners.has(name)) this.listeners.set(name, new Set()); this.listeners.get(name).add(listener); }
  removeEventListener(name, listener) { this.listeners.get(name)?.delete(listener); }
  emit(name, fields = {}) {
    const event = { defaultPrevented: false, stopped: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }, ...fields };
    for (const listener of [...(this.listeners.get(name) || [])]) listener(event);
    return event;
  }
}
class Element {
  constructor(doc, parent = null, { button = false, hidden = false } = {}) { this.doc = doc; this.parent = parent; this.children = []; this.button = button; this.hidden = hidden; this.isConnected = true; if (parent) parent.children.push(this); }
  contains(other) { for (let current = other; current; current = current.parent) if (current === this) return true; return false; }
  closest() { for (let current = this; current; current = current.parent) if (current.hidden) return current; return null; }
  querySelectorAll() { return this.children.flatMap(child => [...(child.button ? [child] : []), ...child.querySelectorAll()]); }
  getClientRects() { return this.hidden ? [] : [{}]; }
  focus() { this.doc.activeElement = this; this.doc.emit('focusin', { target: this }); }
}
function setup() {
  const doc = new Document();
  const manager = createDismissibleLayerManager(doc);
  const trigger = new Element(doc, doc.body, { button: true });
  const content = new Element(doc, doc.body);
  const option = new Element(doc, content, { button: true });
  const outside = new Element(doc, doc.body, { button: true });
  const reasons = [];
  const register = (options = {}) => manager.register({ getContent: () => content, getTrigger: () => trigger, onDismiss: reason => reasons.push(reason), ...options });
  return { doc, manager, trigger, content, option, outside, reasons, register };
}

test('outside pointer closes a menu without swallowing its target click or moving focus', () => {
  const { doc, outside, trigger, reasons, register } = setup();
  trigger.focus();
  register();
  const event = doc.emit('pointerdown', { target: outside });
  let action = 0;
  if (!event.defaultPrevented && !event.stopped) { outside.focus(); action++; }
  assert.deepEqual(reasons, ['outside-pointer']);
  assert.equal(action, 1);
  assert.equal(doc.activeElement, outside);
});

test('inside controls and the original trigger remain operable', () => {
  const { doc, option, trigger, reasons, register } = setup();
  register();
  doc.emit('pointerdown', { target: option });
  option.focus();
  doc.emit('pointerdown', { target: trigger });
  assert.deepEqual(reasons, []);
});

test('keyboard focus leaving a floating menu closes it without changing the new focus', () => {
  const { outside, doc, reasons, register } = setup();
  register();
  outside.focus();
  assert.deepEqual(reasons, ['outside-focus']);
  assert.equal(doc.activeElement, outside);
});

test('opening another independent menu closes the previous one, including keyboard openings', () => {
  const { doc, manager, reasons, register } = setup();
  register();
  const second = new Element(doc, doc.body);
  manager.register({ getContent: () => second, getTrigger: () => doc.body, onDismiss: () => {} });
  assert.deepEqual(reasons, ['superseded']);
});

test('Escape closes only the innermost layer and restores its own trigger', () => {
  const { doc, manager, content, option, reasons, register } = setup();
  register({ modal: true });
  const child = new Element(doc, content);
  const childReasons = [];
  manager.register({ getContent: () => child, getTrigger: () => option, onDismiss: reason => childReasons.push(reason) });
  const event = doc.emit('keydown', { key: 'Escape', target: child });
  assert.deepEqual(childReasons, ['escape']);
  assert.deepEqual(reasons, []);
  assert.equal(doc.activeElement, option);
  assert.equal(event.defaultPrevented, true);
  assert.equal(event.stopped, true);
  doc.emit('keydown', { key: 'Escape', target: option });
  assert.deepEqual(reasons, ['escape']);
});

test('Escape used by an IME does not close a panel or cancel Chinese composition', () => {
  const { doc, option, reasons, register } = setup();
  register();
  const composing = doc.emit('keydown', { key: 'Escape', isComposing: true, target: option });
  doc.emit('keydown', { key: 'Escape', keyCode: 229, target: option });
  assert.deepEqual(reasons, []);
  assert.equal(composing.defaultPrevented, false);
});

test('modal autofocus and Tab boundaries keep keyboard focus within the dialog', () => {
  const { doc, content, option, register } = setup();
  const last = new Element(doc, content, { button: true });
  register({ modal: true, autoFocus: true });
  assert.equal(doc.activeElement, option);
  const backward = doc.emit('keydown', { key: 'Tab', shiftKey: true });
  assert.equal(backward.defaultPrevented, true);
  assert.equal(doc.activeElement, last);
  const forward = doc.emit('keydown', { key: 'Tab' });
  assert.equal(forward.defaultPrevented, true);
  assert.equal(doc.activeElement, option);
});

test('modal focus guard rejects background focus without closing or affecting visible controls', () => {
  const { doc, option, outside, reasons, register } = setup();
  register({ modal: true, autoFocus: true });
  outside.focus();
  assert.equal(doc.activeElement, option);
  assert.deepEqual(reasons, []);
});

test('explicit modal close returns focus even when DOM removal already moved focus to body', () => {
  const { doc, trigger, register } = setup();
  trigger.focus();
  const dispose = register({ modal: true, autoFocus: true });
  doc.activeElement = doc.body;
  dispose();
  assert.equal(doc.activeElement, trigger);
});

test('closing by a modal backdrop returns focus and keeps the next pointer action available', () => {
  const { doc, outside, trigger, reasons, register } = setup();
  register({ modal: true, autoFocus: true });
  const event = doc.emit('pointerdown', { target: outside });
  assert.deepEqual(reasons, ['outside-pointer']);
  assert.equal(doc.activeElement, trigger);
  assert.equal(event.defaultPrevented, false);
  outside.focus();
  assert.equal(doc.activeElement, outside);
});

test('disposing a layer removes all handlers and never closes ordinary in-flow disclosures', () => {
  const { doc, content, reasons, register } = setup();
  const sourceDetails = new Element(doc, content); sourceDetails.open = true;
  const dispose = register();
  dispose();
  const event = doc.emit('keydown', { key: 'Escape', target: content });
  doc.emit('pointerdown', { target: doc.body });
  assert.deepEqual(reasons, []);
  assert.equal(event.defaultPrevented, false);
  assert.equal(sourceDetails.open, true);
  assert.equal([...doc.listeners.values()].reduce((sum, set) => sum + set.size, 0), 0);
});

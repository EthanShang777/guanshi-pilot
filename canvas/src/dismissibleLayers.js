const managers = new WeakMap();
const focusableSelector = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex]:not([tabindex="-1"])';

const contains = (element, target) => Boolean(element && target && element.contains(target));
const focus = element => {
  if (element?.isConnected && !element.disabled) element.focus({ preventScroll: true });
};
const focusable = element => [...(element?.querySelectorAll(focusableSelector) || [])].filter(node => !node.closest('[hidden], [inert]') && node.getClientRects().length > 0);

// One coordinator per document keeps transient controls consistent without
// intercepting the outside click that the user actually intended to make.
export function createDismissibleLayerManager(doc) {
  const layers = [];
  let listening = false;
  let redirectingFocus = false;
  const remove = layer => {
    const index = layers.indexOf(layer);
    if (index !== -1) layers.splice(index, 1);
    if (!layers.length && listening) {
      doc.removeEventListener('pointerdown', onPointerDown, true);
      doc.removeEventListener('keydown', onKeyDown, true);
      doc.removeEventListener('focusin', onFocusIn, true);
      listening = false;
    }
  };
  const dismiss = (layer, reason) => {
    if (!layers.includes(layer)) return;
    remove(layer);
    layer.dismissed = true;
    layer.onDismiss(reason);
    if (reason === 'escape' || (layer.modal && reason === 'outside-pointer')) focus(layer.getTrigger());
  };
  function onPointerDown(event) {
    for (const layer of [...layers].reverse()) {
      if (contains(layer.getContent(), event.target) || contains(layer.getTrigger(), event.target)) break;
      dismiss(layer, 'outside-pointer');
    }
  }
  function onFocusIn(event) {
    if (redirectingFocus) return;
    for (const layer of [...layers].reverse()) {
      if (contains(layer.getContent(), event.target) || contains(layer.getTrigger(), event.target)) break;
      if (layer.modal) {
        redirectingFocus = true;
        focus(focusable(layer.getContent())[0] || layer.getContent());
        redirectingFocus = false;
        break;
      }
      dismiss(layer, 'outside-focus');
    }
  }
  function onKeyDown(event) {
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
    const layer = layers.at(-1);
    if (!layer) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      dismiss(layer, 'escape');
      return;
    }
    if (event.key !== 'Tab') return;
    const modal = [...layers].reverse().find(item => item.modal);
    if (!modal) return;
    const elements = focusable(modal.getContent());
    const current = doc.activeElement;
    const first = elements[0], last = elements.at(-1);
    if (!first) { event.preventDefault(); focus(modal.getContent()); }
    else if (event.shiftKey && (current === first || !contains(modal.getContent(), current))) { event.preventDefault(); focus(last); }
    else if (!event.shiftKey && (current === last || !contains(modal.getContent(), current))) { event.preventDefault(); focus(first); }
  }
  return {
    register({ getContent, getTrigger, onDismiss, modal = false, autoFocus = false }) {
      const layer = { getContent, getTrigger, onDismiss, modal, dismissed: false };
      // Keep a containing dialog alive when one of its own menus opens. All
      // unrelated transient controls close, including keyboard-opened menus.
      for (const previous of [...layers].reverse()) {
        if (!contains(previous.getContent(), getContent()) && !contains(previous.getContent(), getTrigger())) dismiss(previous, 'superseded');
      }
      layers.push(layer);
      if (!listening) {
        doc.addEventListener('pointerdown', onPointerDown, true);
        doc.addEventListener('keydown', onKeyDown, true);
        doc.addEventListener('focusin', onFocusIn, true);
        listening = true;
      }
      if (autoFocus && !contains(getContent(), doc.activeElement)) focus(focusable(getContent())[0] || getContent());
      return () => {
        remove(layer);
        // Explicit dialog close buttons return to their opener. An outside
        // pointer action keeps its own focus, and a superseding dialog owns it.
        if (modal && !layer.dismissed && (contains(getContent(), doc.activeElement) || doc.activeElement === doc.body)) focus(getTrigger());
      };
    },
  };
}

export function dismissibleLayerManager(doc) {
  if (!managers.has(doc)) managers.set(doc, createDismissibleLayerManager(doc));
  return managers.get(doc);
}

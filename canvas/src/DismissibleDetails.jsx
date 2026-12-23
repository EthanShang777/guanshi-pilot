import React, { useCallback, useRef, useState } from 'react';
import { useDismissibleLayer } from './useDismissibleLayer.js';

// Only use for floating controls. In-flow evidence, sources and attachments
// deliberately retain their expanded state while the reader works elsewhere.
export default function DismissibleDetails({ ref: forwardedRef, onToggle, children, ...props }) {
  const contentRef = useRef(null);
  const triggerRef = useRef(null);
  const [open, setOpen] = useState(false);
  const attach = useCallback(element => {
    contentRef.current = element;
    triggerRef.current = element?.querySelector('summary') || null;
    if (typeof forwardedRef === 'function') forwardedRef(element);
    else if (forwardedRef) forwardedRef.current = element;
  }, [forwardedRef]);
  useDismissibleLayer({ open, contentRef, triggerRef, onDismiss: () => {
    if (contentRef.current) contentRef.current.open = false;
    setOpen(false);
  } });
  return <details {...props} ref={attach} data-dismissible-layer onToggle={event => {
    if (event.target !== event.currentTarget) return;
    setOpen(event.currentTarget.open);
    onToggle?.(event);
  }}>{children}</details>;
}

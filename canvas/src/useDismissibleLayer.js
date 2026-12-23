import { useEffect, useRef } from 'react';
import { dismissibleLayerManager } from './dismissibleLayers.js';

export function useDismissibleLayer({ open, onDismiss, contentRef, triggerRef, modal = false, autoFocus = false }) {
  const dismissRef = useRef(onDismiss);
  const openingFocus = useRef(null);
  const wasOpen = useRef(false);
  dismissRef.current = onDismiss;
  if (open && !wasOpen.current) openingFocus.current = triggerRef?.current || (typeof document !== 'undefined' ? document.activeElement : null);
  wasOpen.current = open;
  useEffect(() => {
    if (!open || !contentRef.current) return;
    const content = contentRef.current;
    const trigger = triggerRef?.current || openingFocus.current;
    return dismissibleLayerManager(content.ownerDocument).register({
      getContent: () => contentRef.current || content,
      getTrigger: () => triggerRef?.current || trigger,
      onDismiss: reason => dismissRef.current?.(reason),
      modal,
      autoFocus,
    });
  }, [open, contentRef, triggerRef, modal, autoFocus]);
}

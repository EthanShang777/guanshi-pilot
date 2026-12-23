import React, { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';
import { fitStudioLayout, keyboardPaneWidth, layoutPreferences, readLayoutPreferences, resizeStudioPane, saveLayoutPreferences } from './studioLayout.js';
import './studioLayout.css';

const browserStorage = () => { try { return window.localStorage; } catch { return null; } };

export default function StudioLayout({ ref, sidebar, research, children, sidebarOpen, chatOpen, readingFocus }) {
  const bodyRef = useRef(null);
  const dragRef = useRef(null);
  const frameRef = useRef(0);
  const [width, setWidth] = useState(() => window.innerWidth);
  const [preferences, setPreferences] = useState(() => readLayoutPreferences(browserStorage()));
  const [dragging, setDragging] = useState(null);
  const fitted = fitStudioLayout(width, preferences, { sidebarOpen, chatOpen, viewportWidth: window.innerWidth });
  const stateRef = useRef({ preferences, fitted });
  stateRef.current = { preferences, fitted };

  const save = next => {
    const value = saveLayoutPreferences(browserStorage(), next);
    setPreferences(value);
    stateRef.current.preferences = value;
  };
  const stopDrag = (cancel = false) => {
    const drag = dragRef.current;
    if (!drag) return;
    cancelAnimationFrame(frameRef.current);
    frameRef.current = 0;
    dragRef.current = null;
    if (cancel) setPreferences(drag.original);
    else save(drag.next || drag.original);
    if (drag.element.hasPointerCapture?.(drag.pointerId)) drag.element.releasePointerCapture(drag.pointerId);
    setDragging(null);
  };
  const reset = kind => {
    stopDrag(true);
    save(kind ? { ...stateRef.current.preferences, [kind]: null } : layoutPreferences(null));
  };
  useImperativeHandle(ref, () => ({ reset: () => reset() }));

  useLayoutEffect(() => {
    const element = bodyRef.current;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    stopDrag(true);
  }, [width, fitted.desktop, sidebarOpen, chatOpen, readingFocus]);

  useEffect(() => {
    const cancel = () => stopDrag(true);
    const escape = event => {
      if (!dragRef.current || event.key !== 'Escape' || event.isComposing) return;
      event.preventDefault(); event.stopPropagation(); cancel();
    };
    window.addEventListener('blur', cancel);
    window.addEventListener('keydown', escape, true);
    return () => {
      window.removeEventListener('blur', cancel);
      window.removeEventListener('keydown', escape, true);
      cancelAnimationFrame(frameRef.current);
    };
  }, []);

  const startDrag = (event, kind) => {
    if (event.button !== 0 || event.isPrimary === false || dragRef.current || !fitted.desktop || readingFocus) return;
    event.preventDefault(); event.stopPropagation();
    const element = event.currentTarget;
    element.focus({ preventScroll: true });
    element.setPointerCapture(event.pointerId);
    dragRef.current = { kind, pointerId: event.pointerId, element, startX: event.clientX, startWidth: fitted[kind], original: preferences, fitted, next: preferences };
    setDragging(kind);
  };
  const moveDrag = event => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    drag.next = resizeStudioPane(drag.kind, drag.startWidth + event.clientX - drag.startX, drag.original, drag.fitted);
    if (!frameRef.current) frameRef.current = requestAnimationFrame(() => {
      frameRef.current = 0;
      if (dragRef.current) setPreferences(dragRef.current.next);
    });
  };
  const endDrag = event => {
    if (dragRef.current?.pointerId !== event.pointerId) return;
    moveDrag(event);
    stopDrag();
  };
  const separator = kind => {
    const label = kind === 'sidebar' ? '调整画布列表宽度' : '调整研究区宽度';
    return <div className={`studio-splitter ${kind === 'sidebar' ? 'sidebar-splitter' : 'research-splitter'} ${dragging === kind ? 'is-dragging' : ''}`}
      role="separator" tabIndex={readingFocus ? -1 : 0} aria-label={label} aria-orientation="vertical"
      aria-controls={kind === 'sidebar' ? 'board-manager' : 'research-panel'}
      aria-valuemin={Math.round(fitted[`${kind}Min`])} aria-valuemax={Math.round(fitted[`${kind}Max`])} aria-valuenow={Math.round(fitted[kind])} aria-valuetext={`${Math.round(fitted[kind])} 像素`}
      title="拖动调整宽度 · 双击恢复默认 · 方向键微调"
      onPointerDown={event => startDrag(event, kind)} onPointerMove={moveDrag} onPointerUp={endDrag}
      onPointerCancel={() => stopDrag(true)} onLostPointerCapture={() => stopDrag()}
      onDoubleClick={event => { event.preventDefault(); reset(kind); }}
      onKeyDown={event => {
        event.stopPropagation();
        if (event.isComposing || event.metaKey || event.ctrlKey || event.altKey) return;
        if (event.key === 'Enter') { event.preventDefault(); reset(kind); return; }
        const next = keyboardPaneWidth(event.key, fitted[kind], fitted[`${kind}Min`], fitted[`${kind}Max`], event.shiftKey);
        if (next !== null) { event.preventDefault(); save(resizeStudioPane(kind, next, preferences, fitted)); }
      }}><span aria-hidden="true" /></div>;
  };

  return <div ref={bodyRef} className={`studio-body studio-layout ${readingFocus ? 'is-reading-focus' : ''} ${dragging ? 'is-resizing' : ''}`}
    style={{ '--sidebar-width': `${fitted.sidebar}px`, '--research-width': `${fitted.research}px`, '--sidebar-divider': `${fitted.firstDivider}px`, '--research-divider': `${fitted.secondDivider}px` }}>
    {sidebar}
    {fitted.desktop && sidebarOpen && separator('sidebar')}
    {research}
    {fitted.desktop && chatOpen && separator('research')}
    {children}
  </div>;
}

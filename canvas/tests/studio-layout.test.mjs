import test from 'node:test';
import assert from 'node:assert/strict';
import { LAYOUT_STORAGE_KEY, fitStudioLayout, keyboardPaneWidth, layoutPreferences, readLayoutPreferences, resizeStudioPane, saveLayoutPreferences } from '../src/studioLayout.js';

function memoryStorage(initial = null) {
  const entries = new Map(initial === null ? [] : [[LAYOUT_STORAGE_KEY, initial]]);
  return {
    entries,
    getItem(key) { return entries.get(key) ?? null; },
    setItem(key, value) { entries.set(key, value); },
    removeItem(key) { entries.delete(key); },
  };
}

function assertDesktopFits(width, result, { sidebarOpen = true, chatOpen = true } = {}) {
  assert.equal(result.desktop, true);
  assert.equal(result.sidebar + result.research + result.canvas + result.firstDivider + result.secondDivider, width, 'panes and dividers must exactly fill the window');
  assert.ok(result.canvas >= 320, `canvas must remain usable at ${width}px`);
  if (sidebarOpen) assert.ok(result.sidebar >= 180 && result.sidebar <= 360, 'board list remains within its readable width range');
  else assert.equal(result.sidebar, 48, 'collapsed board list uses only its icon rail');
  if (chatOpen) assert.ok(result.research >= 360, 'research composer and text must not be squeezed below their minimum');
  else assert.equal(result.research, 0, 'closed research must not reserve empty space');
  assert.equal(result.firstDivider, sidebarOpen ? 1 : 0);
  assert.equal(result.secondDivider, chatOpen ? 1 : 0);
}

test('desktop pane budgets remain usable at the breakpoint and across wide windows', () => {
  const preferences = [null, Object.freeze({ sidebar: 180, research: 360 }), Object.freeze({ sidebar: 360, research: 8192 }), Object.freeze({ sidebar: 99999, research: -100 })];
  for (const width of [1121, 1122, 1280, 1440, 1920, 2560, 3840]) {
    for (const preference of preferences) {
      for (const sidebarOpen of [false, true]) {
        for (const chatOpen of [false, true]) {
          const options = { sidebarOpen, chatOpen };
          assertDesktopFits(width, fitStudioLayout(width, preference, options), options);
        }
      }
    }
  }
});

test('temporary window constraints and collapsed panes never overwrite preferred widths', () => {
  const storage = memoryStorage();
  const preferences = Object.freeze(saveLayoutPreferences(storage, { sidebar: 320, research: 1100 }));
  const saved = storage.getItem(LAYOUT_STORAGE_KEY);
  const original = fitStudioLayout(1920, preferences);
  assert.equal(original.sidebar, 320);
  assert.equal(original.research, 1100);

  const constrained = fitStudioLayout(1121, preferences);
  assertDesktopFits(1121, constrained);
  assert.ok(constrained.research < original.research);
  fitStudioLayout(900, preferences);
  assert.equal(fitStudioLayout(1920, preferences, { sidebarOpen: false }).sidebar, 48);
  assert.equal(fitStudioLayout(1920, preferences, { chatOpen: false }).research, 0);

  assert.deepEqual(fitStudioLayout(1920, preferences), original);
  assert.equal(storage.getItem(LAYOUT_STORAGE_KEY), saved);
  assert.deepEqual(readLayoutPreferences(storage), preferences);
});

test('narrow screens use the full canvas and disable draggable dividers', () => {
  const preferences = Object.freeze({ sidebar: 300, research: 900 });
  for (const width of [320, 540, 768, 1080, 1120]) {
    for (const sidebarOpen of [false, true]) {
      const layout = fitStudioLayout(width, preferences, { sidebarOpen, chatOpen: true });
      assert.equal(layout.desktop, false);
      assert.equal(layout.sidebar, 0);
      assert.equal(layout.firstDivider + layout.secondDivider, 0);
      assert.equal(layout.canvas, width, 'overlay research must not consume the mobile canvas track');
      assert.deepEqual(resizeStudioPane('sidebar', 360, preferences, layout), preferences);
      assert.deepEqual(resizeStudioPane('research', 500, preferences, layout), preferences);
    }
  }
});

test('dragging either divider to extremes preserves all visible pane minimums', () => {
  for (const width of [1121, 1440, 1920]) {
    for (const initial of [{ sidebar: 220, research: 600 }, { sidebar: 360, research: 8192 }]) {
      const current = Object.freeze(initial);
      const fitted = fitStudioLayout(width, current);
      for (const kind of ['sidebar', 'research']) {
        for (const requested of [-999999, 0, 190.6, 800, 999999]) {
          const next = resizeStudioPane(kind, requested, current, fitted);
          assert.equal(next[kind === 'sidebar' ? 'research' : 'sidebar'], current[kind === 'sidebar' ? 'research' : 'sidebar'], 'dragging one divider must retain the other preferred width');
          assertDesktopFits(width, fitStudioLayout(width, next));
        }
      }
    }
  }
});

test('research can use reclaimed sidebar space without consuming the minimum canvas', () => {
  const current = { sidebar: 320, research: 640 };
  const open = fitStudioLayout(1440, current);
  const collapsed = fitStudioLayout(1440, current, { sidebarOpen: false });
  assert.ok(collapsed.researchMax > open.researchMax);
  const next = resizeStudioPane('research', 9999, current, collapsed);
  const resized = fitStudioLayout(1440, next, { sidebarOpen: false });
  assertDesktopFits(1440, resized, { sidebarOpen: false });
  assert.equal(resized.canvas, 320);
  assert.equal(next.sidebar, current.sidebar);
});

test('invalid drag values are ignored without poisoning the saved layout', () => {
  const current = Object.freeze({ sidebar: 240, research: 600 });
  const fitted = fitStudioLayout(1440, current);
  for (const value of [NaN, Infinity, -Infinity, undefined, null, '700']) {
    assert.deepEqual(resizeStudioPane('sidebar', value, current, fitted), current);
    assert.deepEqual(resizeStudioPane('research', value, current, fitted), current);
  }
});

test('corrupt or inaccessible browser storage falls back to responsive defaults', () => {
  for (const content of ['{', 'null', '[]', '42', '"old setting"', '{"sidebar":"360px","research":1e999}']) {
    assert.deepEqual(readLayoutPreferences(memoryStorage(content)), { sidebar: null, research: null });
  }
  const unavailable = {
    getItem() { throw new Error('Storage denied'); },
    setItem() { throw new Error('Storage full'); },
    removeItem() { throw new Error('Storage denied'); },
  };
  assert.deepEqual(readLayoutPreferences(unavailable), { sidebar: null, research: null });
  assert.deepEqual(saveLayoutPreferences(unavailable, { sidebar: 240, research: 700 }), { sidebar: 240, research: 700 });
  assert.deepEqual(saveLayoutPreferences(unavailable, null), { sidebar: null, research: null });
  assert.deepEqual(readLayoutPreferences(null), { sidebar: null, research: null });
});

test('stored values are bounded and reset can target one pane or the entire layout', () => {
  const storage = memoryStorage('{"sidebar":-9000,"research":999999,"__proto__":{"polluted":true}}');
  const loaded = readLayoutPreferences(storage);
  assert.equal(loaded.sidebar, 180);
  assert.equal(loaded.research, 8192);
  assert.equal(loaded.polluted, undefined);
  assert.deepEqual(Object.keys(loaded).sort(), ['research', 'sidebar']);

  saveLayoutPreferences(storage, { sidebar: 280, research: 700 });
  saveLayoutPreferences(storage, { ...readLayoutPreferences(storage), research: null });
  assert.deepEqual(readLayoutPreferences(storage), { sidebar: 280, research: null });
  const responsive = fitStudioLayout(1440, readLayoutPreferences(storage));
  assert.equal(responsive.sidebar, 280);
  assert.ok(responsive.research >= 420 && responsive.research < 700);
  saveLayoutPreferences(storage, layoutPreferences(null));
  assert.equal(storage.entries.has(LAYOUT_STORAGE_KEY), false);
});

test('keyboard resizing reaches bounds, supports larger Shift steps, and ignores unrelated keys', () => {
  const min = 360, max = 799, middle = 600;
  assert.equal(keyboardPaneWidth('Home', middle, min, max), min);
  assert.equal(keyboardPaneWidth('End', middle, min, max), max);
  assert.equal(keyboardPaneWidth('ArrowLeft', min, min, max), min);
  assert.equal(keyboardPaneWidth('ArrowRight', max, min, max), max);
  assert.equal(keyboardPaneWidth('ArrowRight', max - 1, min, max, true), max);
  assert.equal(keyboardPaneWidth('ArrowLeft', min + 1, min, max, true), min);
  assert.ok(keyboardPaneWidth('ArrowRight', middle, min, max, true) > keyboardPaneWidth('ArrowRight', middle, min, max));
  assert.ok(keyboardPaneWidth('ArrowLeft', middle, min, max, true) < keyboardPaneWidth('ArrowLeft', middle, min, max));
  for (const key of ['Tab', 'Escape', 'Delete', ' ', 'n', 'Enter']) assert.equal(keyboardPaneWidth(key, middle, min, max), null);
});

test('desktop breakpoint follows the page viewport while panels fit inside the site margins', () => {
  const options = { viewportWidth: 1121, sidebarOpen: true, chatOpen: true };
  const layout = fitStudioLayout(1052, { sidebar: 360, research: 740 }, options);
  assertDesktopFits(1052, layout, options);
});

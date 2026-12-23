import test from 'node:test';
import assert from 'node:assert/strict';
import { captureResearchScrollAnchor, isResearchNearBottom, researchAnchorScrollTop } from '../src/researchScrollAnchor.js';

function viewport({ scrollTop = 500, scrollHeight = 1800, height = 300, width = 420, blocks = [] } = {}) {
  const container = {
    scrollTop, scrollHeight, clientHeight: height, clientWidth: width, clientTop: 0,
    getBoundingClientRect: () => ({ top: 60 }),
    querySelectorAll: () => elements,
    contains: element => elements.includes(element),
  };
  const elements = blocks.map(block => ({
    ...block,
    getBoundingClientRect() {
      const top = 60 + this.offsetTop - container.scrollTop;
      return { top, bottom: top + this.height, height: this.height };
    },
  }));
  return { container, elements };
}

test('keeps the first visible paragraph after preceding text becomes shorter', () => {
  const { container, elements } = viewport({ blocks: [{ offsetTop: 200, height: 80 }, { offsetTop: 520, height: 120 }] });
  const anchor = captureResearchScrollAnchor(container);
  assert.equal(anchor.element, elements[1]);
  assert.equal(anchor.offset, 20);
  elements[1].offsetTop = 360;
  assert.equal(researchAnchorScrollTop(container, anchor), 340);
});

test('keeps approximate reading progress inside a paragraph when its line count changes', () => {
  const { container, elements } = viewport({ blocks: [{ offsetTop: 480, height: 200 }] });
  const anchor = captureResearchScrollAnchor(container);
  assert.equal(anchor.progress, .1);
  elements[0].offsetTop = 300;
  elements[0].height = 100;
  assert.equal(researchAnchorScrollTop(container, anchor), 310);
});

test('repeated resizing does not accumulate a drift between paragraph anchors', () => {
  const { container, elements } = viewport({ blocks: [{ offsetTop: 450, height: 200 }] });
  let anchor = captureResearchScrollAnchor(container);
  for (const [offsetTop, height] of [[320, 120], [600, 280], [450, 200]]) {
    Object.assign(elements[0], { offsetTop, height });
    container.scrollTop = researchAnchorScrollTop(container, anchor);
    anchor = captureResearchScrollAnchor(container);
    assert.equal(anchor.element, elements[0]);
    assert.equal(anchor.progress, .25);
  }
  assert.equal(container.scrollTop, 500);
});

test('falls back safely when a rendered block is replaced, and clamps to a shorter document', () => {
  const { container, elements } = viewport({ blocks: [{ offsetTop: 480, height: 200 }] });
  const anchor = captureResearchScrollAnchor(container);
  elements.splice(0);
  container.scrollHeight = 650;
  assert.equal(researchAnchorScrollTop(container, anchor), 350);
});

test('ignores hidden blocks and preserves a valid pixel fallback when no content is visible', () => {
  const { container } = viewport({ blocks: [{ offsetTop: 520, height: 0 }, { offsetTop: 900, height: 80 }] });
  const anchor = captureResearchScrollAnchor(container);
  assert.equal(anchor.element, null);
  assert.equal(researchAnchorScrollTop(container, anchor), 500);
  container.clientWidth = 0;
  assert.equal(captureResearchScrollAnchor(container), null);
});

test('bottom following recognizes short documents and distinguishes a reader higher up', () => {
  const { container } = viewport();
  assert.equal(isResearchNearBottom(container), false);
  container.scrollTop = 1450;
  assert.equal(isResearchNearBottom(container), true);
  container.scrollTop = 0;
  container.scrollHeight = 180;
  assert.equal(isResearchNearBottom(container), true);
});

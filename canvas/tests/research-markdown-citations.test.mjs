import test from 'node:test';
import assert from 'node:assert/strict';
import { ResearchSources, ResearchText, recoverMarkdownCitations, answerCitationContext } from '../core/research-sources.js';
import { researchDocument } from '../src/researchMarkdown.js';

const document = { id: 'source-document', title: '原始材料.pdf', url: 'https://studio.test/api/research/attachments/article-one/content' };
const second = { id: 'source-second', title: '第二份原始材料.pdf', url: 'https://studio.test/api/research/attachments/article-two/content' };
const link = (label = '原始材料', source = document) => `[${label}](${source.url})`;
const flatten = blocks => blocks.flatMap(block => [block, ...flatten(block.children || []), ...flatten(block.items?.flat() || [])]);

test('saved Chinese document links recover known source attribution without rewriting labels or adding duplicate badges', () => {
  const answer = `🔎 价值归属取决于收益权，而不是技术标签。${link('文章一：商业化观点')}\n\n验证成本决定可落地范围。${link('文章二', second)}`;
  const citations = recoverMarkdownCitations(answer, [document, second]);
  assert.equal(citations.length, 2);
  assert.equal(answer.slice(citations[0].startIndex, citations[0].endIndex), link('文章一：商业化观点'));
  assert.deepEqual(citations.map(item => item.sourceId), [document.id, second.id]);
  const nodes = flatten(researchDocument(answer, citations, [document, second]).blocks);
  const links = nodes.filter(node => node.type === 'link');
  assert.equal(links.length, 2);
  assert.deepEqual(links.map(node => node.source.id), [document.id, second.id]);
  assert.equal(links[0].children[0].text, '文章一：商业化观点');
  assert.equal(nodes.filter(node => node.type === 'citations').length, 0, 'the source is merged into each existing link');
  assert.equal(document.title, '原始材料.pdf', 'answer labels never rename a registered source');
});

test('only exact known destinations are recovered; source-looking titles, unsafe URLs and ambiguous IDs do not authorize a source', () => {
  const answer = [
    '[原始材料.pdf](https://unregistered.example/article)',
    `[偷带凭据](https://user:password@studio.test/api/research/attachments/article-one/content)`,
    `[变更查询](${document.url}?different=1)`,
    '[脚本](javascript:alert(1))',
    '[相对路径](/api/research/attachments/article-one/content)',
    link('链接文字不同不影响已登记来源'),
  ].join('\n');
  const citations = recoverMarkdownCitations(answer, [document]);
  assert.equal(citations.length, 1);
  assert.equal(answer.slice(citations[0].startIndex, citations[0].endIndex), link('链接文字不同不影响已登记来源'));
  assert.deepEqual(recoverMarkdownCitations(link(), [document, { ...second, id: document.id }]), []);
});

test('code fences, code spans, escaped syntax, images and undefined references never create document attribution', () => {
  const answer = [
    `\`${link()}\``,
    `\`\`有反引号 \` 和 ${link()}\`\``,
    '```markdown', link(), '```',
    '~~~~', link(), '~~~~',
    `    ${link()}`,
    `\\${link()}`,
    `!${link('只是图片说明')}`,
    '[未定义引用][missing]',
    `[doc]: ${document.url} "${link('定义标题')}"`,
    '',
    `正文中的 ${link('真实引用')}。`,
  ].join('\n');
  const citations = recoverMarkdownCitations(answer, [document]);
  assert.equal(citations.length, 1);
  assert.equal(answer.slice(citations[0].startIndex, citations[0].endIndex), link('真实引用'));
});

test('actual two-article full references recover usage spans and never attribute the definition alone', () => {
  const answer = `第一篇是[《别把 AI4S 做成高端外包》][A]。\n\n核心价值是产业收益权。[第一篇，第 2–3 页][a]\n\n第二篇讨论验证经济学。[第二篇，第 4–7 页][B]\n\n[A]: ${document.url}\n[B]: <${second.url}> "材料原件"`;
  const citations = recoverMarkdownCitations(answer, [document, second]);
  assert.deepEqual(citations.map(item => item.sourceId), [document.id, document.id, second.id]);
  assert.deepEqual(citations.map(item => answer.slice(item.startIndex, item.endIndex)), ['[《别把 AI4S 做成高端外包》][A]', '[第一篇，第 2–3 页][a]', '[第二篇，第 4–7 页][B]']);
  assert.deepEqual(recoverMarkdownCitations(answer, [document, second], citations), citations);
  assert.equal(answerCitationContext(answer, citations[1]).excerpt, '核心价值是产业收益权。[第一篇，第 2–3 页][a]');
  assert.deepEqual(recoverMarkdownCitations(`[A]: ${document.url}`, [document]), []);
});

test('full references reject unknown, conflicting, image and code definitions or uses', () => {
  const answer = [
    '[冲突][A]', `[A]: ${document.url}`, `[a]: ${second.url}`,
    '[未知 URL][B]', '[B]: https://unknown.example/file',
    '[只有代码中有定义][C]', '```markdown', `[C]: ${document.url}`, '```',
    `[D]: ${document.url}`, '![图片][D]', '`[行内代码][D]`', '```', '[代码块][D]', '```',
    '\\[转义][D]', '[真的使用][D]',
  ].join('\n');
  const citations = recoverMarkdownCitations(answer, [document, second]);
  assert.equal(citations.length, 1);
  assert.equal(answer.slice(citations[0].startIndex, citations[0].endIndex), '[真的使用][D]');
});

test('bracketed destinations, URL parentheses and optional titles retain the exact raw answer span', () => {
  const special = { id: 'source-parentheses', title: '验证报告', url: 'https://example.com/report(test)' };
  const examples = [
    `[含括号](${special.url})`,
    `[带标题](<${document.url}> "不要用这个标签覆盖来源标题")`,
    `[嵌套[中文]标签](${document.url} '说明')`,
    `[页面定位](${document.url}#page=3)`,
  ];
  for (const answer of examples) {
    const citations = recoverMarkdownCitations(answer, [document, special]);
    assert.equal(citations.length, 1, answer);
    assert.equal(citations[0].startIndex, 0);
    assert.equal(citations[0].endIndex, answer.length);
  }
});

test('provider offsets stay unchanged and duplicate or overlapping attribution does not multiply references', () => {
  const answer = `正文。${link()}citesource0`;
  const markerStart = answer.indexOf('');
  const provider = { startIndex: markerStart, endIndex: answer.length, sourceId: document.id };
  assert.deepEqual(recoverMarkdownCitations(answer, [document], [provider, provider]), [provider]);
  const linkRange = { startIndex: 3, endIndex: markerStart, sourceId: document.id };
  assert.deepEqual(recoverMarkdownCitations(answer, [document], [linkRange]), [linkRange]);
  const labelRange = { startIndex: 4, endIndex: 8, sourceId: document.id };
  assert.deepEqual(recoverMarkdownCitations(answer, [document], [labelRange]), [labelRange]);
  const repeated = `${link()} 支持第一个判断。\n\n另一个判断。${link('同一来源')}`;
  assert.equal(recoverMarkdownCitations(repeated, [document]).length, 2, 'independent actual references in separate paragraphs remain distinct');
});

test('paragraph excerpts explicitly describe saved-answer context, never source-document quotations', () => {
  const answer = `上一个不相关段落。\n\n本文作者主张验证能力决定转化。\n这个判断有适用条件。${link()}\n\n下一个不相关段落。`;
  const citation = recoverMarkdownCitations(answer, [document])[0];
  const context = answerCitationContext(answer, citation);
  assert.equal(context.excerptKind, 'answer_paragraph');
  assert.equal(context.excerpt, `本文作者主张验证能力决定转化。\n这个判断有适用条件。${link()}`);
  assert.ok(!context.excerpt.includes('不相关'));
  assert.ok(answerCitationContext(answer, citation, 60).excerpt.length <= 60);
  assert.deepEqual(answerCitationContext(answer, { startIndex: -1, endIndex: 4 }), { excerpt: '', excerptKind: 'answer_paragraph' });
});

test('live Markdown snapshots attribute history-known sources only after a complete link and include them without fetching', async t => {
  t.mock.method(globalThis, 'fetch', () => { throw new Error('Markdown attribution must never fetch a URL'); });
  const registry = new ResearchSources();
  const registered = await registry.add(document);
  assert.deepEqual(registry.sources(), [], 'history source is known but not used in this answer yet');
  const text = new ResearchText(registry);
  const prefix = `产业判断。${link().slice(0, -1)}`;
  text.append({ item_id: 'answer', content_index: 0, output_index: 0, type: 'response.output_text.delta', delta: prefix });
  assert.deepEqual(text.citations(), []);
  assert.deepEqual(registry.sources(), []);
  text.append({ item_id: 'answer', content_index: 0, output_index: 0, type: 'response.output_text.delta', delta: ')' });
  const citations = text.citations();
  assert.equal(citations.length, 1);
  assert.equal(citations[0].sourceId, registered.id);
  assert.deepEqual(registry.sources(), [registered]);
  assert.deepEqual(text.citations(), citations, 'repeated stream snapshots are idempotent');
  const recovered = recoverMarkdownCitations(text.answer(), registry.sources(), citations);
  assert.deepEqual(recovered, citations, 'saving and recovering does not double the attribution');
});

test('citation recovery is bounded and rejects malformed saved offsets', () => {
  const answer = Array.from({ length: 200 }, () => link()).join('文字间隔');
  const citations = recoverMarkdownCitations(answer, [document], [
    { startIndex: -1, endIndex: 2, sourceId: document.id },
    { startIndex: 0, endIndex: answer.length + 1, sourceId: document.id },
    { startIndex: 0, endIndex: 1, sourceId: 'not-known' },
  ]);
  assert.equal(citations.length, 160);
  assert.ok(citations.every(item => answer.slice(item.startIndex, item.endIndex) === link()));
});

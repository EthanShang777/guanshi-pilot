import test from 'node:test';
import assert from 'node:assert/strict';
import { researchDocument } from '../src/researchMarkdown.js';
import { citedSourceGroups } from '../src/researchSources.js';

function walk(value, result = []) {
  if (!value || typeof value !== 'object') return result;
  if (value.type) result.push(value);
  for (const child of Object.values(value)) {
    if (Array.isArray(child)) child.forEach(item => walk(item, result));
    else if (child && typeof child === 'object') walk(child, result);
  }
  return result;
}

test('real Astra-style Markdown becomes a scrollable table model with linked citations numbered from first use', () => {
  const retrieved = Array.from({ length: 33 }, (_, index) => ({ id: `retrieved-${index}`, title: `检索参考 ${index}`, url: `https://reference.example/${index}` }));
  const a = { id: 'source-sakana', title: 'Sakana RSI Lab', url: 'https://sakana.ai/rsi-lab/' };
  const b = { id: 'source-paper', title: '原始论文', url: 'https://arxiv.org/abs/2601.00001' };
  const markerA = 'citeturn42search0', markerB = 'citeturn42search1';
  const answer = `🔎 **截至目前**，需要区分研究系统与公司进展。([sakana.ai](https://sakana.ai/rsi-lab/?utm_source=openai)${markerA})\n\n| 公司 | 已公开、可核查的进展 | 与 RSI 的距离 |\n|---|---|---|\n| **Sakana AI** | [RSI Lab](https://sakana.ai/rsi-lab/) | 仍需核查 |\n| 研究团队 | 论文里的实验结果${markerB} | 不等于已商业化 |`;
  const citation = (marker, sourceId) => ({ startIndex: answer.indexOf(marker), endIndex: answer.indexOf(marker) + marker.length, sourceId });
  const citations = [citation(markerB, b.id), citation(markerA, a.id)];
  const document = researchDocument(answer, citations, [...retrieved, a, b]);
  const table = document.blocks.find(block => block.type === 'table');
  assert.ok(table);
  assert.equal(table.header.length, 3);
  assert.equal(table.rows.length, 2);
  assert.equal(table.rows[0][0][0].type, 'strong');
  const introLinks = walk(document.blocks[0]).filter(node => node.type === 'link');
  assert.equal(introLinks.length, 1, 'Markdown URL and its adjacent source marker should share one anchor');
  assert.equal(introLinks[0].source.number, 1);
  assert.equal(introLinks[0].url, a.url);
  assert.equal(walk(document.blocks[0]).filter(node => node.type === 'citations').length, 0);
  assert.equal(walk(table).find(node => node.type === 'citations').sources[0].number, 2);
  assert.deepEqual(document.references.map(source => [source.id, source.number]), [[a.id, 1], [b.id, 2]]);
  assert.deepEqual(citedSourceGroups([...retrieved, a, b], citations, answer).cited, [a, b], 'source-list order must match inline numbers');
  assert.equal(walk(document).filter(node => node.type === 'text').some(node => node.text.includes('|---|') || node.text.includes('')), false);
});

test('a raw citation offset inside a Markdown URL does not break its destination', () => {
  const source = { id: 'source-one', title: '原始发布', url: 'https://sakana.ai/rsi-lab/' };
  const answer = `参见 [原始发布](${source.url})，保留这一判断。`;
  const middle = answer.indexOf('/rsi-lab/');
  const document = researchDocument(answer, [{ sourceId: source.id, startIndex: middle - 3, endIndex: middle }], [source]);
  const link = walk(document).find(node => node.type === 'link');
  assert.equal(link.url, source.url);
  assert.equal(link.source.number, 1);
  assert.equal(link.children[0].text, '原始发布');
  assert.equal(walk(document).filter(node => node.type === 'citations').length, 0);
});

test('Markdown links remain HTTP(S)-only and raw HTML or code never become executable nodes', () => {
  const answer = '<script>alert(1)</script> [脚本](javascript:alert(1)) [数据](data:text/html,evil) [凭据](https://u:p@example.com)\n\n`[代码](https://example.com)`\n\n```html\n<img src=x onerror=alert(1)>\n```';
  const document = researchDocument(answer);
  assert.equal(walk(document).some(node => node.type === 'link'), false);
  assert.ok(walk(document).some(node => node.type === 'text' && node.text.includes('<script>')));
  assert.ok(walk(document).some(node => node.type === 'code' && node.text.includes('onerror')));
  assert.equal(walk(document).some(node => ['html', 'image'].includes(node.type)), false);
  const source = { id: 'code-source', title: '代码来源', url: 'https://example.com/code' };
  const marker = 'citeturn8search0';
  const withFenceCitation = '```js\nconst value = 1;\n```' + marker;
  const start = withFenceCitation.indexOf(marker);
  const fenced = researchDocument(withFenceCitation, [{ startIndex: start, endIndex: start + marker.length, sourceId: source.id }], [source]);
  assert.equal(walk(fenced).find(node => node.type === 'citations').sources[0].id, source.id, 'closing code-fence citations must remain visible');
});

test('escaped pipes and inline code do not split table cells or discard citations', () => {
  const source = { id: 'source-one', title: '来源', url: 'https://example.com/source' };
  const marker = 'citeturn9search3';
  const answer = `| 项目 | 说明 |\n|:---|---:|\n| A\\|B | \`x|y\` 与依据${marker} |`;
  const start = answer.indexOf(marker);
  const document = researchDocument(answer, [{ startIndex: start, endIndex: start + marker.length, sourceId: source.id }], [source]);
  const table = document.blocks[0];
  assert.equal(table.type, 'table');
  assert.deepEqual(table.alignment, ['left', 'right']);
  assert.equal(table.rows[0].length, 2);
  assert.equal(table.rows[0][0][0].text, 'A|B');
  assert.ok(walk(table.rows[0][1]).some(node => node.type === 'code' && node.text === 'x|y'));
  assert.equal(walk(table.rows[0][1]).find(node => node.type === 'citations').sources[0].number, 1);
});

test('two-article reference links render from both legacy and recovered answers without raw definitions or duplicate badges', () => {
  const a = { id: 'article-one', title: '别把 AI4S 做成高端外包.pdf', url: 'https://studio.test/api/research/attachments/a/content' };
  const b = { id: 'article-two', title: 'AI4M 验证经济学.pdf', url: 'https://studio.test/api/research/attachments/b/content' };
  const answer = `先读[《别把 AI4S 做成高端外包》][A]。\n\n收益权决定利润归属。[第一篇，第 2–3 页][A]\n\n验证经济学决定生态位。[第二篇，第 4–7 页][B]\n\n[A]: ${a.url}\n[B]: <${b.url}> "原始附件"`;
  const recovered = ['[《别把 AI4S 做成高端外包》][A]', '[第一篇，第 2–3 页][A]', '[第二篇，第 4–7 页][B]'].map((text, index) => ({ startIndex: answer.indexOf(text), endIndex: answer.indexOf(text) + text.length, sourceId: index === 2 ? b.id : a.id }));
  for (const citations of [[], recovered]) {
    const result = researchDocument(answer, citations, [a, b]);
    const nodes = walk(result), links = nodes.filter(node => node.type === 'link');
    assert.deepEqual(links.map(node => node.children[0].text), ['《别把 AI4S 做成高端外包》', '第一篇，第 2–3 页', '第二篇，第 4–7 页']);
    assert.deepEqual(links.map(node => node.source.number), [1, 1, 2]);
    assert.deepEqual(links.map(node => node.url), [a.url, a.url, b.url]);
    assert.equal(nodes.some(node => node.type === 'text' && /\[A\]:|\[B\]:|\]\[A\]|\]\[B\]/.test(node.text)), false);
    assert.equal(nodes.filter(node => node.type === 'citations').length, 0);
    assert.deepEqual(result.references.map(item => item.id), [a.id, b.id]);
  }
});

test('reference syntax in code or images stays literal and unregistered or ambiguous definitions remain unresolved', () => {
  const known = { id: 'article-one', title: '已登记的附件', url: 'https://studio.test/api/research/attachments/a/content' };
  const answer = `[A]: ${known.url}\n[U]: https://unknown.example/article\n[X]: ${known.url}\n[x]: https://different.example/article\n\n\`[代码][A]\`\n\n![图片][A]\n\n[未登记][U] 与 [歧义][X]\n\n[真实来源][A]\n\n\`\`\`markdown\n[代码块][A]\n\`\`\``;
  const result = researchDocument(answer, [], [known]);
  const nodes = walk(result), links = nodes.filter(node => node.type === 'link');
  assert.equal(links.length, 1);
  assert.equal(links[0].children[0].text, '真实来源');
  assert.equal(links[0].source.title, '已登记的附件');
  assert.ok(nodes.some(node => node.type === 'text' && node.text.includes('[U]:')));
  assert.ok(nodes.some(node => node.type === 'text' && node.text.includes('[X]:')));
  assert.ok(nodes.some(node => node.type === 'text' && node.text.includes('![图片][A]')));
  assert.ok(nodes.some(node => node.type === 'code' && node.text.includes('[代码][A]')));
});

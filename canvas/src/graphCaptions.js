/** Wrap visible relation text without shortening it or changing its meaning. */
export function wrapGraphCaption(value, capacity = 10) {
  const text = String(value ?? '').replace(/\s+/g, ' ').trim();
  if (!text) return [];
  const limit = Number.isFinite(capacity) && capacity > 0 ? capacity : 10;
  const lines = [];
  let line = '', width = 0;
  for (const character of text) {
    const size = character.codePointAt(0) > 255 ? 1 : .56;
    if (line && width + size > limit) {
      lines.push(line.trim());
      line = ''; width = 0;
    }
    if (!line && character === ' ') continue;
    line += character; width += size;
  }
  if (line.trim()) lines.push(line.trim());
  return lines;
}

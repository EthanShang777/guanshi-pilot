const terminalStatuses = new Set(['completed', 'interrupted', 'error']);

function combineById(previous = [], incoming = []) {
  return [...new Map([...previous, ...incoming].map(item => [item.id, item])).values()];
}

function combineCitations(previous = [], incoming = []) {
  return [...new Map([...previous, ...incoming].map(item => [`${item.sourceId}:${item.startIndex}:${item.endIndex}`, item])).values()];
}

/** A delayed history read cannot move a finished request back into generation. */
export function mergeResearchTurns(saved, current, activeId) {
  const turns = new Map(current.map(turn => [turn.id, turn]));
  for (const incoming of saved) {
    const previous = turns.get(incoming.id);
    if (previous && terminalStatuses.has(previous.status) && incoming.status === 'streaming') continue;
    if (previous?.updatedAt && incoming.updatedAt && incoming.updatedAt < previous.updatedAt && terminalStatuses.has(previous.status)) continue;
    if (previous && !terminalStatuses.has(incoming.status) && (activeId === incoming.id || incoming.status === 'streaming')) {
      turns.set(incoming.id, {
        ...incoming,
        // An active SSE connection still owns its text cursor. Advancing it to a
        // newer checkpoint would duplicate the deltas already in transit.
        answer: activeId === incoming.id && previous.status === 'streaming' ? previous.answer || '' : (previous.answer?.length || 0) > (incoming.answer?.length || 0) ? previous.answer : incoming.answer,
        candidates: previous.candidates?.length ? previous.candidates : incoming.candidates,
        ...(previous.graph || incoming.graph ? { graph: previous.graph || incoming.graph } : {}),
        ...(previous.sourceTurnId || incoming.sourceTurnId ? { sourceTurnId: incoming.sourceTurnId || previous.sourceTurnId } : {}),
        ...(previous.attachments || incoming.attachments ? { attachments: incoming.attachments?.length ? incoming.attachments : previous.attachments || [] } : {}),
        ...(previous.sources || incoming.sources ? { sources: combineById(incoming.sources, previous.sources) } : {}),
        ...(previous.citations || incoming.citations ? { citations: combineCitations(incoming.citations, previous.citations) } : {}),
        ...(previous.progress ? { progress: previous.progress } : {}),
        ...(previous.warnings || incoming.warnings ? { warnings: [...new Set([...(incoming.warnings || []), ...(previous.warnings || [])])] } : {}),
        ...(previous.webSearchUsed ? { webSearchUsed: true } : {}),
      });
    } else turns.set(incoming.id, incoming);
  }
  return [...turns.values()].sort((a, b) => String(a.createdAt).localeCompare(String(b.createdAt)));
}

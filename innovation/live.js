// Keep the server-built snapshot usable when the catalog endpoint is unavailable.
async function refreshCatalog(base) {
  const response = await fetch(
    "https://raw.githubusercontent.com/EthanShang777/guanshi-pilot/main/innovation/catalog.json",
    {
      credentials: "omit",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(6500),
    },
  );
  if (!response.ok) throw Error("Catalog unavailable");
  const next = await response.json();
  if (
    next.version !== 1 ||
    !next.updated ||
    next.updated <= base.updated ||
    !next.sources?.CES?.count ||
    !Array.isArray(next.products) ||
    next.products.length < next.sources.CES.count ||
    !next.products.every(
      (p) =>
        /^[a-f0-9]{20}$/.test(p.id) &&
        typeof p.name === "string" &&
        p.signals?.length &&
        p.signals.every(
          (s) =>
            Array.isArray(s.tags) &&
            Array.isArray(s.awards) &&
            typeof s.url === "string",
        ),
    ) ||
    !next.boards?.gh?.length ||
    !next.boards?.ph?.length
  )
    return;
  // A later crawl may append an edition, never roll an embedded archive back.
  const prior = base.features || [],
    editions = next.features || [];
  if (
    !Array.isArray(editions) ||
    editions.length < prior.length ||
    !prior.every(
      (a, i) => a.hash === editions[editions.length - prior.length + i]?.hash,
    ) ||
    !editions.every(
      (a, i) =>
        a &&
        /^\d{4}-\d{2}-\d{2}$/.test(a.day) &&
        (!i || a.day < editions[i - 1].day) &&
        /^[a-f0-9]{64}$/.test(a.hash) &&
        ["title", "lead", "comparison", "analysis", "watch"].every(
          (k) => typeof a.copy?.[k] === "string",
        ) &&
        Array.isArray(a.facts) &&
        a.facts.length > 0 &&
        a.facts.length <= 3 &&
        a.facts.every(
          (f) =>
            typeof f?.name === "string" &&
            typeof f.date === "string" &&
            safeEvidence(f.url) &&
            (!f.via || safeEvidence(f.via)),
        ),
    )
  )
    return;
  function safeEvidence(value) {
    return (
      typeof value === "string" &&
      /^https:\/\/(?:github\.com|www\.(?:producthunt|kickstarter|indiegogo|red-dot)\.(?:com|org)|www\.ces\.tech|ifdesign\.com|kicksonar\.com)\//.test(
        value,
      )
    );
  }
  const index = new Map(base.products.map((p) => [p.id, p]));
  for (const p of next.products) {
    const prev = index.get(p.id);
    if (prev && p.company === prev.company && p.name === prev.name) {
      p.cover = prev.cover;
      p.archive = prev.archive;
    } else {
      delete p.cover;
      delete p.archive;
    }
  }
  next.editorial = base.editorial;
  next.schedule = base.schedule;
  return next;
}

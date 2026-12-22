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

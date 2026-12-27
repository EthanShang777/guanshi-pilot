"use strict";
(() => {
  const icon = (d, w = 18, fill = "none") =>
    '<svg aria-hidden="true" viewBox="0 0 24 24" width="' +
    w +
    '" height="' +
    w +
    '" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="' +
    fill +
    '">' +
    d +
    "</svg>";
  const arr = icon('<path d="M4 12h16m-6-6 6 6-6 6"/>'),
    chev = icon('<path d="m9 5 7 7-7 7"/>'),
    star = icon(
      '<path d="m12 2 3 6.3 7 1-5 5 1.2 7-6.2-3.4-6.2 3.4 1.2-7-5-5 7-1Z"/>',
      14,
    ),
    closeX = icon('<path d="M5 5l14 14M19 5 5 19"/>', 21);
  const logos = {
    g: '<svg aria-hidden="true" width="25" height="25" viewBox="0 0 24 24" fill="currentColor"><path d="M12 .6a11.6 11.6 0 0 0-3.67 22.6c.58.1.79-.25.79-.56v-2.2c-3.23.69-3.91-1.37-3.91-1.37-.53-1.34-1.29-1.7-1.29-1.7-1.05-.72.08-.71.08-.71 1.16.08 1.78 1.19 1.78 1.19 1.04 1.78 2.72 1.27 3.38.97.1-.75.4-1.26.74-1.55-2.57-.3-5.28-1.29-5.28-5.74 0-1.27.46-2.3 1.2-3.12-.12-.3-.52-1.49.12-3.09 0 0 .98-.31 3.2 1.2a11.27 11.27 0 0 1 5.8 0c2.22-1.51 3.2-1.2 3.2-1.2.64 1.6.24 2.79.12 3.09.74.82 1.2 1.85 1.2 3.12 0 4.46-2.72 5.44-5.3 5.73.42.36.79 1.06.79 2.14v3.24c0 .31.22.67.8.56A11.6 11.6 0 0 0 12 .6Z"/></svg>',
    p: '<svg aria-hidden="true" width="25" height="25" viewBox="0 0 24 24"><circle cx="12" cy="12" r="12" fill="#e45b36"/><path d="M9.5 18V7h4.4a3.3 3.3 0 1 1 0 6.6H10" fill="none" stroke="white" stroke-width="2.5"/></svg>',
  };
  function demo(i = 0) {
    return (
      "<h3>试一试 · 研究助手示例</h3><p>任务　整理本周智能硬件新品</p><strong>" +
      (i ? "已改为只看智能戒指" : "正在整理戒指、耳机和鼠标…") +
      "</strong><p>" +
      (i
        ? "网页已同步新的筛选条件，接下来只整理三款戒指。"
        : "任务还没完成，你可以直接缩小范围。") +
      '</p><button data-demo="' +
      (1 - i) +
      '">' +
      (i ? "重置示例" : "改为只看智能戒指") +
      '</button><span class="sub">交互示例，不会发起真实任务</span>'
    );
  }
  const $ = (s) => document.querySelector(s),
    main = $("#main"),
    dialog = $("dialog"),
    q = $("#query"),
    key = "guanshi.innovation.v1",
    labels = [
      "精选",
      "开源趋势",
      "新品日榜",
      "众筹",
      "展会与设计",
      "收藏",
      "全部产品",
    ],
    str = (s) =>
      String(s ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll('"', "&quot;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;"),
    fmt = (n) =>
      Number(n).toLocaleString("zh-CN", { maximumFractionDigits: 0 }),
    md = (s) => s?.slice(5).replace("-", "/") || "",
    deltaDays = (a, b) =>
      Math.round((Date.parse(a) - Date.parse(b)) / 86400000),
    safe = (u) => (/^https:\/\//.test(u || "") ? str(u) : ""),
    ext = (n, u) =>
      safe(u)
        ? '<a target="_blank" rel="noopener noreferrer" href="' +
          safe(u) +
          '">' +
          str(n) +
          " ↗</a>"
        : "",
    openBtn = (id, inner, cls = "") =>
      '<button class="' +
      cls +
      '" data-open="' +
      str(id) +
      '">' +
      inner +
      "</button>",
    move = (i, txt) =>
      '<button data-tab="' +
      i +
      '" class="go">' +
      str(txt) +
      " " +
      arr +
      "</button>",
    bookmarks = () => {
      try {
        return new Set(JSON.parse(localStorage.getItem(key) || "[]"));
      } catch {
        return new Set();
      }
    };
  let saved = bookmarks(),
    storageOK = true,
    stack = [],
    tab = 0,
    limit = 32,
    filter = {},
    period = "gh",
    chosen = {},
    data,
    items,
    byUrl,
    lists,
    interacted = false,
    loaded;
  const ids = {},
    params = new URLSearchParams(location.search);
  q.value = params.get("q") || "";
  if (params.get("source")) filter.source = params.get("source");
  if (q.value || filter.source) tab = 6;
  function save(id, long = false) {
    const yes = saved.has(id);
    return (
      '<button data-save="' +
      str(id) +
      '" class="save" aria-pressed="' +
      yes +
      '" aria-label="' +
      (yes ? "取消收藏" : "收藏") +
      " " +
      str(items.get(id).title) +
      '">' +
      icon(
        '<path d="M6 4q0-1 1-1h10q1 0 1 1v17l-6-4-6 4Z"/>',
        18,
        yes ? "currentColor" : "none",
      ) +
      (long ? (yes ? "已收藏" : "收藏") : "") +
      "</button>"
    );
  }
  function note(p, s) {
    const n = data.editorial[s.url] || data.editorial[p.name];
    return n?.raw === p.name ? n : null;
  }
  function adapt(p) {
    const s = p.signals[0],
      n = note(p, s),
      cn = s.summary?.match(/[一-龥]/g)?.length >= 4;
    const translation=(cn?s.summary:s.zh)||"";
    const broken=/\bOK\b|[一-龥][。，、]?\s*[A-Za-z]+(?: [a-z-]+){3,}|^Generate /i.test(translation);
    const desc=n?.desc||(!broken&&translation)||s.summary||"";
    const title =
      n?.name || (s.source === "GitHub" ? p.name.split("/").pop() : p.name);
    if (n) ids[n.name] = p.id;
    const item = {
      ...p,
      s,
      title,
      desc,
      why: n?.why,
      machine: !n && !cn && !!s.zh && desc===s.zh,
      search: [
        title,
        p.name,
        p.company,
        p.track,
        p.archive?.name,
        desc,
        ...p.signals.flatMap((x) => [x.source, x.summary, x.zh, ...x.tags]),
      ]
        .join(" ")
        .normalize("NFKC")
        .toLowerCase(),
    };
    items.set(p.id, item);
    for (const signal of p.signals) byUrl.set(signal.url, item);
    return item;
  }
  function prepare(d) {
    data = d;
    items = new Map();
    byUrl = new Map();
    for (const p of d.products) adapt(p);
    lists = {};
    for (const [kind, sets] of Object.entries(d.boards)) {
      lists[kind] = sets.map((set) => ({
        ...set,
        kind,
        rows: set.rows.map((r, index) => {
          let p = byUrl.get(r.url);
          if (p?.name !== r.name)
            p = [...items.values()].find(
              (i) =>
                i.name === r.name && i.s.url.startsWith(r.url + "#launch-"),
            );
          const github = ["gh", "week"].includes(kind);
          if (!p || p.name !== r.name) {
            const id = "board-" + encodeURIComponent(r.url + "~" + r.name);
            p =
              items.get(id) ||
              adapt({
                id,
                name: r.name,
                company: "",
                track: github ? "开发工具" : "新品发布",
                signals: [
                  {
                    url: r.url,
                    name: r.name,
                    source: github ? "GitHub" : "Product Hunt",
                    tags: [],
                    awards: [],
                    summary: r.summary || "",
                    seen: set.date,
                  },
                ],
              });
          }
          return { ...r, id: p.id, rank: index + 1 };
        }),
      }));
    }
    $("#count").textContent = "全部产品 · " + items.size;
    $("#date").textContent = md(d.checked) + " 更新　ⓘ";
    $("#date").title = "来源与更新";
    render();
  }
  function pic(p, cls = "", remote = false) {
    const u = p.cover
      ? "data:image/webp;base64," + str(p.cover)
      : remote
        ? safe(p.s.image)
        : "";
    return u
      ? '<img class="' +
          cls +
          '" alt="' +
          str(p.title) +
          '" loading="lazy" src="' +
          u +
          '">'
      : "";
  }
  document.addEventListener(
    "error",
    (e) => {
      if (e.target instanceof HTMLImageElement) e.target.remove();
    },
    true,
  );
  const names = {
    "Red Dot": "红点设计奖",
    iF: "iF 设计奖",
    "GitHub Weekly": "GitHub 周榜",
    "PH Rank": "Product Hunt 榜单",
    "Product Hunt": "Product Hunt 发布订阅",
  };
  const award = (p) =>
    p.s.source === "CES"
      ? "CES 2027 · " +
        (p.s.awards.includes("Best of Innovation") ? "最佳创新奖" : "创新奖")
      : names[p.s.source] || p.s.source;
  const currency = {
    USD: "美元",
    HKD: "港元",
    CAD: "加元",
    EUR: "欧元",
    GBP: "英镑",
    JPY: "日元",
    AUD: "澳元",
    CNY: "元",
  };
  const money = (a, c) => fmt(a) + " " + (currency[c] || c);
  const supporters = (s) =>
    s.backers ??
    Number(
      (s.metric?.match(/([\d,]+) 人支持/)?.[1] || 0)
        .toString()
        .replaceAll(",", ""),
    );
  function fundingMetric(s) {
    const total =
      s.amount != null
        ? money(s.amount, s.currency)
        : s.metric
            ?.split(" · ")[0]
            ?.replace(
              /^(USD|CAD|HKD) (.*)$/,
              (_, v, t) => t + " " + currency[v],
            );
    const past = Object.keys(s.history || {})
      .filter((d) => d < s.seen && deltaDays(s.seen, d) <= 7)
      .sort()[0];
    const diff = past ? s.backers - s.history[past] : null;
    return [
      total,
      s.goal > 0 ? "达成 " + fmt((s.amount / s.goal) * 100) + "%" : "",
      past
        ? deltaDays(s.seen, past) +
          " 天" +
          (diff >= 0 ? "新增 " : "减少 ") +
          fmt(Math.abs(diff)) +
          " 人"
        : "",
    ]
      .filter(Boolean)
      .join(" · ");
  }
  const crowd = (p) => ["Kickstarter", "Indiegogo"].includes(p.s.source);
  const expo = (p) => ["CES", "Red Dot", "iF"].includes(p.s.source);
  function row(p, r = null, set = null, prev = null) {
    const s = p.s,
      rank = r?.rank,
      gh = set?.kind === "gh" || set?.kind === "week";
    let value = "",
      label = "",
      before = "";
    if (r) {
      const prior = prev?.rows.find((x) => x.id === p.id),
        change = prior?.rank - rank;
      const delta =
        prev && gh
          ? '<span class="delta">' +
            (!prior
              ? "入榜"
              : change > 0
                ? "↑" + change
                : change < 0
                  ? "↓" + -change
                  : "–") +
            "</span>"
          : "";
      before =
        '<span class="num ' +
        (rank <= 3 ? "top" : "") +
        '">' +
        rank +
        delta +
        "</span>";
      value = gh
        ? "+" + fmt(r.score) + " " + star
        : fmt(r.score) + (set.kind === "ph" ? " 分" : " 票");
    } else {
      before = pic(p, "mini");
      label = crowd(p)
        ? s.source + " · " + md(s.seen) + "　" + fundingMetric(s)
        : award(p) +
          (p.archive ? " · " + p.archive.name : "") +
          " · " +
          (s.published
            ? md(s.published.slice(0, 10)) + " 发布"
            : md(s.seen) + " 收录");
      if (crowd(p)) value = fmt(supporters(s)) + " 人支持";
    }
    const copy =
      '<div class="copy">' +
      (label ? '<span class="sub">' + str(label) + "</span>" : "") +
      '<div class="between"><b>' +
      str(p.title) +
      '</b><span class="value">' +
      value +
      "</span></div><p>" +
      str(p.desc || p.track) +
      (p.machine ? " <small>· 机译</small>" : "") +
      "</p></div>";
    return (
      '<div class="row">' +
      openBtn(p.id, before + copy, "entry product") +
      save(p.id) +
      "</div>"
    );
  }
  const phKind = () =>
    lists.votes?.[0]?.date > lists.ph?.[0]?.date ? "votes" : "ph";
  function board(g, full = false) {
    const k = g
      ? full
        ? period
        : "gh"
      : full && period === "ph"
        ? "ph"
        : phKind();
    const sets = lists[k] || [],
      set = sets.find((x) => x.date === chosen[k]) || sets[0];
    if (!set) return "<p>暂时没有可用榜单</p>";
    const prev = sets.find(
      (x) => deltaDays(set.date, x.date) === (k === "week" ? 7 : 1),
    );
    const caption = {
      gh: "开源趋势",
      week: "开源周榜",
      ph: "新品日榜",
      votes: "社区票选",
    }[k];
    const title = {
      gh: "趋势页顺序 · 北京时间采集",
      week: "近一周 · 采集日",
      ph: "官方精选日榜 · 太平洋时间",
      votes: "第三方按票数整理 · 非官方排名",
    }[k];
    const metrics = {
      gh: "当日新增星标",
      week: "本周新增星标",
      ph: "平台积分",
      votes: "社区票数",
    }[k];
    const options =
      sets.length > 2
        ? '<select aria-label="' +
          caption +
          '日期" data-day-select="' +
          k +
          '">' +
          sets
            .map(
              (x) =>
                "<option " +
                (x === set ? "selected" : "") +
                ">" +
                str(x.date) +
                "</option>",
            )
            .join("") +
          "</select>"
        : sets
            .map(
              (x) =>
                '<button data-day="' +
                k +
                '" data-date="' +
                str(x.date) +
                '" aria-pressed="' +
                (x === set) +
                '" class="' +
                (x === set ? "active" : "") +
                '">' +
                md(x.date) +
                "</button>",
            )
            .join("");
    const periods = full
      ? g
        ? ["gh", "week"]
        : phKind() === "votes"
          ? ["votes", "ph"]
          : []
      : [];
    const switches = periods.length
      ? '<div class="filters">' +
        periods
          .filter((t) => lists[t]?.length)
          .map(
            (t) =>
              '<button data-period="' +
              t +
              '" class="' +
              (k === t ? "active" : "") +
              '">' +
              { gh: "日榜", week: "周榜", votes: "社区票选", ph: "官方日榜" }[
                t
              ] +
              "</button>",
          )
          .join("") +
        "</div>"
      : "";
    const stale =
      deltaDays(data.checked, set.date) > (k === "week" ? 7 : g ? 0 : 1);
    return (
      '<section class="board ' +
      (full ? "full" : "") +
      '"><div class="heading"><h2>' +
      logos[g ? "g" : "p"] +
      (g ? "GitHub" : "Product Hunt") +
      " <small>" +
      caption +
      '</small></h2><div class="dates">' +
      options +
      "</div></div>" +
      switches +
      '<div class="between hint"><span>' +
      (stale ? "历史快照 · " : "") +
      title +
      "</span><span>" +
      metrics +
      "　　</span></div>" +
      set.rows
        .slice(0, full ? 30 : 5)
        .map((r) => row(items.get(r.id), r, set, prev))
        .join("") +
      '<div class="foot">' +
      (full
        ? "<span>" + str(set.date) + " · " + set.rows.length + " 项</span>"
        : move(g ? 1 : 2, g ? "查看日榜与周榜" : "查看新品榜单")) +
      ext(g ? "GitHub 实时榜" : k === "ph" ? "官方原榜" : "社区出处", set.url) +
      "</div></section>"
    );
  }
  const getName = (n) => items.get(ids[n]);
  const legacy = [
    [
      "rings",
      "智能戒指",
      "同样开口说，戒指替你做什么？",
      ["Aina Ring", "Interface Ring", "WIZPR RING V2"],
    ],
    [
      "voice",
      "语音输入",
      "轻声说话，谁听得清？",
      ["Voicebuds", "WIZPR RING V2", "Relay Q"],
    ],
  ];
  const editions = () => data.features || [];
  const editionId = (a) => "topic-" + a.day;
  const findEdition = (id) => editions().find((a) => editionId(a) === id);
  const classic = (id) =>
    legacy.find(([key, , , products]) => key === id && products.every(getName));
  const archiveLink = () =>
    openBtn("archive", "往期专题 " + chev, "archiveLink");
  const nameOf = (f) =>
    f.source === "GitHub"
      ? f.name.split("/").pop()
      : f.name.split(/[:：]| — /)[0];
  function graphic(a) {
    const rows = a.facts,
      first = rows[0];
    const like =
      rows.length > 1 &&
      rows.every(
        (f) => f.value > 0 && f.label === first.label && f.date === first.date,
      );
    if (like) {
      const max = Math.max(...rows.map((f) => f.value));
      return (
        '<div class="figure multi"><small>' +
        str(first.label) +
        "　·　" +
        md(first.date) +
        "</small>" +
        rows
          .map(
            (f) =>
              '<div class="between"><span>' +
              str(nameOf(f)) +
              "</span><b>" +
              fmt(f.value) +
              '</b></div><i><i style="width:' +
              (100 * f.value) / max +
              '%"></i></i>',
          )
          .join("") +
        "</div>"
      );
    }
    const photo = rows.map((f) => items.get(f.id)).find((p) => p?.cover);
    if (photo) return pic(photo);
    const f = rows.find((r) => r.value > 0);
    return (
      '<div class="figure"><small>' +
      str(f ? f.source + " · " + f.label : a.kind) +
      "</small><strong>" +
      (f ? fmt(f.value) : rows.length + " 条线索") +
      "</strong><small>" +
      str(f ? nameOf(f) : [...new Set(rows.map((x) => x.source))].join(" · ")) +
      "</small></div>"
    );
  }
  function coverStory() {
    const a = editions()[0];
    if (!a && !classic("rings"))
      return openBtn("archive", "浏览专题 " + chev, "feature");
    const card = a
      ? openBtn(
          editionId(a),
          graphic(a) +
            '<span class="kicker">专题　/　' +
            str(a.kind) +
            "　·　" +
            md(a.day) +
            "</span><h2>" +
            str(a.copy.title) +
            "</h2><p>" +
            str(a.copy.lead) +
            '</p><span class="go">阅读专题 ' +
            arr +
            "</span>",
          "feature issue",
        )
      : openBtn(
          "rings",
          pic(getName("Aina Ring")) +
            '<span class="kicker">专题　/　智能穿戴</span><h2>把语音助手戴在手上</h2><p>记会议、控制电脑、输入文字。三款智能戒指，哪种用法能让人少掏一次手机？</p><span class="go">对比三款戒指 ' +
            arr +
            "</span>",
          "feature",
        );
    return '<div class="featureWrap">' + card + archiveLink() + "</div>";
  }
  function archive() {
    const line = (id, day, kind, title) =>
      openBtn(
        id,
        "<small>" +
          str(day) +
          "　·　" +
          str(kind) +
          "</small><b>" +
          str(title) +
          " " +
          chev +
          "</b>",
        "issueLine",
      );
    return (
      '<h2 id="heading">专题归档</h2>' +
      editions()
        .map((a) => line(editionId(a), a.day, a.kind, a.copy.title))
        .join("") +
      legacy
        .filter(([id]) => classic(id))
        .map(([id, kind, title]) => line(id, "创刊专题", kind, title))
        .join("")
    );
  }
  function evidence(f) {
    const p = items.get(f.id);
    const current = p?.signals.some(
      (s) => s.url === f.url && s.name === f.name,
    );
    let metric = f.label + (f.value != null ? " " + fmt(f.value) : "");
    if (f.rank) metric = "日榜第 " + f.rank + " 名　" + metric;
    if (f.previous != null) {
      const delta = f.value - f.previous;
      metric +=
        f.kind === "gh"
          ? "（前一天 " + fmt(f.previous) + "）"
          : "（比 " +
            md(f.since) +
            (delta >= 0 ? " 多 " : " 少 ") +
            fmt(Math.abs(delta)) +
            " 人）";
    }
    const title = current
      ? openBtn(f.id, str(nameOf(f)) + " " + chev, "entry")
      : str(nameOf(f));
    return (
      '<div class="evidence"><b>' +
      title +
      "</b><div>" +
      str(metric) +
      "</div><small>" +
      str(f.date) +
      "　" +
      ext(f.source, f.url) +
      (f.via
        ? "　" +
          ext(f.kind === "crowd" ? "数据来自 Kicksonar" : "查看原榜", f.via)
        : "") +
      "</small></div>"
    );
  }
  function article(a) {
    const c = a.copy;
    return (
      '<div class="kicker">' +
      str(a.kind) +
      "　·　" +
      str(a.day) +
      '</div><h2 id="heading">' +
      str(c.title) +
      '</h2><p class="intro">' +
      str(c.lead) +
      "</p><p>" +
      str(c.comparison) +
      '</p><div class="proof">' +
      a.facts.map(evidence).join("") +
      "</div><h3>为什么值得看</h3><p>" +
      str(c.analysis) +
      "</p><h3>接下来怎么验证</h3><p>" +
      str(c.watch) +
      '</p><div class="issueFoot">据公开资料由 AI 整理与复核，数据截至标注日期。</div>'
    );
  }
  function story() {
    const gh = lists.gh[0],
      prior = lists.gh.find((x) => deltaDays(gh.date, x.date) === 1);
    const leader =
      gh.rows
        .slice(0, 3)
        .find((r) =>
          prior?.rows
            .slice(0, 3)
            .some((x) => x.id === r.id && x.score < r.score),
        ) || gh.rows[0];
    const open = items.get(leader.id),
      before = prior?.rows.find((r) => r.id === leader.id);
    const ph = lists[phKind()][0],
      pick = items.get(ph.rows[0].id);
    const pulse = (p, tag, title, descr) =>
      openBtn(
        p.id,
        '<div><span class="tag">' +
          str(tag) +
          "</span><b>" +
          str(title) +
          "</b><small>" +
          str(descr) +
          "</small></div>" +
          chev,
      );
    const compare = before
      ? "连续两天进入趋势榜，单日新增星标从 " +
        fmt(before.score) +
        (before.score > leader.score ? " 降至 " : " 变为 ") +
        fmt(leader.score) +
        "。"
      : "当日新增 " + fmt(leader.score) + " 星。";
    const secondFeature = coverStory();
    const story2 = pulse(
      pick,
      "新品关注　·　" + md(ph.date),
      pick.title,
      pick.desc || "查看发布信息",
    );
    return (
      '<div class="leads">' +
      secondFeature +
      '<div class="pulse">' +
      pulse(
        open,
        (before ? "连续上榜" : "开源关注") + "　·　" + md(gh.date),
        open.title === "cinetic"
          ? "cinetic 让编程助手剪产品发布片"
          : open.title,
        open.title === "cinetic"
          ? compare
          : (open.desc && open.desc.length<=64 ? open.desc+" " : "") + compare,
      ) +
      story2 +
      "</div></div>"
    );
  }
  const fresh = (a, b) => b.s.seen.localeCompare(a.s.seen);
  const split = (ps) =>
    '<div class="columns">' +
    [ps.slice(0, Math.ceil(ps.length / 2)), ps.slice(Math.ceil(ps.length / 2))]
      .map((group) => "<div>" + group.map((p) => row(p)).join("") + "</div>")
      .join("") +
    "</div>";
  const more = (n) =>
    n > limit ? '<button class="load" data-more>查看更多　↓</button>' : "";
  const all = () => [...items.values()];
  function funding(full) {
    const groups = ["Kickstarter", "Indiegogo"].map((src) => {
      const status = data.sources[src],
        ps = all()
          .filter((p) => p.s.source === src)
          .sort((a, b) => fresh(a, b) || supporters(b.s) - supporters(a.s));
      return { src, ps, status };
    });
    if (!full)
      return (
        '<section class="shelf"><div class="heading"><h2>硬件众筹</h2>' +
        move(3, "查看众筹项目") +
        '</div><div class="columns">' +
        groups
          .map(
            ({ src, ps, status }) =>
              '<div><div class="foot"><b>' +
              src +
              "</b><span>" +
              md(status.asOf) +
              " 快照" +
              (status.ok ? "" : " · 更新中断") +
              "</span></div>" +
              ps
                .slice(0, 2)
                .map((p) => row(p))
                .join("") +
              "</div>",
          )
          .join("") +
        "</div></section>"
      );
    return groups
      .map(
        ({ src, ps, status }) =>
          '<section class="shelf"><div class="heading"><h2>' +
          src +
          '</h2><span class="meta">' +
          md(status.asOf) +
          " 快照 · " +
          ps.length +
          " 项</span></div>" +
          (!status.ok
            ? '<p class="notice">最近更新未成功，以下保留上次记录。当前进展请查看项目原页。</p>'
            : "") +
          split(ps.slice(0, limit)) +
          more(ps.length) +
          "</section>",
      )
      .join("");
  }
  function exhibits(full) {
    const lead = [
      "Galbot ET1",
      "Voicebuds",
      "Morpho",
      "Melt Mouse",
      "Aina Ring",
      "WIZPR RING V2",
      "Relay Q",
      "WiCi One",
    ]
      .map(getName)
      .filter(Boolean);
    const ps = all()
      .filter((p) => p.s.source === "CES" && !lead.includes(p))
      .sort(
        (a, b) =>
          Number(b.s.awards.includes("Best of Innovation")) -
          Number(a.s.awards.includes("Best of Innovation")),
      );
    const cards = [...lead, ...ps].slice(0, full ? limit : 4);
    let html =
      '<section class="shelf"><div class="heading"><h2>CES 2027 创新奖</h2>' +
      (full
        ? '<button class="link" data-filter="CES">按奖项筛选 →</button>'
        : move(4, "查看展会与设计")) +
      '</div><div class="gallery">' +
      cards
        .map(
          (p) =>
            '<div class="tile">' +
            openBtn(
              p.id,
              pic(p, "", true) +
                '<div class="copy"><small>' +
                str(award(p).split(" · ").pop()) +
                str(
                  p.archive
                    ? " · " + p.archive.name
                    : p.signals.length > 1
                      ? " · 另见 Product Hunt"
                      : "",
                ) +
                "</small><b>" +
                str(p.title) +
                "</b><p>" +
                str(p.desc || p.track) +
                (p.machine ? " · 机译" : "") +
                "</p></div>",
            ) +
            save(p.id) +
            "</div>",
        )
        .join("") +
      "</div>" +
      (full ? more(lead.length + ps.length) : "") +
      "</section>";
    if (full)
      for (const src of ["iF", "Red Dot"]) {
        const rows = all().filter((p) => p.s.source === src);
        html +=
          '<section class="shelf"><div class="heading"><h2>' +
          names[src] +
          '</h2><span class="meta">' +
          (data.sources[src].ok ? "作品选读" : "保留上次收录") +
          "</span></div>" +
          split(rows) +
          "</section>";
      }
    return html;
  }
  function select(id, title, options) {
    return (
      '<select aria-label="' +
      title +
      '" data-filterkey="' +
      id +
      '" id="' +
      id +
      '"><option value="">' +
      title +
      "</option>" +
      options
        .map(
          ([v, n]) =>
            '<option value="' +
            str(v) +
            '" ' +
            (v === filter[id] ? "selected" : "") +
            ">" +
            str(n) +
            "</option>",
        )
        .join("") +
      "</select>"
    );
  }
  function directory() {
    const word = q.value.trim().normalize("NFKC").toLowerCase(),
      words = word.split(/\s+/);
    const exact =
      word &&
      all().some(
        (p) => p.name.toLowerCase() === word || p.title.toLowerCase() === word,
      );
    const filtered = all()
      .filter(
        (p) =>
          (tab !== 5 || saved.has(p.id)) &&
          (!filter.track || p.track === filter.track) &&
          (!filter.archive ||
            (filter.archive === "unknown"
              ? !p.archive
              : filter.archive === "linked"
                ? p.archive
                : p.archive?.count)) &&
          p.signals.some(
            (s) =>
              (!filter.source || filter.source === s.source) &&
              (!filter.award || s.awards.includes(filter.award)),
          ) &&
          (exact
            ? p.name.toLowerCase() === word || p.title.toLowerCase() === word
            : words.every((w) => p.search.includes(w))),
      )
      .sort(fresh);
    const toolbar =
      select(
        "source",
        "全部来源",
        Object.keys(data.sources).map((n) => [n, names[n] || n]),
      ) +
      select(
        "track",
        "全部方向",
        [...new Set(all().map((p) => p.track))].map((n) => [n, n]),
      ) +
      select("award", "CES 奖项", [
        ["Best of Innovation", "最佳创新奖"],
        ["Honoree", "创新奖"],
      ]) +
      select("archive", "融资关联", [
        ["linked", "有关联档案"],
        ["funded", "有融资记录"],
        ["unknown", "未匹配档案"],
      ]);
    return (
      '<section class="single"><div class="heading"><h2 id="status">' +
      (tab === 5 ? "我的收藏" : word ? "搜索结果" : "全部产品") +
      " · " +
      filtered.length +
      '</h2><button class="link" id="clear" data-clear>清空筛选</button></div><div class="filters">' +
      toolbar +
      "</div>" +
      (tab === 5
        ? '<p class="sub">' +
          (storageOK
            ? "收藏保存在当前浏览器"
            : "当前浏览器限制存储，收藏仅本次有效") +
          "</p>"
        : "") +
      (filtered.length
        ? filtered
            .slice(0, limit)
            .map((p) => row(p))
            .join("") + more(filtered.length)
        : '<p class="empty">没有匹配的产品</p>') +
      "</section>"
    );
  }
  function render() {
    const pos = $("#tabs").scrollLeft;
    $("#tabs").innerHTML = labels
      .map(
        (v, i) =>
          "<button " +
          (i === 5 ? 'id="saved"' : "") +
          ' class="' +
          (i === tab ? "active" : "") +
          '" data-tab="' +
          i +
          '" aria-pressed="' +
          (i === tab) +
          '">' +
          v +
          (i === 5 && saved.size ? " " + saved.size : "") +
          "</button>",
      )
      .join("");
    $("#tabs").scrollLeft = pos;
    if (tab === 0)
      main.innerHTML =
        story() +
        '<div class="columns">' +
        board(true) +
        board(false) +
        "</div>" +
        funding(false) +
        exhibits(false);
    if (tab === 1) main.innerHTML = board(true, true);
    if (tab === 2) {
      const recent = all()
        .filter((p) => p.s.source === "Product Hunt" && p.s.published)
        .sort((a, b) => b.s.published.localeCompare(a.s.published));
      main.innerHTML =
        board(false, true) +
        '<section class="single"><div class="heading"><h2>最新发布</h2><button data-filter="Product Hunt" class="link">全部发布 →</button></div><div class="sub">按发布订阅时间排列，不计入榜单</div>' +
        recent
          .slice(0, 10)
          .map((p) => row(p))
          .join("") +
        "</section>";
    }
    if (tab === 3) main.innerHTML = funding(true);
    if (tab === 4) main.innerHTML = exhibits(true);
    if (tab >= 5) main.innerHTML = directory();
  }
  function info() {
    return (
      '<h2 id="heading">来源与更新</h2><p class="sub">上次检查 ' +
      str(data.checked) +
      ' · 时间均按北京时间，Product Hunt 官方榜日按太平洋时间。</p><div class="source-list">' +
      Object.entries(data.schedule)
        .map(([job, rule]) => {
          const st = data.jobs?.[job] || data.sources[job] || {},
            label = names[job] || job;
          return (
            '<div><div class="between"><b>' +
            str(label) +
            "</b><span>" +
            str(st.asOf || "暂无成功扫描") +
            "</span></div><small>" +
            str(rule.frequency) +
            (st.ok === false
              ? " · 最近更新中断，保留历史"
              : st.kind === "votes"
                ? " · 当前为社区票选"
                : "") +
            "</small></div>"
          );
        })
        .join("") +
      '</div><h3>怎么看榜单</h3><p>GitHub 按趋势页原顺序显示，箭头与前一个同周期快照比较，入榜指上一期未见。Product Hunt 官方榜显示平台积分，榜单随时间可能调整。官方榜无法读取时单列社区票选或保留旧榜。发布订阅只用于发现新品。</p><h3>众筹与奖项</h3><p>按项目最后观察日显示原币金额及支持人数。支持金额不能直接推导销售收入。CES 按届次核对，红点、iF 为选集。</p><p class="sub">含机译的简介可在详情核对原文。收藏保存在当前浏览器。</p><div class="out">' +
      ext(
        "社区数据 · ViggoZ",
        "https://github.com/ViggoZ/producthunt-daily-hot",
      ) +
      ext(
        "积分说明",
        "https://help.producthunt.com/en/articles/10275873-what-are-points",
      ) +
      "</div>"
    );
  }
  function voice() {
    return (
      '<div class="kicker">专题　/　语音输入</div><h2 id="heading">轻声说话，谁听得清？</h2><p class="intro">耳机适合长时间佩戴，戒指可以随手抬到嘴边，手持麦克风则通过按键明确开始与结束。</p>' +
      ["Voicebuds", "WIZPR RING V2", "Relay Q"]
        .map((n) => row(getName(n)))
        .join("") +
      "<h3>如何比较</h3><p>在同一间办公室里轻声读出一段含有数字和人名的话，比较转写错误、修改耗时，以及旁人能否听清。三款设备的实际表现还需要实测。</p>"
    );
  }
  function rings() {
    return (
      '<div class="kicker">专题　/　智能穿戴</div><h2 id="heading">同样开口说，戒指替你做什么？</h2><p class="intro">Aina 想让人直接操作应用，Interface 侧重随手记录，WIZPR 把重点放在轻量的语音输入上。</p>' +
      ["Aina Ring", "Interface Ring", "WIZPR RING V2"]
        .map((n) => row(getName(n)))
        .join("") +
      "<h3>怎么判断有没有人愿意用？</h3><p>Aina 同时出现在 CES 和 Product Hunt。另一款 Interface Ring 在 2026 年 12 月 18 日已有 7,146 人支持。前者说明产品获得曝光，后者说明有一批人愿意在交付前支持这款产品。</p><h3>下一步看什么</h3><p>交付后，有多少人一周内还会反复用戒指记事？如果每次都要掏出手机校对，戒指节省的操作可能很有限。</p>"
    );
  }
  function detail(p) {
    const s = p.s,
      ag = p.id === ids["AG-UI"],
      lines = [],
      proof = [];
    const primary =
      p.s.source === "GitHub"
        ? "开源项目　/　" + p.name
        : [p.track, p.company].filter(Boolean).join("　/　");
    for (const key of ["gh", "week", "ph", "votes"]) {
      const sets = (lists[key] || []).filter((set) =>
        set.rows.some((r) => r.id === p.id),
      );
      for (const set of sets.slice(0, 2)) {
        const r = set.rows.find((x) => x.id === p.id);
        const type = {
          gh: "开源趋势",
          week: "开源周榜",
          ph: "官方日榜",
          votes: "社区票选",
        }[key];
        const stat =
          key === "gh"
            ? "当日新增 " + fmt(r.score) + " 星"
            : key === "week"
              ? "本周新增 " + fmt(r.score) + " 星"
              : fmt(r.score) + (key === "ph" ? " 分" : " 票");
        lines.push(
          '<div class="stat"><span>' +
            str(set.date) +
            "　" +
            type +
            "第 " +
            r.rank +
            " 名</span><b>" +
            stat +
            "</b></div>",
        );
        if (set === sets[0]) {
          if (r.total)
            lines.push(
              '<span class="sub">' +
                str(r.language) +
                "　累计 " +
                fmt(r.total) +
                " 星</span>",
            );
          if (key === "ph" || key === "votes") proof.push(ext(type, set.url));
        }
      }
      if (key === "gh" && sets.length && sets[0] !== lists.gh[0])
        lines.push(
          '<p class="sub">' +
            md(lists.gh[0].date) +
            " 的趋势页未见该项目。</p>",
        );
    }
    if (crowd(p)) {
      lines.push(
        '<div class="stat"><span>' +
          str(s.seen) +
          " · " +
          fmt(supporters(s)) +
          " 人支持</span><b>" +
          str(fundingMetric(s)) +
          "</b></div>",
      );
      if (s.deadline)
        lines.push(
          '<span class="sub">截至采集时的计划截止日 ' +
            str(s.deadline.slice(0, 10)) +
            "（UTC）</span>",
        );
      if (!data.sources[s.source].ok || data.sources[s.source].asOf !== s.seen)
        lines.push('<p class="sub">历史快照，当前进度请看项目原页。</p>');
    }
    if (expo(p))
      lines.push(
        '<div class="stat"><b>' +
          str(award(p)) +
          "</b><span>" +
          str(s.seen) +
          " 收录核对</span></div>",
      );
    if (s.source === "Product Hunt" && !lines.length)
      lines.push(
        '<p class="sub">' +
          str(s.published?.slice(0, 10) || s.seen) +
          (s.published ? " 发布" : " 收录") +
          "</p>",
      );
    const related = {
      "AG-UI": ["Raycast Agents", "jcode"],
      "Raycast Agents": ["AG-UI", "jcode"],
      cinetic: ["Pitch MCP", "Scenario Skills"],
      "Aina Ring": ["Interface Ring", "WIZPR RING V2"],
      "Galbot ET1": ["Agile ONE"],
      Voicebuds: ["Relay Q", "WIZPR RING V2"],
    }[p.title];
    const a = p.archive;
    const company =
      a && /^[a-f\d]{24}$/.test(a.id)
        ? '<h3>公司与融资</h3><p><a href="company.html?id=' +
          a.id +
          '">' +
          str(a.name) +
          " · 查看档案 ↗</a> " +
          (a.count ? "已收录 " + Number(a.count) + " 笔交易" : "") +
          '</p><p class="sub">' +
          str(
            [
              a.sector,
              a.date,
              a.stage,
              a.amount,
              ...(a.investors || []).slice(0, 3),
            ]
              .filter(Boolean)
              .join(" · "),
          ) +
          "</p>"
        : "";
    return (
      '<span class="sub">' +
      str(primary) +
      '</span><h2 id="heading">' +
      str(p.title) +
      "</h2>" +
      (/^[a-f0-9]{20}$/.test(p.id)?'<nav class="material-tools" aria-label="引用产品"><a href="judgments.html?cite=product:'+p.id+'">引用到判断</a><a href="canvas.html?cite=product:'+p.id+'">加入画布</a></nav>':'') +
      (p.desc
        ? '<p class="intro">' +
          str(p.desc) +
          (p.machine
            ? ' <small class="sub">自动翻译 · 以原文为准</small>'
            : "") +
          "</p>"
        : "") +
      lines.join("") +
      pic(p, "wide", true) +
      (p.why
        ? "<h3>" +
          (ag ? "为什么开发团队会用它" : "观势看点") +
          "</h3><p>" +
          str(p.why) +
          "</p>"
        : "") +
      (ag ? '<div class="demo">' + demo() + "</div>" : "") +
      company +
      '<div class="out">' +
      p.signals
        .map(
          (x) =>
            '<span class="line">' +
            ext(x.source === "GitHub" ? "查看代码" : x.source, x.url) +
            (x.website ? "　" + ext("官网", x.website) : "") +
            "</span>",
        )
        .join("") +
      proof.join("") +
      (ag ? ext("协议文档", "https://docs.ag-ui.com/introduction") : "") +
      "</div>" +
      (s.summary && s.summary !== p.desc
        ? "<details " +
          (!p.desc ? "open" : "") +
          "><summary>原文简介</summary><p>" +
          str(s.summary) +
          "</p></details>"
        : "") +
      (related
        ? "<h3>延伸阅读</h3>" +
          related
            .map(getName)
            .filter(Boolean)
            .map((r) => row(r))
            .join("")
        : "")
    );
  }
  function show(id, push = true) {
    const p = items.get(id);
    const edition = findEdition(id);
    if (!p && !edition && !classic(id) && !["info", "archive"].includes(id))
      return;
    if (push) stack.push({ id, scroll: 0 });
    dialog.innerHTML =
      '<div class="rail between"><button data-back>' +
      (stack.length > 1 ? "← 返回" : "← 发现") +
      '</button><div class="flex">' +
      (p ? save(id, true) : "") +
      '<button data-close aria-label="关闭">' +
      closeX +
      '</button></div></div><div class="content" id="detail">' +
      (p
        ? detail(p)
        : edition
          ? article(edition)
          : id === "archive"
            ? archive()
            : id === "rings"
              ? rings()
              : id === "voice"
                ? voice()
                : info()) +
      "</div>";
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = stack.at(-1)?.scroll || 0;
    dialog.querySelector("[data-close]").focus({ preventScroll: true });
    history.replaceState(
      null,
      "",
      location.pathname +
        location.search +
        (id !== "info" ? "#" + encodeURIComponent(id) : ""),
    );
  }
  dialog.onclose = () => {
    stack = [];
    dialog.replaceChildren();
    if (location.hash)
      history.replaceState(null, "", location.pathname + location.search);
  };
  function go(t) {
    tab = t;
    limit = 32;
    q.value = "";
    filter = {};
    period = "gh";
    render();
    window.scrollTo(0, 0);
    $("#tabs .active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  q.oninput = () => {
    interacted = true;
    limit = 32;
    if (tab !== 5) tab = 6;
    render();
  };
  main.onchange = (e) => {
    const d = e.target.dataset;
    if (d.filterkey) {
      filter[d.filterkey] = e.target.value;
      if (d.filterkey === "source" && filter.source !== "CES")
        filter.award = "";
      if (filter.award) filter.source = "CES";
      limit = 32;
    }
    if (d.daySelect) chosen[d.daySelect] = e.target.value;
    interacted = true;
    render();
  };
  document.addEventListener("click", (e) => {
    if (
      e.target === dialog &&
      e.clientX < dialog.getBoundingClientRect().left
    ) {
      dialog.close();
      return;
    }
    const b = e.target.closest("button");
    if (!b || !data) return;
    interacted = true;
    const d = b.dataset;
    if ("tab" in d) go(+d.tab);
    if ("filter" in d) {
      go(6);
      filter.source = d.filter;
      render();
    }
    if ("clear" in d) go(6);
    if ("period" in d) {
      period = d.period;
      render();
    }
    if ("more" in d) {
      limit += 32;
      render();
    }
    if (d.day) {
      chosen[d.day] = d.date;
      render();
      main
        .querySelector('[data-day="' + d.day + '"][aria-pressed=true]')
        ?.focus({ preventScroll: true });
    }
    if (d.open) {
      if (stack.length) stack.at(-1).scroll = dialog.scrollTop;
      show(d.open);
    }
    if (d.save) {
      const id = d.save;
      if (saved.has(id)) saved.delete(id);
      else saved.add(id);
      try {
        localStorage.setItem(key, JSON.stringify([...saved]));
      } catch {
        storageOK = false;
      }
      render();
      if (dialog.open)
        dialog.querySelectorAll("[data-save]").forEach((btn) => {
          if (btn.dataset.save === id)
            btn.outerHTML = save(id, !!btn.closest(".rail"));
        });
      const target = Array.from(
        (dialog.open ? dialog : main).querySelectorAll("[data-save]"),
      ).find((t) => t.dataset.save === id);
      target?.focus({ preventScroll: true });
    }
    if ("close" in d) dialog.close();
    if ("back" in d) {
      stack.pop();
      if (stack.length) show(stack.at(-1).id, false);
      else dialog.close();
    }
    if ("demo" in d) {
      $(".demo").innerHTML = demo(+d.demo);
      $(".demo button").focus({ preventScroll: true });
    }
    if ("refresh" in d && loaded) {
      prepare(loaded);
      b.remove();
    }
  });
  const base = JSON.parse($("#snapshot").textContent);
  prepare(base);
  function initial() {
    if (!location.hash) return;
    try {
      const id = decodeURIComponent(location.hash.slice(1));
      show(id);
    } catch {}
  }
  initial();
  refreshCatalog(base)
    .then((next) => {
      if (!next) return;
      if (interacted || dialog.open || scrollY > 0) {
        loaded = next;
        $("#date").insertAdjacentHTML(
          "beforebegin",
          '<button class="link" data-refresh>有新内容</button>',
        );
      } else {
        prepare(next);
        initial();
      }
    })
    .catch(() => {
      $("#date").title = "当前展示站内快照，在线目录暂不可用";
    });
})();

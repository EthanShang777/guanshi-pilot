const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME || undefined,
    args: ["--no-sandbox"],
  });
  try {
    const base = process.argv[2] || "http://127.0.0.1:8031/";
    const out = process.env.PICTURES || "/tmp";
    for (const width of [1440, 768, 390, 320]) {
      const page = await browser.newPage({ viewport: { width, height: 980 } });
      page.setDefaultTimeout(5000);
      const errors = [];
      page.on("pageerror", (e) => {
        errors.push(e.message);
        console.error(e.message);
      });
      if (base.startsWith("file:"))
        await page.route(/^https:/, (r) => r.abort());
      const click = (s) => page.locator(s).first().click();
      const check = async () => {
        let w = await page.evaluate(() => [
          document.documentElement.scrollWidth,
          innerWidth,
        ]);
        assert(w[0] <= w[1], JSON.stringify(w));
      };
      const shot = async (name) => {
        await page.waitForTimeout(230);
        await page.screenshot({
          path: out + "/" + name + width + ".png",
          timeout: 9000,
        });
      };
      await page.goto(base + "innovation.html", {
        waitUntil: "domcontentloaded",
        timeout: 60000,
      });
      await page.waitForSelector(".product");
      assert.equal(
        await page.locator("nav a[aria-current]").textContent(),
        "发现",
      );
      await shot("home");
      await check();
      assert.equal(await page.locator(".board .row").count(), 10);
      await click(".pulse button:nth-child(2)");
      await shot("detail");
      if (await page.locator("[data-demo]").count()) {
        await click("[data-demo]");
        assert((await page.locator(".demo").innerText()).includes("已改为"));
      }
      await page.keyboard.press("Escape");
      await click(".feature");
      await shot("topic");
      await check();
      const topicUrl = page.url(),
        title = await page.locator("#heading").textContent();
      if (topicUrl.includes("#topic-")) {
        assert(await page.locator(".evidence a").count());
        assert.equal(
          await page
            .locator("dialog")
            .evaluate((d) => d.scrollWidth <= d.clientWidth),
          true,
        );
      }
      await click("dialog .entry");
      await click("[data-back]");
      await page.keyboard.press("Escape");
      await click(".archiveLink");
      await click(".issueLine");
      assert.equal(await page.locator("#heading").textContent(), title);
      assert.equal(page.url(), topicUrl);
      await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 });
      assert.equal(await page.locator("#heading").textContent(), title);
      await page.keyboard.press("Escape");
      await click('[data-tab="1"]');
      await click('[data-period="week"]');
      await check();
      assert((await page.locator("main").innerText()).includes("本周新增"));
      await click('[data-tab="2"]');
      await check();
      await click('[data-tab="3"]');
      await check();
      if (width === 1440) await shot("crowd");
      await click('[data-tab="4"]');
      await check();
      if (width === 1440) await shot("ces");
      await click('[data-tab="6"]');
      await page.selectOption("#source", "CES");
      await check();
      await page.selectOption("#award", "Best of Innovation");
      assert((await page.locator("main .product").count()) > 0);
      await page.click("#clear");
      await page.fill("#query", "relay q");
      await click(".product");
      assert.equal(await page.locator("#heading").textContent(), "Relay Q");
      assert.equal(
        await page.locator("#detail a").first().getAttribute("href"),
        "https://www.ces.tech/ces-innovation-awards/2027/relay-q/",
      );
      const link = page.url();
      await click(".rail .save");
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => !location.hash);
      await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 });
      await click("#saved");
      assert.equal(await page.locator(".product").count(), 1);
      await page.click("#clear");
      await page.fill("#query", "银河通用");
      await click(".product");
      assert(await page.locator('#detail a[href^="company.html?id="]').count());
      await page.keyboard.press("Escape");
      await page.click("#clear");
      await page.fill("#query", "aina ring");
      assert.equal(await page.locator(".product").count(), 1);
      await click(".product");
      assert.equal(await page.locator("#detail .line").count(), 2);
      await page.keyboard.press("Escape");
      await page.goto(link, { waitUntil: "domcontentloaded", timeout: 60000 });
      await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 });
      assert.equal(await page.locator("#heading").textContent(), "Relay Q");
      assert.deepEqual(errors, []);
      console.log("PASS", width);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});

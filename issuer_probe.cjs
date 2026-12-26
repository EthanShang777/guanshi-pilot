'use strict';
const assert = require('node:assert/strict');

async function checkIssuer(page, visit, probe) {
  assert.match(probe.run, /^[1-9][0-9]*$/);
  assert.notEqual(probe.updated.id, probe.held.id);
  assert(probe.updated.text);
  for (const sample of [probe.updated, probe.held]) {
    assert.match(sample.id, /^[a-f0-9]{24}$/);
    await visit('company.html?id='+sample.id, '.company-heading h1');
    assert.equal(new URL(page.url()).searchParams.get('id'), sample.id, 'Unexpected issuer redirect');
    const revision = await page.locator('meta[name="guanshi-release"]').getAttribute('content');
    assert(revision === probe.run, 'Wrong issuer page version');
    const name = await page.locator('.company-heading h1').textContent();
    assert(name === sample.name, 'Issuer identity changed');
    if (sample.text) {
      const business = page.locator('#business .card-body');
      assert(await business.isVisible(), 'Issuer business text was hidden');
      const body = await business.innerText();
      assert(body.includes(sample.text), 'Issuer business text did not match');
    }
  }
}

module.exports = checkIssuer;

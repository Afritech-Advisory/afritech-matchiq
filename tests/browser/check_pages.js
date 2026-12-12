// Offline and 390 px check for pages that carry the "Find the moment" section.
// node tests/browser/check_pages.js <page.html> [...]   (exit 1 on any failure)
// The network is cut: every request that is not file:, data: or blob: is aborted and counted.
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const pages = process.argv.slice(2);
  const browser = await chromium.launch();
  let failed = 0;
  const out = [];
  for (const p of pages) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
    const outside = [];
    await ctx.route('**/*', r => {
      const u = r.request().url();
      if (/^(file|data|blob):/.test(u)) return r.continue();
      outside.push(u); return r.abort();
    });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.goto('file://' + path.resolve(p), { waitUntil: 'load' });
    // a tabbed dashboard: open the tab that holds the section first
    await page.evaluate(() => {
      const root = document.getElementById('ftm'); const sec = root && root.closest('.section');
      const tab = sec && document.querySelector('[data-tab="' + sec.id + '"]'); if (tab) tab.click();
    });
    await page.waitForTimeout(300);
    const r = await page.evaluate(() => {
      const root = document.getElementById('ftm');
      if (!root) return { ftm: false };
      if (!root.offsetParent) return { ftm: true, hidden: true };
      root.scrollIntoView();
      const before = root.querySelectorAll('.ftm-card').length;
      const chip = root.querySelector('button.chip');
      let after = before;
      if (chip) { chip.click(); after = root.querySelectorAll('.ftm-card').length; chip.click(); }
      const wide = [...root.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > window.innerWidth + 1).length;
      const small = [...root.querySelectorAll('.ftm-read,.ftm-lede')].filter(e => parseFloat(getComputedStyle(e).fontSize) < 16).length;
      return { ftm: true, cards: before, afterChip: after, overflowing: wide, textUnder16: small,
               docWidth: document.documentElement.scrollWidth, lang: document.documentElement.lang,
               count: root.querySelector('.ftm-count').textContent };
    });
    const ok = r.ftm && !r.hidden && r.cards > 0 && r.overflowing === 0 && r.textUnder16 === 0 && errors.length === 0 && outside.length === 0;
    if (!ok) failed++;
    out.push({ page: p, ok, outsideRequests: outside.length, outside: outside.slice(0, 5), errors, ...r });
    if (process.env.SHOT_DIR) {
      const el = await page.$('#ftm');
      if (el) await el.screenshot({ path: path.join(process.env.SHOT_DIR, p.replace(/[\/.]/g, '_') + '.png') });
    }
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(out, null, 1));
  process.exit(failed ? 1 : 0);
})();

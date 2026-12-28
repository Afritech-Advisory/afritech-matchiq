// Coach's measures and the reel, in a real browser with the network cut.
// node tests/browser/check_measures.js <page.html>   (exit 1 on any failure)
// For every number: press it and check the cards on show are exactly its moments. Then play the reel of the
// first measure that has two or more clips and check each clip starts at its own time, in order.
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: process.env.SHOT_DIR ? 2 : 1 });
  const outside = [], errors = [];
  await ctx.route('**/*', r => /^(file|data|blob):/.test(r.request().url()) ? r.continue() : (outside.push(r.request().url()), r.abort()));
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e)));
  await page.goto('file://' + path.resolve(process.argv[2]), { waitUntil: 'load' });
  const numbers = await page.evaluate(() => {
    const M = window.FTM_MOMENTS, out = [];
    document.querySelectorAll('.ftm-m button').forEach(b => {
      const want = window.FTM_MEASURES[b.dataset.m][b.dataset.list];
      b.click();
      const titles = [...document.querySelectorAll('.ftm-card .ftm-title')].map(e => e.textContent);
      out.push({ measure: b.dataset.m, list: b.dataset.list, shown: parseInt(b.textContent.match(/\d+/)[0], 10), opened: titles.length,
        same: JSON.stringify(titles) === JSON.stringify(M.filter(m => want.includes(m.id)).map(m => m.title)) });
      b.click();
    });
    const root = document.getElementById('ftm');
    return { out, all: document.querySelectorAll('.ftm-card').length === M.length,
      wide: [...root.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length,
      small: [...root.querySelectorAll('.ftm-m p:not(.ftm-src)')].filter(e => parseFloat(getComputedStyle(e).fontSize) < 16).length };
  });
  const reel = await page.evaluate(async () => {
    const clip = i => window.FTM_MOMENTS.find(m => m.id === i);
    const key = Object.keys(window.FTM_MEASURES).find(k => window.FTM_MEASURES[k].ids.filter(i => clip(i).clip).length > 1);
    if (!key) return { played: null };
    document.querySelector('.ftm-m button.num[data-m="' + key + '"]').click();
    const box = document.querySelector('.ftm-reel'), seen = [], t0 = Date.now();
    box.querySelector('button').click();
    const v = box.querySelector('video'); v.muted = true;
    v.addEventListener('playing', () => { if (!seen.length || seen[seen.length - 1].id !== box.dataset.now) seen.push({ id: box.dataset.now, at: v.currentTime }); });
    v.play().catch(() => {});
    while (box.dataset.now !== 'end' && Date.now() - t0 < 20000) await new Promise(r => setTimeout(r, 50));
    const want = window.FTM_MOMENTS.filter(m => window.FTM_MEASURES[key].ids.includes(m.id) && m.clip);
    return { played: seen, ended: box.dataset.now === 'end', button: box.querySelector('button').textContent,
      ok: seen.length === want.length && want.every((m, i) => seen[i].id === m.id && Math.abs(seen[i].at - m.clip_start) < 0.6) };
  });
  if (process.env.SHOT_DIR) await (await page.$('#ftm')).screenshot({ path: path.join(process.env.SHOT_DIR, 'measures-390.png') });
  await browser.close();
  const ok = numbers.out.length > 0 && numbers.out.every(n => n.same && n.shown === n.opened) && numbers.all && !numbers.wide && !numbers.small
    && !outside.length && !errors.length && (reel.played === null || (reel.ok && reel.ended));
  console.log(JSON.stringify({ ok, outside, errors, numbers, reel }, null, 1));
  process.exit(ok ? 0 : 1);
})();

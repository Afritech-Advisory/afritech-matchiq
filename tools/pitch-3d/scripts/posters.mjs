// Poster for each 3D page, in each language: a 1280 × 800 render of the page at rest,
// saved as matches/<folder>/poster.png beside the language copy, then made WebP by posters.py.
//   node scripts/posters.mjs   (serve the repository root on http://localhost:8765 first)
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright'); // the machine's Playwright (not a dependency)
import { readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';

const REPO = resolve(import.meta.dirname, '../../..');
const folders = readdirSync('matches').filter((f) => f.endsWith('.json') && !f.endsWith('.i18n.json'))
  .map((f) => JSON.parse(readFileSync(`matches/${f}`, 'utf8')).publish?.folder).filter(Boolean);
const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
for (const folder of folders) for (const lang of ['', 'fr/', 'sw/', 'pt/']) {
  const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
  await p.goto(`http://localhost:8765/${lang}matches/${folder}/3d/`);
  await p.waitForTimeout(2000);
  await p.screenshot({ path: resolve(REPO, `${lang}matches/${folder}/poster.png`) });
  await p.close();
}
await b.close();

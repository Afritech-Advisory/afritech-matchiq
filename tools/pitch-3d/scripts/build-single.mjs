// Builds the 3D pitch page of each match in four languages and puts them on the MatchIQ site.
//   node scripts/build-single.mjs                 every dataset in matches/
//   node scripts/build-single.mjs <slug> [...]    only the named ones
// A dataset's "publish": { "folder": "<YYYY-MM-DD-team-a-team-b-competition>" } names its MatchIQ match folder.
// Output, from the repository root:
//   matches/<folder>/3d/index.html        English
//   fr|sw|pt/matches/<folder>/3d/index.html
// The library page for the match (matches/<folder>/index.html) and the 3D collection
// (data/pitch-3d.json, pitch-3d/) are written by tools/pitch3d_pages.py.
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

const REPO = resolve(import.meta.dirname, '../../..');
const LANGS = ['en', 'fr', 'sw', 'pt'];

const all = readdirSync('matches').filter((f) => f.endsWith('.json') && !f.endsWith('.i18n.json')).map((f) => f.slice(0, -5));
const wanted = process.argv.slice(2);
for (const slug of wanted) if (!all.includes(slug)) throw new Error(`No dataset at matches/${slug}.json`);

for (const slug of wanted.length ? wanted : all) {
  const data = JSON.parse(readFileSync(`matches/${slug}.json`, 'utf8'));
  const folder = data.publish?.folder;
  if (!folder) { console.log(`${slug}: no "publish" folder, built for preview only`); }
  for (const lang of LANGS) {
    execFileSync('npx', ['vite', 'build', '--mode', 'single', '--logLevel', 'warn'], {
      stdio: 'inherit', env: { ...process.env, MATCH: slug, LANG_CODE: lang },
    });
    const html = readFileSync(`dist-single/${slug}/${lang}/index.html`, 'utf8');
    if (/https?:\/\/(fonts\.googleapis|cdn\.|unpkg)/.test(html)) throw new Error(`${slug} ${lang}: the page still loads something from outside`);
    if (!folder) continue;
    const out = resolve(REPO, lang === 'en' ? '' : lang, 'matches', folder, '3d', 'index.html');
    mkdirSync(dirname(out), { recursive: true });
    writeFileSync(out, html);
    console.log(`${out.slice(REPO.length + 1)}  ${(html.length / 1024).toFixed(0)} KB`);
  }
}

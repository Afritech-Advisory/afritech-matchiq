import { existsSync, readFileSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

/** The match to build: a file name in matches/ without .json. Set with MATCH=<slug>. */
const slug = process.env.MATCH ?? 'south-africa-v-kenya';
/** Page language: en, fr, sw or pt. Set with LANG_CODE=<code>. */
const lang = (process.env.LANG_CODE ?? 'en') as 'en' | 'fr' | 'sw' | 'pt';
if (!['en', 'fr', 'sw', 'pt'].includes(lang)) throw new Error(`LANG_CODE must be en, fr, sw or pt, not ${lang}`);

/** Dataset fields that people read. Everything else (ids, codes, numbers, colours) stays as it is. */
const TEXT_KEYS = new Set(['title', 'competition', 'home', 'away', 'window', 'played', 'resultNote', 'kind', 'rights',
  'method', 'name', 'label', 'notes', 'note', 'description']);

/**
 * The dataset in the page's language. Translations live in matches/<slug>.i18n.json as
 * { "fr": { "<English>": "<French>" }, "sw": {...}, "pt": {...} }. A missing one stops the build.
 */
export function localisedDataset(json: string): string {
  const data = JSON.parse(json);
  delete data.publish;
  // Public MatchIQ pages carry no broadcast clip (key-frame rule in the publishing checklist).
  // INCLUDE_CLIP=1 builds a client edition that loads clip.mp4 from beside the page.
  if (process.env.INCLUDE_CLIP !== '1' && data.clip) delete data.clip.src;
  if (lang === 'en') return JSON.stringify(data, null, 1);
  const file = `matches/${slug}.i18n.json`;
  if (!existsSync(file)) throw new Error(`No translations at ${file}`);
  const dict: Record<string, string> = JSON.parse(readFileSync(file, 'utf8'))[lang] ?? {};
  const missing = new Set<string>();
  const tr = (s: string) => {
    if (!/[A-Za-z]{2}/.test(s)) return s;
    if (dict[s] === undefined) { missing.add(s); return s; }
    return dict[s];
  };
  const walk = (o: unknown, key?: string): unknown => {
    if (Array.isArray(o)) return o.map((v) => walk(v, key));
    if (o && typeof o === 'object') return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, walk(v, k)]));
    if (typeof o === 'string' && key && TEXT_KEYS.has(key)) return tr(o);
    return o;
  };
  const out = walk(data);
  if (missing.size) throw new Error(`${missing.size} ${lang} translations missing in ${file}:\n` + [...missing].join('\n'));
  return JSON.stringify(out, null, 1);
}

/** Puts matches/<slug>.json, in the page language, into the tracking-data block and sets the title and description. */
function matchData(): Plugin {
  return {
    name: 'afritech-match-data',
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        const file = `matches/${slug}.json`;
        if (!existsSync(file)) throw new Error(`No dataset at ${file}. Set MATCH to a file name in matches/.`);
        const json = localisedDataset(readFileSync(file, 'utf8'));
        const m = JSON.parse(json).match;
        const esc = (s: string) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
        return html
          .replace('<!--MATCH_TITLE-->', () => esc(m.title))
          .replace('<!--MATCH_DESC-->', () => esc(m.description ?? m.title))
          .replace('<html lang="en">', () => `<html lang="${lang === 'pt' ? 'pt-BR' : lang}">`)
          .replace('<!--MATCH_DATA-->', () => json.replace(/<\/(script)/gi, '<\\/$1'));
      },
    },
  };
}

// `vite build --mode single` produces one standalone index.html per match and language: app code,
// Three.js, styles, Montserrat, the logo, icons and the dataset are all inlined, so the page works offline.
export default defineConfig(({ mode }) => ({
  base: './',
  define: { __LANG__: JSON.stringify(lang) },
  plugins: mode === 'single' ? [matchData(), viteSingleFile()] : [matchData()],
  build: {
    outDir: mode === 'single' ? `dist-single/${slug}/${lang}` : 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 100_000_000,
    chunkSizeWarningLimit: 1500,
  },
}));

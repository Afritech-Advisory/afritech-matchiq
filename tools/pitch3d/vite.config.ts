import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

/** The match to build: a file name in matches/ without .json. Set with MATCH=<slug>. */
const slug = process.env.MATCH ?? 'kenya-u23-v-ivory-coast-u23';
/** Page language: en, fr, sw, pt or hr. Set with LANG_CODE=<code>. */
const lang = (process.env.LANG_CODE ?? 'en') as 'en' | 'fr' | 'sw' | 'pt' | 'hr';
const HTML_LANG = { en: 'en', fr: 'fr', sw: 'sw', pt: 'pt-BR', hr: 'hr' }[lang];
/**
 * public (default): no clip; three key frames per goal from keyframes/<slug>/ are embedded.
 * client: the match clip plays beside the pitch (clip.src next to the page). Client editions are private.
 */
const edition = process.env.EDITION === 'client' ? 'client' : 'public';

/** Dataset fields that carry visible text. */
const TEXT_KEYS = new Set(['title', 'competition', 'played', 'resultNote', 'window', 'kind', 'rights', 'method', 'name', 'label', 'notes', 'note']);

/** Translate the dataset's visible text from i18n/<slug>.json; stop the build on any missing line. */
function translate(data: unknown): unknown {
  if (lang === 'en') return data;
  const file = `i18n/${slug}.json`;
  const table: Record<string, Record<string, string>> = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {};
  const missing = new Set<string>();
  const tr = (s: string) => {
    if (!/[A-Za-z]{2}/.test(s)) return s;
    const hit = table[s]?.[lang];
    if (!hit) missing.add(s);
    return hit ?? s;
  };
  const walk = (o: unknown, key?: string): unknown => {
    if (Array.isArray(o)) return o.map((v) => walk(v, key));
    if (o && typeof o === 'object') return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, walk(v, k)]));
    if (typeof o === 'string' && key && TEXT_KEYS.has(key)) return tr(o);
    return o;
  };
  const out = walk(data);
  if (missing.size) throw new Error(`${missing.size} dataset lines have no ${lang} translation in ${file}:\n${[...missing].join('\n')}`);
  return out;
}

/** Interface lines in index.html, translated from i18n/ui.json. */
function translateHtml(html: string): string {
  if (lang === 'en') return html;
  const ui: Record<string, Record<string, string>> = JSON.parse(readFileSync('i18n/ui.json', 'utf8'));
  const missing: string[] = [];
  const tr = (s: string) => {
    const k = s.replace(/\s+/g, ' ').trim();
    if (!/[A-Za-z]{2}/.test(k) || k.startsWith('<!--')) return s;
    const hit = ui[k]?.[lang];
    if (!hit) { missing.push(k); return s; }
    return s.replace(k, hit);
  };
  const body = html.slice(html.indexOf('<body>'));
  const head = html.slice(0, html.indexOf('<body>'));
  const done = body
    .replace(/(aria-label|placeholder)="([^"]+)"/g, (_, a, v) => `${a}="${tr(v)}"`)
    .replace(/>([^<>]+)</g, (m, text) => (/<\/?script|^\s*$/.test(text) ? m : `>${tr(text)}<`));
  if (missing.length) throw new Error(`index.html lines with no ${lang} translation in i18n/ui.json:\n${[...new Set(missing)].join('\n')}`);
  return head + done;
}

/** Puts the dataset, key frames and language into index.html. */
function matchData(): Plugin {
  return {
    name: 'afritech-match-data',
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        const file = `matches/${slug}.json`;
        if (!existsSync(file)) throw new Error(`No dataset at ${file}. Set MATCH to a file name in matches/.`);
        const data = translate(JSON.parse(readFileSync(file, 'utf8'))) as { match: { title: string }; clip: { src?: string } };
        if (edition === 'public') delete data.clip.src;
        const frames: Record<string, string[]> = {};
        const dir = `keyframes/${slug}`;
        if (edition === 'public' && existsSync(dir)) {
          for (const f of readdirSync(dir).filter((n) => n.endsWith('.jpg')).sort()) {
            const id = f.replace(/-\d\.jpg$/, '');
            (frames[id] ??= []).push(`data:image/jpeg;base64,${readFileSync(`${dir}/${f}`).toString('base64')}`);
          }
        }
        const esc = (s: string) => s.replace(/<\/(script)/gi, '<\\/$1');
        const title = String(data.match.title).replace(/&/g, '&amp;').replace(/</g, '&lt;');
        return translateHtml(html)
          .replace('<!--LANG-->', HTML_LANG)
          .replace('<!--MATCH_TITLE-->', () => title)
          .replace('<!--MATCH_DATA-->', () => esc(JSON.stringify(data, null, 1)))
          .replace('<!--KEY_FRAMES-->', () => esc(JSON.stringify(frames)));
      },
    },
  };
}

// `vite build --mode single` produces one standalone, offline index.html: app code, Three.js, styles,
// Montserrat, icons, the dataset and the key frames are all inlined. Nothing is fetched from the network.
export default defineConfig(({ mode }) => ({
  base: './',
  plugins: mode === 'single' ? [matchData(), viteSingleFile()] : [matchData()],
  build: {
    outDir: mode === 'single' ? `dist-single/${slug}/${edition}/${lang}` : 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
    assetsInlineLimit: 100_000_000,
  },
}));

/**
 * Page language. The build sets <html lang> (en, fr, sw or pt-BR) and translates the dataset text;
 * every interface line in src/ goes through t(), looked up by its exact English wording in i18n/ui.json.
 * scripts/check-i18n.mjs stops the build when a line has no translation.
 */
import UI from '../i18n/ui.json';

export type Lang = 'en' | 'fr' | 'sw' | 'pt';
const html = document.documentElement.lang.toLowerCase();
export const LANG: Lang = html.startsWith('fr') ? 'fr' : html.startsWith('sw') ? 'sw' : html.startsWith('pt') ? 'pt' : 'en';
/** Locale for numbers. */
export const LOCALE = { en: 'en-GB', fr: 'fr-FR', sw: 'sw-KE', pt: 'pt-BR' }[LANG];

const table = UI as Record<string, Partial<Record<Lang, string>>>;

/** Translate an interface line; {name} placeholders are filled from vars. */
export function t(en: string, vars: Record<string, string | number> = {}): string {
  const text = LANG === 'en' ? en : table[en]?.[LANG] ?? en;
  return text.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? `{${k}}`));
}

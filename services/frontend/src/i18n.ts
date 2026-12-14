/**
 * The language of the app.
 *
 * The one place that knows which languages exist, which one this browser
 * uses, and how its texts are loaded. See "Translations" in DEVELOPERS.md.
 *
 * English is written in the code, t('sites.empty.title', 'No sites yet'),
 * and is what shows when a language has no translation for a text. So
 * English loads no file, and a missing translation is never an error.
 *
 * Only the chosen language is loaded, once, before the app itself is
 * imported (main.tsx). A text at module level can therefore call t directly.
 * Changing the language reloads the page.
 */
import i18n, { type PostProcessorModule } from 'i18next';
import { initReactI18next } from 'react-i18next';
import { ENGLISH, LANGUAGES } from './languages';
import { logger } from './utils/logger';

export { ENGLISH, LANGUAGES };

// The copy of the account's choice on this device, so the right file can be
// loaded before anyone is logged in.
const STORAGE_KEY = 'language';

// locales/en is made for translators from the English in the code and is
// never loaded, so it stays out of the build.
const translationFiles = import.meta.glob<{ default: Record<string, unknown> }>([
  './locales/*/translation.json',
  '!./locales/en/translation.json',
]);

// For checking, only in `npm run dev`: localStorage.setItem('fake-language', '1')
// shows every text that goes through t() in brackets and 40% longer. Text
// without brackets was forgotten, and a text that does not fit will not fit in
// German either. The sweep sets it with SWEEP_FAKE_LANGUAGE=1.
const FAKE_LANGUAGE_KEY = 'fake-language';

const fakeLanguage: PostProcessorModule = {
  type: 'postProcessor',
  name: FAKE_LANGUAGE_KEY,
  // A space now and then, so a paragraph can still break over lines
  process: (text: string) => {
    const extra = '~'.repeat(Math.ceil(text.length * 0.4)).replace(/~{8}(?=~)/g, '$& ');
    return `[${text}${extra}]`;
  },
};

const fakeLanguageOn = (): boolean =>
  import.meta.env.DEV && localStorage.getItem(FAKE_LANGUAGE_KEY) === '1';

/**
 * The saved choice, else the browser's language when we have it, else English.
 *
 * A browser names a language in its own way, "zh-CN" where we offer
 * "zh-Hans". So a tag is tried as it is, then as language and script, then
 * as the language alone. Intl knows the script of a tag: simplified for
 * "zh-CN", traditional for "zh-TW", which we do not offer.
 */
function deviceLanguage(): string {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved && saved in LANGUAGES) return saved;
  for (const tag of navigator.languages) {
    const { language, script } = new Intl.Locale(tag).maximize();
    const offered = [tag, `${language}-${script}`, language].find((name) => name in LANGUAGES);
    if (offered) return offered;
  }
  return ENGLISH;
}

/** Load the language of this device. Call once, before the app is imported. */
export async function initI18n(): Promise<void> {
  const language = deviceLanguage();
  const resources: Record<string, { translation: Record<string, unknown> }> = {};
  const load = translationFiles[`./locales/${language}/translation.json`];
  if (load) {
    try {
      resources[language] = { translation: (await load()).default };
    } catch (error) {
      // The file could not be fetched. English is better than no app.
      logger.error('Could not load the translations', { language, error: String(error) });
    }
  }
  await i18n.use(initReactI18next).use(fakeLanguage).init({
    lng: language,
    resources,
    // No second language to look in. A missing or empty translation shows
    // the English text that is written in the call.
    fallbackLng: false,
    returnEmptyString: false,
    postProcess: fakeLanguageOn() ? [FAKE_LANGUAGE_KEY] : false,
    // React escapes what it renders
    interpolation: { escapeValue: false },
  });
  document.documentElement.lang = language;
}

/** The language the app is shown in. */
export const currentLanguage = (): string => i18n.language;

/** Use another language on this device. Reloads the page. */
export function switchLanguage(language: string): void {
  localStorage.setItem(STORAGE_KEY, language);
  window.location.reload();
}

/**
 * Whether the account asks for another language than the app is shown in. A
 * language this version of the app does not know is left alone, so an old tab
 * cannot reload forever.
 */
export const languageDiffers = (language: string): boolean =>
  language !== currentLanguage() && language in LANGUAGES;

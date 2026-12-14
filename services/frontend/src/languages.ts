/**
 * The languages a user can pick, as BCP 47 tags, each in its own name.
 *
 * A file of its own without imports, so the app (i18n.ts) and the tool that
 * collects the texts (i18next.config.ts) read the same list. A new language
 * is a line here and a line in shared/shared/i18n.py.
 */
export const ENGLISH = 'en';

export const LANGUAGES: Record<string, string> = {
  en: 'English',
  nl: 'Nederlands',
  es: 'Español',
  fr: 'Français',
  de: 'Deutsch',
  ja: '日本語',
  'zh-Hans': '简体中文',
  'pt-BR': 'Português (Brasil)',
};

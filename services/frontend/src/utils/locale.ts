/**
 * The locale every date and number on the screen is formatted in, for Intl.
 *
 * The one place that decides it, so never pass a locale of your own to Intl
 * or toLocaleString.
 *
 * One rule: the language is the user's choice (i18n.ts), the region is the
 * device's. A Dutch laptop showing the app in English gets "en-NL": English
 * month names, but day before month, a 24 hour clock and 1.234,5, as the rest
 * of that laptop writes them. A British browser showing English stays
 * British. A language the browser has no formats for is written as English.
 */
import { currentLanguage, ENGLISH } from '../i18n';

function browserKnows(language: string): boolean {
  try {
    return Intl.DateTimeFormat.supportedLocalesOf(language).length > 0;
  } catch {
    return false; // not a valid tag for Intl, such as "x-noongar"
  }
}

function resolveLocale(): string {
  const language = browserKnows(currentLanguage()) ? currentLanguage() : ENGLISH;
  const region = new Intl.Locale(navigator.language).region;
  return new Intl.Locale(language, { region }).toString();
}

let locale: string | undefined;

// Worked out once: the language only changes with a page reload.
export const formatLocale = (): string => (locale ??= resolveLocale());

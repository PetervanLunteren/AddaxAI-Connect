/**
 * The language every date and number on the screen is formatted in, for Intl.
 *
 * The one place that decides it. undefined means the language of the browser.
 * When the app gets languages this becomes the choice of the user, so never
 * pass a locale of your own to Intl or toLocaleString.
 */
export const formatLocale = (): string | undefined => undefined;

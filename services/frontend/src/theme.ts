/**
 * The look of the app: light, dark, or what the device uses.
 *
 * The choice is kept per device, because the pages before the login show it
 * too. public/theme.js reads it before the page is drawn and puts the `dark`
 * class on <html>. The colours themselves are the two token blocks in
 * styles/index.css.
 *
 * Changing the look reloads the page, like changing the language. Charts and
 * maps read their colours once (lib/colors.ts), so a reload draws them right
 * without every chart having to listen for a change.
 */

export type Theme = 'system' | 'light' | 'dark';

// The same key as in public/theme.js
const STORAGE_KEY = 'theme';

/** What this device chose. No choice means the device's own setting. */
export function savedTheme(): Theme {
  const saved = localStorage.getItem(STORAGE_KEY);
  return saved === 'light' || saved === 'dark' ? saved : 'system';
}

/** Use another look on this device. Reloads the page. */
export function switchTheme(theme: Theme): void {
  if (theme === 'system') localStorage.removeItem(STORAGE_KEY);
  else localStorage.setItem(STORAGE_KEY, theme);
  window.location.reload();
}

/** Whether the page is drawn dark. For what a token cannot do: a file to
 *  pick, such as the logo or the map style. */
export const isDark = (): boolean => document.documentElement.classList.contains('dark');

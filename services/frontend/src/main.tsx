/**
 * Main entry point
 *
 * Loads the language, then the app (render.tsx). The language is loaded
 * before the app is imported, not only before it is rendered: texts at module
 * level (column lists, option lists) call t when their file is evaluated, and
 * a normal import would evaluate them before the language is there.
 */

// Clean up old PWA service worker for existing users (can be removed after a few months)
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.getRegistrations().then(registrations => {
    registrations.forEach(r => r.unregister());
  });
}

import { initI18n } from './i18n';
import { logUnhandledError, logUnhandledRejection } from './utils/logger';

// Set up global error handlers
window.addEventListener('error', (event) => {
  logUnhandledError(event.error || event);
});

window.addEventListener('unhandledrejection', (event) => {
  logUnhandledRejection(event);
});

// A deploy replaces the content-hashed chunks, so a tab that was open before it
// asks for a lazy chunk that is no longer there, gets a 404, and the whole app
// dies on the error screen. Vite fires this event for exactly that case, and a
// reload picks up the new index.html with the new chunk names.
//
// Once per tab, on purpose. If the chunk is genuinely missing rather than
// renamed, the second attempt has to fail visibly instead of reloading forever.
//
// Claim the attempt before preventDefault: if storage throws, Vite still
// rethrows and the user gets the error screen, instead of the failure being
// swallowed into a map that never appears.
const CHUNK_RELOAD_KEY = 'chunk-reload-attempted';

window.addEventListener('vite:preloadError', (event) => {
  if (sessionStorage.getItem(CHUNK_RELOAD_KEY)) return;
  sessionStorage.setItem(CHUNK_RELOAD_KEY, '1');
  event.preventDefault();
  window.location.reload();
});

initI18n().then(() => import('./render'));

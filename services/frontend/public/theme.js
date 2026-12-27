// Light or dark, decided before the page is drawn, so a dark start never
// flashes white. Loaded by index.html ahead of the app. A file and not a
// script written in index.html: the server only runs scripts from its own
// files (Content-Security-Policy in nginx.conf).
//
// The one place that decides. The app reads the answer back from the class
// (isDark in src/theme.ts), and src/theme.ts writes the same 'theme' key.
(function () {
  var dark = false;
  try {
    var saved = localStorage.getItem('theme');
    dark = saved === 'dark'
      || (saved !== 'light' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  } catch (e) {
    // No storage, so the light look
  }
  document.documentElement.classList.toggle('dark', dark);
  // The stylesheet comes with the app, a moment later. Until then the
  // browser paints its own page, and this makes that one dark too.
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
})();

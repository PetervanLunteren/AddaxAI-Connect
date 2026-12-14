/**
 * Renders the app. Imported by main.tsx once the language is loaded.
 */
import React from 'react';
import ReactDOM from 'react-dom/client';
import { polyfillCountryFlagEmojis } from 'country-flag-emoji-polyfill';
import { QueryClientProvider } from '@tanstack/react-query';
import { defaults as chartDefaults } from 'chart.js';
import App from './App';
// react-day-picker's default stylesheet must load before our index.css
// so the brand-teal `--rdp-*` overrides in index.css win the cascade.
import 'react-day-picker/style.css';
import './styles/index.css';
import { queryClient } from './lib/query-client';
import { formatLocale } from './utils/locale';

// The numbers on the axes of every chart, in the language of the app
chartDefaults.locale = formatLocale();

// Windows has no flag glyphs, so flag emojis show as letter pairs there. On
// those platforms the polyfill registers a flags-only Twemoji font, served
// from our own public folder so it also works offline. The font name is the
// first entry of the body font stack in styles/index.css; without that the
// polyfill registers the font but nothing uses it. Same setup as AddaxAI.
polyfillCountryFlagEmojis('Twemoji Country Flags', '/TwemojiCountryFlags.woff2'); // eslint-disable-line i18next/no-literal-string

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </React.StrictMode>
);

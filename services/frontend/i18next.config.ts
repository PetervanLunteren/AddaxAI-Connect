// Settings of i18next-cli, the tool that collects the texts from the code
// into src/locales/. Only scripts/update-translation-files.sh runs it, see
// "Translations" in DEVELOPERS.md.
import { defineConfig } from 'i18next-cli';
import { LANGUAGES } from './src/languages';

export default defineConfig({
  locales: Object.keys(LANGUAGES),
  extract: {
    input: ['src/**/*.{ts,tsx}'],
    output: 'src/locales/{{language}}/{{namespace}}.json',
  },
});

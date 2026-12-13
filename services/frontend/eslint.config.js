// One rule: text for people goes through the translate function.
//
// The rule is on for the files that are converted, listed below. Add a folder
// here when its texts are done. See "Translations" in DEVELOPERS.md.
import tsParser from '@typescript-eslint/parser';
import i18next from 'eslint-plugin-i18next';

// The code has "eslint-disable-next-line react-hooks/exhaustive-deps" comments
// from before there was an ESLint here. ESLint refuses a comment that names a
// rule it does not know, so the name is declared with a rule that checks
// nothing. The comments stay as notes for the reader.
const reactHooksNames = { rules: { 'exhaustive-deps': { create: () => ({}) } } };

export default [
  // The react-hooks comments never match a report, see above
  { linterOptions: { reportUnusedDisableDirectives: 'off' } },
  {
    files: [
      'src/pages/SitesPage.tsx',
      'src/components/sites/**/*.{ts,tsx}',
      'src/components/SiteDetailSheet.tsx',
      'src/components/SiteGroupsModal.tsx',
      'src/components/ui/**/*.{ts,tsx}',
      'src/components/layout/**/*.{ts,tsx}',
      'src/components/BulkEditDialogs.tsx',
      'src/components/DeleteImpactList.tsx',
      'src/components/TagInput.tsx',
      'src/components/map/MapSelectDialog.tsx',
    ],
    languageOptions: {
      parser: tsParser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: { i18next, 'react-hooks': reactHooksNames },
    rules: {
      'i18next/no-literal-string': ['error', {
        // Every string, not only the text between tags: toasts, labels in
        // objects and template strings are text for people too.
        mode: 'all',
        'should-validate-template': true,
        words: {
          exclude: [
            // One word that starts with a small letter or a digit is code,
            // such as 'map', 'site-tags' or 'max-w-xs'. Text for people
            // starts with a capital or has more than one word.
            '[a-z0-9][A-Za-z0-9_./:-]*',
            // A path or a file extension, such as '/projects/4/sites' or '.csv'
            '[./].*',
            // No letters at all
            '[^A-Za-z]*',
            // A colour from the theme, such as '1px solid hsl(var(--border))'
            '.*hsl\\(var\\(--.*',
            // Names that are never translated, see glossary.csv
            'AddaxAI Connect|EarthRanger|Sensing Clues|WildlifeNL',
          ],
        },
        // cn and cva take class names, the console is for developers
        callees: { exclude: ['t', 'cn', 'cva', 'navigate', 'console\\..*'] },
      }],
    },
  },
];

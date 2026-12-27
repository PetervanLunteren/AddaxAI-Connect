// Two rules: text for people goes through the translate function, and a
// colour comes from a token.
//
// See "Translations" in DEVELOPERS.md and "Colours" in FRONTEND_CONVENTIONS.md.
import tsParser from '@typescript-eslint/parser';
import i18next from 'eslint-plugin-i18next';

// The code has "eslint-disable-next-line react-hooks/exhaustive-deps" comments
// from before there was an ESLint here. ESLint refuses a comment that names a
// rule it does not know, so the name is declared with a rule that checks
// nothing. The comments stay as notes for the reader.
const reactHooksNames = { rules: { 'exhaustive-deps': { create: () => ({}) } } };

// The plugin skips three places on purpose: a constant in capitals, such as
// STATUS_LABELS, the event handlers of a plain HTML element, and a default
// value, such as ({ label = 'Confirm' }). This finds the text in those: a word with a capital, or two words, not inside t() and not
// in a comparison (e.key === 'Enter').
const TEXT = '/^[A-Z][a-z]+$|[A-Za-z,.]+ [A-Za-z]+/';
const IN_T = ':not(CallExpression[callee.name="t"], Property[key.name=/^defaultValue/], BinaryExpression[operator="==="])';
const textThePluginSkips = [
  'VariableDeclarator[id.name=/^[A-Z][A-Z0-9_]*$/]',
  'AssignmentPattern',
  'JSXOpeningElement[name.name=/^[a-z]/] > JSXAttribute[name.name=/^(on[A-Z]|label$)/]',
].flatMap((place) => [`Literal[value=${TEXT}]`, `TemplateElement[value.raw=${TEXT}]`].flatMap((text) => [
  { selector: `${place} > ${text}`, message: 'Text for people goes through t()' },
  { selector: `${place} ${IN_T} > ${text}`, message: 'Text for people goes through t()' },
]));

// A Tailwind class that names a colour itself, such as text-gray-500 or
// bg-white, looks right in one look and wrong in the other. White and black
// with nothing after them stay allowed for text and shades on a photo.
const PALETTE = 'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose';
const RAW_COLOUR = `/\\b[a-z]+-(${PALETTE})-[0-9]|\\bbg-white(\\s|$)/`;
// White text on the brand colour cannot be read in the dark look, where the
// brand colour is light.
const WHITE_ON_PRIMARY = '/\\bbg-primary( .*)? text-white\\b|\\btext-white( .*)? bg-primary( |$)/';
const colourRules = [
  [RAW_COLOUR, 'Use a colour token, such as bg-card or text-muted-foreground'],
  [WHITE_ON_PRIMARY, 'Text on bg-primary is text-primary-foreground'],
].flatMap(([pattern, message]) => [`Literal[value=${pattern}]`, `TemplateElement[value.raw=${pattern}]`].map((selector) => ({ selector, message })));

export default [
  // The react-hooks comments never match a report, see above
  { linterOptions: { reportUnusedDisableDirectives: 'off' } },
  {
    files: ['src/**/*.{ts,tsx}'],
    ignores: [
      // No text for people, or a language in its own name
      'src/i18n.ts',
      'src/languages.ts',
      'src/geodata/**',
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
            // A colour code, and one word in capitals such as 'POST' or 'UTC'
            '#[0-9a-fA-F]+',
            '[A-Z]+',
            // Names that are never translated, see the glossary
            'AddaxAI Connect|EarthRanger|Sensing Clues|WildlifeNL',
          ],
        },
        // cn and cva take class names, the console, the log and a thrown
        // Error are for developers
        callees: { exclude: ['t', 'cn', 'cva', 'navigate', 'console\\..*', 'logger\\..*', 'Error'] },
      }],
      'no-restricted-syntax': ['error', ...textThePluginSkips, ...colourRules],
    },
  },
];

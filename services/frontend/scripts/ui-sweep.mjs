// UI sweep: screenshot every page at phone, tablet, and desktop widths.
//
// Logs in with a test account, visits every route, and writes screenshots
// plus a report with console errors and horizontal-overflow flags. Used to
// verify responsive behaviour after UI changes. See "Frontend UI development
// loop" in DEVELOPERS.md.
//
// Usage:
//   npm run sweep
//
// Needs in services/frontend/.env.local (or as env vars):
//   SWEEP_EMAIL       login email of the test account
//   SWEEP_PASSWORD    its password
//   SWEEP_PROJECT_ID  optional, defaults to the first project of the account
//   SWEEP_BASE_URL    optional, defaults to http://localhost:5173
//   SWEEP_LANGUAGE    optional, a code such as de or ja, defaults to en
//   SWEEP_THEME       optional, dark or light, defaults to light
//   SWEEP_FAKE_LANGUAGE  optional, 1 shows translated texts in brackets and
//                     longer, so forgotten and too long texts stand out
//
// Output: ui-sweep-output/<viewport>/<route>.png and ui-sweep-output/report.txt

import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const FRONTEND_DIR = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const OUTPUT_DIR = path.join(FRONTEND_DIR, 'ui-sweep-output');

// Fixed settle delay after 'load'. 'networkidle' would hang forever on pages
// with websockets (live feed) or map tile streams.
const SETTLE_MS = 1500;

const VIEWPORTS = [
  { name: 'phone', width: 390, height: 844 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'desktop', width: 1440, height: 900 },
];

// All user-reachable routes from src/App.tsx. Redirect-only routes are left
// out. Token-gated routes (/register, /verify-email, /reset-password) are
// left out because they need one-time tokens.
const PUBLIC_ROUTES = ['/login', '/forgot-password'];
const GLOBAL_ROUTES = [
  '/projects',
  '/about',
  '/account',
  '/admin/users',
  '/server/server-admin-management',
  '/server/user-assignment',
  '/server/file-management',
  '/server/settings',
  '/server/telegram-config',
  '/server/health',
  '/server/api-keys',
  '/server/activity',
];
const PROJECT_ROUTES = [
  'dashboard',
  'dashboard/explore',
  'cameras',
  'service',
  'sites',
  'images',
  'live-feed',
  'insights/naive-occupancy',
  'insights/activity-overlap',
  'insights/group-size',
  'insights/deployment-timeline',
  'insights/trend',
  'insights/map',
  'insights/confusion-matrix',
  'insights/per-class-performance',
  'notifications',
  'exports',
  'documents',
  'settings',
  'users',
  'integrations/earthranger',
  'integrations/sensingclues',
  'integrations/wildlifenl',
  'api-keys',
  'activity',
  'manage-images',
  'bulk-upload',
];

// The one route that draws the MapLibre vector base layer. A worker that never
// starts leaves the map blank with no console error and a green build, and a
// screenshot cannot show that, so check the requests instead. One route is
// enough: every map shares the same lazy MapLibreGLLayer.
//
// Both the vector tiles and the font glyphs are .pbf, and playwright sees both:
// its request event comes from CDP, which reports a worker's requests too.
// Measured against a deliberately broken worker, the style and the sprites
// still load and .pbf drops to zero, which is the whole signal.
//
// Checking this by hand is where it gets confusing:
// performance.getEntriesByType('resource') does not list the worker's
// requests, so a working map looks like a map that fetches nothing. Use the
// DevTools network panel.
const MAP_ROUTE = 'insights/map';

function readEnvLocal() {
  const file = path.join(FRONTEND_DIR, '.env.local');
  if (!fs.existsSync(file)) return {};
  const vars = {};
  for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
    const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/);
    if (match && !line.trim().startsWith('#')) vars[match[1]] = match[2];
  }
  return vars;
}

const env = { ...readEnvLocal(), ...process.env };
// 127.0.0.1 instead of localhost: node fetch resolves localhost to ::1 (IPv6)
// while the vite dev server listens on IPv4 only
const BASE = env.SWEEP_BASE_URL || 'http://127.0.0.1:5173';

if (!env.SWEEP_EMAIL || !env.SWEEP_PASSWORD) {
  throw new Error('SWEEP_EMAIL and SWEEP_PASSWORD must be set, see .env.local notes in DEVELOPERS.md');
}

async function login() {
  const response = await fetch(`${BASE}/auth/login`, {
    method: 'POST',
    body: new URLSearchParams({ username: env.SWEEP_EMAIL, password: env.SWEEP_PASSWORD }),
  });
  if (!response.ok) {
    throw new Error(`Login failed with status ${response.status}. Is vite running and are the credentials correct?`);
  }
  const data = await response.json();
  if (data.two_factor) {
    // The sweep cannot type a code. code_required: the account has two-factor
    // login on. setup_required: a project on this server requires it.
    throw new Error(
      `The sweep account is asked for two-factor login (${data.two_factor}). ` +
      'Switch two-factor off for this account, and switch "Require two-factor login" off in every project on the dev server.',
    );
  }
  if (!data.access_token) throw new Error('Login response had no access_token');
  return data.access_token;
}

// Refuse to run against anything but a development server. The API answers
// from its own ENVIRONMENT setting, so a wrong proxy target or SWEEP_BASE_URL
// cannot point this script at production. Requires the sweep account to be a
// server admin, a 403 here also means refusal.
async function assertDevServer(token) {
  const response = await fetch(`${BASE}/api/admin/dev-mode-status`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new Error(`Could not confirm development server (status ${response.status}), refusing to sweep`);
  }
  const status = await response.json();
  if (status.is_development !== true) {
    throw new Error(`Target ${BASE} is not a development server, refusing to sweep`);
  }
  console.log(`Target confirmed as development server (${BASE})`);
}

// Saved on the account, because after login the account's language wins over
// the one of the browser. Always set, so a run never inherits the last one.
async function setLanguage(token, language) {
  const response = await fetch(`${BASE}/users/me/language`, {
    method: 'PUT',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ language }),
  });
  if (!response.ok) {
    throw new Error(`Could not switch the sweep account to "${language}" (status ${response.status})`);
  }
}

async function getProjectId(token) {
  if (env.SWEEP_PROJECT_ID) return env.SWEEP_PROJECT_ID;
  const response = await fetch(`${BASE}/api/projects`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(`Could not list projects, status ${response.status}`);
  const projects = await response.json();
  if (!projects.length) throw new Error('Test account has no projects');
  return projects[0].id;
}

// Texts wider than a box around them, so they are cut off or run over an edge.
// Runs in the page. The boxes that count are a button, a link and anything
// that hides what sticks out. Left out: text in something that scrolls, text
// cut on purpose (an ellipsis), and text for screen readers only.
function countTightTexts() {
  const sticksOut = (element) => {
    const range = document.createRange();
    range.selectNodeContents(element);
    const text = range.getBoundingClientRect();
    if (!text.width) return false;
    for (let box = element; box; box = box.parentElement) {
      const style = getComputedStyle(box);
      if (style.textOverflow === 'ellipsis' || style.webkitLineClamp !== 'none') return false;
      if (/auto|scroll/.test(style.overflowX) || box.classList.contains('sr-only')) return false;
      if (style.overflowX !== 'hidden' && !box.matches('button, a')) continue;
      const edge = box.getBoundingClientRect();
      if (text.right > edge.right + 2 || text.left < edge.left - 2) return true;
    }
    return false;
  };
  return [...document.querySelectorAll('body *')]
    .filter((element) => [...element.childNodes].some((node) => node.nodeType === 3 && node.data.trim()))
    .filter(sticksOut).length;
}

function slug(route) {
  return route.replace(/^\//, '').replace(/\//g, '_') || 'root';
}

async function main() {
  const token = await login();
  await assertDevServer(token);
  const language = env.SWEEP_LANGUAGE || 'en';
  await setLanguage(token, language);
  const projectId = await getProjectId(token);
  const routes = [
    ...PUBLIC_ROUTES,
    ...GLOBAL_ROUTES,
    ...PROJECT_ROUTES.map((r) => `/projects/${projectId}/${r}`),
  ];

  fs.rmSync(OUTPUT_DIR, { recursive: true, force: true });
  fs.mkdirSync(OUTPUT_DIR, { recursive: true });

  const reportLines = [];
  const browser = await chromium.launch();

  for (const viewport of VIEWPORTS) {
    const dir = path.join(OUTPUT_DIR, viewport.name);
    fs.mkdirSync(dir);
    const context = await browser.newContext({
      viewport: { width: viewport.width, height: viewport.height },
      // Phone and tablet get touch so the app behaves as on a real device
      hasTouch: viewport.name !== 'desktop',
    });
    await context.addInitScript(([t, lang, fake, theme]) => {
      window.localStorage.setItem('access_token', t);
      window.localStorage.setItem('language', lang);
      if (fake) window.localStorage.setItem('fake-language', '1');
      if (theme) window.localStorage.setItem('theme', theme);
    }, [token, language, env.SWEEP_FAKE_LANGUAGE === '1', env.SWEEP_THEME]);

    const page = await context.newPage();
    let consoleErrors = [];
    let pbfRequests = 0;
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('pageerror', (error) => consoleErrors.push(String(error)));
    // Count requests issued, not responses, so a slow tile server cannot make
    // this flap inside SETTLE_MS.
    page.on('request', (request) => {
      if (request.url().endsWith('.pbf')) pbfRequests += 1;
    });

    for (const route of routes) {
      consoleErrors = [];
      pbfRequests = 0;
      const name = `${viewport.name}/${slug(route)}`;
      try {
        await page.goto(`${BASE}${route}`, { waitUntil: 'load', timeout: 30000 });
        await page.waitForTimeout(SETTLE_MS);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth > window.innerWidth
        );
        const tightTexts = await page.evaluate(countTightTexts);
        await page.screenshot({ path: path.join(dir, `${slug(route)}.png`), fullPage: true });
        const flags = [];
        if (overflow) flags.push('HORIZONTAL-OVERFLOW');
        if (tightTexts) flags.push(`TEXT-DOES-NOT-FIT=${tightTexts}`);
        if (consoleErrors.length) flags.push(`CONSOLE-ERRORS=${consoleErrors.length}`);
        if (route.endsWith(MAP_ROUTE) && pbfRequests === 0) flags.push('NO-MAP-TILES');
        reportLines.push(`${flags.length ? 'WARN' : 'ok  '} ${name}${flags.length ? '  ' + flags.join(' ') : ''}`);
        for (const error of consoleErrors) reportLines.push(`       ${error.slice(0, 300)}`);
      } catch (error) {
        reportLines.push(`FAIL ${name}  ${String(error).slice(0, 300)}`);
      }
    }
    await context.close();
  }

  await browser.close();
  const report = reportLines.join('\n') + '\n';
  fs.writeFileSync(path.join(OUTPUT_DIR, 'report.txt'), report);
  console.log(report);
  console.log(`Screenshots in ${OUTPUT_DIR}`);
  const problems = reportLines.filter((l) => !l.startsWith('ok')).length;
  console.log(problems ? `${problems} route/viewport combinations need a look` : 'all clean');
}

await main();

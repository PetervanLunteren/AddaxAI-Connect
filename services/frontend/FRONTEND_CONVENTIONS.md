# Front end conventions

The rules for the AddaxAI Connect front end. The general rules are in [CONVENTIONS.md](../../CONVENTIONS.md), and how to run and test is in [DEVELOPERS.md](../../DEVELOPERS.md). Older code may still break a rule on this page. Follow the rule, not the neighbour.

## Stack

React with TypeScript in strict mode, Vite, React Router, TanStack Query for server state, Zustand for client state where needed, Tailwind CSS, shadcn/ui on Radix, Lucide icons, Chart.js and Leaflet. The versions are in `package.json`.

## Colours

The app has a light and a dark look, chosen on the Account page (`src/theme.ts`). Every colour is a token in `src/styles/index.css`, with a light and a dark value. A component names the token and never the colour, so it needs no `dark:` variant.

- **Use the token classes**: `bg-background`, `bg-card`, `bg-muted`, `text-foreground`, `text-muted-foreground`, `border-border`, `border-input`, `hover:bg-accent`, `bg-primary` with `text-primary-foreground`, `bg-primary-light`, `text-alert`. Lint refuses a raw Tailwind colour such as `text-gray-500` or `bg-white`.
- **Messages and states** (a tick, a cross, a warning) use `success`, `warning`, `info` or `destructive`, each with three parts: `text-success-ink`, `bg-success-subtle`, `border-success-border`. `Callout` and `StatusPill` already do.
- **Text on `bg-primary` is `text-primary-foreground`**, never `text-white`. Why: the brand colour is light indigo in the dark look, and white on it cannot be read. Lint refuses the two in one class string.
- **`bg-brand`**, and `BRAND` for a map, is the logo indigo in both looks. Only for what must stay that colour: the tile of a project without an image, and a site dot, because the street and satellite maps do not change with the look.
- **White and black stay** on a photo (`text-white`, `bg-black/60`) and under a QR code, which scans on white only.
- **A chart, canvas or map cannot read a class**, so it imports the colour from `src/lib/colors.ts`, which reads the tokens once when the page loads. `AXIS_COLOR`, `GRID_COLOR`, `FOREGROUND` and `CARD_COLOR` are for text, lines and the surface. Chart.js gets its text and grid colour there for every chart (`render.tsx`). Never type a brand colour or a grey as hex.
- **Changing the look reloads the page**, so nothing has to listen for it. `isDark()` (`src/theme.ts`) is for a file to pick, such as the logo (`Logo`) or the map style.

| Use | Colour |
|---|---|
| Good or active, middle, bad or inactive in charts and series | `PRIMARY`, `PRIMARY_LIGHT`, `ALERT_COLOR` |
| Up to four categories | `SERIES_COLORS`, in its order |
| Species | `getSpeciesColor` (`utils/species-colors.ts`), the same palette as AddaxAI |
| A scale on white (heatmaps) | `gradientStyle` (`utils/performance-metrics.ts`), pale to `PRIMARY` |
| Text on a colour that varies, or on `PRIMARY_LIGHT` | `textOn`, never fixed white |
| Something is wrong (inactive, low battery, rejected files, a failed upload) | `ALERT_COLOR`, on maps and on white |

**Maps: visibility first.** A map can sit on satellite imagery, where dark colours sink.

- Leaflet's own boxes (popups, buttons, the credit line) and our legends (class `legend`) take the card colour from one block in `styles/index.css`. Do not colour one by hand.
- Every point has a white ring with a soft shadow, from `components/map/marker-style.ts` (`dotIcon`, `dotCss`, `dotStyle`, `ringPath` for SVG shapes). Do not build a marker of your own.
- One colour, one meaning, on every map: `SITE_COLOR` is a site, `FOCUS_COLOR` is what you look at or choose, `ALERT_COLOR` is something wrong.
- Value ramps (rates per site, hexagons, clusters) come from `src/lib/heat-color-scale.ts`, Heat by default. A ramp ends at the 95th percentile (`calculateRateDomain`), and the legend prints the cap with a "+" when sites lie above it.
- Health limits are the server's (`shared/camera_status.py`). The browser reads the camera flags (`low_battery`, `sd_nearly_full`, `sim_expiring`) and keeps no limit of its own, except the colour scales of `utils/camera-colors.ts`.

## Page layout

- **Every page behind the login starts with `TopBar`** (`components/layout/TopBar.tsx`). Do not build another header. Its right side is always `AccountMenu`. Its left side is passed in by the layout.
- **Every page title is a `PageHeader`** (`components/layout/PageHeader.tsx`): the title, its caption and an optional main action. Do not write a title block by hand.
- **A page outside a project uses `ServerPageLayout`**: the top bar, then the `PageHeader`, then the page. Do not add a "Back to projects" link or a breadcrumb.
- **A project page can count on its project.** `AppLayout` shows the page only once the project in the address is selected, and handles loading, a failed load and "does not exist" itself. A page never writes its own "select a project" message.

What goes where follows the scope of the thing:

- The user's own account (password, two-factor login): the Account page, `/account`.
- The whole server: the server admin section of the account menu.
- One project: that project's sidebar, never the account menu.

**Nudges.** A nudge is a line in Needs attention (`components/layout/TodoMenu.tsx`), never a badge in the navigation or a warning bar on a page. Pages show state and offer filters, and Needs attention links to them with the filter set. A callout stays only where the fix is, on the page you are on.

## Components

Look in `src/components/ui/` before building anything. These are mandatory for their job:

| Job | Use | Never |
|---|---|---|
| A status or hint message | `Callout` | a coloured `div` of your own |
| The info line under a chart or map card | `CardCaption` | a copy of its markup |
| A yes or no confirmation | `ConfirmDialog` | the browser `confirm()` |
| A delete dialog | `ImpactBox` for what the action does, `ConfirmWordField` under it, `ChoiceCards` for options with the safer one first and preselected | a red `div` of your own |
| A status label in a table or settings row | `StatusPill` | a label that is true for every row |
| Actions of one table row | a table of records (cameras, sites, uploads) opens a slide-out on a row click, with its actions there. `RowActionsMenu` only for a list whose rows have nothing more to show, such as users. It shows one action as its own icon with a hover text, and more in a three-dot menu | a row of bare icon buttons, or one action in two places |
| Selecting rows in a table | `BulkActionBar` with `useBulkSelection`, `SelectAllCheckbox` and `SortableHeader` | |
| Sorting a table in the browser | `SortableHeader` with `nextSort` and `compareValues` (`lib/table-sort.ts`) | a sort toggle of your own |
| Filters of one value each, remembered per page | `useStringFilters` (`lib/use-persisted-filter-params.ts`) with `FilterBar` | |
| Long text in a table with a fixed layout | `Clip` | `truncate` and `title` by hand |
| Tabs on a page or in a slide-out | `TabStrip`, and `tabClass` for tabs that are links | |
| A deployment shown as a card | `DeploymentCards`, or `DeploymentJourney` for the card alone | drawing a deployment by hand |
| A deployment in a table | a row of `deploymentRows` with its `DeploymentStatus` pill | |
| Choosing a site in a form | `SiteField` (`components/sites/`), with `SitePickMap` as its map | another site chooser |
| Choosing the camera of an upload | `CameraField` (`components/cameras/`) | another camera chooser |
| Adding a camera | `AddCameraDialog` (`components/cameras/`) | a second add camera form |
| The list of one kind of rule or report (alerts, theft watch, species reports) | `RuleSheet` (`components/rules/`), given its texts, the two lines of a row and its edit dialog | a sheet of its own |
| The Email and Telegram choice in a rule dialog | `ChannelPicker` and `canDeliver` (`components/rules/`) | checkboxes of your own |
| A link to a filtered Images or Curation page | `imagesHref`, `curationHref` (`lib/panel-links.ts`) | building the link by hand |
| The reason a call failed | `apiErrorMessage` (`api/client.ts`), inside a whole text | reading `response.data.detail` by hand |
| A small link or icon button on touch screens | the `tap-target` class | |

- **Deployment wording** (days, spans, distances, the name of a site or camera) comes from `components/deployments/format.ts`, never formatted per file. A camera name can be null, for an upload that named no camera: print it with `cameraLabel` ("Not known") and give it no link.
- **After any change to a deployment**, call `invalidateDeployments` (`api/deployments.ts`) and build query keys with `deploymentKeys`, so a new screen refreshes without being listed anywhere.
- **Photos without a site.** A view that leaves them out says so as one part of its card's info line (`useNoSiteText`), never as a callout. Exports ask once, at the download that leaves them out.
- **Numbers in a table of records are left-aligned**, like the text beside them. Only a table of figures to compare, like per-class performance, right-aligns them.
- **A table row is one line.** A second fact (time left, uploads ahead) goes in a hover text and in the row's panel.
- **A yes or no fact** gets its own table column with plain text. A pill is only for something that still needs attention.
- **Icons** are Lucide: `h-4 w-4` in buttons, `h-6 w-6` in headers.

## A form saves the record it shows

- Never show one record's data under another record's id. No `placeholderData` from the previous record on a screen with a form that saves. Show the loader, and load the neighbours ahead with `prefetchQuery` so stepping stays instant.
- Give a form a `key` with its record's id, so the next record starts with a fresh form.
- A mutation gets what it saves as variables, `mutate({ uuid, payload })`, and its `onSuccess` reads them back from there. Never read the id from props or state, because TanStack Query hands a running mutation the callbacks of the newest render.

Why: a form once stayed on screen while the next photo loaded, and a second Enter saved it onto a photo nobody had seen.

## Overlays

All stacking follows one ladder. Do not invent a z-index, pick the matching layer. When two overlays share a layer, DOM order decides.

| z | Layer | Used by |
|---|---|---|
| 0 | map containers | inline `zIndex: 0` on every `MapContainer` |
| 10-30 | in-page sticky | table and matrix headers, top bar (30) |
| 40 | sidebar backdrop | mobile drawer backdrop |
| 50 | app overlays | sidebar drawer, Dialog, Sheet, DropdownMenu, Popover, select menus |
| 60 | iOS status strip | `body::before` in `styles/index.css` |
| 70 | fullscreen map | `.map-fullscreen` |
| 90 | install hint | `InstallApp` |
| 100 | toasts | `Toaster` |

Every `<MapContainer>` gets `zIndex: 0` in its inline style. Why: that traps Leaflet's own panes (z 200 to 700), so the map cannot paint over the sidebar and the overlays.

## Responsive

- Target widths are phone 390px, tablet 768px and desktop 1440px. Check changes with `npm run sweep` (see DEVELOPERS.md).
- The page body never scrolls sideways. Wide content (tables, matrices, charts) scrolls inside its own `overflow-x-auto` container.
- A chart that becomes unreadable when squeezed gets a minimum drawn width and scrolls, like `DeploymentTimelineChart`.
- Inputs stay at 16px on touch devices and safe-area insets are handled on `body`, both globally in `styles/index.css`. Do not add either per component.

## Text decides the size

A text is longer in the next language, a short one up to twice as long. So a box that holds text has a minimum and a maximum, never a fixed size.

- **A button** has a minimum height (`Button`). Never give one a fixed height or `whitespace-nowrap`, and never cut its text off.
- **A row of buttons wraps** (`flex flex-wrap`). The row goes to a second line before a text does. Buttons that share a row get `flex-auto`, not `flex-1`: with `flex-1` the texts wrap first.
- **One button beside a long text**, such as a page title with its caption, gets `shrink-0`, and the two are stacked on a phone. Not for a group of buttons: `shrink-0` stops the group from wrapping.
- **A menu or small panel** takes `MENU_SIZE` (`components/ui/menu-size.ts`): as wide as its longest line, up to a maximum. No `w-48`.
- **A dropdown** is as wide as its longest option. Give it no width.
- **No `overflow-hidden` around text**, unless the text ends in an ellipsis. It hides that a text does not fit, instead of making room.
- An icon next to a text never shrinks. `Button` does this for its own icons.
- **Japanese and Chinese** have no spaces to break a line at. Table cells and buttons break them only at punctuation (`styles/index.css`). A narrow box elsewhere needs a minimum width.

A panel with form fields (the filter panels) keeps its fixed width, and tables and tabs scroll sideways. Check a change with the fake language and with `npm run sweep`, which reports `TEXT-DOES-NOT-FIT`.

## Text

Every text a person reads goes through `t()`, with the key and the English
together: `t('sites.empty.title', 'No sites yet')`. How it works and the full
rules are in "Translations" in DEVELOPERS.md. In short:

- Keys are `page.area.text`, fixed names, never built from a variable.
- One sentence is one text. Values go in with `{{name}}`, never by gluing
  pieces together.
- A plural uses `count` with `defaultValue_one` and `defaultValue_other`,
  never a helper that adds an "s".
- A sentence with a link or a bold part is a `<Trans>` with `defaults`.
- Text outside a component imports `t` from `i18next`.
- Never edit a file in `src/locales/`.

## Data and types

- Dates for people go through `utils/datetime.ts` and counts and percentages through `formatNumber` and `formatPercent` (`utils/numbers.ts`). Anything else that needs `Intl` or `toLocaleString` passes `formatLocale()` (`utils/locale.ts`), never a locale of its own and never nothing. One place then decides the language.
- Server state goes through TanStack Query. After a change, invalidate the query keys it touches.
- A first load the server cannot answer (no response or a 5xx) throws to `PageErrorBoundary`, which says "Could not load this page." with Try again (`isPageLoadFailure` in `lib/query-client.ts`). Never let an empty text stand in for a failed load, and write no load error branch per page. A query sets `throwOnError: false` only when it shows its own error, when a failure must not throw away work in progress (an upload, a form), or when it lives outside the page (contexts, top bar, sidebar).
- API calls live in `src/api/`. The types are in `src/api/types.ts` and match the backend schemas.

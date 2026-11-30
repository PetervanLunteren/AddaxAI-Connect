# Frontend Conventions

This document outlines the conventions, patterns, and design decisions for the AddaxAI frontend.

## Tech Stack

- **Framework**: React 19 with TypeScript (strict mode)
- **Build Tool**: Vite 7
- **Routing**: React Router DOM v6
- **State Management**:
  - TanStack Query (React Query) for server state
  - Zustand for client state (when needed)
- **Styling**: Tailwind CSS v3
- **UI Components**: shadcn/ui (Radix UI primitives)

## Design System

### Colors

We use a HSL-based color system defined in `src/index.css`:

```css
--background: 0 0% 100%
--foreground: 222.2 84% 4.9%
--primary: 183 74% 23%        /* #0f6064 - Teal */
--secondary: 210 40% 96.1%
--accent: 210 40% 96.1%
--destructive: 0 84.2% 60.2%
--muted: 210 40% 96.1%
--border: 214.3 31.8% 91.4%
```

**Usage:**
- Primary: Main actions, important elements
- Secondary: Supporting actions
- Destructive: Delete, danger actions
- Muted: Disabled states, subtle backgrounds

## Color palettes

### good / bad situations 
Use these colors for any good / bad / middle situations like warnings/errors, active/incative, fail/pass, good/bad etc. 
Bad / inactive  = #882000
Middle          = #71b7ba
Good / active   = #0f6064

### color palette for four distinct values
1 = #0f6064
2 = #ff8945
3 = #71b7ba
4 = #882000

### Use this gradient if you need a gradient somewhere
For example for gradients in heatmaps or other multi level color scales
from (dark, first alphabetically) = #0f6064
to (light, last alphabetically)   = #f9f871
For example, species specific colors are calculated based on the number of species and mapped using this gradient (see `src/utils/species-colors.ts`). 

### Maps are different: visibility first
The colours above are for charts and pages on white. A map can sit on
satellite imagery (dark forest, pale sand), where dark teal and dark red
sink. So on maps (decided 24 November 2026):
- Every point has a white ring with a soft shadow, never a dark grey one:
  `components/map/marker-style.ts` (`dotIcon`, `dotCss`/`dotStyle`,
  `ringPath` for SVG shapes). Do not build a marker of your own.
- A form that chooses a site uses `SiteField` (`components/sites/`): the
  list, "New site" next to it, the small map and a caption. Used by Edit
  deployment and the bulk upload. Its map is `SitePickMap`, which Merge
  site uses on its own. Do not build another site chooser.
- One colour, one meaning, on every map: `SITE_COLOR` (teal) a site,
  `FOCUS_COLOR` (magenta) what you look at or choose, `ALERT_COLOR`
  (bright red `#d62828`) something wrong. The camera status and battery
  red is `ALERT_COLOR` too, also in the cameras table.
- Value ramps (rates per site, hexagons, clusters) come from
  `src/lib/heat-color-scale.ts`, the same file as AddaxAI desktop: Heat by
  default, Teal, Viridis, Rainbow and Thermal as a choice in the Display
  menu. The ramp ends at the 95th percentile (`calculateRateDomain`), the
  legend prints the cap with a "+" when sites lie above it.

### Status red and nudges
- Every status marker that means "something is wrong" uses `ALERT_COLOR`
  (`#d62828`), on maps and on white: inactive, low battery, rejected files,
  a failed upload. `#882000` stays only as a chart and series colour.
- A nudge is a line in Needs attention (top bar, `components/layout/TodoMenu.tsx`),
  never a badge in the navigation or a warning bar on a page. Pages show
  state and offer filters; Needs attention links to them with the filter set. A
  callout stays only where the fix is, on the page you are on (photos
  without a site in the camera panel, Telegram on Notifications).
- A view that leaves photos without a site out says so quietly, as one
  part of its card's info line (`useNoSiteText` in `CardCaption`), never a
  callout; the nudge stays in Needs attention. Exports ask once, at the
  download that leaves them out.
- The info line under a chart or map card is `CardCaption`: Info icon,
  short parts with "·" between them. Never copy its markup.
- Health limits are the server's (`shared/camera_status.py`). The browser
  reads the camera flags (`low_battery`, `sd_nearly_full`, `sim_expiring`)
  and keeps no limit of its own, except the colour scales of
  `utils/camera-colors.ts`.

### Typography

- Font: System font stack (default Tailwind)
- Headings: `text-2xl font-bold tracking-tight`
- Body: Default size (16px/1rem)
- Small text: `text-sm` or `text-xs`
- Muted text: `text-muted-foreground`

### Spacing

Follow Tailwind's spacing scale:
- Card padding: `p-6`
- Form spacing: `space-y-4`
- Grid gaps: `gap-6`
- Page padding: `px-4 py-8 sm:px-6 lg:px-8`

### Layout Patterns

**Container Width:**
```tsx
<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
```

**Card Grid:**
```tsx
<div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
```

**Gradient Background:**
```tsx
<div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100">
```

**Header with Backdrop Blur:**
```tsx
<header className="border-b bg-white/80 backdrop-blur-sm">
```

## Icon Library

**Library**: [Lucide React](https://lucide.dev/)

**Installation**: `lucide-react` (already installed)

**Common Icons Used:**
- `Camera`: Main app icon
- `Plus`: Create/add actions
- `Settings`: Edit/configure actions
- `ArrowLeft`: Back navigation
- `FolderTree`: Project/folder structures
- `BarChart3`: Analytics/stats
- `Upload`: File upload
- `Download`: Export/download

**Usage Pattern:**
```tsx
import { Camera, Plus, Settings } from "lucide-react";

<Settings className="h-4 w-4" />  // Small icons (buttons)
<Camera className="h-6 w-6" />     // Medium icons (headers)
```

## Component Patterns

### shadcn/ui Components

Location: `src/components/ui/`

**Available Components:**
- `Button`: Primary UI actions
- `Callout`: Info, warning, error, and success message boxes. Every short status or hint message uses this, never a hand-rolled colored div
- `CardCaption`: the info line at the foot of a chart or map card (Info icon, parts joined by "·")
- `DeploymentCards` (`components/deployments/`): a deployment, anywhere it is shown as a card (camera and site panels, the deployment's own panel `DeploymentSheet`), with Edit, Details, Undo and the Suspicious marker; plain `DeploymentJourney` where only the card is wanted (the Edit deployment form). In a table a deployment is a row of `deploymentRows` with its `DeploymentStatus` pill (the Deployments page). Never draw a deployment by hand
- Deployment wording and refresh: days, spans, distances and the names of a site or camera come from `components/deployments/format.ts` (`dayLabel`, `daySpan`, `siteLabel`, `today`, `daysOverlap`), never formatted per file. After any change to a deployment call `invalidateDeployments` (`api/deployments.ts`), and build query keys with `deploymentKeys`, so a new screen is refreshed without being listed anywhere. Photos of a deployment are keyed by the deployment as the list has it, not invalidated
- A project page can count on its project: `AppLayout` shows the page only once the project in the address is selected, and shows loading, a failed load with Try again, or "does not exist" itself. A page never writes its own "select a project" message
- `imagesHref` and `curationHref` (`lib/panel-links.ts`): every link to a filtered Images or Curation page, from a `PhotoSet` (a deployment's photos, or a camera's photos without a site). A deployment's photos are opened from the photo count on its card; the deployment's panel adds Open in Curation, and a camera's "photos have no site yet" line has both links. Never build such a link by hand
- `tap-target` (`src/styles/index.css`): a small text link or icon button gets a 44 by 44 px area to tap on touch screens, with no change on desktop. Use it on links smaller than that, such as Edit and Undo on a deployment card
- `useNoSiteText` (`components/sites/NoSiteNote.tsx`): the sentence for cards that leave out photos without a site, with the count and, for project admins, a link to fix it, as a `CardCaption` part
- `TabStrip`: Underlined tabs for switching views on a page or in a slide-out, with an optional count badge and a right-hand `extra` slot. `tabClass` gives the same look to tabs that are links
- `BulkActionBar`: The bar above a table while rows are selected (count, the page's action buttons, Cancel). Pair it with `useBulkSelection`, `SelectAllCheckbox` and `SortableHeader`, as the cameras, sites and service tables do
- `RowActionsMenu`: The three-dot menu at the end of a table row, each action with its icon and a word. Use it when a row has actions of its own, never a row of bare icon buttons. Tables where a click on the row opens a panel do not need it
- `StatusPill`: Every status label in a table or a settings row. A yes-or-no fact gets its own column with plain text, and a pill only where something still needs attention. Do not show a label that is true for every row
- `ChoiceCards`: The bordered radio options at the top of a destructive dialog (delete photos or records, retire or delete a camera). The safer option comes first and is preselected
- `ImpactBox`: The box in a destructive dialog that says what the action does, a heading with bullets ("This will delete", no colon), red for a delete and grey for an action that keeps data, with optional named rows. Every delete dialog uses it, never a hand-rolled red div. `ConfirmWordField` goes under it
- `Card`: Content containers
- `Dialog`: Modals/popups
- `Input`: Text inputs
- `Label`: Form labels
- `Textarea`: Multi-line text (when needed)

**Adding New Components:**
Use the shadcn CLI pattern - copy from [ui.shadcn.com](https://ui.shadcn.com) and adapt.

### Dialog Pattern

```tsx
const [open, setOpen] = useState(false);

<Dialog open={open} onOpenChange={setOpen}>
  <DialogContent>
    <DialogHeader>
      <DialogTitle>Title</DialogTitle>
      <DialogDescription>Description</DialogDescription>
    </DialogHeader>
    {/* Content */}
    <DialogFooter>
      <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
      <Button type="submit">Confirm</Button>
    </DialogFooter>
  </DialogContent>
</Dialog>
```

### API Query Pattern

Using TanStack Query for data fetching:

```tsx
const { data, isLoading } = useQuery({
  queryKey: ["resource", id],
  queryFn: () => api.get(id),
  enabled: !!id,  // Only run if id exists
});

const mutation = useMutation({
  mutationFn: (data) => api.create(data),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ["resource"] });
    onClose();
  },
  onError: (error: Error) => {
    form.setError("root", { message: error.message });
  },
});
```

### A form saves the record it shows

- Never show one record's data under another record's id. No
  `placeholderData` from the previous record on a screen with a form that
  saves: show the loader, and load the neighbours ahead with
  `prefetchQuery` so stepping stays instant.
- Give a form a `key` with its record's id, so the next record starts with
  a fresh form.
- A mutation gets what it saves as variables, `mutate({ uuid, payload })`,
  and its `onSuccess` reads them back from there. Never read the id from
  props or state, because TanStack Query hands a running mutation the
  callbacks of the newest render.

Why: the photo modal kept the previous photo's form on screen while the
next one loaded, and a second Enter saved it onto a photo nobody had seen
(SPW, November 2026).

## File Structure

```
frontend/
├── src/
│   ├── api/              # API client and type definitions
│   │   ├── projects.ts
│   │   ├── sites.ts
│   │   └── types.ts
│   ├── components/
│   │   ├── ui/           # shadcn/ui primitives
│   │   ├── projects/     # Project-specific components
│   │   └── sites/        # Site-specific components
│   ├── pages/            # Route pages
│   │   ├── ProjectsPage.tsx
│   │   └── ProjectDetailPage.tsx
│   ├── lib/              # Utilities and config
│   │   ├── api-client.ts
│   │   ├── query-client.ts
│   │   └── utils.ts
│   ├── App.tsx           # Main app with routes
│   ├── index.css         # Global styles
│   └── main.tsx          # Entry point
```

## Navigation Structure (Planned)

### Current Routes
- `/` → Redirect to `/projects`
- `/projects` → Projects list
- `/projects/:projectId` → Project detail with sites

### Future Routes (To Be Implemented)
- `/projects/:projectId/sites/:siteId` → Site detail with deployments
- `/projects/:projectId/files` → File browser/uploader
- `/projects/:projectId/detections` → Detection results
- `/settings` → App settings

### Sidebar Navigation (To Be Implemented)

**Layout**: App will have a persistent sidebar with:
- Logo/branding at top
- Navigation links
- Project switcher
- Settings at bottom

**Structure**:
```
┌─────────────┬──────────────────┐
│  Sidebar    │   Main Content   │
│             │                  │
│ 🏠 Projects │                  │
│ 📁 Files    │                  │
│ 🔍 Search   │                  │
│ 📊 Reports  │                  │
│             │                  │
│ ⚙️ Settings │                  │
└─────────────┴──────────────────┘
```

## Styling Conventions

### Tailwind Utilities

**Prefer utility classes over custom CSS.** Only create custom CSS for truly reusable patterns.

**Common Patterns:**
```tsx
// Hover effects
className="transition-shadow hover:shadow-lg"
className="hover:bg-accent hover:text-accent-foreground"

// Focus states (automatically handled by shadcn components)
className="focus:outline-none focus:ring-2 focus:ring-ring"

// Responsive design
className="grid gap-6 md:grid-cols-2 lg:grid-cols-3"
className="px-4 sm:px-6 lg:px-8"
```

### Component Composition

Prefer composition over configuration:

```tsx
// Good
<Button variant="destructive" size="sm">Delete</Button>

// Also good
<Card className="transition-shadow hover:shadow-lg">
  <CardHeader>...</CardHeader>
  <CardContent>...</CardContent>
</Card>
```

## Type Safety

### Import Types Separately

For type-only imports to avoid runtime issues:

```tsx
import { useForm } from "react-hook-form";
import type { FieldValues } from "react-hook-form";  // Type-only import
```

### API Types

All API types defined in `src/api/types.ts` matching backend Pydantic schemas:

```tsx
export interface ProjectCreate {
  name: string;
  description?: string | null;
}

export interface ProjectResponse {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}
```

## Error Handling

### Form Errors

```tsx
onError: (error: Error) => {
  form.setError("root", { message: error.message });
}

// Display in form
{form.formState.errors.root && (
  <p className="text-sm font-medium text-destructive">
    {form.formState.errors.root.message}
  </p>
)}
```

### Delete Confirmations

Always confirm destructive actions:

```tsx
onClick={() => {
  if (confirm("Are you sure? This action cannot be undone.")) {
    deleteMutation.mutate();
  }
}}
```

## Performance Considerations

- Use `React.memo()` sparingly - only for expensive components
- Leverage TanStack Query's caching - don't over-invalidate
- Use proper `queryKey` patterns for cache granularity
- Avoid inline function definitions in render when possible

## Accessibility

- All interactive elements should be keyboard accessible
- Use semantic HTML (`<button>`, `<nav>`, etc.)
- shadcn/ui components include ARIA attributes
- Ensure proper focus management in dialogs

## Code Style

- Use functional components with hooks
- Prefer `const` over `let`
- Use arrow functions for components
- Follow the pattern: imports → component → exports
- Add JSDoc comments for complex logic
- Keep components single-purpose

## Testing (To Be Implemented)

Plan to add:
- Vitest for unit tests
- Testing Library for component tests
- Playwright for E2E tests

## Future Enhancements

1. **Dark Mode**: Add theme switcher using Tailwind dark mode
2. **Internationalization**: Add i18n support if needed
3. **Animations**: Consider framer-motion for complex animations
4. **Data Visualization**: Add chart library (recharts or visx)
5. **Image Gallery**: Component for viewing camera trap images
6. **Map View**: Leaflet integration for site locations

## Top bar and account menu

Every page behind the login starts with `TopBar` (`components/layout/TopBar.tsx`). Do not build another header. The bar runs from edge to edge of the window, also above a centred page. Its right side is always `AccountMenu`, the circle with the first letter of the user's email. Its left side is passed in by the layout: the logo, and inside a project on a phone the button that opens the navigation.

Every page outside a project uses `ServerPageLayout`: the top bar, the title with its caption, an optional main action right of the title, then the page. Do not write a title block by hand, and do not add a "Back to projects" link or a breadcrumb. The logo goes to the projects, and the account menu has a "Projects" item.

What goes where follows the scope of the thing:

- About the user's own account (password, two-factor login): the Account page, `/account`.
- About the whole server: the server admin section of the account menu, server admins only.
- About one project: that project's sidebar, never the account menu. On the Projects page no project is selected.

## Overlay z-index ladder

All stacking follows one ladder. Do not invent new z-index values, pick the matching layer. When two overlays share a layer, DOM order breaks the tie (portalled overlays append to `document.body` last, so they win).

| z | layer | used by |
|---|-------|---------|
| 0 | map containers | inline `zIndex: 0` on every `MapContainer` |
| 10-30 | in-page sticky | table and matrix headers, top bar (30) |
| 40 | sidebar backdrop | mobile drawer backdrop |
| 50 | app overlays | sidebar drawer, Dialog, Sheet, DropdownMenu, Popover, select menus |
| 60 | iOS status strip | `body::before` in `styles/index.css` |
| 70 | fullscreen map | `.map-fullscreen` |
| 90 | install hint | `InstallApp` |
| 100 | toasts | `Toaster` |

**Map containment rule:** every `<MapContainer>` gets `zIndex: 0` in its inline style. This creates a stacking context that traps Leaflet's internal panes (z 200-700), so overlays never have to outbid them. Without it, the map paints over the sidebar and every z-50 overlay.

## Responsive rules

- Target viewports are phone 390px, tablet 768px, desktop 1440px. Verify changes with `npm run sweep` (see DEVELOPERS.md).
- The page body must never scroll horizontally. Wide content (tables, matrices, charts) scrolls inside its own `overflow-x-auto` container instead.
- Charts that become unreadable when squeezed get a minimum drawn width and scroll, like `DeploymentTimelineChart`.
- Inputs stay at 16px font on coarse pointers (handled globally in `styles/index.css`), this stops iOS zooming on focus.
- Safe-area insets for notched phones are handled globally on `body`, do not add per-component padding for that.
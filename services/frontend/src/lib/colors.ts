/**
 * The colours for charts, canvas and maps, which cannot read a CSS token or
 * a Tailwind class. In a component, use the class (`bg-primary`) instead.
 *
 * The brand colours have one home, the tokens in styles/index.css, and are
 * read from there once. That stylesheet must be loaded before this module,
 * see render.tsx.
 */
import chroma from 'chroma-js';

function token(name: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  if (!value) throw new Error(`Colour token ${name} is empty, load styles/index.css first`);
  return chroma(`hsl(${value})`).hex(); // eslint-disable-line i18next/no-literal-string
}

export const PRIMARY = token('--primary');
/** The logo indigo, the same in both looks. For what sits on a background
 *  that does not change with the look, such as a dot on a map. */
export const BRAND = token('--brand');
export const PRIMARY_LIGHT = token('--primary-light');
/** Something is wrong. Bright, so it reads on satellite imagery too. */
export const ALERT_COLOR = token('--alert');

export function withAlpha(color: string, alpha: number): string {
  return chroma(color).alpha(alpha).hex();
}

/** What a chart draws that is not data: the surface it sits on, its text
 *  and its lines. From the tokens, so they follow the look. */
export const CARD_COLOR = token('--card');
export const FOREGROUND = token('--foreground');
export const AXIS_COLOR = token('--muted-foreground');
export const GRID_COLOR = withAlpha(FOREGROUND, 0.08);

export const ORANGE = '#ff8945';
export const YELLOW = '#f9f871';

/** Up to four categories in one chart, by position, so a colour stays with
 *  its place. Solid: lighter tints would push the four together. */
export const SERIES_COLORS = [PRIMARY, ORANGE, PRIMARY_LIGHT, ALERT_COLOR];


/** A pale fill for bars and areas that have a PRIMARY outline. Solid bars
 *  make a wall of dark blocks. */
export const PRIMARY_WASH = withAlpha(PRIMARY, 0.18);

/** White or near black, whichever reads best on this background. */
export function textOn(background: string): string {
  const dark = '#1f2937';
  return chroma.contrast(background, 'white') >= chroma.contrast(background, dark) ? '#ffffff' : dark;
}

/** The track of a range input, filled up to `fraction` (0 to 1). */
export function sliderTrack(fraction: number): string {
  const stop = `${fraction * 100}%`;
  return `linear-gradient(to right, ${PRIMARY} ${stop}, ${withAlpha(PRIMARY, 0.12)} ${stop})`; // eslint-disable-line i18next/no-literal-string
}

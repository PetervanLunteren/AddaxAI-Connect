/**
 * The width of a menu or small panel that opens from a button.
 *
 * The longest line decides it, between a minimum and a maximum, and never
 * wider than the screen. Past the maximum a line wraps. No fixed width: a
 * text is longer in the next language. See "Text decides the size" in
 * FRONTEND_CONVENTIONS.md.
 */
export const MENU_SIZE = 'w-max min-w-48 max-w-[min(20rem,calc(100vw-2rem))]'; // eslint-disable-line no-restricted-syntax

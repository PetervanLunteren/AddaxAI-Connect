/**
 * Utility functions for normalizing and formatting labels
 */

/**
 * The names the selected project shows its labels with, as stored label to
 * shown name (label_names of the project, built by shared/label_names.py on
 * the server). Empty for a project that shows the model's own class names.
 *
 * ProjectProvider sets it while it renders, before any page does, so plain
 * functions can read it. A page is mounted again on a project switch
 * (AppLayout), which rebuilds every list that was made with the old names.
 */
let labelNames: Record<string, string> = {};

export const setLabelNames = (names: Record<string, string>): void => {
  labelNames = names;
};

/**
 * The name a label is shown with: the selected project's name for it, or
 * else the label itself with spaces and a first capital.
 * @param label - Stored label from the backend (e.g., "red_deer", "animal")
 * @returns Shown name (e.g., "Cerf" in a French project, otherwise "Red deer")
 *
 * The stored label stays the value everywhere: in keys, filters, links and
 * what is sent to the API. Only the text a person reads goes through here.
 *
 * The first letter or digit is matched in Unicode. A project's own labels
 * can be in any language, and the ASCII-only \w skipped an accented first
 * letter: "écureuil" came out as "éCureuil".
 */
export const normalizeLabel = (label: string): string => {
  return (
    labelNames[label.toLowerCase()] ??
    label.replace(/_/g, ' ').replace(/[\p{L}\p{N}]/u, l => l.toUpperCase())
  );
};

/**
 * Labels the detector produces that are not wildlife species.
 *
 * Kept here so "which labels are not a species" has one definition. Pages use
 * it differently: the performance page marks these rows and leaves them out of
 * its averages, the group size page drops them from the picker entirely.
 * The backend excludes them too, see NON_WILDLIFE_LABELS in
 * shared/shared/independence_filter.py.
 */
export const DETECTOR_CATEGORIES = new Set(['empty', 'person', 'vehicle']);

/** True when the label is a real species rather than a detector category. */
export const isWildlifeLabel = (label: string): boolean =>
  !DETECTOR_CATEGORIES.has(label.toLowerCase());

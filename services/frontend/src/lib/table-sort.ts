/**
 * Sorting for tables that sort in the browser.
 *
 * One toggle and one compare, so every table sorts the same way: a click on
 * the sorted column flips it, a click on another column sorts it ascending.
 */
import type { SortState } from '../components/ui/SortableHeader';

/** The sort after a click on a column header. */
export function nextSort<C extends string>(prev: SortState<C>, column: C): SortState<C> {
  return prev.column === column
    ? { column, direction: prev.direction === 'asc' ? 'desc' : 'asc' }
    : { column, direction: 'asc' };
}

/** Numbers by size, text alphabetically without regard to case. Ascending. */
export function compareValues(a: string | number, b: string | number): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), undefined, { sensitivity: 'base' });
}

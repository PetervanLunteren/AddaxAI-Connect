/**
 * Calendar primitive built on react-day-picker v9.
 *
 * Uses the library's default stylesheet (imported once globally in
 * main.tsx) with two CSS variables overridden in index.css to tint the
 * selection in Connect's teal brand. Only the chevron icons are swapped
 * to lucide for visual consistency.
 *
 * The library writes its texts in English. They are replaced here, the dates
 * through Intl in the language of the app, so no date-fns locale is bundled
 * per language.
 *
 * Ported from AddaxAI WebUI's `components/ui/calendar.tsx`.
 */
import { t } from 'i18next';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { DayPicker } from 'react-day-picker';
import type { ComponentProps } from 'react';

import { cn } from '../../lib/utils';
import { formatLocale } from '../../utils/locale';

export type CalendarProps = ComponentProps<typeof DayPicker>;

const dateText = (options: Intl.DateTimeFormatOptions) => (date: Date) =>
  new Intl.DateTimeFormat(formatLocale(), options).format(date);

const monthText = dateText({ month: 'long', year: 'numeric' });
const dayText = dateText({ dateStyle: 'full' });

/** The first day of the week where the user is. Browsers without week data
 * (Firefox) get Monday. */
function weekStart(): 0 | 1 | 2 | 3 | 4 | 5 | 6 {
  const locale = new Intl.Locale(formatLocale()) as Intl.Locale & {
    getWeekInfo?: () => { firstDay: number };
    weekInfo?: { firstDay: number };
  };
  const firstDay = (locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 1;
  return (firstDay % 7) as 0 | 1 | 2 | 3 | 4 | 5 | 6; // Intl says 7 for Sunday
}

function dayLabel(date: Date, modifiers?: { today?: boolean; selected?: boolean }): string {
  let label = dayText(date);
  if (modifiers?.today) label = t('calendar.today', 'Today, {{date}}', { date: label });
  if (modifiers?.selected) label = t('calendar.selected', '{{date}}, selected', { date: label });
  return label;
}

export function Calendar({ className, ...props }: CalendarProps) {
  return (
    <DayPicker
      className={cn('p-2', className)}
      weekStartsOn={weekStart()}
      formatters={{
        formatCaption: monthText,
        formatWeekdayName: dateText({ weekday: 'short' }),
      }}
      labels={{
        labelDayButton: dayLabel,
        labelGrid: monthText,
        labelGridcell: dayLabel,
        labelNext: () => t('calendar.next', 'Go to the next month'),
        labelPrevious: () => t('calendar.previous', 'Go to the previous month'),
        labelWeekday: dateText({ weekday: 'long' }),
      }}
      components={{
        Chevron: ({ orientation }) =>
          orientation === 'left' ? (
            <ChevronLeft className="h-4 w-4" />
          ) : (
            <ChevronRight className="h-4 w-4" />
          ),
      }}
      {...props}
    />
  );
}

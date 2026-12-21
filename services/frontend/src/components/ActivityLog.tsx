/**
 * The body of the activity log page: who did what, and when.
 *
 * One component for the log of a project (projectId) and for the log of the
 * whole server (projectId null), which adds a project column and a project
 * filter. The two pages own the layout.
 *
 * A row is one line. A click opens a panel with what changed, the old and
 * the new value of each field. The server stores codes, the words are in
 * lib/activity-texts.ts. Lines are never changed, so there are no actions.
 */
import React, { useState } from 'react';
import { useInfiniteQuery } from '@tanstack/react-query';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { Link } from 'react-router-dom';

import { activityApi, activityKeys, type ActivityFilters } from '../api/activity';
import type { ActivityEvent } from '../api/types';
import { useProject } from '../contexts/ProjectContext';
import { actionText, fieldText, groupOptions, valueText } from '../lib/activity-texts';
import type { FilterSchema } from '../lib/filter-url';
import { imageHref } from '../lib/panel-links';
import { useStringFilters } from '../lib/use-persisted-filter-params';
import { formatDateTime, formatDateTimeSeconds } from '../utils/datetime';
import { Button } from './ui/Button';
import { Card, CardContent } from './ui/Card';
import { Clip } from './ui/Clip';
import { DetailRow } from './ui/DetailRow';
import { FilterBar, type FilterFieldDef } from './ui/FilterBar';
import { Sheet, SheetBody, SheetContent, SheetHeader, SheetTitle } from './ui/Sheet';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/Table';

const FILTER_SCHEMA: FilterSchema = { group: 'string', search: 'string', from: 'date', to: 'date', project: 'string' };

// The longest search the server takes (routers/activity.py, Filters).
const MAX_SEARCH = 200;

/** The start of a day where the user is, as an instant. `plus` moves it on.
 * Nothing for a day that is not a date, such as one typed in the address. */
const dayStart = (day: string, plus = 0): string | undefined => {
  const date = new Date(`${day}T00:00:00`); // eslint-disable-line i18next/no-literal-string
  if (Number.isNaN(date.getTime())) return undefined;
  date.setDate(date.getDate() + plus);
  return date.toISOString();
};

export const ActivityLog: React.FC<{ projectId: number | null }> = ({ projectId }) => {
  const { t } = useTranslation();
  const onServer = projectId === null;
  const { filters: f, values, write } = useStringFilters('activity', FILTER_SCHEMA);
  const [opened, setOpened] = useState<ActivityEvent | null>(null);

  // Only the filters that are set go to the server, and only values it
  // takes: an address can hold anything, and a refused request would look
  // like an empty log. A value that is not valid is left out, as on the
  // other pages. The day filter is in the days of the user, the lines are
  // stored as instants.
  const groups = groupOptions(onServer).map((option) => option.value);
  const asked: ActivityFilters = {
    ...(groups.includes(f.group) && { group: f.group }),
    ...(f.search && { search: f.search.slice(0, MAX_SEARCH) }),
    ...(f.from && { since: dayStart(f.from) }),
    ...(f.to && { until: dayStart(f.to, 1) }),
    ...(onServer && /^\d+$/.test(f.project) && { project_id: f.project }),
  };

  const { data, isLoading, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: activityKeys.list(projectId, asked),
    queryFn: ({ pageParam }) => activityApi.list(projectId, asked, pageParam),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => (last.has_more ? last.events[last.events.length - 1].id : undefined),
  });
  const events = data?.pages.flatMap((page) => page.events) ?? [];

  // Every project for a server admin, the only one who gets the project filter.
  const { projects } = useProject();

  const fields: FilterFieldDef[] = [
    { kind: 'select', key: 'group', label: t('activityLog.filter.type', 'Type'), options: groupOptions(onServer) },
    {
      kind: 'search', key: 'search', label: t('common.search', 'Search'),
      placeholder: onServer
        ? t('activityLog.filter.searchHintServer', 'A user, a name or a project')
        : t('activityLog.filter.searchHint', 'A user or a name'),
    },
    { kind: 'date-range', fromKey: 'from', toKey: 'to', label: t('activityLog.filter.date', 'Date') },
    ...(onServer
      ? [{
          kind: 'select' as const, key: 'project', label: t('activityLog.filter.project', 'Project'),
          options: (projects ?? []).map((project) => ({ value: String(project.id), label: project.name })),
        }]
      : []),
  ];
  const isFiltered = Object.values(f).some(Boolean);
  const columns = onServer ? 5 : 4;

  return (
    <div className="space-y-6">
      <FilterBar
        fields={fields}
        values={values}
        onChange={(patch) => write({ ...values, ...patch })}
        onClearAll={() => write({})}
      />

      {isLoading ? (
        <p className="py-8 text-center text-muted-foreground">{t('common.loadingDots', 'Loading...')}</p>
      ) : events.length === 0 && !isFiltered ? (
        <p className="py-8 text-center text-muted-foreground">
          {t('activityLog.table.empty', 'Nothing has been logged yet. The log starts with the first action after this page was added.')}
        </p>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table className="table-fixed min-w-[52rem]">
                <colgroup>
                  <col style={{ width: '11rem' }} />
                  <col style={{ width: '15rem' }} />
                  {onServer && <col style={{ width: '10rem' }} />}
                  <col style={{ width: '16rem' }} />
                  <col />
                </colgroup>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('activityLog.column.when', 'When')}</TableHead>
                    <TableHead>{t('activityLog.column.who', 'Who')}</TableHead>
                    {onServer && <TableHead>{t('activityLog.column.project', 'Project')}</TableHead>}
                    <TableHead>{t('activityLog.column.what', 'What')}</TableHead>
                    <TableHead>{t('activityLog.column.item', 'On')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {events.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={columns} className="text-center py-8 text-muted-foreground">
                        {t('activityLog.table.noMatch', 'No lines match your filters.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {events.map((event) => (
                    <TableRow key={event.id} className="cursor-pointer" onClick={() => setOpened(event)}>
                      <TableCell className="whitespace-nowrap">{formatDateTime(event.created_at)}</TableCell>
                      <TableCell><Clip text={actorText(event)} /></TableCell>
                      {onServer && <TableCell><Clip text={event.project_name ?? ''} /></TableCell>}
                      <TableCell><Clip text={actionText(event.action)} /></TableCell>
                      <TableCell><Clip text={itemText(event, onServer) ?? ''} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {hasNextPage && (
        <div className="flex justify-center">
          <Button variant="outline" onClick={() => fetchNextPage()} disabled={isFetchingNextPage}>
            {isFetchingNextPage && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {t('activityLog.table.more', 'Load more')}
          </Button>
        </div>
      )}

      {opened && <ActivityLineSheet event={opened} onServer={onServer} onClose={() => setOpened(null)} />}
    </div>
  );
};

/** What a line is about. On the server page a line about the project itself
 * shows no item: its name is in the project column already. */
const itemText = (event: ActivityEvent, onServer: boolean): string | null =>
  onServer && event.target_label === event.project_name ? null : event.target_label;

/** Who did it. A key of another platform is said to be one. */
const actorText = (event: ActivityEvent): string =>
  event.by_api_key
    ? t('activityLog.actor.apiKey', 'API key {{name}}', { name: event.actor_label })
    : event.actor_label;

/** Everything one line holds: the facts, then what changed. */
const ActivityLineSheet: React.FC<{ event: ActivityEvent; onServer: boolean; onClose: () => void }> = ({
  event, onServer, onClose,
}) => {
  const { t } = useTranslation();
  // The photo of a photo line is a link, not a fact to read.
  const { changes, photo, ...facts } = event.details ?? {};
  const changed = Object.entries(changes ?? {});

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent onClose={onClose}>
        <SheetHeader>
          <SheetTitle className="pr-8 break-words">{actionText(event.action)}</SheetTitle>
        </SheetHeader>
        <SheetBody className="space-y-4">
          <div className="rounded-lg border p-4 space-y-3 text-sm">
            <DetailRow label={t('activityLog.column.when', 'When')}>{formatDateTimeSeconds(event.created_at)}</DetailRow>
            <DetailRow label={t('activityLog.column.who', 'Who')}>{actorText(event)}</DetailRow>
            {/* The project page is about one project, so it leaves the project out. */}
            <DetailRow label={t('activityLog.column.project', 'Project')}>{onServer && event.project_name}</DetailRow>
            <DetailRow label={t('activityLog.column.item', 'On')}>{itemText(event, onServer)}</DetailRow>
            {typeof photo === 'string' && event.project_id !== null && (
              <Link to={imageHref(event.project_id, photo)} className="inline-block text-primary hover:underline tap-target">
                {t('activityLog.panel.openPhoto', 'Open the photo')}
              </Link>
            )}
            {Object.entries(facts).map(([field, value]) => (
              <DetailRow key={field} label={fieldText(field)}>{valueText(value, field)}</DetailRow>
            ))}
          </div>

          {changed.length > 0 && (
            <div>
              <p className="text-xs text-muted-foreground">{t('activityLog.panel.changes', 'What changed')}</p>
              <div className="mt-1 rounded-lg border p-4 space-y-4 text-sm">
                {changed.map(([field, pair]) => (
                  <div key={field}>
                    <p className="font-medium">{fieldText(field)}</p>
                    {pair === null ? (
                      <p className="text-muted-foreground">
                        {t('activityLog.panel.secretChanged', 'Changed. The value is secret and is not kept.')}
                      </p>
                    ) : (
                      <dl className="mt-1 space-y-1">
                        <DetailRow label={t('activityLog.panel.old', 'Was')}>{valueText(pair[0], field)}</DetailRow>
                        <DetailRow label={t('activityLog.panel.new', 'Now')}>{valueText(pair[1], field)}</DetailRow>
                      </dl>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </SheetBody>
      </SheetContent>
    </Sheet>
  );
};

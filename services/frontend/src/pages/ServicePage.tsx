/**
 * Service page: the one place to see and act on camera service.
 *
 * Two tabs over the same tables, filters and selection as the cameras and
 * sites pages. Open is planned work (overdue first), Done is the service
 * log. Marking a task done logs it as a visit and removes the task, so
 * Done is the one history. Every member can read, scoped to their sites by
 * the API; project admins plan, log and act on selected rows from the bulk
 * bar, and a row click edits a task. Anyone else can mark their own tasks
 * done. The camera and site slide-outs only
 * link here.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarPlus, ClipboardCheck } from 'lucide-react';

import { Card, CardContent } from '../components/ui/Card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { Button } from '../components/ui/Button';
import { StatusPill } from '../components/ui/StatusPill';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { TabStrip } from '../components/ui/TabStrip';
import { BulkActionBar } from '../components/ui/BulkActionBar';
import { SelectAllCheckbox } from '../components/ui/SelectAllCheckbox';
import { SortableHeader, type SortState } from '../components/ui/SortableHeader';
import { FilterBar, type FilterFieldDef, type FilterValue } from '../components/ui/FilterBar';
import { useToast } from '../components/ui/Toaster';
import { AssignTasksDialog, LogVisitDialog, PlanServiceDialog, sharedAssignee } from '../components/service/ServiceDialogs';
import { usePlanService } from '../components/service/usePlanService';
import { siteLabel } from '../components/deployments/format';
import { useBulkSelection } from '../hooks/useBulkSelection';
import { useProject } from '../contexts/ProjectContext';
import { useAuth } from '../hooks/useAuth';
import { apiErrorMessage } from '../api/client';
import { sitesApi } from '../api/sites';
import { camerasApi } from '../api/cameras';
import {
  serviceApi,
  serviceKeys,
  type CompleteFields,
  type ServiceTask,
  type ServiceVisit,
} from '../api/service';
import type { MaintenanceActionType } from '../api/types';
import { ACTION_LABELS, ACTION_TYPES } from '../lib/service-actions';
import { formatDate } from '../utils/datetime';
import { filtersFromSearchParams, filtersToSearchParams, type FilterSchema } from '../lib/filter-url';
import { nextSort } from '../lib/table-sort';
import { usePersistedFilterParams } from '../lib/use-persisted-filter-params';

type Tab = 'open' | 'done';
type TaskColumn = 'site' | 'camera' | 'due' | 'assignee';
type VisitColumn = 'date' | 'site' | 'camera' | 'performer';

// The remembered filters. The tab is not one of them: it is where you are,
// so the sidebar link always opens Open.
const FILTER_SCHEMA: FilterSchema = {
  site: 'string',
  camera: 'string',
  person: 'string',
  action: 'string',
  due: 'string',
  from: 'date',
  to: 'date',
};

const asString = (v: FilterValue): string => (typeof v === 'string' ? v : '');

/** Sort by one value with empty values last, like the cameras table. No
 * column keeps the server order: overdue first for tasks, newest first for visits. */
function sortRows<T>(rows: T[], direction: 'asc' | 'desc', value: ((row: T) => string | null) | null): T[] {
  if (!value) return rows;
  const sign = direction === 'asc' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = value(a);
    const vb = value(b);
    if (va === null || vb === null) return va === vb ? 0 : va === null ? 1 : -1;
    return sign * va.localeCompare(vb, undefined, { sensitivity: 'base' });
  });
}

const TASK_SORT: Record<TaskColumn, (task: ServiceTask) => string | null> = {
  site: (task) => task.site_name,
  camera: (task) => task.camera_label,
  due: (task) => task.due_date,
  assignee: (task) => task.assigned_to_email,
};

const VISIT_SORT: Record<VisitColumn, (v: ServiceVisit) => string | null> = {
  date: (v) => v.event_date,
  site: (v) => v.site_name,
  camera: (v) => v.camera_label,
  performer: (v) => v.performed_by_email,
};

/** In vocabulary order, whatever order they were ticked in. */
const ActionPills: React.FC<{ actions: MaintenanceActionType[] }> = ({ actions }) => (
  <div className="flex flex-wrap gap-1">
    {ACTION_TYPES.filter((a) => actions.includes(a)).map((a) => (
      <span key={a} className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-accent text-accent-foreground">
        {ACTION_LABELS[a]}
      </span>
    ))}
  </div>
);

const NoteCell: React.FC<{ note: string | null }> = ({ note }) =>
  note ? <p className="text-xs whitespace-pre-wrap break-words max-w-xs">{note}</p> : <span className="text-muted-foreground">-</span>;

const RowCheckbox: React.FC<{ label: string; checked: boolean; onToggle: () => void }> = ({ label, checked, onToggle }) => (
  <TableCell className="w-10" onClick={(e) => e.stopPropagation()}>
    <input
      type="checkbox"
      aria-label={label}
      checked={checked}
      onChange={onToggle}
      className="w-4 h-4 cursor-pointer accent-primary"
    />
  </TableCell>
);

export const ServicePage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject, canAdminCurrentProject: canAdmin } = useProject();
  const { user } = useAuth();
  // Someone who is not an admin may mark their own tasks done, the one
  // change they can make here (complete_tasks in routers/service.py).
  const isMine = (task: ServiceTask) => !canAdmin && task.assigned_to_user_id === user?.id;
  const projectId = selectedProject?.id ?? 0;
  const queryClient = useQueryClient();
  const toast = useToast();

  const [searchParams, setSearchParams] = usePersistedFilterParams('service', FILTER_SCHEMA);
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const filterValues: Record<string, FilterValue> = Object.fromEntries(
    Object.keys(FILTER_SCHEMA).map((key) => [key, asString(parsed[key]) || undefined]),
  );
  const f = Object.fromEntries(Object.keys(FILTER_SCHEMA).map((key) => [key, asString(parsed[key])]));
  const tab: Tab = searchParams.get('tab') === 'done' ? 'done' : 'open';

  /** Write filters and tab together; the tab param only exists for Done. */
  const writeParams = (values: Record<string, FilterValue>, nextTab: Tab) => {
    const next = filtersToSearchParams(values, FILTER_SCHEMA);
    if (nextTab === 'done') next.set('tab', 'done');
    setSearchParams(next, { replace: true });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeParams({ ...filterValues, ...patch }, tab);
  const onClearAll = () => writeParams({}, tab);

  const { selected, toggle, clear, setMany } = useBulkSelection();
  const [taskSort, setTaskSort] = useState<SortState<TaskColumn>>({ column: null, direction: 'asc' });
  const [visitSort, setVisitSort] = useState<SortState<VisitColumn>>({ column: null, direction: 'desc' });

  // A selection belongs to one table.
  useEffect(() => clear(), [tab, clear]);

  const { data: tasks, isLoading: tasksLoading } = useQuery({
    queryKey: serviceKeys.tasks(projectId),
    queryFn: () => serviceApi.listTasks(projectId),
    enabled: projectId > 0,
  });
  const { data: visits, isLoading: visitsLoading } = useQuery({
    queryKey: serviceKeys.visits(projectId),
    queryFn: () => serviceApi.listVisits(projectId),
    enabled: projectId > 0,
  });

  // Dialog state. Task lists are snapshots taken when a dialog opens.
  const [planOpen, setPlanOpen] = useState(false);
  const [editTask, setEditTask] = useState<ServiceTask | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  const [doneTasks, setDoneTasks] = useState<ServiceTask[] | null>(null);
  const [assignOpen, setAssignOpen] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const refresh = (what: { tasks?: boolean; visits?: boolean }) => {
    if (what.tasks) queryClient.invalidateQueries({ queryKey: serviceKeys.tasks(projectId) });
    if (what.visits) {
      queryClient.invalidateQueries({ queryKey: serviceKeys.visits(projectId) });
      // "Last service" on the cameras list and slide-out derives from the visits.
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
    }
  };
  const selectedIds = Array.from(selected);

  const planMutation = usePlanService(projectId, () => {
    setPlanOpen(false);
    setEditTask(null);
  });

  const logMutation = useMutation({
    mutationFn: ({ cameraIds, fields }: { cameraIds: number[]; fields: CompleteFields }) =>
      doneTasks
        ? serviceApi.completeTasks(projectId, doneTasks.map((task) => task.id), fields)
        : serviceApi.logVisits(projectId, cameraIds, { ...fields, action_types: fields.action_types ?? [] }),
    onSuccess: () => {
      refresh({ tasks: !!doneTasks, visits: true });
      toast.success(doneTasks
        ? t('service.task.done', {
          count: doneTasks.length,
          defaultValue_one: '{{count}} task done',
          defaultValue_other: '{{count}} tasks done',
        })
        : t('service.visit.logged', 'Visit logged'));
      setLogOpen(false);
      setDoneTasks(null);
      clear();
    },
    onError: (error) => toast.error(t('service.visit.failed', 'Could not log the visit. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  const assignMutation = useMutation({
    mutationFn: ({ assignee, notify }: { assignee: number | null; notify: boolean }) =>
      serviceApi.assignTasks(projectId, selectedIds, assignee, notify),
    onSuccess: () => {
      refresh({ tasks: true });
      toast.success(t('service.assign.done', {
        count: selectedIds.length,
        defaultValue_one: '{{count}} task assigned',
        defaultValue_other: '{{count}} tasks assigned',
      }));
      setAssignOpen(false);
      clear();
    },
    onError: (error) => toast.error(t('service.assign.failed', 'Could not assign the tasks. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  const cancelMutation = useMutation({
    mutationFn: () => serviceApi.cancelTasks(projectId, selectedIds),
    onSuccess: () => {
      refresh({ tasks: true });
      setConfirmCancel(false);
      clear();
    },
    onError: (error) => toast.error(t('service.cancel.failed', 'Could not cancel the tasks. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  const deleteMutation = useMutation({
    mutationFn: () => serviceApi.deleteVisits(projectId, selectedIds),
    onSuccess: () => {
      refresh({ visits: true });
      setConfirmDelete(false);
      clear();
    },
    onError: (error) => toast.error(t('service.delete.failed', 'Could not delete the visits. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  // Sites and cameras come from their own lists (shared with the Sites and
  // Cameras pages, scoped for viewers), so a link to a site or camera
  // without any service still shows its name.
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId),
    enabled: projectId > 0,
  });
  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled: projectId > 0,
  });
  const siteOptions = useMemo(
    () =>
      [...(sites ?? [])]
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((site) => ({ value: String(site.id), label: site.name })),
    [sites],
  );

  // People come from the rows, so the filter only offers who can match.

  const personOptions = useMemo(() => {
    const people = new Map<number, string>();
    (tasks ?? []).forEach((task) => {
      if (task.assigned_to_user_id !== null && task.assigned_to_email) people.set(task.assigned_to_user_id, task.assigned_to_email);
    });
    (visits ?? []).forEach((v) => {
      if (v.performed_by_user_id !== null && v.performed_by_email) people.set(v.performed_by_user_id, v.performed_by_email);
    });
    return [...people.entries()]
      .sort((a, b) => a[1].localeCompare(b[1]))
      .map(([id, email]) => ({ value: String(id), label: email }));
  }, [tasks, visits]);

  const cameraLabel = useMemo(
    () => new Map((cameras ?? []).map((c) => [String(c.id), c.name])),
    [cameras],
  );

  // Shared fields first, then the one that only applies to this tab.
  const fields: FilterFieldDef[] = [
    { kind: 'select', key: 'site', label: t('service.filter.site', 'Site'), options: siteOptions, primary: true },
    { kind: 'select', key: 'person', label: t('service.filter.person', 'Person'), options: personOptions, primary: true },
    {
      kind: 'select',
      key: 'action',
      label: t('service.filter.action', 'Action'),
      options: ACTION_TYPES.map((a) => ({ value: a, label: ACTION_LABELS[a] })),
      primary: true,
    },
    tab === 'open'
      ? { kind: 'select', key: 'due', label: t('service.filter.due', 'Due'), options: [{ value: 'overdue', label: t('service.filter.overdue', 'Overdue') }], primary: true }
      : { kind: 'date-range', fromKey: 'from', toKey: 'to', label: t('service.filter.date', 'Date'), primary: true },
    // Set by the links in the camera slide-out.
    { kind: 'chip', key: 'camera', chipLabel: (id) => t('service.filter.camera', 'Camera {{name}}', { name: cameraLabel.get(id) ?? id }) },
  ];

  const matchesShared = (row: ServiceTask | ServiceVisit, personId: number | null) =>
    (!f.site || String(row.site_id) === f.site) &&
    (!f.camera || String(row.camera_id) === f.camera) &&
    (!f.person || String(personId) === f.person) &&
    (!f.action || row.action_types.includes(f.action as MaintenanceActionType));

  const shownTasks = sortRows(
    (tasks ?? []).filter((task) => matchesShared(task, task.assigned_to_user_id) && (f.due !== 'overdue' || task.overdue)),
    taskSort.direction,
    taskSort.column ? TASK_SORT[taskSort.column] : null,
  );
  const shownVisits = sortRows(
    (visits ?? []).filter(
      (v) =>
        matchesShared(v, v.performed_by_user_id) &&
        (!f.from || v.event_date >= f.from) &&
        (!f.to || v.event_date <= f.to),
    ),
    visitSort.direction,
    visitSort.column ? VISIT_SORT[visitSort.column] : null,
  );

  const rows = tab === 'open' ? (tasks ?? []) : (visits ?? []);
  const shown = tab === 'open' ? shownTasks : shownVisits;
  const loading = tab === 'open' ? tasksLoading : visitsLoading;
  const tabFilterKeys = ['site', 'person', 'action', 'camera', ...(tab === 'open' ? ['due'] : ['from', 'to'])];
  const isFiltered = tabFilterKeys.some((key) => f[key]);

  // AppLayout shows a page only once its project is selected.
  if (!selectedProject) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold mb-0">{t('service.page.title', 'Service')}</h1>
          <p className="text-sm text-gray-600 mt-1">{t('service.page.caption', 'Planned work on your cameras and the visits already done')}</p>
        </div>
        {canAdmin && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => setLogOpen(true)} className="whitespace-nowrap">
              <ClipboardCheck className="h-4 w-4 mr-2" />
              {t('service.visit.log', 'Log visit')}
            </Button>
            <Button onClick={() => setPlanOpen(true)} className="whitespace-nowrap">
              <CalendarPlus className="h-4 w-4 mr-2" />
              {t('service.plan.title', 'Plan service')}
            </Button>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <FilterBar
          fields={fields}
          values={filterValues}
          onChange={onFilterChange}
          onClearAll={onClearAll}
          displayControls={[]}
          displayValues={{}}
          onDisplayChange={() => {}}
        />
        {isFiltered && rows.length > 0 && (
          <p className="text-sm text-muted-foreground">
            {tab === 'open'
              ? t('service.page.tasksShown', '{{shown}} of {{total}} tasks', { shown: shown.length, total: rows.length })
              : t('service.page.visitsShown', '{{shown}} of {{total}} visits', { shown: shown.length, total: rows.length })}
          </p>
        )}
      </div>

      <TabStrip<Tab>
        tabs={[
          { key: 'open', label: t('service.tab.open', 'Open'), count: tasks?.length },
          { key: 'done', label: t('service.tab.done', 'Done') },
        ]}
        value={tab}
        onChange={(key) => writeParams(filterValues, key)}
      />

      {canAdmin && selected.size > 0 && (
        <BulkActionBar
          summary={tab === 'open'
            ? t('service.bulk.tasksSelected', '{{selected}} of {{total}} tasks selected', { selected: selected.size, total: rows.length })
            : t('service.bulk.visitsSelected', '{{selected}} of {{total}} visits selected', { selected: selected.size, total: rows.length })}
          onClear={clear}
        >
          {tab === 'open' ? (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setDoneTasks((tasks ?? []).filter((task) => selected.has(task.id)))}
              >
                {t('service.task.markDone', 'Mark done')}
              </Button>
              <Button variant="outline" size="sm" onClick={() => setAssignOpen(true)}>
                {t('service.assign.button', 'Assign')}
              </Button>
              <Button variant="destructive" size="sm" onClick={() => setConfirmCancel(true)}>
                {t('service.cancel.button', 'Cancel tasks')}
              </Button>
            </>
          ) : (
            <Button variant="destructive" size="sm" onClick={() => setConfirmDelete(true)}>
              {t('common.delete', 'Delete')}
            </Button>
          )}
        </BulkActionBar>
      )}

      {loading ? (
        <p className="py-8 text-center text-muted-foreground">
          {tab === 'open' ? t('service.page.loadingTasks', 'Loading tasks...') : t('service.page.loadingVisits', 'Loading visits...')}
        </p>
      ) : rows.length === 0 ? (
        <p className="py-8 text-center text-muted-foreground">
          {tab === 'done'
            ? t('service.page.noVisits', 'No visits logged yet.')
            : canAdmin
              ? t('service.page.noTasksAdmin', 'Nothing planned. Use Plan service to add work for the next field trip.')
              : t('service.page.noTasks', 'Nothing planned.')}
        </p>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                {tab === 'open' ? (
                  <>
                    <TableHeader>
                      <TableRow>
                        {canAdmin && (
                          <TableHead className="w-10">
                            <SelectAllCheckbox
                              visibleIds={shownTasks.map((task) => task.id)}
                              selected={selected}
                              onToggle={setMany}
                              ariaLabel={t('service.table.selectAllTasks', 'Select all visible tasks')}
                            />
                          </TableHead>
                        )}
                        <TableHead>
                          <SortableHeader label={t('service.column.site', 'Site')} column="site" sort={taskSort} onSort={(c) => setTaskSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.camera', 'Camera ID')} column="camera" sort={taskSort} onSort={(c) => setTaskSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>{t('service.column.actions', 'Actions')}</TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.due', 'Due')} column="due" sort={taskSort} onSort={(c) => setTaskSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.assignedTo', 'Assigned to')} column="assignee" sort={taskSort} onSort={(c) => setTaskSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>{t('service.column.note', 'Note')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {shownTasks.length === 0 && (
                        <TableRow>
                          <TableCell colSpan={canAdmin ? 7 : 6} className="text-center py-8 text-muted-foreground">
                            {t('service.table.noTasksMatch', 'No open tasks match your filters.')}
                          </TableCell>
                        </TableRow>
                      )}
                      {shownTasks.map((task) => (
                        <TableRow
                          key={task.id}
                          className={canAdmin ? 'cursor-pointer' : undefined}
                          onClick={canAdmin ? () => setEditTask(task) : undefined}
                        >
                          {canAdmin && (
                            <RowCheckbox
                              label={t('service.table.selectTask', 'Select task at {{name}}', { name: task.site_name ?? task.camera_label })}
                              checked={selected.has(task.id)}
                              onToggle={() => toggle(task.id)}
                            />
                          )}
                          <TableCell className="font-medium">{siteLabel(task.site_name)}</TableCell>
                          <TableCell>{task.camera_label}</TableCell>
                          <TableCell><ActionPills actions={task.action_types} /></TableCell>
                          <TableCell className="whitespace-nowrap">
                            {task.due_date ? (
                              <div className="flex flex-col items-start gap-1">
                                <span>{formatDate(task.due_date)}</span>
                                {task.overdue && <StatusPill tone="error">{t('service.task.overdue', 'Overdue')}</StatusPill>}
                              </div>
                            ) : (
                              <span className="text-muted-foreground">-</span>
                            )}
                          </TableCell>
                          <TableCell className="text-sm">
                            {isMine(task) ? (
                              <Button variant="outline" size="sm" onClick={() => setDoneTasks([task])}>
                                {t('service.task.markDone', 'Mark done')}
                              </Button>
                            ) : (
                              task.assigned_to_email ?? <span className="text-muted-foreground">{t('service.task.unassigned', 'Nobody yet')}</span>
                            )}
                          </TableCell>
                          <TableCell><NoteCell note={task.note} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </>
                ) : (
                  <>
                    <TableHeader>
                      <TableRow>
                        {canAdmin && (
                          <TableHead className="w-10">
                            <SelectAllCheckbox
                              visibleIds={shownVisits.map((v) => v.id)}
                              selected={selected}
                              onToggle={setMany}
                              ariaLabel={t('service.table.selectAllVisits', 'Select all visible visits')}
                            />
                          </TableHead>
                        )}
                        <TableHead>
                          <SortableHeader label={t('service.column.date', 'Date')} column="date" sort={visitSort} onSort={(c) => setVisitSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.site', 'Site')} column="site" sort={visitSort} onSort={(c) => setVisitSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.camera', 'Camera ID')} column="camera" sort={visitSort} onSort={(c) => setVisitSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>{t('service.column.actions', 'Actions')}</TableHead>
                        <TableHead>
                          <SortableHeader label={t('service.column.performedBy', 'Performed by')} column="performer" sort={visitSort} onSort={(c) => setVisitSort((p) => nextSort(p, c))} />
                        </TableHead>
                        <TableHead>{t('service.column.note', 'Note')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {shownVisits.length === 0 && (
                        <TableRow>
                          <TableCell colSpan={canAdmin ? 7 : 6} className="text-center py-8 text-muted-foreground">
                            {t('service.table.noVisitsMatch', 'No visits match your filters.')}
                          </TableCell>
                        </TableRow>
                      )}
                      {shownVisits.map((visit) => (
                        <TableRow key={visit.id}>
                          {canAdmin && (
                            <RowCheckbox
                              label={t('service.table.selectVisit', 'Select visit at {{name}}', { name: visit.site_name ?? visit.camera_label })}
                              checked={selected.has(visit.id)}
                              onToggle={() => toggle(visit.id)}
                            />
                          )}
                          <TableCell className="whitespace-nowrap">{formatDate(visit.event_date)}</TableCell>
                          <TableCell className="font-medium">{siteLabel(visit.site_name)}</TableCell>
                          <TableCell>{visit.camera_label}</TableCell>
                          <TableCell><ActionPills actions={visit.action_types} /></TableCell>
                          <TableCell className="text-sm">
                            {visit.performed_by_email ?? <span className="text-muted-foreground">-</span>}
                          </TableCell>
                          <TableCell><NoteCell note={visit.note} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </>
                )}
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {/* For everyone: admins log visits and complete any task, others
          complete their own (isMine). */}
      <LogVisitDialog
        open={logOpen || doneTasks !== null}
        onClose={() => {
          setLogOpen(false);
          setDoneTasks(null);
        }}
        projectId={projectId}
        tasks={doneTasks ?? undefined}
        isPending={logMutation.isPending}
        onConfirm={(cameraIds, fields) => logMutation.mutate({ cameraIds, fields })}
      />
      {canAdmin && (
        <>
          <PlanServiceDialog
            open={planOpen || editTask !== null}
            onClose={() => {
              setPlanOpen(false);
              setEditTask(null);
            }}
            projectId={projectId}
            task={editTask}
            isPending={planMutation.isPending}
            onConfirm={(cameraIds, fields) => planMutation.mutate({ taskId: editTask?.id, cameraIds, fields })}
          />
          <AssignTasksDialog
            open={assignOpen}
            onClose={() => setAssignOpen(false)}
            projectId={projectId}
            count={selected.size}
            initialAssignee={sharedAssignee((tasks ?? []).filter((task) => selected.has(task.id)))}
            isPending={assignMutation.isPending}
            onConfirm={(assignee, notify) => assignMutation.mutate({ assignee, notify })}
          />
          <ConfirmDialog
            open={confirmCancel}
            onClose={() => setConfirmCancel(false)}
            onConfirm={() => cancelMutation.mutate()}
            title={t('service.cancel.title', {
              count: selected.size,
              defaultValue_one: 'Cancel {{count}} task?',
              defaultValue_other: 'Cancel {{count}} tasks?',
            })}
            body={t('service.cancel.body', 'Nothing is logged, because the work was not done.')}
            confirmLabel={t('service.cancel.confirm', {
              count: selected.size,
              defaultValue_one: 'Cancel task',
              defaultValue_other: 'Cancel tasks',
            })}
            cancelLabel={t('service.cancel.keep', {
              count: selected.size,
              defaultValue_one: 'Keep task',
              defaultValue_other: 'Keep tasks',
            })}
            variant="destructive"
            isPending={cancelMutation.isPending}
            focusCancel
          />
          <ConfirmDialog
            open={confirmDelete}
            onClose={() => setConfirmDelete(false)}
            onConfirm={() => deleteMutation.mutate()}
            title={t('service.delete.title', {
              count: selected.size,
              defaultValue_one: 'Delete {{count}} visit?',
              defaultValue_other: 'Delete {{count}} visits?',
            })}
            body={t('service.delete.body', 'The visits are removed from the service history. This cannot be undone.')}
            confirmLabel={t('common.delete', 'Delete')}
            variant="destructive"
            isPending={deleteMutation.isPending}
            focusCancel
          />
        </>
      )}
    </div>
  );
};

/**
 * The Service page dialogs: plan (and edit) a task, log a visit or mark
 * tasks done, and assign tasks.
 *
 * Co-located because they share the camera picker, the action checkboxes
 * and the member dropdown, the same reasoning as BulkEditDialogs. Both
 * dialogs only collect values; the page owns the mutations.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../ui/Dialog';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Callout';
import { MultiSelect, type Option } from '../ui/MultiSelect';
import { MapSelectButton, MapSelectDialog } from '../map/MapSelectDialog';
import { camerasApi } from '../../api/cameras';
import { projectsApi } from '../../api/projects';
import type { Camera, MaintenanceActionType } from '../../api/types';
import type { CompleteFields, ServiceTask, TaskFields } from '../../api/service';
import { useAuth } from '../../hooks/useAuth';
import { useProject } from '../../contexts/ProjectContext';
import { ACTION_LABELS, ACTION_TYPES, NOTE_MAX_LENGTH } from '../../lib/service-actions';
import { localToday } from '../../utils/datetime';
import { Select } from '../ui/Select';

const inputClass = 'w-full px-3 py-2 border rounded-md text-sm bg-background'; // eslint-disable-line i18next/no-literal-string

/** "Big Oak North · 8612", site first because people know places, not IMEIs. */
function cameraOptionLabel(camera: Camera): string {
  return camera.current_site ? `${camera.current_site.name} · ${camera.name}` : camera.name;
}

const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div>
    <label className="text-xs text-muted-foreground">{label}</label>
    <div className="mt-1">{children}</div>
  </div>
);

const ActionCheckboxes: React.FC<{
  value: MaintenanceActionType[];
  onChange: (value: MaintenanceActionType[]) => void;
}> = ({ value, onChange }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
    {ACTION_TYPES.map((action) => (
      <label key={action} className="flex items-center gap-2 text-sm cursor-pointer">
        <input
          type="checkbox"
          checked={value.includes(action)}
          onChange={() =>
            onChange(value.includes(action) ? value.filter((a) => a !== action) : [...value, action])
          }
          className="h-4 w-4 cursor-pointer accent-primary"
        />
        {ACTION_LABELS[action]}
      </label>
    ))}
  </div>
);

/** Registered project members, for the assignee and performer dropdowns.
 * Pending invitations have no user id yet.
 *
 * `onlyMember` turns anyone else into nobody: a server admin without a
 * membership, or an assignee who left the project, would otherwise be a
 * hidden value the API refuses. Until the list has loaded, values pass. */
function useMembers(projectId: number, enabled: boolean) {
  const { data, isSuccess } = useQuery({
    queryKey: ['project-users', projectId],
    queryFn: () => projectsApi.getUsers(projectId),
    enabled,
  });
  const members = (data ?? []).filter(
    (u): u is typeof u & { user_id: number } => u.is_registered && u.user_id !== null,
  );
  const onlyMember = (value: number | ''): number | '' =>
    !isSuccess || members.some((m) => m.user_id === value) ? value : '';
  return { members, onlyMember };
}

const MemberSelect: React.FC<{
  value: number | '';
  onChange: (value: number | '') => void;
  members: { user_id: number; email: string }[];
  emptyLabel: string;
}> = ({ value, onChange, members, emptyLabel }) => (
  <Select
    value={value}
    onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))}
  >
    <option value="">{emptyLabel}</option>
    {members.map((m) => (
      <option key={m.user_id} value={m.user_id}>{m.email}</option>
    ))}
  </Select>
);

/** Pick cameras by site name, from a list or on the map. */
const CameraPicker: React.FC<{
  projectId: number;
  enabled: boolean;
  value: number[];
  onChange: (ids: number[]) => void;
}> = ({ projectId, enabled, value, onChange }) => {
  const { t } = useTranslation();
  const [mapOpen, setMapOpen] = useState(false);
  const { data: cameras, isLoading } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled,
  });

  // Cameras with a site first, by site name; cameras without one after.
  const sorted = useMemo(
    () =>
      [...(cameras ?? [])].sort((a, b) => {
        if (!a.current_site !== !b.current_site) return a.current_site ? -1 : 1;
        return cameraOptionLabel(a).localeCompare(cameraOptionLabel(b));
      }),
    [cameras],
  );
  const options: Option[] = sorted.map((c) => ({ value: c.id, label: cameraOptionLabel(c) }));
  const selected = options.filter((o) => value.includes(o.value as number));

  return (
    <div className="flex items-start gap-2">
      <MultiSelect
        options={options}
        value={selected}
        onChange={(next) => onChange(next.map((o) => o.value as number))}
        isLoading={isLoading}
        selectedText={(count) => t('service.plan.camerasSelected', {
          count,
          defaultValue_one: '{{count}} camera selected',
          defaultValue_other: '{{count}} cameras selected',
        })}
        className="flex-1 min-w-0"
      />
      <MapSelectButton onClick={() => setMapOpen(true)} />
      <MapSelectDialog
        open={mapOpen}
        onClose={() => setMapOpen(false)}
        rows="camera"
        items={sorted.map((c) => ({
          id: c.id,
          label: cameraOptionLabel(c),
          latitude: c.location?.lat ?? null,
          longitude: c.location?.lon ?? null,
        }))}
        initialSelected={new Set(value)}
        onConfirm={(on) => {
          onChange(on);
          setMapOpen(false);
        }}
      />
    </div>
  );
};

// ---------------------------------------------------------------------------
// Plan or edit a task
// ---------------------------------------------------------------------------

interface PlanServiceDialogProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  // Set when editing; the camera is then fixed.
  task?: ServiceTask | null;
  /** Cameras to start with, from a selection on the Cameras or Sites page. */
  initialCameraIds?: number[];
  /** A line above the fields, e.g. which selected sites have no camera. */
  notice?: string;
  isPending: boolean;
  onConfirm: (cameraIds: number[], fields: TaskFields) => void;
}

export const PlanServiceDialog: React.FC<PlanServiceDialogProps> = ({
  open, onClose, projectId, task, initialCameraIds, notice, isPending, onConfirm,
}) => {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { members, onlyMember } = useMembers(projectId, open);
  const [cameraIds, setCameraIds] = useState<number[]>([]);
  const [actions, setActions] = useState<MaintenanceActionType[]>([]);
  const [dueDate, setDueDate] = useState('');
  const [assigneeState, setAssignee] = useState<number | ''>('');
  const [notify, setNotify] = useState(false);
  const [note, setNote] = useState('');

  useEffect(() => {
    if (!open) return;
    setCameraIds(task ? [task.camera_id] : (initialCameraIds ?? []));
    setActions(task?.action_types ?? []);
    setDueDate(task?.due_date ?? '');
    setAssignee(task?.assigned_to_user_id ?? '');
    setNotify(false);
    setNote(task?.note ?? '');
  }, [open, task, initialCameraIds]);

  const assignee = onlyMember(assigneeState);
  const canEmail = assignee !== '' && assignee !== user?.id;
  const canConfirm = cameraIds.length > 0 && actions.length > 0 && !isPending;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>
            {task
              ? t('service.plan.editTitle', 'Edit task for {{name}}', { name: task.site_name ?? task.camera_label })
              : t('service.plan.title', 'Plan service')}
          </DialogTitle>
          <DialogDescription>
            {task
              ? t('service.plan.editHelp', 'Change what needs doing, when, or who does it.')
              : t('service.plan.help', 'One task is made for every camera you pick. Mark each one done when the work is finished.')}
          </DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-4">
          {notice && <Callout variant="info">{notice}</Callout>}
          {!task && (
            <Field label={t('service.field.cameras', 'Cameras')}>
              <CameraPicker projectId={projectId} enabled={open} value={cameraIds} onChange={setCameraIds} />
            </Field>
          )}
          <Field label={t('service.field.actions', 'Actions')}>
            <ActionCheckboxes value={actions} onChange={setActions} />
          </Field>
          <Field label={t('service.field.dueDate', 'Due date')}>
            <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className={inputClass} />
          </Field>
          <Field label={t('service.field.assignedTo', 'Assigned to')}>
            <MemberSelect value={assignee} onChange={setAssignee} members={members} emptyLabel={t('service.task.unassigned', 'Nobody yet')} />
          </Field>
          {canEmail && (
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={notify}
                onChange={(e) => setNotify(e.target.checked)}
                className="h-4 w-4 cursor-pointer accent-primary"
              />
              {t('service.field.sendEmail', 'Send email to assignee')}
            </label>
          )}
          <Field label={t('service.field.note', 'Note')}>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t('service.plan.notePlaceholder', 'Optional, e.g. bramble grows in front of the lens')}
              className={inputClass}
              rows={2}
              maxLength={NOTE_MAX_LENGTH}
            />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button
            disabled={!canConfirm}
            onClick={() =>
              onConfirm(cameraIds, {
                action_types: actions,
                note: note.trim() || null,
                due_date: dueDate || null,
                assigned_to_user_id: assignee === '' ? null : assignee,
                notify: canEmail && notify,
              })
            }
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {task
              ? t('service.plan.save', 'Save task')
              : cameraIds.length > 1
                ? t('service.plan.submitMany', {
                  count: cameraIds.length,
                  defaultValue_one: 'Plan {{count}} task',
                  defaultValue_other: 'Plan {{count}} tasks',
                })
                : t('service.plan.submit', 'Plan task')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

// ---------------------------------------------------------------------------
// Log a visit, or mark tasks done
// ---------------------------------------------------------------------------

/** The person all the tasks share, else nobody. */
export function sharedAssignee(tasks: ServiceTask[]): number | '' {
  const ids = new Set(tasks.map((task) => task.assigned_to_user_id));
  const [only] = [...ids];
  return ids.size === 1 && only !== null ? only : '';
}

interface LogVisitDialogProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  /** Set when marking tasks done. One task shows its planned actions and
   * note to adjust; several keep their own and only share date and person. */
  tasks?: ServiceTask[];
  isPending: boolean;
  onConfirm: (cameraIds: number[], fields: CompleteFields) => void;
}

export const LogVisitDialog: React.FC<LogVisitDialogProps> = ({
  open, onClose, projectId, tasks, isPending, onConfirm,
}) => {
  const { t } = useTranslation();
  const { user } = useAuth();
  // Someone who is not an admin only completes their own task, as
  // themselves (the server holds them to it), so there is no one to pick.
  const { canAdminCurrentProject: canAdmin } = useProject();
  const { members, onlyMember } = useMembers(projectId, open && canAdmin);
  const completing = tasks !== undefined && tasks.length > 0;
  const single = completing && tasks.length === 1 ? tasks[0] : null;
  const showDetails = !completing || single !== null;

  const [cameraIds, setCameraIds] = useState<number[]>([]);
  const [date, setDate] = useState(localToday());
  const [actions, setActions] = useState<MaintenanceActionType[]>([]);
  const [performedBy, setPerformedBy] = useState<number | ''>('');
  const [note, setNote] = useState('');

  useEffect(() => {
    if (!open) return;
    setCameraIds([]);
    setDate(localToday());
    setActions(single?.action_types ?? []);
    setPerformedBy(completing ? sharedAssignee(tasks) : (user?.id ?? ''));
    setNote(single?.note ?? '');
  }, [open, tasks, single, completing, user?.id]);

  // The default performer is you or the assignee, if still a member.
  const performer = onlyMember(performedBy);

  // The server rejects future dates against its own timezone; catch the
  // obvious case here, the server stays the source of truth at midnight.
  const dateInFuture = date !== '' && date > localToday();
  const canConfirm =
    (completing || cameraIds.length > 0) &&
    (!showDetails || actions.length > 0) &&
    date !== '' &&
    !dateInFuture &&
    !isPending;

  const title = !completing
    ? t('service.visit.log', 'Log visit')
    : single
      ? t('service.visit.doneTitle', 'Mark done at {{name}}', { name: single.site_name ?? single.camera_label })
      : t('service.visit.doneTitleMany', {
        count: tasks.length,
        defaultValue_one: 'Mark {{count}} task done',
        defaultValue_other: 'Mark {{count}} tasks done',
      });
  const description = !completing
    ? t('service.visit.logHelp', 'One visit with the same date and actions is logged on every camera you pick.')
    : single
      ? t('service.visit.doneHelp', 'The task moves to Done with what was actually done.')
      : t('service.visit.doneHelpMany', 'Each task moves to Done with its own planned actions and note.');

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-4">
          {!completing && (
            <Field label={t('service.field.cameras', 'Cameras')}>
              <CameraPicker projectId={projectId} enabled={open} value={cameraIds} onChange={setCameraIds} />
            </Field>
          )}
          <Field label={t('service.field.date', 'Date')}>
            <input
              type="date"
              value={date}
              max={localToday()}
              onChange={(e) => setDate(e.target.value)}
              className={inputClass}
            />
            {dateInFuture && <p className="text-xs text-destructive mt-1">{t('service.visit.dateInFuture', 'The date cannot be in the future.')}</p>}
          </Field>
          {showDetails && (
            <Field label={t('service.field.actions', 'Actions')}>
              <ActionCheckboxes value={actions} onChange={setActions} />
            </Field>
          )}
          {canAdmin && (
            <Field label={t('service.field.performedBy', 'Performed by')}>
              <MemberSelect value={performer} onChange={setPerformedBy} members={members} emptyLabel={t('service.visit.noPerformer', 'Not specified')} />
            </Field>
          )}
          {showDetails && (
            <Field label={t('service.field.note', 'Note')}>
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder={t('service.visit.notePlaceholder', 'Optional, e.g. lens fogged up, replaced the desiccant')}
                className={inputClass}
                rows={2}
                maxLength={NOTE_MAX_LENGTH}
              />
            </Field>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button
            disabled={!canConfirm}
            onClick={() =>
              onConfirm(cameraIds, {
                event_date: date,
                performed_by_user_id: !canAdmin ? (user?.id ?? null) : performer === '' ? null : performer,
                action_types: showDetails ? actions : null,
                note: showDetails ? note.trim() || null : null,
              })
            }
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {completing ? t('service.task.markDone', 'Mark done') : t('service.visit.log', 'Log visit')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

// ---------------------------------------------------------------------------
// Assign tasks
// ---------------------------------------------------------------------------

interface AssignTasksDialogProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  count: number;
  /** The selection's shared assignee, so confirming unchanged changes nothing. */
  initialAssignee: number | '';
  isPending: boolean;
  onConfirm: (assignedToUserId: number | null, notify: boolean) => void;
}

export const AssignTasksDialog: React.FC<AssignTasksDialogProps> = ({
  open, onClose, projectId, count, initialAssignee, isPending, onConfirm,
}) => {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { members, onlyMember } = useMembers(projectId, open);
  const [assigneeState, setAssignee] = useState<number | ''>('');
  const [notify, setNotify] = useState(false);

  useEffect(() => {
    if (!open) return;
    setAssignee(initialAssignee);
    setNotify(false);
  }, [open, initialAssignee]);

  const assignee = onlyMember(assigneeState);
  const canEmail = assignee !== '' && assignee !== user?.id;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>
            {t('service.assign.title', {
              count,
              defaultValue_one: 'Assign {{count}} task',
              defaultValue_other: 'Assign {{count}} tasks',
            })}
          </DialogTitle>
          <DialogDescription>{t('service.assign.help', 'Every selected task goes to the same person. Pick nobody to unassign them.')}</DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-4">
          <Field label={t('service.field.assignedTo', 'Assigned to')}>
            <MemberSelect value={assignee} onChange={setAssignee} members={members} emptyLabel={t('service.assign.nobody', 'Nobody')} />
          </Field>
          {canEmail && (
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={notify}
                onChange={(e) => setNotify(e.target.checked)}
                className="h-4 w-4 cursor-pointer accent-primary"
              />
              {t('service.field.sendEmail', 'Send email to assignee')}
            </label>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button disabled={isPending} onClick={() => onConfirm(assignee === '' ? null : assignee, canEmail && notify)}>
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {t('service.assign.button', 'Assign')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

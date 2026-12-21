/**
 * The words of the activity log: what each action is called, the name of
 * each type of action, and the readable name of a changed field.
 *
 * The server stores codes, never sentences (services/api/utils/activity.py),
 * so a line follows the language of whoever reads it. A new action code
 * needs a text here: tests/api/test_activity_guard.py fails without one.
 * A field without a name shows its database name, so a new field never
 * breaks the page.
 */
import { t } from 'i18next';
import { formatDate, formatDateTime } from '../utils/datetime';
import { attributeLabel, normalizeLabel } from '../utils/labels';
import { formatNumber, formatPercent } from '../utils/numbers';

// One text per action code of the server, in the order of ACTIONS there.
const ACTION_TEXT: Record<string, string> = {
  'verification.save': t('activityLog.action.verificationSave', 'Photo verified'),
  'verification.remove': t('activityLog.action.verificationRemove', 'Photo set to not verified'),
  'photo.hide': t('activityLog.action.photoHide', 'Photos hidden'),
  'photo.unhide': t('activityLog.action.photoUnhide', 'Photos shown again'),
  'photo.delete': t('activityLog.action.photoDelete', 'Photos deleted'),
  'photo.flag': t('activityLog.action.photoFlag', 'Photo flagged for review'),
  'photo.unflag': t('activityLog.action.photoUnflag', 'Review flag taken off'),
  'photo.tags': t('activityLog.action.photoTags', 'Photo tags changed'),
  'photo.notes': t('activityLog.action.photoNotes', 'Photo notes changed'),
  'camera.create': t('activityLog.action.cameraCreate', 'Camera added'),
  'camera.update': t('activityLog.action.cameraUpdate', 'Camera changed'),
  'camera.delete': t('activityLog.action.cameraDelete', 'Cameras deleted'),
  'camera.retire': t('activityLog.action.cameraRetire', 'Cameras retired'),
  'camera.import': t('activityLog.action.cameraImport', 'Cameras imported from a file'),
  'camera.tags_add': t('activityLog.action.cameraTagsAdd', 'Tags added to cameras'),
  'camera.tags_remove': t('activityLog.action.cameraTagsRemove', 'Tags removed from cameras'),
  'camera.sim_expiry': t('activityLog.action.cameraSimExpiry', 'SIM end date set'),
  'camera.notes': t('activityLog.action.cameraNotes', 'Camera notes set'),
  'camera.reference_add': t('activityLog.action.cameraReferenceAdd', 'Reference photo added'),
  'camera.reference_delete': t('activityLog.action.cameraReferenceDelete', 'Reference photo deleted'),
  'site.create': t('activityLog.action.siteCreate', 'Site added'),
  'site.update': t('activityLog.action.siteUpdate', 'Site changed'),
  'site.delete': t('activityLog.action.siteDelete', 'Site deleted'),
  'site.merge': t('activityLog.action.siteMerge', 'Site merged into another'),
  'site.import': t('activityLog.action.siteImport', 'Sites imported from a file'),
  'site.tags_add': t('activityLog.action.siteTagsAdd', 'Tags added to sites'),
  'site.tags_remove': t('activityLog.action.siteTagsRemove', 'Tags removed from sites'),
  'site.tag_rename': t('activityLog.action.siteTagRename', 'Site tag renamed'),
  'site.tag_delete': t('activityLog.action.siteTagDelete', 'Site tag deleted'),
  'site.notes': t('activityLog.action.siteNotes', 'Site notes set'),
  'site.habitat': t('activityLog.action.siteHabitat', 'Habitat set'),
  'site.group_create': t('activityLog.action.siteGroupCreate', 'Merged site added'),
  'site.group_rename': t('activityLog.action.siteGroupRename', 'Merged site renamed'),
  'site.group_delete': t('activityLog.action.siteGroupDelete', 'Merged site deleted'),
  'site.group_sites': t('activityLog.action.siteGroupSites', 'Sites of a merged site changed'),
  'deployment.statement_add': t('activityLog.action.deploymentStatementAdd', 'Deployment corrected'),
  'deployment.statement_remove': t('activityLog.action.deploymentStatementRemove', 'Deployment correction removed'),
  'deployment.check': t('activityLog.action.deploymentCheck', 'Deployment marked as right'),
  'deployment.uncheck': t('activityLog.action.deploymentUncheck', 'Deployment no longer marked as right'),
  'deployment.not_moved': t('activityLog.action.deploymentNotMoved', 'Camera marked as not moved'),
  'service.visits_add': t('activityLog.action.serviceVisitsAdd', 'Service visits logged'),
  'service.visits_delete': t('activityLog.action.serviceVisitsDelete', 'Service visits deleted'),
  'service.tasks_plan': t('activityLog.action.serviceTasksPlan', 'Service tasks planned'),
  'service.task_update': t('activityLog.action.serviceTaskUpdate', 'Service task changed'),
  'service.tasks_assign': t('activityLog.action.serviceTasksAssign', 'Service tasks assigned'),
  'service.tasks_cancel': t('activityLog.action.serviceTasksCancel', 'Service tasks cancelled'),
  'service.tasks_complete': t('activityLog.action.serviceTasksComplete', 'Service tasks completed'),
  'project.create': t('activityLog.action.projectCreate', 'Project created'),
  'project.update': t('activityLog.action.projectUpdate', 'Project settings changed'),
  'project.delete': t('activityLog.action.projectDelete', 'Project deleted'),
  'project.taxonomy': t('activityLog.action.projectTaxonomy', 'Species label list replaced'),
  'project.image_add': t('activityLog.action.projectImageAdd', 'Project image set'),
  'project.image_delete': t('activityLog.action.projectImageDelete', 'Project image removed'),
  'project.document_add': t('activityLog.action.projectDocumentAdd', 'Document added'),
  'project.document_delete': t('activityLog.action.projectDocumentDelete', 'Document deleted'),
  'member.add': t('activityLog.action.memberAdd', 'User added'),
  'member.invite': t('activityLog.action.memberInvite', 'User invited'),
  'member.join': t('activityLog.action.memberJoin', 'Invitation accepted'),
  'member.role': t('activityLog.action.memberRole', 'Role or sites of a user changed'),
  'member.remove': t('activityLog.action.memberRemove', 'User removed'),
  'member.invitation_update': t('activityLog.action.memberInvitationUpdate', 'Invitation changed'),
  'member.invitation_cancel': t('activityLog.action.memberInvitationCancel', 'Invitation cancelled'),
  'member.two_factor_reset': t('activityLog.action.memberTwoFactorReset', 'Two-factor login reset'),
  'member.server_admin_add': t('activityLog.action.memberServerAdminAdd', 'Server admin added'),
  'member.server_admin_remove': t('activityLog.action.memberServerAdminRemove', 'Server admin removed'),
  'server.settings': t('activityLog.action.serverSettings', 'Server settings changed'),
  'server.telegram_set': t('activityLog.action.serverTelegramSet', 'Telegram bot set up'),
  'server.telegram_remove': t('activityLog.action.serverTelegramRemove', 'Telegram bot removed'),
  'server.rejected_delete': t('activityLog.action.serverRejectedDelete', 'Rejected files deleted'),
  'server.rejected_reprocess': t('activityLog.action.serverRejectedReprocess', 'Rejected files processed again'),
  'server.upload_file_delete': t('activityLog.action.serverUploadFileDelete', 'File deleted from the upload folder'),
  'integration.configure': t('activityLog.action.integrationConfigure', 'Integration set up'),
  'integration.remove': t('activityLog.action.integrationRemove', 'Integration removed'),
  'integration.key_create': t('activityLog.action.integrationKeyCreate', 'API key created'),
  'integration.key_revoke': t('activityLog.action.integrationKeyRevoke', 'API key revoked'),
  'upload.create': t('activityLog.action.uploadCreate', 'Bulk upload started'),
  'upload.finalize': t('activityLog.action.uploadFinalize', 'Bulk upload finished'),
  'upload.cancel': t('activityLog.action.uploadCancel', 'Bulk upload stopped'),
  'upload.photos_delete': t('activityLog.action.uploadPhotosDelete', 'Photos of a bulk upload deleted'),
  'upload.discard': t('activityLog.action.uploadDiscard', 'Bulk upload removed from the list'),
};

// The types of action, the part of a code before the dot, in the order of
// the filter.
const GROUP_TEXT: Record<string, string> = {
  verification: t('activityLog.group.verification', 'Verifications'),
  photo: t('activityLog.group.photo', 'Photos'),
  camera: t('activityLog.group.camera', 'Cameras'),
  site: t('activityLog.group.site', 'Sites'),
  deployment: t('activityLog.group.deployment', 'Deployments'),
  service: t('activityLog.group.service', 'Service'),
  upload: t('activityLog.group.upload', 'Bulk uploads'),
  project: t('activityLog.group.project', 'Project'),
  member: t('activityLog.group.member', 'Users'),
  integration: t('activityLog.group.integration', 'Integrations and API keys'),
  server: t('activityLog.group.server', 'Server'),
};

// The readable name of a field in the details of a line: the columns whose
// changes are kept, and what an action adds of its own. A field that is not
// here shows its database name.
const FIELD_TEXT: Record<string, string> = {
  // Photos
  verified_by: t('activityLog.field.verifiedBy', 'Verified by'),
  observations: t('activityLog.field.observations', 'Animals'),
  needs_review: t('activityLog.field.needsReview', 'Needs review'),
  tags: t('activityLog.field.tags', 'Tags'),
  notes: t('activityLog.field.notes', 'Notes'),
  filters: t('activityLog.field.filters', 'Chosen by filter'),
  keep_records: t('activityLog.field.keepRecords', 'Records kept'),
  count: t('activityLog.field.count', 'Number'),
  // Project
  name: t('activityLog.field.name', 'Name'),
  description: t('activityLog.field.description', 'Description'),
  included_species: t('activityLog.field.includedSpecies', 'Species list'),
  detection_threshold: t('activityLog.field.detectionThreshold', 'Detection threshold'),
  classification_thresholds: t('activityLog.field.classificationThresholds', 'Species thresholds'),
  blur_people: t('activityLog.field.blurPeople', 'Blur people'),
  blur_vehicles: t('activityLog.field.blurVehicles', 'Blur vehicles'),
  delete_people: t('activityLog.field.deletePeople', 'Delete photos of people'),
  delete_vehicles: t('activityLog.field.deleteVehicles', 'Delete photos of vehicles'),
  independence_interval_minutes: t('activityLog.field.independenceInterval', 'Independence interval in minutes'),
  require_two_factor: t('activityLog.field.requireTwoFactor', 'Two-factor login required'),
  label_language: t('activityLog.field.labelLanguage', 'Language of species names'),
  model: t('activityLog.field.model', 'Model'),
  cameras: t('activityLog.field.cameras', 'Cameras'),
  labels: t('activityLog.field.labels', 'Labels'),
  labels_added: t('activityLog.field.labelsAdded', 'Labels added'),
  labels_removed: t('activityLog.field.labelsRemoved', 'Labels removed'),
  photos_relabelled: t('activityLog.field.photosRelabelled', 'Photos relabelled'),
  file: t('activityLog.field.file', 'File'),
  // Users
  role: t('activityLog.field.role', 'Role'),
  sites: t('activityLog.field.sites', 'Sites'),
  // Cameras and sites
  custom_fields: t('activityLog.field.customFields', 'Custom fields'),
  sim_expiry_date: t('activityLog.field.simExpiryDate', 'SIM end date'),
  habitat_type: t('activityLog.field.habitatType', 'Habitat'),
  into: t('activityLog.field.into', 'Merged into'),
  tag: t('activityLog.field.tag', 'Tag'),
  // Deployments and service
  camera: t('activityLog.field.camera', 'Camera'),
  site: t('activityLog.field.site', 'Site'),
  from: t('activityLog.field.from', 'From'),
  until: t('activityLog.field.until', 'Until'),
  date: t('activityLog.field.date', 'Date'),
  due: t('activityLog.field.due', 'Due'),
  actions: t('activityLog.field.actions', 'Work'),
  note: t('activityLog.field.note', 'Note'),
  performed_by: t('activityLog.field.performedBy', 'Done by'),
  assigned_to: t('activityLog.field.assignedTo', 'Assigned to'),
  upload: t('activityLog.field.upload', 'Upload'),
  files: t('activityLog.field.files', 'Files'),
  // Server, integrations and keys
  timezone: t('activityLog.field.timezone', 'Timezone'),
  language: t('activityLog.field.language', 'Language'),
  notify_backup_failures: t('activityLog.field.notifyBackupFailures', 'Email when a backup fails'),
  notify_cold_tier_failures: t('activityLog.field.notifyColdTierFailures', 'Email when cold storage fails'),
  notify_security_failures: t('activityLog.field.notifySecurityFailures', 'Email when a security check fails'),
  scopes: t('activityLog.field.scopes', 'Permissions'),
  expires_at: t('activityLog.field.expiresAt', 'End date'),
  'config.api_key': t('activityLog.field.apiKey', 'API key'),
  'config.username': t('activityLog.field.username', 'User name'),
  'config.password': t('activityLog.field.password', 'Password'),
  'config.email': t('activityLog.field.email', 'Email'),
  'config.token': t('activityLog.field.token', 'Access token'),
  'config.group_id': t('activityLog.field.groupId', 'Group'),
  'config.group_name': t('activityLog.field.groupName', 'Group name'),
};

/** What an action is called. A code this page does not know shows as it is. */
export const actionText = (action: string): string => ACTION_TEXT[action] ?? action;

/** The readable name of a field, or its database name. */
export const fieldText = (field: string): string => FIELD_TEXT[field] ?? field;

/** The options of the type filter. A project has no server events. */
export const groupOptions = (withServer: boolean): Array<{ value: string; label: string }> =>
  Object.entries(GROUP_TEXT)
    .filter(([group]) => withServer || group !== 'server')
    .map(([value, label]) => ({ value, label }));

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const ISO_MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

// Between the items of a list. Not a comma: a site is often named after its
// coordinates. The server joins the names of a line the same way
// (NAME_SEPARATOR in utils/activity.py).
const listText = (items: string[]): string =>
  items.length === 0 ? t('activityLog.value.empty', 'Empty') : items.join('; ');

/** One animal of a verification: "Fallow deer (2), Female", named as the
 * photo window names the species and what was filled in about it. */
function animalText(animal: Record<string, unknown>): string {
  const { species, count, ...more } = animal;
  return [
    `${normalizeLabel(String(species))} (${valueText(count)})`,
    ...Object.values(more).map((value) => attributeLabel(String(value))),
  ].join(', ');
}

/** Stored labels, each under the name the project shows it with. */
const labelsText = (labels: unknown[]): string => listText(labels.map((label) => normalizeLabel(String(label))));

/** Species thresholds: the default, then each species under its shown name. */
function thresholdsText(value: unknown): string {
  const { default: fallback, overrides } = value as { default: number; overrides?: Record<string, number> };
  return [
    t('activityLog.value.defaultThreshold', 'Default {{value}}', { value: formatPercent(fallback) }),
    ...Object.entries(overrides ?? {}).map(([label, share]) => `${normalizeLabel(label)} ${formatPercent(share)}`),
  ].join('; ');
}

// What an empty value means, for a field where it is not just "Empty".
const EMPTY_TEXT: Record<string, string> = {
  included_species: t('activityLog.value.allSpecies', 'All species'),
};

// The fields whose value needs more than the general rules of valueText:
// shares that the app shows as a percentage, and stored labels, which a
// project shows under its own names.
const FIELD_VALUE: Record<string, (value: unknown) => string> = {
  detection_threshold: (value) => formatPercent(value as number),
  classification_thresholds: thresholdsText,
  observations: (animals) => listText((animals as Record<string, unknown>[]).map(animalText)),
  // An empty species list means every species of the model, as no list does.
  included_species: (labels) => ((labels as unknown[]).length ? labelsText(labels as unknown[]) : EMPTY_TEXT.included_species),
  labels_added: (labels) => labelsText(labels as unknown[]),
  labels_removed: (labels) => labelsText(labels as unknown[]),
};

/**
 * A stored value as text, with numbers and dates as the rest of the app
 * writes them. Pass the field the value belongs to: some fields have a
 * rule of their own (FIELD_VALUE).
 */
export function valueText(value: unknown, field?: string): string {
  if (value === null || value === undefined || value === '') {
    return (field && EMPTY_TEXT[field]) || t('activityLog.value.empty', 'Empty');
  }
  if (field && field in FIELD_VALUE) return FIELD_VALUE[field](value);
  if (value === true) return t('common.yes', 'Yes');
  if (value === false) return t('common.no', 'No');
  if (typeof value === 'number') return formatNumber(value);
  // The server writes a day as 2026-03-02 and a moment with its time after it.
  if (typeof value === 'string' && ISO_DAY.test(value)) return formatDate(value);
  if (typeof value === 'string' && ISO_MOMENT.test(value)) return formatDateTime(value);
  if (Array.isArray(value)) return listText(value.map((item) => valueText(item)));
  if (typeof value === 'object') {
    return Object.entries(value).map(([key, item]) => `${fieldText(key)} ${valueText(item)}`).join(', ');
  }
  return String(value);
}

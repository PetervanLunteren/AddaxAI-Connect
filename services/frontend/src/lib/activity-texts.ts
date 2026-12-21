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
  'verification.save': t('activity.action.verificationSave', 'Photo verified'),
  'verification.remove': t('activity.action.verificationRemove', 'Photo set to not verified'),
  'photo.hide': t('activity.action.photoHide', 'Photos hidden'),
  'photo.unhide': t('activity.action.photoUnhide', 'Photos shown again'),
  'photo.delete': t('activity.action.photoDelete', 'Photos deleted'),
  'photo.flag': t('activity.action.photoFlag', 'Photo flagged for review'),
  'photo.unflag': t('activity.action.photoUnflag', 'Review flag taken off'),
  'photo.tags': t('activity.action.photoTags', 'Photo tags changed'),
  'photo.notes': t('activity.action.photoNotes', 'Photo notes changed'),
  'camera.create': t('activity.action.cameraCreate', 'Camera added'),
  'camera.update': t('activity.action.cameraUpdate', 'Camera changed'),
  'camera.delete': t('activity.action.cameraDelete', 'Cameras deleted'),
  'camera.retire': t('activity.action.cameraRetire', 'Cameras retired'),
  'camera.import': t('activity.action.cameraImport', 'Cameras imported from a file'),
  'camera.tags_add': t('activity.action.cameraTagsAdd', 'Tags added to cameras'),
  'camera.tags_remove': t('activity.action.cameraTagsRemove', 'Tags removed from cameras'),
  'camera.sim_expiry': t('activity.action.cameraSimExpiry', 'SIM end date set'),
  'camera.notes': t('activity.action.cameraNotes', 'Camera notes set'),
  'camera.reference_add': t('activity.action.cameraReferenceAdd', 'Reference photo added'),
  'camera.reference_delete': t('activity.action.cameraReferenceDelete', 'Reference photo deleted'),
  'site.create': t('activity.action.siteCreate', 'Site added'),
  'site.update': t('activity.action.siteUpdate', 'Site changed'),
  'site.delete': t('activity.action.siteDelete', 'Site deleted'),
  'site.merge': t('activity.action.siteMerge', 'Site merged into another'),
  'site.import': t('activity.action.siteImport', 'Sites imported from a file'),
  'site.tags_add': t('activity.action.siteTagsAdd', 'Tags added to sites'),
  'site.tags_remove': t('activity.action.siteTagsRemove', 'Tags removed from sites'),
  'site.tag_rename': t('activity.action.siteTagRename', 'Site tag renamed'),
  'site.tag_delete': t('activity.action.siteTagDelete', 'Site tag deleted'),
  'site.notes': t('activity.action.siteNotes', 'Site notes set'),
  'site.habitat': t('activity.action.siteHabitat', 'Habitat set'),
  'site.group_create': t('activity.action.siteGroupCreate', 'Merged site added'),
  'site.group_rename': t('activity.action.siteGroupRename', 'Merged site renamed'),
  'site.group_delete': t('activity.action.siteGroupDelete', 'Merged site deleted'),
  'site.group_sites': t('activity.action.siteGroupSites', 'Sites of a merged site changed'),
  'deployment.statement_add': t('activity.action.deploymentStatementAdd', 'Deployment corrected'),
  'deployment.statement_remove': t('activity.action.deploymentStatementRemove', 'Deployment correction removed'),
  'deployment.check': t('activity.action.deploymentCheck', 'Deployment marked as right'),
  'deployment.uncheck': t('activity.action.deploymentUncheck', 'Deployment no longer marked as right'),
  'deployment.not_moved': t('activity.action.deploymentNotMoved', 'Camera marked as not moved'),
  'service.visits_add': t('activity.action.serviceVisitsAdd', 'Service visits logged'),
  'service.visits_delete': t('activity.action.serviceVisitsDelete', 'Service visits deleted'),
  'service.tasks_plan': t('activity.action.serviceTasksPlan', 'Service tasks planned'),
  'service.task_update': t('activity.action.serviceTaskUpdate', 'Service task changed'),
  'service.tasks_assign': t('activity.action.serviceTasksAssign', 'Service tasks assigned'),
  'service.tasks_cancel': t('activity.action.serviceTasksCancel', 'Service tasks cancelled'),
  'service.tasks_complete': t('activity.action.serviceTasksComplete', 'Service tasks completed'),
  'project.create': t('activity.action.projectCreate', 'Project created'),
  'project.update': t('activity.action.projectUpdate', 'Project settings changed'),
  'project.delete': t('activity.action.projectDelete', 'Project deleted'),
  'project.taxonomy': t('activity.action.projectTaxonomy', 'Species label list replaced'),
  'project.image_add': t('activity.action.projectImageAdd', 'Project image set'),
  'project.image_delete': t('activity.action.projectImageDelete', 'Project image removed'),
  'project.document_add': t('activity.action.projectDocumentAdd', 'Document added'),
  'project.document_delete': t('activity.action.projectDocumentDelete', 'Document deleted'),
  'member.add': t('activity.action.memberAdd', 'User added'),
  'member.invite': t('activity.action.memberInvite', 'User invited'),
  'member.join': t('activity.action.memberJoin', 'Invitation accepted'),
  'member.role': t('activity.action.memberRole', 'Role or sites of a user changed'),
  'member.remove': t('activity.action.memberRemove', 'User removed'),
  'member.invitation_update': t('activity.action.memberInvitationUpdate', 'Invitation changed'),
  'member.invitation_cancel': t('activity.action.memberInvitationCancel', 'Invitation cancelled'),
  'member.two_factor_reset': t('activity.action.memberTwoFactorReset', 'Two-factor login reset'),
  'member.server_admin_add': t('activity.action.memberServerAdminAdd', 'Server admin added'),
  'member.server_admin_remove': t('activity.action.memberServerAdminRemove', 'Server admin removed'),
  'server.settings': t('activity.action.serverSettings', 'Server settings changed'),
  'server.telegram_set': t('activity.action.serverTelegramSet', 'Telegram bot set up'),
  'server.telegram_remove': t('activity.action.serverTelegramRemove', 'Telegram bot removed'),
  'server.rejected_delete': t('activity.action.serverRejectedDelete', 'Rejected files deleted'),
  'server.rejected_reprocess': t('activity.action.serverRejectedReprocess', 'Rejected files processed again'),
  'server.upload_file_delete': t('activity.action.serverUploadFileDelete', 'File deleted from the upload folder'),
  'integration.configure': t('activity.action.integrationConfigure', 'Integration set up'),
  'integration.remove': t('activity.action.integrationRemove', 'Integration removed'),
  'integration.key_create': t('activity.action.integrationKeyCreate', 'API key created'),
  'integration.key_revoke': t('activity.action.integrationKeyRevoke', 'API key revoked'),
  'upload.create': t('activity.action.uploadCreate', 'Bulk upload started'),
  'upload.finalize': t('activity.action.uploadFinalize', 'Bulk upload finished'),
  'upload.cancel': t('activity.action.uploadCancel', 'Bulk upload stopped'),
  'upload.photos_delete': t('activity.action.uploadPhotosDelete', 'Photos of a bulk upload deleted'),
  'upload.discard': t('activity.action.uploadDiscard', 'Bulk upload removed from the list'),
};

// The types of action, the part of a code before the dot, in the order of
// the filter.
const GROUP_TEXT: Record<string, string> = {
  verification: t('activity.group.verification', 'Verifications'),
  photo: t('activity.group.photo', 'Photos'),
  camera: t('activity.group.camera', 'Cameras'),
  site: t('activity.group.site', 'Sites'),
  deployment: t('activity.group.deployment', 'Deployments'),
  service: t('activity.group.service', 'Service'),
  upload: t('activity.group.upload', 'Bulk uploads'),
  project: t('activity.group.project', 'Project'),
  member: t('activity.group.member', 'Users'),
  integration: t('activity.group.integration', 'Integrations and API keys'),
  server: t('activity.group.server', 'Server'),
};

// The readable name of a field in the details of a line: the columns whose
// changes are kept, and what an action adds of its own. A field that is not
// here shows its database name.
const FIELD_TEXT: Record<string, string> = {
  // Photos
  verified_by: t('activity.field.verifiedBy', 'Verified by'),
  observations: t('activity.field.observations', 'Animals'),
  needs_review: t('activity.field.needsReview', 'Needs review'),
  tags: t('activity.field.tags', 'Tags'),
  notes: t('activity.field.notes', 'Notes'),
  filters: t('activity.field.filters', 'Chosen by filter'),
  keep_records: t('activity.field.keepRecords', 'Records kept'),
  count: t('activity.field.count', 'Number'),
  // Project
  name: t('activity.field.name', 'Name'),
  description: t('activity.field.description', 'Description'),
  included_species: t('activity.field.includedSpecies', 'Species list'),
  detection_threshold: t('activity.field.detectionThreshold', 'Detection threshold'),
  classification_thresholds: t('activity.field.classificationThresholds', 'Species thresholds'),
  blur_people: t('activity.field.blurPeople', 'Blur people'),
  blur_vehicles: t('activity.field.blurVehicles', 'Blur vehicles'),
  delete_people: t('activity.field.deletePeople', 'Delete photos of people'),
  delete_vehicles: t('activity.field.deleteVehicles', 'Delete photos of vehicles'),
  independence_interval_minutes: t('activity.field.independenceInterval', 'Independence interval in minutes'),
  require_two_factor: t('activity.field.requireTwoFactor', 'Two-factor login required'),
  label_language: t('activity.field.labelLanguage', 'Language of species names'),
  model: t('activity.field.model', 'Model'),
  cameras: t('activity.field.cameras', 'Cameras'),
  labels: t('activity.field.labels', 'Labels'),
  labels_added: t('activity.field.labelsAdded', 'Labels added'),
  labels_removed: t('activity.field.labelsRemoved', 'Labels removed'),
  photos_relabelled: t('activity.field.photosRelabelled', 'Photos relabelled'),
  file: t('activity.field.file', 'File'),
  // Users
  role: t('activity.field.role', 'Role'),
  sites: t('activity.field.sites', 'Sites'),
  // Cameras and sites
  custom_fields: t('activity.field.customFields', 'Custom fields'),
  sim_expiry_date: t('activity.field.simExpiryDate', 'SIM end date'),
  habitat_type: t('activity.field.habitatType', 'Habitat'),
  into: t('activity.field.into', 'Merged into'),
  tag: t('activity.field.tag', 'Tag'),
  // Deployments and service
  camera: t('activity.field.camera', 'Camera'),
  site: t('activity.field.site', 'Site'),
  from: t('activity.field.from', 'From'),
  until: t('activity.field.until', 'Until'),
  date: t('activity.field.date', 'Date'),
  due: t('activity.field.due', 'Due'),
  actions: t('activity.field.actions', 'Work'),
  note: t('activity.field.note', 'Note'),
  performed_by: t('activity.field.performedBy', 'Done by'),
  assigned_to: t('activity.field.assignedTo', 'Assigned to'),
  upload: t('activity.field.upload', 'Upload'),
  files: t('activity.field.files', 'Files'),
  // Server, integrations and keys
  timezone: t('activity.field.timezone', 'Timezone'),
  language: t('activity.field.language', 'Language'),
  notify_backup_failures: t('activity.field.notifyBackupFailures', 'Email when a backup fails'),
  notify_cold_tier_failures: t('activity.field.notifyColdTierFailures', 'Email when cold storage fails'),
  notify_security_failures: t('activity.field.notifySecurityFailures', 'Email when a security check fails'),
  scopes: t('activity.field.scopes', 'Permissions'),
  expires_at: t('activity.field.expiresAt', 'End date'),
  'config.api_key': t('activity.field.apiKey', 'API key'),
  'config.username': t('activity.field.username', 'User name'),
  'config.password': t('activity.field.password', 'Password'),
  'config.email': t('activity.field.email', 'Email'),
  'config.token': t('activity.field.token', 'Access token'),
  'config.group_id': t('activity.field.groupId', 'Group'),
  'config.group_name': t('activity.field.groupName', 'Group name'),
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
  items.length === 0 ? t('activity.value.empty', 'Empty') : items.join('; ');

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
    t('activity.value.defaultThreshold', 'Default {{value}}', { value: formatPercent(fallback) }),
    ...Object.entries(overrides ?? {}).map(([label, share]) => `${normalizeLabel(label)} ${formatPercent(share)}`),
  ].join('; ');
}

// What an empty value means, for a field where it is not just "Empty".
const EMPTY_TEXT: Record<string, string> = {
  included_species: t('activity.value.allSpecies', 'All species'),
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
    return (field && EMPTY_TEXT[field]) || t('activity.value.empty', 'Empty');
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

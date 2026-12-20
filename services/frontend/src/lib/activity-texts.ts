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

// One text per action code of the server, in the order of ACTIONS there.
const ACTION_TEXT: Record<string, string> = {
  'verification.save': t('activity.action.verificationSave', 'Photo verified'),
  'verification.remove': t('activity.action.verificationRemove', 'Photo set to not verified'),
  'photo.hide': t('activity.action.photoHide', 'Photos hidden'),
  'photo.unhide': t('activity.action.photoUnhide', 'Photos shown again'),
  'photo.delete': t('activity.action.photoDelete', 'Photos deleted'),
  'photo.review': t('activity.action.photoReview', 'Review flag changed'),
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
  'deployment.checked': t('activity.action.deploymentChecked', 'Deployment check changed'),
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

// The readable name of a field in the details of a line.
const FIELD_TEXT: Record<string, string> = {
  count: t('activity.field.count', 'Number'),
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

/** A stored value as text. */
export function valueText(value: unknown): string {
  if (value === null || value === undefined || value === '') return t('activity.value.empty', 'Empty');
  if (value === true) return t('common.yes', 'Yes');
  if (value === false) return t('common.no', 'No');
  if (Array.isArray(value)) {
    return value.length === 0 ? t('activity.value.empty', 'Empty') : value.map(valueText).join(', ');
  }
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

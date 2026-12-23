/**
 * Project Users Page
 *
 * Allows project admins to manage users in their project.
 * Server admins can also access this page.
 */
import React, { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Loader2, UserPlus, Trash2, Edit2, Shield, ShieldOff, Eye, Users as UsersIcon } from 'lucide-react';
import { apiErrorMessage } from '../api/client';
import { projectsApi } from '../api/projects';
import { sitesApi } from '../api/sites';
import { useProject } from '../contexts/ProjectContext';
import { MultiSelect } from '../components/ui/MultiSelect';
import type { Option } from '../components/ui/MultiSelect';
import { Card, CardContent } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/Table';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/Dialog';
import { useToast } from '../components/ui/Toaster';
import { Select, SelectItem } from '../components/ui/Select';
import { Label } from '../components/ui/Label';
import type { ProjectUserInfo } from '../api/types';
import { useAuth } from '../hooks/useAuth';
import { roleName } from '../components/projects/ProjectCard';
import { ResetTwoFactorDialog } from '../components/ResetTwoFactorDialog';
import { RowActionsMenu } from '../components/ui/RowActionsMenu';
import type { RowAction } from '../components/ui/RowActionsMenu';
import { StatusPill } from '../components/ui/StatusPill';
import { formatDate } from '../utils/datetime';
import { PageHeader } from '../components/layout/PageHeader';
import { ORANGE, PRIMARY, PRIMARY_LIGHT, withAlpha } from '../lib/colors';

export const ProjectUsersPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const { selectedProject } = useProject();
  const { user: currentUser } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();

  const [showAddUserModal, setShowAddUserModal] = useState(false);
  const [showEditRoleModal, setShowEditRoleModal] = useState(false);
  const [showRemoveUserModal, setShowRemoveUserModal] = useState(false);
  const [selectedUser, setSelectedUser] = useState<ProjectUserInfo | null>(null);
  // The member whose two-factor login is about to be reset
  const [resetTwoFactorUser, setResetTwoFactorUser] = useState<ProjectUserInfo | null>(null);
  const [selectedRole, setSelectedRole] = useState<string>('project-viewer');
  const [selectedSites, setSelectedSites] = useState<Option[]>([]);
  const [addUserEmail, setAddUserEmail] = useState<string>('');
  const [addUserRole, setAddUserRole] = useState<string>('project-viewer');
  const [addUserSites, setAddUserSites] = useState<Option[]>([]);

  // Fetch project users
  const { data: projectUsers, isLoading: loadingUsers } = useQuery({
    queryKey: ['project-users', projectId],
    queryFn: () => projectsApi.getUsers(parseInt(projectId!)),
    enabled: !!projectId,
  });

  // Sites for the viewer site restriction pickers
  const { data: sites = [], isLoading: loadingSites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(parseInt(projectId!)),
    enabled: !!projectId,
  });
  const siteOptions: Option[] = sites.map((s) => ({ label: s.name, value: s.id }));
  const siteName = (id: number) =>
    sites.find((s) => s.id === id)?.name ?? t('projectUsers.sites.unknown', 'Site {{id}}', { id });

  // An empty selection submits null, meaning all sites
  const toSiteIds = (selection: Option[], role: string): number[] | null =>
    role === 'project-viewer' && selection.length > 0
      ? selection.map((o) => Number(o.value))
      : null;

  // Unified add user mutation (handles both existing users and new invitations)
  const addUserByEmailMutation = useMutation({
    mutationFn: ({ email, role, site_ids }: { email: string; role: string; site_ids: number[] | null }) =>
      projectsApi.addUserByEmail(parseInt(projectId!), { email, role, site_ids }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['project-users', projectId] });
      setShowAddUserModal(false);
      setAddUserEmail('');
      setAddUserRole('project-viewer');
      setAddUserSites([]);
      // The user is added or invited either way. Red when no email left.
      (data.email_sent ? toast.success : toast.error)(data.message);
    },
    onError: (error) => {
      toast.error(t('projectUsers.add.failed', 'Failed to add user, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Update role mutation (registered users and pending invitations use the
  // same dialog; the mutation picks the endpoint by which id is present)
  const updateRoleMutation = useMutation({
    mutationFn: ({ user, role, siteIds }: { user: ProjectUserInfo; role: string; siteIds: number[] | null }) =>
      user.user_id != null
        ? projectsApi.updateUserRole(parseInt(projectId!), user.user_id, role, siteIds)
        : projectsApi.updateInvitation(parseInt(projectId!), user.invitation_id!, role, siteIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project-users', projectId] });
      setShowEditRoleModal(false);
      setSelectedUser(null);
    },
    onError: (error) => {
      toast.error(t('projectUsers.role.failed', 'Failed to update role, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Remove user mutation (registered users)
  const removeUserMutation = useMutation({
    mutationFn: (userId: number) =>
      projectsApi.removeUser(parseInt(projectId!), userId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project-users', projectId] });
      setShowRemoveUserModal(false);
      setSelectedUser(null);
    },
    onError: (error) => {
      toast.error(t('projectUsers.remove.failed', 'Failed to remove user, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Reset two-factor login of a member, for example after a lost phone
  const resetTwoFactorMutation = useMutation({
    mutationFn: (userId: number) =>
      projectsApi.resetUserTwoFactor(parseInt(projectId!), userId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['project-users', projectId] });
      setResetTwoFactorUser(null);
      toast.success(data.message);
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error));
    },
  });

  // Cancel invitation mutation (pending invitations)
  const cancelInvitationMutation = useMutation({
    mutationFn: (invitationId: number) =>
      projectsApi.cancelInvitation(parseInt(projectId!), invitationId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project-users', projectId] });
      setShowRemoveUserModal(false);
      setSelectedUser(null);
    },
    onError: (error) => {
      toast.error(t('projectUsers.invitation.cancelFailed', 'Failed to cancel invitation, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });


  const handleAddUser = () => {
    if (addUserEmail && addUserRole) {
      addUserByEmailMutation.mutate({
        email: addUserEmail,
        role: addUserRole,
        site_ids: toSiteIds(addUserSites, addUserRole),
      });
    }
  };

  const handleUpdateRole = () => {
    // Both registered users (user_id) and pending invitations (invitation_id)
    // are editable through this dialog
    if (selectedUser && (selectedUser.user_id != null || selectedUser.invitation_id != null) && selectedRole) {
      updateRoleMutation.mutate({
        user: selectedUser,
        role: selectedRole,
        siteIds: toSiteIds(selectedSites, selectedRole),
      });
    }
  };

  const handleRemoveUser = () => {
    if (!selectedUser) return;
    if (selectedUser.user_id) {
      removeUserMutation.mutate(selectedUser.user_id);
    } else if (selectedUser.invitation_id) {
      cancelInvitationMutation.mutate(selectedUser.invitation_id);
    }
  };

  // The actions of one row, for its three-dot menu
  const rowActions = (user: ProjectUserInfo): RowAction[] => [
    {
      label: t('projectUsers.role.change', 'Change role'),
      icon: Edit2,
      onClick: () => {
        setSelectedUser(user);
        setSelectedRole(user.role);
        setSelectedSites(
          (user.site_ids ?? []).map((id) => ({ label: siteName(id), value: id }))
        );
        setShowEditRoleModal(true);
      },
    },
    // Your own is switched off on the Account page, with a code
    ...(user.two_factor_enabled && user.user_id !== currentUser?.id
      ? [{
          label: t('twoFactor.reset.title', 'Reset two-factor login'),
          icon: ShieldOff,
          onClick: () => setResetTwoFactorUser(user),
        }]
      : []),
    {
      label: user.is_registered
        ? t('projectUsers.remove.action', 'Remove from project')
        : t('projectUsers.invitation.cancel', 'Cancel invitation'),
      icon: Trash2,
      destructive: true,
      onClick: () => {
        setSelectedUser(user);
        setShowRemoveUserModal(true);
      },
    },
  ];

  const getRoleBadge = (role: string, siteIds?: number[] | null) => {
    const config = {
      'project-admin': { icon: UsersIcon, color: ORANGE, background: withAlpha(ORANGE, 0.1) },
      'project-viewer': { icon: Eye, color: PRIMARY, background: withAlpha(PRIMARY_LIGHT, 0.4) },
      'server-admin': { icon: Shield, color: PRIMARY, background: withAlpha(PRIMARY, 0.1) },
    }[role] || { icon: Shield, color: PRIMARY, background: withAlpha(PRIMARY_LIGHT, 0.4) };

    const Icon = config.icon;
    const restricted = role === 'project-viewer' && siteIds && siteIds.length > 0;
    const label = restricted ? t('projectUsers.role.restricted', 'project viewer (restricted)') : roleName(role);
    const title = restricted
      ? t('projectUsers.sites.only', 'Only sees {{sites}}', { sites: siteIds.map(siteName).join(', ') })
      : undefined;

    return (
      <div
        className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium"
        style={{ backgroundColor: config.background, color: config.color }}
        title={title}
      >
        <Icon className="h-3 w-3" />
        <span>{label}</span>
      </div>
    );
  };

  return (
    <div>
      <PageHeader
        title={t('projectUsers.title', 'Users')}
        caption={t('projectUsers.description', 'Manage user access and permissions')}
        action={
          <Button
            onClick={() => setShowAddUserModal(true)}
            className="self-start shrink-0"
          >
            <UserPlus className="h-4 w-4 mr-2" />
            {t('projectUsers.add.button', 'Add user')}
          </Button>
        }
      />

      <Card>
        <CardContent className="pt-6">
          {loadingUsers ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
            </div>
          ) : !projectUsers || projectUsers.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-muted-foreground">{t('projectUsers.empty', 'No users in this project yet.')}</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('projectUsers.column.email', 'Email')}</TableHead>
                  <TableHead>{t('projectUsers.column.role', 'Role')}</TableHead>
                  <TableHead>{t('projectUsers.column.registered', 'Registered')}</TableHead>
                  <TableHead>{t('projectUsers.column.twoFactor', 'Two-factor')}</TableHead>
                  <TableHead>{t('projectUsers.column.added', 'Added')}</TableHead>
                  <TableHead className="w-12"><span className="sr-only">{t('projectUsers.column.actions', 'Actions')}</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {projectUsers.map((user, index) => (
                  <TableRow key={user.user_id || `pending-${index}`}>
                    <TableCell className="min-w-48 font-medium break-all">{user.email}</TableCell>
                    <TableCell>{getRoleBadge(user.role, user.site_ids)}</TableCell>
                    {/* Two plain yes-or-no facts, each in its own column.
                        Only "Invited" is a label, it is the one that still
                        needs something. Active and verified are not shown:
                        every registered account is both. */}
                    <TableCell>
                      {user.is_registered
                        ? t('projectUsers.registered.yes', 'Yes')
                        : <StatusPill tone="warning">{t('projectUsers.registered.invited', 'Invited')}</StatusPill>}
                    </TableCell>
                    <TableCell>{user.two_factor_enabled ? t('account.twoFactor.on', 'On') : t('account.twoFactor.off', 'Off')}</TableCell>
                    <TableCell className="text-sm text-muted-foreground">
                      {formatDate(user.added_at)}
                    </TableCell>
                    <TableCell className="text-right">
                      <RowActionsMenu rowLabel={user.email} actions={rowActions(user)} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Add user Modal */}
      <Dialog open={showAddUserModal} onOpenChange={setShowAddUserModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('projectUsers.add.title', 'Add user to project')}</DialogTitle>
            <DialogDescription>
              {t('projectUsers.add.help', "Enter a user's email and assign them a role.")}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div>
              <Label htmlFor="email">{t('login.email', 'Email address')}</Label>
              <input
                id="email"
                type="email"
                placeholder="user@example.com" // eslint-disable-line i18next/no-literal-string
                className="w-full mt-1 px-3 py-2 border border-input rounded-md focus:outline-none focus:ring-2 focus:ring-primary"
                value={addUserEmail}
                onChange={(e) => setAddUserEmail(e.target.value)}
              />
            </div>

            <div>
              <Label htmlFor="role">{t('projectUsers.column.role', 'Role')}</Label>
              <Select id="role" value={addUserRole} onValueChange={setAddUserRole}>
                <SelectItem value="project-viewer">{roleName('project-viewer')}</SelectItem>
                <SelectItem value="project-admin">{roleName('project-admin')}</SelectItem>
              </Select>
            </div>

            {addUserRole === 'project-viewer' && (
              <div>
                <Label>{t('projectUsers.sites.label', 'Restrict to sites')}</Label>
                <MultiSelect
                  options={siteOptions}
                  value={addUserSites}
                  onChange={setAddUserSites}
                  placeholder={t('images.filter.allSites', 'All sites')}
                  isLoading={loadingSites}
                />
                <p className="text-xs text-muted-foreground mt-1">
                  {t('projectUsers.sites.help', 'Leave empty for access to all sites. With a selection, the viewer only sees data from those sites.')}
                </p>
              </div>
            )}
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setShowAddUserModal(false);
                setAddUserEmail('');
                setAddUserRole('project-viewer');
                setAddUserSites([]);
              }}
              disabled={addUserByEmailMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              onClick={handleAddUser}
              disabled={!addUserEmail || addUserByEmailMutation.isPending}
            >
              {addUserByEmailMutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {t('common.add', 'Add')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Edit Role Modal */}
      <Dialog open={showEditRoleModal} onOpenChange={setShowEditRoleModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('projectUsers.role.title', 'Update user role')}</DialogTitle>
            <DialogDescription>
              {t('projectUsers.role.help', "Change {{email}}'s role in this project", { email: selectedUser?.email })}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div>
              <Label htmlFor="edit-role">{t('projectUsers.column.role', 'Role')}</Label>
              <Select
                id="edit-role"
                value={selectedRole}
                onValueChange={setSelectedRole}
              >
                <SelectItem value="project-viewer">{roleName('project-viewer')}</SelectItem>
                <SelectItem value="project-admin">{roleName('project-admin')}</SelectItem>
              </Select>
            </div>

            {selectedRole === 'project-viewer' && (
              <div>
                <Label>{t('projectUsers.sites.label', 'Restrict to sites')}</Label>
                <MultiSelect
                  options={siteOptions}
                  value={selectedSites}
                  onChange={setSelectedSites}
                  placeholder={t('images.filter.allSites', 'All sites')}
                  isLoading={loadingSites}
                />
                <p className="text-xs text-muted-foreground mt-1">
                  {t('projectUsers.sites.help', 'Leave empty for access to all sites. With a selection, the viewer only sees data from those sites.')}
                </p>
              </div>
            )}
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setShowEditRoleModal(false)}
              disabled={updateRoleMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              onClick={handleUpdateRole}
              disabled={updateRoleMutation.isPending}
            >
              {updateRoleMutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {t('projectUsers.role.submit', 'Update role')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Remove User / Cancel Invitation Modal */}
      <Dialog open={showRemoveUserModal} onOpenChange={setShowRemoveUserModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {selectedUser?.invitation_id
                ? t('projectUsers.invitation.cancel', 'Cancel invitation')
                : t('projectUsers.remove.title', 'Remove user from project')}
            </DialogTitle>
            <DialogDescription>
              {selectedUser?.invitation_id
                ? t('projectUsers.invitation.confirm', 'Are you sure you want to cancel the invitation for {{email}}?', { email: selectedUser?.email })
                : t('projectUsers.remove.confirm', 'Are you sure you want to remove {{email}} from this project? They will lose all access to project data.', { email: selectedUser?.email })
              }
            </DialogDescription>
          </DialogHeader>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setShowRemoveUserModal(false)}
              disabled={removeUserMutation.isPending || cancelInvitationMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={handleRemoveUser}
              disabled={removeUserMutation.isPending || cancelInvitationMutation.isPending}
            >
              {(removeUserMutation.isPending || cancelInvitationMutation.isPending) && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {selectedUser?.invitation_id
                ? t('projectUsers.invitation.cancel', 'Cancel invitation')
                : t('projectUsers.remove.submit', 'Remove user')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ResetTwoFactorDialog
        email={resetTwoFactorUser?.email ?? null}
        requiredNote={
          selectedProject?.require_two_factor
            ? t('twoFactor.reset.requiredByProject', 'This project requires two-factor login for all users, so they set it up again at their next login.')
            : undefined
        }
        pending={resetTwoFactorMutation.isPending}
        onCancel={() => setResetTwoFactorUser(null)}
        onConfirm={() => resetTwoFactorUser?.user_id && resetTwoFactorMutation.mutate(resetTwoFactorUser.user_id)}
      />

    </div>
  );
};

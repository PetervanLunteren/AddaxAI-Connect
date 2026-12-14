/**
 * Server Admin Management Page
 *
 * Allows server admins to add new server admins (unified invite/promote workflow)
 */
import React, { useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Loader2, ShieldOff, UserPlus, Trash2 } from 'lucide-react';
import { Card, CardContent } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/Dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../../components/ui/Table';
import { Label } from '../../components/ui/Label';
import { useToast } from '../../components/ui/Toaster';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';
import { adminApi } from '../../api/admin';
import { apiErrorMessage } from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import { useProject } from '../../contexts/ProjectContext';
import { ResetTwoFactorDialog } from '../../components/ResetTwoFactorDialog';
import { RowActionsMenu } from '../../components/ui/RowActionsMenu';
import type { RowAction } from '../../components/ui/RowActionsMenu';
import { StatusPill } from '../../components/ui/StatusPill';
import type { UserWithMemberships } from '../../api/types';

export const ServerAdminManagementPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();
  const { user } = useAuth();
  const { projects } = useProject();

  const [showAddModal, setShowAddModal] = useState(false);
  const [addEmail, setAddEmail] = useState<string>('');
  const [showRemoveModal, setShowRemoveModal] = useState(false);
  const [userToRemove, setUserToRemove] = useState<{ id: number; email: string } | null>(null);
  const [showCancelModal, setShowCancelModal] = useState(false);
  const [invitationToCancel, setInvitationToCancel] = useState<{ id: number; email: string } | null>(null);
  // The server admin whose two-factor login is about to be reset
  const [resetTwoFactorUser, setResetTwoFactorUser] = useState<{ id: number; email: string } | null>(null);

  // Fetch all users to filter server admins
  const { data: users, isLoading: loadingUsers } = useQuery({
    queryKey: ['admin-users'],
    queryFn: adminApi.listUsers,
  });

  // Filter to show only server admins
  const serverAdmins = users?.filter(user => user.is_superuser) || [];

  // Add server admin mutation (unified invite/promote)
  const addServerAdminMutation = useMutation({
    mutationFn: (data: { email: string }) =>
      adminApi.addServerAdmin(data),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] });
      setShowAddModal(false);
      setAddEmail('');
      // The admin is added or invited either way. Red when no email left.
      (data.email_sent ? toast.success : toast.error)(data.message);
    },
    onError: (error) => {
      toast.error(t('serverAdmins.add.failed', 'Failed to add server admin, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Remove server admin mutation
  const removeServerAdminMutation = useMutation({
    mutationFn: (userId: number) => adminApi.removeServerAdmin(userId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] });
      setShowRemoveModal(false);
      setUserToRemove(null);
    },
    onError: (error) => {
      toast.error(t('serverAdmins.remove.failed', 'Failed to remove server admin, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Cancel invitation mutation
  // Reset two-factor login of another server admin, for example after a lost phone
  const resetTwoFactorMutation = useMutation({
    mutationFn: (userId: number) => adminApi.resetUserTwoFactor(userId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] });
      setResetTwoFactorUser(null);
      toast.success(data.message);
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error));
    },
  });

  const cancelInvitationMutation = useMutation({
    mutationFn: (invitationId: number) => adminApi.cancelInvitation(invitationId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] });
      setShowCancelModal(false);
      setInvitationToCancel(null);
    },
    onError: (error) => {
      toast.error(t('projectUsers.invitation.cancelFailed', 'Failed to cancel invitation, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const handleAddServerAdmin = () => {
    if (addEmail) {
      addServerAdminMutation.mutate({
        email: addEmail
      });
    }
  };

  // The actions of one row, for its three-dot menu. Your own row has none:
  // you cannot remove yourself, and your own two-factor login is switched off
  // on the Account page, with a code.
  const rowActions = (serverAdmin: UserWithMemberships): RowAction[] => {
    const target = { id: serverAdmin.id, email: serverAdmin.email };
    if (serverAdmin.is_pending_invitation) {
      return [{
        label: t('projectUsers.invitation.cancel', 'Cancel invitation'),
        icon: Trash2,
        destructive: true,
        onClick: () => { setInvitationToCancel(target); setShowCancelModal(true); },
      }];
    }
    if (serverAdmin.id === user?.id) return [];
    return [
      ...(serverAdmin.two_factor_enabled
        ? [{
            label: t('twoFactor.reset.title', 'Reset two-factor login'),
            icon: ShieldOff,
            onClick: () => setResetTwoFactorUser(target),
          }]
        : []),
      {
        label: t('serverAdmins.remove.action', 'Remove server admin'),
        icon: Trash2,
        destructive: true,
        onClick: () => { setUserToRemove(target); setShowRemoveModal(true); },
      },
    ];
  };

  return (
    <ServerPageLayout
      title={t('serverAdmins.title', 'Server admins')}
      description={t('serverAdmins.description', 'Server admins have access to all projects and can manage users.')}
      action={
        <Button
          size="sm"
          onClick={() => setShowAddModal(true)}
          className="self-start whitespace-nowrap"
        >
          <UserPlus className="h-4 w-4 mr-2" />
          {t('serverAdmins.add.title', 'Add server admin')}
        </Button>
      }
    >
      {/* No card title. The page title above says what this list is. */}
      <Card>
        <CardContent className="pt-6">
          {loadingUsers ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : serverAdmins.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-muted-foreground">{t('serverAdmins.empty', 'No server administrators found.')}</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('projectUsers.column.email', 'Email')}</TableHead>
                  <TableHead>{t('projectUsers.column.registered', 'Registered')}</TableHead>
                  <TableHead>{t('projectUsers.column.twoFactor', 'Two-factor')}</TableHead>
                  <TableHead className="w-12"><span className="sr-only">{t('projectUsers.column.actions', 'Actions')}</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {serverAdmins.map((serverAdmin) => (
                  <TableRow key={serverAdmin.id}>
                    <TableCell className="font-medium break-all">{serverAdmin.email}</TableCell>
                    {/* The same two columns as the project Users page */}
                    <TableCell>
                      {serverAdmin.is_pending_invitation
                        ? <StatusPill tone="warning">{t('projectUsers.registered.invited', 'Invited')}</StatusPill>
                        : t('projectUsers.registered.yes', 'Yes')}
                    </TableCell>
                    <TableCell>{serverAdmin.two_factor_enabled ? t('account.twoFactor.on', 'On') : t('account.twoFactor.off', 'Off')}</TableCell>
                    <TableCell className="text-right">
                      <RowActionsMenu rowLabel={serverAdmin.email} actions={rowActions(serverAdmin)} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Add Server Admin Modal */}
      <Dialog open={showAddModal} onOpenChange={setShowAddModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('serverAdmins.add.title', 'Add server admin')}</DialogTitle>
            <DialogDescription>
              {t('serverAdmins.add.help', "Enter an email address to add a server admin. If the user already exists, they'll be promoted. If they're new, an invitation will be sent.")}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div>
              <Label htmlFor="email">{t('login.email', 'Email address')}</Label>
              <input
                id="email"
                type="email"
                placeholder="admin@example.com" // eslint-disable-line i18next/no-literal-string
                className="w-full mt-1 px-3 py-2 border border-input rounded-md focus:outline-none focus:ring-2 focus:ring-primary"
                value={addEmail}
                onChange={(e) => setAddEmail(e.target.value)}
              />
            </div>
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setShowAddModal(false);
                setAddEmail('');
              }}
              disabled={addServerAdminMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              onClick={handleAddServerAdmin}
              disabled={!addEmail || addServerAdminMutation.isPending}
            >
              {addServerAdminMutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {t('common.add', 'Add')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Remove Server Admin Confirmation Modal */}
      <Dialog open={showRemoveModal} onOpenChange={setShowRemoveModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('serverAdmins.remove.title', 'Remove server admin?')}</DialogTitle>
            <DialogDescription>
              <Trans
                i18nKey="serverAdmins.remove.text"
                defaults="Are you sure you want to remove <email/> as a server admin? They will be demoted to a regular user but will keep their existing project memberships."
                components={{ email: <strong>{userToRemove?.email}</strong> }}
              />
            </DialogDescription>
          </DialogHeader>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setShowRemoveModal(false);
                setUserToRemove(null);
              }}
              disabled={removeServerAdminMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                if (userToRemove) {
                  removeServerAdminMutation.mutate(userToRemove.id);
                }
              }}
              disabled={removeServerAdminMutation.isPending}
            >
              {removeServerAdminMutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {t('serverAdmins.remove.submit', 'Remove')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Cancel Invitation Confirmation Modal */}
      <Dialog open={showCancelModal} onOpenChange={setShowCancelModal}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('serverAdmins.invitation.title', 'Cancel invitation?')}</DialogTitle>
            <DialogDescription>
              <Trans
                i18nKey="serverAdmins.invitation.text"
                defaults="Are you sure you want to cancel the invitation for <email/>? They will no longer be able to register as a server admin using this invitation."
                components={{ email: <strong>{invitationToCancel?.email}</strong> }}
              />
            </DialogDescription>
          </DialogHeader>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                setShowCancelModal(false);
                setInvitationToCancel(null);
              }}
              disabled={cancelInvitationMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                if (invitationToCancel) {
                  cancelInvitationMutation.mutate(invitationToCancel.id);
                }
              }}
              disabled={cancelInvitationMutation.isPending}
            >
              {cancelInvitationMutation.isPending && (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              )}
              {t('projectUsers.invitation.cancel', 'Cancel invitation')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ResetTwoFactorDialog
        email={resetTwoFactorUser?.email ?? null}
        requiredNote={
          projects?.some((project) => project.require_two_factor)
            ? t('twoFactor.reset.requiredByServer', 'A project on this server requires two-factor login, and server admins can open every project, so they set it up again at their next login.')
            : undefined
        }
        pending={resetTwoFactorMutation.isPending}
        onCancel={() => setResetTwoFactorUser(null)}
        onConfirm={() => resetTwoFactorUser && resetTwoFactorMutation.mutate(resetTwoFactorUser.id)}
      />
    </ServerPageLayout>
  );
};

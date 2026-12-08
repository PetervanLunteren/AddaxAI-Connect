/**
 * The body of the API keys page: the table of keys, the dialog that makes a
 * key, the one time the key is shown, and revoking.
 *
 * One component for the keys of a project (projectId) and for the keys of
 * the whole server (projectId null). The two pages own the layout and the
 * "Create key" button, and open the dialog through `createOpen`.
 *
 * A key is another platform's way in to the public API (/api/v1). What a
 * key is and when it counts as expiring is the server's rule
 * (services/api/auth/api_keys.py). This file has the words.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, Loader2, Trash2 } from 'lucide-react';
import { apiKeyKeys, apiKeysApi } from '../api/apiKeys';
import type { ApiKeyCreateRequest } from '../api/apiKeys';
import type { ApiKey, ApiKeyCreated, ApiKeyStatus } from '../api/types';
import { formatDate, formatRelative } from '../utils/datetime';
import { Button } from './ui/Button';
import { Callout } from './ui/Callout';
import { Card, CardContent } from './ui/Card';
import { Checkbox } from './ui/Checkbox';
import { Clip } from './ui/Clip';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { CopyButton } from './ui/CopyButton';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { Label } from './ui/Label';
import { RowActionsMenu } from './ui/RowActionsMenu';
import { Select, SelectItem } from './ui/Select';
import { StatusPill } from './ui/StatusPill';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/Table';
import { useToast } from './ui/Toaster';

const API_DOCS_URL = 'https://connect.addaxai.com/api/';

// The permissions a key can have, in the order of the dialog. The server
// knows the same names (SCOPES in auth/api_keys.py) and refuses any other.
const PERMISSIONS: { scope: string; label: string; detail: string; needs?: string; warning?: string }[] = [
  {
    scope: 'cameras:read',
    label: 'Read camera details',
    detail: 'Read the cameras with their status, battery, SD card, SIM expiry, tags and custom fields.',
  },
  {
    scope: 'locations:read',
    label: 'Read camera locations',
    detail: 'Also read where each camera stands, with the site name and the coordinates.',
    needs: 'cameras:read',
  },
  {
    scope: 'cameras:add',
    label: 'Add cameras',
    detail: 'Register new cameras. The key cannot change or remove a camera.',
    warning: 'Whoever holds this key decides where the photos of the cameras it adds go.',
  },
];

const permissionNames = (scopes: string[]): string =>
  PERMISSIONS.filter((p) => scopes.includes(p.scope)).map((p) => p.label).join(', ');

const EXPIRY_OPTIONS = [
  { days: '30', label: '30 days' },
  { days: '90', label: '90 days' },
  { days: '365', label: '1 year' },
  { days: '', label: 'No expiry' },
];
const DEFAULT_EXPIRY_DAYS = '365';

// Rows that need somebody come first, then the newest, as the server sends them.
const ATTENTION_ORDER: Record<ApiKeyStatus, number> = { expired: 0, expiring: 1, active: 2 };
const attentionFirst = <T extends { status: ApiKeyStatus }>(keys: T[]): T[] =>
  [...keys].sort((a, b) => ATTENTION_ORDER[a.status] - ATTENTION_ORDER[b.status]);

// Plain text while all is well. A pill only for what needs somebody.
const KeyStatus: React.FC<{ status: ApiKeyStatus }> = ({ status }) => {
  if (status === 'expired') return <StatusPill tone="error">Expired</StatusPill>;
  if (status === 'expiring') return <StatusPill tone="warning">Expires soon</StatusPill>;
  return <>Active</>;
};

const errorDetail = (error: any): string => error?.response?.data?.detail || 'Unknown error';

const INPUT_CLASS =
  'w-full mt-1 px-3 py-2 border border-input rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-primary';

interface CreateKeyDialogProps {
  projectId: number | null;
  onClose: () => void;
  onCreated: (key: ApiKeyCreated) => void;
}

/** Mounted only while open, so every new key starts from an empty form. */
const CreateKeyDialog: React.FC<CreateKeyDialogProps> = ({ projectId, onClose, onCreated }) => {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState<string[]>(['cameras:read']);
  const [expiryDays, setExpiryDays] = useState(DEFAULT_EXPIRY_DAYS);

  const create = useMutation({
    mutationFn: (request: ApiKeyCreateRequest) => apiKeysApi.create(projectId, request),
    onSuccess: (key) => {
      queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(projectId) });
      onCreated(key);
    },
    onError: (error) => toast.error(`The key was not created. ${errorDetail(error)}`),
  });

  // Unticking a permission also unticks the ones that need it.
  const toggle = (scope: string, on: boolean) =>
    setScopes((current) =>
      on
        ? [...current, scope]
        : current.filter((s) => s !== scope && PERMISSIONS.find((p) => p.scope === s)?.needs !== scope),
    );

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    create.mutate({ name: name.trim(), scopes, expires_in_days: expiryDays ? Number(expiryDays) : null });
  };

  const close = () => !create.isPending && onClose();

  return (
    <Dialog open onOpenChange={close}>
      <DialogContent onClose={close}>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Create API key</DialogTitle>
            <DialogDescription>
              {projectId === null
                ? 'Another platform reaches this server with the key.'
                : 'Another platform reaches this project with the key.'}
            </DialogDescription>
          </DialogHeader>

          {projectId === null && (
            <Callout variant="warning">
              A server key works in every project on this server, also in projects that are added later.
            </Callout>
          )}

          <div>
            <Label htmlFor="api-key-name">Name</Label>
            <input
              id="api-key-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={100}
              autoFocus
              autoComplete="off"
              placeholder="The platform that gets the key"
              className={INPUT_CLASS}
            />
          </div>

          <div>
            <Label>Permissions</Label>
            <div className="mt-2 space-y-3">
              {PERMISSIONS.map((permission) => (
                <div key={permission.scope}>
                  <Checkbox
                    id={`api-key-scope-${permission.scope}`}
                    label={permission.label}
                    checked={scopes.includes(permission.scope)}
                    disabled={!!permission.needs && !scopes.includes(permission.needs)}
                    onChange={(on) => toggle(permission.scope, on)}
                  />
                  <p className="ml-8 text-xs text-muted-foreground">{permission.detail}</p>
                  {permission.warning && scopes.includes(permission.scope) && (
                    <Callout variant="warning" className="ml-8 mt-2">{permission.warning}</Callout>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div>
            <Label htmlFor="api-key-expiry">Expires after</Label>
            <Select
              id="api-key-expiry"
              value={expiryDays}
              onValueChange={setExpiryDays}
              wrapperClassName="mt-1"
            >
              {EXPIRY_OPTIONS.map((option) => (
                <SelectItem key={option.days} value={option.days}>{option.label}</SelectItem>
              ))}
            </Select>
            <p className="mt-1 text-xs text-muted-foreground">
              A key that ends stops working. Needs attention warns two weeks before.
            </p>
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={close} disabled={create.isPending}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending || !name.trim() || scopes.length === 0}>
              {create.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Create key
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

/** The one time a key is on screen. It closes with Done only, never by a
 *  click outside or Escape, so nobody loses the key by accident. */
const NewKeyDialog: React.FC<{ created: ApiKeyCreated; onDone: () => void }> = ({ created, onDone }) => (
  <Dialog open onOpenChange={() => undefined}>
    <DialogContent>
      <DialogHeader>
        <DialogTitle className="leading-snug">
          Copy the key for{' '}
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-base font-medium">{created.name}</code>
        </DialogTitle>
      </DialogHeader>
      <p className="text-sm text-gray-700">
        Copy this key now and put it in the other platform. It is not shown again.
      </p>
      <div className="flex items-center gap-1 rounded-md border bg-gray-50 px-3 py-1">
        <code className="min-w-0 flex-1 break-all font-mono text-xs">{created.key}</code>
        <CopyButton text={created.key} />
      </div>
      <div className="text-sm">
        <p className="text-muted-foreground">The other platform sends the key with every request.</p>
        <a
          href={API_DOCS_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-1 inline-flex items-center gap-1 text-primary hover:underline"
        >
          How to use the API
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
      <DialogFooter>
        <Button type="button" onClick={onDone}>Done</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
);

interface ApiKeysProps {
  /** The project whose keys these are, or null for the keys of the server. */
  projectId: number | null;
  createOpen: boolean;
  onCreateClose: () => void;
}

export const ApiKeys: React.FC<ApiKeysProps> = ({ projectId, createOpen, onCreateClose }) => {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: apiKeyKeys.list(projectId),
    queryFn: () => apiKeysApi.list(projectId),
  });

  const revoke = useMutation({
    mutationFn: (key: ApiKey) => apiKeysApi.revoke(projectId, key.id),
    onSuccess: (_, key) => {
      queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(projectId) });
      setRevoking(null);
      toast.success(`${key.name} revoked`);
    },
    onError: (error) => toast.error(`The key was not revoked. ${errorDetail(error)}`),
  });

  const keys = attentionFirst(data?.keys ?? []);
  const serverKeys = attentionFirst(data?.server_keys ?? []);

  return (
    <>
      <Card>
        <CardContent className="pt-6">
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
            </div>
          ) : keys.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-muted-foreground">No API keys yet.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Key</TableHead>
                  <TableHead>Permissions</TableHead>
                  <TableHead>Created by</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead>Last used</TableHead>
                  <TableHead>Expires</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="w-12"><span className="sr-only">Actions</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {keys.map((key) => (
                  <TableRow key={key.id}>
                    <TableCell className="font-medium max-w-[14rem]"><Clip text={key.name} /></TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap">aac_…{key.key_hint}</TableCell>
                    <TableCell>{permissionNames(key.scopes)}</TableCell>
                    <TableCell className="text-sm text-muted-foreground max-w-[14rem]">
                      <Clip text={key.created_by ?? '—'} />
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                      {formatDate(key.created_at)}
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                      {formatRelative(key.last_used_at)}
                    </TableCell>
                    <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                      {formatDate(key.expires_at, 'Never')}
                    </TableCell>
                    <TableCell className="whitespace-nowrap"><KeyStatus status={key.status} /></TableCell>
                    <TableCell className="text-right">
                      <RowActionsMenu
                        rowLabel={key.name}
                        actions={[{ label: 'Revoke', icon: Trash2, onClick: () => setRevoking(key), destructive: true }]}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* On a project page: the keys of the server reach this project too.
          The project admin sees that they exist, not who uses them. */}
      {serverKeys.length > 0 && (
        <div className="mt-8">
          <h2 className="text-lg font-semibold">Server keys</h2>
          <p className="text-sm text-muted-foreground mt-1 mb-4">
            A server admin made these keys for the whole server. They work in this project too.
          </p>
          <Card>
            <CardContent className="pt-6">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Name</TableHead>
                    <TableHead>Permissions</TableHead>
                    <TableHead>Expires</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {serverKeys.map((key, index) => (
                    <TableRow key={index}>
                      <TableCell className="font-medium max-w-[14rem]"><Clip text={key.name} /></TableCell>
                      <TableCell>{permissionNames(key.scopes)}</TableCell>
                      <TableCell className="text-sm text-muted-foreground whitespace-nowrap">
                        {formatDate(key.expires_at, 'Never')}
                      </TableCell>
                      <TableCell className="whitespace-nowrap"><KeyStatus status={key.status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      )}

      {createOpen && (
        <CreateKeyDialog
          projectId={projectId}
          onClose={onCreateClose}
          onCreated={(key) => {
            onCreateClose();
            setCreated(key);
          }}
        />
      )}

      {created && <NewKeyDialog created={created} onDone={() => setCreated(null)} />}

      <ConfirmDialog
        open={revoking !== null}
        onClose={() => setRevoking(null)}
        onConfirm={() => revoking && revoke.mutate(revoking)}
        title={`Revoke ${revoking?.name ?? 'this key'}?`}
        body="Anything that uses this key stops working at once, and the key leaves this list. This cannot be undone."
        confirmLabel="Revoke"
        cancelLabel="Keep it"
        variant="destructive"
        isPending={revoke.isPending}
        focusCancel
      />
    </>
  );
};

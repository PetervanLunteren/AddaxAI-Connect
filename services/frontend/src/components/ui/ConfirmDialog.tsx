/**
 * Tiny confirmation dialog used to replace blocking window.confirm() calls.
 *
 * Caller controls open/close + onConfirm. The component renders a
 * <Dialog> with a title, body, Cancel button, and a primary action.
 *
 * Keyboard: the primary action takes focus when the dialog opens, so Enter
 * (or Space) confirms, Tab reaches Cancel, and Escape closes (handled by
 * Dialog). Native button behaviour, no key handler of our own. Dialogs
 * with input fields do not use this component; they are a <form> so Enter
 * submits from a field the normal way.
 *
 * focusCancel flips that for actions that destroy data with no way back
 * (deleting a site, deleting imported images): Cancel takes focus, so
 * Enter closes the dialog and the destructive action needs a click.
 */
import { t } from 'i18next';
import React from 'react';
import { Loader2 } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from './Dialog';
import { Button } from './Button';

interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  body?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: 'default' | 'destructive';
  isPending?: boolean;
  focusCancel?: boolean;
}

export const ConfirmDialog: React.FC<ConfirmDialogProps> = ({
  open,
  onClose,
  onConfirm,
  title,
  body,
  confirmLabel = t('common.confirm', 'Confirm'),
  cancelLabel = t('common.cancel', 'Cancel'),
  variant = 'default',
  isPending = false,
  focusCancel = false,
}) => {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && !isPending && onClose()}>
      <DialogContent onClose={isPending ? undefined : onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {body && <DialogDescription>{body}</DialogDescription>}
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending} autoFocus={focusCancel}>
            {cancelLabel}
          </Button>
          <Button variant={variant} onClick={onConfirm} disabled={isPending} autoFocus={!focusCancel}>
            {isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

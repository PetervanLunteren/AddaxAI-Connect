/**
 * Bulk-edit dialogs, shared by the cameras and sites pages.
 *
 * Small dialogs that share the same Dialog shell. Each takes its title and
 * description as whole texts from the page ("Add tags to 3 sites"), since a
 * sentence cannot be glued together from a noun in every language, plus the
 * action-specific value state and a confirm/close pair. Co-located in one file because they share the
 * visual language; splitting into files would just add imports. The SIM
 * expiry and habitat dialogs are single-entity today (cameras and sites
 * respectively) but keep the same props shape as the rest.
 */
import React, { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from './ui/Dialog';
import { Button } from './ui/Button';
import { TagInput, type TagManagement } from './TagInput';

interface CommonProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  isPending: boolean;
}

interface TagsDialogProps extends CommonProps {
  suggestions: string[];
  onConfirm: (tags: string[]) => void;
  // Project-wide rename and delete inside the tag widget, admin contexts only.
  tagManagement?: TagManagement;
}

export const BulkAddTagsDialog: React.FC<TagsDialogProps> = ({
  open, onClose, title, description, isPending, suggestions, onConfirm, tagManagement,
}) => {
  const { t } = useTranslation();
  const [tags, setTags] = useState<string[]>([]);
  // Reset on open so a previously-typed list does not leak across uses.
  useEffect(() => { if (open) setTags([]); }, [open]);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4">
          <TagInput
            value={tags}
            onChange={setTags}
            suggestions={suggestions}
            management={tagManagement}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          {/* Not disabled on empty: a tag typed without Enter is committed by
              the blur that the click on this button causes, and React flushes
              that state before the click runs, so one click both commits and
              confirms. Disabled, the click never fired and a second one was
              needed. Empty stays a no-op. */}
          <Button
            onClick={() => { if (tags.length > 0) onConfirm(tags); }}
            disabled={isPending}
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {t('bulk.addTags', 'Add tags')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export const BulkRemoveTagsDialog: React.FC<TagsDialogProps> = ({
  open, onClose, title, description, isPending, suggestions, onConfirm, tagManagement,
}) => {
  const { t } = useTranslation();
  const [tags, setTags] = useState<string[]>([]);
  useEffect(() => { if (open) setTags([]); }, [open]);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4">
          <TagInput
            value={tags}
            onChange={setTags}
            suggestions={suggestions}
            management={tagManagement}
            placeholder={t('bulk.removeTagPlaceholder', 'Tag to remove...')}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          {/* Same reasoning as the add dialog: one click commits the typed
              tag and confirms. */}
          <Button
            variant="destructive"
            onClick={() => { if (tags.length > 0) onConfirm(tags); }}
            disabled={isPending}
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {t('bulk.removeTags', 'Remove tags')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

interface SimExpiryDialogProps extends CommonProps {
  onConfirm: (date: string | null) => void;
}

export const BulkSetSimExpiryDialog: React.FC<SimExpiryDialogProps> = ({
  open, onClose, title, description, isPending, onConfirm,
}) => {
  const { t } = useTranslation();
  const [date, setDate] = useState('');
  const [clear, setClear] = useState(false);
  useEffect(() => { if (open) { setDate(''); setClear(false); } }, [open]);

  const canConfirm = clear || date !== '';

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-3">
          <input
            type="date"
            value={date}
            onChange={(e) => { setDate(e.target.value); setClear(false); }}
            disabled={clear}
            className="w-full px-3 py-2 border rounded-md text-sm disabled:bg-muted disabled:cursor-not-allowed"
          />
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={clear}
              onChange={(e) => setClear(e.target.checked)}
              className="w-4 h-4 cursor-pointer accent-primary"
            />
            <span>{t('bulk.clearSimExpiry', 'Clear the SIM expiry date instead')}</span>
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button
            onClick={() => onConfirm(clear ? null : date)}
            disabled={isPending || !canConfirm}
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {clear ? t('bulk.clearDate', 'Clear date') : t('bulk.setDate', 'Set date')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

interface NotesDialogProps extends CommonProps {
  placeholder?: string;
  onConfirm: (notes: string) => void;
}

export const BulkSetNotesDialog: React.FC<NotesDialogProps> = ({
  open, onClose, title, description, isPending, placeholder, onConfirm,
}) => {
  const { t } = useTranslation();
  const [notes, setNotes] = useState('');
  useEffect(() => { if (open) setNotes(''); }, [open]);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4">
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={5}
            placeholder={placeholder}
            className="w-full px-3 py-2 border rounded-md text-sm"
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button
            onClick={() => onConfirm(notes)}
            disabled={isPending}
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {notes.length === 0 ? t('bulk.clearNotes', 'Clear notes') : t('bulk.replaceNotes', 'Replace notes')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

interface HabitatDialogProps extends CommonProps {
  onConfirm: (habitat: string) => void;
}

export const BulkSetHabitatDialog: React.FC<HabitatDialogProps> = ({
  open, onClose, title, description, isPending, onConfirm,
}) => {
  const { t } = useTranslation();
  const [habitat, setHabitat] = useState('');
  useEffect(() => { if (open) setHabitat(''); }, [open]);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="py-4">
          <input
            type="text"
            value={habitat}
            onChange={(e) => setHabitat(e.target.value)}
            maxLength={100}
            placeholder={t('bulk.habitatPlaceholder', 'e.g. Deciduous forest')}
            className="w-full px-3 py-2 border rounded-md text-sm"
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>{t('common.cancel', 'Cancel')}</Button>
          <Button
            onClick={() => onConfirm(habitat)}
            disabled={isPending}
          >
            {isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {habitat.trim() === '' ? t('bulk.clearHabitat', 'Clear habitat') : t('bulk.setHabitat', 'Set habitat')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

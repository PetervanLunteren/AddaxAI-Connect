/**
 * The note of one image. Leaving the field saves it: a click elsewhere,
 * "Done", or Escape, which closes only the field and not the window behind
 * it. The note has its own call, so it never touches the verification.
 *
 * Give it a key with the image's uuid, so the next image starts closed.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { imagesApi } from '../api/images';
import { apiErrorMessage } from '../api/client';
import { useToast } from './ui/Toaster';

interface ImageNoteProps {
  imageUuid: string;
  note: string | null;
}

export const ImageNote: React.FC<ImageNoteProps> = ({ imageUuid, note }) => {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  // The text being typed, null while the field is closed
  const [draft, setDraft] = useState<string | null>(null);

  const saveMutation = useMutation({
    mutationFn: ({ uuid, text }: { uuid: string; text: string }) => imagesApi.setNote(uuid, text || null),
    // Returned, so the save is pending until the new note is loaded
    onSuccess: (_data, { uuid }) => queryClient.invalidateQueries({ queryKey: ['image', uuid] }),
    onError: (err, { text }) => {
      setDraft(text);
      toast.error(t('imageDetail.notes.failed', 'Could not save the note, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  const shown = saveMutation.isPending ? saveMutation.variables.text : note ?? '';

  const leave = () => {
    if (draft === null) return;
    const text = draft.trim();
    setDraft(null);
    if (text !== shown) saveMutation.mutate({ uuid: imageUuid, text });
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== 'Escape') return;
    e.stopPropagation();
    leave();
  };

  if (draft !== null) {
    return (
      <div className="border border-input rounded-md p-3 bg-background">
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={leave}
          onKeyDown={onKeyDown}
          placeholder={t('imageDetail.notes.placeholder', 'Add notes about this image...')}
          className="w-full h-20 px-2 py-1.5 text-sm border-0 bg-transparent resize-none focus:outline-none"
          autoFocus
        />
        <div className="flex justify-end">
          <button onClick={leave} className="text-xs text-muted-foreground hover:text-foreground">
            {t('imageDetail.notes.done', 'Done')}
          </button>
        </div>
      </div>
    );
  }

  return shown ? (
    <button
      onClick={() => setDraft(shown)}
      className="w-full text-left p-2 rounded-md border border-input bg-muted/30 hover:bg-muted/50 transition-colors"
    >
      <p className="text-xs text-muted-foreground mb-0.5">{t('imageDetail.notes.label', 'Notes')}</p>
      <p className="text-sm line-clamp-2">{shown}</p>
    </button>
  ) : (
    <button
      onClick={() => setDraft('')}
      className="text-sm text-muted-foreground hover:text-foreground transition-colors"
    >
      {t('imageDetail.notes.add', '+ Add notes')}
    </button>
  );
};

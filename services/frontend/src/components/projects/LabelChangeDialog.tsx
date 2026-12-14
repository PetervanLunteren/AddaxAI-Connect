/**
 * Asked before a project loses a label that detection rules or species
 * reports use: a new SpeciesNet label list without it, or a narrower species
 * list of a fixed-class project. The server answers such a save with the
 * impact and writes nothing until it is sent again with the confirm flag.
 *
 * The label is then removed from the rules that use it, and a rule with no
 * label left is deleted. Counts only: rules are private, so the admin never
 * sees whose they are. The text says "notifications" for both kinds, the
 * name of the page where users set them up.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { Loader2 } from 'lucide-react';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/Dialog';
import { Button } from '../ui/Button';
import { ImpactBox } from '../ui/ImpactBox';
import { normalizeLabel } from '../../utils/labels';
import type { LabelChangeImpact } from '../../api/types';

interface LabelChangeDialogProps {
  /** The impact the server reported, or null when there is nothing to ask */
  impact: LabelChangeImpact | null;
  onClose: () => void;
  onConfirm: () => void;
  isPending?: boolean;
}

/** "wolf", "wolf and fox", "wolf, fox and badger" */
const listed = (labels: string[]): string => {
  const names = labels.map(normalizeLabel);
  if (names.length < 2) return names[0] ?? '';
  return t('projects.labelChange.list', '{{labels}} and {{last}}', {
    labels: names.slice(0, -1).join(', '),
    last: names[names.length - 1],
  });
};

export const LabelChangeDialog: React.FC<LabelChangeDialogProps> = ({
  impact, onClose, onConfirm, isPending = false,
}) => {
  const { t } = useTranslation();
  if (!impact) return null;

  const rules = impact.rules_updated + impact.rules_deleted;
  const bullets = [t('projects.labelChange.removed', {
    count: rules,
    labels: listed(impact.labels),
    defaultValue_one: '{{labels}} from {{count}} notification',
    defaultValue_other: '{{labels}} from {{count}} notifications',
  })];
  if (impact.rules_deleted > 0) {
    bullets.push(t('projects.labelChange.deleted', {
      count: impact.rules_deleted,
      defaultValue_one: '{{count}} notification has no other label and is deleted',
      defaultValue_other: '{{count}} notifications have no other label and are deleted',
    }));
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !isPending && onClose()}>
      <DialogContent onClose={isPending ? undefined : onClose}>
        <DialogHeader>
          <DialogTitle>{t('projects.labelChange.title', 'Your new list breaks some notifications')}</DialogTitle>
          <DialogDescription>
            {t('projects.labelChange.description', 'Users in this project have detection alerts and species reports set on labels that are not in your new list.')}
          </DialogDescription>
        </DialogHeader>
        <ImpactBox sections={[{ heading: t('projects.labelChange.heading', 'This will remove'), bullets }]}>
          {impact.users_emailed > 0 && (
            <p className="text-muted-foreground">
              {t('projects.labelChange.emailed', {
                count: impact.users_emailed,
                defaultValue_one: '{{count}} user gets an email that says what changed.',
                defaultValue_other: '{{count}} users get an email that says what changed.',
              })}
            </p>
          )}
        </ImpactBox>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending} autoFocus>
            {t('common.cancel', 'Cancel')}
          </Button>
          <Button variant="destructive" onClick={onConfirm} disabled={isPending}>
            {isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {t('projects.labelChange.confirm', 'Save and remove')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

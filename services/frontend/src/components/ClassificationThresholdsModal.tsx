/**
 * Per-species classification threshold overrides modal.
 *
 * Lists every relevant species (project allowed list, or global model
 * catalog if the allowed list is empty, plus historically observed species),
 * with a per-row checkbox + slider. Unchecked rows inherit the project
 * default; checked rows have their own threshold value stored in the
 * `overrides` map. The modal mutates state via `onChange` and never saves
 * on its own — the parent settings page's Save button handles that.
 * Each row can open the threshold check; applying its suggestion turns the
 * row's override on at the suggested value.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from './ui/Dialog';
import { Button } from './ui/Button';
import { imagesApi } from '../api/images';
import { speciesApi } from '../api/species';
import { useProject } from '../contexts/ProjectContext';
import { normalizeLabel } from '../utils/labels';
import { formatDecimals } from '../utils/numbers';
import { ThresholdCheckButton, ThresholdCheckDialog } from './ThresholdCheckDialog';

interface Props {
  open: boolean;
  onClose: () => void;
  defaultThreshold: number;
  overrides: Record<string, number>;
  onChange: (overrides: Record<string, number>) => void;
}

export function ClassificationThresholdsModal({
  open,
  onClose,
  defaultThreshold,
  overrides,
  onChange,
}: Props) {
  const { t } = useTranslation();
  const { selectedProject } = useProject();
  // The species whose threshold check is open.
  const [checking, setChecking] = React.useState<{ value: string; label: string } | null>(null);

  // Same source set as VerificationPanel's allSpeciesOptions, minus
  // person/vehicle/empty (not classifier outputs, so no per-class
  // threshold applies) and minus AI-on-current-image (no current
  // image on the settings page).
  const projectId = selectedProject?.id;
  const includedSpecies = selectedProject?.included_species ?? null;
  const needsGlobalCatalog = !includedSpecies || includedSpecies.length === 0;

  const { data: observedSpecies } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: open && projectId !== undefined,
  });
  const { data: globalCatalog } = useQuery({
    queryKey: ['available-species', projectId],
    queryFn: () => speciesApi.getAvailable(projectId!),
    enabled: open && needsGlobalCatalog && projectId !== undefined,
  });

  const speciesList = React.useMemo(() => {
    const byValue = new Map<string, { value: string; label: string }>();
    const add = (value: string) => {
      if (value === 'person' || value === 'vehicle' || value === 'empty') return;
      if (!byValue.has(value)) {
        byValue.set(value, { value, label: normalizeLabel(value) });
      }
    };
    if (includedSpecies && includedSpecies.length > 0) {
      includedSpecies.forEach(s => add(s));
    } else if (globalCatalog) {
      globalCatalog.species.forEach(s => add(s));
    }
    observedSpecies?.forEach(s => add(s.value));
    return Array.from(byValue.values()).sort((a, b) =>
      a.label.localeCompare(b.label),
    );
  }, [includedSpecies, globalCatalog, observedSpecies]);

  const toggleOverride = (species: string, checked: boolean) => {
    const next = { ...overrides };
    if (checked) {
      next[species] = defaultThreshold;
    } else {
      delete next[species];
    }
    onChange(next);
  };

  const setOverrideValue = (species: string, value: number) => {
    onChange({ ...overrides, [species]: value });
  };

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-2xl" onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{t('thresholds.species.title', 'Per-species classification thresholds')}</DialogTitle>
          <DialogDescription>
            {t('thresholds.species.help', 'Override the default threshold ({{threshold}}) for individual species. Unchecked species use the default.', {
              threshold: `${formatDecimals(defaultThreshold * 100, 0)}%`,
            })}
          </DialogDescription>
        </DialogHeader>

        {speciesList.length === 0 ? (
          <p className="text-sm text-muted-foreground py-8 text-center">
            {t('thresholds.species.empty', "No species available yet. Add observations or set the project's species filter.")}
          </p>
        ) : (
          <div className="max-h-[60vh] overflow-y-auto space-y-1">
            {speciesList.map(({ value, label }) => {
              const isOverridden = value in overrides;
              const effective = overrides[value] ?? defaultThreshold;
              return (
                <div
                  key={value}
                  className="flex items-center gap-3 p-2 rounded hover:bg-muted/40"
                >
                  <input
                    type="checkbox"
                    checked={isOverridden}
                    onChange={(e) => toggleOverride(value, e.target.checked)}
                    className="h-4 w-4 cursor-pointer accent-[#0f6064]"
                  />
                  <span className="flex-1 text-sm">{label}</span>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.01"
                    value={effective}
                    onChange={(e) =>
                      setOverrideValue(value, parseFloat(e.target.value))
                    }
                    disabled={!isOverridden}
                    className="w-40 h-2 rounded-lg appearance-none cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                    style={{
                      background: `linear-gradient(to right, #0f6064 0%, #0f6064 ${effective * 100}%, #e1eceb ${effective * 100}%, #e1eceb 100%)`,
                    }}
                  />
                  <span className="text-sm font-medium w-12 text-right">
                    {formatDecimals(effective * 100, 0)}%
                  </span>
                  <ThresholdCheckButton onClick={() => setChecking({ value, label })} />
                </div>
              );
            })}
          </div>
        )}

        <DialogFooter>
          <Button onClick={onClose}>{t('thresholds.species.done', 'Done')}</Button>
        </DialogFooter>
      </DialogContent>
      {checking && projectId !== undefined && (
        <ThresholdCheckDialog
          open
          onClose={() => setChecking(null)}
          projectId={projectId}
          target={{ mode: 'species', species: checking.value, label: checking.label }}
          current={overrides[checking.value] ?? defaultThreshold}
          onApply={(threshold) => setOverrideValue(checking.value, threshold)}
        />
      )}
    </Dialog>
  );
}

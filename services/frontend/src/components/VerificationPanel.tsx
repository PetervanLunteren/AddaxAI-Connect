/**
 * VerificationPanel component for human verification of species observations
 * Unified editable list pre-populated from AI predictions
 *
 * The keyboard shortcuts live in ImageDetailModal and reach this panel
 * through its ref: focus moves between rows, digits type the count, species
 * slots, attribute keys, and "same as last" copy the previous verification.
 *
 * One panel belongs to one image: the modal mounts it with key={uuid}, and
 * every save takes the uuid of imageDetail, so a form can never be saved
 * onto another photo. A save gets its uuid and payload as mutation
 * variables and reads them back from there, because TanStack Query hands a
 * running mutation the callbacks of the newest render.
 */
import React, { useState, useEffect, forwardRef, useImperativeHandle } from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Minus, X, Loader2, Check, Copy, ChevronDown } from 'lucide-react';
import { Button } from './ui/Button';
import { Kbd } from './ui/Kbd';
import { Card, CardContent } from './ui/Card';
import { CreatableSpeciesSelect, Option } from './ui/CreatableSelect';
import { apiErrorMessage } from '../api/client';
import { imagesApi } from '../api/images';
import { speciesApi } from '../api/species';
import { useProject } from '../contexts/ProjectContext';
import { normalizeLabel } from '../utils/labels';
import type { ImageDetail, HumanObservationInput, SaveVerificationRequest } from '../api/types';
import { Select } from './ui/Select';

interface VerificationPanelProps {
  imageDetail: ImageDetail;
  /** Called after a verification is stored, with what was sent, so the
   *  parent can offer to undo it. */
  onVerificationSaved?: (uuid: string, payload: SaveVerificationRequest) => void;
  /** The rows of the last non-empty verification saved this session, for
   *  "Same as last". Kept by the modal, which outlives the panel. */
  lastSaved: HumanObservationInput[] | null;
  highlightedSpecies?: string | null;
}

/** What one save sends, passed as mutation variables. */
interface VerificationSave {
  uuid: string;
  payload: SaveVerificationRequest;
}

const sendVerification = ({ uuid, payload }: VerificationSave) =>
  imagesApi.saveVerification(uuid, payload);

interface ObservationRow {
  id: string;
  species: Option | null;
  sex: string;
  life_stage: string;
  behavior: string;
  count: number;
  isAiSuggested: boolean;  // Track if this row is from AI and not yet modified
}

const SEX_OPTIONS = ['unknown', 'male', 'female'] as const;
const LIFE_STAGE_OPTIONS = ['unknown', 'adult', 'subadult', 'juvenile'] as const;
const BEHAVIOR_OPTIONS = [
  'unknown', 'traveling', 'foraging', 'resting', 'vigilance',
  'drinking', 'grooming', 'courtship', 'nursing', 'aggression', 'marking',
] as const;

// What a sex, life stage or behaviour is shown as. The stored value stays
// the English word. A value that is not listed shows as it is stored.
const ATTRIBUTE_LABELS: Record<string, string> = {
  male: t('verification.sex.male', 'Male'),
  female: t('verification.sex.female', 'Female'),
  adult: t('verification.lifeStage.adult', 'Adult'),
  subadult: t('verification.lifeStage.subadult', 'Subadult'),
  juvenile: t('verification.lifeStage.juvenile', 'Juvenile'),
  traveling: t('verification.behavior.traveling', 'Traveling'),
  foraging: t('verification.behavior.foraging', 'Foraging'),
  resting: t('verification.behavior.resting', 'Resting'),
  vigilance: t('verification.behavior.vigilance', 'Vigilance'),
  drinking: t('verification.behavior.drinking', 'Drinking'),
  grooming: t('verification.behavior.grooming', 'Grooming'),
  courtship: t('verification.behavior.courtship', 'Courtship'),
  nursing: t('verification.behavior.nursing', 'Nursing'),
  aggression: t('verification.behavior.aggression', 'Aggression'),
  marking: t('verification.behavior.marking', 'Marking'),
};

const attributeLabel = (value: string): string =>
  ATTRIBUTE_LABELS[value] ?? value.charAt(0).toUpperCase() + value.slice(1);

// Compact attribute dropdown (sex / life stage / behaviour). Native selects
// hide the OS arrow with appearance-none, so render our own small chevron and
// keep the tight h-7 sizing these rows need. The wrapper carries the flex
// shrink behaviour so the select can stay w-full inside it.
function CompactSelect({
  value,
  onChange,
  title,
  children,
}: {
  value: string;
  onChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;
  title: string;
  children: React.ReactNode;
}) {
  return (
    // eslint-disable-next-line i18next/no-literal-string
    <Select size="sm" wrapperClassName="min-w-0 shrink" value={value} onChange={onChange} title={title}>
      {children}
    </Select>
  );
}

// One small line under the empty state of an image without visible
// detections. It shows how close the image came to the project's thresholds,
// so borderline empties can be told apart from truly empty ones.
function EmptyReasonHint({ imageDetail }: { imageDetail: ImageDetail }) {
  const { t } = useTranslation();
  const { selectedProject } = useProject();

  if (imageDetail.detections.length > 0) return null;

  const hidden = imageDetail.hidden_detection;
  const pct = (v: number) => `${Math.round(v * 100)}%`;

  let text: string;
  if (!hidden) {
    text = t('verification.empty.nothing', 'The detector found nothing in this image, not even a weak detection.');
  } else if (hidden.hidden_by === 'detection_threshold') {
    const confidence = pct(hidden.confidence);
    if (selectedProject?.detection_threshold != null) {
      const threshold = pct(selectedProject.detection_threshold);
      text =
        hidden.category === 'person'
          ? t('verification.empty.personThreshold', 'Empty because of the detection threshold. The detector saw a possible person at {{confidence}}, and the threshold is {{threshold}}.', { confidence, threshold })
          : hidden.category === 'vehicle'
            ? t('verification.empty.vehicleThreshold', 'Empty because of the detection threshold. The detector saw a possible vehicle at {{confidence}}, and the threshold is {{threshold}}.', { confidence, threshold })
            : t('verification.empty.animalThreshold', 'Empty because of the detection threshold. The detector saw a possible animal at {{confidence}}, and the threshold is {{threshold}}.', { confidence, threshold });
    } else {
      text =
        hidden.category === 'person'
          ? t('verification.empty.person', 'Empty because of the detection threshold. The detector saw a possible person at {{confidence}}.', { confidence })
          : hidden.category === 'vehicle'
            ? t('verification.empty.vehicle', 'Empty because of the detection threshold. The detector saw a possible vehicle at {{confidence}}.', { confidence })
            : t('verification.empty.animal', 'Empty because of the detection threshold. The detector saw a possible animal at {{confidence}}.', { confidence });
    }
  } else {
    // Effective species threshold, mirroring the backend coalesce of
    // overrides[species] then default (shared/classification_threshold.py).
    const thresholds = selectedProject?.classification_thresholds;
    const speciesThreshold = hidden.species !== null
      ? thresholds?.overrides?.[hidden.species] ?? thresholds?.default ?? null
      : null;
    const confidence = pct(hidden.confidence);
    if (hidden.species !== null && hidden.species_confidence !== null) {
      const species = normalizeLabel(hidden.species);
      const speciesConfidence = pct(hidden.species_confidence);
      text = speciesThreshold != null
        ? t('verification.empty.speciesThreshold', 'Empty because of the species threshold. An animal was detected at {{confidence}}, but the species guess ({{species}} at {{speciesConfidence}}) needed {{threshold}}.', { confidence, species, speciesConfidence, threshold: pct(speciesThreshold) })
        : t('verification.empty.species', 'Empty because of the species threshold. An animal was detected at {{confidence}}, but the species guess ({{species}} at {{speciesConfidence}}) stayed under it.', { confidence, species, speciesConfidence });
    } else {
      // The server sends a species and its confidence together, or neither
      text = t('verification.empty.noGuess', 'Empty because of the species threshold. An animal was detected at {{confidence}}, but the species guess stayed under it.', { confidence });
    }
  }

  return (
    <p className="text-xs text-muted-foreground text-center mt-2">{text}</p>
  );
}

// Expose methods for parent components (keyboard shortcuts, bbox linking, notes)
export interface VerificationPanelRef {
  save: (onComplete?: () => void) => void;
  saveNotes: () => void;
  noAnimals: (onComplete?: () => void) => void;
  highlightSpecies: (species: string) => void;
  getNotes: () => string;
  setNotes: (notes: string) => void;
  focusNext: () => void;
  focusPrevious: () => void;
  deleteFocused: () => void;
  /** True when at least one observation row exists. */
  hasObservations: () => boolean;
  /** Set the focused observation's count directly (digit typing). */
  setCountFocused: (count: number) => void;
  /** Set the focused observation's species, or add a first row with it
   *  (species shortcut slots). */
  applySpeciesToFocused: (species: Option) => void;
  /** Set the focused observation's sex or life stage (attribute keys). The
   *  same value again sets it back to unknown. */
  setAttributeFocused: (field: 'sex' | 'life_stage', value: string) => void;
  /** Replace the rows with the composition saved last in this session.
   *  False when nothing was saved yet. */
  copyFromLast: () => boolean;
}

export const VerificationPanel = forwardRef<VerificationPanelRef, VerificationPanelProps>(({
  imageDetail,
  onVerificationSaved,
  lastSaved,
  highlightedSpecies,
}, ref) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { selectedProject } = useProject();
  const imageUuid = imageDetail.uuid;

  // Invalidate every cache that depends on an image's verification state.
  // Called from all three mutations so the grid chips, the species
  // dropdown, and the dashboard all refresh together.
  const invalidateAfterVerification = (uuid: string) => {
    queryClient.invalidateQueries({ queryKey: ['image', uuid] });
    queryClient.invalidateQueries({ queryKey: ['images'] });
    queryClient.invalidateQueries({ queryKey: ['species'] });
    queryClient.invalidateQueries({ queryKey: ['statistics'] });
  };

  // Local state for form
  const [observations, setObservations] = useState<ObservationRow[]>([]);
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [highlightedRowId, setHighlightedRowId] = useState<string | null>(null);
  // Observation ids whose sex/age/behaviour dropdowns are expanded on
  // phones. On sm+ the dropdowns are always visible and this is unused.
  const [expandedDetails, setExpandedDetails] = useState<Set<string>>(new Set());
  const [isEditing, setIsEditing] = useState(!imageDetail.verification.is_verified);
  const [focusedIndex, setFocusedIndex] = useState<number>(0);

  // Source 1: historical species observed in this project's database, so a
  // label like "bear" stays pickable even if it has been removed from the
  // project's allowed list since some images were recorded.
  const projectId = selectedProject?.id;
  const { data: observedSpecies, isLoading: observedLoading } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: projectId !== undefined,
  });

  // Source 2: global model catalog. Only fetched as a fallback for projects
  // whose included_species is null/empty (which means "all species allowed").
  const includedSpecies = selectedProject?.included_species ?? null;
  const needsGlobalCatalog = !includedSpecies || includedSpecies.length === 0;
  const { data: globalCatalog, isLoading: globalLoading } = useQuery({
    queryKey: ['available-species', projectId],
    queryFn: () => speciesApi.getAvailable(projectId!),
    enabled: needsGlobalCatalog && projectId !== undefined,
  });

  const speciesLoading = observedLoading || globalLoading;

  // Aggregate AI predictions by species (including person/vehicle)
  const aiPredictions = React.useMemo(() => {
    const speciesMap: Record<string, { count: number; maxConfidence: number }> = {};

    imageDetail.detections.forEach(detection => {
      // Count person and vehicle detections directly
      if (detection.category === 'person' || detection.category === 'vehicle') {
        const key = detection.category;
        if (!speciesMap[key]) {
          speciesMap[key] = { count: 0, maxConfidence: 0 };
        }
        speciesMap[key].count += 1;
        speciesMap[key].maxConfidence = Math.max(
          speciesMap[key].maxConfidence,
          detection.confidence
        );
      }

      // Count animal species from classifications
      detection.classifications.forEach(cls => {
        if (!speciesMap[cls.species]) {
          speciesMap[cls.species] = { count: 0, maxConfidence: 0 };
        }
        speciesMap[cls.species].count += 1;
        speciesMap[cls.species].maxConfidence = Math.max(
          speciesMap[cls.species].maxConfidence,
          cls.confidence
        );
      });
    });

    return Object.entries(speciesMap).map(([species, data]) => ({
      species,
      count: data.count,
      confidence: data.maxConfidence,
    }));
  }, [imageDetail.detections]);

  // The stored rows as one text, without their ids. Every save writes the
  // rows again under new ids, so only the content says whether they changed.
  const savedRowsKey = React.useMemo(
    () => imageDetail.human_observations
      .map(obs => `${obs.species}:${obs.count}:${obs.sex || 'unknown'}:${obs.life_stage || 'unknown'}:${obs.behavior || 'unknown'}`)
      .sort()
      .join(','),
    [imageDetail.human_observations],
  );

  // Fill the rows from the stored observations or the AI predictions. Only
  // when those change: a like, a flag, a tag or a saved note reloads the
  // image, and must not wipe rows the user is still editing.
  useEffect(() => {
    if (imageDetail) {
      if (imageDetail.human_observations.length > 0) {
        // Use existing human observations (already verified)
        const existingObs = imageDetail.human_observations.map((obs) => ({
          id: `existing-${obs.id}`,
          species: { label: normalizeLabel(obs.species), value: obs.species },
          sex: obs.sex || 'unknown',
          life_stage: obs.life_stage || 'unknown',
          behavior: obs.behavior || 'unknown',
          count: obs.count,
          isAiSuggested: false,
        }));
        setObservations(existingObs);
      } else {
        // Pre-populate from AI predictions (AI doesn't predict sex/life_stage)
        const aiObs = aiPredictions.map((pred, idx) => ({
          id: `ai-${idx}`,
          species: { label: normalizeLabel(pred.species), value: pred.species },
          sex: 'unknown',
          life_stage: 'unknown',
          behavior: 'unknown',
          count: pred.count,
          isAiSuggested: true,
        }));
        setObservations(aiObs);
      }
    }
  }, [savedRowsKey, aiPredictions]);

  useEffect(() => {
    setNotes(imageDetail.verification.notes || '');
  }, [imageDetail.verification.notes]);

  // Handle highlighting from bbox clicks
  useEffect(() => {
    if (highlightedSpecies) {
      const row = observations.find(obs => obs.species?.value === highlightedSpecies);
      if (row) {
        setHighlightedRowId(row.id);
        // Clear highlight after animation
        setTimeout(() => setHighlightedRowId(null), 1500);
      }
    }
  }, [highlightedSpecies, observations]);

  // Round-trip the saved observations unchanged. Every save replaces all
  // observations of the image, so a payload that drops sex / life_stage /
  // behavior erases them. Edit (unverify) and the notes save resend the
  // stored rows as-is, so they must map every field.
  const savedObservationsAsInput = (): HumanObservationInput[] =>
    imageDetail.human_observations.map(obs => ({
      species: obs.species,
      count: obs.count,
      sex: obs.sex || 'unknown',
      life_stage: obs.life_stage || 'unknown',
      behavior: obs.behavior || 'unknown',
    }));

  // Verify, with the rows of the form or with none ("no animals"). One
  // mutation for both, so a save of either kind blocks the other.
  const verifyMutation = useMutation({
    mutationFn: sendVerification,
    onSuccess: (_data, { uuid, payload }) => {
      invalidateAfterVerification(uuid);
      setError(null);
      setIsEditing(false);
      onVerificationSaved?.(uuid, payload);
    },
    onError: (err) => {
      setError(t('verification.saveFailed', 'Failed to save verification, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  // Unverify (Edit on a verified image) and notes. Both resend the stored
  // rows as they are.
  const resaveMutation = useMutation({
    mutationFn: sendVerification,
    onSuccess: (_data, { uuid }) => invalidateAfterVerification(uuid),
  });

  // Start a verify, unless one is still running. onSaved runs only after a
  // successful save: on an error the user stays here and sees it.
  const verify = (rows: HumanObservationInput[], onSaved?: () => void) => {
    if (verifyMutation.isPending) return;
    verifyMutation.mutate(
      { uuid: imageUuid, payload: { is_verified: true, notes: notes || null, observations: rows } },
      { onSuccess: () => onSaved?.() },
    );
  };

  // The form rows that can be saved
  const formRowsAsInput = (): HumanObservationInput[] =>
    observations
      .filter(obs => obs.species !== null && obs.count > 0)
      .map(obs => ({
        species: obs.species!.value,
        count: obs.count,
        sex: obs.sex,
        life_stage: obs.life_stage,
        behavior: obs.behavior,
      }));

  // Expose methods for parent components
  useImperativeHandle(ref, () => ({
    save: (onSaved?: () => void) => {
      if (canSave) {
        verify(formRowsAsInput(), onSaved);
      } else if (!verifyMutation.isPending) {
        // Nothing changed on a verified image, just move on
        onSaved?.();
      }
    },
    saveNotes: () => {
      if (!resaveMutation.isPending) {
        resaveMutation.mutate({
          uuid: imageUuid,
          payload: {
            is_verified: imageDetail.verification.is_verified,
            notes: notes || null,
            observations: savedObservationsAsInput(),
          },
        });
      }
    },
    noAnimals: (onSaved?: () => void) => verify([], onSaved),
    highlightSpecies: (species: string) => {
      const row = observations.find(obs => obs.species?.value === species);
      if (row) {
        setHighlightedRowId(row.id);
        setTimeout(() => setHighlightedRowId(null), 1500);
      }
    },
    getNotes: () => notes,
    setNotes: (newNotes: string) => setNotes(newNotes),
    focusNext: () => {
      if (observations.length > 0) {
        setFocusedIndex(prev => (prev + 1) % observations.length);
      }
    },
    focusPrevious: () => {
      if (observations.length > 0) {
        setFocusedIndex(prev => (prev - 1 + observations.length) % observations.length);
      }
    },
    setAttributeFocused: (field, value) => {
      if (observations.length > 0 && focusedIndex < observations.length) {
        const id = observations[focusedIndex].id;
        setObservations(prev =>
          prev.map(obs =>
            obs.id === id
              ? { ...obs, [field]: obs[field] === value ? 'unknown' : value, isAiSuggested: false }
              : obs
          )
        );
      }
    },
    copyFromLast,
    deleteFocused: () => {
      if (observations.length > 0 && focusedIndex < observations.length) {
        const idToRemove = observations[focusedIndex].id;
        removeObservation(idToRemove);
        // Adjust focus index if needed
        if (focusedIndex >= observations.length - 1 && focusedIndex > 0) {
          setFocusedIndex(focusedIndex - 1);
        }
      }
    },
    hasObservations: () => observations.length > 0,
    setCountFocused: (count: number) => {
      if (observations.length > 0 && focusedIndex < observations.length) {
        const id = observations[focusedIndex].id;
        setObservations(prev =>
          prev.map(obs =>
            obs.id === id
              ? { ...obs, count: Math.max(1, count), isAiSuggested: false }
              : obs
          )
        );
      }
    },
    applySpeciesToFocused: (species: Option) => {
      if (observations.length > 0 && focusedIndex < observations.length) {
        updateSpecies(observations[focusedIndex].id, species);
      } else {
        setObservations([
          { id: `new-${Date.now()}`, species, sex: 'unknown', life_stage: 'unknown', behavior: 'unknown', count: 1, isAiSuggested: false },
        ]);
        setFocusedIndex(0);
      }
    },
  }));

  // Replace the rows with the last saved composition. Fresh ids, and marked
  // as human input so nothing reads as an AI suggestion.
  function copyFromLast(): boolean {
    // On a verified image the rows are read-only until Edit, and Edit
    // reseeds them from the saved observations, so a copy now would be
    // lost silently. Report it as nothing to copy so the key says so.
    if (!lastSaved || (imageDetail.verification.is_verified && !isEditing)) return false;
    const stamp = Date.now();
    setObservations(
      lastSaved.map((obs, i) => ({
        id: `copy-${stamp}-${i}`,
        species: { value: obs.species, label: normalizeLabel(obs.species) },
        sex: obs.sex || 'unknown',
        life_stage: obs.life_stage || 'unknown',
        behavior: obs.behavior || 'unknown',
        count: obs.count,
        isAiSuggested: false,
      })),
    );
    setFocusedIndex(0);
    return true;
  }

  // Add new observation row
  const addObservation = () => {
    setObservations(prev => [
      ...prev,
      { id: `new-${Date.now()}`, species: null, sex: 'unknown', life_stage: 'unknown', behavior: 'unknown', count: 1, isAiSuggested: false },
    ]);
  };

  // Remove observation row
  const removeObservation = (id: string) => {
    setObservations(prev => prev.filter(obs => obs.id !== id));
  };

  // Split an observation into two rows with the same species. The
  // original keeps most of the count; the copy gets 1. The user then
  // adjusts sex/life_stage/count on each row.
  const splitObservation = (id: string) => {
    setObservations(prev => {
      const idx = prev.findIndex(obs => obs.id === id);
      if (idx === -1) return prev;
      const original = prev[idx];
      const newCount = Math.max(1, original.count - 1);
      const copy: ObservationRow = {
        id: `split-${Date.now()}`,
        species: original.species ? { ...original.species } : null,
        sex: 'unknown',
        life_stage: 'unknown',
        behavior: 'unknown',
        count: 1,
        isAiSuggested: false,
      };
      const updated = [...prev];
      updated[idx] = { ...original, count: newCount, isAiSuggested: false };
      updated.splice(idx + 1, 0, copy);
      return updated;
    });
  };

  // Update observation species (marks as human-modified)
  const updateSpecies = (id: string, species: Option | null) => {
    setObservations(prev =>
      prev.map(obs => (obs.id === id ? { ...obs, species, isAiSuggested: false } : obs))
    );
  };

  // Increment count (marks as human-modified)
  const incrementCount = (id: string) => {
    setObservations(prev =>
      prev.map(obs => (obs.id === id ? { ...obs, count: obs.count + 1, isAiSuggested: false } : obs))
    );
  };

  // Decrement count (marks as human-modified, min 1)
  const decrementCount = (id: string) => {
    setObservations(prev =>
      prev.map(obs => (obs.id === id ? { ...obs, count: Math.max(1, obs.count - 1), isAiSuggested: false } : obs))
    );
  };

  // Direct count update (marks as human-modified)
  const updateCount = (id: string, count: number) => {
    setObservations(prev =>
      prev.map(obs => (obs.id === id ? { ...obs, count: Math.max(1, count), isAiSuggested: false } : obs))
    );
  };

  // Build species options for the dropdown as a union of three sources:
  // 1) the project's allowed list (or the global model catalog when the
  //    allowed list is null/empty, which semantically means "all allowed"),
  // 2) every species ever recorded in this project's DB, so old labels
  //    that have since been removed from the whitelist stay pickable, and
  // 3) any species the AI predicted on the current image, as a safety net.
  // Person and Vehicle are always included since they are valid annotation
  // targets even though they aren't species.
  const allSpeciesOptions = React.useMemo(() => {
    const byValue = new Map<string, Option>();

    const add = (value: string, label?: string) => {
      if (!byValue.has(value)) {
        byValue.set(value, { value, label: label ?? normalizeLabel(value) });
      }
    };

    if (includedSpecies && includedSpecies.length > 0) {
      includedSpecies.forEach(s => add(s));
    } else if (globalCatalog) {
      globalCatalog.species.forEach(s => add(s));
    }

    observedSpecies?.forEach(s => add(s.value, s.label));

    aiPredictions.forEach(pred => add(pred.species));

    add('person', normalizeLabel('person'));
    add('vehicle', normalizeLabel('vehicle'));

    return Array.from(byValue.values()).sort((a, b) => a.label.localeCompare(b.label));
  }, [includedSpecies, globalCatalog, observedSpecies, aiPredictions]);

  // Check if save button should be enabled
  const canSave = React.useMemo(() => {
    // Always allow saving if not yet verified
    if (!imageDetail.verification.is_verified) {
      return true;
    }

    // If already verified, only enable if there are changes
    const currentObs = observations
      .filter(obs => obs.species !== null)
      .map(obs => `${obs.species!.value}:${obs.count}:${obs.sex}:${obs.life_stage}:${obs.behavior}`)
      .sort()
      .join(',');

    return (
      currentObs !== savedRowsKey ||
      notes !== (imageDetail.verification.notes || '')
    );
  }, [observations, notes, imageDetail, savedRowsKey]);


  // Read-only view for verified images
  if (imageDetail.verification.is_verified && !isEditing) {
    return (
      <div className="relative">
        {/* Verified badge */}
        <div
          className="absolute -top-2 -right-2 w-6 h-6 rounded-full flex items-center justify-center z-10"
          style={{ backgroundColor: '#0f6064' }}
          title={t('verification.verified', 'Verified')}
        >
          <Check className="h-3.5 w-3.5 text-white" strokeWidth={3} />
        </div>

        <Card>
          <CardContent className="pt-4 pb-3">
            {/* Species list - read only */}
            <div className="space-y-2">
              {imageDetail.human_observations.length === 0 ? (
                <div className="flex flex-col justify-center items-center py-1.5 px-2">
                  <span className="text-sm text-muted-foreground">{t('verification.empty.label', 'Empty')}</span>
                  <EmptyReasonHint imageDetail={imageDetail} />
                </div>
              ) : (
                imageDetail.human_observations.map((obs) => (
                  <div
                    key={obs.id}
                    className="py-1.5 px-2 rounded"
                    style={{ backgroundColor: 'rgba(15, 96, 100, 0.1)' }}
                  >
                    <div className="flex justify-between items-center">
                      <span className="text-sm">{normalizeLabel(obs.species)}</span>
                      <span className="text-sm text-muted-foreground">× {obs.count}</span>
                    </div>
                    {(obs.sex !== 'unknown' || obs.life_stage !== 'unknown' || obs.behavior !== 'unknown') && (
                      <div className="text-xs text-muted-foreground mt-0.5">
                        {[
                          obs.sex !== 'unknown' ? attributeLabel(obs.sex) : null,
                          obs.life_stage !== 'unknown' ? attributeLabel(obs.life_stage) : null,
                          obs.behavior !== 'unknown' ? attributeLabel(obs.behavior) : null,
                        ].filter(Boolean).join(' · ')}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            {/* Verified status */}
            <p className="text-sm text-muted-foreground mt-4 text-center">
              {t('verification.verifiedBy', 'Verified by {{email}}', { email: imageDetail.verification.verified_by_email })}
            </p>

            {/* Edit button */}
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                resaveMutation.mutate({
                  uuid: imageUuid,
                  payload: {
                    is_verified: false,
                    notes: imageDetail.verification.notes || null,
                    observations: savedObservationsAsInput(),
                  },
                });
                setIsEditing(true);
              }}
              disabled={resaveMutation.isPending}
              className="w-full mt-3"
            >
              {resaveMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('common.loadingDots', 'Loading...')}
                </>
              ) : (
                t('verification.edit', 'Edit')
              )}
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  // Editable view for unverified images or when editing
  return (
    <Card>
      <CardContent className="pt-4 pb-3">
        <div className="space-y-2">
          {observations.length === 0 && (
            <div className="flex flex-col items-center justify-center p-2 rounded-md border border-input bg-background">
              <span className="text-sm text-muted-foreground h-9 flex items-center">{t('verification.noDetections', 'No detections')}</span>
              <EmptyReasonHint imageDetail={imageDetail} />
            </div>
          )}
          {observations.map((obs, index) => (
            <div
              key={obs.id}
              className={`
                p-2 rounded-md space-y-2 transition-all duration-300
                border border-input bg-background
                ${index === focusedIndex || highlightedRowId === obs.id ? 'ring-2 ring-primary ring-offset-1' : ''}
              `}
            >
              {/* Row 1: species + count + split + remove */}
              <div className="flex items-center gap-1">
                <div className="flex-1 min-w-0">
                  <CreatableSpeciesSelect
                    options={allSpeciesOptions}
                    value={obs.species}
                    onChange={(selected) => updateSpecies(obs.id, selected)}
                    placeholder={t('verification.speciesPlaceholder', 'Select or type...')}
                    isLoading={speciesLoading}
                  />
                </div>
                <div className="flex items-center flex-shrink-0 h-7 border border-input rounded-md overflow-hidden">
                  <button
                    type="button"
                    onClick={() => decrementCount(obs.id)}
                    className="h-full w-7 flex items-center justify-center hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
                    title={t('verification.decrease', 'Decrease count')}
                  >
                    <Minus className="h-3.5 w-3.5" />
                  </button>
                  <input
                    type="number"
                    min="1"
                    value={obs.count}
                    onChange={(e) => updateCount(obs.id, parseInt(e.target.value) || 1)}
                    className="w-8 h-full px-0.5 text-center border-0 bg-transparent text-sm font-medium focus:outline-none [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                  />
                  <button
                    type="button"
                    onClick={() => incrementCount(obs.id)}
                    className="h-full w-7 flex items-center justify-center hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
                    title={t('verification.increase', 'Increase count')}
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => splitObservation(obs.id)}
                  className="h-7 w-7 flex items-center justify-center rounded-md border border-input hover:bg-muted text-muted-foreground hover:text-foreground transition-colors flex-shrink-0"
                  title={t('verification.split', 'Split into two rows')}
                >
                  <Copy className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => removeObservation(obs.id)}
                  className="h-7 w-7 flex items-center justify-center rounded-md border border-input hover:bg-destructive/10 text-muted-foreground hover:text-destructive transition-colors flex-shrink-0"
                  title={t('verification.remove', 'Remove')}
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>

              {/* Row 3: sex, age, behaviour. On phones the dropdowns sit
                  behind a details toggle so a card stays short, on sm+
                  they are always visible. */}
              <button
                type="button"
                onClick={() =>
                  setExpandedDetails(prev => {
                    const next = new Set(prev);
                    if (next.has(obs.id)) next.delete(obs.id);
                    else next.add(obs.id);
                    return next;
                  })
                }
                className="sm:hidden flex items-center gap-1 text-sm text-muted-foreground"
              >
                <ChevronDown
                  className={`h-4 w-4 transition-transform ${expandedDetails.has(obs.id) ? '' : '-rotate-90'}`}
                />
                {[obs.sex, obs.life_stage, obs.behavior]
                  .filter(v => v !== 'unknown')
                  .map(attributeLabel)
                  .join(', ') || t('verification.details', 'Details')}
              </button>
              <div
                className={`${expandedDetails.has(obs.id) ? 'flex' : 'hidden'} sm:flex flex-wrap items-center gap-1`}
              >
                <CompactSelect
                  value={obs.sex}
                  onChange={(e) => setObservations(prev =>
                    prev.map(o => o.id === obs.id ? { ...o, sex: e.target.value, isAiSuggested: false } : o)
                  )}
                  title={t('verification.sex.label', 'Sex')}
                >
                  {SEX_OPTIONS.map(v => (
                    <option key={v} value={v}>
                      {v === 'unknown' ? t('verification.sex.unknown', 'Sex: unknown') : attributeLabel(v)}
                    </option>
                  ))}
                </CompactSelect>
                <CompactSelect
                  value={obs.life_stage}
                  onChange={(e) => setObservations(prev =>
                    prev.map(o => o.id === obs.id ? { ...o, life_stage: e.target.value, isAiSuggested: false } : o)
                  )}
                  title={t('verification.lifeStage.label', 'Life stage')}
                >
                  {LIFE_STAGE_OPTIONS.map(v => (
                    <option key={v} value={v}>
                      {v === 'unknown' ? t('verification.lifeStage.unknown', 'Age: unknown') : attributeLabel(v)}
                    </option>
                  ))}
                </CompactSelect>
                <CompactSelect
                  value={obs.behavior}
                  onChange={(e) => setObservations(prev =>
                    prev.map(o => o.id === obs.id ? { ...o, behavior: e.target.value, isAiSuggested: false } : o)
                  )}
                  title={t('verification.behavior.label', 'Behaviour')}
                >
                  {BEHAVIOR_OPTIONS.map(v => (
                    <option key={v} value={v}>
                      {v === 'unknown' ? t('verification.behavior.unknown', 'Behaviour: unknown') : attributeLabel(v)}
                    </option>
                  ))}
                </CompactSelect>
              </div>
            </div>
          ))}

          <div className="flex gap-2 mt-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={addObservation}
              className="flex-1"
            >
              <Plus className="h-4 w-4 mr-1" />
              {t('verification.addObservation', 'Add observation')}
            </Button>
            {/* Always shown so the option is never a surprise, disabled until
                something was saved. C does the same from the keyboard. */}
            <Button
              variant="ghost"
              size="sm"
              onClick={copyFromLast}
              disabled={!lastSaved}
              title={lastSaved ? t('verification.sameAsLast.hint', 'Same rows as the last saved image (C)') : t('verification.sameAsLast.nothing', 'Nothing saved yet in this session')}
              className="flex-1"
            >
              <Copy className="h-4 w-4 mr-1" />
              {t('verification.sameAsLast.button', 'Same as last')}
              <Kbd>C</Kbd>
            </Button>
          </div>
        </div>

        {/* Error message */}
        {error && (
          <div className="mt-3 p-2 bg-destructive/10 text-destructive text-sm rounded-md">
            {error}
          </div>
        )}

        {/* Save button */}
        <Button
          className="w-full mt-4"
          onClick={() => verify(formRowsAsInput())}
          disabled={verifyMutation.isPending || !canSave}
        >
          {verifyMutation.isPending ? (
            <>
              <Loader2 className="h-4 w-4 mr-2 animate-spin" />
              {t('verification.verifying', 'Verifying...')}
            </>
          ) : (
            <>
              <Check className="h-4 w-4 mr-2" />
              {t('verification.verify', 'Verify')}
              <Kbd onPrimary>⏎</Kbd>
            </>
          )}
        </Button>

        {/* Status message */}
        <p className="text-sm text-muted-foreground mt-3 text-center">
          {imageDetail.verification.is_verified
            ? t('verification.verifiedBy', 'Verified by {{email}}', { email: imageDetail.verification.verified_by_email })
            : t('verification.notVerified', 'Not verified yet')}
        </p>
      </CardContent>
    </Card>
  );
});

VerificationPanel.displayName = 'VerificationPanel'; // eslint-disable-line i18next/no-literal-string

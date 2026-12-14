/**
 * Project Settings Page
 *
 * Allows project admins and server admins to adjust project-level settings.
 * Includes detection confidence threshold and species filtering.
 */
import React, { useState, useEffect, useRef } from 'react';
import { t } from 'i18next';
import { Trans, useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, Save, Check, X, ChevronDown, ChevronUp, RotateCcw, Undo2, ExternalLink } from 'lucide-react';
import { Card, CardContent } from '../../components/ui/Card';
import { Callout } from '../../components/ui/Callout';
import { Button, buttonVariants } from '../../components/ui/Button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../../components/ui/Dialog';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import { MultiSelect, Option } from '../../components/ui/MultiSelect';
import { SiteGroupsModal } from '../../components/SiteGroupsModal';
import { ClassificationThresholdsModal } from '../../components/ClassificationThresholdsModal';
import { SpeciesLabelsRow, captionLinkClass } from '../../components/projects/SpeciesLabelsRow';
import { ThresholdCheckButton, ThresholdCheckDialog } from '../../components/ThresholdCheckDialog';
import { useProject } from '../../contexts/ProjectContext';
import { adminApi } from '../../api/admin';
import { labelChangeImpact, projectsApi } from '../../api/projects';
import { apiErrorMessage } from '../../api/client';
import { LabelChangeDialog } from '../../components/projects/LabelChangeDialog';
import { statisticsApi } from '../../api/statistics';
import { siteGroupsApi } from '../../api/siteGroups';
import { sitesApi } from '../../api/sites';
import { normalizeLabel } from '../../utils/labels';
import { speciesApi } from '../../api/species';
import { classificationModelsApi } from '../../api/classificationModels';
import type { LabelChangeImpact, ProjectUpdate, IndependenceSummaryResponse, DetectionCountResponse, SiteGroup } from '../../api/types';
import { Select } from '../../components/ui/Select';
import { Switch } from '../../components/ui/Switch';
import { SettingRow, SettingRowDivider } from '../../components/ui/SettingRow';
import { formatLocale } from '../../utils/locale';
import { formatDecimals, formatNumber } from '../../utils/numbers';

// The species names setting: the model's own class names, or a language the
// model has (label_languages of the project). The browser knows what a
// language code is called, so there is no table of names here.
const ORIGINAL_NAMES = 'original';
const LANGUAGE_NAMES = new Intl.DisplayNames(formatLocale(), { type: 'language' });

const INDEPENDENCE_INTERVAL_OPTIONS = [
  { value: 0, label: t('projectSettings.interval.disabled', 'Disabled') },
  ...[2, 5, 15, 30, 60].map((minutes) => ({
    value: minutes,
    label: t('projectSettings.interval.minutes', {
      count: minutes,
      defaultValue_one: '{{count}} minute',
      defaultValue_other: '{{count}} minutes',
    }),
  })),
];

// What happens with a detected person or vehicle. Stored as two booleans
// per category (blur, delete); delete implies blur, so delete wins when
// reading the pair back.
type PrivacyChoice = 'keep' | 'blur' | 'delete';

function privacyChoice(blur: boolean | undefined, remove: boolean | undefined): PrivacyChoice {
  if (remove) return 'delete';
  if (blur ?? true) return 'blur';
  return 'keep';
}

const PRIVACY_OPTIONS: { value: PrivacyChoice; label: string }[] = [
  { value: 'keep', label: t('projectSettings.privacy.keep', 'Keep') },
  { value: 'blur', label: t('projectSettings.privacy.blur', 'Blur') },
  { value: 'delete', label: t('projectSettings.privacy.delete', 'Delete') },
];

// Three buttons, one selected. Same teal as the toggles elsewhere on the page.
const PrivacySegmented: React.FC<{
  value: PrivacyChoice;
  onChange: (value: PrivacyChoice) => void;
  disabled?: boolean;
  ariaLabel: string;
}> = ({ value, onChange, disabled, ariaLabel }) => (
  <div role="radiogroup" aria-label={ariaLabel} className="flex w-full overflow-hidden rounded-md border divide-x">
    {PRIVACY_OPTIONS.map((option) => (
      <button
        key={option.value}
        type="button"
        role="radio"
        aria-checked={value === option.value}
        disabled={disabled}
        onClick={() => onChange(option.value)}
        className={`flex-1 px-3 py-1 text-sm transition-colors ${
          value === option.value ? 'bg-[#0f6064] text-white' : 'bg-white hover:bg-muted'
        } ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
      >
        {option.label}
      </button>
    ))}
  </div>
);

// Data collected after save to populate the modal
interface ModalData {
  observations: { before: DetectionCountResponse; after: DetectionCountResponse };
  events: { before: IndependenceSummaryResponse; after: IndependenceSummaryResponse };
}

// Stable fallback for the site-groups query. A `= []` default in the
// destructure would be a new array every render while the query loads,
// and the sync effect below would setState on each one, an infinite
// re-render loop ("maximum update depth exceeded").
const NO_GROUPS: SiteGroup[] = [];

export const ProjectSettingsPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject: currentProject, refreshProjects } = useProject();
  const queryClient = useQueryClient();

  // Form state
  const [threshold, setThreshold] = useState<number>(currentProject?.detection_threshold ?? 0.2);
  const [includedSpecies, setIncludedSpecies] = useState<Option[]>([]);
  const [peoplePrivacy, setPeoplePrivacy] = useState<PrivacyChoice>(
    privacyChoice(currentProject?.blur_people, currentProject?.delete_people),
  );
  const [vehiclesPrivacy, setVehiclesPrivacy] = useState<PrivacyChoice>(
    privacyChoice(currentProject?.blur_vehicles, currentProject?.delete_vehicles),
  );
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [independenceInterval, setIndependenceInterval] = useState<number>(currentProject?.independence_interval_minutes ?? 30);
  const [requireTwoFactor, setRequireTwoFactor] = useState<boolean>(currentProject?.require_two_factor ?? false);
  const [labelLanguage, setLabelLanguage] = useState<string>(currentProject?.label_language ?? ORIGINAL_NAMES);
  // Set while the server waits for a confirm, see LabelChangeDialog
  const [pendingImpact, setPendingImpact] = useState<LabelChangeImpact | null>(null);
  // A SpeciesNet project's new label CSV, picked and not saved yet, and why
  // the last save refused it (see SpeciesLabelsRow)
  const [taxonomyFile, setTaxonomyFile] = useState<File | null>(null);
  const [taxonomyError, setTaxonomyError] = useState<string | null>(null);
  const [classificationDefault, setClassificationDefault] = useState<number>(
    currentProject?.classification_thresholds?.default ?? 0.0,
  );
  const [classificationOverrides, setClassificationOverrides] = useState<Record<string, number>>(
    currentProject?.classification_thresholds?.overrides ?? {},
  );
  const [showClassificationOverridesModal, setShowClassificationOverridesModal] = useState(false);
  const overrideCount = Object.keys(classificationOverrides).length;
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'success' | 'error'>('idle');
  const [error, setError] = useState<string | null>(null);

  // Merged sites (site groups) state
  const [showSiteGroups, setShowSiteGroups] = useState(false);
  const [pendingGroups, setPendingGroups] = useState<SiteGroup[]>([]);

  // Toast + modal state
  const [showToast, setShowToast] = useState(false);
  const [showChangesModal, setShowChangesModal] = useState(false);
  const [modalData, setModalData] = useState<ModalData | null>(null);
  const [showThresholdBreakdown, setShowThresholdBreakdown] = useState(false);
  const [showDetectionCheck, setShowDetectionCheck] = useState(false);
  const [showDefaultCheck, setShowDefaultCheck] = useState(false);
  const [showIndependenceBreakdown, setShowIndependenceBreakdown] = useState(false);
  const [showEventBreakdown, setShowEventBreakdown] = useState(false);

  // Load values when project changes
  useEffect(() => {
    if (currentProject) {
      setThreshold(currentProject.detection_threshold ?? 0.2);
      setPeoplePrivacy(privacyChoice(currentProject.blur_people, currentProject.delete_people));
      setVehiclesPrivacy(privacyChoice(currentProject.blur_vehicles, currentProject.delete_vehicles));
      setIndependenceInterval(currentProject.independence_interval_minutes ?? 30);
      setRequireTwoFactor(currentProject.require_two_factor);
      setLabelLanguage(currentProject.label_language);
      setClassificationDefault(currentProject.classification_thresholds?.default ?? 0.0);
      setClassificationOverrides(currentProject.classification_thresholds?.overrides ?? {});
    }
  }, [currentProject]);

  // Detection threshold mutation (must be before any conditional returns)
  const updateThresholdMutation = useMutation({
    mutationFn: async (newThreshold: number) => {
      if (!currentProject) throw new Error('No project selected');
      return await adminApi.updateDetectionThreshold(currentProject.id, newThreshold);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['user-projects'] });
    },
  });

  // Classification thresholds mutation
  const updateClassificationThresholdsMutation = useMutation({
    mutationFn: async (data: { default: number; overrides: Record<string, number> }) => {
      if (!currentProject) throw new Error('No project selected');
      return await adminApi.updateClassificationThresholds(currentProject.id, data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['user-projects'] });
      refreshProjects();
    },
  });

  // Species filtering mutation (must be before any conditional returns)
  const updateSpeciesMutation = useMutation({
    mutationFn: (data: { id: number; update: ProjectUpdate }) =>
      projectsApi.update(data.id, data.update),
    onSuccess: (_project, data) => {
      queryClient.invalidateQueries({ queryKey: ['user-projects'] });
      // A narrower species list may have removed labels from rules
      queryClient.invalidateQueries({ queryKey: ['detection-alert-rules', data.id] });
      queryClient.invalidateQueries({ queryKey: ['species-report-rules', data.id] });
      // The species filter options carry names in the project's language
      queryClient.invalidateQueries({ queryKey: ['species', data.id] });
      refreshProjects();
    },
  });

  // Site groups query
  const { data: siteGroups = NO_GROUPS } = useQuery({
    queryKey: ['site-groups', currentProject?.id],
    queryFn: () => siteGroupsApi.list(currentProject!.id),
    enabled: !!currentProject,
  });

  // Sites query (for the merged-sites modal)
  const { data: sites = [] } = useQuery({
    queryKey: ['sites', currentProject?.id],
    queryFn: () => sitesApi.list(currentProject!.id),
    enabled: !!currentProject,
  });

  // Available species query (model-dependent)
  const { data: availableSpeciesData } = useQuery({
    queryKey: ['available-species', currentProject?.id],
    queryFn: () => speciesApi.getAvailable(currentProject!.id),
    enabled: !!currentProject,
  });
  const isSpeciesNet = availableSpeciesData?.kind === 'speciesnet';
  const { data: models } = useQuery({
    queryKey: ['classification-models'],
    queryFn: classificationModelsApi.list,
    staleTime: Infinity,
  });
  const projectModel = models?.find((m) => m.id === availableSpeciesData?.model);

  // Seed the species multiselect once per project. On a fixed-class model an empty or
  // null stored value means "all species", which we show as every option
  // selected rather than an empty box. A ref guards this so a background
  // refetch of the species list never wipes the admin's in-progress edits.
  // SpeciesNet ignores the list, so there we just mirror what is stored.
  const seededProjectRef = useRef<number | null>(null);
  useEffect(() => {
    if (!currentProject) return;
    const stored = currentProject.included_species || [];
    const allSpecies = availableSpeciesData?.species ?? [];
    if (!isSpeciesNet && allSpecies.length === 0) return; // wait for the model's species list
    if (seededProjectRef.current === currentProject.id) return; // already seeded this project
    seededProjectRef.current = currentProject.id;

    const seed = !isSpeciesNet && stored.length === 0 ? allSpecies : stored;
    setIncludedSpecies(
      seed.map(species => ({
        label: normalizeLabel(species),
        value: species,
      }))
    );
  }, [currentProject, availableSpeciesData, isSpeciesNet]);

  // Sync fetched groups into pending state
  useEffect(() => {
    setPendingGroups(siteGroups);
  }, [siteGroups]);


  // AppLayout shows a page only once its project is selected.
  if (!currentProject) return null;

  // Check for unsaved changes
  const hasThresholdChanges = threshold !== currentProject.detection_threshold;

  // "All species" is stored as an empty list (the classifier treats empty as
  // "no filter"). On a fixed-class model, every option selected is the same thing, so
  // both collapse to one canonical value and selecting all reads as no change.
  // SpeciesNet ignores the list, so keep a plain comparison there.
  const allSpeciesValues = availableSpeciesData?.species ?? [];
  const selectedIsAll =
    !isSpeciesNet && allSpeciesValues.length > 0 && includedSpecies.length === allSpeciesValues.length;
  const currentStored = currentProject.included_species || [];
  const currentSpeciesValues =
    !isSpeciesNet && currentStored.length === 0
      ? '__all__' // eslint-disable-line i18next/no-literal-string
      : [...currentStored].sort().join(',');
  const selectedSpeciesValues = selectedIsAll
    ? '__all__' // eslint-disable-line i18next/no-literal-string
    : includedSpecies.map(s => s.value as string).sort().join(',');
  const hasSpeciesChanges = currentSpeciesValues !== selectedSpeciesValues;
  const hasPrivacyChanges =
    peoplePrivacy !== privacyChoice(currentProject.blur_people, currentProject.delete_people) ||
    vehiclesPrivacy !== privacyChoice(currentProject.blur_vehicles, currentProject.delete_vehicles);
  // Categories that move to Delete with this save. Irreversible for every
  // photo from then on, so the Save button asks first.
  const newlyDeletingPeople = peoplePrivacy === 'delete' && !currentProject.delete_people;
  const newlyDeletingVehicles = vehiclesPrivacy === 'delete' && !currentProject.delete_vehicles;
  const deleteConfirmTitle = newlyDeletingPeople && newlyDeletingVehicles
    ? t('projectSettings.deletePhotos.titleBoth', 'Delete photos of people and vehicles from now on')
    : newlyDeletingPeople
      ? t('projectSettings.deletePhotos.titlePeople', 'Delete photos of people from now on')
      : t('projectSettings.deletePhotos.titleVehicles', 'Delete photos of vehicles from now on');
  const hasIntervalChanges = independenceInterval !== (currentProject.independence_interval_minutes ?? 30);
  const hasTwoFactorChanges = requireTwoFactor !== currentProject.require_two_factor;
  const hasLanguageChanges = labelLanguage !== currentProject.label_language;

  const hasClassificationThresholdChanges = (() => {
    const stored = currentProject.classification_thresholds ?? { default: 0.0, overrides: {} };
    if (classificationDefault !== (stored.default ?? 0.0)) return true;
    const storedOverrides = stored.overrides ?? {};
    const storedKeys = Object.keys(storedOverrides);
    const currentKeys = Object.keys(classificationOverrides);
    if (storedKeys.length !== currentKeys.length) return true;
    for (const [species, value] of Object.entries(classificationOverrides)) {
      if (storedOverrides[species] !== value) return true;
    }
    return false;
  })();

  // Compare pending groups against saved groups
  const hasGroupChanges = (() => {
    if (pendingGroups.length !== siteGroups.length) return true;
    const savedMap = new Map(siteGroups.map(g => [g.id, g]));
    return pendingGroups.some(pg => {
      if (pg.id < 0) return true; // new group (temp ID)
      const saved = savedMap.get(pg.id);
      if (!saved) return true; // deleted and re-added? shouldn't happen
      if (pg.name !== saved.name) return true;
      const oldIds = [...saved.site_ids].sort().join(',');
      const newIds = [...pg.site_ids].sort().join(',');
      return oldIds !== newIds;
    }) || siteGroups.some(sg => !pendingGroups.find(pg => pg.id === sg.id)); // deleted group
  })();

  const hasUnsavedChanges =
    hasThresholdChanges ||
    hasSpeciesChanges ||
    taxonomyFile !== null ||
    hasPrivacyChanges ||
    hasIntervalChanges ||
    hasTwoFactorChanges ||
    hasLanguageChanges ||
    hasGroupChanges ||
    hasClassificationThresholdChanges;

  // Unified save handler. confirmLabelChanges is set on the second try, after
  // LabelChangeDialog asked about a label list or species list that drops a
  // label in use.
  const handleSave = async (confirmLabelChanges = false) => {
    setSaveStatus('saving');
    setError(null);
    setTaxonomyError(null);
    setPendingImpact(null);

    // Snapshot old values before saving
    const oldThreshold = currentProject.detection_threshold;
    const oldInterval = currentProject.independence_interval_minutes ?? 30;

    try {
      // 1. Fetch "before" stats (old settings still in DB)
      const [beforeObservations, beforeEventsRaw] = await Promise.all([
        statisticsApi.getDetectionCount(currentProject.id, oldThreshold),
        oldInterval > 0
          ? statisticsApi.getIndependenceSummary(currentProject.id, oldInterval)
          : null,
      ]);

      // 2. Save all changes. The label list and the project update go first
      // and on their own: the server refuses a list that takes a label out of
      // notifications until it is confirmed, and then nothing else is saved yet.
      if (taxonomyFile) {
        try {
          await projectsApi.uploadTaxonomy(currentProject.id, taxonomyFile, confirmLabelChanges);
        } catch (err) {
          if (labelChangeImpact(err)) throw err;
          // A refused file, shown at its own row with one problem per line
          setTaxonomyError(apiErrorMessage(err));
          setSaveStatus('idle');
          return;
        }
        setTaxonomyFile(null);
        // New labels everywhere labels show: the list itself, the label
        // pickers, the rules, and every image and number with an old label.
        for (const key of ['project-taxonomy', 'available-species', 'species', 'detection-alert-rules', 'species-report-rules']) {
          queryClient.invalidateQueries({ queryKey: [key, currentProject.id] });
        }
        for (const key of ['images', 'image', 'statistics', 'user-projects']) {
          queryClient.invalidateQueries({ queryKey: [key] });
        }
      }

      if (hasSpeciesChanges || hasPrivacyChanges || hasIntervalChanges || hasTwoFactorChanges || hasLanguageChanges) {
        const update: ProjectUpdate = { confirm_label_changes: confirmLabelChanges };
        if (hasSpeciesChanges) {
          // Every species selected is stored as an empty list ("all"), so the
          // project keeps tracking the model instead of freezing a snapshot.
          update.included_species = selectedIsAll
            ? []
            : includedSpecies.map(s => s.value as string);
        }
        if (hasPrivacyChanges) {
          // keep = neither, blur = blur only, delete = both (the API enforces
          // delete implies blur as well)
          update.blur_people = peoplePrivacy !== 'keep';
          update.delete_people = peoplePrivacy === 'delete';
          update.blur_vehicles = vehiclesPrivacy !== 'keep';
          update.delete_vehicles = vehiclesPrivacy === 'delete';
        }
        if (hasIntervalChanges) {
          update.independence_interval_minutes = independenceInterval;
        }
        if (hasTwoFactorChanges) {
          update.require_two_factor = requireTwoFactor;
        }
        if (hasLanguageChanges) {
          update.label_language = labelLanguage;
        }
        await updateSpeciesMutation.mutateAsync({ id: currentProject.id, update });
      }

      const promises: Promise<any>[] = [];

      if (hasThresholdChanges) {
        promises.push(updateThresholdMutation.mutateAsync(threshold));
      }

      if (hasClassificationThresholdChanges) {
        promises.push(
          updateClassificationThresholdsMutation.mutateAsync({
            default: classificationDefault,
            overrides: classificationOverrides,
          }),
        );
      }

      await Promise.all(promises);

      // Save site group changes
      if (hasGroupChanges) {
        const savedMap = new Map(siteGroups.map(g => [g.id, g]));

        // Delete removed groups
        for (const saved of siteGroups) {
          if (!pendingGroups.find(pg => pg.id === saved.id)) {
            await siteGroupsApi.delete(currentProject.id, saved.id);
          }
        }

        // Create new groups (negative temp IDs) and update existing
        for (const pg of pendingGroups) {
          if (pg.id < 0) {
            // New group
            const created = await siteGroupsApi.create(currentProject.id, pg.name, pg.site_ids.length > 0 ? pg.site_ids : undefined);
            if (pg.site_ids.length > 0) {
              await siteGroupsApi.setSites(currentProject.id, created.id, pg.site_ids);
            }
          } else {
            const saved = savedMap.get(pg.id);
            if (!saved) continue;
            if (pg.name !== saved.name) {
              await siteGroupsApi.rename(currentProject.id, pg.id, pg.name);
            }
            const oldIds = [...saved.site_ids].sort().join(',');
            const newIds = [...pg.site_ids].sort().join(',');
            if (oldIds !== newIds) {
              await siteGroupsApi.setSites(currentProject.id, pg.id, pg.site_ids);
            }
          }
        }

        queryClient.invalidateQueries({ queryKey: ['site-groups', currentProject.id] });
      }
      setSaveStatus('success');

      // 3. Fetch "after" stats (new settings now in DB)
      const [afterObservations, afterEventsRaw] = await Promise.all([
        statisticsApi.getDetectionCount(currentProject.id, threshold),
        independenceInterval > 0
          ? statisticsApi.getIndependenceSummary(currentProject.id, independenceInterval)
          : null,
      ]);

      // 4. Build fallback for interval=0 (no grouping = every detection is independent)
      const eventsFallback = (obs: DetectionCountResponse): IndependenceSummaryResponse => ({
        raw_total: obs.total,
        independent_total: obs.total,
        independent_event_total: obs.total,
        species: obs.species.map(s => ({ species: s.species, raw_count: s.count, independent_count: s.count, independent_event_count: s.count })),
      });

      setModalData({
        observations: { before: beforeObservations, after: afterObservations },
        events: {
          before: beforeEventsRaw ?? eventsFallback(beforeObservations),
          after: afterEventsRaw ?? eventsFallback(afterObservations),
        },
      });

      setShowToast(true);
      setTimeout(() => {
        setSaveStatus('idle');
        setShowToast(false);
      }, 5000);
    } catch (err) {
      const impact = labelChangeImpact(err);
      if (impact) {
        // Not an error: the server waits for a confirm
        setPendingImpact(impact);
        setSaveStatus('idle');
        return;
      }
      setError(apiErrorMessage(err));
      setSaveStatus('error');
      setTimeout(() => setSaveStatus('idle'), 3000);
    }
  };

  // Reset form to currently saved values
  const handleResetUnsaved = () => {
    setThreshold(currentProject.detection_threshold ?? 0.2);
    setPeoplePrivacy(privacyChoice(currentProject.blur_people, currentProject.delete_people));
    setVehiclesPrivacy(privacyChoice(currentProject.blur_vehicles, currentProject.delete_vehicles));
    setIndependenceInterval(currentProject.independence_interval_minutes ?? 30);
    setRequireTwoFactor(currentProject.require_two_factor);
    setLabelLanguage(currentProject.label_language);
    setClassificationDefault(currentProject.classification_thresholds?.default ?? 0.0);
    setClassificationOverrides(currentProject.classification_thresholds?.overrides ?? {});
    const included = currentProject.included_species || [];
    setIncludedSpecies(
      included.map(species => ({ label: normalizeLabel(species), value: species }))
    );
    setPendingGroups(siteGroups);
    setTaxonomyFile(null);
    setTaxonomyError(null);
  };

  // Restore defaults (fill form only, user must save)
  const handleRestoreDefaults = () => {
    setThreshold(0.5);
    setPeoplePrivacy('blur');
    setVehiclesPrivacy('blur');
    setIndependenceInterval(30);
    setClassificationDefault(0.0);
    setClassificationOverrides({});
  };

  // Sorted by the shown name, which is not the model's order in another language
  const speciesOptions: Option[] = (availableSpeciesData?.species ?? [])
    .map(species => ({ label: normalizeLabel(species), value: species }))
    .sort((a, b) => a.label.localeCompare(b.label));

  const isSaving = saveStatus === 'saving';

  // A button, not a link: it opens a modal, no navigation. Its text is in the
  // sentence around it.
  const overridesButton = (
    <button
      type="button"
      onClick={() => setShowClassificationOverridesModal(true)}
      disabled={isSaving}
      className={captionLinkClass}
    />
  );

  // Save asks first when a category newly moves to Delete.
  const requestSave = () => {
    if (newlyDeletingPeople || newlyDeletingVehicles) {
      setShowDeleteConfirm(true);
    } else {
      void handleSave();
    }
  };

  // The two lines under each number in the effect modal
  const breakdownLabel = (shown: boolean, count: number) => shown
    ? t('projectSettings.effect.hideBreakdown', {
        count,
        defaultValue_one: 'Hide breakdown ({{count}} species changed)',
        defaultValue_other: 'Hide breakdown ({{count}} species changed)',
      })
    : t('projectSettings.effect.showBreakdown', {
        count,
        defaultValue_one: 'Show breakdown ({{count}} species changed)',
        defaultValue_other: 'Show breakdown ({{count}} species changed)',
      });
  const unchangedLabel = (count: number) => t('projectSettings.effect.unchanged', {
    count,
    defaultValue_one: '{{count}} other species unchanged',
    defaultValue_other: '{{count}} other species unchanged',
  });

  return (
    <div>
      <h1 className="text-2xl font-bold mb-0">{t('projectSettings.title', 'Settings')}</h1>
      <p className="text-sm text-gray-600 mt-1 mb-6">{t('projectSettings.description', 'Configure project-wide settings and preferences')}</p>

      {error && (
        <Callout variant="error" className="mb-4">{error}</Callout>
      )}

      <Card>
        <CardContent className="pt-6">
          {/* The model, picked at creation and locked */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">{t('projectSettings.model.title', 'Species model')}</label>
              <p className="text-sm text-muted-foreground mt-1">
                {t('projectSettings.model.help', 'The AI model that names the animals in this project. It was picked when the project was created and cannot be changed. For another model, create a new project.')}
              </p>
            </div>
            <div className="flex-1 flex items-center gap-2">
              {/* Read-only, so it looks like the other fields but muted */}
              <div className="flex h-10 flex-1 items-center rounded-md border border-input bg-muted/50 px-3 text-sm">
                {projectModel ? `${projectModel.emoji} ${projectModel.name}` : availableSpeciesData?.model ?? '...'}
              </div>
              {projectModel && (
                <a
                  href={projectModel.info_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonVariants({ variant: 'outline', className: 'gap-1.5' })}
                >
                  {t('projectSettings.model.details', 'Model details')}
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          </div>

          <div className="border-t my-6" />

          {/* Detection Confidence Threshold */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">
                {t('projectSettings.detection.title', 'Detection confidence threshold')}
              </label>
              <p className="text-sm text-muted-foreground mt-1">
                {t('projectSettings.detection.help', 'Hide detections below this confidence score. Only affects unverified images.')}
              </p>
            </div>
            <div className="flex-1 flex items-center gap-3">
              <input
                type="range"
                min="0"
                max="1"
                step="0.01"
                value={threshold}
                onChange={(e) => setThreshold(parseFloat(e.target.value))}
                className="flex-1 h-2 rounded-lg appearance-none cursor-pointer"
                style={{
                  background: `linear-gradient(to right, #0f6064 0%, #0f6064 ${threshold * 100}%, #e1eceb ${threshold * 100}%, #e1eceb 100%)`,
                }}
                disabled={isSaving}
              />
              <span className="text-sm font-medium w-12 text-right">
                {formatDecimals(threshold * 100, 0)}%
              </span>
              <ThresholdCheckButton
                onClick={() => setShowDetectionCheck(true)}
                disabled={isSaving}
              />
              <ThresholdCheckDialog
                open={showDetectionCheck}
                onClose={() => setShowDetectionCheck(false)}
                projectId={currentProject.id}
                target={{ mode: 'detection' }}
                current={threshold}
                onApply={setThreshold}
              />
            </div>
          </div>

          <div className="border-t my-6" />

          {/* Classification Confidence Threshold */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">
                {t('projectSettings.classification.title', 'Classification confidence threshold')}
              </label>
              <p className="text-sm text-muted-foreground mt-1">
                {overrideCount > 0 ? (
                  <Trans
                    i18nKey="projectSettings.classification.helpWithOverrides"
                    defaults="Hide species predictions below this confidence. Use the <overrides>per-species overrides ({{number}} set)</overrides> to filter noisy species."
                    values={{ number: overrideCount }}
                    components={{ overrides: overridesButton }}
                  />
                ) : (
                  <Trans
                    i18nKey="projectSettings.classification.help"
                    defaults="Hide species predictions below this confidence. Use the <overrides>per-species overrides</overrides> to filter noisy species."
                    components={{ overrides: overridesButton }}
                  />
                )}
              </p>
            </div>
            <div className="flex-1 flex items-center gap-3">
              <input
                type="range"
                min="0"
                max="1"
                step="0.01"
                value={classificationDefault}
                onChange={(e) => setClassificationDefault(parseFloat(e.target.value))}
                className="flex-1 h-2 rounded-lg appearance-none cursor-pointer"
                style={{
                  background: `linear-gradient(to right, #0f6064 0%, #0f6064 ${classificationDefault * 100}%, #e1eceb ${classificationDefault * 100}%, #e1eceb 100%)`,
                }}
                disabled={isSaving}
              />
              <span className="text-sm font-medium w-12 text-right">
                {formatDecimals(classificationDefault * 100, 0)}%
              </span>
              <ThresholdCheckButton
                onClick={() => setShowDefaultCheck(true)}
                disabled={isSaving}
              />
              <ThresholdCheckDialog
                open={showDefaultCheck}
                onClose={() => setShowDefaultCheck(false)}
                projectId={currentProject.id}
                target={{ mode: 'default' }}
                current={classificationDefault}
                onApply={setClassificationDefault}
              />
            </div>
          </div>

          {/* A project has one of two rows here. SpeciesNet takes its labels
              from a CSV, a fixed-class model narrows its own class list. */}
          {isSpeciesNet && (
            <>
              <div className="border-t my-6" />
              <SpeciesLabelsRow
                projectId={currentProject.id}
                file={taxonomyFile}
                onFileChange={(file) => { setTaxonomyFile(file); setTaxonomyError(null); }}
                error={taxonomyError}
                disabled={isSaving}
              />
            </>
          )}
          {!isSpeciesNet && (
            <>
              <div className="border-t my-6" />

              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
                <div className="w-full sm:w-1/2 sm:shrink-0">
                  <label className="text-sm font-medium block">
                    {t('projectSettings.speciesFilter.title', 'Species filtering')}
                  </label>
                  <p className="text-sm text-muted-foreground mt-1">
                    {t('projectSettings.speciesFilter.help', 'All species are selected by default. Remove the ones that do not occur in your area to make classification more accurate. This applies to new images only, already classified images are not affected.')}
                  </p>
                </div>
                <div className="flex-1">
                  <MultiSelect
                    options={speciesOptions}
                    value={includedSpecies}
                    onChange={setIncludedSpecies}
                    placeholder={t('projectSettings.speciesFilter.placeholder', 'Select species...')}
                  />
                </div>
              </div>
            </>
          )}
          {/* Only for a model whose file has names in other languages */}
          {currentProject.label_languages.length > 0 && (
            <>
              <SettingRowDivider />
              <SettingRow
                title={t('projectSettings.speciesNames.title', 'Species names')}
                titleFor="label-language"
                description={t('projectSettings.speciesNames.help', 'The language of the species names for everyone in this project, on every screen, in alerts, reports and exports. Original shows the names the model was trained with. You can change this at any time.')}
              >
                <Select
                  id="label-language"
                  value={labelLanguage}
                  onChange={(e) => setLabelLanguage(e.target.value)}
                  disabled={isSaving}
                >
                  <option value={ORIGINAL_NAMES}>{t('projectSettings.speciesNames.original', 'Original')}</option>
                  {currentProject.label_languages.map((code) => (
                    <option key={code} value={code}>
                      {LANGUAGE_NAMES.of(code)}
                    </option>
                  ))}
                </Select>
              </SettingRow>
            </>
          )}

          <div className="border-t my-6" />

          {/* Privacy, one row, people and vehicles choose independently */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">
                {t('projectSettings.privacy.title', 'Privacy')}
              </label>
              <p className="text-sm text-muted-foreground mt-1">
                {t('projectSettings.privacy.help', 'Blur hides people and vehicles everywhere images appear. Delete removes the photo on arrival and keeps only the record. Cannot be undone. Older images stay, remove them in Curation.')}
              </p>
            </div>
            {/* Same label-above-control shape as the filter bars */}
            <div className="flex-1 grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3">
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-muted-foreground">{t('projectSettings.privacy.people', 'People')}</label>
                <PrivacySegmented
                  value={peoplePrivacy}
                  onChange={setPeoplePrivacy}
                  disabled={isSaving}
                  ariaLabel={t('projectSettings.privacy.people', 'People')}
                />
              </div>
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-muted-foreground">{t('projectSettings.privacy.vehicles', 'Vehicles')}</label>
                <PrivacySegmented
                  value={vehiclesPrivacy}
                  onChange={setVehiclesPrivacy}
                  disabled={isSaving}
                  ariaLabel={t('projectSettings.privacy.vehicles', 'Vehicles')}
                />
              </div>
            </div>
          </div>

          {/* Divider */}
          <div className="border-t my-6" />

          {/* Independence Interval */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">
                {t('projectSettings.interval.title', 'Independence interval')}
              </label>
              <p className="text-sm text-muted-foreground mt-1">
                {t('projectSettings.interval.help', 'Consecutive detections of the same species at the same camera within this window are merged into one independent event. The count for each event is based on MaxN, the peak number of individuals visible in a single image within that event. This prevents double-counting across frames. Affects all statistics retroactively.')}
              </p>
            </div>
            <div className="flex-1">
              <Select
                value={independenceInterval}
                onChange={(e) => setIndependenceInterval(parseInt(e.target.value, 10))}
                disabled={isSaving}
              >
                {INDEPENDENCE_INTERVAL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          {/* Merged sites (only when independence interval is enabled) */}
          {independenceInterval > 0 && (
            <>
              <div className="border-t my-6" />
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
                <div className="w-full sm:w-1/2 sm:shrink-0">
                  <label className="text-sm font-medium block">
                    {t('projectSettings.mergedSites.title', 'Merged sites')}
                  </label>
                  <p className="text-sm text-muted-foreground mt-1">
                    {t('projectSettings.mergedSites.help', 'Merged sites are treated as one place for the independence interval. Cameras at the same site already count as one place, so use this only to merge distinct sites, like both ends of a wildlife crossing.')}
                  </p>
                </div>
                <div className="flex-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setShowSiteGroups(true)}
                    disabled={isSaving}
                  >
                    {t('projectSettings.mergedSites.manage', 'Manage merged sites')}
                    {pendingGroups.length > 0 && (
                      <span className="ml-2 inline-flex items-center justify-center min-w-[1.5rem] px-1.5 h-5 text-xs font-medium rounded-full bg-primary/10 text-primary">
                        {pendingGroups.length}
                      </span>
                    )}
                  </Button>
                </div>
              </div>
            </>
          )}

          <SettingRowDivider />

          <SettingRow
            title={t('projectSettings.twoFactor.title', 'Require two-factor login')}
            titleFor="require-two-factor"
            description={t('projectSettings.twoFactor.help', 'Everyone who can open this project must log in with a code from an authenticator app, next to their password. That includes server admins. Who has not set it up yet does so at their next login.')}
          >
            <Switch
              id="require-two-factor"
              checked={requireTwoFactor}
              onChange={setRequireTwoFactor}
              disabled={isSaving}
            />
          </SettingRow>

          {/* Action buttons */}
          <div className="mt-6 pt-4 border-t flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={handleRestoreDefaults}
                disabled={isSaving}
              >
                <RotateCcw className="h-4 w-4 mr-2" />
                {t('projectSettings.form.restoreDefaults', 'Restore defaults')}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={handleResetUnsaved}
                disabled={isSaving || !hasUnsavedChanges}
              >
                <Undo2 className="h-4 w-4 mr-2" />
                {t('projectSettings.form.reset', 'Reset changes')}
              </Button>
            </div>
            <Button
              onClick={requestSave}
              disabled={isSaving || !hasUnsavedChanges}
              size="sm"
            >
              {isSaving ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('common.saving', 'Saving...')}
                </>
              ) : (
                <>
                  <Save className="h-4 w-4 mr-2" />
                  {t('common.saveChanges', 'Save changes')}
                </>
              )}
            </Button>
          </div>

        </CardContent>
      </Card>

      {/* Toast notification */}
      {showToast && (
        <div
          className="fixed bottom-6 right-6 z-50 bg-white border border-gray-200 shadow-lg rounded-lg px-4 py-3 flex items-center gap-3"
          style={{ animation: 'toast-slide-up 0.2s ease-out' }}
        >
          <Check className="h-4 w-4 text-[#0f6064] flex-shrink-0" />
          <span className="text-sm">
            {t('projectSettings.saved.text', 'Settings saved!')}
            {modalData && (
              <>
                {' '}
                <button
                  type="button"
                  onClick={() => { setShowChangesModal(true); setShowToast(false); setShowThresholdBreakdown(false); setShowIndependenceBreakdown(false); }}
                  className="text-[#0f6064] hover:underline font-medium"
                >
                  {t('projectSettings.saved.seeEffect', 'See effect')}
                </button>
              </>
            )}
          </span>
          <button
            type="button"
            onClick={() => setShowToast(false)}
            className="text-gray-400 hover:text-gray-600 ml-1"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Asked when a new label list or a narrower species list drops a label that notifications use */}
      <LabelChangeDialog
        impact={pendingImpact}
        onClose={() => setPendingImpact(null)}
        onConfirm={() => void handleSave(true)}
        isPending={isSaving}
      />

      {/* Asked once, when a category newly moves to Delete */}
      <ConfirmDialog
        open={showDeleteConfirm}
        onClose={() => setShowDeleteConfirm(false)}
        onConfirm={() => {
          setShowDeleteConfirm(false);
          void handleSave();
        }}
        title={deleteConfirmTitle}
        body={t('projectSettings.deletePhotos.text', 'Every new photo that shows one is replaced by a placeholder within a minute of arrival. The record and its counts stay. This cannot be undone.')}
        confirmLabel={t('projectSettings.deletePhotos.confirm', 'Delete from now on')}
        variant="destructive"
        focusCancel
      />

      {/* Merged sites modal */}
      <SiteGroupsModal
        groups={pendingGroups}
        sites={sites}
        open={showSiteGroups}
        onOpenChange={setShowSiteGroups}
        onGroupsChange={setPendingGroups}
      />

      {/* Per-species classification thresholds modal */}
      {/* The key mounts it again after a language change. It stays mounted
          on this page and would keep its list with the old names. */}
      <ClassificationThresholdsModal
        key={currentProject.label_language}
        open={showClassificationOverridesModal}
        onClose={() => setShowClassificationOverridesModal(false)}
        defaultThreshold={classificationDefault}
        overrides={classificationOverrides}
        onChange={setClassificationOverrides}
      />

      {/* Effect on statistics modal */}
      <Dialog open={showChangesModal} onOpenChange={setShowChangesModal}>
        <DialogContent onClose={() => setShowChangesModal(false)}>
          <DialogHeader>
            <DialogTitle>{t('projectSettings.effect.title', 'Effect on statistics')}</DialogTitle>
          </DialogHeader>

          {modalData && (
            <div className="space-y-3">

              {/* Detections card */}
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm font-medium">{t('projectSettings.effect.detections', 'Detections')}</p>
                  <p className="text-xs text-muted-foreground">{t('projectSettings.effect.detectionsHelp', 'All detections above confidence threshold')}</p>
                  <p className="text-sm text-muted-foreground mt-1">
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.observations.before.total)}</code>
                    {' '}&rarr;{' '}
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.observations.after.total)}</code>
                  </p>
                  {(() => {
                    const oldMap = new Map(modalData.observations.before.species.map(s => [s.species, s.count]));
                    const newMap = new Map(modalData.observations.after.species.map(s => [s.species, s.count]));
                    const allSpecies = [...new Set([...oldMap.keys(), ...newMap.keys()])];
                    const changed = allSpecies.filter(s => (oldMap.get(s) ?? 0) !== (newMap.get(s) ?? 0));
                    changed.sort((a, b) => (newMap.get(b) ?? 0) - (newMap.get(a) ?? 0));
                    const unchangedCount = allSpecies.length - changed.length;
                    if (changed.length === 0) return null;
                    return (
                      <div className="mt-2">
                        <button
                          type="button"
                          onClick={() => setShowThresholdBreakdown(!showThresholdBreakdown)}
                          className="flex items-center gap-1 text-xs text-muted-foreground hover:underline"
                        >
                          {showThresholdBreakdown ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                          {breakdownLabel(showThresholdBreakdown, changed.length)}
                        </button>
                        {showThresholdBreakdown && (
                          <div className="mt-2 space-y-1 max-h-48 overflow-y-auto">
                            {changed.map((species) => {
                              const oldCount = oldMap.get(species) ?? 0;
                              const newCount = newMap.get(species) ?? 0;
                              return (
                                <div key={species} className="flex justify-between items-center text-xs text-muted-foreground">
                                  <span>{normalizeLabel(species)}</span>
                                  <span className="tabular-nums">
                                    <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(oldCount)}</code> &rarr; <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(newCount)}</code>
                                  </span>
                                </div>
                              );
                            })}
                            {unchangedCount > 0 && (
                              <p className="text-xs text-muted-foreground italic pt-1">
                                {unchangedLabel(unchangedCount)}
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </CardContent>
              </Card>

              {/* Independent observations card */}
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm font-medium">{t('projectSettings.effect.observations', 'Independent observations')}</p>
                  <p className="text-xs text-muted-foreground">{t('projectSettings.effect.observationsHelp', 'Maximum individuals per event, summed across events')}</p>
                  <p className="text-sm text-muted-foreground mt-1">
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.events.before.independent_total)}</code>
                    {' '}&rarr;{' '}
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.events.after.independent_total)}</code>
                  </p>
                  {(() => {
                    const oldMap = new Map(modalData.events.before.species.map(s => [s.species, s.independent_count]));
                    const newMap = new Map(modalData.events.after.species.map(s => [s.species, s.independent_count]));
                    const allSpecies = [...new Set([...oldMap.keys(), ...newMap.keys()])];
                    const changed = allSpecies.filter(s => (oldMap.get(s) ?? 0) !== (newMap.get(s) ?? 0));
                    changed.sort((a, b) => (newMap.get(b) ?? 0) - (newMap.get(a) ?? 0));
                    const unchangedCount = allSpecies.length - changed.length;
                    if (changed.length === 0) return null;
                    return (
                      <div className="mt-2">
                        <button
                          type="button"
                          onClick={() => setShowIndependenceBreakdown(!showIndependenceBreakdown)}
                          className="flex items-center gap-1 text-xs text-muted-foreground hover:underline"
                        >
                          {showIndependenceBreakdown ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                          {breakdownLabel(showIndependenceBreakdown, changed.length)}
                        </button>
                        {showIndependenceBreakdown && (
                          <div className="mt-2 space-y-1 max-h-48 overflow-y-auto">
                            {changed.map((species) => {
                              const oldCount = oldMap.get(species) ?? 0;
                              const newCount = newMap.get(species) ?? 0;
                              return (
                                <div key={species} className="flex justify-between items-center text-xs text-muted-foreground">
                                  <span>{normalizeLabel(species)}</span>
                                  <span className="tabular-nums">
                                    <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(oldCount)}</code> &rarr; <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(newCount)}</code>
                                  </span>
                                </div>
                              );
                            })}
                            {unchangedCount > 0 && (
                              <p className="text-xs text-muted-foreground italic pt-1">
                                {unchangedLabel(unchangedCount)}
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </CardContent>
              </Card>

              {/* Independent events card */}
              <Card>
                <CardContent className="pt-4 pb-4">
                  <p className="text-sm font-medium">{t('projectSettings.effect.events', 'Independent events')}</p>
                  <p className="text-xs text-muted-foreground">{t('projectSettings.effect.eventsHelp', 'Distinct events after independence grouping')}</p>
                  <p className="text-sm text-muted-foreground mt-1">
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.events.before.independent_event_total)}</code>
                    {' '}&rarr;{' '}
                    <code className="bg-muted px-1.5 py-0.5 rounded text-xs">{formatNumber(modalData.events.after.independent_event_total)}</code>
                  </p>
                  {(() => {
                    const oldMap = new Map(modalData.events.before.species.map(s => [s.species, s.independent_event_count]));
                    const newMap = new Map(modalData.events.after.species.map(s => [s.species, s.independent_event_count]));
                    const allSpecies = [...new Set([...oldMap.keys(), ...newMap.keys()])];
                    const changed = allSpecies.filter(s => (oldMap.get(s) ?? 0) !== (newMap.get(s) ?? 0));
                    changed.sort((a, b) => (newMap.get(b) ?? 0) - (newMap.get(a) ?? 0));
                    const unchangedCount = allSpecies.length - changed.length;
                    if (changed.length === 0) return null;
                    return (
                      <div className="mt-2">
                        <button
                          type="button"
                          onClick={() => setShowEventBreakdown(!showEventBreakdown)}
                          className="flex items-center gap-1 text-xs text-muted-foreground hover:underline"
                        >
                          {showEventBreakdown ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                          {breakdownLabel(showEventBreakdown, changed.length)}
                        </button>
                        {showEventBreakdown && (
                          <div className="mt-2 space-y-1 max-h-48 overflow-y-auto">
                            {changed.map((species) => {
                              const oldCount = oldMap.get(species) ?? 0;
                              const newCount = newMap.get(species) ?? 0;
                              return (
                                <div key={species} className="flex justify-between items-center text-xs text-muted-foreground">
                                  <span>{normalizeLabel(species)}</span>
                                  <span className="tabular-nums">
                                    <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(oldCount)}</code> &rarr; <code className="bg-muted px-1 py-0.5 rounded">{formatNumber(newCount)}</code>
                                  </span>
                                </div>
                              );
                            })}
                            {unchangedCount > 0 && (
                              <p className="text-xs text-muted-foreground italic pt-1">
                                {unchangedLabel(unchangedCount)}
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </CardContent>
              </Card>

            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
};

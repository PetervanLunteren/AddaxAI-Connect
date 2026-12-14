/**
 * Create Project Modal
 *
 * Form to create a new project with name, description, the classification
 * model and an optional image. The model is required. A SpeciesNet model
 * also needs the taxonomy mapping CSV, which travels in the create request
 * so a project never exists without its label list. The model is locked
 * after creation.
 *
 * Every model in the catalog is listed, grouped by region. A model the
 * server cannot load right now (not enough memory, worker down) can still be
 * picked, but a warning says why and the Create button stays off.
 */
import React, { useState, useCallback, useMemo } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import { ExternalLink, Loader2, Upload, X } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/Dialog';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Callout';
import { Select } from '../ui/Select';
import { TaxonomyDropzone } from './TaxonomyDropzone';
import { captionLinkClass } from './SpeciesLabelsRow';
import { apiErrorMessage } from '../../api/client';
import { projectsApi } from '../../api/projects';
import { classificationModelsApi, ClassificationModelInfo } from '../../api/classificationModels';

interface CreateProjectModalProps {
  open: boolean;
  onClose: () => void;
}

const REGION_LABELS: Record<string, string> = {
  global: t('projects.region.global', 'Global'),
  europe: t('projects.region.europe', 'Europe'),
  africa: t('projects.region.africa', 'Africa'),
  americas: t('projects.region.americas', 'Americas'),
  asia: t('projects.region.asia', 'Asia'),
  oceania: t('projects.region.oceania', 'Oceania'),
};
const REGION_ORDER = Object.keys(REGION_LABELS);

// The owner first, so a client's model is credited to the client.
const madeBy = (m: ClassificationModelInfo) =>
  m.owner === m.developer
    ? t('projects.model.by', 'By {{owner}}.', { owner: m.owner })
    : t('projects.model.byAndDeveloper', 'By {{owner}}, developed by {{developer}}.', { owner: m.owner, developer: m.developer });
const MODEL_ZOO_URL = 'https://docs.addaxai.com/docs/reference/model-zoo';

export const CreateProjectModal: React.FC<CreateProjectModalProps> = ({ open, onClose }) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [modelId, setModelId] = useState('');
  const [taxonomyFile, setTaxonomyFile] = useState<File | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Fetched while the dialog is open, so the memory check is fresh.
  const { data: models } = useQuery({
    queryKey: ['classification-models'],
    queryFn: classificationModelsApi.list,
    enabled: open,
    staleTime: 0,
  });
  const modelsByRegion = useMemo(() => {
    const groups: Record<string, ClassificationModelInfo[]> = {};
    for (const model of models ?? []) {
      (groups[model.region] ??= []).push(model);
    }
    return REGION_ORDER.filter((r) => groups[r]).map((r) => ({ region: r, models: groups[r] }));
  }, [models]);
  const selectedModel = models?.find((m) => m.id === modelId);
  const requireTaxonomy = selectedModel?.kind === 'speciesnet';
  // Named in the memory warning, so the admin knows which projects hold memory.
  const loadedNames = (models ?? []).filter((m) => m.loaded).map((m) => m.name);

  const createMutation = useMutation({
    mutationFn: async () => {
      // First create the project
      const project = await projectsApi.create({
        name,
        description: description || undefined,
        included_species: null, // All species allowed
        classification_model: modelId,
        taxonomy_csv: requireTaxonomy && taxonomyFile ? await taxonomyFile.text() : undefined,
      });

      // Then upload image if provided
      if (imageFile) {
        await projectsApi.uploadImage(project.id, imageFile);
      }

      return project;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['user-projects'] });
      handleClose();
    },
    onError: (error: any) => {
      setError(apiErrorMessage(error));
    },
  });

  const onDrop = useCallback((acceptedFiles: File[]) => {
    const file = acceptedFiles[0];
    if (file) {
      // Validate file size (max 5MB)
      if (file.size > 5 * 1024 * 1024) {
        setError(t('projects.form.imageTooBig', 'Image must be less than 5MB'));
        return;
      }

      // Validate file type
      if (!['image/jpeg', 'image/png'].includes(file.type)) {
        setError(t('projects.form.imageType', 'Image must be JPEG or PNG'));
        return;
      }

      setImageFile(file);
      setError(null);

      // Create preview
      const reader = new FileReader();
      reader.onload = (e) => {
        setImagePreview(e.target?.result as string);
      };
      reader.readAsDataURL(file);
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'image/jpeg': ['.jpg', '.jpeg'],
      'image/png': ['.png'],
    },
    maxFiles: 1,
    multiple: false,
  });

  const handleClose = () => {
    setName('');
    setDescription('');
    setModelId('');
    setTaxonomyFile(null);
    setImageFile(null);
    setImagePreview(null);
    setError(null);
    onClose();
  };

  const handleRemoveImage = () => {
    setImageFile(null);
    setImagePreview(null);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError(t('projects.form.nameRequired', 'Project name is required'));
      return;
    }
    if (!modelId) {
      setError(t('projects.model.required', 'A species model is required'));
      return;
    }
    if (requireTaxonomy && !taxonomyFile) {
      setError(t('projects.labels.required', 'Species labels are required'));
      return;
    }
    setError(null); // a new attempt, so the last attempt's error no longer applies
    createMutation.mutate();
  };

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent onClose={handleClose} className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{t('projects.create.title', 'Create project')}</DialogTitle>
          <DialogDescription>
            {t('projects.create.description', 'The cameras of one area, with the species model that names their animals.')}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit}>
          <div className="space-y-4 py-4">
            {/* Project Name */}
            <div>
              <label htmlFor="name" className="text-sm font-medium block mb-1">
                {t('projects.form.name', 'Project name')}
              </label>
              <input
                id="name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t('projects.form.namePlaceholder', 'e.g., Wildlife monitoring')}
                className="w-full px-3 py-2 border rounded-md"
                maxLength={255}
                required
              />
            </div>

            {/* Description */}
            <div>
              <label htmlFor="description" className="text-sm font-medium block mb-1">
                <Trans
                  i18nKey="projects.form.description"
                  defaults="Description <optional>(optional)</optional>"
                  components={{ optional: <span className="font-normal text-muted-foreground" /> }}
                />
              </label>
              <textarea
                id="description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t('projects.form.descriptionPlaceholder', 'Brief description of the project')}
                rows={3}
                className="w-full px-3 py-2 border rounded-md resize-none"
              />
            </div>

            {/* Species model, locked after creation */}
            <div>
              <label htmlFor="model" className="text-sm font-medium block mb-1">
                {t('projects.model.title', 'Species model')}
              </label>
              <Select
                id="model"
                value={modelId}
                onValueChange={(id) => {
                  setModelId(id);
                  setTaxonomyFile(null);
                }}
                required
              >
                <option value="">{models ? t('projects.model.pick', 'Pick a model') : t('projects.model.loading', 'Loading models...')}</option>
                {modelsByRegion.map(({ region, models: group }) => (
                  <optgroup key={region} label={REGION_LABELS[region]}>
                    {group.map((model) => (
                      <option key={model.id} value={model.id}>
                        {model.emoji} {model.name}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </Select>
              <p className="text-xs text-muted-foreground mt-1">
                {selectedModel
                  ? `${selectedModel.description}. ${madeBy(selectedModel)}`
                  : t('projects.model.pickHelp', 'Pick the model made for your region.')}{' '}
                {t('projects.model.fixed', 'It cannot be changed later.')}{' '}
                <a
                  href={selectedModel?.info_url ?? MODEL_ZOO_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  {selectedModel ? t('projects.model.details', 'Model details') : t('projects.model.zoo', 'Model zoo')}
                  <ExternalLink className="h-3 w-3" />
                </a>
              </p>
              {selectedModel && !selectedModel.fits && (
                <Callout variant="warning" className="mt-2">
                  {selectedModel.reason}
                  {loadedNames.length > 0 && (
                    <> {t('projects.model.loadedNow', 'Loaded now are {{models}}.', { models: loadedNames.join(', ') })}</>
                  )}
                </Callout>
              )}
            </div>

            {/* Species labels, SpeciesNet only */}
            {requireTaxonomy && (
              <div>
                <label className="text-sm font-medium block mb-1">
                  {t('projects.labels.title', 'Species labels')}
                </label>
                <TaxonomyDropzone file={taxonomyFile} onFileChange={setTaxonomyFile} />
                <p className="text-xs text-muted-foreground mt-1">
                  <Trans
                    i18nKey="projects.labels.createHelp"
                    defaults="A CSV with latin and common columns. See the <guide>SpeciesNet setup guide</guide> for how to make one."
                    components={{
                      guide: (
                        <a
                          href="https://connect.addaxai.com/speciesnet-setup/"
                          target="_blank"
                          rel="noopener noreferrer"
                          className={captionLinkClass}
                        />
                      ),
                    }}
                  />
                </p>
              </div>
            )}

            {/* Image Upload */}
            <div>
              <label className="text-sm font-medium block mb-1">
                <Trans
                  i18nKey="projects.form.image"
                  defaults="Project image <optional>(optional)</optional>"
                  components={{ optional: <span className="font-normal text-muted-foreground" /> }}
                />
              </label>

              {imagePreview ? (
                <div className="relative">
                  <img
                    src={imagePreview}
                    alt={t('projects.form.preview', 'Preview')}
                    className="w-full h-48 object-cover rounded-md border"
                  />
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    className="absolute top-2 right-2"
                    onClick={handleRemoveImage}
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              ) : (
                <div
                  {...getRootProps()}
                  className={`border-2 border-dashed rounded-md p-6 text-center cursor-pointer transition-colors ${
                    isDragActive ? 'border-primary bg-primary/5' : 'border-gray-300 hover:border-primary/50'
                  }`}
                >
                  <input {...getInputProps()} />
                  <Upload className="h-8 w-8 mx-auto mb-2 text-muted-foreground" />
                  <p className="text-sm text-muted-foreground">
                    {isDragActive ? t('projects.form.dropImage', 'Drop image here') : t('projects.form.pickImage', 'Drag and drop an image, or click to select')}
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">
                    {t('projects.form.imageRules', 'JPEG or PNG, max 5MB')}
                  </p>
                </div>
              )}
            </div>

            {/* Error Message */}
            {error && <Callout variant="error" className="whitespace-pre-line">{error}</Callout>}
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={handleClose}>
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              type="submit"
              disabled={
                createMutation.isPending || !name.trim() || !selectedModel?.fits || (requireTaxonomy && !taxonomyFile)
              }
            >
              {createMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('projects.create.busy', 'Creating...')}
                </>
              ) : (
                t('projects.create.title', 'Create project')
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

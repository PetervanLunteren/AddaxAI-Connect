/**
 * Exports page for downloading project data in standardized formats.
 *
 * One Card with a row per export. Each row has a bold title and muted
 * description on the left and a single Download button on the right
 * that opens a dropdown of format options. The dropdown pattern is
 * used even for single-option exports so the page reads as one tidy
 * column of consistent controls.
 */
import React, { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Trans, useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { Download, Loader2, AlertCircle, ChevronDown, ExternalLink } from 'lucide-react';
import { Card, CardContent } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Callout } from '../components/ui/Callout';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { NoSiteText, noSiteSentence } from '../components/sites/NoSiteNote';
import { useUnplacedPhotos } from '../hooks/useUnplacedPhotos';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from '../components/ui/DropdownMenu';
import { useProject } from '../contexts/ProjectContext';
import { apiErrorMessage } from '../api/client';
import { exportApi } from '../api/export';
import { statisticsApi } from '../api/statistics';
import { downloadBlob } from '../utils/download';
import { localToday } from '../utils/datetime';
import { PageHeader } from '../components/layout/PageHeader';

/** How to share a dataset with model developers, on docs.addaxai.com. */
const SHARE_DATA_GUIDE_URL = 'https://docs.addaxai.com/docs/guides/share-your-data/';

async function extractErrorMessage(err: any): Promise<string> {
  if (err.response?.data instanceof Blob) {
    try {
      const text = await err.response.data.text();
      const json = JSON.parse(text);
      return json.detail || t('exports.failed.title', 'Export failed');
    } catch {
      return t('exports.failed.tryAgain', 'Export failed. Please try again.');
    }
  }
  return apiErrorMessage(err);
}

interface DownloadOption {
  value: string;
  label: string;
}

interface DownloadDropdownProps {
  options: DownloadOption[];
  onSelect: (value: string) => void;
  isLoading: boolean;
}

function DownloadDropdown({ options, onSelect, isLoading }: DownloadDropdownProps) {
  const { t } = useTranslation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" disabled={isLoading} className="gap-2">
          {isLoading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              {t('exports.download.preparing', 'Preparing export...')}
            </>
          ) : (
            <>
              <Download className="h-4 w-4" />
              {t('exports.download.button', 'Download')}
              <ChevronDown className="h-4 w-4" />
            </>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {options.map((opt) => (
          <DropdownMenuItem key={opt.value} onClick={() => onSelect(opt.value)}>
            {opt.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

interface ExportRowProps {
  title: string;
  description: React.ReactNode;
  options: DownloadOption[];
  isLoading: boolean;
  onSelect: (value: string) => void;
  error: string | null;
}

function ExportRow({ title, description, options, isLoading, onSelect, error }: ExportRowProps) {
  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-medium">{title}</h3>
          <p className="text-sm text-muted-foreground mt-1">{description}</p>
        </div>
        <div className="shrink-0">
          <DownloadDropdown options={options} onSelect={onSelect} isLoading={isLoading} />
        </div>
      </div>
      {error && (
        <div className="mt-3 flex items-center gap-2 p-3 bg-destructive/10 text-destructive rounded-md text-sm">
          <AlertCircle className="h-4 w-4 flex-shrink-0" />
          {error}
        </div>
      )}
    </div>
  );
}

const OBSERVATION_OPTIONS: DownloadOption[] = [
  { value: 'csv', label: 'CSV' },
  { value: 'xlsx', label: 'XLSX' },
  { value: 'tsv', label: 'TSV' },
];
const CAMERAS_OPTIONS = OBSERVATION_OPTIONS;
const SPATIAL_OPTIONS: DownloadOption[] = [
  { value: 'geojson', label: 'GeoJSON' }, // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
  { value: 'shapefile', label: 'Shapefile' }, // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
  { value: 'gpkg', label: 'GeoPackage' }, // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
];
const CAMTRAP_DP_OPTIONS: DownloadOption[] = [
  { value: 'metadata', label: t('exports.camtrapDp.metadata', 'Metadata only') },
  { value: 'with-thumbnails', label: t('exports.camtrapDp.thumbnails', 'Metadata and thumbnails') },
];
const DETECTION_HISTORY_OPTIONS: DownloadOption[] = [{ value: 'csv', label: 'CSV' }];

type ObservationFormat = 'csv' | 'xlsx' | 'tsv';
type CamerasFormat = 'csv' | 'xlsx' | 'tsv';
type SpatialFormat = 'geojson' | 'shapefile' | 'gpkg';

const SPATIAL_EXTENSIONS: Record<SpatialFormat, string> = {
  geojson: 'geojson',
  shapefile: 'zip',
  gpkg: 'gpkg',
};

export const ExportsPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = parseInt(projectId || '0', 10);
  // Photos without a site have no coordinates, so the three exports that
  // need a place leave them out (Camtrap DP requires a location). Silent
  // until someone downloads one of those: then one question, with the
  // count and (for admins) the way to fix it.
  const unplaced = useUnplacedPhotos(projectIdNum || undefined);
  const [askFirst, setAskFirst] = useState<(() => void) | null>(null);
  const placeNeeded = (download: (value: string) => void) => (value: string) =>
    unplaced ? setAskFirst(() => () => download(value)) : download(value);
  const { selectedProject, canAdminCurrentProject } = useProject();

  const [isExportingObs, setIsExportingObs] = useState(false);
  const [obsError, setObsError] = useState<string | null>(null);
  const [isExportingCameras, setIsExportingCameras] = useState(false);
  const [camerasError, setCamerasError] = useState<string | null>(null);
  const [isExportingMaintenance, setIsExportingMaintenance] = useState(false);
  const [maintenanceError, setMaintenanceError] = useState<string | null>(null);
  const [isExportingSpatial, setIsExportingSpatial] = useState(false);
  const [spatialError, setSpatialError] = useState<string | null>(null);
  const [isExportingDP, setIsExportingDP] = useState(false);
  const [dpError, setDpError] = useState<string | null>(null);
  const [isExportingDh, setIsExportingDh] = useState(false);
  const [dhError, setDhError] = useState<string | null>(null);

  const projectSlug = (selectedProject?.name || 'project')
    .toLowerCase()
    .replace(/[^\w\s-]/g, '')
    .replace(/[\s_]+/g, '-');
  const today = localToday();

  const handleObservations = async (format: string) => {
    if (!projectIdNum) return;
    setIsExportingObs(true);
    setObsError(null);
    try {
      const blob = await exportApi.downloadObservations(projectIdNum, format as ObservationFormat);
      downloadBlob(blob, `observations-${projectSlug}-${today}.${format}`);
    } catch (err: any) {
      setObsError(await extractErrorMessage(err));
    } finally {
      setIsExportingObs(false);
    }
  };

  const handleCameras = async (format: string) => {
    if (!projectIdNum) return;
    setIsExportingCameras(true);
    setCamerasError(null);
    try {
      const blob = await exportApi.downloadCameras(projectIdNum, format as CamerasFormat);
      downloadBlob(blob, `cameras-${projectSlug}-${today}.${format}`);
    } catch (err: any) {
      setCamerasError(await extractErrorMessage(err));
    } finally {
      setIsExportingCameras(false);
    }
  };

  const handleMaintenance = async (format: string) => {
    if (!projectIdNum) return;
    setIsExportingMaintenance(true);
    setMaintenanceError(null);
    try {
      const blob = await exportApi.downloadMaintenance(projectIdNum, format as CamerasFormat);
      downloadBlob(blob, `service-visits-${projectSlug}-${today}.${format}`);
    } catch (err: any) {
      setMaintenanceError(await extractErrorMessage(err));
    } finally {
      setIsExportingMaintenance(false);
    }
  };

  const handleSpatial = async (format: string) => {
    if (!projectIdNum) return;
    setIsExportingSpatial(true);
    setSpatialError(null);
    try {
      const fmt = format as SpatialFormat;
      const blob = await exportApi.downloadSpatial(projectIdNum, fmt);
      downloadBlob(blob, `spatial-${projectSlug}-${today}.${SPATIAL_EXTENSIONS[fmt]}`);
    } catch (err: any) {
      setSpatialError(await extractErrorMessage(err));
    } finally {
      setIsExportingSpatial(false);
    }
  };

  const handleCamtrapDP = async (selection: string) => {
    if (!projectIdNum) return;
    const includeMedia = selection === 'with-thumbnails';
    setIsExportingDP(true);
    setDpError(null);
    try {
      const blob = await exportApi.downloadCamtrapDP(projectIdNum, includeMedia);
      downloadBlob(blob, `camtrap-dp-${projectSlug}-${today}.zip`);
    } catch (err: any) {
      setDpError(await extractErrorMessage(err));
    } finally {
      setIsExportingDP(false);
    }
  };

  const handleDetectionHistory = async (_value: string) => {
    if (!projectIdNum) return;
    setIsExportingDh(true);
    setDhError(null);
    try {
      const overview = await statisticsApi.getOverview(projectIdNum);
      if (!overview.first_image_date || !overview.last_image_date) {
        throw new Error(t('exports.detectionHistory.noImages', 'No images available to build a detection history'));
      }
      const { blob, filename } = await statisticsApi.downloadDetectionHistoryCsv(
        projectIdNum,
        overview.first_image_date,
        overview.last_image_date,
        { occasionLengthDays: 1 },
      );
      downloadBlob(blob, filename);
    } catch (err: any) {
      setDhError(await extractErrorMessage(err));
    } finally {
      setIsExportingDh(false);
    }
  };

  return (
    <div>
      <PageHeader
        title={t('exports.page.title', 'Exports')}
        caption={t('exports.page.caption', 'Export your project data in standardized formats')}
      />

      <Card>
        <CardContent className="pt-6">
          <ExportRow
            title={t('exports.observations.title', 'Observations')}
            description={t('exports.observations.description', 'Species observations spreadsheet (one row per species per image).')}
            options={OBSERVATION_OPTIONS}
            isLoading={isExportingObs}
            onSelect={handleObservations}
            error={obsError}
          />

          <div className="border-t my-6" />

          <ExportRow
            title={t('exports.cameras.title', 'Cameras')}
            description={t('exports.cameras.description', 'Cameras list with identity, last health snapshot, and any custom fields (one row per camera).')}
            options={CAMERAS_OPTIONS}
            isLoading={isExportingCameras}
            onSelect={handleCameras}
            error={camerasError}
          />

          {canAdminCurrentProject && (
            <>
              <div className="border-t my-6" />

              <ExportRow
                title={t('exports.service.title', 'Service visits')}
                description={t('exports.service.description', 'Field service log with the date, actions, who serviced the camera, and notes (one row per visit).')}
                options={CAMERAS_OPTIONS}
                isLoading={isExportingMaintenance}
                onSelect={handleMaintenance}
                error={maintenanceError}
              />
            </>
          )}

          <div className="border-t my-6" />

          <ExportRow
            title={t('exports.spatial.title', 'Spatial')}
            description={t('exports.spatial.description', 'Geographic point data for GIS tools (QGIS, ArcGIS).')}
            options={SPATIAL_OPTIONS}
            isLoading={isExportingSpatial}
            onSelect={placeNeeded(handleSpatial)}
            error={spatialError}
          />

          <div className="border-t my-6" />

          <ExportRow
            title={t('exports.detectionHistory.title', 'Detection history (R)')}
            description={
              <Trans
                i18nKey="exports.detectionHistory.description"
                defaults="Site by occasion presence/absence matrix for occupancy analysis in R with <code>unmarked</code> or <code>camtrapR</code>."
                components={{ code: <code className="bg-muted px-1 py-0.5 rounded" /> }}
              />
            }
            options={DETECTION_HISTORY_OPTIONS}
            isLoading={isExportingDh}
            onSelect={placeNeeded(handleDetectionHistory)}
            error={dhError}
          />

          <div className="border-t my-6" />

          <ExportRow
            title="Camtrap DP" // eslint-disable-line i18next/no-literal-string
            description={t('exports.camtrapDp.description', 'Camera Trap Data Package for sharing with GBIF and biodiversity platforms.')}
            options={CAMTRAP_DP_OPTIONS}
            isLoading={isExportingDP}
            onSelect={placeNeeded(handleCamtrapDP)}
            error={dpError}
          />
        </CardContent>
      </Card>

      <Callout variant="info" className="mt-6">
        <Trans
          i18nKey="exports.share.nudge"
          defaults="Want to help make the AI better on your own photos? Consider sharing your verified labels with model developers. <guide>How to share your data<icon/></guide>"
          components={{
            guide: (
              <a
                href={SHARE_DATA_GUIDE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 underline hover:opacity-80"
              />
            ),
            icon: <ExternalLink className="h-3 w-3" />,
          }}
        />
      </Callout>

      <ConfirmDialog
        open={askFirst !== null}
        onClose={() => setAskFirst(null)}
        onConfirm={() => {
          askFirst?.();
          setAskFirst(null);
        }}
        title={t('exports.noSite.title', 'Some photos are left out')}
        body={
          unplaced ? (
            <NoSiteText
              projectId={projectIdNum}
              count={unplaced}
              sentence={noSiteSentence.inExport}
            />
          ) : ''
        }
        confirmLabel={t('exports.noSite.confirm', 'Download anyway')}
      />
    </div>
  );
};

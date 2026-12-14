/**
 * The project settings row for a SpeciesNet project's label list (its
 * taxonomy mapping CSV). It sits where a fixed-class project has its Species
 * filtering row, and saves with the rest of the page: the parent owns the
 * picked file and uploads it on Save changes. A new list replaces the old
 * one and relabels the images nobody has verified yet.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Callout } from '../ui/Callout';
import { TaxonomyDropzone } from './TaxonomyDropzone';
import { TaxonomyMappingDialog, labelRows } from './TaxonomyMappingDialog';
import { projectsApi } from '../../api/projects';
import { downloadCsv } from '../../utils/download';

/** The look of a link or link-like button inside a settings caption */
// eslint-disable-next-line i18next/no-literal-string -- class names
export const captionLinkClass = 'text-primary underline underline-offset-2 hover:text-primary/80 disabled:opacity-50';

interface SpeciesLabelsRowProps {
  projectId: number;
  /** The CSV picked and not saved yet */
  file: File | null;
  onFileChange: (file: File | null) => void;
  /** Why the last save refused the file, one problem per line */
  error: string | null;
  disabled?: boolean;
}

export const SpeciesLabelsRow: React.FC<SpeciesLabelsRowProps> = ({
  projectId, file, onFileChange, error, disabled = false,
}) => {
  const { t } = useTranslation();
  const [showMapping, setShowMapping] = useState(false);

  // Save changes is at the bottom of the page and this row near the top, so
  // a refused file would stay out of sight. Bring its message into view.
  const errorRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [error]);

  const { data: mapping } = useQuery({
    queryKey: ['project-taxonomy', projectId],
    queryFn: () => projectsApi.getTaxonomy(projectId),
  });
  const entries = mapping?.entries ?? [];

  // The same two columns an upload reads, so the file can go back in as it is.
  const downloadLabels = () => downloadCsv(
    ['latin', 'common'],
    entries.map((entry) => [entry.latin, entry.common]),
    'species-labels.csv',
  );

  return (
    <>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
        <div className="w-full sm:w-1/2 sm:shrink-0">
          <label className="text-sm font-medium block">{t('projects.labels.title', 'Species labels')}</label>
          <p className="text-sm text-muted-foreground mt-1">
            <Trans
              i18nKey="projects.labels.settingsHelp"
              defaults="The labels SpeciesNet uses in this project. The AI taxonomist in the <guide>SpeciesNet setup guide</guide> makes or changes the CSV with you."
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
            {entries.length > 0 && (
              <>
                {' '}
                {/* Buttons, not links: they open a dialog and save a file, no navigation. */}
                <Trans
                  i18nKey="projects.labels.viewOrDownload"
                  defaults="<view>View the current labels ({{rows}})</view> or <download>download the CSV</download>."
                  values={{ rows: labelRows(entries.length) }}
                  components={{
                    view: <button type="button" onClick={() => setShowMapping(true)} className={captionLinkClass} />,
                    download: <button type="button" onClick={downloadLabels} className={captionLinkClass} />,
                  }}
                />
              </>
            )}
          </p>
        </div>
        <div className="flex-1">
          <TaxonomyDropzone file={file} onFileChange={onFileChange} disabled={disabled} />
        </div>
      </div>
      {error && (
        <div ref={errorRef}>
          <Callout variant="error" className="mt-4 whitespace-pre-line">{error}</Callout>
        </div>
      )}

      <TaxonomyMappingDialog open={showMapping} onClose={() => setShowMapping(false)} entries={entries} />
    </>
  );
};

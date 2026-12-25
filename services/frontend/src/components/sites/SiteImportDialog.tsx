/**
 * Add many sites at once from a CSV file: Name, Latitude, Longitude, and
 * Notes if wanted. Good rows are added, each bad row comes back with its
 * reason. The same flow as the camera import on the Cameras page.
 */
import React, { useCallback, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import { Trans, useTranslation } from 'react-i18next';
import { CheckCircle, Loader2, Upload, XCircle } from 'lucide-react';
import { sitesApi, type SiteImportResponse } from '../../api/sites';
import { Button } from '../ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/Dialog';
import { useToast } from '../ui/Toaster';
import { apiErrorMessage } from '../../api/client';

export const SiteImportDialog: React.FC<{ projectId: number; onClose: () => void }> = ({ projectId, onClose }) => {
  const queryClient = useQueryClient();
  const toast = useToast();
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const [results, setResults] = useState<SiteImportResponse | null>(null);

  const onDrop = useCallback((accepted: File[]) => {
    if (accepted.length > 0) setFile(accepted[0]);
  }, []);
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'text/csv': ['.csv'] },
    multiple: false,
  });

  const upload = useMutation({
    mutationFn: () => sitesApi.importCsv(projectId, file!),
    onSuccess: (data) => {
      setResults(data);
      queryClient.invalidateQueries({ queryKey: ['sites', projectId] });
    },
    onError: (err) => toast.error(
      t('sites.import.failed', 'Could not import the file, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose} className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{t('sites.import.title', 'Import sites from CSV')}</DialogTitle>
          <DialogDescription>
            {t('sites.import.description', 'Add the sites of your project in one go, before any camera sends a photo.')}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 pt-1 pb-4">
          {!results ? (
            <>
              <div className="bg-accent/50 p-4 rounded-md grid sm:grid-cols-[1fr,1.2fr] gap-x-4 gap-y-2 items-start">
                <div>
                  <p className="text-sm font-medium">{t('sites.import.formatTitle', 'A name and a location per site')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    <Trans
                      i18nKey="sites.import.formatHelp"
                      defaults="Latitude and longitude in decimal degrees, with a point as decimal sign. A <code>Notes</code> column is optional."
                      components={{ code: <code className="bg-background px-1 rounded" /> }}
                    />
                  </p>
                </div>
                {/* The column names are what the import reads, so they are not translated */}
                {/* eslint-disable i18next/no-literal-string */}
                <pre className="text-[11px] leading-relaxed bg-background p-2 rounded overflow-x-auto">
{`Name,Latitude,Longitude,Notes
Pond,52.0800,5.8300,
Ridge,52.0935,5.8300,On the old dike`}
                </pre>
                {/* eslint-enable i18next/no-literal-string */}
              </div>
              <div
                {...getRootProps()}
                className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${
                  isDragActive ? 'border-primary bg-primary/5' : 'border-border hover:border-primary/50 hover:bg-accent/50'
                }`}
              >
                <input {...getInputProps()} />
                {file ? (
                  <div className="flex items-center justify-center gap-2">
                    <Upload className="h-5 w-5 text-primary" />
                    <span className="text-sm font-medium">{file.name}</span>
                  </div>
                ) : (
                  <div>
                    <Upload className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
                    <p className="text-sm text-muted-foreground">
                      {isDragActive
                        ? t('sites.import.dropHere', 'Drop the CSV file here')
                        : t('sites.import.dropOrBrowse', 'Drag and drop a CSV file here, or click to browse')}
                    </p>
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center gap-4 p-4 bg-accent/50 rounded-md">
                <div className="flex items-center gap-2 text-success-ink">
                  <CheckCircle className="h-5 w-5" />
                  <span className="font-medium">
                    {t('sites.import.addedCount', 'Added {{number}}', { number: results.success_count })}
                  </span>
                </div>
                {results.failed_count > 0 && (
                  <div className="flex items-center gap-2 text-destructive">
                    <XCircle className="h-5 w-5" />
                    <span className="font-medium">
                      {t('sites.import.notAddedCount', 'Not added {{number}}', { number: results.failed_count })}
                    </span>
                  </div>
                )}
              </div>
              <div className="max-h-96 overflow-auto border rounded-md">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-accent border-b">
                    <tr>
                      <th className="text-left py-2 px-3">{t('sites.import.row', 'Row')}</th>
                      <th className="text-left py-2 px-3">{t('common.name', 'Name')}</th>
                      <th className="text-left py-2 px-3">{t('sites.import.result', 'Result')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {results.results.map((r) => (
                      <tr key={r.row_number} className="border-b">
                        <td className="py-2 px-3">{r.row_number}</td>
                        <td className="py-2 px-3">{r.name}</td>
                        <td className={`py-2 px-3 ${r.success ? 'text-success-ink' : 'text-destructive'}`}>
                          {r.success ? t('sites.import.added', 'Added') : r.error}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{results ? t('common.close', 'Close') : t('common.cancel', 'Cancel')}</Button>
          {!results && (
            <Button onClick={() => upload.mutate()} disabled={!file || upload.isPending}>
              {upload.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Upload className="h-4 w-4 mr-2" />}
              {t('sites.import.submit', 'Import')}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

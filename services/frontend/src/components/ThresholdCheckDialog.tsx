/**
 * Threshold check, opened from a threshold slider on the settings page.
 *
 * Shows how precision, recall and F1 change with one threshold, measured on
 * all verified images of the project, and suggests a threshold with the
 * best F1, the one closest to the slider when F1 is flat (the backend
 * decides). Apply only moves the slider; the settings page's Save, with its
 * impact preview, stays the only thing that writes.
 *
 * Every threshold slider has one, and each checks exactly what its slider
 * controls: the detection threshold ("is something there", whatever the
 * species), the classification default (all species without an override,
 * pooled) or one species' override. The other thresholds stay at their
 * saved values.
 */
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Line } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
} from 'chart.js';
import type { ChartData, ChartOptions } from 'chart.js';
import annotationPlugin from 'chartjs-plugin-annotation';
import { ChartLine, Loader2 } from 'lucide-react';

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from './ui/Dialog';
import { Button } from './ui/Button';
import { performanceApi } from '../api/performance';
import { formatPercent } from '../utils/numbers';
import { AXIS_COLOR, ORANGE, PRIMARY, PRIMARY_LIGHT } from '../lib/colors';

ChartJS.register(LinearScale, PointElement, LineElement, Tooltip, Legend, annotationPlugin);

/** Icon button next to a threshold slider. One component so the detection
 * slider and the species rows cannot drift apart. */
export function ThresholdCheckButton({
  onClick,
  disabled,
}: {
  onClick: () => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={t('thresholds.check.button', 'Check against verified images')}
      aria-label={t('thresholds.check.button', 'Check against verified images')}
      className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-40"
    >
      <ChartLine className="h-4 w-4" />
    </button>
  );
}

/** Which slider to check. species is the classifier label, label its
 * display name. */
export type ThresholdCheckTarget =
  | { mode: 'detection' }
  | { mode: 'default' }
  | { mode: 'species'; species: string; label: string };

/** Title, description and the "nothing verified" line for each target. */
function targetCopy(target: ThresholdCheckTarget) {
  switch (target.mode) {
    case 'detection':
      return {
        title: t('thresholds.detection.title', 'Check the detection threshold'),
        description: t('thresholds.detection.text', 'How well the AI notices an animal, person or vehicle at each threshold, whatever the species, on the images people verified.'),
        none: t('thresholds.detection.none', 'No animals, people or vehicles in the verified images yet.'),
      };
    case 'default':
      return {
        title: t('thresholds.default.title', 'Check the default classification threshold'),
        description: t('thresholds.default.text', 'How well the AI names the species that use the default at each threshold, on the images people verified. Common species weigh most here, so check a rare species on its own row.'),
        none: t('thresholds.default.none', 'No verified species that use the default yet, so there is nothing to suggest.'),
      };
    case 'species':
      return {
        title: t('thresholds.oneSpecies.title', 'Check the threshold for {{species}}', { species: target.label }),
        description: t('thresholds.oneSpecies.text', 'How well the AI names {{species}} at each threshold, on the images people verified.', { species: target.label }),
        none: t('thresholds.oneSpecies.none', 'No verified {{species}} yet, so there is nothing to suggest.', { species: target.label }),
      };
  }
}

interface ThresholdCheckDialogProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  target: ThresholdCheckTarget;
  /** The slider's value now, saved or not. */
  current: number;
  onApply: (threshold: number) => void;
}

export function ThresholdCheckDialog({
  open,
  onClose,
  projectId,
  target,
  current,
  onApply,
}: ThresholdCheckDialogProps) {
  const { t } = useTranslation();
  const { data, isLoading, error } = useQuery({
    queryKey: ['threshold-check', projectId, target, current],
    throwOnError: false, // shows its own error
    queryFn: () => performanceApi.thresholdCheck(
      projectId,
      target.mode,
      current,
      target.mode === 'species' ? target.species : undefined,
    ),
    enabled: open,
    // Saved thresholds change the curve, so never show an old one.
    staleTime: 0,
  });

  const suggested = data?.suggested ?? null;
  const alreadyBest = suggested !== null && formatPercent(suggested) === formatPercent(current);

  const series = (key: 'precision' | 'recall' | 'f1') =>
    (data?.steps ?? []).map((s) => ({ x: s.threshold, y: s[key] }));
  const chartData: ChartData<'line', { x: number; y: number | null }[]> = {
    datasets: [
      { label: t('thresholds.chart.f1', 'F1'), data: series('f1'), borderColor: PRIMARY, backgroundColor: PRIMARY, borderWidth: 3, pointRadius: 2 },
      { label: t('thresholds.chart.precision', 'Precision'), data: series('precision'), borderColor: PRIMARY_LIGHT, backgroundColor: PRIMARY_LIGHT, borderWidth: 2, pointRadius: 0 },
      { label: t('thresholds.chart.recall', 'Recall'), data: series('recall'), borderColor: ORANGE, backgroundColor: ORANGE, borderWidth: 2, pointRadius: 0 },
    ],
  };

  const marker = (value: number, label: string, color: string, dashed: boolean) => ({
    type: 'line' as const,
    xMin: value,
    xMax: value,
    borderColor: color,
    borderWidth: 2,
    borderDash: dashed ? [6, 4] : undefined,
    label: { display: true, content: label, position: 'start' as const, backgroundColor: color, font: { size: 11 } },
  });
  const chartOptions: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: 'nearest', axis: 'x', intersect: false },
    plugins: {
      legend: { position: 'bottom' },
      tooltip: {
        callbacks: {
          title: (items) => t('thresholds.chart.at', 'Threshold {{value}}', { value: formatPercent(items[0].parsed.x ?? 0) }),
          label: (item) =>
            `${item.dataset.label} ${item.parsed.y === null ? t('thresholds.chart.none', 'none') : formatPercent(item.parsed.y)}`,
        },
      },
      annotation: {
        annotations: {
          current: marker(current, t('thresholds.chart.now', 'Now'), AXIS_COLOR, true),
          ...(suggested !== null && !alreadyBest
            ? { best: marker(suggested, t('thresholds.chart.best', 'Best'), PRIMARY, false) }
            : {}),
        },
      },
    },
    scales: {
      x: {
        type: 'linear',
        min: 0,
        max: 1,
        title: { display: true, text: t('thresholds.chart.axis', 'Threshold') },
        ticks: { callback: (v) => formatPercent(Number(v)), stepSize: 0.1 },
        grid: { display: false },
      },
      y: {
        min: 0,
        max: 1,
        ticks: { callback: (v) => formatPercent(Number(v)), stepSize: 0.25 },
      },
    },
  };

  const { title, description, none } = targetCopy(target);

  let verdict: string | null = null;
  if (data) {
    if (data.verified_images === 0) {
      verdict = t('thresholds.verdict.noImages', 'No verified images yet. Verify some images first, then check again.');
    } else if (data.support === 0) {
      verdict = none;
    } else if (data.support < data.min_support) {
      verdict = t('thresholds.verdict.tooFew', {
        count: data.support,
        minimum: data.min_support,
        defaultValue_one: 'Only {{count}} verified example, at least {{minimum}} are needed for a suggestion.',
        defaultValue_other: 'Only {{count}} verified examples, at least {{minimum}} are needed for a suggestion.',
      });
    } else if (suggested === null) {
      // Enough examples, but the AI gets none of them right at any
      // threshold, for instance a species the model does not know.
      verdict = t('thresholds.verdict.noneRight', 'The AI gets none of these right at any threshold, so no setting helps.');
    } else if (alreadyBest) {
      verdict = t('thresholds.verdict.alreadyBest', 'The current setting of {{current}} already gives the best balance.', { current: formatPercent(current) });
    } else {
      verdict = t('thresholds.verdict.suggestion', 'Best balance at {{suggested}}. Now set to {{current}}.', { suggested: formatPercent(suggested), current: formatPercent(current) });
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose} className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        {isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : error ? (
          <p className="py-8 text-center text-sm text-destructive">
            {t('thresholds.check.failed', 'Could not compute the check. Try again later.')}
          </p>
        ) : data && data.verified_images > 0 ? (
          <div className="h-64">
            <Line data={chartData} options={chartOptions} />
          </div>
        ) : null}

        {verdict && <p className="text-sm font-medium">{verdict}</p>}
        {data && data.verified_images > 0 && (
          <p className="text-xs text-muted-foreground">
            {t('thresholds.check.explanation', 'Precision is how often the AI is right when it says yes. Recall is how many of the real ones it finds. F1 balances the two. Based on {{examples}} in {{images}}, so it is only as good as the images people chose to verify.', {
              examples: t('thresholds.check.examples', {
                count: data.support,
                defaultValue_one: '{{count}} verified example',
                defaultValue_other: '{{count}} verified examples',
              }),
              images: t('thresholds.check.images', {
                count: data.verified_images,
                defaultValue_one: '{{count}} verified image',
                defaultValue_other: '{{count}} verified images',
              }),
            })}
          </p>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t('common.cancel', 'Cancel')}
          </Button>
          <Button
            onClick={() => {
              if (suggested !== null) onApply(suggested);
              onClose();
            }}
            disabled={suggested === null || alreadyBest}
          >
            {suggested === null
              ? t('thresholds.check.useSuggestion', 'Use suggestion')
              : t('thresholds.check.use', 'Use {{value}}', { value: formatPercent(suggested) })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

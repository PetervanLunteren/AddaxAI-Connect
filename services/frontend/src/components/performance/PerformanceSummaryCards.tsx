/**
 * Four summary cards rendered above every Insights -> Performance page.
 * Verified-image count, the share of subjects where the AI agreed with the
 * validator, weighted F1, macro F1.
 */
import { t } from 'i18next';
import React, { useMemo } from 'react';
import { Activity, BarChart3, CheckCircle2, Target } from 'lucide-react';
import { Card, CardContent } from '../ui/Card';
import type { PerformanceData } from '../../api/performance';
import { formatPercent } from '../../utils/numbers';
import { computeDetailedMetrics } from '../../utils/performance-metrics';
import { formatNumber } from '../../utils/numbers';

const CARD_COLOR = '#0f6064';

export const PerformanceSummaryCards: React.FC<{ data: PerformanceData }> = ({ data }) => {
  const m = useMemo(() => computeDetailedMetrics(data), [data]);
  const fmt = (v: number | null) => (v === null ? t('common.notAvailable', 'N/A') : formatPercent(v));

  const cards = [
    { title: t('performance.verifiedImages', 'Verified images'), value: formatNumber(data.total_verified_images), icon: CheckCircle2 },
    { title: t('performance.subjectsMatched', 'Subjects matched'), value: fmt(data.matrix_accuracy), icon: Target },
    { title: t('performance.weightedF1', 'Weighted avg F1'), value: fmt(m.weightedF1), icon: Activity },
    { title: t('performance.macroF1', 'Macro avg F1'), value: fmt(m.macroF1), icon: BarChart3 },
  ];

  return (
    <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map((card) => (
        <Card key={card.title}>
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">{card.title}</p>
                <p className="text-2xl font-bold mt-1">{card.value}</p>
              </div>
              <div className="p-3 rounded-lg" style={{ backgroundColor: `${CARD_COLOR}20` }}>
                <card.icon className="h-6 w-6" style={{ color: CARD_COLOR }} />
              </div>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
};

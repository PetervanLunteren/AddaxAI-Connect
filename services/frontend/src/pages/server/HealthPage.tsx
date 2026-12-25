/**
 * System health monitoring page
 *
 * Displays status of all system services for server admins
 */
import React from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Activity, RefreshCw, CheckCircle2, XCircle, Loader2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';
import { getServicesHealth, type ServiceStatus } from '../../api/health';

/**
 * Map service names to display names. PostgreSQL, Redis and MinIO are names
 * of products and stay as they are.
 */
const SERVICE_DISPLAY_NAMES: Record<string, string> = {
  postgres: 'PostgreSQL', // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
  redis: 'Redis', // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
  minio: 'MinIO', // eslint-disable-line i18next/no-literal-string, no-restricted-syntax
  api: 'API',
  frontend: t('health.service.frontend', 'Frontend'),
  ingestion: t('health.service.ingestion', 'Ingestion worker'),
  detection: t('health.service.detection', 'Detection worker'),
  classification: t('health.service.classification', 'Classification worker'),
  notifications: t('health.service.notifications', 'Notifications worker'),
  'notifications-email': t('health.service.email', 'Email notifications worker'),
  'notifications-telegram': t('health.service.telegram', 'Telegram notifications worker'),
  'notifications-earthranger': t('health.service.earthranger', 'EarthRanger notifications worker'),
  'notifications-sensingclues': t('health.service.sensingclues', 'Sensing Clues notifications worker'),
  'notifications-wildlifenl': t('health.service.wildlifenl', 'WildlifeNL notifications worker'),
};

const ServiceStatusBadge: React.FC<{ status: ServiceStatus }> = ({ status }) => {
  const { t } = useTranslation();
  const isHealthy = status.status === 'healthy';

  return (
    <div
      className={`flex items-start gap-3 p-4 rounded-lg border ${
        isHealthy ? 'bg-success-subtle border-success-border' : 'bg-destructive-subtle border-destructive-border'
      }`}
    >
      {isHealthy ? (
        <CheckCircle2 className="h-5 w-5 text-success-ink flex-shrink-0 mt-0.5" />
      ) : (
        <XCircle className="h-5 w-5 text-destructive-ink flex-shrink-0 mt-0.5" />
      )}
      <div className="flex-1 min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-sm">
            {SERVICE_DISPLAY_NAMES[status.name] || status.name}
          </span>
          <span
            className={`text-xs px-2 py-0.5 rounded-full font-medium ${
              isHealthy
                ? 'bg-success-subtle text-success-ink'
                : 'bg-destructive-subtle text-destructive-ink'
            }`}
          >
            {isHealthy ? t('health.status.healthy', 'Healthy') : t('health.status.unhealthy', 'Unhealthy')}
          </span>
          {status.device && (
            <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-slate-100 text-slate-700">
              {status.device === 'cuda' ? 'GPU' : 'CPU'}
            </span>
          )}
        </div>
        <p className="text-sm text-muted-foreground mt-1 break-words">
          {status.message}
        </p>
      </div>
    </div>
  );
};

export const HealthPage: React.FC = () => {
  const { t } = useTranslation();
  // Fetch services health
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['services-health'],
    throwOnError: false, // shows its own error
    queryFn: getServicesHealth,
    refetchOnWindowFocus: false,
    retry: false,
  });

  const allServices = data?.services ?? [];

  const healthyCount = allServices.filter((s) => s.status === 'healthy').length;
  const totalCount = allServices.length;
  const allHealthy = healthyCount === totalCount && totalCount > 0;

  return (
    <ServerPageLayout
      title={t('health.title', 'System health')}
      description={t('health.description', 'Monitor the status of all system services')}
    >
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center space-x-2">
                <Activity className="h-5 w-5 text-muted-foreground" />
                <CardTitle>{t('health.services', 'System services')}</CardTitle>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => refetch()}
                disabled={isLoading}
              >
                <RefreshCw className={`h-4 w-4 mr-2 ${isLoading ? 'animate-spin' : ''}`} />
                {t('server.refresh', 'Refresh')}
              </Button>
            </div>
            {data && (
              <CardDescription>
                {allHealthy ? (
                  <span className="text-success-ink font-medium">
                    {t('health.summary.all', 'All services are healthy ({{healthy}}/{{total}})', { healthy: healthyCount, total: totalCount })}
                  </span>
                ) : (
                  <span className="text-destructive-ink font-medium">
                    {t('health.summary.some', '{{healthy}} of {{total}} services are healthy', { healthy: healthyCount, total: totalCount })}
                  </span>
                )}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent>
            {/* Loading State */}
            {isLoading && (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                <span className="ml-3 text-muted-foreground">{t('health.check.busy', 'Checking service health...')}</span>
              </div>
            )}

            {/* Error State */}
            {error && (
              <div className="p-4 bg-destructive-subtle border border-destructive-border rounded-lg">
                <div className="flex items-center gap-2 mb-2">
                  <XCircle className="h-5 w-5 text-destructive-ink" />
                  <span className="font-medium text-destructive-ink">{t('health.check.failed', 'Failed to check service health')}</span>
                </div>
                <p className="text-sm text-destructive-ink">
                  {error instanceof Error ? error.message : t('health.check.unknownError', 'Unknown error occurred')}
                </p>
              </div>
            )}

            {/* Services List */}
            {allServices.length > 0 && (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {allServices.map((service) => (
                  <ServiceStatusBadge key={service.name} status={service} />
                ))}
              </div>
            )}
          </CardContent>
        </Card>

      </div>
    </ServerPageLayout>
  );
};

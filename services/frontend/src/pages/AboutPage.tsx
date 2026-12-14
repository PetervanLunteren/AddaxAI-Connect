/**
 * About page
 *
 * Server-level page showing system information, version and the AI models,
 * with the credits their licences ask for.
 */
import React from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Card, CardHeader, CardContent } from '../components/ui/Card';
import { ExternalLink, Tag } from 'lucide-react';
import { ServerPageLayout } from '../components/layout/ServerPageLayout';
import { versionApi } from '../api/version';
import { classificationModelsApi } from '../api/classificationModels';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';

// eslint-disable-next-line i18next/no-literal-string -- class names
const linkClass = 'text-primary hover:underline inline-flex items-center gap-0.5';

/** A link to another website, with the icon that says so */
const CreditLink: React.FC<{ href: string; children?: React.ReactNode }> = ({ href, children }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className={linkClass}>
    {children}
    <ExternalLink className="h-3 w-3" />
  </a>
);

export const AboutPage: React.FC = () => {
  const { t } = useTranslation();
  // Fetch version from API
  const { data: version, isLoading } = useQuery({
    queryKey: ['version'],
    queryFn: versionApi.getVersion,
    staleTime: Infinity,
  });

  // Every model a project can pick, for the credits
  const { data: models } = useQuery({
    queryKey: ['classification-models'],
    queryFn: classificationModelsApi.list,
    staleTime: Infinity,
  });

  return (
    <ServerPageLayout
      title={t('about.title', 'About')}
      description={t('about.subtitle', 'System information and version')}
    >
      <Card>
        <CardHeader>
          <img src="/logo-wide.png" alt="AddaxAI Connect" className="h-20 w-auto self-start" />
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <h3 className="font-semibold mb-2">{t('about.version', 'Version')}</h3>
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-sm font-mono bg-gray-100 text-gray-700 border border-gray-200">
              <Tag className="h-3.5 w-3.5" />
              {isLoading || !version
                ? '...'
                : version.commit === 'unknown'
                  ? version.version
                  : `${version.version} (${version.commit})`}
            </div>
          </div>

          <div>
            <h3 className="font-semibold mb-2">{t('about.description.title', 'Project description')}</h3>
            <p className="text-sm text-muted-foreground">
              {t('about.description.text', 'AddaxAI Connect is an open-source platform that helps wildlife conservationists monitor and protect biodiversity. By automatically analyzing camera trap images with AI, it enables conservation teams to track wildlife populations and respond quickly to threats in protected areas.')}
            </p>
          </div>

          <div>
            <h3 className="font-semibold mb-2">{t('about.collaboration.title', 'Collaboration')}</h3>
            <p className="text-sm text-muted-foreground">
              <Trans
                i18nKey="about.collaboration.text"
                defaults="Software by <addax>Addax Data Science</addax>, camera hardware by <smartparks>Smart Parks</smartparks>. The two offer AddaxAI Connect together as a hosted service."
                components={{
                  addax: <CreditLink href="https://addaxdatascience.com/" />,
                  smartparks: <CreditLink href="https://www.smartparks.org/" />,
                }}
              />
            </p>
          </div>

          <div>
            <h3 className="font-semibold mb-2">{t('about.links.title', 'Links')}</h3>
            <div className="space-y-2">
              <p className="text-sm">
                <a
                  href="https://connect.addaxai.com/"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary hover:underline inline-flex items-center gap-1"
                >
                  {t('about.links.docs', 'AddaxAI Connect documentation')}
                  <ExternalLink className="h-3 w-3" />
                </a>
              </p>
              <p className="text-sm">
                <a
                  href="https://github.com/PetervanLunteren/AddaxAI-Connect"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary hover:underline inline-flex items-center gap-1"
                >
                  {t('about.links.connectRepo', 'AddaxAI Connect GitHub repository')}
                  <ExternalLink className="h-3 w-3" />
                </a>
              </p>
              <p className="text-sm">
                <a
                  href="https://github.com/PetervanLunteren/AddaxAI"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary hover:underline inline-flex items-center gap-1"
                >
                  {t('about.links.desktopRepo', 'AddaxAI GitHub repository')}
                  <ExternalLink className="h-3 w-3" />
                </a>
              </p>
            </div>
          </div>

          <div>
            <h3 className="font-semibold mb-2">{t('about.models.title', 'AI Models')}</h3>
            <p className="text-sm text-muted-foreground">
              <Trans
                i18nKey="about.models.text"
                defaults="AddaxAI Connect employs <detector>MegaDetector v1000.0.0</detector>, a general-purpose object detection model trained on camera trap imagery, to locate animals, people, and vehicles. Detected animals are then passed to the species model each project picked at creation. These are the models a project can pick, with who they belong to and who built them."
                components={{ detector: <CreditLink href="https://github.com/agentmorris/MegaDetector" /> }}
              />
            </p>
            <Table className="mt-2 text-muted-foreground">
              <TableHeader>
                <TableRow>
                  <TableHead>{t('about.models.model', 'Model')}</TableHead>
                  <TableHead>{t('about.models.owner', 'Owner')}</TableHead>
                  <TableHead>{t('about.models.developer', 'Developer')}</TableHead>
                  <TableHead>{t('about.models.licence', 'Licence')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(models ?? []).map((model) => (
                  <TableRow key={model.id}>
                    <TableCell className="whitespace-nowrap">
                      {model.emoji}{' '}
                      <a href={model.info_url} target="_blank" rel="noopener noreferrer" className={linkClass}>
                        {model.name}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </TableCell>
                    <TableCell>{model.owner}</TableCell>
                    <TableCell>{model.developer}</TableCell>
                    <TableCell>
                      <a href={model.licence_url} target="_blank" rel="noopener noreferrer" className={linkClass}>
                        {t('about.models.licence', 'Licence')}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </ServerPageLayout>
  );
};

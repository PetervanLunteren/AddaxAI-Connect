/**
 * The title of a page, with its caption and an optional main action. One
 * block for every page, inside a project and on the server pages
 * (ServerPageLayout), so the size, colour and spacing cannot drift.
 *
 * The action comes in as it is. One button sets shrink-0 itself, a group of
 * buttons wraps, see "Text decides the size" in FRONTEND_CONVENTIONS.md. On
 * a phone the action goes under the title.
 */
import React from 'react';

interface PageHeaderProps {
  title: string;
  caption?: React.ReactNode;
  action?: React.ReactNode;
}

export const PageHeader: React.FC<PageHeaderProps> = ({ title, caption, action }) => (
  <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
    <div>
      <h1 className="text-2xl font-bold">{title}</h1>
      {caption && <p className="text-sm text-muted-foreground mt-1">{caption}</p>}
    </div>
    {action}
  </div>
);

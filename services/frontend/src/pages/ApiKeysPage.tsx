/**
 * API keys of a project, for its admins: the keys another platform reads
 * this project with. The page body is shared with the server page
 * (components/ApiKeys.tsx).
 */
import React, { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { ApiKeys } from '../components/ApiKeys';
import { Button } from '../components/ui/Button';

export const ApiKeysPage: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const [createOpen, setCreateOpen] = useState(false);

  return (
    <div>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold mb-0">API keys</h1>
          <p className="text-sm text-muted-foreground mt-1">
            The keys another platform can use in this project. A server admin manages the keys that work in all projects.
          </p>
        </div>
        <Button onClick={() => setCreateOpen(true)} className="self-start whitespace-nowrap">
          <Plus className="h-4 w-4 mr-2" />
          Create key
        </Button>
      </div>
      <ApiKeys projectId={Number(projectId)} createOpen={createOpen} onCreateClose={() => setCreateOpen(false)} />
    </div>
  );
};

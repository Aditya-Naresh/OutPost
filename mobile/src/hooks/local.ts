/** Read hooks over local SQLite. They re-run whenever a local write bumps the version. */
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { api } from '@/api/endpoints';
import type { TeamDetail } from '@/api/types';
import { getDb, useLocalVersion } from '@/db/database';
import { conflictsRepo, outboxRepo, tasksRepo, teamCacheRepo, type LocalConflict, type LocalTask } from '@/db/repos';

function useLocal<T>(read: () => Promise<T>, deps: unknown[], initial: T): T {
  const version = useLocalVersion((s) => s.version);
  const [value, setValue] = useState<T>(initial);
  useEffect(() => {
    let alive = true;
    read().then((v) => alive && setValue(v));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, ...deps]);
  return value;
}

export function useLocalTasks(teamId: string): LocalTask[] {
  return useLocal(async () => tasksRepo.list(await getDb(), teamId), [teamId], []);
}

export function useLocalTask(taskId: string): { task: LocalTask | null; conflicts: LocalConflict[]; pendingOps: number } {
  return useLocal(
    async () => {
      const db = await getDb();
      return {
        task: await tasksRepo.get(db, taskId),
        conflicts: await conflictsRepo.forTask(db, taskId),
        pendingOps: (await outboxRepo.forTask(db, taskId)).length,
      };
    },
    [taskId],
    { task: null, conflicts: [], pendingOps: 0 },
  );
}

/** Team detail from the server, cached in SQLite so names show offline. */
export function useTeam(teamId: string) {
  return useQuery({
    queryKey: ['team', teamId],
    queryFn: async () => {
      const db = await getDb();
      try {
        const team = await api.team(teamId);
        await teamCacheRepo.put(db, teamId, team);
        return team;
      } catch (err) {
        const cached = await teamCacheRepo.get<TeamDetail>(db, teamId);
        if (cached) return cached;
        throw err;
      }
    },
  });
}

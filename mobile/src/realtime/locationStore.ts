import { create } from 'zustand';

import type { MemberLocation } from '@/api/types';

interface LiveLocations {
  byTeam: Record<string, Record<string, MemberLocation>>;
  replace: (teamId: string, rows: MemberLocation[]) => void;
  upsert: (teamId: string, row: MemberLocation) => void;
  remove: (teamId: string, userId: string) => void;
}

export const useLiveLocations = create<LiveLocations>((set) => ({
  byTeam: {},
  replace: (teamId, rows) =>
    set((s) => ({
      byTeam: { ...s.byTeam, [teamId]: Object.fromEntries(rows.map((r) => [r.user_id, r])) },
    })),
  upsert: (teamId, row) =>
    set((s) => ({ byTeam: { ...s.byTeam, [teamId]: { ...s.byTeam[teamId], [row.user_id]: row } } })),
  remove: (teamId, userId) =>
    set((s) => {
      const next = { ...s.byTeam[teamId] };
      delete next[userId];
      return { byTeam: { ...s.byTeam, [teamId]: next } };
    }),
}));

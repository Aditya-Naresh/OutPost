import { create } from 'zustand';

interface SyncStatusState {
  online: boolean;
  syncing: boolean;
  pendingCount: number;
  lastSyncedAt: string | null;
  lastError: string | null;
}

export const useSyncStatus = create<SyncStatusState>(() => ({
  online: true,
  syncing: false,
  pendingCount: 0,
  lastSyncedAt: null,
  lastError: null,
}));

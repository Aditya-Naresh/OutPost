import { create } from 'zustand';

import { ApiError, onSessionExpired } from '@/api/client';
import { api } from '@/api/endpoints';
import type { User } from '@/api/types';
import { wipeLocalData } from '@/db/database';

import { clearTokens, loadTokens, saveTokens } from './tokenStore';

type Status = 'loading' | 'signedOut' | 'signedIn';

interface SessionState {
  status: Status;
  user: User | null;
  bootstrap: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName: string) => Promise<void>;
  signOut: () => Promise<void>;
}

export const useSession = create<SessionState>((set, get) => ({
  status: 'loading',
  user: null,

  bootstrap: async () => {
    const tokens = await loadTokens();
    if (!tokens) {
      set({ status: 'signedOut', user: null });
      return;
    }
    try {
      set({ status: 'signedIn', user: await api.me() });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        set({ status: 'signedOut', user: null });
      } else {
        // Offline at launch: stay signed in and work from local data.
        set({ status: 'signedIn' });
      }
    }
  },

  signIn: async (email, password) => {
    await saveTokens(await api.login(email, password));
    set({ status: 'signedIn', user: await api.me() });
  },

  register: async (email, password, displayName) => {
    await api.register(email, password, displayName);
    await get().signIn(email, password);
  },

  signOut: async () => {
    const tokens = await loadTokens();
    if (tokens) {
      await api.logout(tokens.refresh).catch(() => undefined);
    }
    await clearTokens();
    await wipeLocalData();
    set({ status: 'signedOut', user: null });
  },
}));

onSessionExpired(() => useSession.setState({ status: 'signedOut', user: null }));

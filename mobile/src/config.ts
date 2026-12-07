/**
 * Backend location. Set EXPO_PUBLIC_API_URL when starting Expo, for example
 *   EXPO_PUBLIC_API_URL=http://192.168.1.20:8000 npx expo start
 * A phone cannot reach "localhost" on your laptop, so use the laptop's LAN address
 * for local demos, or the Render URL for the hosted demo.
 */
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

export const WS_URL = `${API_URL.replace(/^http/, 'ws')}/ws/`;

export const SYNC = {
  /** Server rejects batches larger than this. */
  maxBatch: 50,
  /** Periodic sync while online, in addition to event-driven syncs. */
  intervalMs: 30_000,
  backoffBaseMs: 1_000,
  backoffCapMs: 60_000,
} as const;

export const LOCATION = {
  /** Server accepts one update per 5 seconds per user per team. */
  minIntervalMs: 5_000,
  distanceIntervalM: 10,
} as const;

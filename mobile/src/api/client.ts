import { clearTokens, loadTokens, saveTokens } from '@/auth/tokenStore';
import { API_URL } from '@/config';

import type { TokenPair } from './types';

/** Error from the server's { error: { code, message, details } } envelope. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

/** The request never reached the server (offline, DNS, timeout). Safe to retry. */
export class NetworkError extends Error {}

type Listener = () => void;
const sessionExpiredListeners = new Set<Listener>();

/** Called when refresh fails: the user must sign in again. */
export function onSessionExpired(listener: Listener): () => void {
  sessionExpiredListeners.add(listener);
  return () => sessionExpiredListeners.delete(listener);
}

interface RequestOptions {
  body?: unknown;
  auth?: boolean;
  timeoutMs?: number;
}

async function rawFetch(method: string, path: string, opts: RequestOptions, access?: string) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), opts.timeoutMs ?? 15_000);
  try {
    return await fetch(`${API_URL}/api/v1/${path}`, {
      method,
      headers: {
        Accept: 'application/json',
        ...(opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(access ? { Authorization: `Bearer ${access}` } : {}),
      },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    throw new NetworkError(err instanceof Error ? err.message : 'Network request failed');
  } finally {
    clearTimeout(timer);
  }
}

async function parse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  const body = text ? JSON.parse(text) : undefined;
  if (!response.ok) {
    const err = body?.error ?? {};
    throw new ApiError(
      response.status,
      err.code ?? 'HTTP_ERROR',
      err.message ?? `Request failed (${response.status})`,
      err.details ?? {},
    );
  }
  return body as T;
}

// Refresh tokens rotate and reuse revokes every session, so concurrent 401s must
// share one refresh call rather than each spending the same refresh token.
let refreshing: Promise<TokenPair | null> | null = null;

async function refreshTokens(): Promise<TokenPair | null> {
  if (!refreshing) {
    refreshing = (async () => {
      const current = await loadTokens();
      if (!current) return null;
      try {
        const response = await rawFetch('POST', 'auth/token/refresh', {
          body: { refresh: current.refresh },
          auth: false,
        });
        const pair = await parse<TokenPair>(response);
        await saveTokens(pair);
        return pair;
      } catch (err) {
        if (err instanceof ApiError) {
          await clearTokens();
          sessionExpiredListeners.forEach((l) => l());
          return null;
        }
        throw err; // offline: keep tokens, try again later
      }
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const auth = opts.auth ?? true;
  const tokens = auth ? await loadTokens() : null;
  let response = await rawFetch(method, path, opts, tokens?.access);
  if (auth && response.status === 401) {
    const pair = await refreshTokens();
    if (!pair) throw new ApiError(401, 'UNAUTHORIZED', 'Please sign in again.');
    response = await rawFetch(method, path, opts, pair.access);
  }
  return parse<T>(response);
}

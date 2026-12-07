import * as SecureStore from 'expo-secure-store';

import type { TokenPair } from '@/api/types';

// Keychain (iOS) / Keystore (Android). Never AsyncStorage or SQLite.
const ACCESS = 'outpost.access';
const REFRESH = 'outpost.refresh';

let cache: TokenPair | null = null;

export async function loadTokens(): Promise<TokenPair | null> {
  if (cache) return cache;
  const [access, refresh] = await Promise.all([
    SecureStore.getItemAsync(ACCESS),
    SecureStore.getItemAsync(REFRESH),
  ]);
  cache = access && refresh ? { access, refresh } : null;
  return cache;
}

export async function saveTokens(pair: TokenPair): Promise<void> {
  cache = pair;
  await Promise.all([
    SecureStore.setItemAsync(ACCESS, pair.access),
    SecureStore.setItemAsync(REFRESH, pair.refresh),
  ]);
}

export async function clearTokens(): Promise<void> {
  cache = null;
  await Promise.all([SecureStore.deleteItemAsync(ACCESS), SecureStore.deleteItemAsync(REFRESH)]);
}

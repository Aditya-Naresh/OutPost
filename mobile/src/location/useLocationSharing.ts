/**
 * Foreground location sharing for one team.
 * Sends at most one update per 5 seconds (the server rejects faster ones with 429).
 */
import * as Location from 'expo-location';
import { useEffect, useRef, useState } from 'react';

import { api } from '@/api/endpoints';
import { LOCATION } from '@/config';
import { createThrottle } from '@/sync/logic';

export type PermissionState = 'unknown' | 'granted' | 'denied';

export function useLocationSharing(teamId: string, enabled: boolean) {
  const [permission, setPermission] = useState<PermissionState>('unknown');
  const [lastSentAt, setLastSentAt] = useState<string | null>(null);
  const throttle = useRef(createThrottle(LOCATION.minIntervalMs));

  useEffect(() => {
    if (!enabled) return;
    let subscription: Location.LocationSubscription | null = null;
    let cancelled = false;

    (async () => {
      const { status } = await Location.requestForegroundPermissionsAsync();
      if (cancelled) return;
      if (status !== 'granted') {
        setPermission('denied');
        return;
      }
      setPermission('granted');
      subscription = await Location.watchPositionAsync(
        {
          accuracy: Location.Accuracy.Balanced,
          timeInterval: LOCATION.minIntervalMs,
          distanceInterval: LOCATION.distanceIntervalM,
        },
        (position) => {
          if (!throttle.current()) return;
          api
            .postLocation(teamId, {
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
              accuracy_m: position.coords.accuracy ?? null,
              device_recorded_at: new Date(position.timestamp).toISOString(),
            })
            .then((row) => setLastSentAt(row.last_seen_at))
            // 429 is the server's own limit and the next fix goes through; offline fixes are
            // dropped because only the latest position matters.
            .catch(() => undefined);
        },
      );
      if (cancelled) subscription.remove();
    })();

    return () => {
      cancelled = true;
      subscription?.remove();
    };
  }, [teamId, enabled]);

  return { permission, lastSentAt };
}

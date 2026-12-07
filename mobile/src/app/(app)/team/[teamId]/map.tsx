import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo } from 'react';
import { Linking, StyleSheet, Switch, Text, View } from 'react-native';
import MapView, { Marker } from 'react-native-maps';

import { api } from '@/api/endpoints';
import { useSession } from '@/auth/session';
import { useTeam } from '@/hooks/local';
import { useLocationSharing } from '@/location/useLocationSharing';
import { useLiveLocations } from '@/realtime/locationStore';
import { Button, styles } from '@/ui/components';
import { colors, space } from '@/ui/theme';

function ago(iso: string): string {
  const seconds = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  return `${Math.round(seconds / 3600)} h ago`;
}

export default function TeamMap() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const me = useSession((s) => s.user);
  const queryClient = useQueryClient();
  const team = useTeam(teamId);
  const sharing = team.data?.members.find((m) => m.user_id === me?.id)?.location_sharing ?? false;
  const { permission, lastSentAt } = useLocationSharing(teamId, sharing);

  const initial = useQuery({ queryKey: ['locations', teamId], queryFn: () => api.locations(teamId) });
  const replace = useLiveLocations((s) => s.replace);
  useEffect(() => {
    if (initial.data) replace(teamId, initial.data.results);
  }, [initial.data, replace, teamId]);
  const byUser = useLiveLocations((s) => s.byTeam[teamId]);
  const locations = useMemo(() => Object.values(byUser ?? {}), [byUser]);

  const toggle = useMutation({
    mutationFn: (enabled: boolean) => api.setLocationSharing(teamId, enabled),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['team', teamId] });
      void queryClient.invalidateQueries({ queryKey: ['locations', teamId] });
    },
  });

  const first = locations[0];
  return (
    <View style={{ flex: 1 }}>
      <MapView
        style={StyleSheet.absoluteFill}
        initialRegion={
          first
            ? { latitude: first.latitude, longitude: first.longitude, latitudeDelta: 0.05, longitudeDelta: 0.05 }
            : undefined
        }
        showsUserLocation={sharing && permission === 'granted'}
      >
        {locations.map((loc) => (
          <Marker
            key={loc.user_id}
            coordinate={{ latitude: loc.latitude, longitude: loc.longitude }}
            title={loc.display_name}
            description={`Last seen ${ago(loc.last_seen_at)}`}
          />
        ))}
      </MapView>

      <View style={local.panel}>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <Text style={{ fontWeight: '600' }}>
            {sharing ? 'Sharing your location' : 'Location sharing is off'}
          </Text>
          <Switch
            value={sharing}
            onValueChange={(v) => toggle.mutate(v)}
            disabled={toggle.isPending || !team.data}
            accessibilityLabel="Share my location with this team"
          />
        </View>
        {sharing && lastSentAt ? <Text style={styles.subtle}>Last sent {ago(lastSentAt)}</Text> : null}
        {sharing && permission === 'denied' ? (
          <View style={{ gap: space(2) }}>
            <Text style={{ color: colors.danger }}>
              Outpost needs location permission to share your position. You can still see teammates.
            </Text>
            <Button title="Open settings" kind="secondary" onPress={() => void Linking.openSettings()} />
          </View>
        ) : null}
        {locations.length === 0 ? (
          <Text style={styles.subtle}>No teammates are sharing their location right now.</Text>
        ) : (
          <Text style={styles.subtle}>
            {locations.map((l) => `${l.display_name} · ${ago(l.last_seen_at)}`).join('\n')}
          </Text>
        )}
      </View>
    </View>
  );
}

const local = StyleSheet.create({
  panel: {
    position: 'absolute',
    left: space(3),
    right: space(3),
    bottom: space(3),
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: space(4),
    gap: space(2),
    borderWidth: 1,
    borderColor: colors.border,
  },
});

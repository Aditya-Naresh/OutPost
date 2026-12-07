import { Tabs, useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';

import { useTeam } from '@/hooks/local';
import { realtime } from '@/realtime/socket';
import { SyncBadge } from '@/ui/components';

export default function TeamTabs() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const team = useTeam(teamId);

  useEffect(() => {
    realtime.subscribe(teamId);
  }, [teamId]);

  return (
    <Tabs screenOptions={{ headerRight: () => <SyncBadge />, headerTitle: team.data?.name ?? 'Team' }}>
      <Tabs.Screen name="index" options={{ title: 'Tasks' }} />
      <Tabs.Screen name="map" options={{ title: 'Map' }} />
      <Tabs.Screen name="members" options={{ title: 'Members' }} />
      <Tabs.Screen name="activity" options={{ title: 'Activity' }} />
    </Tabs>
  );
}

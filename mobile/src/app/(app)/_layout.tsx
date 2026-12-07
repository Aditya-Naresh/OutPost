import { Stack } from 'expo-router';
import { useEffect } from 'react';

import { registerForPush, useNotificationDeepLinks } from '@/notifications/push';
import { realtime } from '@/realtime/socket';
import { syncEngine } from '@/sync/engine';
import { SyncBadge } from '@/ui/components';

export default function AppLayout() {
  useEffect(() => {
    syncEngine.start();
    realtime.start();
    void registerForPush();
    return () => {
      realtime.stop();
      syncEngine.stop();
    };
  }, []);

  useNotificationDeepLinks(true);

  return (
    <Stack screenOptions={{ headerRight: () => <SyncBadge /> }}>
      <Stack.Screen name="index" options={{ title: 'Teams' }} />
      <Stack.Screen name="team/[teamId]" options={{ headerShown: false }} />
      <Stack.Screen name="task/[taskId]" options={{ title: 'Task' }} />
      <Stack.Screen name="new-task" options={{ title: 'New task', presentation: 'modal' }} />
    </Stack>
  );
}

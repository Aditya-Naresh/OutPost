import { router, useLocalSearchParams } from 'expo-router';
import { FlatList, Text, View } from 'react-native';

import { useLocalTasks, useTeam } from '@/hooks/local';
import { syncEngine } from '@/sync/engine';
import { useSyncStatus } from '@/sync/store';
import { Button, Card, EmptyState, Screen, StateMarker, styles } from '@/ui/components';
import { PRIORITY_LABEL, STATUS_LABEL, space } from '@/ui/theme';

export default function TeamTasks() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const tasks = useLocalTasks(teamId);
  const team = useTeam(teamId);
  const syncing = useSyncStatus((s) => s.syncing);
  const names = Object.fromEntries((team.data?.members ?? []).map((m) => [m.user_id, m.display_name]));

  return (
    <Screen>
      <FlatList
        data={tasks}
        keyExtractor={(t) => t.id}
        contentContainerStyle={{ gap: space(2), flexGrow: 1 }}
        refreshing={syncing}
        onRefresh={() => void syncEngine.requestSync()}
        ListEmptyComponent={
          <EmptyState
            title="No tasks yet"
            body="Tap “New task” to add the first one. You can create and edit tasks offline; they sync when you reconnect."
          />
        }
        renderItem={({ item }) => (
          <Card onPress={() => router.push(`/task/${item.id}`)}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space(2) }}>
              <Text style={{ fontSize: 16, fontWeight: '600', flex: 1 }}>{item.title}</Text>
              <StateMarker state={item.sync_state} />
            </View>
            <Text style={styles.subtle}>
              {STATUS_LABEL[item.status]} · {PRIORITY_LABEL[item.priority]}
              {item.assignee_id ? ` · ${names[item.assignee_id] ?? 'Assigned'}` : ' · Unassigned'}
            </Text>
          </Card>
        )}
      />
      <Button title="New task" onPress={() => router.push({ pathname: '/new-task', params: { teamId } })} />
    </Screen>
  );
}

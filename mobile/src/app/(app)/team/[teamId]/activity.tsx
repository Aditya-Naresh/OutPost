import { useInfiniteQuery } from '@tanstack/react-query';
import { router, useLocalSearchParams } from 'expo-router';
import { FlatList, Text } from 'react-native';

import { api } from '@/api/endpoints';
import type { ActivityItem } from '@/api/types';
import { Card, EmptyState, Screen, styles } from '@/ui/components';
import { PRIORITY_LABEL, STATUS_LABEL, space } from '@/ui/theme';

function describe(item: ActivityItem): string {
  switch (item.field) {
    case 'title':
      return `renamed to “${String(item.value)}”`;
    case 'status':
      return `set status to ${STATUS_LABEL[String(item.value)] ?? item.value}`;
    case 'priority':
      return `set priority to ${PRIORITY_LABEL[String(item.value)] ?? item.value}`;
    case 'assignee_id':
      return item.value ? 'changed the assignee' : 'unassigned the task';
    case 'deleted_at':
      return 'deleted the task';
    default:
      return `changed ${item.field}`;
  }
}

export default function Activity() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const feed = useInfiniteQuery({
    queryKey: ['activity', teamId],
    queryFn: ({ pageParam }) => api.activity(teamId, pageParam ?? undefined),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const items = feed.data?.pages.flatMap((p) => p.results) ?? [];

  return (
    <Screen>
      <FlatList
        data={items}
        keyExtractor={(i) => String(i.team_seq)}
        contentContainerStyle={{ gap: space(2) }}
        refreshing={feed.isRefetching}
        onRefresh={() => feed.refetch()}
        onEndReached={() => feed.hasNextPage && !feed.isFetchingNextPage && feed.fetchNextPage()}
        ListEmptyComponent={
          feed.isLoading ? undefined : (
            <EmptyState title="No activity yet" body={feed.isError ? 'Activity needs a connection.' : 'Changes to tasks appear here.'} />
          )
        }
        renderItem={({ item }) => (
          <Card onPress={() => router.push(`/task/${item.task_id}`)}>
            <Text>
              <Text style={{ fontWeight: '600' }}>{item.changed_by.display_name}</Text> {describe(item)}
            </Text>
            <Text style={styles.subtle}>
              {item.task_title} · {new Date(item.committed_at).toLocaleString()}
            </Text>
          </Card>
        )}
      />
    </Screen>
  );
}

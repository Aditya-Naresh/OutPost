import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Alert, FlatList, Share, Text, View } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import { useSession } from '@/auth/session';
import { useTeam } from '@/hooks/local';
import { Button, Card, EmptyState, ErrorText, Screen, styles } from '@/ui/components';
import { space } from '@/ui/theme';

export default function Members() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const me = useSession((s) => s.user);
  const team = useTeam(teamId);
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const isOwner = team.data?.my_role === 'owner';

  const invite = useMutation({
    mutationFn: () => api.createInvitation(teamId),
    onSuccess: async ({ token, expires_at }) => {
      await Share.share({
        message: `Join my Outpost team "${team.data?.name}". Paste this invitation token in the app: ${token}\n(Expires ${new Date(expires_at).toLocaleString()}, single use.)`,
      });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'You appear to be offline.'),
  });

  const remove = useMutation({
    mutationFn: (userId: string) => api.removeMember(teamId, userId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['team', teamId] }),
    onError: (err) =>
      setError(
        err instanceof ApiError && err.code === 'LAST_OWNER'
          ? 'A team needs at least one owner.'
          : err instanceof Error
            ? err.message
            : 'Could not remove member.',
      ),
  });

  const confirmRemove = (userId: string, name: string) =>
    Alert.alert('Remove member', `Remove ${name} from this team?`, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Remove', style: 'destructive', onPress: () => remove.mutate(userId) },
    ]);

  const members = team.data?.members ?? [];
  return (
    <Screen>
      <FlatList
        data={members}
        keyExtractor={(m) => m.user_id}
        contentContainerStyle={{ gap: space(2) }}
        ListEmptyComponent={team.isLoading ? undefined : <EmptyState title="No members" body="Invite your crew to get started." />}
        ListFooterComponent={
          isOwner && members.length <= 1 ? (
            <EmptyState title="Just you so far" body="Invite teammates to share tasks and see each other on the map." />
          ) : undefined
        }
        renderItem={({ item }) => (
          <Card>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <View>
                <Text style={{ fontSize: 16, fontWeight: '600' }}>
                  {item.display_name}
                  {item.user_id === me?.id ? ' (you)' : ''}
                </Text>
                <Text style={styles.subtle}>
                  {item.role === 'owner' ? 'Owner' : 'Member'}
                  {item.location_sharing ? ' · sharing location' : ''}
                </Text>
              </View>
              {isOwner && item.user_id !== me?.id ? (
                <Button title="Remove" kind="secondary" onPress={() => confirmRemove(item.user_id, item.display_name)} />
              ) : null}
            </View>
          </Card>
        )}
      />
      <ErrorText>{error}</ErrorText>
      {isOwner ? <Button title="Invite a member" onPress={() => invite.mutate()} busy={invite.isPending} /> : null}
    </Screen>
  );
}

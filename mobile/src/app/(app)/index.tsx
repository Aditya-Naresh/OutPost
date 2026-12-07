import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Text, View } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import { useSession } from '@/auth/session';
import { syncEngine } from '@/sync/engine';
import { Button, Card, EmptyState, ErrorText, Field, Screen, styles } from '@/ui/components';
import { space } from '@/ui/theme';

export default function Teams() {
  const queryClient = useQueryClient();
  const user = useSession((s) => s.user);
  const signOut = useSession((s) => s.signOut);
  const teams = useQuery({ queryKey: ['teams'], queryFn: () => api.teams() });
  const [name, setName] = useState('');
  const [invite, setInvite] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (teams.data) void syncEngine.trackTeams(teams.data.results.map((t) => t.id));
  }, [teams.data]);

  const onError = (err: unknown) =>
    setError(
      err instanceof ApiError
        ? err.code === 'INVITATION_INVALID'
          ? 'That invitation is invalid, expired or already used.'
          : err.code === 'ALREADY_MEMBER'
            ? 'You are already in that team.'
            : err.message
        : 'You appear to be offline. Teams can be created and joined once you reconnect.',
    );

  const create = useMutation({
    mutationFn: () => api.createTeam(name.trim()),
    onSuccess: (team) => {
      setName('');
      void queryClient.invalidateQueries({ queryKey: ['teams'] });
      router.push(`/team/${team.id}`);
    },
    onError,
  });

  const join = useMutation({
    mutationFn: () => api.acceptInvitation(invite.trim()),
    onSuccess: (team) => {
      setInvite('');
      void queryClient.invalidateQueries({ queryKey: ['teams'] });
      router.push(`/team/${team.id}`);
    },
    onError,
  });

  return (
    <Screen>
      <Text style={styles.subtle}>Signed in as {user?.display_name ?? '…'}</Text>
      <FlatList
        data={teams.data?.results ?? []}
        keyExtractor={(t) => t.id}
        contentContainerStyle={{ gap: space(2) }}
        refreshing={teams.isFetching}
        onRefresh={() => teams.refetch()}
        ListEmptyComponent={
          teams.isLoading ? undefined : (
            <EmptyState
              title="No teams yet"
              body="Create a team for your crew, or paste an invitation token from a teammate."
            />
          )
        }
        renderItem={({ item }) => (
          <Card onPress={() => router.push(`/team/${item.id}`)}>
            <Text style={{ fontSize: 17, fontWeight: '600' }}>{item.name}</Text>
            <Text style={styles.subtle}>{item.my_role === 'owner' ? 'Owner' : 'Member'}</Text>
          </Card>
        )}
      />
      <View style={{ gap: space(2) }}>
        <Field label="New team name" value={name} onChangeText={setName} />
        <Button title="Create team" onPress={() => create.mutate()} busy={create.isPending} disabled={!name.trim()} />
        <Field label="Invitation token" value={invite} onChangeText={setInvite} autoCapitalize="none" />
        <Button title="Join team" kind="secondary" onPress={() => join.mutate()} busy={join.isPending} disabled={!invite.trim()} />
        <ErrorText>{error}</ErrorText>
        <Button title="Sign out" kind="secondary" onPress={() => void signOut()} />
      </View>
    </Screen>
  );
}

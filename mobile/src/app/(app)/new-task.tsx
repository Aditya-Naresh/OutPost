import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ScrollView, Text } from 'react-native';

import { TASK_PRIORITIES, TASK_STATUSES, type TaskPriority, type TaskStatus } from '@/api/types';
import { useTeam } from '@/hooks/local';
import { createTask } from '@/sync/taskActions';
import { Button, Chips, Field, Screen, styles } from '@/ui/components';
import { PRIORITY_LABEL, STATUS_LABEL, space } from '@/ui/theme';

export default function NewTask() {
  const { teamId } = useLocalSearchParams<{ teamId: string }>();
  const team = useTeam(teamId);
  const [title, setTitle] = useState('');
  const [status, setStatus] = useState<TaskStatus>('todo');
  const [priority, setPriority] = useState<TaskPriority>('medium');
  const [assignee, setAssignee] = useState<string | null>(null);
  const members = team.data?.members ?? [];

  const save = async () => {
    await createTask(teamId, { title, status, priority, assignee_id: assignee });
    router.back();
  };

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ gap: space(4) }}>
        <Field label="Title" value={title} onChangeText={setTitle} maxLength={200} autoFocus />
        <Text style={styles.subtle}>Status</Text>
        <Chips options={TASK_STATUSES} value={status} onChange={setStatus} labels={STATUS_LABEL} />
        <Text style={styles.subtle}>Priority</Text>
        <Chips options={TASK_PRIORITIES} value={priority} onChange={setPriority} labels={PRIORITY_LABEL} />
        <Text style={styles.subtle}>Assignee</Text>
        <Chips
          options={['none', ...members.map((m) => m.user_id)]}
          value={assignee ?? 'none'}
          onChange={(v) => setAssignee(v === 'none' ? null : v)}
          labels={{ none: 'Unassigned', ...Object.fromEntries(members.map((m) => [m.user_id, m.display_name])) }}
        />
        <Button title="Create task" onPress={save} disabled={!title.trim()} />
        <Text style={styles.subtle}>Saved on this phone first and synced when you are online.</Text>
      </ScrollView>
    </Screen>
  );
}

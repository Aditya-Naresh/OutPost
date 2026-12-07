import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, ScrollView, Text, TextInput, View } from 'react-native';

import {
  TASK_PRIORITIES,
  TASK_STATUSES,
  type EditableField,
  type TaskPriority,
  type TaskStatus,
} from '@/api/types';
import type { LocalConflict } from '@/db/repos';
import { useLocalTask, useTeam } from '@/hooks/local';
import { deleteTask, discardFailedTask, resolveConflict, updateTask } from '@/sync/taskActions';
import { Button, Card, Chips, EmptyState, Field, Screen, StateMarker, styles } from '@/ui/components';
import { colors, PRIORITY_LABEL, STATUS_LABEL, space } from '@/ui/theme';

const FIELD_LABEL: Record<EditableField, string> = {
  title: 'Title',
  status: 'Status',
  priority: 'Priority',
  assignee_id: 'Assignee',
};

function ConflictPanel({
  conflict,
  display,
}: {
  conflict: LocalConflict;
  display: (field: EditableField, value: string | null) => string;
}) {
  const [merged, setMerged] = useState(conflict.local_value ?? '');
  const field = conflict.field;
  return (
    <Card>
      <Text style={{ fontWeight: '700', color: colors.conflict }}>
        {FIELD_LABEL[field]} was changed by a teammate
      </Text>
      <Text>Yours: {display(field, conflict.local_value)}</Text>
      <Text>
        Server (version {conflict.server_version}): {display(field, conflict.server_value)}
      </Text>
      <View style={{ flexDirection: 'row', gap: space(2), marginTop: space(2) }}>
        <View style={{ flex: 1 }}>
          <Button title="Keep mine" kind="secondary" onPress={() => void resolveConflict(conflict.task_id, field, { use: 'local' })} />
        </View>
        <View style={{ flex: 1 }}>
          <Button title="Use theirs" onPress={() => void resolveConflict(conflict.task_id, field, { use: 'server' })} />
        </View>
      </View>
      {field === 'title' ? (
        <View style={{ gap: space(2), marginTop: space(2) }}>
          <TextInput style={styles.input} value={merged} onChangeText={setMerged} />
          <Button
            title="Use merged text"
            kind="secondary"
            disabled={!merged.trim()}
            onPress={() => void resolveConflict(conflict.task_id, field, { use: 'custom', value: merged.trim() })}
          />
        </View>
      ) : null}
    </Card>
  );
}

export default function TaskDetail() {
  const { taskId } = useLocalSearchParams<{ taskId: string }>();
  const { task, conflicts, pendingOps } = useLocalTask(taskId);
  const team = useTeam(task?.team_id ?? '');
  const [title, setTitle] = useState('');

  useEffect(() => {
    if (task) setTitle(task.title);
  }, [task?.title]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!task || task.deleted_at) {
    return (
      <Screen>
        <EmptyState
          title={task?.deleted_at ? 'Task deleted' : 'Task not on this phone yet'}
          body={task?.deleted_at ? 'This task was deleted.' : 'It will appear after the next sync.'}
          action={<Button title="Back" kind="secondary" onPress={() => router.back()} />}
        />
      </Screen>
    );
  }

  const members = team.data?.members ?? [];
  const names: Record<string, string> = Object.fromEntries(members.map((m) => [m.user_id, m.display_name]));
  const display = (field: EditableField, value: string | null) => {
    if (value === null) return field === 'assignee_id' ? 'Unassigned' : '—';
    if (field === 'status') return STATUS_LABEL[value] ?? value;
    if (field === 'priority') return PRIORITY_LABEL[value] ?? value;
    if (field === 'assignee_id') return names[value] ?? 'Someone';
    return value;
  };

  const confirmDelete = () =>
    Alert.alert('Delete task', 'Delete this task for the whole team?', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          await deleteTask(task.id);
          router.back();
        },
      },
    ]);

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ gap: space(4) }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
          <Text style={styles.subtle}>
            Version {task.server_version || 'not yet synced'}
            {pendingOps ? ` · ${pendingOps} pending change${pendingOps > 1 ? 's' : ''}` : ''}
          </Text>
          <StateMarker state={task.sync_state} />
        </View>

        {task.sync_state === 'error' ? (
          <Card>
            <Text style={{ color: colors.danger, fontWeight: '600' }}>
              The server refused a change ({task.error_code}).
            </Text>
            {task.server_version === 0 ? (
              <Button title="Discard this task" kind="danger" onPress={() => void discardFailedTask(task.id).then(() => router.back())} />
            ) : null}
          </Card>
        ) : null}

        {conflicts.map((c) => (
          <ConflictPanel key={c.field} conflict={c} display={display} />
        ))}

        <Field label="Title" value={title} onChangeText={setTitle} maxLength={200} />
        <Button
          title="Save title"
          kind="secondary"
          disabled={!title.trim() || title.trim() === task.title}
          onPress={() => void updateTask(task.id, { title: title.trim() })}
        />

        <Text style={styles.subtle}>Status</Text>
        <Chips
          options={TASK_STATUSES}
          value={task.status}
          onChange={(v: TaskStatus) => v !== task.status && void updateTask(task.id, { status: v })}
          labels={STATUS_LABEL}
        />

        <Text style={styles.subtle}>Priority</Text>
        <Chips
          options={TASK_PRIORITIES}
          value={task.priority}
          onChange={(v: TaskPriority) => v !== task.priority && void updateTask(task.id, { priority: v })}
          labels={PRIORITY_LABEL}
        />

        <Text style={styles.subtle}>Assignee</Text>
        <Chips
          options={['none', ...members.map((m) => m.user_id)]}
          value={task.assignee_id ?? 'none'}
          onChange={(v) => {
            const next = v === 'none' ? null : v;
            if (next !== task.assignee_id) void updateTask(task.id, { assignee_id: next });
          }}
          labels={{ none: 'Unassigned', ...names }}
        />

        <Button title="Delete task" kind="danger" onPress={confirmDelete} />
      </ScrollView>
    </Screen>
  );
}

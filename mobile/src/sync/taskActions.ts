/**
 * Local-first task writes. Each change is written to SQLite and queued in the outbox in
 * one transaction, then the engine pushes it when online. Nothing here waits on the network.
 */
import * as Crypto from 'expo-crypto';

import type { EditableField, TaskPatch, TaskSnapshot } from '@/api/types';
import { getDb, notifyLocalChange } from '@/db/database';
import { conflictsRepo, outboxRepo, tasksRepo } from '@/db/repos';

import { syncEngine } from './engine';
import { baseVersionFor, deriveState } from './logic';

export async function createTask(
  teamId: string,
  fields: Pick<TaskSnapshot, 'title'> & Partial<Pick<TaskSnapshot, 'status' | 'priority' | 'assignee_id'>>,
): Promise<string> {
  const db = await getDb();
  const id = Crypto.randomUUID();
  const now = new Date().toISOString();
  const patch: TaskPatch = {
    title: fields.title.trim(),
    status: fields.status ?? 'todo',
    priority: fields.priority ?? 'medium',
    assignee_id: fields.assignee_id ?? null,
  };
  await db.withTransactionAsync(async () => {
    await tasksRepo.put(db, {
      id,
      team_id: teamId,
      title: patch.title!,
      status: patch.status!,
      priority: patch.priority!,
      assignee_id: patch.assignee_id ?? null,
      server_version: 0,
      created_at: now,
      updated_at: now,
      deleted_at: null,
      sync_state: 'pending',
      error_code: null,
    });
    await outboxRepo.enqueue(db, {
      op_id: Crypto.randomUUID(),
      team_id: teamId,
      entity_type: 'task',
      entity_id: id,
      op_type: 'create',
      base_version: 0,
      patch,
    });
  });
  notifyLocalChange();
  syncEngine.requestSync();
  return id;
}

export async function updateTask(taskId: string, patch: TaskPatch): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    const task = await tasksRepo.get(db, taskId);
    if (!task || task.deleted_at) return;
    await tasksRepo.put(db, {
      ...task,
      ...patch,
      updated_at: new Date().toISOString(),
      sync_state: task.sync_state === 'conflict' ? 'conflict' : 'pending',
    });
    await outboxRepo.enqueue(db, {
      op_id: Crypto.randomUUID(),
      team_id: task.team_id,
      entity_type: 'task',
      entity_id: taskId,
      op_type: 'update',
      base_version: baseVersionFor(task),
      patch,
    });
  });
  notifyLocalChange();
  syncEngine.requestSync();
}

export async function deleteTask(taskId: string): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    const task = await tasksRepo.get(db, taskId);
    if (!task || task.deleted_at) return;
    await tasksRepo.put(db, { ...task, deleted_at: new Date().toISOString(), sync_state: 'pending' });
    await outboxRepo.enqueue(db, {
      op_id: Crypto.randomUUID(),
      team_id: task.team_id,
      entity_type: 'task',
      entity_id: taskId,
      op_type: 'delete',
      base_version: baseVersionFor(task),
      patch: {},
    });
  });
  notifyLocalChange();
  syncEngine.requestSync();
}

/**
 * Resolve one field conflict.
 *  - 'server': accept the teammate's value; nothing is sent.
 *  - 'local' or a custom (merged) value: send it as a new edit based on the server version
 *    the conflict reported, so the server sees it as a deliberate overwrite.
 */
export async function resolveConflict(
  taskId: string,
  field: EditableField,
  choice: { use: 'server' } | { use: 'local' } | { use: 'custom'; value: string | null },
): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    const task = await tasksRepo.get(db, taskId);
    const conflict = (await conflictsRepo.forTask(db, taskId)).find((c) => c.field === field);
    if (!task || !conflict) return;
    const value =
      choice.use === 'server'
        ? conflict.server_value
        : choice.use === 'local'
          ? conflict.local_value
          : choice.value;

    await conflictsRepo.remove(db, taskId, field);
    if (choice.use !== 'server') {
      await outboxRepo.enqueue(db, {
        op_id: Crypto.randomUUID(),
        team_id: task.team_id,
        entity_type: 'task',
        entity_id: taskId,
        op_type: 'update',
        base_version: Math.max(conflict.server_version, task.server_version),
        patch: { [field]: value } as TaskPatch,
      });
    }
    const remaining = await conflictsRepo.forTask(db, taskId);
    const pending = await outboxRepo.forTask(db, taskId);
    await tasksRepo.put(db, {
      ...task,
      [field]: value,
      sync_state: deriveState({ hasPendingOps: pending.length > 0, hasConflicts: remaining.length > 0 }),
    });
  });
  notifyLocalChange();
  syncEngine.requestSync();
}

/** Drop a task whose create was rejected (for example a validation error). */
export async function discardFailedTask(taskId: string): Promise<void> {
  const db = await getDb();
  await db.withTransactionAsync(async () => {
    await outboxRepo.removeForTask(db, taskId);
    await conflictsRepo.removeForTask(db, taskId);
    await tasksRepo.remove(db, taskId);
  });
  notifyLocalChange();
}

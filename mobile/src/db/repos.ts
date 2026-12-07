/**
 * Local repositories over SQLite. Screens read from here first; the network is only
 * used by the sync engine.
 */
import type { EditableField, OpType, SyncOperation, TaskPatch, TaskSnapshot } from '@/api/types';

import type { Db } from './database';

export type SyncState = 'synced' | 'pending' | 'conflict' | 'error';

export interface LocalTask {
  id: string;
  team_id: string;
  title: string;
  status: TaskSnapshot['status'];
  priority: TaskSnapshot['priority'];
  assignee_id: string | null;
  server_version: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  sync_state: SyncState;
  error_code: string | null;
}

export interface PendingOp {
  seq: number;
  op_id: string;
  team_id: string;
  entity_id: string;
  op_type: OpType;
  base_version: number;
  patch: TaskPatch;
  attempts: number;
  next_attempt_at: number;
}

export interface LocalConflict {
  task_id: string;
  field: EditableField;
  local_value: string | null;
  server_value: string | null;
  server_version: number;
}

type PendingRow = Omit<PendingOp, 'patch'> & { patch: string };

// ---- tasks ---------------------------------------------------------------------------------

export const tasksRepo = {
  list(db: Db, teamId: string): Promise<LocalTask[]> {
    return db.getAllAsync<LocalTask>(
      'SELECT * FROM tasks WHERE team_id = ? AND deleted_at IS NULL ORDER BY created_at, id',
      [teamId],
    );
  },

  get(db: Db, id: string): Promise<LocalTask | null> {
    return db.getFirstAsync<LocalTask>('SELECT * FROM tasks WHERE id = ?', [id]);
  },

  async put(db: Db, t: LocalTask): Promise<void> {
    await db.runAsync(
      `INSERT INTO tasks (id, team_id, title, status, priority, assignee_id, server_version,
                          created_at, updated_at, deleted_at, sync_state, error_code)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
       ON CONFLICT(id) DO UPDATE SET
         team_id = excluded.team_id, title = excluded.title, status = excluded.status,
         priority = excluded.priority, assignee_id = excluded.assignee_id,
         server_version = excluded.server_version, created_at = excluded.created_at,
         updated_at = excluded.updated_at, deleted_at = excluded.deleted_at,
         sync_state = excluded.sync_state, error_code = excluded.error_code`,
      [
        t.id, t.team_id, t.title, t.status, t.priority, t.assignee_id, t.server_version,
        t.created_at, t.updated_at, t.deleted_at, t.sync_state, t.error_code,
      ],
    );
  },

  async remove(db: Db, id: string): Promise<void> {
    await db.runAsync('DELETE FROM tasks WHERE id = ?', [id]);
  },
};

// ---- outbox --------------------------------------------------------------------------------

const toOp = (row: PendingRow): PendingOp => ({ ...row, patch: JSON.parse(row.patch) });

export const outboxRepo = {
  async enqueue(db: Db, op: SyncOperation, now = Date.now()): Promise<void> {
    await db.runAsync(
      `INSERT INTO pending_ops (op_id, team_id, entity_id, op_type, base_version, patch, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
      [op.op_id, op.team_id, op.entity_id, op.op_type, op.base_version, JSON.stringify(op.patch), now],
    );
  },

  /** Oldest-first. Stops at the first op still backing off so order is preserved. */
  async due(db: Db, now: number, limit: number): Promise<PendingOp[]> {
    const rows = await db.getAllAsync<PendingRow>(
      'SELECT * FROM pending_ops ORDER BY seq LIMIT ?',
      [limit],
    );
    const ready: PendingOp[] = [];
    for (const row of rows) {
      if (row.next_attempt_at > now) break;
      ready.push(toOp(row));
    }
    return ready;
  },

  async all(db: Db): Promise<PendingOp[]> {
    return (await db.getAllAsync<PendingRow>('SELECT * FROM pending_ops ORDER BY seq')).map(toOp);
  },

  async forTask(db: Db, taskId: string): Promise<PendingOp[]> {
    return (
      await db.getAllAsync<PendingRow>('SELECT * FROM pending_ops WHERE entity_id = ? ORDER BY seq', [
        taskId,
      ])
    ).map(toOp);
  },

  async count(db: Db): Promise<number> {
    const row = await db.getFirstAsync<{ n: number }>('SELECT COUNT(*) AS n FROM pending_ops');
    return row?.n ?? 0;
  },

  async remove(db: Db, opId: string): Promise<void> {
    await db.runAsync('DELETE FROM pending_ops WHERE op_id = ?', [opId]);
  },

  async removeForTask(db: Db, taskId: string): Promise<void> {
    await db.runAsync('DELETE FROM pending_ops WHERE entity_id = ?', [taskId]);
  },

  async reschedule(db: Db, opId: string, attempts: number, nextAttemptAt: number): Promise<void> {
    await db.runAsync('UPDATE pending_ops SET attempts = ?, next_attempt_at = ? WHERE op_id = ?', [
      attempts,
      nextAttemptAt,
      opId,
    ]);
  },

  async earliestRetry(db: Db): Promise<number | null> {
    const row = await db.getFirstAsync<{ t: number | null }>(
      'SELECT MIN(next_attempt_at) AS t FROM pending_ops',
    );
    return row?.t ?? null;
  },
};

// ---- conflicts -----------------------------------------------------------------------------

export const conflictsRepo = {
  forTask(db: Db, taskId: string): Promise<LocalConflict[]> {
    return db.getAllAsync<LocalConflict>('SELECT * FROM conflicts WHERE task_id = ? ORDER BY field', [
      taskId,
    ]);
  },

  async put(db: Db, c: LocalConflict): Promise<void> {
    await db.runAsync(
      `INSERT INTO conflicts (task_id, field, local_value, server_value, server_version)
       VALUES (?, ?, ?, ?, ?)
       ON CONFLICT(task_id, field) DO UPDATE SET local_value = excluded.local_value,
         server_value = excluded.server_value, server_version = excluded.server_version`,
      [c.task_id, c.field, c.local_value, c.server_value, c.server_version],
    );
  },

  async remove(db: Db, taskId: string, field: string): Promise<void> {
    await db.runAsync('DELETE FROM conflicts WHERE task_id = ? AND field = ?', [taskId, field]);
  },

  async removeForTask(db: Db, taskId: string): Promise<void> {
    await db.runAsync('DELETE FROM conflicts WHERE task_id = ?', [taskId]);
  },
};

// ---- cursors and team cache ----------------------------------------------------------------

export const cursorRepo = {
  async get(db: Db, teamId: string): Promise<number> {
    const row = await db.getFirstAsync<{ next_seq: number }>(
      'SELECT next_seq FROM sync_cursors WHERE team_id = ?',
      [teamId],
    );
    return row?.next_seq ?? 0;
  },

  async set(db: Db, teamId: string, nextSeq: number): Promise<void> {
    await db.runAsync(
      `INSERT INTO sync_cursors (team_id, next_seq) VALUES (?, ?)
       ON CONFLICT(team_id) DO UPDATE SET next_seq = excluded.next_seq`,
      [teamId, nextSeq],
    );
  },

  async teams(db: Db): Promise<string[]> {
    return (await db.getAllAsync<{ team_id: string }>('SELECT team_id FROM sync_cursors')).map(
      (r) => r.team_id,
    );
  },
};

export const teamCacheRepo = {
  async put(db: Db, teamId: string, body: unknown): Promise<void> {
    await db.runAsync(
      `INSERT INTO team_cache (team_id, body) VALUES (?, ?)
       ON CONFLICT(team_id) DO UPDATE SET body = excluded.body`,
      [teamId, JSON.stringify(body)],
    );
  },

  async get<T>(db: Db, teamId: string): Promise<T | null> {
    const row = await db.getFirstAsync<{ body: string }>('SELECT body FROM team_cache WHERE team_id = ?', [
      teamId,
    ]);
    return row ? (JSON.parse(row.body) as T) : null;
  },
};

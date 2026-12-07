/// <reference types="jest" />
import type { TaskSnapshot } from '@/api/types';
import type { LocalTask, PendingOp } from '@/db/repos';
import {
  backoffDelay,
  baseVersionFor,
  classifyResult,
  createThrottle,
  deriveState,
  isRetryableStatus,
  mergeSnapshot,
  pendingFields,
  RecentIds,
} from '@/sync/logic';

const snapshot = (over: Partial<TaskSnapshot> = {}): TaskSnapshot => ({
  id: 't1',
  team_id: 'team',
  title: 'Server title',
  status: 'review',
  priority: 'high',
  assignee_id: 'u2',
  version: 5,
  created_by: 'u1',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-02T00:00:00Z',
  deleted_at: null,
  ...over,
});

const local = (over: Partial<LocalTask> = {}): LocalTask => ({
  id: 't1',
  team_id: 'team',
  title: 'Local title',
  status: 'done',
  priority: 'low',
  assignee_id: null,
  server_version: 3,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  deleted_at: null,
  sync_state: 'pending',
  error_code: null,
  ...over,
});

const op = (over: Partial<PendingOp>): PendingOp => ({
  seq: 1,
  op_id: 'op',
  team_id: 'team',
  entity_id: 't1',
  op_type: 'update',
  base_version: 3,
  patch: {},
  attempts: 0,
  next_attempt_at: 0,
  ...over,
});

describe('backoffDelay', () => {
  it('grows exponentially, is capped, and is jittered from zero', () => {
    expect(backoffDelay(0, 1000, 60_000, () => 0.999)).toBe(999);
    expect(backoffDelay(3, 1000, 60_000, () => 0.5)).toBe(4000);
    expect(backoffDelay(20, 1000, 60_000, () => 0.999)).toBe(59_940);
    expect(backoffDelay(5, 1000, 60_000, () => 0)).toBe(0);
  });
});

describe('pendingFields', () => {
  it('collects patched fields, all fields for creates, and deleted_at for deletes', () => {
    expect([...pendingFields([op({ patch: { status: 'done' } }), op({ patch: { title: 'x' } })])].sort()).toEqual([
      'status',
      'title',
    ]);
    expect(pendingFields([op({ op_type: 'create' })]).size).toBe(4);
    expect([...pendingFields([op({ op_type: 'delete' })])]).toEqual(['deleted_at']);
  });
});

describe('mergeSnapshot', () => {
  it('takes server values for fields without local edits', () => {
    const merged = mergeSnapshot(local(), snapshot(), new Set(), 'synced');
    expect(merged).toMatchObject({ title: 'Server title', status: 'review', priority: 'high', assignee_id: 'u2' });
    expect(merged.server_version).toBe(5);
    expect(merged.sync_state).toBe('synced');
  });

  it('keeps local values for fields with pending edits or conflicts', () => {
    const merged = mergeSnapshot(local(), snapshot(), new Set(['status', 'title'] as const), 'pending');
    expect(merged).toMatchObject({ title: 'Local title', status: 'done', priority: 'high' });
  });

  it('does not undo a queued delete', () => {
    const merged = mergeSnapshot(local({ deleted_at: '2026-12-05T00:00:00Z' }), snapshot(), new Set(['deleted_at'] as const), 'pending');
    expect(merged.deleted_at).toBe('2026-12-05T00:00:00Z');
  });

  it('applies server tombstones', () => {
    const merged = mergeSnapshot(local(), snapshot({ deleted_at: '2026-12-06T00:00:00Z' }), new Set(), 'synced');
    expect(merged.deleted_at).toBe('2026-12-06T00:00:00Z');
  });

  it('never moves the known server version backwards', () => {
    expect(mergeSnapshot(local({ server_version: 9 }), snapshot({ version: 5 }), new Set(), 'synced').server_version).toBe(9);
  });

  it('creates a row when nothing exists locally', () => {
    expect(mergeSnapshot(null, snapshot(), new Set(['title'] as const), 'synced').title).toBe('Server title');
  });
});

describe('state and classification', () => {
  it('derives per-item state with error > conflict > pending > synced', () => {
    expect(deriveState({ hasPendingOps: true, hasConflicts: true, errorCode: 'X' })).toBe('error');
    expect(deriveState({ hasPendingOps: true, hasConflicts: true })).toBe('conflict');
    expect(deriveState({ hasPendingOps: true, hasConflicts: false })).toBe('pending');
    expect(deriveState({ hasPendingOps: false, hasConflicts: false })).toBe('synced');
  });

  it('classifies push results', () => {
    expect(classifyResult({ status: 'applied', error: null })).toEqual({ kind: 'applied' });
    expect(classifyResult({ status: 'partial_conflict', error: null })).toEqual({ kind: 'conflict' });
    expect(classifyResult({ status: 'rejected', error: { code: 'TASK_DELETED' } })).toEqual({ kind: 'deleted' });
    expect(classifyResult({ status: 'rejected', error: { code: 'NOT_A_MEMBER' } })).toEqual({
      kind: 'failed',
      code: 'NOT_A_MEMBER',
    });
  });

  it('retries only transient HTTP failures', () => {
    expect([408, 429, 500, 503].every(isRetryableStatus)).toBe(true);
    expect([400, 401, 403, 404].some(isRetryableStatus)).toBe(false);
  });

  it('bases edits on version 1 for tasks created offline', () => {
    expect(baseVersionFor({ server_version: 0 })).toBe(1);
    expect(baseVersionFor({ server_version: 7 })).toBe(7);
  });
});

describe('RecentIds', () => {
  it('reports duplicates and forgets the oldest ids past capacity', () => {
    const ids = new RecentIds(2);
    expect(ids.add(1)).toBe(true);
    expect(ids.add(1)).toBe(false);
    ids.add(2);
    ids.add(3);
    expect(ids.add(1)).toBe(true);
  });
});

describe('createThrottle', () => {
  it('allows one call per interval', () => {
    let now = 0;
    const allow = createThrottle(5000, () => now);
    expect(allow()).toBe(true);
    now = 4999;
    expect(allow()).toBe(false);
    now = 5000;
    expect(allow()).toBe(true);
  });
});

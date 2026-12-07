/**
 * Pure sync rules. No I/O here, so every rule is unit-tested in __tests__/.
 */
import type { EditableField, TaskSnapshot } from '@/api/types';
import type { LocalTask, PendingOp, SyncState } from '@/db/repos';

export const EDITABLE_FIELDS: EditableField[] = ['title', 'status', 'priority', 'assignee_id'];

/**
 * Exponential backoff with full jitter: a random delay in [0, min(cap, base * 2^attempt)].
 * Jitter spreads retries from many phones that reconnect at the same moment.
 */
export function backoffDelay(
  attempt: number,
  baseMs: number,
  capMs: number,
  random: () => number = Math.random,
): number {
  const ceiling = Math.min(capMs, baseMs * 2 ** Math.max(0, attempt));
  return Math.floor(random() * ceiling);
}

/** A field with unpushed local state. deleted_at stands for a queued delete. */
export type LocalField = EditableField | 'deleted_at';

/** Which fields of a task still have local edits waiting to be pushed. */
export function pendingFields(ops: PendingOp[]): Set<LocalField> {
  const fields = new Set<LocalField>();
  for (const op of ops) {
    if (op.op_type === 'create') EDITABLE_FIELDS.forEach((f) => fields.add(f));
    else if (op.op_type === 'delete') fields.add('deleted_at');
    else for (const key of Object.keys(op.patch) as EditableField[]) fields.add(key);
  }
  return fields;
}

export function deriveState(opts: {
  hasPendingOps: boolean;
  hasConflicts: boolean;
  errorCode?: string | null;
}): SyncState {
  if (opts.errorCode) return 'error';
  if (opts.hasConflicts) return 'conflict';
  if (opts.hasPendingOps) return 'pending';
  return 'synced';
}

/**
 * Fold a server snapshot into the local row. Server values win, except for fields that
 * still have unpushed local edits or an unresolved conflict: those keep the local value
 * until the user's change is pushed or the conflict is resolved.
 */
export function mergeSnapshot(
  local: LocalTask | null,
  snapshot: TaskSnapshot,
  keepLocal: Set<LocalField>,
  state: SyncState,
): LocalTask {
  const pick = <K extends EditableField>(field: K): TaskSnapshot[K] =>
    local && keepLocal.has(field) ? (local[field] as unknown as TaskSnapshot[K]) : snapshot[field];
  return {
    id: snapshot.id,
    team_id: snapshot.team_id,
    title: pick('title'),
    status: pick('status'),
    priority: pick('priority'),
    assignee_id: pick('assignee_id'),
    server_version: Math.max(snapshot.version, local?.server_version ?? 0),
    created_at: snapshot.created_at,
    updated_at: snapshot.updated_at,
    deleted_at: local && keepLocal.has('deleted_at') ? local.deleted_at : snapshot.deleted_at,
    sync_state: state,
    error_code: state === 'error' ? (local?.error_code ?? null) : null,
  };
}

/**
 * The version a new local edit should be based on. A task created offline has no server
 * version yet; its create op will produce version 1, which is what later edits build on.
 */
export function baseVersionFor(task: Pick<LocalTask, 'server_version'>): number {
  return Math.max(task.server_version, 1);
}

export type PushOutcome =
  | { kind: 'applied' }
  | { kind: 'conflict' }
  | { kind: 'deleted' }
  | { kind: 'failed'; code: string };

export function classifyResult(result: {
  status: string;
  error: { code: string } | null;
}): PushOutcome {
  switch (result.status) {
    case 'applied':
      return { kind: 'applied' };
    case 'partial_conflict':
    case 'conflict':
      return { kind: 'conflict' };
    default:
      if (result.error?.code === 'TASK_DELETED') return { kind: 'deleted' };
      return { kind: 'failed', code: result.error?.code ?? 'REJECTED' };
  }
}

/** HTTP statuses worth retrying with the same op_ids. Others will fail again unchanged. */
export function isRetryableStatus(status: number): boolean {
  return status === 408 || status === 429 || status >= 500;
}

/** Remembers recent realtime outbox ids so a reconnect replay is not applied twice. */
export class RecentIds {
  private order: number[] = [];
  private seen = new Set<number>();

  constructor(private readonly capacity = 500) {}

  /** Returns true the first time an id is seen. */
  add(id: number): boolean {
    if (this.seen.has(id)) return false;
    this.seen.add(id);
    this.order.push(id);
    if (this.order.length > this.capacity) this.seen.delete(this.order.shift()!);
    return true;
  }
}

/** Leading-edge throttle: true when at least intervalMs passed since the last accepted call. */
export function createThrottle(intervalMs: number, now: () => number = Date.now) {
  let last = -Infinity;
  return () => {
    const t = now();
    if (t - last < intervalMs) return false;
    last = t;
    return true;
  };
}

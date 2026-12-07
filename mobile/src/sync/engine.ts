/**
 * Sync engine: pushes the local outbox, then pulls each team's changes since its cursor.
 *
 * - Push sends pending operations oldest-first in batches of up to 50. Failed requests are
 *   retried with exponential backoff and jitter, always with the same op_ids, so the
 *   server's idempotency ledger makes retries safe.
 * - Pull asks for changes after the stored next_seq and folds task snapshots into SQLite.
 * - Realtime events only trigger an earlier pull; correctness never depends on them.
 */
import NetInfo from '@react-native-community/netinfo';
import { AppState, type NativeEventSubscription } from 'react-native';

import { ApiError, NetworkError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { SyncOperationResult } from '@/api/types';
import { SYNC } from '@/config';
import { getDb, notifyLocalChange, type Db } from '@/db/database';
import { conflictsRepo, cursorRepo, outboxRepo, tasksRepo, type PendingOp } from '@/db/repos';

import {
  backoffDelay,
  classifyResult,
  deriveState,
  isRetryableStatus,
  mergeSnapshot,
  pendingFields,
} from './logic';
import { useSyncStatus } from './store';

async function keepLocalFields(db: Db, taskId: string) {
  const ops = await outboxRepo.forTask(db, taskId);
  const conflicts = await conflictsRepo.forTask(db, taskId);
  const keep = pendingFields(ops);
  conflicts.forEach((c) => keep.add(c.field));
  return { keep, hasPendingOps: ops.length > 0, hasConflicts: conflicts.length > 0 };
}

async function applyResult(db: Db, op: PendingOp, result: SyncOperationResult): Promise<void> {
  const outcome = classifyResult(result);
  await outboxRepo.remove(db, op.op_id);
  const local = await tasksRepo.get(db, op.entity_id);

  if (outcome.kind === 'deleted') {
    // A teammate deleted the task: later queued edits would be rejected the same way.
    await outboxRepo.removeForTask(db, op.entity_id);
    await conflictsRepo.removeForTask(db, op.entity_id);
    if (result.task) await tasksRepo.put(db, mergeSnapshot(local, result.task, new Set(), 'synced'));
    else if (local) await tasksRepo.put(db, { ...local, deleted_at: new Date().toISOString() });
    return;
  }

  if (outcome.kind === 'conflict') {
    for (const c of result.conflicts) {
      await conflictsRepo.put(db, {
        task_id: op.entity_id,
        field: c.field,
        local_value: c.local_value,
        server_value: c.server_value,
        server_version: c.server_version,
      });
    }
  }

  const { keep, hasPendingOps, hasConflicts } = await keepLocalFields(db, op.entity_id);
  const errorCode = outcome.kind === 'failed' ? outcome.code : null;
  const state = deriveState({ hasPendingOps, hasConflicts, errorCode });

  if (result.task) {
    const merged = mergeSnapshot(local, result.task, keep, state);
    await tasksRepo.put(db, { ...merged, error_code: errorCode });
  } else if (local) {
    await tasksRepo.put(db, { ...local, sync_state: state, error_code: errorCode });
  }
}

class SyncEngine {
  private online = true;
  private inFlight: Promise<void> | null = null;
  private again = false;
  private interval: ReturnType<typeof setInterval> | null = null;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private unsubscribeNet: (() => void) | null = null;
  private appState: NativeEventSubscription | null = null;
  private deviceId: string | null = null;

  start(): void {
    if (this.interval) return;
    this.unsubscribeNet = NetInfo.addEventListener((state) => {
      const online = !!state.isConnected && state.isInternetReachable !== false;
      const cameBack = online && !this.online;
      this.online = online;
      useSyncStatus.setState({ online });
      if (cameBack) this.requestSync();
    });
    this.appState = AppState.addEventListener('change', (s) => {
      if (s === 'active') this.requestSync();
    });
    this.interval = setInterval(() => this.requestSync(), SYNC.intervalMs);
    this.requestSync();
  }

  stop(): void {
    this.unsubscribeNet?.();
    this.appState?.remove();
    if (this.interval) clearInterval(this.interval);
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.interval = this.retryTimer = null;
    this.unsubscribeNet = null;
    this.appState = null;
  }

  setDeviceId(id: string | null): void {
    this.deviceId = id;
  }

  /** Make sure pulls cover these teams (called when the team list loads). */
  async trackTeams(teamIds: string[]): Promise<void> {
    const db = await getDb();
    const known = new Set(await cursorRepo.teams(db));
    for (const id of teamIds) if (!known.has(id)) await cursorRepo.set(db, id, 0);
    if (teamIds.some((id) => !known.has(id))) this.requestSync();
  }

  /** Coalesces concurrent requests into at most one extra run. */
  requestSync(): Promise<void> {
    if (this.inFlight) {
      this.again = true;
      return this.inFlight;
    }
    this.inFlight = this.run()
      .catch((err) => useSyncStatus.setState({ lastError: String(err?.message ?? err) }))
      .finally(() => {
        this.inFlight = null;
        if (this.again) {
          this.again = false;
          void this.requestSync();
        }
      });
    return this.inFlight;
  }

  private async run(): Promise<void> {
    const db = await getDb();
    if (!this.online) {
      useSyncStatus.setState({ pendingCount: await outboxRepo.count(db) });
      return;
    }
    useSyncStatus.setState({ syncing: true });
    try {
      const pushedAll = await this.push(db);
      await this.pull(db);
      useSyncStatus.setState({
        lastSyncedAt: new Date().toISOString(),
        lastError: pushedAll ? null : useSyncStatus.getState().lastError,
      });
    } finally {
      useSyncStatus.setState({ syncing: false, pendingCount: await outboxRepo.count(db) });
      notifyLocalChange();
      await this.scheduleRetry(db);
    }
  }

  /** Returns false when it stopped early because of a retryable failure. */
  private async push(db: Db): Promise<boolean> {
    for (;;) {
      const ops = await outboxRepo.due(db, Date.now(), SYNC.maxBatch);
      if (ops.length === 0) return true;
      let results: SyncOperationResult[];
      try {
        results = (
          await api.syncPush(
            ops.map((op) => ({
              op_id: op.op_id,
              team_id: op.team_id,
              entity_type: 'task' as const,
              entity_id: op.entity_id,
              op_type: op.op_type,
              base_version: op.base_version,
              patch: op.patch,
            })),
            this.deviceId,
          )
        ).results;
      } catch (err) {
        if (err instanceof NetworkError || (err instanceof ApiError && isRetryableStatus(err.status))) {
          await this.backOff(db, ops);
          useSyncStatus.setState({ lastError: err.message });
          return false;
        }
        if (err instanceof ApiError && err.status === 400) {
          // The batch itself was refused; mark these operations failed instead of looping.
          await db.withTransactionAsync(async () => {
            for (const op of ops) {
              await applyResult(db, op, {
                op_id: op.op_id,
                status: 'rejected',
                entity_version: null,
                conflicts: [],
                error: { code: err.code, message: err.message },
                task: null,
              });
            }
          });
          continue;
        }
        throw err;
      }
      await db.withTransactionAsync(async () => {
        for (let i = 0; i < ops.length; i++) await applyResult(db, ops[i], results[i]);
      });
      notifyLocalChange();
    }
  }

  private async backOff(db: Db, ops: PendingOp[]): Promise<void> {
    const now = Date.now();
    await db.withTransactionAsync(async () => {
      for (const op of ops) {
        const attempts = op.attempts + 1;
        const delay = backoffDelay(attempts, SYNC.backoffBaseMs, SYNC.backoffCapMs);
        await outboxRepo.reschedule(db, op.op_id, attempts, now + delay);
      }
    });
  }

  private async scheduleRetry(db: Db): Promise<void> {
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.retryTimer = null;
    const at = await outboxRepo.earliestRetry(db);
    if (at === null) return;
    const wait = Math.max(250, at - Date.now());
    this.retryTimer = setTimeout(() => this.requestSync(), wait);
  }

  private async pull(db: Db): Promise<void> {
    for (const teamId of await cursorRepo.teams(db)) {
      let since = await cursorRepo.get(db, teamId);
      for (;;) {
        let page;
        try {
          page = await api.syncPull(teamId, since);
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) break; // no longer a member
          throw err;
        }
        await db.withTransactionAsync(async () => {
          for (const snapshot of page.tasks) {
            const local = await tasksRepo.get(db, snapshot.id);
            const { keep, hasPendingOps, hasConflicts } = await keepLocalFields(db, snapshot.id);
            const state = deriveState({ hasPendingOps, hasConflicts, errorCode: local?.error_code });
            await tasksRepo.put(db, mergeSnapshot(local, snapshot, keep, state));
          }
          await cursorRepo.set(db, teamId, page.next_seq);
        });
        since = page.next_seq;
        if (!page.has_more) break;
      }
    }
  }
}

export const syncEngine = new SyncEngine();

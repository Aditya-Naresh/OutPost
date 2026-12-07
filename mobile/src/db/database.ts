import * as SQLite from 'expo-sqlite';
import { create } from 'zustand';

/** The subset of expo-sqlite's SQLiteDatabase the repositories use. */
export type Db = Pick<
  SQLite.SQLiteDatabase,
  'execAsync' | 'runAsync' | 'getAllAsync' | 'getFirstAsync' | 'withTransactionAsync'
>;

const MIGRATIONS: string[] = [
  // v1: local tasks, the outbox of pending operations, field conflicts, pull cursors.
  `
  CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY NOT NULL,
    team_id TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    assignee_id TEXT,
    server_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    sync_state TEXT NOT NULL DEFAULT 'synced',
    error_code TEXT
  );
  CREATE INDEX IF NOT EXISTS idx_tasks_team ON tasks (team_id, deleted_at, created_at);

  CREATE TABLE IF NOT EXISTS pending_ops (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    op_id TEXT NOT NULL UNIQUE,
    team_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    op_type TEXT NOT NULL,
    base_version INTEGER NOT NULL,
    patch TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
  );
  CREATE INDEX IF NOT EXISTS idx_pending_entity ON pending_ops (entity_id);

  CREATE TABLE IF NOT EXISTS conflicts (
    task_id TEXT NOT NULL,
    field TEXT NOT NULL,
    local_value TEXT,
    server_value TEXT,
    server_version INTEGER NOT NULL,
    PRIMARY KEY (task_id, field)
  );

  CREATE TABLE IF NOT EXISTS sync_cursors (
    team_id TEXT PRIMARY KEY NOT NULL,
    next_seq INTEGER NOT NULL DEFAULT 0
  );

  CREATE TABLE IF NOT EXISTS team_cache (
    team_id TEXT PRIMARY KEY NOT NULL,
    body TEXT NOT NULL
  );
  `,
];

let dbPromise: Promise<SQLite.SQLiteDatabase> | null = null;

export function getDb(): Promise<SQLite.SQLiteDatabase> {
  if (!dbPromise) {
    dbPromise = (async () => {
      const db = await SQLite.openDatabaseAsync('outpost.db');
      await db.execAsync('PRAGMA journal_mode = WAL;');
      const row = await db.getFirstAsync<{ user_version: number }>('PRAGMA user_version');
      const current = row?.user_version ?? 0;
      for (let v = current; v < MIGRATIONS.length; v++) {
        await db.withTransactionAsync(async () => {
          await db.execAsync(MIGRATIONS[v]);
          await db.execAsync(`PRAGMA user_version = ${v + 1}`);
        });
      }
      return db;
    })();
  }
  return dbPromise;
}

/** Sign-out removes every locally cached team record. */
export async function wipeLocalData(): Promise<void> {
  const db = await getDb();
  await db.execAsync(
    'DELETE FROM tasks; DELETE FROM pending_ops; DELETE FROM conflicts; DELETE FROM sync_cursors; DELETE FROM team_cache;',
  );
  notifyLocalChange();
}

/** Bumped after every local write so screens re-read SQLite. */
export const useLocalVersion = create<{ version: number }>(() => ({ version: 0 }));

export function notifyLocalChange(): void {
  useLocalVersion.setState((s) => ({ version: s.version + 1 }));
}

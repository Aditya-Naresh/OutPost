export type TaskStatus = 'todo' | 'in_progress' | 'review' | 'done';
export type TaskPriority = 'low' | 'medium' | 'high' | 'critical';
export type TeamRole = 'owner' | 'member';

export const TASK_STATUSES: TaskStatus[] = ['todo', 'in_progress', 'review', 'done'];
export const TASK_PRIORITIES: TaskPriority[] = ['low', 'medium', 'high', 'critical'];

export interface User {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
}

export interface TokenPair {
  access: string;
  refresh: string;
}

export interface TeamSummary {
  id: string;
  name: string;
  created_at: string;
  my_role: TeamRole;
}

export interface TeamMember {
  user_id: string;
  display_name: string;
  role: TeamRole;
  location_sharing: boolean;
  joined_at: string;
}

export interface TeamDetail extends TeamSummary {
  members: TeamMember[];
}

export interface Page<T> {
  results: T[];
  next_cursor: string | null;
}

/** Server task snapshot (Task schema). */
export interface TaskSnapshot {
  id: string;
  team_id: string;
  title: string;
  status: TaskStatus;
  priority: TaskPriority;
  assignee_id: string | null;
  version: number;
  created_by: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export type EditableField = 'title' | 'status' | 'priority' | 'assignee_id';
export type TaskPatch = Partial<Pick<TaskSnapshot, EditableField>>;

export type OpType = 'create' | 'update' | 'delete';

export interface SyncOperation {
  op_id: string;
  team_id: string;
  entity_type: 'task';
  entity_id: string;
  op_type: OpType;
  base_version: number;
  patch: TaskPatch;
}

export interface FieldConflict {
  field: EditableField;
  base_version: number;
  server_version: number;
  server_value: string | null;
  local_value: string | null;
}

export type SyncStatus = 'applied' | 'partial_conflict' | 'conflict' | 'rejected';

export interface SyncOperationResult {
  op_id: string;
  status: SyncStatus;
  entity_version: number | null;
  conflicts: FieldConflict[];
  error: { code: string; message: string } | null;
  task: TaskSnapshot | null;
}

export interface TaskChange {
  team_seq: number;
  task_id: string;
  field: string;
  value: unknown;
  task_version: number;
  op_id: string;
  changed_by: string;
  committed_at: string;
}

export interface SyncPullResponse {
  changes: TaskChange[];
  tasks: TaskSnapshot[];
  next_seq: number;
  has_more: boolean;
}

export interface MemberLocation {
  user_id: string;
  display_name: string;
  latitude: number;
  longitude: number;
  accuracy_m: number | null;
  device_recorded_at: string;
  last_seen_at: string;
}

export interface ActivityItem {
  team_seq: number;
  task_id: string;
  task_title: string;
  field: string;
  value: unknown;
  task_version: number;
  changed_by: { id: string; display_name: string };
  committed_at: string;
}

export interface RealtimeEvent {
  type: string;
  team_id: string;
  payload: Record<string, unknown>;
  outbox_id: number;
}

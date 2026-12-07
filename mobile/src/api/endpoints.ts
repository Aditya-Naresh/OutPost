import { request } from './client';
import type {
  ActivityItem,
  MemberLocation,
  Page,
  SyncOperation,
  SyncOperationResult,
  SyncPullResponse,
  TaskSnapshot,
  TeamDetail,
  TeamSummary,
  TokenPair,
  User,
} from './types';

const q = (params: Record<string, string | number | undefined | null>) => {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
};

export const api = {
  register: (email: string, password: string, display_name: string) =>
    request<User>('POST', 'auth/register', { body: { email, password, display_name }, auth: false }),
  login: (email: string, password: string) =>
    request<TokenPair>('POST', 'auth/token', { body: { email, password }, auth: false }),
  logout: (refresh: string) => request<void>('POST', 'auth/logout', { body: { refresh } }),
  me: () => request<User>('GET', 'me'),

  teams: (cursor?: string) => request<Page<TeamSummary>>('GET', `teams${q({ cursor, limit: 100 })}`),
  createTeam: (name: string) => request<TeamSummary>('POST', 'teams', { body: { name } }),
  team: (teamId: string) => request<TeamDetail>('GET', `teams/${teamId}`),
  createInvitation: (teamId: string) =>
    request<{ id: string; token: string; expires_at: string }>('POST', `teams/${teamId}/invitations`),
  acceptInvitation: (token: string) =>
    request<TeamSummary>('POST', 'invitations/accept', { body: { token } }),
  removeMember: (teamId: string, userId: string) =>
    request<void>('DELETE', `teams/${teamId}/members/${userId}`),

  setLocationSharing: (teamId: string, enabled: boolean) =>
    request<{ team_id: string; enabled: boolean }>('PATCH', `teams/${teamId}/location-sharing`, {
      body: { enabled },
    }),
  postLocation: (
    teamId: string,
    body: { latitude: number; longitude: number; accuracy_m: number | null; device_recorded_at: string },
  ) => request<MemberLocation>('POST', `teams/${teamId}/locations`, { body }),
  locations: (teamId: string) =>
    request<{ results: MemberLocation[] }>('GET', `teams/${teamId}/locations`),

  activity: (teamId: string, cursor?: string) =>
    request<Page<ActivityItem>>('GET', `teams/${teamId}/activity${q({ cursor, limit: 50 })}`),
  task: (taskId: string) => request<TaskSnapshot>('GET', `tasks/${taskId}`),

  syncPush: (operations: SyncOperation[], deviceId?: string | null) =>
    request<{ results: SyncOperationResult[] }>('POST', 'sync/push', {
      body: { operations, device_id: deviceId ?? null },
      timeoutMs: 30_000,
    }),
  syncPull: (teamId: string, since: number, limit = 200) =>
    request<SyncPullResponse>('GET', `sync/pull${q({ team_id: teamId, since, limit })}`),

  wsTicket: () => request<{ ticket: string; expires_in: number }>('POST', 'ws/ticket'),
  registerDevice: (fcm_token: string, platform: 'ios' | 'android') =>
    request<{ id: string }>('POST', 'devices', { body: { fcm_token, platform } }),
};

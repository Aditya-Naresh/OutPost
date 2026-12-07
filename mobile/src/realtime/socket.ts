/**
 * Realtime connection to /ws/.
 *
 * The access token is never put in the URL: the client fetches a single-use, 30-second
 * ticket over HTTPS and sends it as the first message. Each reconnect gets a new ticket.
 * Events are de-duplicated on outbox_id, since delivery is at-least-once.
 */
import { api } from '@/api/endpoints';
import type { MemberLocation, RealtimeEvent } from '@/api/types';
import { SYNC, WS_URL } from '@/config';
import { syncEngine } from '@/sync/engine';
import { backoffDelay, RecentIds } from '@/sync/logic';

import { useLiveLocations } from './locationStore';

type Status = 'idle' | 'connecting' | 'open' | 'closed';
type Listener = (event: RealtimeEvent) => void;

class RealtimeClient {
  private socket: WebSocket | null = null;
  private teams = new Set<string>();
  private seen = new RecentIds();
  private attempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private wanted = false;
  private listeners = new Set<Listener>();
  status: Status = 'idle';

  start(): void {
    this.wanted = true;
    if (!this.socket) void this.connect();
  }

  stop(): void {
    this.wanted = false;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.socket?.close();
    this.socket = null;
    this.status = 'idle';
  }

  subscribe(teamId: string): void {
    this.teams.add(teamId);
    this.send({ type: 'subscribe', team_id: teamId });
  }

  onEvent(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private send(message: object): void {
    if (this.socket?.readyState === WebSocket.OPEN && this.status === 'open') {
      this.socket.send(JSON.stringify(message));
    }
  }

  private async connect(): Promise<void> {
    this.status = 'connecting';
    let ticket: string;
    try {
      ticket = (await api.wsTicket()).ticket;
    } catch {
      this.scheduleReconnect();
      return;
    }
    const socket = new WebSocket(WS_URL);
    this.socket = socket;

    socket.onopen = () => socket.send(JSON.stringify({ type: 'auth', ticket }));

    socket.onmessage = (message) => {
      let data: any;
      try {
        data = JSON.parse(String(message.data));
      } catch {
        return;
      }
      if (data.type === 'auth.ok') {
        this.status = 'open';
        this.attempts = 0;
        this.teams.forEach((teamId) => this.send({ type: 'subscribe', team_id: teamId }));
        // Anything missed while disconnected arrives through a pull.
        void syncEngine.requestSync();
      } else if (data.type === 'event') {
        this.handle(data.event as RealtimeEvent);
      } else if (data.type === 'unsubscribed' && data.reason === 'removed') {
        this.teams.delete(data.team_id);
      }
    };

    socket.onclose = () => {
      if (this.socket === socket) this.socket = null;
      this.status = 'closed';
      this.scheduleReconnect();
    };
    socket.onerror = () => socket.close();
  }

  private scheduleReconnect(): void {
    if (!this.wanted) return;
    this.attempts += 1;
    const delay = 500 + backoffDelay(this.attempts, SYNC.backoffBaseMs, 30_000);
    this.reconnectTimer = setTimeout(() => void this.connect(), delay);
  }

  private handle(event: RealtimeEvent): void {
    if (!this.seen.add(event.outbox_id)) return;
    switch (event.type) {
      case 'task.created':
      case 'task.updated':
        void syncEngine.requestSync();
        break;
      case 'location.updated':
        useLiveLocations.getState().upsert(event.team_id, event.payload as unknown as MemberLocation);
        break;
      case 'location.removed':
      case 'member.removed':
        useLiveLocations.getState().remove(event.team_id, String(event.payload.user_id));
        break;
    }
    this.listeners.forEach((l) => l(event));
  }
}

export const realtime = new RealtimeClient();

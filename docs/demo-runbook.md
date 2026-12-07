# Demo runbook

## Hosted demo (Render free tier)

1. In Render, create a Blueprint from `render.yaml`. Set the `sync: false` values:
   `ALLOWED_HOSTS` (the service hostname), `CSRF_TRUSTED_ORIGINS` (its https origin) and
   `DEMO_PASSWORD` (demo-only; rotate before sharing a public link).
2. The container runs `migrate` and the idempotent `seed_demo` on every start.
3. Free Postgres expires 30 days after creation: recreate it and redeploy before a showing.
4. The service sleeps after 15 minutes idle. Open `/health/` a few minutes before showing.
5. Celery worker and beat are not deployed on the free tier. Realtime events still go out
   through the on-commit dispatcher; push notifications are off (`FCM_ENABLED=false`).

### Gates still to verify on a throwaway Render workspace

| Gate | How to check | Fallback |
| --- | --- | --- |
| PostGIS on free Postgres | First deploy runs migration `locations.0001`, which executes `CREATE EXTENSION postgis`; deploy fails if unavailable | lat/lon columns for the demo; record in the project log |
| WebSockets through Render's proxy | `POST /api/v1/ws/ticket`, connect `wss://<host>/ws/`, send `{"type":"auth","ticket":…}`, expect `auth.ok`, subscribe, push a task, expect an event | Show the pull-based REST path |
| channels-redis to free Key Value | Same test: the event arrives only if `group_send` reaches Redis | Same as above |
| Expo Go / EAS limits | Check the current Expo pricing and Expo Go pages | Local development build |

## Readiness checklist (within one hour of a showing)

1. `/health/` returns 200 after a cold wake.
2. Migrations applied, seed run, database not expired.
3. Register, login and token refresh work against the hosted backend.
4. Create a team, generate an invitation, accept it from a second demo account.
5. Create and edit a task on phone A; it appears on phone B after sync.
6. Airplane mode on phone A, edit a task, reconnect: the outbox flushes, version updates.
7. Edit status on both phones from the same version: the conflict panel appears.
8. Map: a location from phone B appears on phone A within the target. If WebSockets are
   unstable on the free tier, say so and show the REST fallback.
9. The fallback recording plays and is under three minutes.

A failed health check at the start of a showing means switching to the local fallback,
not debugging live.

## Local fallback

```bash
docker compose up --build
EXPO_PUBLIC_API_URL=http://<laptop-LAN-IP>:8000 npx expo start   # in mobile/
```

Both phones must be on the same network as the laptop.

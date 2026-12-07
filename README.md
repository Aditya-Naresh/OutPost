# Outpost

Offline-first, real-time coordination for field teams. Members see each other on a live
map, share and update tasks, and keep working without connectivity. Changes made offline
sync automatically when the phone reconnects, with deterministic, field-level conflict
handling.

```
backend/   Django 5.2 LTS monolith (ASGI): DRF REST API, Channels WebSockets, Celery
mobile/    Expo SDK 58 app (React Native 0.88): SQLite outbox, sync engine, live map
deploy/    nginx config (TLS termination, WebSocket upgrade)
docs/      architecture decisions and the demo runbook
```

## Architecture

```mermaid
flowchart LR
  Phone["Expo app<br/>SQLite + outbox"] -- HTTPS --> Nginx
  Phone -- "WSS (ticket auth)" --> Nginx
  Nginx --> REST["DRF REST"] & WS["Channels consumer"]
  REST --> Sync["Sync engine<br/>apps/sync"] --> Services["Service layer"]
  Services -- "same transaction:<br/>row + task_changes + outbox row" --> PG[("PostgreSQL 18<br/>PostGIS 3.6")]
  Dispatcher["Outbox dispatcher<br/>(on_commit + beat sweep)"] -- "read committed rows" --> PG
  Dispatcher -- group_send --> Redis[("Redis 8.10")] --> WS
  Celery["Celery worker"] -- push --> FCM
```

The parts that matter most:

| Concern | How it is solved | Where |
| --- | --- | --- |
| Duplicate operations on retry | Client-generated `op_id`; `sync_operations (user_id, op_id)` is unique and the stored response is replayed | `apps/sync/services.py` |
| Lost updates | Team row lock + task row lock; integer `version` per task | `apps/teams/services.py`, `apps/sync/services.py` |
| Concurrent edits | Per-field merge policy: fields nobody else changed auto-merge; competing `status`, `priority`, `assignee_id` edits return a conflict; `title` is last-write-wins | `apps/sync/merge.py` |
| Delta pulls that never skip a row | `teams.change_seq` incremented under the team row lock, so sequence numbers are commit-ordered | `apps/teams/services.py` |
| Never announce a rolled-back change | Transactional outbox; published after commit, in id order, single dispatcher via advisory lock | `infrastructure/events/` |
| Tokens out of URLs | 30-second single-use WebSocket ticket sent as the first message | `apps/realtime/` |
| Tenant isolation | Membership check in every service; non-members get 404, not 403 | `apps/teams/selectors.py` |

Rules for the code: views and consumers only parse input, check permissions and call
services; business rules live in `services.py`; reads in `selectors.py`; no logic in
signals, `save()` overrides or serializers.

## Running locally

Requirements: Docker with Compose, Node 22.

```bash
cp .env.example .env                      # optional; dev defaults work without it
docker compose up --build                 # postgres, redis, web, worker, beat, nginx
docker compose run --rm web pytest        # full backend suite against real PostGIS
```

The web container migrates and seeds demo data on start. Demo users (fictional) are
`avery@demo.outpost.test` (owner), `jordan@demo.outpost.test` and `sam@demo.outpost.test`;
the dev-only password is `demo-only-password-2026` unless `DEMO_PASSWORD` is set.

API: `http://localhost:8000/api/v1/`, OpenAPI docs at `/api/v1/docs` (dev only),
health at `/health/`. Through nginx: `http://localhost:8080`.

Mobile:

```bash
cd mobile
npm ci
EXPO_PUBLIC_API_URL=http://<your-laptop-LAN-IP>:8000 npx expo start
npm test && npx tsc --noEmit
```

Expo Go runs most of the app. Remote push notifications need a development build,
because Expo Go on Android does not support them. Build one locally on the Android
emulator with `npx expo run:android` (SDK setup in `docs/mobile.md`), or in the cloud
with `npx eas-cli@latest build --profile development`.

## What is not in the repo

The repo holds source, config and lockfiles only (about 2 MB). Everything else is
generated or downloaded, ignored by `.gitignore`, and rebuilt with one command:

| Not committed | Size locally | Recreate with |
| --- | --- | --- |
| `mobile/node_modules/` | ~2.4 GB | `cd mobile && npm ci` (exact versions from `package-lock.json`) |
| `mobile/android/`, `mobile/ios/` | ~80 MB+ | `npx expo run:android` or `npx expo prebuild` (generated from `app.json`) |
| `mobile/.expo/`, `expo-env.d.ts`, Metro cache | small | `npx expo start` |
| `*.apk`, `*.aab`, `*.ipa` | varies | a build; share builds through EAS or releases, not git |
| Python caches, `.venv/`, `staticfiles/`, coverage | small | Docker builds the backend; `collectstatic` runs in the image |
| `.env`, signing keys, `google-services.json`, Firebase service account | n/a | copy `.env.example`; secrets come from the environment |

Change native settings in `app.json` (or a config plugin), never by editing
`mobile/android/` by hand: the folder is regenerated and edits there are lost.
`package-lock.json` *is* committed, because CI and `npm ci` depend on it.

## Sync protocol in one paragraph

Every edit is written to local SQLite and appended to a local outbox with a fresh UUID
`op_id` and the task version it was based on. The engine pushes the outbox oldest-first in
batches of up to 50 to `POST /api/v1/sync/push`; each operation runs in its own
transaction and gets `applied`, `partial_conflict`, `conflict` or `rejected`. Failed
requests retry with exponential backoff and full jitter, reusing the same `op_id`s. The
engine then calls `GET /api/v1/sync/pull?team_id=…&since=N` until `has_more` is false,
folding task snapshots into SQLite without overwriting fields that still have local
edits or open conflicts. WebSocket events only trigger an earlier pull.

## Tests

- Backend (`backend/tests/`): auth rotation and reuse revocation, invitations, location
  rate limits, push/pull contract, idempotent replay, tombstones, cross-team isolation,
  N+1 guard, outbox commit/rollback, consumer auth and membership, Celery push
  idempotency, and concurrency tests on real row locks. Also the Sprint 1 gates:
  OpenAPI generation under DRF 3.18.3, `check --deploy`, no missing migrations.
- Mobile (`mobile/__tests__/`): merge, backoff, state derivation, de-duplication, throttle.
- `scripts/check_versions.py`: CI fails when pinned versions drift from `versions.json`.

## Demo hosting

`render.yaml` describes the free-tier demo (web + Postgres + Key Value). It is for
demonstrations only. See `docs/demo-runbook.md` for the readiness checklist, the gates
still to verify on Render, and the fallback plan.
# OutPost

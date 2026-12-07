# Architecture decisions

Short records of the decisions that shape the code. Each says what was chosen, why, and
what it costs.

## 1. Modular Django monolith (ASGI) with DRF and Channels

One deployable, split into apps under `apps/` that talk through service functions.
DRF has the most mature ecosystem for SimpleJWT, drf-spectacular and Channels testing,
and GeoDjango integrates directly. Cost: DRF is more verbose than Django Ninja, so sync
payloads are validated with explicit serializers and parsed into command objects.

## 2. Custom sync engine instead of a sync package

The sync rules are the core of the product, so they are explicit code in `apps/sync`:
client `op_id` idempotency, integer task versions, an append-only `task_changes` log, and
per-team sequence numbers for delta pulls. Cost: more code to own and test.

## 3. Single write path for tasks

Tasks are created, updated and deleted only through `POST /sync/push`. REST task
endpoints are read-only. Two write paths would duplicate validation, versioning and
conflict handling and invite lost updates.

## 4. Commit-ordered per-team sequence

`teams.change_seq` is incremented while holding `SELECT … FOR UPDATE` on the team row,
inside the transaction that writes the change. A later writer waits for the lock, so
sequence N+1 never commits before N and a pull cannot skip a late commit. A global
Postgres sequence was rejected because sequence values are not commit-ordered. Cost: writes
to one team serialize; acceptable at team scale.

## 5. Field merge policies

When an update's `base_version` is behind, each field is checked against `task_changes`
written by other users after that version. Unchanged fields apply automatically.
`status`, `priority` and `assignee_id` return a conflict when another user changed them;
`title` is last-write-wins. Changes made by the same user (for example an earlier queued
operation from the same offline session) are not treated as concurrent. Cost: the same
user editing one field from two phones offline gets last-write-wins for that field.

## 6. Transactional outbox for realtime events

Writes and their `outbox_events` row commit together. After commit, an `on_commit` hook
publishes immediately; a Celery beat sweep every 5 seconds publishes anything left. A
transaction-scoped advisory lock lets one dispatcher run at a time so per-team order is
kept. Delivery is at-least-once; clients de-duplicate on `outbox_id`.

## 7. Non-members get 404

A 403 would confirm that a team or task exists. 403 is only for members who lack a
permission (for example a member trying to invite).

## 8. Location is last-known only

`user_locations` holds one `geography(Point, 4326)` row per user per team with a GiST
index. It references the membership with `ON DELETE CASCADE`, so removing a member or
turning sharing off deletes the position in the same transaction. The server accepts one
update per 5 seconds per user per team, checked under a row lock.

## Schema additions beyond the original draft

- `team_memberships.location_sharing` (boolean, default false): the per-team opt-in the
  API requires had no column in the draft schema.
- `user_locations.membership_id`: cascade from membership, as above.
- `push_deliveries (outbox_event_id, device_id)` unique: claim-before-send record that
  makes the Celery push task safe to run twice.
- `users.password`, `users.last_login`, `users.is_staff`: required by Django auth/admin.
- Event type `location.removed`: tells map clients to drop a marker when sharing is
  turned off.

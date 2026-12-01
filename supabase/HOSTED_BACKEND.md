# Supabase backend preparation

Prepared November 19, 2026. Render has not been configured or deployed.

The selected host is now Google Cloud Run, project `holycow-515221`.
[Google deployment preparation](../deploy/google/README.md) includes a PostgreSQL
adapter, Cloud Tasks processing, Storage asset upload and private LOGIN setup.
These files have been prepared locally; no Google backend is deployed yet. The
remaining-work section below records the earlier infrastructure-only stage.

## Ready in the hosted project

- Project: `holycow-dev`, reference `enlvqgssvdrigffmlqvh`.
- API URL: `https://enlvqgssvdrigffmlqvh.supabase.co`.
- Existing `cattle` schema: 36 tenant-scoped tables; browser access remains blocked.
- New `holycow_runtime` schema: 15 tables for the single shared presentation demo's
  notifications, conversation state, feedback, Telegram checkpoints, processing
  jobs and detection reviews. Synthetic demo state is separate from cattle records.
- `cattle-evidence`: existing private tenant evidence bucket, 50 MiB per object.
- `holycow-demo`: new private synthetic demo asset bucket, 50 MiB per object;
  accepts MP4, JPEG, PNG, WebP and JSON. Browser reads and mutations are blocked
  by a restrictive policy, including when a future permissive policy is added.
- `holycow_runtime_worker`: a NOLOGIN/NOBYPASSRLS permission group with runtime
  access only. Feedback, delivery events and flight reviews allow SELECT/INSERT
  but no UPDATE/DELETE. It has no cattle or Storage grants.

The runtime role is a trusted **single shared demo** role, with access to every
runtime row. It is not a tenant role and must never be assigned to browser users,
`anon`, `authenticated`, or the Data API's `authenticator`.

## Configuration for the future Python host

These are the planned integration settings, not environment variables consumed
by the current SQLite implementation:

```dotenv
SUPABASE_URL=https://enlvqgssvdrigffmlqvh.supabase.co
HOLYCOW_RUNTIME_SCHEMA=holycow_runtime
HOLYCOW_DEMO_STORAGE_BUCKET=holycow-demo
HOLYCOW_EVIDENCE_STORAGE_BUCKET=cattle-evidence
```

At the hosting stage, provision a dedicated database LOGIN with a generated
password in the host's secret store and grant it `holycow_runtime_worker` only.
Use TLS and the connection details supplied by the project's **Connect** dialog;
do not guess a pooler hostname. The application must select the runtime role and
schema per transaction, then commit or roll back before returning a connection.
Do not use the project's administrator connection as an application credential.

The separate, existing `cattle_backend_user` group is for verified end-user
cattle queries. Keep its tenant claim verification and grants separate from
the demo runtime worker. Do not grant the worker cattle permissions to make
the demo start.

Storage operations require the Storage HTTP API or SDK, not writes to
`storage.objects`. The future trusted backend can use a server-only Supabase
secret key for uploads and short-lived signed URLs. Such keys bypass Storage
RLS: the backend must enforce authorization, bucket/object allowlists, and
tenant membership plus ready media metadata for cattle evidence. Never put a
secret/service-role key in frontend variables. No Storage secret was retrieved
or saved during this preparation.

## Work deferred until backend integration

The Python services **still use local SQLite and local files**. No data has been
copied from the laptop. Creating tables does not change where those services
write. Backend integration must:

1. Implement PostgreSQL store adapters for notifications and flight jobs. Use
   bound parameters, explicit columns and the generated `sequence` columns
   instead of SQLite `rowid`; convert SQLite syntax and lock semantics. Use
   `SELECT ... FOR UPDATE SKIP LOCKED` for worker claims and retain request
   idempotency and optimistic review conflict checks.
2. Keep one active Telegram receiver/notification worker until distributed
   worker ownership and restart recovery are implemented. Do not start a cloud
   poller while the laptop is polling the same bot. Preserve unknown delivery
   status rather than blindly resending accepted messages.
3. Import any selected local histories once, explicitly preserving event IDs,
   payload bytes/digests, timestamps and feedback. Do not enqueue imported old
   alerts or replay provider messages. No history import has been performed.
4. Upload the prepared video/manifest/predictions and registered evidence through
   Storage, verify checksums and test signed retrieval. No blobs were uploaded
   during database preparation; the new demo bucket is empty.
5. Configure the permanent HTTPS backend endpoint and the website after the host
   is selected. Keep the current gateway authorization for the presentation demo.

Real Supabase Auth sign-in, exact redirect URLs, verified JWT middleware, and the
first ranch owner membership remain a separate application integration. There
are currently no Auth users or ranch organizations. No placeholder owner or
email was invented, and no invitations were sent. The existing owner onboarding
template in `supabase/README.md` applies after a real Auth user exists.

## Verification

`supabase/tests/runtime.sql` was run on the hosted database inside a transaction
that rolls back. It exercises notification and job writes, role isolation,
append-only permissions, forced RLS and bucket configuration. The security
advisor returned no findings. `supabase/tests/anonymous-access.mjs` checks both
private schemas using the existing public configuration only; both hosted HTTP
checks passed. The final database check confirmed zero runtime test rows and an
empty private demo bucket.

No Render resources, project plan changes, paid upgrades, messages, production
rows, application credentials, or real Auth users were created.

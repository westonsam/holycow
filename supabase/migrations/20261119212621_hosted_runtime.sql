-- Private operational state for the single shared presentation demo.
-- This schema does not represent verified cattle data or grant access to cattle.
BEGIN;

CREATE SCHEMA holycow_runtime;
REVOKE ALL ON SCHEMA holycow_runtime FROM PUBLIC, anon, authenticated;
CREATE ROLE holycow_runtime_worker NOLOGIN NOINHERIT NOBYPASSRLS;
GRANT holycow_runtime_worker TO postgres;
GRANT USAGE ON SCHEMA holycow_runtime TO holycow_runtime_worker;

-- Keep the existing service's IDs and Unix timestamps for a lossless future import.
-- JSON remains text at this boundary to preserve the alert snapshot digest.
CREATE TABLE holycow_runtime.alerts (
 id text PRIMARY KEY, code text UNIQUE NOT NULL, event text UNIQUE NOT NULL,
 payload text NOT NULL CHECK (jsonb_typeof(payload::jsonb) = 'object'),
 digest text NOT NULL, recipient text NOT NULL, state text NOT NULL,
 created double precision NOT NULL
);
CREATE TABLE holycow_runtime.messages (
 id text PRIMARY KEY, alert text REFERENCES holycow_runtime.alerts(id),
 direction text NOT NULL CHECK (direction IN ('incoming','outgoing')),
 kind text NOT NULL, body text NOT NULL, recipient text NOT NULL,
 transport text NOT NULL CHECK (transport IN ('simulator','telegram','twilio')),
 state text NOT NULL, provider_sid text UNIQUE, attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
 next_attempt double precision NOT NULL, created double precision NOT NULL,
 error text, reply_sid text, sent_at double precision,
 sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE
);
CREATE TABLE holycow_runtime.inbox (
 sid text PRIMARY KEY, sender text NOT NULL, body text NOT NULL,
 state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','processing','done')),
 created double precision NOT NULL, reply_to text REFERENCES holycow_runtime.messages(id),
 reply_explicit integer NOT NULL DEFAULT 0 CHECK (reply_explicit IN (0,1))
);
CREATE TABLE holycow_runtime.feedback (
 id text PRIMARY KEY, alert text NOT NULL REFERENCES holycow_runtime.alerts(id),
 inbox_sid text UNIQUE NOT NULL REFERENCES holycow_runtime.inbox(sid),
 verdict text NOT NULL, note text NOT NULL, method text NOT NULL,
 agent_version text NOT NULL, created double precision NOT NULL,
 sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE
);
CREATE TABLE holycow_runtime.pending (
 sender text NOT NULL, alert text NOT NULL REFERENCES holycow_runtime.alerts(id),
 verdict text NOT NULL, note text NOT NULL, agent_version text NOT NULL,
 expires double precision NOT NULL, PRIMARY KEY(sender,alert)
);
CREATE TABLE holycow_runtime.subscriptions (
 recipient text PRIMARY KEY, opted_out integer NOT NULL DEFAULT 0 CHECK (opted_out IN (0,1))
);
CREATE TABLE holycow_runtime.delivery_events (
 sid text NOT NULL, state text NOT NULL, created double precision NOT NULL,
 PRIMARY KEY(sid,state)
);
CREATE TABLE holycow_runtime.runtime (key text PRIMARY KEY, value double precision NOT NULL);
CREATE TABLE holycow_runtime.conversation (
 sender text PRIMARY KEY, alert text NOT NULL REFERENCES holycow_runtime.alerts(id),
 expires double precision NOT NULL
);
CREATE TABLE holycow_runtime.routing (sender text PRIMARY KEY, body text NOT NULL, expires double precision NOT NULL);
CREATE TABLE holycow_runtime.video_links (
 token_hash text PRIMARY KEY, asset text NOT NULL,
 simulation integer NOT NULL CHECK (simulation IN (0,1)), expires double precision NOT NULL
);
CREATE TABLE holycow_runtime.telegram_offsets (bot_id text PRIMARY KEY, next_update bigint NOT NULL CHECK (next_update >= 0));
CREATE TABLE holycow_runtime.cow_lookup_context (sender text PRIMARY KEY, cow text NOT NULL, expires double precision NOT NULL);
CREATE TABLE holycow_runtime.flight_jobs (
 id text PRIMARY KEY, mode text NOT NULL CHECK (mode IN ('inference','precomputed')),
 state text NOT NULL CHECK (state IN ('queued','running','completed','failed')),
 progress double precision CHECK (progress BETWEEN 0 AND 1), error text,
 result text CHECK (jsonb_typeof(result::jsonb) = 'object'), request_id text NOT NULL UNIQUE,
 created timestamptz NOT NULL DEFAULT now(),
 sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE
);
CREATE TABLE holycow_runtime.flight_reviews (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 job text NOT NULL REFERENCES holycow_runtime.flight_jobs(id),
 detection text NOT NULL, action text NOT NULL CHECK (action IN ('flag','resolve','reject')),
 note text NOT NULL CHECK (length(btrim(note)) BETWEEN 1 AND 2000),
 created timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX alerts_created_idx ON holycow_runtime.alerts(created DESC);
CREATE INDEX alerts_recipient_idx ON holycow_runtime.alerts(recipient,created DESC);
CREATE INDEX messages_dispatch_idx ON holycow_runtime.messages(next_attempt,created,sequence)
 WHERE direction='outgoing' AND state='queued';
CREATE INDEX messages_conversation_idx ON holycow_runtime.messages(recipient,sent_at DESC,sequence DESC)
 WHERE direction='outgoing' AND alert IS NOT NULL;
CREATE INDEX messages_alert_idx ON holycow_runtime.messages(alert);
CREATE INDEX inbox_queue_idx ON holycow_runtime.inbox(created) WHERE state='queued';
CREATE INDEX inbox_reply_idx ON holycow_runtime.inbox(reply_to);
CREATE INDEX feedback_alert_idx ON holycow_runtime.feedback(alert,created,sequence);
CREATE INDEX pending_alert_idx ON holycow_runtime.pending(alert);
CREATE INDEX conversation_alert_idx ON holycow_runtime.conversation(alert);
CREATE INDEX video_links_expiry_idx ON holycow_runtime.video_links(expires);
CREATE INDEX flight_jobs_created_idx ON holycow_runtime.flight_jobs(created DESC,sequence DESC);
CREATE INDEX flight_jobs_active_idx ON holycow_runtime.flight_jobs(state) WHERE state IN ('queued','running');
CREATE INDEX flight_reviews_job_idx ON holycow_runtime.flight_reviews(job,seq);

-- No browser or Data API grants. The runtime role is a trusted single-demo worker,
-- not an end-user or tenant role. Every table still enforces RLS.
DO $$ DECLARE t record; BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='holycow_runtime' LOOP
  EXECUTE format('ALTER TABLE holycow_runtime.%I ENABLE ROW LEVEL SECURITY',t.tablename);
  EXECUTE format('ALTER TABLE holycow_runtime.%I FORCE ROW LEVEL SECURITY',t.tablename);
  EXECUTE format('CREATE POLICY worker_access ON holycow_runtime.%I TO holycow_runtime_worker USING (true) WITH CHECK (true)',t.tablename);
 END LOOP;
END $$;
REVOKE ALL ON ALL TABLES IN SCHEMA holycow_runtime FROM PUBLIC,anon,authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA holycow_runtime FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA holycow_runtime TO holycow_runtime_worker;
REVOKE UPDATE,DELETE ON holycow_runtime.feedback,holycow_runtime.delivery_events,holycow_runtime.flight_reviews FROM holycow_runtime_worker;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA holycow_runtime TO holycow_runtime_worker;
ALTER DEFAULT PRIVILEGES IN SCHEMA holycow_runtime REVOKE ALL ON TABLES FROM PUBLIC,anon,authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA holycow_runtime REVOKE ALL ON SEQUENCES FROM PUBLIC,anon,authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA holycow_runtime REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC,anon,authenticated;

-- Synthetic presentation assets are kept apart from tenant cattle-evidence.
INSERT INTO storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
 VALUES ('holycow-demo','holycow-demo',false,52428800,
 ARRAY['video/mp4','image/jpeg','image/png','image/webp','application/json']);
-- Restrictive guards keep future permissive browser policies from opening this bucket.
CREATE POLICY holycow_demo_browser_guard ON storage.objects AS RESTRICTIVE
 FOR ALL TO anon,authenticated USING (bucket_id <> 'holycow-demo') WITH CHECK (bucket_id <> 'holycow-demo');

COMMENT ON SCHEMA holycow_runtime IS 'Private single shared demo runtime; separate from tenant-scoped cattle data. Backend adapter and login are provisioned separately.';
COMMENT ON ROLE holycow_runtime_worker IS 'NOLOGIN permission group for the trusted single-demo backend. No cattle or Storage permissions. Never assign to browser roles.';
COMMIT;

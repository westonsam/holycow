-- Hosted rollback-only integration test. No messages, auth users or media are sent/created.
BEGIN;
SET LOCAL ROLE holycow_runtime_worker;
SET LOCAL search_path = holycow_runtime, pg_catalog;

INSERT INTO alerts(id,code,event,payload,digest,recipient,state,created)
 VALUES ('setup-test-alert','HC-SETUPTEST','setup-test-event','{"source":"simulation"}','test-digest','simulated-rancher','queued',1);
INSERT INTO messages(id,alert,direction,kind,body,recipient,transport,state,next_attempt,created)
 VALUES ('setup-test-message','setup-test-alert','outgoing','alert','Setup test','simulated-rancher','simulator','queued',1,1);
INSERT INTO inbox(sid,sender,body,created,reply_to)
 VALUES ('setup-test-inbox','simulated-rancher','test',1,'setup-test-message');
INSERT INTO feedback(id,alert,inbox_sid,verdict,note,method,agent_version,created)
 VALUES ('setup-test-feedback','setup-test-alert','setup-test-inbox','uncertain','Setup only','test','test',1);
INSERT INTO runtime(key,value) VALUES ('setup-test',1) ON CONFLICT(key) DO UPDATE SET value=excluded.value;
INSERT INTO flight_jobs(id,mode,state,request_id) VALUES ('setup-test-job','precomputed','queued','setup-test-request');
UPDATE flight_jobs SET state='completed',progress=1,result='{"frames":[]}' WHERE id='setup-test-job';
INSERT INTO flight_reviews(job,detection,action,note) VALUES ('setup-test-job','test-detection','flag','Setup test');

DO $$ BEGIN
 IF (SELECT count(*) FROM holycow_runtime.messages WHERE id='setup-test-message') <> 1 THEN
  RAISE EXCEPTION 'Worker cannot read its written messages';
 END IF;
 BEGIN
  DELETE FROM holycow_runtime.feedback WHERE id='setup-test-feedback';
  RAISE EXCEPTION 'Worker unexpectedly deleted append-only feedback';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
  UPDATE holycow_runtime.flight_reviews SET note='Changed' WHERE job='setup-test-job';
  RAISE EXCEPTION 'Worker unexpectedly rewrote review history';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
  PERFORM id FROM cattle.organization;
  RAISE EXCEPTION 'Runtime worker unexpectedly accessed cattle data';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET ROLE;

SET LOCAL ROLE anon;
DO $$ BEGIN
 BEGIN
  PERFORM id FROM holycow_runtime.messages;
  RAISE EXCEPTION 'Anonymous runtime access unexpectedly allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET ROLE;
SET LOCAL ROLE authenticated;
DO $$ BEGIN
 BEGIN
  PERFORM id FROM holycow_runtime.flight_jobs;
  RAISE EXCEPTION 'Authenticated browser runtime access unexpectedly allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET ROLE;

DO $$ BEGIN
 IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE n.nspname='holycow_runtime' AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity) <> 15 THEN
  RAISE EXCEPTION 'Expected 15 runtime tables with forced RLS';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM storage.buckets WHERE id='holycow-demo' AND NOT public AND file_size_limit=52428800) THEN
  RAISE EXCEPTION 'Private demo bucket missing or incorrectly configured';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_policies WHERE schemaname='storage' AND tablename='objects'
     AND policyname='holycow_demo_browser_guard' AND permissive='RESTRICTIVE' AND roles @> ARRAY['anon','authenticated']::name[]) THEN
  RAISE EXCEPTION 'Demo storage browser guard missing';
 END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='holycow_runtime_worker' AND (rolcanlogin OR rolbypassrls OR rolsuper)) THEN
  RAISE EXCEPTION 'Runtime permission group is overprivileged';
 END IF;
END $$;
SELECT 'PASS: runtime writes, immutable feedback/reviews, cattle isolation, browser denial, forced RLS and private bucket' AS result;
ROLLBACK;

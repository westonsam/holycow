"""Generate a private SQL file for Supabase SQL Editor; never print its password."""
from pathlib import Path
import os
import secrets


def main():
    folder = Path.home()/'.holycow-setup'
    folder.mkdir(mode=0o700,exist_ok=True)
    path = folder/'supabase-login.sql'
    if path.exists():
        raise SystemExit('Private SQL already exists: '+str(path)+'. Reuse it rather than rotating a working credential.')
    password = secrets.token_urlsafe(48)
    sql = """-- Private credential setup: run in Supabase SQL Editor. Do not commit/share.
BEGIN;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='holycow_demo_app') THEN
  CREATE ROLE holycow_demo_app LOGIN NOINHERIT NOBYPASSRLS;
 END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='holycow_demo_app'
           AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls))
    OR EXISTS(SELECT 1 FROM pg_auth_members m JOIN pg_roles child ON child.oid=m.member
              JOIN pg_roles parent ON parent.oid=m.roleid
              WHERE child.rolname='holycow_demo_app' AND parent.rolname<>'holycow_runtime_worker') THEN
  RAISE EXCEPTION 'Existing login has unexpected privileges; inspect before proceeding';
 END IF;
END $$;
ALTER ROLE holycow_demo_app LOGIN NOINHERIT NOBYPASSRLS PASSWORD '%s';
GRANT holycow_runtime_worker TO holycow_demo_app;
COMMIT;
""" % password
    fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:
        stream.write(sql)
    print('Private SQL created at '+str(path))
    print('Open it in the Cloud Shell editor and run its contents in Supabase SQL Editor.')
    print('Use its generated password with username holycow_demo_app in the SESSION pooler connection URL.')
    print('Do not paste the SQL/password into chat. Delete the private file after configuration succeeds.')


if __name__=='__main__':
    main()

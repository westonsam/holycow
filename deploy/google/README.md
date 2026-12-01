# HolyCow on Google Cloud Run

Project: `holycow-515221`. Region: `us-central1`.

## Deployment status — November 20, 2026

The operator completed deployment and reported a passing `smoke.py` check:
cloud health, gateway authorization, Supabase persistence, private Storage
retrieval and a Cloud Tasks prepared-results job. Backend origin:
`https://holycow-backend-l2zloecnrq-uc.a.run.app`.

The public health endpoint is `/health`. Cloud Run reserves some paths ending
in `z`, so do not change it back to `/healthz`.

The backend currently uses the simulator and local phrase fallback. Website
version 8 is published with a permanent server-side gateway connection. Its
HTTP integration check passed: notification health, prepared-results job
completion/reload, video range retrieval and foreign-origin write rejection.
Neither cloud binding appears in the built client assets. Live inference and
Telegram delivery still require separate checks.

This package runs the existing shared presentation demo with its state in
Supabase, assets in private Supabase Storage, and processing in Cloud Tasks HTTP
requests. It does not require the laptop launcher or a Cloudflare tunnel.

## What changes

- `backend.cloud_app` provides the gateway-compatible `/flight/*` and
  `/notifications/*` endpoints. The gateway and internal task credentials are
  separate. Telegram webhooks retain their existing secret validation; public
  video capabilities retain hashed tokens and expiry.
- `PostgresStore` reuses the existing notification state machine and its bounded
  SQL adapter. It uses the private `holycow_runtime` schema and restricted worker
  role. It never runs DDL or resets message state at a cold start.
- Cloud Tasks runs inbox processing, notification dispatch and inference while
  requests are active. Notification and flight queues each dispatch one task at
  a time. Dedicated PostgreSQL session locks prevent overlapping revisions from
  processing the same worker/job stream. Never use the transaction pooler.
- Requests commit their durable record before scheduling. Retrying the original
  request repairs a scheduling failure without duplicating the alert/job/inbox.
  Tasks may be delivered repeatedly. A completed job is reused; interrupted
  provider sends become `unknown`, not automatically resent. Interrupted inbox
  processing is retried under the worker lock.
- Cold-start assets are downloaded from the private demo bucket into a temporary
  checksum-verified cache. Results and reviews persist in Postgres. Model weights
  are packaged into the image; no untrusted user files or paths are accepted.
- The cloud reset endpoint retains review history and returns 409; start a new
  processing job instead. This intentionally differs from deleting local demo
  history. Live cattle identity/health assertions remain outside this demo.

## Costs to review

Cloud Run uses request-based billing with zero minimum instances, one maximum
instance, 2 CPUs and 4 GiB RAM. It sleeps when idle; the maximum instance setting
is not a dollar spending cap. No GPU is requested. Cold starts can take longer
because CPU inference dependencies are large. Resource sizing has not yet been
benchmarked on Cloud Run.

The monthly free allowances do not guarantee a zero bill. Cloud Build, Artifact
Registry image storage, Cloud Tasks, Secret Manager, logs, staging storage,
network traffic, and Supabase quotas are separate usage categories. The scripts
create those resources only when you run them. Use a Google billing budget;
alerts-only budgets do not stop spending. Source staging objects and container
image versions remain until cleaned up through the Google console.

References: [Cloud Run pricing](https://cloud.google.com/run/pricing),
[Cloud Run CPU billing](https://cloud.google.com/run/docs/configuring/billing-settings),
[Cloud Tasks HTTP delivery](https://cloud.google.com/tasks/docs/creating-http-target-tasks).

## 1. Upload this prepared source

On the laptop, the archive is built by:

```powershell
backend/.venv/Scripts/python.exe deploy/google/package.py
```

It contains only allowlisted source, synthetic assets, and the two model weight
files. No `.env`, database history, Git metadata, credentials, or virtual
environments are included. Upload `outputs/holycow-google.zip` through Cloud
Shell's Upload menu, then run:

```bash
unzip holycow-google.zip
cd holycow-google
python3 deploy/google/make_login.py
```

## 2. Provision the restricted database login

Open `~/.holycow-setup/supabase-login.sql` in the Cloud Shell editor. Copy its
contents into [Supabase SQL Editor](https://supabase.com/dashboard/project/enlvqgssvdrigffmlqvh/sql/new)
and run it. This creates/updates only the dedicated `holycow_demo_app` login with
membership in `holycow_runtime_worker`; it does not grant access to cattle.
The generated password is a secret. Do not paste it or the SQL into chat.

In the Supabase project's **Connect** dialog, choose **Session pooler**, port
5432. Use its displayed host and database, replacing the username with
`holycow_demo_app.enlvqgssvdrigffmlqvh` and its password with the generated
password. Append `?sslmode=require` if the URL has no query string. Do not use
the `postgres` administrator login or port 6543 transaction pooler.

Find the modern server key (`sb_secret_...`) under Supabase API keys. Keep it
private; the runtime uses it only for the fixed demo bucket. This key has broader
provider privileges than the SQL login and must never enter frontend code.

## 3. Configure secrets and upload demo assets

```bash
bash deploy/google/configure.sh
```

The script privately prompts for the database URL and Storage secret, saves them
to Google Secret Manager, generates gateway/task tokens, creates task queues,
and uploads/checksums the registered demo assets. It does not enable Telegram or
send messages. After success, delete the private credential setup file through
the Cloud Shell editor. Configuration is intentionally interactive; never run it
with shell tracing (`bash -x`).

## 4. Build, deploy and verify

```bash
bash deploy/google/deploy.sh
python3 deploy/google/smoke.py
```

The build may take several minutes. The scripts assume the signed-in account can
create the listed resources, assign the scoped IAM permissions and act as the
new service accounts. Missing organizational permissions require the project
administrator; do not substitute an administrator database URL.

The first deployment uses `simulator` and local feedback phrases. The smoke test
creates a durable prepared-results job, waits for Cloud Tasks and verifies its
result and notification API. It sends no messages. Do not describe this as
verified cloud hosting until that smoke test succeeds. Live inference needs a
separate test using `mode: inference`; it incurs active compute usage.

Local preparation checks: 30 notification/cloud tests and 16 Telegram regression
tests passed. A generated PostgreSQL SQL smoke test passed on the hosted Supabase
project and rolled back, covering the adapter's upserts, identity ordering and
bound-text handling. Shell syntax checks and Linux CPU wheel availability passed.
The container image build, driver connection as the dedicated LOGIN, Cloud Tasks
delivery and end-to-end cloud smoke test were subsequently completed by the
operator on November 20. Live inference still requires a separate check.

## 5. Connect the website and enable Telegram

After the cloud smoke test succeeds, configure these server-only Sites runtime
bindings, then publish the website connection update:

- `HOLYCOW_CLOUD_URL`: the verified Cloud Run HTTPS origin above.
- `HOLYCOW_GATEWAY_TOKEN`: the value of Google Secret Manager's
  `holycow-gateway`, stored as a Sites secret.

The website's `requireBackend()` prefers this permanent configuration over
the laptop registration. Incomplete or invalid cloud configuration returns an
error instead of falling back to a laptop. With neither cloud binding set, the
original laptop registration still expires after 90 seconds. Gateway tokens
must never enter public frontend variables. These scripts do not publish the
website.

Stop the laptop's Telegram poller before switching the bot. Add the bot token,
chat ID and a separate generated webhook secret to Google Secret Manager. Update
the Cloud Run environment to `HOLYCOW_MESSAGING_TRANSPORT=telegram`,
`HOLYCOW_LIVE_TELEGRAM_ENABLED=true`, `HOLYCOW_RECIPIENT_OPTED_IN=true`, and
`TELEGRAM_UPDATES_MODE=webhook`, with server-only secret mappings and the permanent
public HTTPS origin. Register Telegram's webhook only after the deployed service
accepts that exact secret. Live messaging and real LLM use remain disabled until
those settings are deliberately configured and tested.

No existing laptop history is imported automatically. New cloud data starts in
the prepared runtime schema. Existing local records remain on the laptop.

#!/usr/bin/env bash
# Run in Cloud Shell. Secrets are read without echo and piped to Secret Manager.
set -euo pipefail
set +x
umask 077
cd "$(dirname "$0")/../.."
PROJECT=holycow-515221
REGION=us-central1
gcloud config set project "$PROJECT"
gcloud services enable iam.googleapis.com
billing_enabled="$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)')"
if [[ "${billing_enabled,,}" != true ]]; then
  echo 'Billing must be enabled for this project.' >&2
  exit 1
fi
if ! gcloud iam service-accounts describe "holycow-runtime@$PROJECT.iam.gserviceaccount.com" >/dev/null 2>&1; then
  gcloud iam service-accounts create holycow-runtime --display-name='HolyCow backend'
fi
SA="holycow-runtime@$PROJECT.iam.gserviceaccount.com"
for queue in holycow-notifications holycow-flight; do
  if ! gcloud tasks queues describe "$queue" --location="$REGION" >/dev/null 2>&1; then
    gcloud tasks queues create "$queue" --location="$REGION" --max-concurrent-dispatches=1 \
      --max-dispatches-per-second=1 --max-attempts=5 --min-backoff=10s --max-backoff=300s
  fi
  gcloud tasks queues add-iam-policy-binding "$queue" --location="$REGION" \
    --member="serviceAccount:$SA" --role=roles/cloudtasks.enqueuer --quiet >/dev/null
done

save_secret() {
  local name="$1" value="$2"
  if ! gcloud secrets describe "$name" >/dev/null 2>&1; then
    printf '%s' "$value" | gcloud secrets create "$name" --replication-policy=automatic --data-file=- >/dev/null
  else
    printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  fi
  gcloud secrets add-iam-policy-binding "$name" --member="serviceAccount:$SA" \
    --role=roles/secretmanager.secretAccessor --quiet >/dev/null
}

echo 'Use the dedicated holycow_demo_app login, never the postgres administrator.'
echo 'Use the Supabase SESSION pooler on port 5432, with sslmode=require.'
IFS= read -r -s -p 'Supabase database connection URL (hidden): ' database_url
echo
HOLYCOW_DATABASE_URL="$database_url" python3 - <<'PY'
import os
from urllib.parse import urlparse
u=urlparse(os.environ['HOLYCOW_DATABASE_URL'])
if (u.scheme not in ('postgres','postgresql') or not u.username or not u.password
    or not u.username.startswith('holycow_demo_app') or u.port != 5432
    or not u.hostname or not u.hostname.endswith('.pooler.supabase.com')):
    raise SystemExit('Use the dedicated holycow_demo_app SESSION pooler URL on port 5432.')
PY
save_secret holycow-database "$database_url"
unset database_url
IFS= read -r -s -p 'Supabase server secret key (hidden, sb_secret_...): ' SUPABASE_SECRET_KEY
echo
if [[ "$SUPABASE_SECRET_KEY" != sb_secret_* ]]; then
  echo 'A modern server secret key is required; do not use a publishable key.' >&2
  exit 1
fi
export SUPABASE_SECRET_KEY
save_secret holycow-storage "$SUPABASE_SECRET_KEY"
python3 deploy/google/upload_assets.py
unset SUPABASE_SECRET_KEY
for name in gateway task; do
  if ! gcloud secrets describe "holycow-$name" >/dev/null 2>&1; then
    value="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
    save_secret "holycow-$name" "$value"
    unset value
  fi
done
echo 'Secrets and verified demo assets are ready. Next: bash deploy/google/deploy.sh'

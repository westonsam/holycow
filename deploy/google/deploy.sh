#!/usr/bin/env bash
# Builds and deploys the prepared demo. Review README.md costs before running.
set -euo pipefail
set +x
cd "$(dirname "$0")/../.."
PROJECT=holycow-515221
REGION=us-central1
REPO=holycow
SERVICE=holycow-backend
RUNTIME="holycow-runtime@$PROJECT.iam.gserviceaccount.com"
BUILD="holycow-build@$PROJECT.iam.gserviceaccount.com"
gcloud config set project "$PROJECT"
for secret in database storage gateway task; do
  gcloud secrets versions describe latest --secret="holycow-$secret" >/dev/null
done
if ! gcloud artifacts repositories describe "$REPO" --location="$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPO" --location="$REGION" --repository-format=docker
fi
if ! gcloud iam service-accounts describe "$BUILD" >/dev/null 2>&1; then
  gcloud iam service-accounts create holycow-build --display-name='HolyCow image builds'
fi
gcloud artifacts repositories add-iam-policy-binding "$REPO" --location="$REGION" \
  --member="serviceAccount:$BUILD" --role=roles/artifactregistry.writer --quiet >/dev/null
for role in logging.logWriter storage.objectViewer; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$BUILD" \
    --role="roles/$role" --quiet >/dev/null
done
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$REPO/backend:$(date -u +%Y%m%d%H%M%S)"
gcloud builds submit . --region="$REGION" --config=deploy/google/cloudbuild.yaml \
  --service-account="projects/$PROJECT/serviceAccounts/$BUILD" \
  --default-buckets-behavior=regional-user-owned-bucket --substitutions="_IMAGE=$IMAGE"

URL="$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)' 2>/dev/null || true)"
BOOTSTRAP_URL="${URL:-https://bootstrap.invalid}"
gcloud run deploy "$SERVICE" --region="$REGION" --image="$IMAGE" \
  --service-account="$RUNTIME" --allow-unauthenticated --port=8080 \
  --cpu=2 --memory=4Gi --concurrency=4 --min=0 --max=1 --timeout=1800 \
  --cpu-throttling --no-cpu-boost \
  --set-secrets=HOLYCOW_DATABASE_URL=holycow-database:latest,SUPABASE_SECRET_KEY=holycow-storage:latest,HOLYCOW_GATEWAY_TOKEN=holycow-gateway:latest,HOLYCOW_NOTIFICATIONS_TOKEN=holycow-gateway:latest,HOLYCOW_TASK_TOKEN=holycow-task:latest \
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_REGION=$REGION,HOLYCOW_CLOUD_URL=$BOOTSTRAP_URL,SUPABASE_URL=https://enlvqgssvdrigffmlqvh.supabase.co,HOLYCOW_MESSAGING_TRANSPORT=simulator,HOLYCOW_FEEDBACK_AGENT=commands,TELEGRAM_UPDATES_MODE=webhook"
URL="$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')"
gcloud run services update "$SERVICE" --region="$REGION" \
  --update-env-vars="HOLYCOW_CLOUD_URL=$URL,HOLYCOW_PUBLIC_BACKEND_URL=$URL"
curl --fail --silent --show-error "$URL/health"
echo
echo "Cloud backend: $URL"
echo 'Next: run python3 deploy/google/smoke.py, then connect the website and Telegram.'
echo 'This initial deployment uses the simulator and does not send Telegram messages.'

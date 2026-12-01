"""Cloud Tasks REST client using the Cloud Run service account, never a key file."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
import time
import httpx


class Tasks:
    def __init__(self):
        self.project = os.environ['GOOGLE_CLOUD_PROJECT']
        self.region = os.environ.get('GOOGLE_CLOUD_REGION', 'us-central1')
        self.origin = os.environ['HOLYCOW_CLOUD_URL'].rstrip('/')
        self.token = os.environ['HOLYCOW_TASK_TOKEN']
        self.parent = f'projects/{self.project}/locations/{self.region}/queues/holycow-'

    def enqueue(self, operation, *, when=None, identity=None):
        kind = operation.get('operation')
        if kind not in ('flight','notifications'):
            raise ValueError('Unknown cloud operation')
        parent = self.parent+kind
        with httpx.Client(timeout=15, trust_env=False) as client:
            credentials = client.get('http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token',
                                     headers={'Metadata-Flavor': 'Google'})
            if credentials.status_code != 200:
                raise RuntimeError('Cloud task credentials unavailable')
            task = {'dispatchDeadline': '1800s', 'httpRequest': {
                'httpMethod': 'POST', 'url': self.origin+'/internal/task',
                'headers': {'Content-Type': 'application/json', 'Authorization': 'Bearer '+self.token},
                'body': base64.b64encode(json.dumps(operation).encode()).decode(),
            }}
            if when is not None:
                task['scheduleTime'] = datetime.fromtimestamp(max(time.time(), when), timezone.utc).isoformat()
            if identity:
                task['name'] = parent+'/tasks/'+hashlib.sha256(identity.encode()).hexdigest()
            result = client.post('https://cloudtasks.googleapis.com/v2/'+parent+'/tasks',
                headers={'Authorization': 'Bearer '+credentials.json()['access_token']}, json={'task': task})
            if result.status_code not in (200, 201) and not (identity and result.status_code == 409):
                # Error bodies can include credentials or task payloads.
                raise RuntimeError('Could not schedule cloud processing; retry the request')

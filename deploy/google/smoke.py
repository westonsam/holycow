"""Cloud Shell smoke test. Loads bearer token internally, never prints it."""
import json
import subprocess
import time
import urllib.request
import uuid


def main():
    args = ['--project=holycow-515221']
    origin = subprocess.check_output(['gcloud','run','services','describe','holycow-backend','--region=us-central1','--format=value(status.url)',*args],text=True).strip()
    token = subprocess.check_output(['gcloud','secrets','versions','access','latest','--secret=holycow-gateway',*args],text=True).strip()
    def call(path, body=None):
        request = urllib.request.Request(origin+path,data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=90) as response:
            return json.load(response)
    assert call('/health')['ready'] is True
    job = call('/flight/jobs',{'assetId':'scene-flight','mode':'precomputed','requestId':uuid.uuid4().hex})['data']
    for _ in range(60):
        result = call('/flight/jobs/'+job['id'])['data']
        if result['state'] in ('completed','failed'):
            break
        time.sleep(5)
    assert result['state']=='completed','Prepared-results cloud task did not complete'
    assert result['result']['frames'],'Cloud result is empty'
    assert call('/notifications/v1/notifications')['data']['health']['ready'] is True
    print('PASS: cloud health, gateway authentication, Supabase persistence, Storage retrieval and Cloud Tasks prepared-results job.')
    print('Live inference and Telegram sending are separate checks; no message was sent.')


if __name__=='__main__':
    main()

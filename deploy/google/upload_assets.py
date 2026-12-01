"""Upload registered synthetic assets only. Run in Cloud Shell before deployment."""
import hashlib
import json
import os
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def main():
    secret = os.environ['SUPABASE_SECRET_KEY']
    base = 'https://enlvqgssvdrigffmlqvh.supabase.co/storage/v1/object'
    manifest = json.loads((ROOT/'deploy/google/assets.json').read_text())
    for key, entry in manifest.items():
        source = ROOT/'deploy/google/upload'/key
        data = source.read_bytes()
        if len(data)!=entry['size'] or hashlib.sha256(data).hexdigest()!=entry['sha256']:
            raise ValueError('Local asset does not match its registered checksum: '+key)
        request = urllib.request.Request(base+'/holycow-demo/'+key, data=data, method='POST', headers={
            'apikey':secret,'Authorization':'Bearer '+secret,'Content-Type':entry['type'],'x-upsert':'true'})
        with urllib.request.urlopen(request,timeout=90) as response:
            if response.status not in (200,201):
                raise RuntimeError('Storage upload failed')
        verify = urllib.request.Request(base+'/authenticated/holycow-demo/'+key,
            headers={'apikey':secret,'Authorization':'Bearer '+secret})
        with urllib.request.urlopen(verify,timeout=90) as response:
            uploaded = response.read(entry['size']+1)
        if hashlib.sha256(uploaded).hexdigest()!=entry['sha256']:
            raise ValueError('Uploaded checksum mismatch: '+key)
        print('Verified '+key)


if __name__=='__main__':
    main()

"""Fixed, checksum-verified demo assets from the private Supabase bucket."""
import hashlib
import json
import os
from pathlib import Path
import threading
import uuid
import httpx

ROOT = Path(__file__).resolve().parents[1]


class Assets:
    def __init__(self, directory=None):
        self.root = Path(directory or '/tmp/holycow-assets')
        self.manifest = json.loads((ROOT / 'deploy/google/assets.json').read_text())
        self.base = os.environ['SUPABASE_URL'].rstrip('/')+'/storage/v1/object/authenticated/holycow-demo/'
        self.key = os.environ['SUPABASE_SECRET_KEY']
        self.lock = threading.Lock()

    def get(self, key):
        entry = self.manifest[key]  # Fixed manifest only, never a request-supplied URL.
        path = self.root / key
        with self.lock:
            if path.is_file() and self.digest(path) == entry['sha256']:
                return path
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name+'.'+uuid.uuid4().hex+'.partial')
            try:
                with httpx.stream('GET', self.base+key,
                        headers={'apikey': self.key, 'Authorization': 'Bearer '+self.key},
                        timeout=90, follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise ValueError('Cloud demo asset unavailable')
                    size = 0
                    with temporary.open('wb') as target:
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > entry['size']:
                                raise ValueError('Cloud demo asset exceeds its registered size')
                            target.write(chunk)
                if size != entry['size'] or self.digest(temporary) != entry['sha256']:
                    raise ValueError('Cloud demo asset checksum mismatch')
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return path

    @staticmethod
    def digest(path):
        with path.open('rb') as source:
            return hashlib.file_digest(source, 'sha256').hexdigest()

    def motion(self):
        for name in ('manifest.json', 'prepared.json', 'playback.mp4'):
            self.get('motion/'+name)
        return self.root / 'motion'

    def evidence(self):
        self.get('telegram/demo-scene.mp4')
        self.get('telegram/manifest.json')
        return self.root / 'telegram'

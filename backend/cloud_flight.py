"""Durable demo jobs. Cloud Tasks owns execution; no detached Python threads."""
import json
from pathlib import Path
import tempfile
import uuid
from ml.demo_service import Problem, ID
from .postgres import FLIGHT_LOCK


class Flights:
    def __init__(self, database, tasks, assets):
        self.db, self.tasks, self.assets = database, tasks, assets

    def get(self, job_id):
        if not ID.fullmatch(job_id):
            raise Problem('Invalid job ID')
        with self.db.connect() as db:
            job = db.execute('SELECT * FROM flight_jobs WHERE id=?', (job_id,)).fetchone()
            if not job:
                raise Problem('Job not found', 404)
            reviews = [dict(r) for r in db.execute('SELECT seq,job,detection,action,note,created FROM flight_reviews WHERE job=? ORDER BY seq', (job_id,))]
        return {'id': job['id'], 'mode': job['mode'], 'state': job['state'],
                'progress': job['progress'], 'error': job['error'], 'created': job['created'].isoformat(),
                'result': json.loads(job['result']) if job['result'] else None,
                'reviews': [{**r, 'created': r['created'].isoformat()} for r in reviews]}

    def list(self):
        with self.db.connect() as db:
            jobs = db.execute('SELECT id FROM flight_jobs ORDER BY created DESC,sequence DESC LIMIT 50').fetchall()
        result = []
        for row in jobs:
            job = self.get(row['id'])
            summary = {key: job['result'][key] for key in ('duration','trackCount')} if job['result'] else None
            result.append({**job, 'result': None, 'summary': summary})
        return result

    def start(self, body):
        if (not isinstance(body, dict) or set(body) != {'assetId','mode','requestId'}
                or body['assetId'] != 'scene-flight' or body['mode'] not in ('inference','precomputed')
                or not isinstance(body['requestId'],str) or not ID.fullmatch(body['requestId'])):
            raise Problem('Select a prepared flight and processing mode')
        with self.db.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute("SELECT id FROM flight_jobs WHERE request_id=? OR state IN ('queued','running') ORDER BY created LIMIT 1", (body['requestId'],)).fetchone()
            job_id = old['id'] if old else uuid.uuid4().hex
            if not old:
                db.execute("INSERT INTO flight_jobs(id,mode,state,request_id) VALUES (?,?,'queued',?)", (job_id,body['mode'],body['requestId']))
        # Retrying the same HTTP request repairs a failed enqueue after commit.
        if self.get(job_id)['state'] in ('queued','running'):
            self.tasks.enqueue({'operation':'flight','id':job_id}, identity='flight-'+job_id)
        return self.get(job_id)

    def run(self, job_id):
        with self.db.exclusive(FLIGHT_LOCK):
            job = self.get(job_id)
            if job['state'] in ('completed','failed'):
                return
            with self.db.connect() as db:
                db.execute("UPDATE flight_jobs SET state='running',error=NULL WHERE id=?", (job_id,))
            try:
                motion = self.assets.motion()
                if job['mode'] == 'precomputed':
                    result = json.loads((motion/'prepared.json').read_text())
                else:
                    import subprocess
                    import sys
                    with tempfile.TemporaryDirectory(prefix='holycow-inference-') as work:
                        output = Path(work)/'result.json'
                        # Fixed executable, pipeline and source; no caller paths or shell.
                        subprocess.run([sys.executable,'-u',str(Path(__file__).resolve().parents[1]/'ml/motion_pipeline.py'),
                                        str(motion/'playback.mp4'),'--output',str(output)],
                                       check=True, timeout=1500)
                        result = json.loads(output.read_text())
                expected = json.loads((motion/'manifest.json').read_text())['playbackSha256']
                if result['provenance']['sourceSha256'] != expected:
                    raise ValueError('Results do not match the registered video')
                with self.db.connect() as db:
                    db.execute("UPDATE flight_jobs SET state='completed',progress=1,result=? WHERE id=?", (json.dumps(result),job_id))
            except Exception:
                # Persist a terminal failure. No automatic expensive inference reruns.
                with self.db.connect() as db:
                    db.execute("UPDATE flight_jobs SET state='failed',error='Cloud processing failed. Start a new job or use prepared results.' WHERE id=?", (job_id,))

    def review(self, job_id, body):
        if (not isinstance(body,dict) or set(body) != {'detectionId','action','note','expectedSeq'}
                or not isinstance(body['detectionId'],str) or body['action'] not in ('flag','resolve','reject')
                or not isinstance(body['note'],str) or not 1 <= len(body['note'].strip()) <= 2000
                or type(body['expectedSeq']) is not int):
            raise Problem('Choose an action and add a note (1–2000 characters)')
        with self.db.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            job = self.get(job_id)
            if job['state'] != 'completed' or not any(d['id']==body['detectionId'] for f in job['result']['frames'] for d in f['detections']):
                raise Problem('Detection not found',404)
            history = [r for r in job['reviews'] if r['detection']==body['detectionId']]
            last = history[-1] if history else None
            if body['expectedSeq'] != (last['seq'] if last else 0):
                raise Problem('Review changed. Reload before saving.',409)
            if (body['action']=='flag' and last and last['action']=='flag') or (body['action']!='flag' and (not last or last['action']!='flag')):
                raise Problem('Flag this observation before resolving or rejecting it',409)
            db.execute('INSERT INTO flight_reviews(job,detection,action,note) VALUES (?,?,?,?)', (job_id,body['detectionId'],body['action'],body['note'].strip()))
        return self.get(job_id)

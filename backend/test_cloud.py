import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from .cloud_app import create_app
from .config import Settings
from .postgres import translate, Row
from .store import Store

GATEWAY = 'cloud-test-gateway-token-long-enough-for-tests'
TASK = 'cloud-test-task-token-distinct-and-long-enough'


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root/'telegram').mkdir()
        (root/'telegram/demo-scene.mp4').write_bytes(b'fake-test-video')
        (root/'telegram/manifest.json').write_text(json.dumps({'demo-scene':{'file':'demo-scene.mp4','simulationOnly':True}}))
        self.settings = Settings(database=str(root/'state.sqlite3'),api_token='private-notification-test-token-long-enough',
            evidence_directory=str(root/'telegram'),transport='telegram',recipient_opted_in=True,
            telegram_enabled=True,telegram_token='123456789:'+('t'*30),telegram_chat_id='123456789',
            telegram_updates='webhook',telegram_webhook_secret='w'*40,public_url='https://cloud.example')
        self.store = Store(self.settings)
        self.tasks = MagicMock()
        self.flights = MagicMock()
        self.flights.list.return_value = []
        assets = MagicMock(root=root)
        self.env = patch.dict('os.environ',{'HOLYCOW_TASK_TOKEN':TASK,'HOLYCOW_GATEWAY_TOKEN':GATEWAY})
        self.env.start()
        self.client = TestClient(create_app(self.settings,store=self.store,tasks=self.tasks,assets=assets,flights=self.flights))

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def test_cloud_health_is_public_and_reports_unavailable_storage(self):
        with patch.object(self.store, 'health', return_value={'ready': True}):
            response = self.client.get('/health')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['ready'])
        with patch.object(self.store, 'health', side_effect=RuntimeError('unavailable')):
            response = self.client.get('/health')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {'ready': False})

    def test_gateway_surface_and_task_auth_are_separate(self):
        self.assertEqual(self.client.get('/flight/jobs').status_code,401)
        headers = {'Authorization':'Bearer '+GATEWAY}
        self.assertEqual(self.client.get('/flight/jobs',headers=headers).json(),{'data':[]})
        self.assertEqual(self.client.post('/internal/task',headers=headers,json={'operation':'notifications'}).status_code,401)
        self.assertEqual(self.client.post('/notifications/v1/sample',headers=headers,json={}).status_code,404)
        self.assertEqual(self.client.get('/flight/jobs',headers={**headers,'Origin':'https://evil.example'}).status_code,403)

    def test_demo_is_saved_before_task_and_retry_is_idempotent(self):
        headers = {'Authorization':'Bearer '+GATEWAY}
        body = {'requestId':'a'*32}
        self.tasks.enqueue.side_effect = RuntimeError('test queue unavailable')
        self.assertEqual(self.client.post('/notifications/v1/telegram-demo',headers=headers,json=body).status_code,503)
        self.assertEqual(len(self.store.snapshot()['alerts']),1)
        self.tasks.enqueue.side_effect = None
        response = self.client.post('/notifications/v1/telegram-demo',headers=headers,json=body)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(self.store.snapshot()['alerts']),1)
        self.tasks.enqueue.assert_called_with({'operation':'notifications'})
        self.assertEqual(self.store.snapshot()['messages'][0]['state'],'queued')

    def test_webhook_auth_and_durable_inbox_before_scheduling(self):
        update = {'update_id':1,'message':{'message_id':1,'chat':{'id':123456789,'type':'private'},
                    'from':{'id':123456789,'is_bot':False},'text':'Where is cow 718?'}}
        self.assertEqual(self.client.post('/webhooks/telegram',json=update).status_code,403)
        self.tasks.enqueue.assert_not_called()
        headers = {'X-Telegram-Bot-Api-Secret-Token':'w'*40}
        self.tasks.enqueue.side_effect = RuntimeError('test queue failure')
        self.assertEqual(self.client.post('/webhooks/telegram',headers=headers,json=update).status_code,503)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM inbox').fetchone()[0],1)
        self.tasks.enqueue.side_effect = None
        self.assertEqual(self.client.post('/webhooks/telegram',headers=headers,json=update).status_code,200)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM inbox').fetchone()[0],1)

    def test_flight_request_returns_durable_job_without_inline_inference(self):
        self.flights.start.return_value = {'id':'a'*32,'state':'queued'}
        body = {'assetId':'scene-flight','mode':'inference','requestId':'b'*32}
        response = self.client.post('/flight/jobs',headers={'Authorization':'Bearer '+GATEWAY},json=body)
        self.assertEqual(response.status_code,200)
        self.flights.start.assert_called_once_with(body)
        self.flights.run.assert_not_called()
        response = self.client.post('/internal/task',headers={'Authorization':'Bearer '+TASK},json={'operation':'flight','id':'a'*32})
        self.assertEqual(response.status_code,200)
        self.flights.run.assert_called_once_with('a'*32)

    def test_sql_dialect_preserves_values_and_identity_columns(self):
        self.assertIn('ON CONFLICT(sender,alert) DO UPDATE',translate('INSERT OR REPLACE INTO pending VALUES (?,?,?,?,?,?)'))
        self.assertIn('ON CONFLICT(sid,state) DO NOTHING',translate('INSERT OR IGNORE INTO delivery_events VALUES (?,?,?)'))
        self.assertIn('feedback(id,alert,inbox_sid,verdict,note,method,agent_version,created)',translate('INSERT INTO feedback VALUES (?,?,?,?,?,?,?,?)'))
        self.assertEqual(translate("SELECT id FROM alerts WHERE event LIKE 'telegram-demo:%' AND id=?"),
                         "SELECT id FROM alerts WHERE event LIKE 'telegram-demo:%%' AND id=%s")
        self.assertIn('GREATEST(telegram_offsets.next_update,excluded.next_update)',translate('UPDATE telegram_offsets SET next_update=MAX(next_update,excluded.next_update)'))
        self.assertEqual(translate('SELECT f.rowid FROM feedback f'),'SELECT f.sequence FROM feedback f')
        row = Row([('id','test'),('state','queued')])
        self.assertEqual(row[0],row['id'])
        self.assertEqual(dict(row),{'id':'test','state':'queued'})


if __name__=='__main__':
    unittest.main()

"""Cloud Run entrypoint: authenticated demo API, webhook and task-driven work."""
from dataclasses import replace
import hmac
import json
import os
import time
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from .app import create_app as notification_app, limited_body
from .cloud_assets import Assets
from .cloud_flight import Flights
from .cloud_tasks import Tasks
from .config import Settings
from .delivery import Worker
from .postgres import Busy, PostgresStore, WORKER_LOCK
from ml.demo_service import Problem


def create_app(settings=None, store=None, tasks=None, assets=None, flights=None):
    settings = settings or Settings.from_env()
    if not settings.database_url and store is None:
        raise ValueError('Cloud Run requires HOLYCOW_DATABASE_URL; local SQLite is not durable')
    if settings.transport == 'telegram' and settings.telegram_updates != 'webhook':
        raise ValueError('Cloud Run requires Telegram webhook mode')
    settings.validate()
    tasks = tasks or Tasks()
    task_token = os.environ['HOLYCOW_TASK_TOKEN']
    gateway_token = os.environ['HOLYCOW_GATEWAY_TOKEN']
    if len(task_token) < 32 or len(gateway_token) < 32 or task_token == gateway_token:
        raise ValueError('Configure distinct random task and gateway tokens of at least 32 characters')
    assets = assets or Assets()
    settings = replace(settings, evidence_directory=str(assets.root/'telegram'))
    store = store or PostgresStore(settings)
    flights = flights or Flights(store.db,tasks,assets)
    notifications = notification_app(settings,start_worker=False,store=store)
    worker = Worker(store)
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

    @app.exception_handler(Problem)
    async def problem(request, error):
        return JSONResponse({'error':{'message':str(error)}},status_code=error.status)

    @app.middleware('http')
    async def control(request, call_next):
        path = request.url.path
        # The externally callable surface is explicit. No trusted ingestion or
        # simulator control endpoint is added to the shared presentation dashboard.
        if path == '/health':
            return await call_next(request)
        if path == '/internal/task':
            expected = task_token
        elif path.startswith('/webhooks/') or path.startswith('/v/'):
            # Mounted notification app validates webhook signature/secret and
            # opaque video capability; no gateway credential is expected here.
            return await call_next(request)
        else:
            expected = gateway_token
        if not hmac.compare_digest(request.headers.get('authorization','').encode(),('Bearer '+expected).encode()):
            return JSONResponse({'error':{'message':'Backend authentication required'}},status_code=401)
        if request.headers.get('origin'):
            return JSONResponse({'error':{'message':'Use the dashboard'}},status_code=403)
        allowed = (path=='/internal/task' or path.startswith('/flight/') or
                   (request.method=='GET' and (path=='/notifications/v1/notifications' or path.startswith('/notifications/v/'))) or
                   (request.method=='POST' and path=='/notifications/v1/telegram-demo'))
        if not allowed:
            return JSONResponse({'error':{'message':'Unknown demo operation'}},status_code=404)
        if path.startswith('/notifications/'):
            request.scope['headers'] = [(k,v) for k,v in request.scope['headers'] if k.lower()!=b'authorization']+[
                (b'authorization',('Bearer '+settings.api_token).encode())]
        if ((request.method=='POST' and path=='/notifications/v1/telegram-demo')
                or (request.method=='GET' and path.startswith('/notifications/v/'))):
            from starlette.concurrency import run_in_threadpool
            await run_in_threadpool(assets.evidence)
        response = await call_next(request)
        if request.method=='POST' and response.status_code < 300 and path=='/notifications/v1/telegram-demo':
            try:
                tasks.enqueue({'operation':'notifications'})
            except Exception:
                return JSONResponse({'error':{'message':'Alert saved; scheduling failed. Retry the same request.'}},status_code=503)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/health')
    def health():
        try:
            return store.health()
        except Exception:
            return JSONResponse({'ready':False},status_code=503)

    @app.post('/internal/task')
    async def task(request: Request):
        operation = json.loads(await limited_body(request))
        from starlette.concurrency import run_in_threadpool
        try:
            if operation == {'operation':'notifications'}:
                await run_in_threadpool(drain)
            elif isinstance(operation,dict) and set(operation)=={'operation','id'} and operation['operation']=='flight':
                await run_in_threadpool(flights.run,operation['id'])
            else:
                raise HTTPException(400,'Unknown task')
        except Busy:
            raise HTTPException(503,'Worker busy; retry task')
        return {'ok':True}

    def drain():
        with store.db.exclusive(WORKER_LOCK):
            store.recover_worker()
            deadline = time.monotonic()+20
            while time.monotonic()<deadline:
                due = store.pending_work()
                if due is None:
                    return
                if due > time.time():
                    tasks.enqueue({'operation':'notifications'},when=due)
                    return
                worker.tick()
            if store.pending_work() is not None:
                tasks.enqueue({'operation':'notifications'})

    @app.get('/flight/jobs')
    def list_jobs():
        return {'data':flights.list()}

    @app.post('/flight/jobs')
    async def start_job(request: Request):
        from starlette.concurrency import run_in_threadpool
        return {'data':await run_in_threadpool(flights.start,json.loads(await limited_body(request)))}

    @app.get('/flight/jobs/{job_id}')
    def get_job(job_id: str):
        return {'data':flights.get(job_id)}

    @app.post('/flight/jobs/{job_id}/reviews')
    async def review(job_id: str, request: Request):
        from starlette.concurrency import run_in_threadpool
        return {'data':await run_in_threadpool(flights.review,job_id,json.loads(await limited_body(request)))}

    @app.post('/flight/reset')
    def reset():
        raise HTTPException(409,'Cloud review history is retained. Start a new processing job instead.')

    @app.get('/flight/assets/{name}')
    def video(name: str):
        key = {'scene-video':'motion/playback.mp4','reference-video':'motion/reference.mp4'}.get(name)
        if not key:
            raise HTTPException(404,'Unknown asset')
        return FileResponse(assets.get(key),media_type='video/mp4',headers={'Cache-Control':'private, no-store'})

    # Make the public notification capabilities/webhooks available at the same
    # origin as Telegram's registered URL, without exposing the private API.
    @app.api_route('/webhooks/{rest:path}',methods=['POST'])
    async def webhook(rest: str, request: Request):
        from starlette.responses import Response
        import httpx
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=notifications),base_url='http://internal') as client:
            response = await client.post('/webhooks/'+rest,content=await limited_body(request),headers=dict(request.headers))
        if response.status_code<300:
            try:
                tasks.enqueue({'operation':'notifications'})
            except Exception:
                raise HTTPException(503,'Inbox saved; scheduling failed. Provider should retry.')
        return Response(response.content,status_code=response.status_code,media_type=response.headers.get('content-type'))

    @app.get('/v/{token}')
    def evidence(token: str):
        import hashlib
        import re
        if not re.fullmatch(r'[A-Za-z0-9_-]{32}',token):
            raise HTTPException(404,'Video unavailable')
        with store.connect() as db:
            link = db.execute('SELECT expires FROM video_links WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        if not link:
            raise HTTPException(404,'Video unavailable')
        if link['expires']<=time.time():
            raise HTTPException(410,'Video link expired')
        assets.evidence()
        try:
            return FileResponse(store.video(token),media_type='video/mp4',headers={'Referrer-Policy':'no-referrer','Cache-Control':'no-store'})
        except TimeoutError:
            raise HTTPException(410,'Video link expired')
        except (ValueError,KeyError):
            raise HTTPException(404,'Video unavailable')

    app.mount('/notifications',notifications)
    return app

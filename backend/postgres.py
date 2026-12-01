"""Postgres persistence for the existing notification state machine.

Only the application's fixed SQL is adapted here. Values always remain bound
parameters. Migrations are applied separately; cold starts never reset queues.
Use a TLS direct or SESSION-pooler connection, not a transaction pooler.
"""
from contextlib import contextmanager
import re
from .store import Store

SCHEMA = 'holycow_runtime'
ROLE = 'holycow_runtime_worker'
SERIAL_LOCK = 7188870
WORKER_LOCK = 7188871
FLIGHT_LOCK = 7188765

UPSERTS = {
    'runtime': ('key,value', 'key'),
    'subscriptions': ('recipient,opted_out', 'recipient'),
    'routing': ('sender,body,expires', 'sender'),
    'pending': ('sender,alert,verdict,note,agent_version,expires', 'sender,alert'),
    'conversation': ('sender,alert,expires', 'sender'),
    'cow_lookup_context': ('sender,cow,expires', 'sender'),
}


def translate(query):
    if query.strip().upper() == 'BEGIN IMMEDIATE':
        return f'SELECT pg_advisory_xact_lock({SERIAL_LOCK})'
    # Every caller supplies a fixed query; never apply this function to user SQL.
    query = re.sub(r'\browid\b', 'sequence', query)
    query = query.replace('MAX(next_update,excluded.next_update)', 'GREATEST(telegram_offsets.next_update,excluded.next_update)')
    query = query.replace('MAX(next_attempt,?)', 'GREATEST(next_attempt,?)')
    replaced = re.match(r'INSERT OR REPLACE INTO (\w+) VALUES ', query, re.I)
    if replaced:
        table = replaced[1]
        columns, keys = UPSERTS[table]
        updates = ','.join(f'{col}=excluded.{col}' for col in columns.split(',') if col not in keys.split(','))
        query = query.replace(replaced[0], f'INSERT INTO {table}({columns}) VALUES ', 1)
        query += f' ON CONFLICT({keys}) DO UPDATE SET {updates}'
    if query.startswith('INSERT OR IGNORE INTO delivery_events'):
        query = query.replace('INSERT OR IGNORE', 'INSERT', 1)+' ON CONFLICT(sid,state) DO NOTHING'
    # The added identity sequence must not change the original eight values.
    query = query.replace('INSERT INTO feedback VALUES', 'INSERT INTO feedback(id,alert,inbox_sid,verdict,note,method,agent_version,created) VALUES')
    # psycopg placeholders require literal percent characters to be escaped.
    return query.replace('%', '%%').replace('?', '%s')


class Row(dict):
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def row_factory(cursor):
    columns = [col.name for col in cursor.description] if cursor.description else []
    return lambda values: Row(zip(columns, values))


class Connection:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, query, params=None):
        converted = translate(query)
        return self.raw.execute(converted, params) if params is not None else self.raw.execute(converted.replace('%%', '%'))


class Database:
    def __init__(self, url):
        self.url = url

    def open(self, *, autocommit=False):
        import psycopg
        # Require encrypted transport. Do not print connection errors/URLs.
        return psycopg.connect(self.url, sslmode='require', connect_timeout=10,
                               autocommit=autocommit, row_factory=row_factory)

    @contextmanager
    def connect(self):
        with self.open() as raw:
            raw.execute(f'SET LOCAL ROLE {ROLE}')
            raw.execute(f'SET LOCAL search_path = {SCHEMA}, pg_catalog')
            raw.execute("SET LOCAL statement_timeout = '30s'")
            yield Connection(raw)

    @contextmanager
    def exclusive(self, key):
        # Dedicated session survives the many short store transactions. The
        # session-pooler requirement is enforced by deployment instructions.
        with self.open(autocommit=True) as raw:
            held = raw.execute('SELECT pg_try_advisory_lock(%s)', (key,)).fetchone()[0]
            if not held:
                raise Busy('Another task is processing this operation')
            try:
                yield
            finally:
                raw.execute('SELECT pg_advisory_unlock(%s)', (key,))


class Busy(Exception):
    pass


class PostgresStore(Store):
    def __init__(self, settings):
        self.settings = settings
        self.db = Database(settings.database_url)
        with self.connect() as db:
            db.execute('SELECT id FROM alerts LIMIT 0')

    def connect(self):
        return self.db.connect()

    def health(self):
        # A serverless service has no continuously running heartbeat thread.
        with self.connect() as db:
            db.execute('SELECT 1')
        return {'ready': True, 'transport': self.settings.transport,
                'agent': 'openai' if self.settings.uses_llm else 'local fallback',
                'telegramConfigured': bool(self.settings.telegram_token and self.settings.telegram_chat_id),
                'telegramReceiverReady': bool(self.settings.transport == 'telegram' and self.settings.telegram_token and self.settings.telegram_updates == 'webhook'),
                'telegramUpdates': self.settings.telegram_updates, 'processing': 'cloud-tasks'}

    def recover_worker(self):
        # Call ONLY while holding WORKER_LOCK. A terminated send may already
        # have reached its provider. Never requeue it automatically.
        with self.connect() as db:
            db.execute("UPDATE messages SET state='unknown',error='Worker interrupted during send; reconcile with provider.' WHERE state='sending'")
            db.execute("UPDATE alerts SET state='unknown' WHERE id IN (SELECT alert FROM messages WHERE kind='alert' AND state='unknown')")
            db.execute("UPDATE inbox SET state='queued' WHERE state='processing'")

    def pending_work(self):
        with self.connect() as db:
            inbox = db.execute("SELECT 1 FROM inbox WHERE state='queued' LIMIT 1").fetchone()
            due = db.execute("SELECT min(next_attempt) AS due FROM messages WHERE direction='outgoing' AND state='queued'").fetchone()['due']
        return 0 if inbox else due

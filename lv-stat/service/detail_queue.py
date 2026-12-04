"""웹과 공유하는 SQLite 큐. 네트워크 밖의 짧은 트랜잭션만 사용한다."""
from contextlib import contextmanager
from decimal import Decimal
import fcntl
import os
from pathlib import Path
import sqlite3
import stat
import time
from uuid import uuid4

from detail_protocol import compact

SCHEMA = """
CREATE TABLE IF NOT EXISTS detail_jobs (
 cache_key TEXT PRIMARY KEY, subject_key TEXT NOT NULL, job_id TEXT NOT NULL,
 policy_version TEXT NOT NULL, focus_hash TEXT NOT NULL, evidence_hash TEXT NOT NULL,
 packet_json TEXT NOT NULL, status TEXT NOT NULL,
 result_json TEXT, error_code TEXT, attempt INTEGER NOT NULL DEFAULT 0,
 run_token TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS detail_jobs_pending ON detail_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS detail_spend (
 cache_key TEXT NOT NULL, attempt INTEGER NOT NULL, reserved_usd REAL NOT NULL,
 actual_usd REAL, created_at INTEGER NOT NULL,
 PRIMARY KEY(cache_key,attempt)
);
CREATE TABLE IF NOT EXISTS detail_runtime (
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
 reason TEXT, updated_at INTEGER NOT NULL
);
"""


def now():
    return time.time_ns() // 1_000_000


def directory(root):
    root = Path(root)
    if root.is_symlink() or root.parent.is_symlink():
        raise ValueError('invalid_storage')
    folder = root / 'detail'
    folder.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    return folder


def private_fd(path, create=False):
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT if create else 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('invalid_storage')
        if info.st_mode & 0o777 != 0o600:
            os.fchmod(fd, 0o600)
    except BaseException:
        os.close(fd)
        raise
    return fd


@contextmanager
def lock(root):
    with os.fdopen(private_fd(directory(root) / 'worker.lock', True), 'rb+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def connect(root):
    path = directory(root) / 'queue.sqlite'
    os.close(private_fd(path, True))
    for suffix in ('-wal', '-shm', '-journal'):
        try:
            os.close(private_fd(str(path) + suffix))
        except FileNotFoundError:
            pass
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA)
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def immediate(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def heartbeat(db, reason):
    db.execute('INSERT INTO detail_runtime VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET '
               'enabled=excluded.enabled,reason=excluded.reason,updated_at=excluded.updated_at',
               (int(reason is None), reason, now()))


def recover(db):
    db.execute("UPDATE detail_jobs SET status='failed',error_code='interrupted',run_token=NULL,"
               "result_json=NULL,updated_at=? WHERE status='running'", (now(),))


def block_queued(db, reason):
    db.execute("UPDATE detail_jobs SET status='blocked',error_code=?,updated_at=? WHERE status='queued'",
               (reason, now()))


def claim(db):
    with immediate(db):
        row = db.execute("SELECT * FROM detail_jobs WHERE status='queued' ORDER BY created_at,cache_key LIMIT 1").fetchone()
        if row is None:
            return None
        job = dict(row)
        job['run_token'] = uuid4().hex
        db.execute("UPDATE detail_jobs SET status='running',run_token=?,result_json=NULL,error_code=NULL,updated_at=? "
                   "WHERE cache_key=?", (job['run_token'], now(), job['cache_key']))
        return job


def available(db, budget, amount=0):
    # Convert the ledger's REAL dollars back to integer tenths of a micro-dollar before summing.
    row = db.execute('SELECT COALESCE(SUM(CAST(ROUND(COALESCE(actual_usd,reserved_usd)*10000000) AS INTEGER)),0),'
                     'MAX(actual_usd>reserved_usd) FROM detail_spend').fetchone()
    spent = Decimal(row[0]).scaleb(-7)
    maximum = Decimal(str(budget))
    return not row[1] and spent < maximum and spent + Decimal(str(amount)) <= maximum


def reserve(db, job, budget, amount):
    with immediate(db):
        row = db.execute("SELECT attempt FROM detail_jobs WHERE cache_key=? AND status='running' AND run_token=?",
                         (job['cache_key'], job['run_token'])).fetchone()
        if not row:
            return False
        if not available(db, budget, amount):
            finish(db, job, 'blocked', error='budget_exhausted')
            return False
        # The user may have deleted and later recreated this context. Its anonymous spend entries survive deletion.
        last = db.execute('SELECT COALESCE(MAX(attempt),0) FROM detail_spend WHERE cache_key=?',
                          (job['cache_key'],)).fetchone()[0]
        attempt = max(row[0], last) + 1
        token = uuid4().hex
        db.execute('INSERT INTO detail_spend(cache_key,attempt,reserved_usd,created_at) VALUES (?,?,?,?)',
                   (job['cache_key'], attempt, amount, now()))
        db.execute('UPDATE detail_jobs SET attempt=?,run_token=?,updated_at=? WHERE cache_key=?',
                   (attempt, token, now(), job['cache_key']))
    job.update(attempt=attempt, run_token=token)
    return True


def settle(db, job, amount):
    if amount is not None:
        db.execute('UPDATE detail_spend SET actual_usd=? WHERE cache_key=? AND attempt=? AND actual_usd IS NULL',
                   (amount, job['cache_key'], job['attempt']))


def finish(db, job, status, *, error=None, result=None):
    db.execute("UPDATE detail_jobs SET status=?,error_code=?,result_json=?,updated_at=?,run_token=NULL "
               "WHERE cache_key=? AND status='running' AND run_token=?", (status, error,
               compact(result) if result is not None else None, now(), job['cache_key'], job['run_token']))

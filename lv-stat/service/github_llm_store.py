"""GitHub Haiku의 영구 예약·정산 장부. 같은 요청은 재시작이나 경합 뒤에도 한 번만 보낸다."""
from collections.abc import Callable
from contextlib import closing, contextmanager
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3

from detail_protocol import compact
from detail_queue import immediate, private_fd
from github_llm_client import (GithubLLMError, MAX_INPUT, MAX_OUTPUT, Request, answer_text,
                               billed_tokens, checked_request, cost)

_DB_NAME = 'github-llm.sqlite3'
_MARKER = b'github-llm-ledger/1\n'
_HASH_CHECK = ("CHECK(typeof({0})='text' AND length(CAST({0} AS BLOB))=64 AND "
               "instr({0}, char(0))=0 AND {0} NOT GLOB '*[^0-9a-f]*')")
_SCHEMA = f"""CREATE TABLE calls (
    request_id TEXT NOT NULL PRIMARY KEY {_HASH_CHECK.format('request_id')},
    digest TEXT NOT NULL {_HASH_CHECK.format('digest')},
    input_bound INTEGER NOT NULL CHECK(typeof(input_bound)='integer' AND input_bound BETWEEN 1 AND {MAX_INPUT}),
    inputs INTEGER, outputs INTEGER,
    answer TEXT CHECK(answer IS NULL OR (typeof(answer)='text' AND json_valid(answer) AND json_type(answer)='object')),
    CHECK((inputs IS NULL AND outputs IS NULL AND answer IS NULL) OR
          (typeof(inputs)='integer' AND inputs BETWEEN 1 AND input_bound AND
           typeof(outputs)='integer' AND outputs BETWEEN 1 AND {MAX_OUTPUT}))
)"""
_STORAGE_ERRORS = (OSError, ValueError, RecursionError, sqlite3.Error)


def _file_fd(path, create=False):
    if not create and path.lstat().st_uid != os.geteuid():
        raise GithubLLMError('invalid_storage')
    return private_fd(path, create=create)


def _check_marker(root, directory, db_exists):
    path = root / 'initialized'
    if db_exists:
        with os.fdopen(_file_fd(path), 'rb') as handle:
            if handle.read(len(_MARKER) + 1) != _MARKER:
                raise GithubLLMError('invalid_storage')
    else:
        # 기존 표식 하나라도 남아 있으면 DB 유실이다. DB를 열기 전에 최초 표식을 내구화한다.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o600), 'wb') as handle:
            handle.write(_MARKER)
            handle.flush()
            os.fsync(handle.fileno())
        os.fsync(directory)


@contextmanager
def _transaction(root):
    """첫 생성과 기존 파일 손상을 구별한다. 네트워크를 기다릴 때는 모든 잠금을 놓는다."""
    root = Path(root).absolute()
    if root.parent.is_symlink():
        raise GithubLLMError('invalid_storage')
    root.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(directory).st_uid != os.geteuid():
            raise GithubLLMError('invalid_storage')
        os.fchmod(directory, 0o700)
        fcntl.flock(directory, fcntl.LOCK_EX)
        path = root / _DB_NAME
        exists = os.path.lexists(path)
        for suffix in ('-journal', '-wal', '-shm'):
            sidecar = path.with_name(path.name + suffix)
            if os.path.lexists(sidecar):
                if not exists:
                    raise GithubLLMError('invalid_storage')
                os.close(_file_fd(sidecar))
        _check_marker(root, directory, exists)
        os.close(_file_fd(path, create=not exists))
        with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, isolation_level=None)) as db, immediate(db):
            db.row_factory = sqlite3.Row
            if not exists:
                db.execute(_SCHEMA)
            else:
                definitions = [row[0] for row in db.execute('SELECT sql FROM sqlite_master WHERE sql IS NOT NULL')]
                if definitions != [_SCHEMA]:
                    raise GithubLLMError('invalid_storage')
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise GithubLLMError('invalid_storage')
            yield db
    finally:
        os.close(directory)


def _totals(db):
    row = db.execute(f"""
        SELECT count(*) AS calls, count(inputs) AS settled,
               coalesce(sum(inputs), 0) AS inputs, coalesce(sum(outputs), 0) AS outputs,
               coalesce(sum(CASE WHEN inputs IS NULL THEN input_bound + {5 * MAX_OUTPUT} ELSE 0 END), 0) AS held
        FROM calls
    """).fetchone()
    return dict(calls=row['calls'], confirmedCalls=row['settled'], reservedCalls=row['calls'] - row['settled'],
                inputTokens=row['inputs'], outputTokens=row['outputs'], confirmedUsd=format(cost(row['inputs'], row['outputs']), 'f'),
                reservedUsd=format(cost(row['held'], 0), 'f'))


def summary(root: Path) -> dict:
    try:
        with _transaction(root) as db:
            return _totals(db)
    except _STORAGE_ERRORS:
        raise GithubLLMError('invalid_storage') from None


def _result(state, reason=None, answer=None, reused=False):
    return dict(state=state, answer=answer, reason=reason, reused=reused)


def _reserve(root, request_id, request, budget, client):
    with _transaction(root) as db:
        old = db.execute('SELECT digest, inputs, answer FROM calls WHERE request_id=?', (request_id,)).fetchone()
        if old is not None:
            if old['digest'] != request.digest:
                return _result('unavailable', 'request_mismatch')
            if old['inputs'] is None:
                return _result('uncertain', 'unconfirmed_request', reused=True)
            if old['answer'] is None:
                return _result('unavailable', 'invalid_result', reused=True)
            answer = json.loads(old['answer'])
            if not isinstance(answer, dict):
                raise GithubLLMError('invalid_storage')
            return _result('confirmed', answer=answer, reused=True)
        if client is None:
            return _result('unavailable', 'no_client')
        totals = _totals(db)
        if Decimal(totals['confirmedUsd']) + Decimal(totals['reservedUsd']) + request.bound_usd > budget:
            return _result('unavailable', 'budget_exhausted')
        db.execute('INSERT INTO calls (request_id,digest,input_bound) VALUES (?,?,?)',
                   (request_id, request.digest, request.input_bound))
        return None


def execute(root: Path, request_id: str, request: Request, budget: Decimal, client,
            validate: Callable[[str], dict]) -> dict:
    try:
        if not isinstance(request_id, str) or not re.fullmatch('[0-9a-f]{64}', request_id):
            return _result('unavailable', 'invalid_request')
        if not isinstance(budget, Decimal) or not budget.is_finite() or budget <= 0:
            return _result('unavailable', 'invalid_budget')
        request = checked_request(request)
    except GithubLLMError:
        return _result('unavailable', 'invalid_request')
    try:
        reused_or_blocked = _reserve(root, request_id, request, budget, client)
    except _STORAGE_ERRORS:
        return _result('unavailable', 'invalid_storage')
    if reused_or_blocked is not None:
        return reused_or_blocked

    try:
        reply = client.messages.create(**request.kwargs)
    except Exception:
        return _result('uncertain', 'request_failed')
    try:
        inputs, outputs = billed_tokens(reply, request)
    except GithubLLMError:
        return _result('uncertain', 'invalid_usage')
    try:
        answer = validate(answer_text(reply))
        if not isinstance(answer, dict):
            raise ValueError
        encoded = compact(answer)
        answer = json.loads(encoded.encode('utf-8'))
    except Exception:
        answer, encoded = None, None

    try:
        with _transaction(root) as db:
            updated = db.execute('UPDATE calls SET inputs=?,outputs=?,answer=? '
                                 'WHERE request_id=? AND digest=? AND inputs IS NULL',
                                 (inputs, outputs, encoded, request_id, request.digest))
            if updated.rowcount != 1:
                raise GithubLLMError('invalid_storage')
    except _STORAGE_ERRORS:
        return _result('uncertain', 'invalid_storage')
    if answer is None:
        return _result('unavailable', 'invalid_result')
    return _result('confirmed', answer=answer)

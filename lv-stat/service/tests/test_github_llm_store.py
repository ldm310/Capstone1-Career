"""영구 장부와 호출 재개. 합성 메시지만 사용하며 네트워크에 연결하지 않는다."""
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import github_llm_client as api
import github_llm_store as store


def key(text):
    return hashlib.sha256(text.encode()).hexdigest()


def message(**changes):
    data = dict(model='claude-haiku-5-5-20261201', stop_reason='end_turn',
                content=[SimpleNamespace(type='text', text='{"original":"synthetic-model-output"}')],
                usage=SimpleNamespace(input_tokens=8, output_tokens=4))
    return SimpleNamespace(**dict(data, **changes))


def normalized(raw):
    if json.loads(raw)['original'] != 'synthetic-model-output':
        raise ValueError
    return {'verdict': 'yes'}


class GithubStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'durable'
        self.request = api.make_request('synthetic-system-private', {'line': 'synthetic-source-private'}, {'type': 'object'})
        self.create = Mock(return_value=message())
        self.client = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def execute(self, identity='x', request=None, budget=None, validate=normalized):
        return store.execute(self.root, key(identity), request or self.request,
                             self.request.bound_usd if budget is None else budget, self.client, validate)

    def test_commit_and_reuse_only_normalized_answer_and_settle_exact_cost(self):
        first = self.execute()
        self.assertEqual(first, dict(state='confirmed', answer={'verdict': 'yes'}, reason=None, reused=False))
        self.assertEqual(self.execute(), dict(first, reused=True))
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(self.create.call_args.kwargs, self.request.kwargs)
        counts = store.summary(self.root)
        self.assertEqual(set(counts), {'calls', 'confirmedCalls', 'reservedCalls', 'confirmedUsd',
                                       'reservedUsd', 'inputTokens', 'outputTokens'})
        self.assertEqual((counts['calls'], counts['confirmedCalls'], counts['reservedCalls'],
                          counts['inputTokens'], counts['outputTokens']), (1, 1, 0, 8, 4))
        self.assertEqual((Decimal(counts['confirmedUsd']), Decimal(counts['reservedUsd'])), (Decimal('.0000028'), 0))
        for f in self.root.iterdir():
            if f.is_file():
                raw = f.read_bytes()
                for private in (b'synthetic-model-output', b'synthetic-system-private', b'synthetic-source-private'):
                    self.assertNotIn(private, raw)
        self.assertEqual(self.execute('next', budget=self.request.bound_usd)['reason'], 'budget_exhausted')

    def test_relative_root_persists_and_is_private(self):
        self.root = Path(os.path.relpath(self.root))
        self.assertEqual(self.execute()['state'], 'confirmed')
        self.assertEqual(self.execute()['reused'], True)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / 'github-llm.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_atomic_failure_settling_reply_leaves_original_hold(self):
        real_connect = sqlite3.connect
        denied_commits = []
        def fail_after_settlement_update(*args, **kwargs):
            db = real_connect(*args, **kwargs)
            updating = False
            def authorize(action, table_or_verb, column, db_name, trigger):
                nonlocal updating
                if action == sqlite3.SQLITE_UPDATE and table_or_verb == 'calls':
                    updating = True
                if updating and action == sqlite3.SQLITE_TRANSACTION and table_or_verb == 'COMMIT':
                    denied_commits.append(True)
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(authorize)
            return db
        with patch.object(sqlite3, 'connect', fail_after_settlement_update):
            self.assertEqual(self.execute()['state'], 'uncertain')
        self.assertEqual(denied_commits, [True])
        self.assertEqual(self.execute()['state'], 'uncertain')
        counts = store.summary(self.root)
        self.assertEqual((counts['inputTokens'], Decimal(counts['confirmedUsd']), Decimal(counts['reservedUsd'])),
                         (0, 0, self.request.bound_usd))
        self.assertEqual(self.create.call_count, 1)

    def test_simultaneous_first_reservations_share_one_budget(self):
        workers = 5
        start = threading.Barrier(workers)
        def compete(i):
            start.wait(timeout=5)
            return self.execute(str(i))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(compete, range(workers)))
        self.assertEqual(sum(result['state'] == 'confirmed' for result in results), 1)
        self.assertEqual(sum(result['reason'] == 'budget_exhausted' for result in results), workers - 1)
        self.assertEqual(self.create.call_count, 1)

    def test_identity_mismatch_and_mutated_or_forged_request_never_sent(self):
        self.execute()
        other = api.make_request('different', {}, {'type': 'object'})
        self.assertEqual(self.execute(request=other)['reason'], 'request_mismatch')
        self.assertEqual(self.execute('bound', replace(self.request, input_bound=0))['state'], 'unavailable')
        self.request.kwargs['model'] = 'different'
        self.assertEqual(self.execute('changed')['state'], 'unavailable')
        result = store.execute(self.root, 'raw-id', other, Decimal(1), self.client, normalized)
        self.assertEqual(result['state'], 'unavailable')
        self.assertEqual(self.create.call_count, 1)

    def test_concurrent_cap_and_duplicate_while_first_in_flight(self):
        entered, release = threading.Event(), threading.Event()
        def pending(**kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            return message()
        self.create.side_effect = pending
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.execute)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.execute('next')['reason'], 'budget_exhausted')
                self.assertEqual(self.execute()['state'], 'uncertain')
                self.assertEqual(Decimal(store.summary(self.root)['reservedUsd']), self.request.bound_usd)
            finally:
                release.set()
            self.assertEqual(first.result()['state'], 'confirmed')
        self.assertEqual(self.create.call_count, 1)

    def test_crash_and_timeout_leave_hold_on_retry(self):
        for i, exc in enumerate((SystemExit(), TimeoutError('synthetic-private-error'))):
            self.root = self.root.parent / f'case-{i}'
            self.create.side_effect = exc
            if isinstance(exc, SystemExit):
                with self.assertRaises(SystemExit):
                    self.execute()
            else:
                result = self.execute()
                self.assertEqual(result['state'], 'uncertain')
                self.assertNotIn('synthetic-private-error', str(result))
            after = self.execute()
            self.assertEqual((after['state'], after['answer'], after['reused']), ('uncertain', None, True))
            self.assertEqual(Decimal(store.summary(self.root)['reservedUsd']), self.request.bound_usd)
            self.assertEqual(self.create.call_count, i + 1)

    def test_wrong_model_or_unexpected_billed_usage_holds_the_reservation(self):
        cases = [message(model='other')]
        for change in (dict(input_tokens=0), dict(output_tokens=0), dict(input_tokens=True),
                       dict(input_tokens=self.request.input_bound + 1), dict(output_tokens=4097),
                       dict(cache_read_input_tokens=1), dict(cache_creation_input_tokens=4),
                       dict(cache_creation=SimpleNamespace(ephemeral_5m_input_tokens=1)),
                       dict(server_tool_use=SimpleNamespace(web_search_requests=1)), dict(service_tier='priority')):
            cases.append(message(usage=SimpleNamespace(**dict(dict(input_tokens=8, output_tokens=4), **change))))
        for i, reply in enumerate(cases):
            with self.subTest(i=i):
                self.root = self.root.parent / f'case-{i}'
                self.create.return_value = reply
                self.assertEqual(self.execute()['state'], 'uncertain')
                counts = store.summary(self.root)
                self.assertEqual((Decimal(counts['reservedUsd']), Decimal(counts['confirmedUsd'])), (self.request.bound_usd, 0))
                self.assertEqual(self.execute()['reused'], True)
        self.assertEqual(self.create.call_count, len(cases))

    def test_bad_output_or_stop_settles_usage_and_preserves_failure(self):
        for i, (reply, validator) in enumerate(((message(stop_reason='max_tokens'), normalized),
                                                (message(content=[]), normalized),
                                                (message(), Mock(side_effect=ValueError('synthetic-private-error'))))):
            self.root = self.root.parent / f'case-{i}'
            self.create.return_value = reply
            first = self.execute(validate=validator)
            self.assertEqual(first, dict(state='unavailable', answer=None, reason='invalid_result', reused=False))
            self.assertEqual(self.execute(), dict(first, reused=True))
            self.assertEqual(Decimal(store.summary(self.root)['confirmedUsd']), Decimal('.0000028'))
        self.assertEqual(self.create.call_count, 3)

    def test_missing_database_never_reopens_budget_or_resends(self):
        self.root.mkdir()  # 배포가 미리 만들어 둔 빈 디렉터리도 최초 한 번은 쓸 수 있다.
        self.assertEqual(self.execute()['state'], 'confirmed')
        path = self.root / 'github-llm.sqlite3'
        path.unlink()
        for identity in ('x', 'next'):
            self.assertEqual(self.execute(identity, budget=Decimal(1))['reason'], 'invalid_storage')
        with self.assertRaises(api.GithubLLMError) as failure:
            store.summary(self.root)
        self.assertEqual(failure.exception.code, 'invalid_storage')
        self.assertFalse(path.exists())
        self.assertEqual(self.create.call_count, 1)

    def test_missing_or_corrupt_initialization_marker_blocks_with_database_present(self):
        for case in ('missing', 'corrupt'):
            with self.subTest(case=case):
                self.root = self.root.parent / case
                self.assertEqual(self.execute()['state'], 'confirmed')
                marker = self.root / 'initialized'
                self.assertTrue(marker.is_file())
                self.assertEqual(marker.stat().st_mode & 0o777, 0o600)
                if case == 'missing':
                    marker.unlink()
                else:
                    marker.write_bytes(b'synthetic-damage')
                self.assertEqual(self.execute('next', budget=Decimal(1))['reason'], 'invalid_storage')
                with closing(sqlite3.connect(self.root / 'github-llm.sqlite3')) as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM calls').fetchone()[0], 1)
        self.assertEqual(self.create.call_count, 2)

    def test_corrupt_hash_or_answer_blocks_even_an_unrelated_reservation(self):
        cases = (('request_id', 'f' * 63), ('digest', 'Z' * 64), ('answer', '{"broken"'),
                 ('answer', 'null'), ('answer', '[]'))
        for i, (column, value) in enumerate(cases):
            with self.subTest(column=column, value=value):
                self.root = self.root.parent / f'row-{i}'
                self.assertEqual(self.execute()['state'], 'confirmed')
                with closing(sqlite3.connect(self.root / 'github-llm.sqlite3')) as db, db:
                    db.execute('PRAGMA ignore_check_constraints=ON')
                    db.execute(f'UPDATE calls SET {column}=?', (value,))
                self.assertEqual(self.execute('next', budget=Decimal(1))['reason'], 'invalid_storage')
                with self.assertRaises(api.GithubLLMError):
                    store.summary(self.root)
        self.assertEqual(self.create.call_count, len(cases))

    def test_unexpected_ledger_schema_blocks_new_calls(self):
        self.execute()
        with closing(sqlite3.connect(self.root / 'github-llm.sqlite3')) as db:
            db.execute('CREATE TABLE unexpected (field TEXT)')
        self.assertEqual(self.execute('next', budget=Decimal(1))['reason'], 'invalid_storage')
        self.assertEqual(self.create.call_count, 1)

    def test_foreign_owner_blocks_paid_call(self):
        self.execute()
        with patch.object(os, 'geteuid', return_value=os.geteuid() + 1):
            result = self.execute('next', budget=Decimal(1))
        self.assertEqual(result['reason'], 'invalid_storage')
        self.assertEqual(self.create.call_count, 1)

    def test_existing_corrupt_or_symlinked_db_or_journal_blocks_requests(self):
        self.execute()
        base = self.root
        db = base / 'github-llm.sqlite3'
        self.assertTrue(db.is_file())
        for i, suffix in enumerate(('corrupt', 'empty', 'db_link', '-journal', '-wal', '-shm', 'root_link')):
            with self.subTest(suffix=suffix):
                self.root = base.parent / f'case-{i}'
                if suffix == 'root_link':
                    self.root.symlink_to(base, target_is_directory=True)
                else:
                    store.summary(self.root)
                    path = self.root / db.name
                    if suffix in ('corrupt', 'empty'):
                        path.write_bytes(b'synthetic-private-error' if suffix == 'corrupt' else b'')
                    elif suffix == 'db_link':
                        path.unlink()
                        path.symlink_to(db)
                    else:
                        path.with_name(db.name + suffix).symlink_to(db)
                result = self.execute('next')
                self.assertEqual((result['state'], result['reason']), ('unavailable', 'invalid_storage'))
        self.assertEqual(self.create.call_count, 1)

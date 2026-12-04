"""공고 본문·회원 자료와 비용 호출을 모두 합성 대체한 양쪽 저장소 통합 시험."""
import copy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
import detail_llm as llm
import detail_protocol as protocol
import detail_queue as queue
import detail_worker as worker

PROFILE = '00000000-0000-4000-8000-000000000001'
DOC = '00000000-0000-4000-8000-000000000002'
RUN = '00000000-0000-4000-8000-000000000003'
DATE = '2026-01-01T00:00:00Z'
FOCUS = [dict(seq=1, focus='가상 항목', criterion='합성 기준 α', reason='전송 금지')]
METRIC = dict(id='e0001', category='B', kind='code_metric', label='검증 수', value=3, unit='개', level=2)
ITEM = dict(seq=1, score=68, coverage='partial', evidenceIds=['e0001'], gaps=['integration'])


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def response(items=None, usage=(100, 25)):
    return SimpleNamespace(model='claude-haiku-5-5', stop_reason='end_turn',
                           content=[SimpleNamespace(type='text', text=json.dumps({'items': [ITEM] if items is None else items}))],
                           usage=SimpleNamespace(input_tokens=usage[0], output_tokens=usage[1]))


class WorkerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'lv-stat'
        self.profile_dir = self.root / 'profiles'
        self.profile_dir.mkdir(parents=True)
        self.subject = digest('synthetic:member')[:32]
        self.profile = self.profile_dir / (self.subject + '.json')
        raw = json.dumps(dict(schema='lv-stat-profile/2', namespace='synthetic', subjectId='member',
                              jobId=PROFILE, analyzedAt=DATE))
        self.profile.write_text(raw)
        self.packet = dict(schema='posting-detail-input/1', profileId=PROFILE, profileSha=digest(raw), analyzedAt=DATE,
                           availability='available', documents=[], evidence=[dict(METRIC)])
        self.career = sqlite3.connect(self.root.parent / 'career.sqlite')
        self.addCleanup(self.career.close)
        self.career.executescript('CREATE TABLE workspaces(user_id TEXT, data TEXT);'
                                  'CREATE TABLE documents(id TEXT, user_id TEXT, mime TEXT)')
        self.db = queue.connect(self.root)
        self.addCleanup(self.db.close)
        self.client = Mock()
        self.client.messages.create.return_value = response()
        self.focus = Mock(return_value=FOCUS)

    def enqueue(self, job='be:1', packet=None):
        raw = json.dumps(self.packet if packet is None else packet, ensure_ascii=False)
        vector = [[i['seq'], i['focus'], i['criterion']] for i in FOCUS]
        focus_hash = digest(json.dumps(vector, ensure_ascii=False, separators=(',', ':')))
        key = digest('\n'.join(('posting-detail/1', self.subject, job, focus_hash, digest(raw))))
        self.db.execute('INSERT INTO detail_jobs(cache_key,subject_key,job_id,policy_version,focus_hash,'
                        'evidence_hash,packet_json,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,\'queued\',1,1)',
                        (key, self.subject, job, 'posting-detail/1', focus_hash, digest(raw), raw))
        return key

    def run_one(self, budget=1):
        return worker.process_next(self.db, self.root, self.focus, self.client, budget)

    def row(self, key):
        return self.db.execute('SELECT * FROM detail_jobs WHERE cache_key=?', (key,)).fetchone()

    def spend(self):
        return self.db.execute('SELECT * FROM detail_spend ORDER BY attempt').fetchall()

    def test_complete_single_call_minimized_prompt_exact_usage_and_private_files(self):
        key = self.enqueue()
        self.assertTrue(self.run_one())
        self.assertFalse(self.run_one())
        row = self.row(key)
        self.assertEqual(row['status'], 'complete')
        self.assertEqual(json.loads(row['result_json']), {'items': [ITEM]})
        self.assertEqual(self.focus.call_count, 2)
        args = self.client.messages.create.call_args.kwargs
        self.assertEqual(args['model'], 'claude-haiku-5-5')
        self.assertEqual(args['max_tokens'], 4096)
        self.assertEqual(args['output_config']['effort'], 'low')
        user = args['messages'][0]['content']
        for allowed in ('합성 기준 α', '검증 수', 'code_metric'):
            self.assertIn(allowed, user)
        for forbidden in (self.subject, PROFILE, '전송 금지', 'profileSha', DATE):
            self.assertNotIn(forbidden, user)
        spend, = self.spend()
        self.assertAlmostEqual(spend['actual_usd'], .0000225, places=12)
        self.assertEqual(self.client.messages.create.call_count, 1)
        for path in (self.root / 'detail').glob('queue.sqlite*'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('합성 기준'.encode(), path.read_bytes())
        self.assertEqual((self.root / 'detail').stat().st_mode & 0o777, 0o700)

    def test_unknown_failure_reserved_across_restart_explicit_retry_needs_new_money(self):
        self.client.messages.create.side_effect = TimeoutError('합성 비밀 예외본문')
        key = self.enqueue()
        self.run_one()
        self.assertEqual(self.row(key)['status'], 'failed')
        self.assertNotIn('합성', self.row(key)['error_code'])
        first, = self.spend()
        self.assertIsNone(first['actual_usd'])
        self.db.execute("UPDATE detail_jobs SET status='running' WHERE cache_key=?", (key,))
        queue.recover(self.db)
        self.assertEqual(self.row(key)['error_code'], 'interrupted')
        self.assertFalse(self.run_one())
        self.db.execute("UPDATE detail_jobs SET status='queued' WHERE cache_key=?", (key,))
        self.run_one(first['reserved_usd'])
        self.assertEqual((self.row(key)['status'], self.row(key)['error_code']), ('blocked', 'budget_exhausted'))
        self.assertEqual(len(self.spend()), 1)
        self.assertEqual(self.client.messages.create.call_count, 1)
        self.db.execute("UPDATE detail_jobs SET status='queued' WHERE cache_key=?", (key,))
        self.client.messages.create.side_effect = None
        self.run_one()
        self.assertEqual([r['attempt'] for r in self.spend()], [1, 2])

    def test_missing_usage_keeps_reservation_invalid_response_still_settles_next_job_runs(self):
        first = self.enqueue()
        second = self.enqueue('be:2')
        self.db.execute('UPDATE detail_jobs SET created_at=2 WHERE cache_key=?', (second,))
        self.client.messages.create.side_effect = [response([dict(ITEM, score=True)]), response(usage=(None, 10))]
        self.run_one()
        self.run_one()
        self.assertEqual((self.row(first)['error_code'], self.row(second)['status']), ('invalid_result', 'complete'))
        costs = {r['cache_key']: r['actual_usd'] for r in self.spend()}
        self.assertIsNotNone(costs[first])
        self.assertIsNone(costs[second])

    def test_overrun_blocks_next_job_even_with_remaining_budget(self):
        key = self.enqueue()
        self.client.messages.create.return_value = response(usage=(200000, 1000))
        self.run_one()
        self.assertEqual(self.row(key)['status'], 'complete')
        spend, = self.spend()
        self.assertGreater(spend['actual_usd'], spend['reserved_usd'])
        second = self.enqueue('be:2')
        self.run_one()
        self.assertEqual(self.row(second)['error_code'], 'budget_exhausted')
        self.assertEqual(self.client.messages.create.call_count, 1)

    def test_changed_focus_before_or_after_model_call(self):
        changed = [dict(FOCUS[0], criterion='합성 둘')]
        first = self.enqueue()
        self.focus.return_value = changed
        self.run_one()
        self.assertEqual(self.row(first)['error_code'], 'stale')
        self.assertFalse(self.spend())
        second = self.enqueue('be:2')
        self.focus.side_effect = [FOCUS, changed]
        self.run_one()
        self.assertEqual(self.row(second)['error_code'], 'stale')
        self.assertIsNone(self.row(second)['result_json'])
        self.assertIsNotNone(self.spend()[0]['actual_usd'])

    def test_profile_bytes_and_tombstone_each_prevent_spend(self):
        raw = self.profile.read_text()
        key = self.enqueue()
        self.profile.write_text(raw + '\n')
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        self.profile.write_text(raw)
        deleted = self.root / 'deleted'
        deleted.mkdir()
        (deleted / self.profile.name).write_text(json.dumps(dict(profileId=PROFILE, analysisId=PROFILE,
                                                                jobId=PROFILE, through=1)))
        key = self.enqueue('be:2')
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        self.assertFalse(self.spend())
        self.client.messages.create.assert_not_called()

    def test_purge_during_model_does_not_resurrect_job_or_destroy_costs(self):
        key = self.enqueue()
        def purge(**unused):
            self.db.execute('DELETE FROM detail_jobs WHERE cache_key=?', (key,))
            return response()
        self.client.messages.create.side_effect = purge
        self.run_one()
        self.assertIsNone(self.row(key))
        self.assertIsNotNone(self.spend()[0]['actual_usd'])
        self.client.messages.create.side_effect = None
        self.enqueue()
        self.run_one()
        self.assertEqual([r['attempt'] for r in self.spend()], [1, 2])

    def test_pdf_current_owner_mime_run_simulation_and_removal(self):
        data = self.career
        run = dict(id=RUN, sourceId='document:' + DOC, findings=[{'skill': 'Python'}])
        state = dict(documents=[{'id': DOC}], runs=[run])
        data.execute('INSERT INTO workspaces VALUES(?,?)', ('member', json.dumps(state)))
        data.execute('INSERT INTO documents VALUES(?,?,?)', (DOC, 'member', 'application/pdf'))
        data.commit()
        self.packet['documents'] = [dict(documentId=DOC, runId=RUN)]
        self.packet['evidence'].append(dict(METRIC, id='e0002', kind='document_claim', category='L',
                                            label='Python', value=1, unit='건', level=None))
        def remove(**unused):
            data.execute('DELETE FROM documents')
            data.commit()
            return response()
        key = self.enqueue()
        self.client.messages.create.side_effect = remove
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        self.assertEqual(self.client.messages.create.call_count, 1)
        for ix, (owner, mime, runs) in enumerate([
                ('other', 'application/pdf', [run]), ('member', 'text/plain', [run]),
                ('member', 'application/pdf', [dict(run, simulated=True)]), ('member', 'application/pdf', []),
                ('member', 'application/pdf', [dict(run, findings=[{'skill': 'SQL'}])]),
                ('member', 'application/pdf', [dict(run, id=PROFILE), run])], 2):
            data.execute('DELETE FROM documents')
            data.execute('INSERT INTO documents VALUES(?,?,?)', (DOC, owner, mime))
            data.execute('UPDATE workspaces SET data=?', (json.dumps(dict(state, runs=runs)),))
            data.commit()
            key = self.enqueue('be:' + str(ix))
            self.run_one()
            self.assertEqual(self.row(key)['error_code'], 'stale')
        self.assertEqual(self.client.messages.create.call_count, 1)

    def test_pdf_airflow_extractor_name_matches_canonical_claim(self):
        run = dict(id=RUN, sourceId='document:' + DOC, findings=[{'skill': 'Airflow'}, {'skill': 'unlisted'}])
        state = dict(documents=[{'id': DOC}], runs=[run])
        self.career.execute('INSERT INTO documents VALUES(?,?,?)', (DOC, 'member', 'application/pdf'))
        self.career.execute('INSERT INTO workspaces VALUES(?,?)', ('member', json.dumps(state)))
        self.career.commit()
        self.packet['documents'] = [dict(documentId=DOC, runId=RUN)]
        claim = dict(id='e0002', category='E', kind='document_claim', label='Apache Airflow', value=1,
                     unit='건', level=None)
        self.packet['evidence'].append(claim)
        key = self.enqueue()
        self.run_one()
        self.assertEqual(self.row(key)['status'], 'complete')
        self.client.messages.create.assert_called_once()
        self.assertEqual(self.focus.call_count, 2)
        claim['label'] = 'Airflow'
        key = self.enqueue('be:2')
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        claim['label'] = 'Apache Airflow'
        run['findings'] = [{'skill': 'Apache Airflow'}]
        self.career.execute('UPDATE workspaces SET data=?', (json.dumps(state),))
        self.career.commit()
        key = self.enqueue('be:3')
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        self.assertEqual(len(self.spend()), 1)

    def test_first_new_pdf_arriving_during_call_invalidates_result(self):
        def add_document(**unused):
            state = dict(documents=[{'id': DOC}], runs=[dict(id=RUN, sourceId='document:'+DOC,
                                                             findings=[{'skill': 'Java'}])])
            self.career.execute('INSERT INTO documents VALUES(?,?,?)', (DOC, 'member', 'application/pdf'))
            self.career.execute('INSERT INTO workspaces VALUES(?,?)', ('member', json.dumps(state)))
            self.career.commit()
            return response()
        self.client.messages.create.side_effect = add_document
        key = self.enqueue()
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'stale')
        self.assertIsNone(self.row(key)['result_json'])
        self.assertIsNotNone(self.spend()[0]['actual_usd'])

    def test_concurrent_claim_and_single_process_lock(self):
        self.enqueue()
        other = queue.connect(self.root)
        self.addCleanup(other.close)
        self.assertIsNotNone(queue.claim(self.db))
        self.assertIsNone(queue.claim(other))
        with queue.lock(self.root):
            with self.assertRaises(BlockingIOError), queue.lock(self.root):
                self.fail()

    def test_two_connections_can_reserve_only_one_attempt_under_shared_budget(self):
        self.enqueue()
        self.enqueue('be:2')
        start = Barrier(2)
        def take_one():
            db = queue.connect(self.root)
            try:
                start.wait(timeout=5)
                job = queue.claim(db)
                return queue.reserve(db, job, .01, .006)
            finally:
                db.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(take_one) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=10) for f in futures), [False, True])
        self.assertEqual(len(self.spend()), 1)
        self.assertEqual(self.spend()[0]['reserved_usd'], .006)

    def test_packet_limits_tamper_and_symlink(self):
        key = self.enqueue(packet=dict(self.packet, unknown='value'))
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'invalid_input')
        key = self.enqueue('be:2')
        self.db.execute("UPDATE detail_jobs SET packet_json=packet_json||' ' WHERE cache_key=?", (key,))
        self.run_one()
        self.assertEqual(self.row(key)['error_code'], 'invalid_input')
        self.focus.return_value = [dict(FOCUS[0], criterion='가' * 32000)]
        large = copy.deepcopy(self.packet)
        # 유효 패킷도 기준과 함께 모델 입력 상한을 넘을 수 있다.
        focus = self.focus.return_value
        with self.assertRaisesRegex(protocol.DetailError, 'input_too_large'):
            llm.request(focus, large)
        self.assertFalse(self.spend())
        newroot = self.root.parent / 'other'
        newroot.mkdir()
        (newroot / 'detail').symlink_to(self.root / 'detail')
        with self.assertRaises((OSError, ValueError)):
            queue.connect(newroot)

    def test_result_constraints(self):
        bad = [dict(ITEM, seq=2), dict(ITEM, score=100), dict(ITEM, coverage='none'),
               dict(ITEM, score=-1), dict(ITEM, score=10.1), dict(ITEM, evidenceIds=[]),
               dict(ITEM, evidenceIds=['e9999']), dict(ITEM, evidenceIds=['e0001', 'e0001']),
               dict(ITEM, gaps=['free']), dict(ITEM, note='untrusted')]
        for item in bad:
            with self.subTest(item=item), self.assertRaisesRegex(protocol.DetailError, 'invalid_result'):
                protocol.result({'items': [item]}, FOCUS, self.packet['evidence'])
        for items in ([], [ITEM, ITEM]):
            with self.assertRaisesRegex(protocol.DetailError, 'invalid_result'):
                protocol.result({'items': items}, FOCUS, self.packet['evidence'])
        with self.assertRaisesRegex(protocol.DetailError, 'invalid_result'):
            protocol.result({'items': [dict(ITEM, score=100, coverage='full', gaps=[])]}, FOCUS,
                            [dict(METRIC, kind='document_claim')])
        zero = dict(ITEM, coverage='none', score=0, evidenceIds=[], gaps=['insufficient_evidence'])
        self.assertEqual(protocol.result({'items': [zero]}, FOCUS, [METRIC]), {'items': [zero]})

    def test_zero_score_requires_none_coverage_and_preserves_verified_zero_reference(self):
        self.packet['evidence'] = [dict(METRIC, value=0, level=0)]
        for n, coverage in enumerate(('full', 'partial', 'none'), 1):
            with self.subTest(coverage=coverage):
                item = dict(ITEM, score=0, coverage=coverage, gaps=[])
                self.client.messages.create.return_value = response([item])
                key = self.enqueue('be:' + str(n))
                self.run_one()
                row = self.row(key)
                if coverage == 'none':
                    self.assertEqual(row['status'], 'complete')
                    self.assertEqual(json.loads(row['result_json']), {'items': [item]})
                else:
                    self.assertEqual((row['status'], row['error_code'], row['result_json']),
                                     ('failed', 'invalid_result', None))

    def test_temporary_runtime_unavailable_preserves_queue_and_resumes_once(self):
        key = self.enqueue()
        client, budget, disabled = llm.open_client({})
        self.assertEqual((client, budget, disabled), (None, 0, 'disabled'))
        for reason in (disabled, 'no_key', 'no_sdk', 'invalid_config'):
            with self.subTest(reason=reason):
                self.assertFalse(worker.tick(self.db, self.root, self.focus, None, 0, reason))
                runtime = self.db.execute('SELECT enabled,reason FROM detail_runtime').fetchone()
                self.assertEqual(tuple(runtime), (0, reason))
                self.assertEqual(self.row(key)['status'], 'queued')
                self.assertEqual(self.row(key)['attempt'], 0)
                self.assertFalse(self.spend())
        self.focus.assert_not_called()
        self.assertTrue(worker.tick(self.db, self.root, self.focus, self.client, 1, None))
        self.assertFalse(worker.tick(self.db, self.root, self.focus, self.client, 1, None))
        self.assertEqual(self.row(key)['status'], 'complete')
        self.assertEqual(self.row(key)['attempt'], 1)
        self.assertEqual(len(self.spend()), 1)
        self.client.messages.create.assert_called_once()

    def test_zero_budget_blocks_until_explicit_retry_even_if_budget_increases(self):
        key = self.enqueue()
        client, budget, reason = llm.open_client({'LV_DETAIL_ENABLED': 'on'})
        self.assertEqual((client, budget, reason), (None, 0, 'budget_exhausted'))
        self.assertFalse(worker.tick(self.db, self.root, self.focus, client, budget, reason))
        runtime = self.db.execute('SELECT enabled,reason FROM detail_runtime').fetchone()
        self.assertEqual(tuple(runtime), (0, 'budget_exhausted'))
        self.assertEqual(self.row(key)['status'], 'blocked')
        self.assertFalse(worker.tick(self.db, self.root, self.focus, self.client, 1, None))
        self.assertFalse(self.spend())
        self.client.messages.create.assert_not_called()

    def test_maximum_cost_bound_and_one_byte_over(self):
        args, base, reserve = llm.request(FOCUS, self.packet)
        self.assertGreaterEqual(base, 4096 + sum(len(s.encode()) for s in
                                (args['system'], args['messages'][0]['content'], protocol.compact(llm.SCHEMA))))
        self.assertEqual(reserve, llm.cost(base, 4096))
        focus = [dict(FOCUS[0], criterion=FOCUS[0]['criterion'] + 'x' * (90000-base))]
        _, upper, dollars = llm.request(focus, self.packet)
        self.assertEqual(upper, 90000)
        self.assertEqual(dollars, 0.011048)
        focus[0]['criterion'] += 'x'
        with self.assertRaisesRegex(protocol.DetailError, 'input_too_large'):
            llm.request(focus, self.packet)

    def test_no_code_reference_cannot_be_full(self):
        with self.assertRaisesRegex(protocol.DetailError, 'invalid_result'):
            protocol.result({'items': [dict(ITEM, score=0, coverage='full', evidenceIds=[])]}, FOCUS, [METRIC])

    def test_empty_or_claim_only_packet_is_not_evaluated(self):
        for n, evidence in enumerate([[], [dict(METRIC, kind='document_claim', category='L', label='Python',
                                               unit='건', value=1, level=None)]], 1):
            key = self.enqueue('be:' + str(n), dict(self.packet, evidence=evidence,
                                                    documents=[dict(documentId=DOC, runId=RUN)]))
            self.run_one()
            self.assertEqual(self.row(key)['error_code'], 'invalid_input')
        self.client.messages.create.assert_not_called()

    def test_typescript_protocol_vector(self):
        vector = json.loads((SERVICE / 'tests/fixtures/posting-detail-protocol.json').read_text())
        self.assertEqual(protocol.focus_digest(vector['focus']), vector['focusHash'])
        self.assertEqual(digest(vector['packetJson']), vector['evidenceHash'])
        self.assertEqual(protocol.cache_key(vector['subjectKey'], vector['jobId'], vector['focusHash'],
                                            vector['evidenceHash']), vector['cacheKey'])

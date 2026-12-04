"""합성 공개 Git 자료로 유료 SDK 경계와 실제 게시 결과를 함께 검증한다."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
import analyze
import review_pipeline
from test_review_integration import LocalWorker, read


def fixture_call(**kwargs):
    material = json.loads(kwargs['messages'][0]['content'])
    facts = material['facts']
    by_kind = {f['kind']: alias for alias, f in facts.items()}
    choice = dict(verdict='needs_evidence', selectedFactIds=[], semantic={}, need=[])
    if {'handler', 'stack', 'db_access', 'authored_backend'} <= by_kind.keys():
        choice.update(verdict='accept', selectedFactIds=list(facts),
                      semantic=dict(units=[dict(anchorFactId=by_kind['handler'])]))
    elif 'response' in by_kind:
        choice.update(verdict='accept', selectedFactIds=[by_kind['response']], semantic=dict(shape='fields'))
    elif 'dag' in by_kind:
        first = next(alias for alias, fact in facts.items() if fact['kind'] == 'dag')
        choice.update(verdict='accept', selectedFactIds=[first], semantic=dict(dags=[dict(anchorFactId=first)]))
    elif 'ai_call' in by_kind and 'integrations' in json.dumps(kwargs['output_config']):
        alias = by_kind['ai_call']
        choice.update(verdict='accept', selectedFactIds=[alias], semantic=dict(
            integrations=[dict(anchorFactId=alias, provider='OpenAI', kind='chat')]))
    return SimpleNamespace(model=kwargs['model'], stop_reason='end_turn',
                           usage=SimpleNamespace(input_tokens=9, output_tokens=4),
                           content=[SimpleNamespace(type='text', text=json.dumps(choice))])


def fake_process():
    import github_supplement as supplement
    with patch('github_llm_client.open_client',
               return_value=(SimpleNamespace(messages=SimpleNamespace(create=fixture_call), close=lambda: None), Decimal('2'), None)):
        supplement.main()


class SupplementTest(unittest.TestCase):
    def test_watchdog_timeout_keeps_verified_checkpoint_but_reports_interruption(self):
        import github_supplement as g
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            checkpoint = dict(summary=dict(status='complete', calls=1, accepted=1, reasons={}),
                              records={'already-validated': {}}, done=1, total=2)

            def watchdog(*args):
                g.write_json(home / g.VERDICTS, checkpoint)
                return None  # analyze._spawn의 감시 종료 코드

            with patch.object(g, '_launch', watchdog):
                result = g.run(home, {'LV_GITHUB_LLM_ENABLED': 'on'}, store_root=home / 'ledger')
            self.assertEqual(result['status'], 'interrupted')
            self.assertEqual(result['accepted'], 1)
            stored = read(home / g.VERDICTS)
            self.assertEqual(stored['records'], checkpoint['records'])
            self.assertEqual(stored['summary'], result)

    def test_successful_transport_uses_typed_final_effect_for_summary(self):
        import github_supplement as g
        import s2_final
        for effect, remaining, reason, applied in [('applied', True, 'remaining_candidates', 1),
                                                  ('needsEvidence', False, 'application_needs_evidence', 0),
                                                  ('applied', False, None, 1),
                                                  (None, False, 'application_needs_evidence', 0)]:
            with self.subTest(effect=effect, remaining=remaining), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                g.write_json(home / review_pipeline.SNAPSHOT, {})
                rows = dict(items=[dict(itemId='i', hasRemainingCandidates=remaining)],
                            applications=[dict(source='llm', itemId='i', effect=effect),
                                          dict(source='admin', itemId='other', effect='needsEvidence')])
                if effect is None:  # 검증한 판정이 재관측의 현재 단위에 결속되지 않았다.
                    rows['applications'].pop(0)
                scan = g.Scan(home, None, home / 'ledger', None, Decimal(1))
                scan.summary.update(candidates=1, accepted=1, calls=1)
                finalizer = Mock(finalize=Mock(return_value=dict(reviewObservation=rows)))
                with patch.object(sys, 'argv', ['', str(home), str(home / 'ledger')]), \
                     patch.object(g.github_llm_client, 'open_client', return_value=(Mock(), Decimal(1), None)), \
                     patch.object(s2_final.L, 'load_person'), patch.object(g, 'Scan', return_value=scan), \
                     patch.object(g.review_pipeline, 'Finalizer', return_value=finalizer), \
                     patch.object(s2_final, 'load_vars', return_value={'de': {'s5_targets': []}}), \
                     patch.object(os, 'umask'), patch.object(g.logging, 'disable'), patch.dict(os.environ):
                    g.main()
                summary = read(home / g.VERDICTS)['summary']
                self.assertEqual(summary['status'], 'partial' if reason else 'complete')
                self.assertEqual(summary['reasons'], {reason: 1} if reason else {})
                self.assertEqual(summary['applied'], applied)

    def test_secretless_children_and_explicit_trusted_boundary(self):
        import github_supplement as g
        env = dict(ANTHROPIC_API_KEY='synthetic-key', LV_GITHUB_LLM_ENABLED='on',
                   LV_GITHUB_LLM_BUDGET_USD='2', ANTHROPIC_LOG='debug',
                   HTTPS_PROXY='fixture-proxy', LV_GITHUB_TOKEN='synthetic-git', PYTHONPATH='foreign')
        trusted = g.trusted_environment('/job', env)
        self.assertEqual(trusted['ANTHROPIC_API_KEY'], env['ANTHROPIC_API_KEY'])
        self.assertFalse(set(trusted) & {'ANTHROPIC_LOG', 'HTTPS_PROXY', 'LV_GITHUB_TOKEN', 'PYTHONPATH'})
        with patch.dict(os.environ, env):
            for api in (True, False):
                self.assertNotIn('ANTHROPIC_API_KEY', analyze._child_env('/job', api))

    def test_real_extraction_model_units_evidence_subset_and_paid_replay(self):
        import github_supplement as g
        import github_llm_store
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            baseline = service.job()
            self.assertEqual(service.process(baseline)['status'], 'done')
            before = service.profile(baseline)
            job = service.job()
            store = service.root / 'github-llm'
            home = service.root / 'work' / job['id']
            real_analyze = analyze.analyze

            def run(*args, **kwargs):
                return real_analyze(*args, **kwargs, store_root=store)

            real_launch = g._launch

            def launch(argv, env, poll):
                self.assertEqual(argv[:3], [sys.executable, '-I', '-B'])
                self.assertEqual(Path(argv[3]).name, 'github_supplement.py')
                return real_launch([*argv[:3], str(HERE), *argv[4:]], env, poll)

            env = dict(LV_GITHUB_LLM_ENABLED='on', LV_GITHUB_LLM_BUDGET_USD='2', ANTHROPIC_API_KEY='synthetic-key')
            with patch.object(g, '_launch', launch), patch.dict(os.environ, env), patch.object(analyze, 'analyze', run):
                initial_run = g.run

                def provisional(*args, **kwargs):
                    result = initial_run(*args, **kwargs)
                    self.assertGreater(result['reasons']['remaining_candidates'], 0)
                    # 게시 전 재결속 결과가 임시 집계와 달라도 최종 관측을 사용해야 한다.
                    return dict(result, applied=0, reasons=dict(result['reasons'], remaining_candidates=0))

                with patch.object(g, 'run', provisional):
                    self.assertEqual(service.process(job, finish=False)['status'], 'done')
                after = service.profile(job)
                ob = service.observation(job)
                self.assertEqual(ob['modelApplications'], [])
                self.assertNotEqual(read(home / 'out/P01/final-prog.json')['s5_policy']['llm'], '끔')
                ai = 'ai.integrations'
                self.assertEqual(after['categories']['A']['variables'][ai]['value'],
                                 (before['categories']['A']['variables'][ai]['value'] or 0) + 1)
                row = after['memberEvidence']['variables'][ai]
                self.assertEqual(row['sources'], ['llm'])
                self.assertEqual(sum(r['value'] for r in row['repositories']), after['categories']['A']['variables'][ai]['value'])
                self.assertEqual(after['memberEvidence']['variables']['backend.api']['sources'], ['llm'])
                record = read(home / 'out/P01/final-backend_b.json')
                self.assertTrue(any('llm' in v for v in record['variables']['backend.api.API4']['reviewSources'].values()))
                self.assertGreater(record['variables']['backend.api.API4']['ratio']['from_llm'], 0)
                digest = analyze.phase2_source_digest(home, after)
                path = home / g.VERDICTS
                raw = path.read_bytes()
                path.write_bytes(raw + b' ')
                self.assertNotEqual(analyze.phase2_source_digest(home, after), digest)
                path.write_bytes(raw)
                cost = github_llm_store.summary(store)
                self.assertGreater(cost['confirmedCalls'], 0)
                # 중단 후 규칙 결과를 새로 만든 경우에도 같은 요청은 다시 결제하지 않는다.
                (home / g.VERDICTS).unlink()
                for final in (home / 'out/P01').glob('final-*.json'):
                    final.unlink()
                result = g.run(home, env, store_root=store)
                self.assertGreater(result['reused'], 0)
                self.assertEqual(github_llm_store.summary(store), cost)
                self.assertIsNotNone(analyze._finish(str(home), None, [])[0]['B']['lv'])
                self.assertEqual(service.finish(job), 'done')
                self.assertEqual(github_llm_store.summary(store), cost)
                final = service.observation(job)
                self.assertFalse(final['applications'])
                self.assertTrue(any(app['source'] == 'llm' and app['effect'] == 'applied' and
                                    app['optionId'] == 'API4.response_shape' for app in final['modelApplications']))
                self.assertTrue(any(app['source'] == 'llm' for app in final['scopeModelApplications']))
                partial, = [app for app in final['modelApplications'] if app['optionId'] == 'de.dag_count']
                item = next(i for i in final['items'] if i['itemId'] == partial['itemId'])
                self.assertTrue(item['hasRemainingCandidates'])
                self.assertEqual(after['githubSupplement']['status'], 'partial')
                self.assertGreaterEqual(after['githubSupplement']['reasons']['remaining_candidates'], 1)
                self.assertEqual(after['categories']['E']['variables']['dataeng.dags']['value'], 1)
                self.assertNotEqual(before['categories']['B']['byTech']['FastAPI'],
                                    service.profile(job)['categories']['B']['byTech']['FastAPI'])
                command = service.link(job, 'A', 0)
                rerun = read(service.root / 'jobs' / (command['targetJobId'] + '.json'))
                self.assertEqual(service.process(rerun)['status'], 'done')
                actual = service.observation(rerun)
                self.assertFalse(any(a['optionId'] == 'ai.integration' for a in actual['modelApplications']))
                self.assertTrue(any(a['source'] == 'admin' and a['effect'] == 'applied' for a in actual['applications']))
                self.assertNotIn('sources', service.profile(rerun)['memberEvidence']['variables'][ai])
                service.drain()
                self.assertEqual(service.receipt(command['requestId'])['state'], 'applied')


from test_github_llm_material import PacketFixture


class DeploymentStopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import s2lib
        import cat_prog_deploy
        from s2fixture import OWN, build_person
        from test_review_other import SCRIPT, WORKFLOW
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        rows = []
        for name, scripts in [('first', ['alpha', 'beta', 'check']), ('second', ['gamma'])]:
            files = {}
            for script in scripts:
                path = script + '.sh'
                files[path] = ('ssh fixture uptime\n' if script == 'check' else
                               SCRIPT.replace('dist/', 'bundle/') if name == 'second' else SCRIPT)
                files['.github/workflows/' + script + '.yml'] = WORKFLOW.replace('release.sh', path)
            rows.append((name, [(OWN, 'synthetic', files, '2026-01-01')]))
        cls.home = Path(build_person(tmp.name, rows))
        meta = read(cls.home / 'people.json')
        repos = []
        for n, repo in enumerate(meta[0]['repos'], 1):
            repo['repoId'] = n
            repos.append(s2lib.Repo('P01', read(cls.home / 'index/P01' / (repo['key'] + '.json'))))
        (cls.home / 'people.json').write_text(json.dumps(meta))
        cls.person = SimpleNamespace(pid='P01', login='tester', repos=repos)
        cls.module = cat_prog_deploy
        cls.data = cat_prog_deploy.extract(cls.person)['deploy']
        cls.snapshot = dict(accountKey=hashlib.sha256(b'tester').hexdigest(), memberId='a'*32,
                            jobId=str(uuid.uuid4()), decisions=[])

    def run_scan(self, *, admin=False, first='accept', other='accept'):
        import copy
        import github_supplement as g
        import member_evidence
        import subset
        data = copy.deepcopy(self.data)
        a, b = [r.key for r in self.person.repos]
        targets = data['s5_targets']
        self.assertEqual(len(targets), 4)
        # group 문자열만 같은 다른 레포도 자기 단위로 측정한다.
        for t in targets:
            t['group'] = 'same-label'
        targets.sort(key=lambda t: (t['repo'], (t['review']['anchors'][0]['kind'] == 'counterexample') != (first == 'fail')))
        scope = [t for t in targets if t['repo'] == a]
        chosen = scope[1] if admin else scope[0]
        data['stats']['reviewOmittedByRepo']['deploy.repos'] = {a:1, b:1}
        if first == 'partial':
            chosen['review']['exhaustive'] = False
        if first == 'unapplied':
            # 현재 자료에서 이 경로의 측정 단위가 사라졌다. 전송 계약과 실제 적용 결과는 다르다.
            path = chosen['review']['anchors'][0]['path']
            repo = data['stats']['repos'][a]
            repo['items'] = [i for i in repo['items'] if i['path'] != path]

        snap = dict(self.snapshot, decisions=[])
        if admin:
            index = review_pipeline.Finalizer(self.home, self.person, snap).index
            item = next(i for i in g.ev.observe(self.person, 'deploy', data, index)
                        if i['targetId'] == chosen['target_id'])
            ids = [f['id'] for f in item['facts']]
            anchor = next(f['id'] for f in item['facts'] if f['kind'] == 'deployment')
            semantic = dict(deployments=[dict(anchorFactId=anchor)], kind='server')
            snap['decisions'].append(dict(memberId=item['memberId'], scope=item['scope'], optionId=item['optionId'],
                variableId=item['observedVariable'], verdict='accept', active=True, selectedFactIds=ids,
                decisionId='manual', revision=1, requestId=str(uuid.uuid4()), semantic=semantic,
                matcher=g.ev.make_matcher(item, ids, semantic)))
        (self.home / review_pipeline.SNAPSHOT).write_text(json.dumps(snap))
        calls = []

        def reply(**kwargs):
            body = json.loads(kwargs['messages'][0]['content'])
            facts = {f['kind']: alias for alias, f in body['facts'].items()}
            mode = first if not calls and not admin else 'accept'
            if 'bundle/' in json.dumps(body['files']):
                mode = other
            calls.append(mode)
            choice = dict(verdict='needs_evidence', selectedFactIds=[], semantic={}, need=[])
            if mode == 'fail' and 'counterexample' in facts:
                choice.update(verdict='fail', selectedFactIds=[facts['counterexample']])
            elif mode not in ('unknown', 'fail') and 'deployment' in facts:
                choice.update(verdict='accept', selectedFactIds=list(facts.values()),
                              semantic=dict(deployments=[dict(anchorFactId=facts['deployment'])], kind='server'))
            return SimpleNamespace(model=kwargs['model'], stop_reason='end_turn',
                usage=SimpleNamespace(input_tokens=5, output_tokens=4),
                content=[SimpleNamespace(type='text', text=json.dumps(choice))])

        expected_first_calls = 0 if admin else 1 if first == 'accept' else 2
        with tempfile.TemporaryDirectory() as root:
            scan = g.Scan(self.home, self.person, Path(root), SimpleNamespace(messages=SimpleNamespace(create=reply)), Decimal(1))
            actual = review_pipeline.Finalizer(self.home, self.person, snap, resolve=scan.resolve).finalize('deploy', self.module, data)
        self.assertEqual(len(calls), expected_first_calls + 1, scan.summary)
        self.assertEqual(scan.summary['calls'], len(calls))
        measure = actual['variables']['deploy.repos']
        by_repo = {a:1, b:int(other == 'accept')}
        self.assertEqual(measure['by_repo'], by_repo)
        self.assertEqual(member_evidence._measure('deploy.repos', 'sum', actual, {}), (by_repo, sum(by_repo.values())))
        explicit_pending = first in ('unapplied', 'partial')
        self.assertEqual(subset.held({'deploy':actual}, 'deploy', 'deploy.repos', {a}), explicit_pending)
        self.assertEqual(subset.held({'deploy':actual}, 'deploy', 'deploy.repos', {b}), other == 'unknown')
        remaining = [t['target_id'] for t in actual['s5_targets']]
        self.assertEqual(len(remaining), int(other == 'unknown') + int(explicit_pending))
        self.assertEqual(actual['stats']['reviewOmittedByRepo']['deploy.repos'], {b:1} if other == 'unknown' else {})
        self.assertEqual(measure['waiting_n'], len(remaining) + int(other == 'unknown'))
        self.assertEqual(actual['complete'], not remaining)
        batch = actual['reviewObservation']
        observed = {i['itemId']:i['targetId'] for i in batch['items']}
        applied = {observed[app['itemId']] for app in batch['applications']}
        self.assertEqual(set(observed.values()), set(remaining) | applied)
        if admin:
            self.assertEqual({r['source'] for r in batch['applications']}, {'admin', 'llm'})
        if first == 'unapplied':
            self.assertIn('needsEvidence', [r['effect'] for r in batch['applications']])
        if first == 'fail':
            self.assertIn('fail', [record['verdict'] for record in scan.records.values()])
            self.assertTrue(all(r['effect'] == 'applied' for r in batch['applications']))
        if first == 'partial':
            self.assertEqual([i['targetId'] for i in batch['items'] if i.get('hasRemainingCandidates')], remaining)
        summary = g.with_applications(scan.summary, g.application_counts(batch['items'], batch['applications']))
        self.assertEqual(summary['status'], 'partial' if remaining else 'complete')

    def test_admin_precedes_all_paid_calls_for_the_same_repository_unit(self):
        self.run_scan(admin=True)

    def test_first_applied_model_result_stops_at_the_same_unit(self):
        self.run_scan(other='unknown')

    def test_negative_unknown_partial_and_unapplied_choices_continue_until_applied(self):
        for first in ('fail', 'unknown', 'partial', 'unapplied'):
            with self.subTest(first=first):
                self.run_scan(first=first)


class BindingTests(PacketFixture):
    def test_semantic_identity_survives_target_renumbering_and_blocks_changed_ownership(self):
        import github_supplement as g
        data, target = self.candidate()
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(
            model=kwargs['model'], stop_reason='end_turn', usage=SimpleNamespace(input_tokens=5, output_tokens=3),
            content=[SimpleNamespace(type='text', text=json.dumps(dict(verdict='accept', selectedFactIds=['E1'],
                semantic=dict(routes=[dict(anchorFactId='E1', method='GET', path='/items')]), need=[])))])))
        root = self.home / 'ledger'
        original = self.item(data, 'fe')
        scan = g.Scan(self.home, self.person, root, client, Decimal(1))
        choice = scan.resolve('fe', data, [original], {})
        self.assertEqual(choice['T1']['source'], 'llm')
        target['target_id'] = 'T7'
        current = self.item(data, 'fe')
        replay = g.Scan(self.home, self.person, root, None, Decimal(1))
        restored = replay.resolve('fe', data, [current], {})
        self.assertEqual(restored['T7']['localFactIds'], [current['localUnits'][0]['factId']])
        self.assertEqual(restored['T7']['decisionId'], choice['T1']['decisionId'])
        self.assertEqual(replay.summary['reused'], 1)
        self.assertFalse(g.bind_models([dict(current, authorshipDigest='0'*64)], replay.records))
        self.assertFalse(g.bind_models([current, current], replay.records))
        self.assertFalse(scan.resolve('fe', data, [current], {'T7': dict(source='admin')}))

    def test_uncertain_request_blocks_replay_and_empty_expansion_never_refetches(self):
        import github_supplement as g
        from unittest.mock import Mock
        data, _ = self.candidate()
        item = self.item(data, 'fe')
        pending = Mock(side_effect=TimeoutError('fixture'))
        for _ in range(2):
            scan = g.Scan(self.home, self.person, self.home / 'ledger',
                          SimpleNamespace(messages=SimpleNamespace(create=pending)), Decimal(1))
            self.assertEqual(scan.resolve('fe', data, [item], {}), {})
        self.assertEqual(pending.call_count, 1)
        response = dict(verdict='needs_evidence', selectedFactIds=[], semantic={}, need=['F1'])
        grow = Mock(return_value=SimpleNamespace(model='claude-haiku-5-5', stop_reason='end_turn',
            usage=SimpleNamespace(input_tokens=4, output_tokens=4),
            content=[SimpleNamespace(type='text', text=json.dumps(response))]))
        scan = g.Scan(self.home, self.person, self.home / 'other', SimpleNamespace(messages=SimpleNamespace(create=grow)), Decimal(1))
        self.assertFalse(scan.resolve('fe', data, [item], {}))
        self.assertEqual(grow.call_count, 2)  # 0 → 35에서만 실제 새 본인 줄이 있다.

    def test_unavailable_candidates_counted_once_with_verified_reason(self):
        import github_supplement as g
        data, _ = self.candidate()
        unavailable = dict(self.item(data, 'fe'), scope='unavailable', reason='source_missing')
        scan = g.Scan(self.home, self.person, self.home / 'ledger', None, Decimal(1))
        for _ in range(2):
            self.assertEqual(scan.resolve('fe', data, [unavailable], {}), {})
        self.assertEqual(scan.summary['reasons'], {'source_missing': 1})
        self.assertFalse((self.home / 'ledger').exists())

    def test_admin_binding_prevents_call_and_wins_over_previous_model(self):
        import github_supplement as g
        import review_evidence
        from unittest.mock import Mock
        data, target = self.candidate()
        item = self.item(data, 'fe')
        selected = [f['id'] for f in item['facts']]
        semantic = dict(routes=[dict(anchorFactId=selected[0], method='GET', path='/items')])
        dec = dict(verdict='accept', active=True, selectedFactIds=selected, semantic=semantic, decisionId='manual',
                   revision=1, requestId=self.index['jobId'], memberId=item['memberId'], scope=item['scope'],
                   optionId=item['optionId'], variableId=item['observedVariable'],
                   matcher=review_evidence.make_matcher(item, selected, semantic))
        snap = dict(self.index, decisions=[dec])
        create = Mock()
        scan = g.Scan(self.home, self.person, self.home / 'ledger', SimpleNamespace(messages=SimpleNamespace(create=create)), Decimal(1))
        finalizer = review_pipeline.Finalizer(self.home, self.person, snap, resolve=scan.resolve)
        _, accepted = finalizer._bind('fe', data)
        self.assertEqual(accepted[target['target_id']]['source'], 'admin')
        self.assertEqual(create.call_count, 0)
        self.assertEqual(scan.summary['candidates'], 0)

    def test_missing_configuration_and_provider_failure_keep_unknown_and_stop_new_calls(self):
        import github_supplement as g
        from unittest.mock import Mock
        root = self.home / 'ledger'
        for env, reason in [({}, 'disabled'), ({'LV_GITHUB_LLM_ENABLED':'on'}, 'invalid_budget'),
                            ({'LV_GITHUB_LLM_ENABLED':'on', 'LV_GITHUB_LLM_BUDGET_USD':'1'}, 'no_key')]:
            self.assertEqual(g.run(self.home, env, store_root=root)['status'], reason)
            self.assertFalse(root.exists())
        data, _ = self.candidate()
        item = self.item(data, 'fe')
        create = Mock(side_effect=TimeoutError)
        scan = g.Scan(self.home, self.person, root, SimpleNamespace(messages=SimpleNamespace(create=create)), Decimal(1))
        self.assertFalse(scan.resolve('fe', data, [item], {}))
        # 일반 API 중단은 다른 측정 대상까지 추가 청구하지 않는다.
        data2, _ = self.candidate('db', 'database.tables', 'db.tables.unruled', ('table',))
        self.assertFalse(scan.resolve('db', data2, [self.item(data2, 'db')], {}))
        self.assertEqual(create.call_count, 1)

    def test_gate_verdict_reobserves_new_backend_candidates(self):
        import cat_backend_a as backend_a
        import cat_backend_b as backend_b
        import github_supplement as g
        import s2lib
        from s2fixture import build_person, express_api
        commits = express_api(schedule=False, queue=False)
        sources = commits[0][2]
        sources['server.js'] = sources['server.js'].replace('Item.find()', "Item.distinct('name')")
        home = Path(build_person(str(self.home), [('gate', commits)]))
        meta = read(home / 'people.json')
        meta[0]['repos'][0]['repoId'] = 19
        (home / 'people.json').write_text(json.dumps(meta))
        repo = s2lib.Repo('P01', read(home / 'index/P01/01-gate.json'))
        person = SimpleNamespace(pid='P01', login=meta[0]['login'], repos=[repo])
        snap = dict(memberId='a'*32, jobId=str(uuid.uuid4()), accountKey=hashlib.sha256(person.login.encode()).hexdigest(),
                    decisions=[], ruleRevision=0, catalogRevision='test')
        (home / review_pipeline.SNAPSHOT).write_text(json.dumps(snap))
        scan = g.Scan(home, person, home / 'ledger', SimpleNamespace(messages=SimpleNamespace(create=fixture_call)), Decimal(1))
        finalizer = review_pipeline.Finalizer(home, person, snap, resolve=scan.resolve)
        a, b = backend_a.extract(person), backend_b.extract(person)
        self.assertEqual(b['gate']['passed'], [])
        actual = finalizer.finalize('backend_a', backend_a, a)
        self.assertEqual(actual['variables']['backend.gate']['value'], 1, scan.summary)
        self.assertEqual(actual['stats']['reviewGates'][repo.key]['source'], 'llm')
        new_b = finalizer.finalize('backend_b', backend_b, b)
        self.assertEqual(new_b['gate']['passed'], [repo.key])
        self.assertEqual(new_b['variables']['backend.api.API1']['by_repo'][repo.key], 60)
        self.assertTrue(new_b['reviewObservation']['items'])


if __name__ == '__main__':
    if len(sys.argv) == 3 and Path(sys.argv[1]).is_dir():
        fake_process()
    else:
        unittest.main()

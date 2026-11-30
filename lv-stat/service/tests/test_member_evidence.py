"""회원 근거에 남기는 숫자·공개 저장소와 실제 집계 방식을 합성 final로 검산한다."""
import json
import os
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
import analyze
import phase2

JOB = '11111111-1111-4111-8111-111111111111'
AT = '2026-11-30T00:00:00Z'
RAW = 'SYNTHETIC_PRIVATE_MARKER'
NAMES = ['sample-lab/one', 'sample-lab/two']
CATS = {'prog': ('L', 'prog'), 'deploy': ('O', 'deploy'), 'backend_a': ('B', 'backend_a'),
        'backend_b': ('B', 'backend_b'), 'de': ('E', 'dataeng'), 'db': ('D', 'database'),
        'fe': ('F', '프론트엔드 앱'), 'ai': ('A', 'ai')}


def record(value, **fields):
    return dict(value=value, notes=RAW, evidence=[{'path': RAW}], **fields)


def sources(*values):
    return [dict(name=name, value=n) for name, n in zip(NAMES, values)]


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / JOB
        self.out = self.home / 'out/P01'
        self.out.mkdir(parents=True)
        self.repos = [dict(key=key, full_name=name, repoId=i) for i, (key, name) in enumerate(zip('xy', NAMES), 1)]
        self.profile = dict(schema=analyze.SCHEMA, jobId=JOB, analyzedAt=AT, login='sample-user',
                            categories={c: {'variables': {}} for c in 'LOBEDFA'})
        self.profile['categories']['L']['languages'] = {'Python': 3.3}

    def final(self, module, variables, **extra):
        code, category = CATS[module]
        for vid, rec in variables.items():
            if isinstance(rec, dict) and 'value' in rec:
                self.profile['categories'][code]['variables'][vid] = dict(value=rec['value'], stage=None, unknown=False)
        data = dict(category=category, pid='P01', variables=variables, s5_targets=[dict(material=RAW)], **extra)
        (self.out / f'final-{module}.json').write_text(json.dumps(data))

    def snapshot(self):
        (self.home / 'people.json').write_text(json.dumps([dict(pid='P01', login='sample-user', repos=self.repos)]))
        with patch.dict(os.environ, LV_S2_HOME=str(self.home)):
            from member_evidence import build_member_evidence
            return build_member_evidence(self.home, self.profile)

    def test_language_real_example_and_shared_days(self):
        self.final('prog', {
            'prog.commits:Python': record(120, by_repo={'x': 85, 'y': 35}),
            'prog.lines:Python': record(8000, by_repo={'x': 6000, 'y': 2000}),
            'prog.period:Python': record(90, dates_by_repo={'x': ['2026-01-01', '2026-01-30', '2026-02-28'],
                                                         'y': ['2026-02-28', '2026-03-29', '2026-03-31']}),
            'prog.commits:METAFONT': record(1, by_repo={'x': 1}),
            'prog.commits:' + RAW: record(3, by_repo={'x': 3})})
        snap = self.snapshot()
        self.assertEqual((snap['schema'], snap['jobId'], snap['analyzedAt']), ('lv-stat-member-evidence/1', JOB, AT))
        self.assertNotIn(RAW, json.dumps(snap))
        self.assertNotIn('prog.commits:METAFONT', snap['variables'])
        vs = snap['variables']
        for vid, agg, values in [('prog.commits:Python', 'sum', (85, 35)), ('prog.lines:Python', 'sum', (6000, 2000)),
                                 ('prog.period:Python', 'period', (59, 32))]:
            self.assertEqual(vs[vid], dict(aggregation=agg, availability='available', repositories=sources(*values)))

    def test_deployment_mean_includes_zero_and_data_counts_and_periods(self):
        self.final('deploy', {'deploy.repos': record(2, by_repo={'x': 1, 'y': 1}),
                              'deploy.period': record(7.5, by_repo={'x': 15, 'y': 0})})
        days = {'x': ['2026-01-01', '2026-02-01'], 'y': ['2026-02-01', '2026-02-03']}
        self.final('de', {'dataeng.dags': record(5, by_repo={'x': 2, 'y': 3}),
                          'dataeng.period': record(4, dates_by_repo=days, by_repo={'x': 2, 'y': 3})})
        self.final('db', {'database.depth': record(4, by_repo={'x': 3, 'y': 4}),
                          'database.tables': record(7, by_repo={'x': 5, 'y': 2}),
                          'database.period': record(4, dates_by_repo=days, by_repo={'x': 2, 'y': 3})})
        vs = self.snapshot()['variables']
        for vid, agg, values in [('deploy.repos', 'sum', (1, 1)), ('deploy.period', 'average', (15, 0)),
                                 ('dataeng.dags', 'sum', (2, 3)), ('dataeng.period', 'period', (2, 3)),
                                 ('database.depth', 'maximum', (3, 4)), ('database.tables', 'sum', (5, 2)),
                                 ('database.period', 'period', (2, 3))]:
            self.assertEqual(vs[vid], dict(aggregation=agg, availability='available', repositories=sources(*values)))

    def test_web_mobile_and_ai_unions_io_local_and_real_parts(self):
        keys = {'x': [RAW], 'y': [RAW, 'other']}
        self.final('fe', {'api_calls': record(3, keys_by_repo=keys, by_repo={'x': 1, 'y': 2}, mobile_keys_by_repo={'x': [RAW, 'mobile']}),
                          'data_io': record(3, keys_by_repo=keys, by_repo={'x': 1, 'y': 2}), 'events': record(0, by_repo={})})
        self.final('ai', {'ai.integrations': record(2, pairs_by_repo=keys, by_repo={'x': 1, 'y': 2, 'empty': 0}),
                          'ai.features': record(2, features_by_repo=keys, by_repo={'x': 1, 'y': 1}),
                          'ai.techniques': record(3, by_repo={'x': 2, 'y': 2}, techs_by_repo={'x': ['rag', 'agent'], 'y': ['agent', 'data_split']},
                                                  parts=dict(llm=2, ml=1, llm_list=['rag','agent'], ml_list=['data_split']))})
        vs = self.snapshot()['variables']
        for vid, agg, values in [('api_calls', 'union', (2, 2)), ('data_io', 'sum', (1, 2)),
                                 ('events', 'sum', ()), ('ai.integrations', 'union', (1, 2)),
                                 ('ai.features', 'union', (1, 2)), ('ai.techniques', 'union', (2, 2))]:
            row = vs[vid]
            self.assertEqual((row['aggregation'], row['availability'], row['repositories']),
                             (agg, 'available', sources(*values)))
        self.assertEqual(vs['ai.techniques']['parts'], {'llm': 2, 'ml': 1})
        self.assertNotIn(RAW, json.dumps(vs))

    def test_repo_with_same_day_or_same_unit_cannot_disappear_behind_global_total(self):
        # 같은 날짜/키로 전체 숫자가 이미 맞아도 다른 레포의 내역 누락을 알아볼 수 있다.
        for module, vid, field, key in [('db', 'database.period', 'dates_by_repo', '2026-01-03'),
                                        ('de', 'dataeng.period', 'dates_by_repo', '2026-01-03'),
                                        ('fe', 'api_calls', 'keys_by_repo', 'web'),
                                        ('ai', 'ai.integrations', 'pairs_by_repo', 'provider/kind'),
                                        ('ai', 'ai.techniques', 'techs_by_repo', 'agent')]:
            with self.subTest(vid=vid):
                extra = {}
                if vid == 'api_calls':
                    extra['mobile_keys_by_repo'] = {}
                if vid == 'ai.techniques':
                    extra['parts'] = {'llm': 1, 'ml': 0}
                units = {'x': [key], 'y': [key]}
                counts = {'x': 1, 'y': 1}
                for materials, availability in [(units, 'available'), ({'x': [key]}, 'unavailable')]:
                    self.final(module, {vid: record(1, by_repo=counts, **{field: materials}, **extra)})
                    row = self.snapshot()['variables'][vid]
                    self.assertEqual(row['availability'], availability)
                    self.assertEqual(row['repositories'], sources(1, 1) if availability == 'available' else [])

    def test_shared_web_mobile_api_keeps_global_count_without_claiming_missing_mobile_sources(self):
        mobile = {'y': ['shared']}
        for local, stats, availability in [
            (mobile, {'mobile': {'api_keys': 1}}, 'available'),
            ({}, {'mobile': {'api_keys': 1}}, 'unavailable'),
            (mobile, {}, 'available'),  # 구판은 모바일 별도 통계가 없다.
        ]:
            with self.subTest(local=local, stats=stats):
                self.final('fe', {'api_calls': record(1, by_repo={'x': 1}, keys_by_repo={'x': ['shared']},
                                                      mobile_keys_by_repo=local)}, stats=stats)
                category = self.profile['categories']['F']
                category['lv'] = 1.0
                before = json.dumps(category, sort_keys=True)
                row = self.snapshot()['variables']['api_calls']
                self.assertEqual(row['availability'], availability)
                self.assertEqual(row['repositories'], sources(1, 1) if availability == 'available' else [])
                self.assertEqual(json.dumps(category, sort_keys=True), before)

    def test_linguist_closes_its_input_and_caches_parsed_languages(self):
        with patch.dict(os.environ, LV_S2_HOME=str(self.home)):
            import s2lib
        data = StringIO('Python:\n  type: programming\n  extensions:\n  - ".py"\n')
        self.addCleanup(data.close)
        self.addCleanup(s2lib.linguist.cache_clear)
        s2lib.linguist.cache_clear()
        with patch('builtins.open', return_value=data) as opened:
            first = s2lib.linguist()
            self.assertEqual(first[0]['.py'], ('Python', 'programming'))
            self.assertTrue(data.closed)
            self.assertIs(s2lib.linguist(), first)
            opened.assert_called_once()

    def test_repeated_max_depth_and_mean_days_preserve_both_projects(self):
        for local, expected in [({'x': 4, 'y': 4}, 'available'), ({'x': 4}, 'unavailable')]:
            # 확정 단계와 검토로 추가한 단계도 같은 레포 단위로 합쳐야 한다.
            self.final('db', {'database.depth': record(4, by_repo=local, stages_by_repo={'x': [4], 'y': [1]},
                                                       llm_stages_by_repo={'y': [4]})})
            self.final('deploy', {'deploy.period': record(4, by_repo=local)}, stats={'period_by_repo': {'x': 4, 'y': 4}})
            rows = self.snapshot()['variables']
            for vid in ('deploy.period', 'database.depth'):
                with self.subTest(vid=vid, local=local):
                    self.assertEqual(rows[vid]['availability'], expected)
                    self.assertEqual(rows[vid]['repositories'], sources(4, 4) if expected == 'available' else [])

    def test_backend_only_selected_score_and_positive_check_origins(self):
        self.final('backend_a', {'backend.gate': record(2, by_repo={'x': dict(pass_=True), 'y': dict(pass_=True)}),
            'backend.login': record(0.0, got=1, max=3, cap=None, mine_points_zero=True, parts={'SEC1': '1/1'}, by_repo={}),
            'backend.login.SEC1': record(1, by_repo={'x': dict(score=1), 'y': dict(score=0)}),
            'backend.was': record(2.0, got=2, max=3, cap=2, mine_points_zero=False, parts={'WAS5': '2/2'}, by_repo={}),
            'backend.was.WAS5': record(2, by_repo={'x': dict(score=1), 'y': dict(score=2)})})
        self.final('backend_b', {'backend.api': record(2.0, by_repo={}, alt={'A안(규칙13)': dict(points=0, max=1),
                'B안(LLM 처음부터)': dict(points=2, max=3, lv=2.0, cap=2, mine_points_zero=False)}),
            'backend.api.API9': record(2, by_repo={'x': '3/3', 'y': '0/2'}),
            'backend.log': record(0, by_repo={}, alt={'B안(LLM 처음부터)': dict(points=1, max=3, lv=0, cap=None,
                                                                                     mine_points_zero=True)}),
            'backend.log.LOG1': record(1, by_repo={'x': dict(used=False), 'y': dict(used=True)}),
            'backend.log.LOG6': record(0, by_repo={'x': 7}), 'backend.log.' + RAW: record(1, by_repo={'y': 1})})
        vs = self.snapshot()['variables']
        self.assertEqual(vs['backend.gate']['repositories'], sources(1, 1))
        for vid, earned, cap, zero, iid, name in [('backend.login', 1, None, True, 'SEC1', NAMES[0]),
                ('backend.was', 2, 2, False, 'WAS5', NAMES[1]), ('backend.api', 2, 2, False, 'API9', NAMES[0]),
                ('backend.log', 1, None, True, 'LOG1', NAMES[1])]:
            self.assertEqual(vs[vid]['repositories'], [])
            self.assertEqual(vs[vid]['score'], dict(earned=earned, max=3, cap=cap, ownPointsZero=zero,
                checks=[dict(id=iid, points=earned, repositories=[dict(name=name)])]))
        self.assertNotIn(RAW, json.dumps(vs))

    def test_private_unverified_metadata_mismatches_and_bad_modules(self):
        self.repos.extend([dict(key='hidden', full_name='sample-lab/' + RAW, private=True, repoId=7),
                           dict(key='internal', full_name='sample-lab/internal', visibility='internal', repoId=8),
                           dict(key='no-id', full_name='sample-lab/' + RAW), dict(key='raw', repoId=6, full_name='../' + RAW)])
        self.final('deploy', {'deploy.repos': record(5, by_repo={k: 1 for k in ('x', 'hidden', 'internal', 'no-id', 'raw')}),
                              'deploy.period': record(12, by_repo={'x': 2, 'y': 3})})
        self.final('ai', {'ai.features': record(0)})
        self.final('de', {'dataeng.dags': record(1, by_repo={'x': 1})}, finalize_error=RAW)
        self.final('db', {'database.depth': record(1, by_repo={'x': 1})})
        (self.out / 'final-db.json').write_text('{"cut":')
        vs = self.snapshot()['variables']
        self.assertEqual(vs['deploy.repos'], dict(aggregation='sum', availability='partial', repositories=sources(1)))
        self.assertNotEqual(vs['deploy.period']['availability'], 'available')
        for vid in ('ai.features', 'dataeng.dags', 'database.depth'):
            self.assertEqual(vs.get(vid, {'availability': 'unavailable'})['availability'], 'unavailable')
        self.assertNotIn(RAW, json.dumps(vs))

    def test_zero_is_not_guessed_from_null_and_score_flags_are_not_inferred(self):
        self.final('fe', {'api_calls': record(None, keys_by_repo={}, mobile_keys_by_repo={}), 'events': record(0, by_repo={})})
        self.final('backend_b', {'backend.log': record(0, by_repo={}, alt={'B안(LLM 처음부터)': dict(points=0, max=3, lv=0, cap=None)}),
                                 'backend.api': record(0, by_repo={})})
        vs = self.snapshot()['variables']
        self.assertNotEqual(vs.get('api_calls', {}).get('availability'), 'available')
        self.assertEqual(vs['events']['availability'], 'available')
        self.assertIsNone(vs['backend.log']['score']['ownPointsZero'])
        self.assertNotIn('score', vs.get('backend.api', {}))

    def test_actual_backend_calculator_records_own_points_and_preserves_reviewed_points(self):
        import test_review_backend as fixture
        with patch.dict(os.environ, LV_S2_HOME=str(self.home)):
            import cat_backend_b
        with patch.object(fixture, 'B', cat_backend_b, create=True):
            data = fixture.api4_data(('x', 'y'))
        data['variables']['backend.log.LOG1'].update(value=1, by_repo={'y': {'used': True}})
        accepted = {t['target_id']: fixture.bound(t, {'shape': 'fields'}, verdict='accept') for t in data['s5_targets'] if t['repo'] == 'x'}
        result = cat_backend_b.apply_reviews(None, data, accepted)
        self.final('backend_b', result['variables'])
        vs = self.snapshot()['variables']
        self.assertEqual(vs['backend.log']['score']['ownPointsZero'], True)
        self.assertEqual(vs['backend.api']['score']['ownPointsZero'], False)
        self.assertIn(dict(id='API4', points=1, repositories=[dict(name=NAMES[0])]), vs['backend.api']['score']['checks'])

    def test_caps_exclude_repository_even_if_it_would_have_won_the_check(self):
        self.final('backend_a', {'backend.login': record(2.5, got=1, max=2, cap=None, mine_points_zero=False,
                                                         parts={'SEC7': '1/2'}),
                                 'backend.login.SEC7': record(2, by_repo={'x': dict(score=2), 'y': dict(score=1)}),
                                 'backend.login.SEC-C1': record(None, by_repo={'x': True})},
                   stats={'repo_meta': {'x': {}, 'y': {}}})
        checks = self.snapshot()['variables']['backend.login']['score']['checks']
        self.assertEqual(checks, [dict(id='SEC7', points=1, repositories=[dict(name=NAMES[1])])])

    def test_malformed_optional_data_and_wrong_binding_cannot_publish_raw_values(self):
        self.final('de', {'dataeng.dags': record(2, by_repo={'x': 2})})
        self.final('backend_b', {'backend.api': record(2, alt=None), 'backend.log': record(1, alt=[])})
        self.final('ai', {'ai.techniques': record(2, parts=dict(llm=1, ml=1),
                                                  techs_by_repo={'x': ['rag', 'agent']})})
        vs = self.snapshot()['variables']
        self.assertEqual(vs['dataeng.dags']['availability'], 'available')
        self.assertNotIn('score', vs['backend.api'])
        self.assertNotEqual(vs['ai.techniques']['availability'], 'available')
        self.profile['analyzedAt'] = RAW
        self.assertIsNone(self.snapshot())
        self.profile.update(analyzedAt=AT, jobId='other-job')
        self.assertIsNone(self.snapshot())

    def test_only_unambiguous_reviewed_log6_has_a_project(self):
        child = record(2, state='value_admin', by_repo={'x': 1, 'y': 2}, reviewSources={'y': ['admin']})
        parent = record(2.5, alt={'B안(LLM 처음부터)': dict(points=2, max=4, lv=2.5, cap=None, mine_points_zero=False)})
        for origins in ([dict(name=NAMES[1])], []):
            self.final('backend_b', {'backend.log': parent, 'backend.log.LOG6': child})
            row = self.snapshot()['variables']['backend.log']
            self.assertEqual(row['score']['checks'][0]['repositories'], origins)
            if not origins:
                self.assertEqual(row['availability'], 'partial')
            child['reviewSources']['x'] = ['admin']

    def test_phase2_keeps_generated_snapshot_and_original_binding(self):
        self.final('de', {'dataeng.dags': record(2, by_repo={'x': 2})})
        snap = self.snapshot()
        self.profile['memberEvidence'] = snap
        profile_path = self.home.parent / 'profile.json'
        analyze._write_json(profile_path, self.profile)
        self.assertTrue(phase2._apply(profile_path, JOB, {('byKind', 'E', 'data_platform'): dict(lv=1, unknown=0,repos=1)},
                                      analyze._write_json))
        analyze._write_json(self.home / analyze.PHASE2_STATE, {})
        self.assertEqual(phase2._end(self.home, profile_path, JOB, 'done', None, analyze._write_json), 'done')
        updated = json.loads(profile_path.read_text())
        self.assertEqual((updated['phase2'], updated['memberEvidence']), ('done', snap))
        self.assertEqual((snap['jobId'], snap['analyzedAt']), (updated['jobId'], updated['analyzedAt']))

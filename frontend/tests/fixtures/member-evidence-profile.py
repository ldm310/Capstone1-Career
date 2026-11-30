"""합성 final 파일을 서비스의 실제 계산기·프로필 생성기에 연결하는 계약 시험 입력."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[3] / 'lv-stat' / 'service'
JOB = {'id': '11111111-1111-4111-8111-111111111111', 'namespace': 'staging',
       'subjectId': 'synthetic-member'}
LOGIN = 'synthetic-member'
PID = 'P01'


def cell(value, **details):
    return {'value': value, **details}


def write_finals(home, incomplete):
    out = home / 'out' / PID
    out.mkdir(parents=True)
    repos = [
        dict(key='x', full_name='synthetic-owner/alpha', repoId=1, visibility='public', private=False),
        dict(key='y', full_name='synthetic-owner/beta', repoId=2, visibility='public', private=False),
    ]
    if incomplete:
        repos[1].update(full_name='synthetic-owner/unverified', visibility='internal')
    (home / 'people.json').write_text(json.dumps([dict(pid=PID, login=LOGIN, repos=repos)]))

    def final(module, category, variables):
        record = dict(pid=PID, category=category, variables=variables)
        (out / f'final-{module}.json').write_text(json.dumps(record))

    dates = {'x': ['2026-01-01', '2026-01-30', '2026-02-28'],
             'y': ['2026-02-28', '2026-03-29', '2026-03-31']}
    final('prog', 'prog', {
        'prog.commits:Python': cell(120, by_repo={'x': 85, 'y': 35}),
        'prog.lines:Python': cell(8000, by_repo={'x': 6000, 'y': 2000}),
        'prog.period:Python': cell(90, by_repo=None, dates_by_repo=dates),
        'prog.commits:C++': cell(4, by_repo={'y': 4}),
        'prog.lines:C++': cell(100, by_repo={'y': 100}),
        'prog.period:C++': cell(1, by_repo=None, dates_by_repo={'y': ['2026-02-28']}),
    })
    final('deploy', 'deploy', {
        'deploy.repos': cell(2, by_repo={'x': 1, 'y': 1}),
        'deploy.period': cell(7.5, by_repo={'x': 15, 'y': 0}),
    })
    # 같은 날의 기여 두 곳 중 하나가 빠져도 전체 기간은 1일이다.
    same_day = {'x': ['2026-02-28'], 'y': ['2026-02-28']}
    counts = {'x': 1, 'y': 1}
    final('de', 'dataeng', {
        'dataeng.dags': cell(5, by_repo={'x': 2, 'y': 3}),
        'dataeng.period': cell(1, by_repo=counts, dates_by_repo={'x': same_day['x']} if incomplete else same_day),
    })
    final('db', 'database', {
        'database.depth': cell(4, by_repo={'x': 3, 'y': 4}),
        'database.tables': cell(7, by_repo={'x': 5, 'y': 2}),
        'database.period': cell(1, by_repo=counts, dates_by_repo=same_day),
    })
    keys = {'x': ['fixture-internal-marker'], 'y': ['fixture-internal-marker', 'other']}
    counted = {'x': 1, 'y': 2}
    final('fe', '프론트엔드 앱', {
        'api_calls': cell(3, by_repo=counted, keys_by_repo=keys, mobile_keys_by_repo={'x': ['mobile']}),
        'data_io': cell(3, by_repo=counted, keys_by_repo=keys),
        'events': cell(0, by_repo={}),
    })
    techs = {'x': ['agent', 'rag'], 'y': ['model_training', 'data_split', 'cross_validation', 'eval_metrics']}
    final('ai', 'ai', {
        'ai.integrations': cell(2, by_repo=counted, pairs_by_repo=keys),
        'ai.techniques': cell(6, by_repo={'x': 2, 'y': 4}, techs_by_repo=techs, parts={'llm': 2, 'ml': 4}),
        'ai.features': cell(2, by_repo=counts, features_by_repo=keys),
    })
    final('backend_a', 'backend_a', {
        'backend.gate': cell(2, by_repo={'x': {'pass_': True}, 'y': {'pass_': True}}),
        'backend.login': cell(0, got=1, max=3, cap=None, mine_points_zero=True, parts={'SEC1': '1/1'}),
        'backend.login.SEC1': cell(1, by_repo={'x': {'score': 1}, 'y': {'score': 0}}),
        'backend.was': cell(2, got=2, max=3, cap=2, mine_points_zero=False, parts={'WAS5': '2/2'}),
        'backend.was.WAS5': cell(2, by_repo={'x': {'score': 1}, 'y': {'score': 2}}),
    })
    final('backend_b', 'backend_b', {
        'backend.api': cell(2, alt={'B안(LLM 처음부터)': dict(points=2, max=3, lv=2, cap=2, mine_points_zero=False)}),
        'backend.api.API9': cell(2, by_repo={'x': '3/3', 'y': '0/2'}),
        'backend.log': cell(0, alt={'B안(LLM 처음부터)': dict(points=1, max=3, lv=0, cap=None, mine_points_zero=True)}),
        'backend.log.LOG1': cell(1, by_repo={'x': {'used': False}, 'y': {'used': True}}),
    })


def produce(incomplete):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / JOB['id']
        write_finals(home, incomplete)
        # s2lib가 처음 불릴 때 이 경로를 고정한다.
        os.environ['LV_S2_HOME'] = str(home)
        sys.path.insert(0, str(SERVICE))
        import analyze
        import calc
        import subset
        import member_evidence

        finals = calc.load(PID)
        profile = analyze.profile_v2(
            JOB, LOGIN, dict(found=2, analyzed=2, failed=0, notes=[]),
            calc.calc_person(PID), subset.variables(finals), subset.ai_tool(finals),
            analyze._defs(), 'skipped',
        )
        profile['memberEvidence'] = member_evidence.build_member_evidence(home, profile, PID)
        return profile


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--incomplete', action='store_true')
    print(json.dumps(produce(parser.parse_args().incomplete), allow_nan=False))

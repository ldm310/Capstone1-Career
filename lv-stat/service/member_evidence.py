"""같은 분석의 final과 공개 레포 메타데이터를 회원용 숫자·식별자로만 투영한다."""
import collections
import json
import logging
import math
import re
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)
SCHEMA = 'lv-stat-member-evidence/1'
REPO_NAME = re.compile(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?/[a-zA-Z0-9_.-]{1,100}')
# final 파일 이름 → 프로필 카테고리, 추출기의 category, 허용 변수별 집계.
MODULES = {
    'prog': ('L', 'prog', {'prog.commits': 'sum', 'prog.lines': 'sum', 'prog.period': 'period'}),
    'deploy': ('O', 'deploy', {'deploy.repos': 'sum', 'deploy.period': 'average'}),
    'de': ('E', 'dataeng', {'dataeng.dags': 'sum', 'dataeng.period': 'period'}),
    'db': ('D', 'database', {'database.depth': 'maximum', 'database.tables': 'sum', 'database.period': 'period'}),
    'fe': ('F', '프론트엔드 앱', {'api_calls': 'union', 'data_io': 'sum', 'events': 'sum'}),
    'ai': ('A', 'ai', {'ai.integrations': 'union', 'ai.techniques': 'union', 'ai.features': 'union'}),
    'backend_a': ('B', 'backend_a', {'backend.gate': 'gate', 'backend.login': 'score', 'backend.was': 'score'}),
    'backend_b': ('B', 'backend_b', {'backend.api': 'score', 'backend.log': 'score'}),
}
SET_FIELDS = {'api_calls': 'keys_by_repo', 'data_io': 'keys_by_repo', 'ai.integrations': 'pairs_by_repo',
              'ai.techniques': 'techs_by_repo', 'ai.features': 'features_by_repo'}
CHECKS = {'backend.login': ('SEC', (1, 1, 1, 2, 1, 1, 2)), 'backend.was': ('WAS', (1, 1, 1, 1, 2)),
          'backend.api': ('API', (1, 1, 1, 1, 1, 1, 1, 1, 2)), 'backend.log': ('LOG', (1, 1, 1, 1, 2, 2))}


def _read(path):
    try:
        with path.open(encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as e:
        log.warning('회원 근거 파일 읽기 실패 (%s)', type(e).__name__)
        return None


def _count(n):
    return type(n) is int and 0 <= n <= 2**53 - 1


def _number(n):
    return _count(n) or (type(n) is float and math.isfinite(n) and 0 <= n <= 2**53 - 1)


def _public_names(people, profile, pid):
    if not isinstance(people, list) or len(people) != 1 or not isinstance(people[0], dict):
        return {}
    person = people[0]
    if person.get('pid') != pid or person.get('login') != profile.get('login') or not isinstance(person.get('repos'), list):
        return {}
    keys = collections.Counter()
    names = {}
    for repo in person['repos']:
        if not isinstance(repo, dict) or not isinstance(repo.get('key'), str) or not repo['key']:
            continue
        key = repo['key']
        keys[key] += 1
        name, repo_id = repo.get('full_name'), repo.get('repoId')
        # 레포 탐색에서 GitHub가 private=False와 양의 ID를 함께 준 레포에만 repoId를 보관한다.
        if (repo.get('private', False) is False and repo.get('public', True) is True
                and repo.get('visibility', 'public') == 'public' and _count(repo_id) and repo_id
                and isinstance(name, str) and REPO_NAME.fullmatch(name)
                and name.split('/')[1] not in ('.', '..')):
            names[key] = (name, repo_id)
    ids = collections.Counter(i for _, i in names.values())
    folded = collections.Counter(name.lower() for name, _ in names.values())
    return {k: name for k, (name, i) in names.items() if keys[k] == ids[i] == folded[name.lower()] == 1}


@lru_cache(maxsize=1)
def _languages():
    import s2lib  # 작업자의 기존 표준 라이브러리 기반 Linguist 분류표
    exts, files = s2lib.linguist()
    excluded = (s2lib.NOT_A_LANGUAGE - {'Groovy'}) | {'METAFONT', 'PLpgSQL', 'TSQL', 'SQLPL', 'PLSQL'}
    return {'SQL'} | {name for tags in (exts, files) for name, kind in tags.values()
                      if kind == 'programming' and name not in excluded}


def _sets(rec, field, as_dates=False):
    by = rec.get(field)
    if not isinstance(by, dict):
        return None
    local = {}
    for key, values in by.items():
        if not isinstance(values, list) or not all(isinstance(x, str) and x for x in values):
            return None
        if as_dates:
            try:
                days = [date.fromisoformat(x) for x in values]
            except ValueError:
                return None
            if any(day.isoformat() != x for day, x in zip(days, values)):
                return None
            local[key] = set(days)
        else:
            local[key] = set(values)
    return local


def _counts_agree(vid, recorded, observed):
    """같은 관측에서 생산한 보조 숫자로 전역 중복에 가려진 레포별 누락을 검출한다."""
    if not isinstance(recorded, dict) or not all(_count(n) for n in recorded.values()):
        return False
    if vid in ('database.period', 'dataeng.period'):
        return recorded == observed  # 같은 레포 키로 일수와 날짜를 함께 기록한다.
    if vid == 'ai.features':
        # 사본에서 찾은 같은 기능은 by_repo에서 최초 레포에만 센다. 로컬 관측 수의 하한이다.
        return all(n <= observed.get(key, 0) for key, n in recorded.items())
    # 키 목록은 빈 레포를 생략할 수 있고, 수에는 0이 남을 수 있다.
    return all(recorded.get(key, 0) == observed.get(key, 0) for key in recorded.keys() | observed.keys())


def _depths(rec):
    """규칙 단계와 추가 확정 단계를 합쳐 레포별 최댓값을 복원한다."""
    by = {}
    for field in ('stages_by_repo', 'llm_stages_by_repo'):
        stages = rec.get(field, {})
        if not isinstance(stages, dict):
            return None
        for key, values in stages.items():
            if not isinstance(values, list) or not all(_count(n) and 1 <= n <= 5 for n in values):
                return None
            by[key] = max(by.get(key, 0), max(values, default=0))
    return by


def _measure(vid, agg, fin, row):
    """-> (레포별 수, 검산한 전체 값). 자료가 없거나 잘못됐으면 None."""
    rec = fin['variables'][vid]
    if agg == 'period' or vid in SET_FIELDS:
        field = 'dates_by_repo' if agg == 'period' else SET_FIELDS[vid]
        local = _sets(rec, field, agg == 'period')
        if local is None:
            return None
        size = len
        if agg == 'period':
            from s2lib import duration_days
            size = duration_days
        values = {k: size(xs) for k, xs in local.items()}
        if not vid.startswith('prog.period:') and not _counts_agree(vid, rec.get('by_repo'), values):
            return None
        if vid == 'api_calls':
            # by_repo는 웹 키만 센다. 웹 내역을 검산한 다음 모바일과 합친다.
            mobile = _sets(rec, 'mobile_keys_by_repo')
            if mobile is None:
                return None
            stats = fin.get('stats')
            mobile_stats = stats.get('mobile') if isinstance(stats, dict) else None
            if isinstance(mobile_stats, dict) and 'api_keys' in mobile_stats:
                recorded = mobile_stats['api_keys']
                if not _count(recorded) or recorded != len(set().union(*mobile.values())):
                    return None
            for key, units in mobile.items():
                local.setdefault(key, set()).update(units)
                values[key] = len(local[key])
        global_set = set().union(*local.values())
        if vid == 'ai.techniques':
            from cat_ai_rules import TECH_LLM, TECH_ML
            if global_set.difference(TECH_LLM, TECH_ML):
                return None
            parts = {k: len(global_set.intersection(ids)) for k, ids in (('llm', TECH_LLM), ('ml', TECH_ML))}
            if parts != row.get('parts'):
                return None
        return values, sum(values.values()) if agg == 'sum' else size(global_set)

    by = rec.get('by_repo')
    if not isinstance(by, dict):
        return None
    if agg == 'gate':
        if not all(isinstance(v, dict) and type(v.get('pass_')) is bool for v in by.values()):
            return None
        by = {k: int(v['pass_']) for k, v in by.items()}
    if not all(_count(n) for n in by.values()):
        return None
    if vid == 'deploy.repos' and any(n > 1 for n in by.values()):
        return None
    if agg == 'maximum':
        if (any(n > 5 for n in by.values()) or
                any(k in rec for k in ('stages_by_repo', 'llm_stages_by_repo')) and _depths(rec) != by):
            return None
        return by, max(by.values(), default=0)
    if agg == 'average':
        stats = fin.get('stats')
        if isinstance(stats, dict) and 'period_by_repo' in stats:
            recorded = stats['period_by_repo']
            if not isinstance(recorded, dict) or not all(_count(n) for n in recorded.values()) or recorded != by:
                return None
        return by, round(sum(by.values()) / len(by), 1) if by else 0
    return by, sum(by.values())


def _origins(iid, item, points, excluded):
    """선택된 점수의 양성 근거가 있는 레포 키. 후보 수·분모만 있는 레포는 제외한다."""
    by = item.get('by_repo')
    if not isinstance(by, dict):
        return set()
    if iid == 'LOG5':
        # set·format 개수만으로 작성자 조건을 확인할 수 없다. 추출기는 성공 레포에만 이 규칙의 근거를 남긴다.
        evidence = item.get('evidence')
        if not isinstance(evidence, list):
            return set()
        return {e['repo'] for e in evidence if isinstance(e, dict) and isinstance(e.get('repo'), str) and e['repo'] in by
                and e.get('rule') == 'backend.log.LOG5.set@1'}
    if iid == 'LOG6':
        # 이 항목은 긍정 판정이 있어야만 2점이다. 적용한 판정이 여러 레포에 걸치면 긍정 레포를 복구할 수 없다.
        reviewed = item.get('reviewSources')
        if (isinstance(reviewed, dict) and len(reviewed) == 1 and item.get('state') in ('value_admin', 'value_auto', 'value_llm')):
            key, sources = next(iter(reviewed.items()))
            if key in by and isinstance(sources, list) and sources and all(x in ('admin', 'auto', 'llm') for x in sources):
                return {key}
        return set()
    keys = set()
    for key, value in by.items():
        if key in excluded:
            continue
        fields = value if isinstance(value, dict) else {}
        if iid == 'SEC4':
            num, den = fields.get('num'), fields.get('den')
            good = _count(num) and _count(den) and 0 < num <= den
        elif iid.startswith(('SEC', 'WAS')):
            good = _count(fields.get('score')) and fields['score'] == points
        elif iid in ('API1', 'API5'):
            good = _count(value) and value > 0
        elif iid == 'API8':
            good = value == 'pass'
        elif iid.startswith('API'):
            m = re.fullmatch(r'([0-9]{1,15})/([0-9]{1,15})', value) if isinstance(value, str) else None
            good = m and 0 < int(m[1]) <= int(m[2])
        elif iid == 'LOG1':
            good = fields.get('used') is True
        elif iid == 'LOG2':
            good = fields.get('ok') is True
        elif iid == 'LOG3':
            good = any(_count(fields.get(k)) and fields[k] > 0 for k in ('own', 'library'))
        elif iid == 'LOG4':
            good = all(_count(fields.get(k)) and fields[k] > 0 for k in ('level', 'keep'))
        else:
            good = False
        if good:
            keys.add(key)
    return keys


def _cap_exclusions(vid, fin):
    caps = {'backend.login': ('SEC-C1', 'SEC-C2', 'SEC-C3'), 'backend.was': ('WAS-C1',)}
    bad = set()
    for cap in caps.get(vid, ()):
        rec = fin['variables'].get(f'{vid}.{cap}', {})
        if not isinstance(rec, dict) or not isinstance(rec.get('by_repo', {}), dict):
            return None
        bad.update(k for k, hit in rec.get('by_repo', {}).items() if hit is True)
    if bad:
        # cat_backend_a.var_calc는 active 일부만 상한 실수가 있을 때 그 레포들을 제외한다.
        stats = fin.get('stats')
        active = stats.get('repo_meta') if isinstance(stats, dict) else None
        if not isinstance(active, dict) or not bad.issubset(active):
            return None
        if len(active) == len(bad):
            return set()
    return bad


def _score(vid, fin, rec, names, row):
    uses_parts = vid in ('backend.login', 'backend.was')
    selected = rec
    if not uses_parts:
        alt = rec.get('alt')
        selected = alt.get('B안(LLM 처음부터)') if isinstance(alt, dict) else None
    if not isinstance(selected, dict):
        return
    earned, mx = selected.get('got' if uses_parts else 'points'), selected.get('max')
    cap, zero = selected.get('cap'), selected.get('mine_points_zero')
    known_caps = (1, 2) if vid == 'backend.login' else (2,)
    if (not _count(earned) or not _count(mx) or not 0 < mx <= sum(CHECKS[vid][1]) or earned > mx
            or 'cap' not in selected or (cap is not None and not (_count(cap) and cap in known_caps))
            or (zero is not None and type(zero) is not bool) or (not uses_parts and selected.get('lv') != rec['value'])):
        return
    actual = 0.0 if zero is True else earned / mx * 5
    if cap is not None:
        actual = min(cap, actual)
    if round(actual, 1) != rec['value'] and not (zero is None and rec['value'] == 0):
        return
    score = dict(earned=earned, max=mx, cap=cap, ownPointsZero=zero, checks=[])
    row['score'] = score
    row['availability'] = 'partial'
    excluded = _cap_exclusions(vid, fin)
    if excluded is None:
        return
    parts = rec.get('parts')
    if uses_parts and not isinstance(parts, dict):
        return
    complete = True
    prefix, maximums = CHECKS[vid]
    for n, maximum in enumerate(maximums, 1):
        iid = prefix + str(n)
        item = fin['variables'].get(f'{vid}.{iid}')
        if not isinstance(item, dict):
            continue
        if uses_parts:
            # parts는 일부 상한 레포를 뺀 뒤 실제로 더한 점수다. 하위 value는 빼기 전 값일 수 있다.
            part = parts.get(iid)
            if part == 'bonus+1' and iid == 'WAS4':
                pts = 1
            else:
                m = re.fullmatch(r'([0-2])/([12])', part) if isinstance(part, str) else None
                pts = int(m[1]) if m and int(m[2]) == maximum else None
        else:
            pts = item.get('value') if item.get('state') != 'not_applicable' else None
        if not _count(pts) or not 0 < pts <= maximum:
            continue
        origins = _origins(iid, item, pts, excluded)
        confirmed = sorted(names[k] for k in origins if k in names)
        score['checks'].append(dict(id=iid, points=pts, repositories=[dict(name=name) for name in confirmed]))
        if not origins or len(confirmed) != len(origins):
            complete = False
        if item.get('reviewSources') and iid in ('LOG2', 'LOG3', 'LOG4', 'LOG5', 'API5'):
            complete = False
        if iid == 'LOG5' and isinstance(item.get('evidence'), list) and len(item['evidence']) >= 20:
            complete = False
    check_total = sum(c['points'] for c in score['checks'])
    if check_total > earned:
        score['checks'] = []
    elif complete and check_total == earned:
        row['availability'] = 'available'


def _project(vid, agg, fin, cell, names):
    row = dict(aggregation=agg, availability='unavailable', repositories=[])
    rec = fin['variables'][vid]
    if (not isinstance(rec, dict) or not isinstance(cell, dict) or not _number(cell.get('value'))
            or not _number(rec.get('value')) or rec['value'] != cell['value']
            or str(rec.get('state', '')).startswith('unknown')):
        return row
    if agg == 'score':
        _score(vid, fin, rec, names, row)
    else:
        if vid == 'ai.techniques':
            parts = rec.get('parts')
            if (isinstance(parts, dict) and all(_count(parts.get(k)) for k in ('llm', 'ml'))
                    and parts['llm'] + parts['ml'] == cell['value']):
                row['parts'] = {k: parts[k] for k in ('llm', 'ml')}
        measured = _measure(vid, agg, fin, row)
        if measured is None or measured[1] != cell['value']:
            return row
        by = measured[0]
        row['repositories'] = sorted((dict(name=names[k], value=n) for k, n in by.items() if k in names),
                                     key=lambda r: r['name'])
        if len(row['repositories']) == len(by):
            row['availability'] = 'available'
        elif row['repositories']:
            row['availability'] = 'partial'
    return row


def build_member_evidence(home, profile, pid='P01'):
    """같은 작업 폴더의 확인 가능한 final만 읽는다. 입력 파일과 프로필을 고치지 않는다."""
    home = Path(home)
    if (home.name != profile.get('jobId') or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', home.name)
            or not isinstance(profile.get('analyzedAt'), str)):
        return None
    try:
        datetime.strptime(profile['analyzedAt'], '%Y-%m-%dT%H:%M:%SZ')  # lines.now_iso의 형식
    except ValueError:
        return None
    names = _public_names(_read(home / 'people.json'), profile, pid)
    rows = {}
    for module, (code, category, allowed) in MODULES.items():
        cells = profile['categories'].get(code, {}).get('variables', {})
        if not cells:
            continue
        fin = _read(home / 'out' / pid / f'final-{module}.json')
        if (not isinstance(fin, dict) or 'finalize_error' in fin or fin.get('category') != category
                or fin.get('pid') != pid or not isinstance(fin.get('variables'), dict)):
            continue
        for vid in cells:
            if vid not in fin['variables']:
                continue
            base = vid
            if module == 'prog':
                base, _, language = vid.partition(':')
                if base not in allowed or language not in _languages():
                    continue
            agg = allowed.get(base)
            if agg:
                row = _project(vid, agg, fin, cells[vid], names)
                applications = fin.get('reviewObservation', {}).get('applications', [])
                recorded = fin['variables'][vid].get('reviewSources') if isinstance(fin['variables'][vid], dict) else None
                if (isinstance(recorded, list) and 'llm' in recorded) or any(
                       a.get('source') == 'llm' and a.get('effect') == 'applied'
                       and (a.get('variableId') == vid or agg == 'score' and a.get('variableId', '').startswith(vid + '.'))
                       for a in applications):
                    row['sources'] = ['llm']
                rows[vid] = row
    if rows:
        return dict(schema=SCHEMA, jobId=profile['jobId'], analyzedAt=profile['analyzedAt'], variables=rows)
    return None

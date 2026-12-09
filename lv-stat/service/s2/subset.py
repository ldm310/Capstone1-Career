#!/usr/bin/env python3
"""lv-stat 2판 고침 2·3·4: 레포 부분집합으로 카테고리 LV를 다시 계산한다(기술별·종류별·갈래별 LV의 재료). 2026-11-29.

usage: python3 -I -B subset.py P01 <요청.json> <결과.json>
- 요청 {"entries": [{"id": [field, C, key], "c": C, "units": [...]}], "backend": [{"id": [...], "vpid": "P0k", "units": [...]}]}
  → 결과 {"results": [{"id": [...], "entry": {lv, unknown, repos}}]}(entries 다음 backend, 요청 차례).
- 마무리 파일(out/<pid>/final-*.json, calc.load)만 읽는다. 받은 레포·색인은 읽지 않는다. 결과 파일은 임시 파일에 쓰고 바꿔 넣는다.

부분집합 S = 단위(레포 키나 '<레포>/<폴더>')를 레포로 바꾼 것(u.split('/', 1)[0], 같은 레포는 한 번). s2 재료가 레포 단위라
폴더 단위도 그 레포의 재료로 센다(설계 R20·R35. 폴더별 재료는 설계 3장의 5가지 고침 밖). 재료(B1~B4 칸):
- L: 언어마다 커밋 Σby_repo, 바꾼 줄 Σby_repo, 기간 duration_days(∪dates_by_repo) → 단계 평균, 가장 높은 언어.
  언어 기록이 하나도 없고 prog 파일이 있으면 0.0(calc.programming과 같음). S에 그 언어 재료가 없으면 그 언어는 0단계들이다.
- O: 배포한 레포 Σdeploy.repos.by_repo, 기간 = S 안에 있는 deploy.period.by_repo 값의 평균(소수 한 자리 round, 추출기와 같음, 없으면 0).
- E: DAG Σby_repo, 기간 duration_days(∪dates_by_repo).
- D: 깊이 max(by_repo, 없으면 0)(값이 곧 단계), 테이블 Σby_repo, 기간 duration_days(∪dates_by_repo).
- F: API |∪keys_by_repo ∪ ∪mobile_keys_by_repo|, 송수신 Σ len(data_io.keys_by_repo[r])(1판 값은 (레포, 키)마다 ok 한 줄이라
  사본이 같은 ok 키를 되풀이하면 두 번 센다), 이벤트 Σby_repo. B4의 모바일 모름 규칙을 S마다 쓴다: S 안에 모바일 앱 레포
  (stats.mobile.repos ∩ S, 내 줄이 있는 모바일 앱 코드 파일의 레포)가 있고 API(또는 송수신) 값이 0이면 그 값은 None(모름).
  모바일 API 호출 곳이 0곳이어도 같다(최종 검토 고침: cat_fe와 같은 규칙. 모바일 API 호출 곳은 모바일 앱 레포에만 있다).
- A: 연동 |∪pairs_by_repo|. 기법은 llm = |∪techs_by_repo ∩ TECH_LLM|, ml = |∪techs_by_repo ∩ TECH_ML|이고 값은 llm + ml,
  단계는 둘을 따로 단계로 바꾼 높은 쪽(calc.techniques와 같음). 기능 |∪features_by_repo|.
- 날짜(dates_by_repo)는 한국 시간 날짜 글자('YYYY-MM-DD')라 date.fromisoformat으로 바꾼다(kst_date는 시각 글자용이다. 시간대 없는
  날짜에 쓰면 이 컴퓨터의 시간대로 하루 밀릴 수 있다).
- 기록(변수)이 없으면 값은 None(모름)이다. 대기(LLM 보충 끔, calc.read와 같은 뜻): 그 변수의 사람 단위 대기 수(calc.waiting)가 1
  이상이고, 남은 LLM 대상 중 레포가 S에 있는 것이 있으면 S의 대기다(대기 수는 있는데 그 변수의 대상이 목록에 없으면 어느 레포인지
  몰라 모든 S의 대기로 본다). 대기인 0은 None, 대기는 모름 1개다. AI 대상의 var는 'ai.' 없는 이름이다(TARGET_VAR).
  추출기가 사람마다 LLM 대상 수를 상한에서 끊었으면(cat_fe S5_CAP·stats의 상한 넘은 수, cat_ai CAP_*, cap_bound) 잘린 대상의 레포는
  목록에 없으므로 그 변수는 모든 S의 대기다(목록에 없는 레포만 든 S가 확인된 0이 되지 않게. 2026-11-29 검토).
- 기록 상태가 'unknown_'로 시작하면('unknown_mobile' 빼고, 예: LLM 답이 3번 '모름'인 unknown_failed) 모든 S에서 None(모름)이다.
  calc는 그런 기록의 값이 0이면 0으로 읽는다(cat_de·cat_fe의 unknown_failed는 값 0을 남긴다). 그 경우만 모든 레포 값이 calc와 다르다.
- 결과의 repos는 L·O·E·D·F·A가 레포 수(len(S)), backend_of가 단위 수다. 모든 레포면 lv·unknown이 calc.calc_person과 같다.
- 기록만: 같은 프로젝트 사본은 추출기가 처음 레포에만 센 커밋·줄·테이블·DAG·배포 레포가 있고 프로그래밍 날짜도 처음 레포에만 있다.
  그래서 사본만 든 S는 그 값이 0이고, 레포 합은 조금 적을 수 있다.
- 변수 값(variables): 칸마다 {value, stage, unknown}. unknown은 calc와 같다(단계가 없거나 대기). 백엔드 성분은 단계가 없고
  (stage None) 값이 없거나 대기이면 unknown이다. 값은 기록의 수 그대로다(4는 4.0이 아니라 4).
- AI 도구 값(ai_tool): prStage = 검증된 AI PR 수의 단계(PR_STAGES, 값이 없으면 0). trace = ai.tool_trace 값(참·거짓이 확인된
  것만, 미확정(None)·기록 없음은 None, 프로필 2판 aiTool.trace는 boolean | null).
"""
import collections
import datetime
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calc  # noqa: E402
import cat_ai as AI  # noqa: E402  LLM 대상 상한(CAP_*)만 쓴다
import cat_ai_rules as R  # noqa: E402
import cat_fe as FE  # noqa: E402  LLM 대상 상한(S5_CAP)만 쓴다
import s2lib as L  # noqa: E402

CODES = ('L', 'O', 'E', 'D', 'F', 'A')
PR_STAGES = [1, 2, 5, 12, 30]      # 「문서」 lv-calc 검증된 AI PR 수 단계 시작값
TARGET_VAR = {'ai.integrations': 'integrations', 'ai.techniques': 'techniques', 'ai.features': 'features'}
TECH_LLM, TECH_ML = frozenset(R.TECH_LLM), frozenset(R.TECH_ML)
PID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
# cat_fe의 S5 대상 (3) 규칙 없는 스택·못 읽은 파일의 틀(이벤트·API 대상을 합쳐 S5_CAP['events']개까지 낸다. 상한 넘은 수 기록은 없다)
FE_SEC3 = ('fe.events_file', 'fe.api_file')
FE_OVER = {'api_calls': 'api_unresolved_over_cap', 'data_io': 'data_io_partial_over_cap'}   # cat_fe stats: 상한 때문에 못 낸 대상 수
AI_CAP = {'ai.integrations': AI.CAP_INT, 'ai.features': AI.CAP_FEAT}
AI_ANY, AI_ANY_CAP = 'ai.technique.any', 4   # cat_ai는 'ML 낱말만, 신호 없음' 대상을 ml_trace[:4]로 4곳까지 낸다(이름 있는 상수 없음)


def repos_of(units):
    """단위 → 레포 키(정렬, 같은 레포는 한 번). 레포 키에는 '/'가 없다(analyze의 레포 키 규칙 '[A-Za-z0-9._-]')."""
    return sorted({u.split('/', 1)[0] for u in units})


def _rec(d, key, vid):
    """변수 기록. 없으면 None."""
    r = calc.variables(d, key).get(vid)
    return r if isinstance(r, dict) else None


def _by(r, field='by_repo'):
    v = (r or {}).get(field)
    return v if isinstance(v, dict) else {}


def _sum(r, S):
    """Σ by_repo[레포](S 안, 수만)"""
    by = _by(r)
    return sum(x for x in (calc.num(by.get(k)) for k in S) if x is not None)


def _union(r, field, S):
    by = _by(r, field)
    return {x for k in S for x in by.get(k) or []}


def _days(r, S):
    """duration_days(S 안 dates_by_repo의 합집합)"""
    by = _by(r, 'dates_by_repo')
    return L.duration_days([datetime.date.fromisoformat(x) for k in S for x in by.get(k) or []])


def _count(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def cap_bound(d, key, vid):
    """추출기가 사람마다 낸 LLM 대상 수를 상한에서 끊었으면 참(목록에 없는 레포의 대상이 잘렸을 수 있음).
    fe: API·송수신은 stats의 상한 넘은 수(> 0)를 보고, 기록이 없으면 그 변수의 대상 수 ≥ S5_CAP. 이벤트(와 규칙 없는 스택의 API 대상)는
    (3)의 대상 수 ≥ S5_CAP['events']. ai: 연동·기능은 그 변수의 대상 수 ≥ CAP_INT·CAP_FEAT, 기법은 한 기법(group)의 대상 수 ≥ CAP_TECH_PER
    이거나 'ai.technique.any' 대상 수 ≥ 4. 상한과 같은 수만 남았으면 잘린 것이 없어도 참으로 본다(모름 쪽으로)."""
    f = d.get(key) or {}
    ts = [t for t in f.get('s5_targets') or [] if isinstance(t, dict) and t.get('trace') != 'no_trace']
    mine = [t for t in ts if t.get('var') == TARGET_VAR.get(vid, vid)]
    if key == 'fe':
        sec3 = sum(1 for t in ts if t.get('template') in FE_SEC3) >= FE.S5_CAP['events']
        if vid == 'events':
            return sec3
        if vid not in FE_OVER:
            return False
        over = _count((f.get('stats') or {}).get(FE_OVER[vid]))
        hit = over > 0 if over is not None else sum(1 for t in mine if t.get('template') not in FE_SEC3) >= FE.S5_CAP[vid]
        return hit or (vid == 'api_calls' and sec3)
    if key == 'ai':
        known = (f.get('stats') or {}).get('reviewCapBound')
        if isinstance(known, list):
            return vid in known
        if vid in AI_CAP:
            return len(mine) >= AI_CAP[vid]
        if vid == 'ai.techniques':
            groups = collections.Counter(t.get('group') for t in mine if t.get('group'))
            return (any(n >= AI.CAP_TECH_PER for n in groups.values())
                    or sum(1 for t in mine if t.get('template') == AI_ANY) >= AI_ANY_CAP)
    return False


def held(d, key, vid, S):
    """S 안의 대기(머리 설명). calc.waiting이 0이면(대상만 남은 답 반영 파일 포함) 대기가 아니다.
    대상 수가 상한에 걸렸으면(cap_bound) 목록만으로 레포를 가리지 못하므로 모든 S의 대기다."""
    if calc.waiting(d, key, vid) <= 0:
        return False
    record = d.get(key) or {}
    var = TARGET_VAR.get(vid, vid)
    ts = [t for t in record.get('s5_targets') or [] if isinstance(t, dict) and t.get('var') == var
          and t.get('trace') != 'no_trace']
    stats = record.get('stats') or {}
    if key in ('fe', 'deploy', 'de', 'db') and isinstance(stats.get('reviewOmittedByRepo'), dict):
        fields = ('reviewOmittedByRepo', 'reviewMissingByRepo', 'reviewDependentByRepo')
        if any(stats.get(field, {}).get(vid, {}).get(repo, 0) > 0 for field in fields for repo in S):
            return True
        return any(t.get('repo') in S for t in ts)
    if cap_bound(d, key, vid):
        return True
    return not ts or any(t.get('repo') in S for t in ts)


def failed(d, key, vid):
    """기록 상태가 'unknown_'로 시작하면(모바일 모름 'unknown_mobile'은 뺌, S마다 B4 규칙으로 셈) 모든 S에서 모름이다.
    LLM 답이 '모름'인 변수(unknown_failed)를 레포 재료로 다시 세어 0으로 만들지 않는다."""
    st = (_rec(d, key, vid) or {}).get('state')
    return isinstance(st, str) and st.startswith('unknown_') and st != 'unknown_mobile'


def staged(d, key, vid, v, S, starts):
    """-> (단계, 모름). v = S에서 다시 센 값(기록이 없으면 None). calc.read와 같이 대기인 0·없음은 None."""
    h = held(d, key, vid, S)
    v = None if (h and not v) or failed(d, key, vid) else v
    s = calc.stage(v, starts)
    return s, s is None or h


def _programming(d, S):
    """-> (lv, unknown). calc.programming을 S의 재료로."""
    langs = {}
    for vid, r in calc.variables(d, 'prog').items():
        base, _, lang = vid.partition(':')
        if lang and base in calc.PROG and isinstance(r, dict):
            langs.setdefault(lang, {})[base] = (None if failed(d, 'prog', vid) else
                                                _days(r, S) if base == 'prog.period' else _sum(r, S))
    best, unknown = None, 0
    for vals in langs.values():
        stages = [calc.stage(vals.get(k), calc.FIXED[k]) for k in calc.PROG]
        unknown += stages.count(None)
        lv = calc.mean_known(stages)
        if lv is not None and (best is None or lv > best):
            best = lv
    if best is not None:
        return calc.r1(best), unknown
    return (0.0 if not langs and 'prog' in d else None), unknown


def _deploy(d, S):
    reps, per = _rec(d, 'deploy', 'deploy.repos'), _rec(d, 'deploy', 'deploy.period')
    v_reps = None if reps is None else _sum(reps, S)
    v_per = None
    if per is not None:
        vals = [x for x in (calc.num(_by(per).get(k)) for k in S) if x is not None]
        v_per = round(sum(vals) / len(vals), 1) if vals else 0
    return calc.category('O', [staged(d, 'deploy', 'deploy.repos', v_reps, S, calc.FIXED['deploy.repos']),
                               staged(d, 'deploy', 'deploy.period', v_per, S, calc.FIXED['deploy.period'])])


def _dataeng(d, S):
    dags, per = _rec(d, 'de', 'dataeng.dags'), _rec(d, 'de', 'dataeng.period')
    return calc.category('E', [staged(d, 'de', 'dataeng.dags', None if dags is None else _sum(dags, S), S, calc.FIXED['dataeng.dags']),
                               staged(d, 'de', 'dataeng.period', None if per is None else _days(per, S), S, calc.FIXED['dataeng.period'])])


def depth_of(d, units):
    """-> (DB 깊이 단계, 모름): S 안 by_repo의 최댓값(값이 곧 단계). calc_person의 depth를 S로."""
    S = set(repos_of(units))
    r = _rec(d, 'db', 'database.depth')
    v = None
    if r is not None:
        v = max([x for x in (calc.num(_by(r).get(k)) for k in S) if x is not None], default=0)
    h = held(d, 'db', 'database.depth', S)
    v = None if (h and not v) or failed(d, 'db', 'database.depth') else v
    return (None if v is None else int(v)), (v is None or h)


def _database(d, S):
    tab, per = _rec(d, 'db', 'database.tables'), _rec(d, 'db', 'database.period')
    return calc.category('D', [depth_of(d, S),
                               staged(d, 'db', 'database.tables', None if tab is None else _sum(tab, S), S, calc.FIXED['database.tables']),
                               staged(d, 'db', 'database.period', None if per is None else _days(per, S), S, calc.FIXED['database.period'])])


def _frontend(d, S):
    api, dio, ev = _rec(d, 'fe', 'api_calls'), _rec(d, 'fe', 'data_io'), _rec(d, 'fe', 'events')
    app_repos = (((d.get('fe') or {}).get('stats') or {}).get('mobile') or {}).get('repos') or []
    mobile = bool(set(app_repos) & S)           # S 안에 모바일 앱 레포가 있음(cat_fe의 mobile_repos)
    v_api = None
    if api is not None:
        v_api = len(_union(api, 'keys_by_repo', S) | _union(api, 'mobile_keys_by_repo', S))
        if v_api == 0 and mobile:               # B4: 키 0개인데 모바일 앱 코드가 있으면 0이 아니라 모름
            v_api = None
    v_dio = None
    if dio is not None:
        by = _by(dio, 'keys_by_repo')
        v_dio = sum(len(by.get(k) or []) for k in S)
        if v_dio == 0 and mobile:               # B4: 모바일 송수신은 재지 않음
            v_dio = None
    return calc.category('F', [staged(d, 'fe', 'api_calls', v_api, S, calc.FIXED['api_calls']),
                               staged(d, 'fe', 'data_io', v_dio, S, calc.FIXED['data_io']),
                               staged(d, 'fe', 'events', None if ev is None else _sum(ev, S), S, calc.FIXED['events'])])


def _ai(d, S):
    ints, tech, feat = _rec(d, 'ai', 'ai.integrations'), _rec(d, 'ai', 'ai.techniques'), _rec(d, 'ai', 'ai.features')
    t_part = (None, True)
    if tech is not None and not failed(d, 'ai', 'ai.techniques'):
        have = _union(tech, 'techs_by_repo', S)
        llm, ml = len(have & TECH_LLM), len(have & TECH_ML)
        h = held(d, 'ai', 'ai.techniques', S)
        if not (h and not llm + ml):
            t_part = max(calc.stage(llm, calc.SPEC['ai.techniques.llm']), calc.stage(ml, calc.SPEC['ai.techniques.ml'])), h
    return calc.category('A', [
        staged(d, 'ai', 'ai.integrations', None if ints is None else len(_union(ints, 'pairs_by_repo', S)), S, calc.SPEC['ai.integrations']),
        t_part,
        staged(d, 'ai', 'ai.features', None if feat is None else len(_union(feat, 'features_by_repo', S)), S, calc.SPEC['ai.features'])])


CATEGORY = {'O': _deploy, 'E': _dataeng, 'D': _database, 'F': _frontend, 'A': _ai}


def recompute(code, d, units):
    """-> {lv, unknown, repos}: d(calc.load)의 재료 중 단위가 가리키는 레포의 것만으로 센 카테고리 code(L·O·E·D·F·A)."""
    S = set(repos_of(units))
    if code == 'L':
        lv, unknown = _programming(d, S)
    elif code in CATEGORY:
        c = CATEGORY[code](d, S)
        lv, unknown = c['lv'], c['unknown']
    else:
        raise ValueError('다시 셀 수 없는 카테고리: %r' % (code,))
    return {'lv': lv, 'unknown': unknown, 'repos': len(S)}


def backend_of(d_virtual, d, units):
    """-> {lv, unknown, repos}: 게이트·로그인·WAS·API·로그는 d_virtual(폴더로 거른 가상 사람)의 값, DB 깊이·운영 배포는 d의 S 재료.
    알려진 섞임(R35): 깊이·배포도 단위를 레포로 바꾸므로 같은 레포 안 두 백엔드 단위는 같은 깊이·배포를 쓴다. repos = 단위 수."""
    b = calc.backend(d_virtual, depth_of(d, units), recompute('O', d, units))
    return {'lv': b['lv'], 'unknown': b['unknown'], 'repos': len(set(units))}


def _read(d, key, vid):
    """-> (값, 대기): calc.read와 같고, 값은 기록의 수 그대로다."""
    v, h = calc.read(d, key, vid)
    if v is not None:
        v = calc.variables(d, key)[vid]['value']
    return v, h


def _cell(v, s, unknown):
    return {'value': v, 'stage': s, 'unknown': unknown}


def _staged_cell(d, key, vid, starts):
    v, h = _read(d, key, vid)
    s = calc.stage(v, starts)
    return _cell(v, s, s is None or h)


def variables(d):
    """-> {C: {변수 id: {value, stage, unknown}}}(프로필 2판 categories.<C>.variables)"""
    L_ = {}
    for vid, r in calc.variables(d, 'prog').items():
        base, _, lang = vid.partition(':')
        if lang and base in calc.PROG and isinstance(r, dict):
            L_[vid] = _staged_cell(d, 'prog', vid, calc.FIXED[base])
    B_ = {}
    for key, vid in (('backend_a', 'backend.gate'), ('backend_a', 'backend.login'), ('backend_a', 'backend.was'),
                     ('backend_b', 'backend.api'), ('backend_b', 'backend.log')):
        v, h = _read(d, key, vid)
        B_[vid] = _cell(v, None, v is None or h)
    depth_v, depth_h = _read(d, 'db', 'database.depth')
    tech_v, _ = _read(d, 'ai', 'ai.techniques')
    tech_s, tech_u = calc.techniques(d)
    return {
        'L': L_,
        'O': {k: _staged_cell(d, 'deploy', k, calc.FIXED[k]) for k in ('deploy.repos', 'deploy.period')},
        'B': B_,
        'E': {k: _staged_cell(d, 'de', k, calc.FIXED[k]) for k in ('dataeng.dags', 'dataeng.period')},
        'D': dict({'database.depth': _cell(depth_v, None if depth_v is None else int(depth_v), depth_v is None or depth_h)},
                  **{k: _staged_cell(d, 'db', k, calc.FIXED[k]) for k in ('database.tables', 'database.period')}),
        'F': {k: _staged_cell(d, 'fe', k, calc.FIXED[k]) for k in ('api_calls', 'data_io', 'events')},
        'A': {'ai.integrations': _staged_cell(d, 'ai', 'ai.integrations', calc.SPEC['ai.integrations']),
              'ai.techniques': _cell(tech_v, tech_s, tech_u),
              'ai.features': _staged_cell(d, 'ai', 'ai.features', calc.SPEC['ai.features'])},
    }


def ai_tool(d):
    """-> {prStage: 0..5, trace: bool | None}(프로필 2판 aiTool)"""
    pr = calc.value(d, 'ai', 'ai.verified_prs')
    t = (_rec(d, 'ai', 'ai.tool_trace') or {}).get('value')
    return {'prStage': 0 if pr is None else calc.stage(pr, PR_STAGES), 'trace': t if isinstance(t, bool) else None}


def run(pid, req):
    """요청 → 결과(머리 설명의 모양)"""
    d = calc.load(pid)
    results = [{'id': e['id'], 'entry': recompute(e['c'], d, e['units'])} for e in req.get('entries') or []]
    virtual = {}
    for e in req.get('backend') or []:
        vp = e['vpid']
        if not PID_RE.match(vp):
            raise ValueError('가상 사람 이름이 맞지 않음: %r' % (vp,))
        if vp not in virtual:
            virtual[vp] = calc.load(vp)
        results.append({'id': e['id'], 'entry': backend_of(virtual[vp], d, e['units'])})
    return {'results': results}


def write_json(path, data):
    """임시 파일에 쓰고 바꿔 넣는다(읽는 쪽이 반쯤 쓴 파일을 보지 않게)."""
    fd, tmp = tempfile.mkstemp(prefix='.subset-', suffix='.json', dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv):
    if len(argv) != 4 or not PID_RE.match(argv[1]):
        print('usage: python3 -I -B subset.py P01 <요청.json> <결과.json>', file=sys.stderr)
        return 2
    with open(argv[2], encoding='utf-8') as f:
        req = json.load(f)
    write_json(argv[3], run(argv[1], req))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

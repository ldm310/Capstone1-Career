"""lv-stat 2판 B11(고침 4): 기술별 LV 2단계. 2026-11-29.

run(home, …)이 1단계(analyze, phase2=True)가 남긴 작업 폴더 <work>/<job id>(phase2.json, 마무리 파일·색인)를 이어 받아 프로필의
byTech·byKind·byBranch·byLanguage를 채운다(CONTRACT.md '기술별 계산 (2단계)'). 작업자(worker.py)가 부른다.
- 차례: 꼬리표(s2/techtags.py) → 값싼 계산(s2/subset.py 한 번, O·E·D·F·A 칸) → B 가상 사람(queue 묶음마다 make_virtual →
  cat_backend_a·cat_backend_b·s2_final → subset.py backend). s2 단계는 analyze.run_step(새 하위 프로세스)으로 돌린다.
  phase2.json의 step(start|cheap|backend)·next·usedS로 이어 돈다. should_yield는 B 묶음 사이(첫 묶음 앞 포함)에서만 본다.
- 전체 계정 작업은 시간·묶음 수 상한 없이 비공개 초안과 단계 상태를 갱신한다. 예전 상태 파일은 기존 시간 배분으로 이어 돈다.
- 꼬리표·값싼 계산이 시간을 넘기면 'cut', 그 밖의 실패면 'skipped'다. 'skipped'는 프로필에 phase2만 쓴다(CONTRACT: 1단계 값
  그대로, usedTechs·detectable도 []·{}). 꼬리표 전에 잘린 'cut'도 phase2만 쓴다.
- 값싼 계산을 반영할 때(apply) 그 결과와 fixed 칸, 아직 안 잰 칸(값싼 계산이 잘린 칸·queue의 B 칸)의 lv null 칸을 함께 쓴다.
  그래서 cut 뒤 남은 칸은 NULL_ENTRY(= 모름)다. 묶음 하나가 실패하면 그 묶음은 null 칸 그대로 두고 다음 묶음으로 간다.
  null 칸의 repos는 잰 범위의 크기다(B는 단위 수, 그 밖은 레포 수. subset이 내는 repos와 같은 뜻).
- apply·끝은 쓸 때마다 프로필을 다시 읽고 jobId가 phase2.json과 같을 때만 쓴다. 다르면 'stale'(같은 사람의 새 분석이 프로필을
  바꿈)이고 작업 폴더만 지운다. 끝나면(paused 말고) 작업 폴더를 지운다.
- 이 모듈은 s2lib를 부르지 않는다(작업자 프로세스에서 불러올 때 작업 폴더를 정하므로). analyze·techtags(맨 위가 순수)·lines만 쓴다.
"""
import collections
import logging
import os
import re
import shutil
import time

import analyze as A
import lines
import review_pipeline
import techtags  # analyze가 s2 폴더를 sys.path에 넣는다. Units·BRANCH_KEYS·SCHEMA만 쓴다(맨 위가 순수)

BUDGET_S = 600        # 구판 요청에 적용한 누적 시간
VPID_MAX = 98         # 구판 요청의 묶음 수 상한
ZERO_ENTRY = {'lv': 0.0, 'unknown': 0, 'repos': 0}
STEPS = ('start', 'cheap', 'backend')
CHEAP = ('O', 'E', 'D', 'F', 'A')                     # 값싼 계산(subset entries)의 카테고리
FIELDS = ('byTech', 'byKind', 'byBranch', 'byLanguage')
LINE_FILE = re.compile(r'[0-9a-f]{64}\.json')
BATCH_STEPS = ('cat_backend_a.py', 'cat_backend_b.py', 's2_final.py')
BATCH_FINALS = ('final-backend_a.json', 'final-backend_b.json')
FINAL_KEYS = ('prog', 'deploy', 'backend_a', 'backend_b', 'de', 'db', 'fe', 'ai')   # out/<pid>/final-<키>.json(calc.FILES와 같음)
# 칸이 기대는 근거(그 마무리 파일이 없거나 finalize_error면 null. 판정 Task 26 고침 1)
BRANCH_SOURCE = {'async': 'backend_a', 'batch': 'backend_a', 'realtime': 'backend_b', 'external': 'backend_b'}   # B 갈래
CATEGORY_SOURCE = {'O': 'deploy', 'E': 'de', 'D': 'db', 'F': 'fe', 'A': 'ai'}   # O·E·D·F·A의 부분집합과 빈 단위

log = logging.getLogger(__name__)


# ---------------- 도움
def _null(n):
    """안 잰 칸(lv null = 모름). n = 그 범위의 크기."""
    return dict(A.NULL_ENTRY, repos=n)


def _repos_of(units):
    """단위 → 레포 키(subset.repos_of와 같음: 레포 키에는 '/'가 없다)."""
    return sorted({u.split('/', 1)[0] for u in units})


def _is_count(v):
    return type(v) is int and v >= 0


def _is_entry(e):
    """subset이 낸 칸 {lv: 0~5 | None, unknown: 0 이상 정수, repos: 0 이상 정수}인가."""
    return (isinstance(e, dict) and set(e) == {'lv', 'unknown', 'repos'} and _is_count(e['unknown']) and _is_count(e['repos'])
            and (e['lv'] is None or (type(e['lv']) in (int, float) and 0 <= e['lv'] <= 5)))


def _is_state(st):
    """phase2.json(analyze._write_phase2 꼴)인가."""
    return (isinstance(st, dict) and st.get('schema') == A.PHASE2_SCHEMA and isinstance(st.get('jobId'), str)
            and isinstance(st.get('queuedAt'), str) and type(st.get('usedS')) in (int, float) and st.get('step') in STEPS
            and isinstance(st.get('queue'), list) and _is_count(st.get('next')) and st['next'] <= len(st['queue']))


def _state_path(home):
    return os.path.join(home, A.PHASE2_STATE)


def _finals(home, keys=FINAL_KEYS):
    """out/P01/의 마무리 파일 중 객체이고 finalize_error가 없는 것의 키(FINAL_KEYS 안)."""
    out = set()
    for key in keys:
        rec = A._load_json(os.path.join(home, 'out', A.PID, 'final-%s.json' % key))
        if isinstance(rec, dict) and not rec.get('finalize_error'):
            out.add(key)
    return out


def _tags(home):
    """저장된 꼬리표를 읽는다. 언어 단위와 언어의 측정 가능 여부는 유효한 prog 근거가 있어야 한다."""
    tags = A._load_json(os.path.join(home, 'out', A.PID, 'tags.json'))
    if not isinstance(tags, dict) or tags.get('schema') != techtags.SCHEMA:
        return None
    if not _finals(home, ('prog',)):
        # detectable.L은 이 정의 판의 모든 언어다. 이미 만든 꼬리표에서도 실패한 원천에만 의존하는 이름을 뺀다.
        detectable = tags.get('detectable') or {}
        languages = set(detectable.get('L') or []) | set(tags.get('languages') or {})
        tags['languages'] = {}
        (tags.get('kinds') or {}).get('L', {}).pop('language', None)
        tags['usedTechs'] = [n for n in tags.get('usedTechs') or [] if n not in languages]
        tags['detectable'] = {c: [n for n in names if n not in languages] for c, names in detectable.items()}
    return tags


def _profile_of(profile_path, job_id, expected=None):
    """프로필을 다시 읽는다. jobId가 같고 categories가 객체일 때만 그 프로필, 아니면 None(stale)."""
    p = A._load_json(profile_path)
    if isinstance(p, dict) and p.get('jobId') == job_id and isinstance(p.get('categories'), dict):
        if expected and 'ruleRevision' in expected and any(
                p.get(k) != expected[k] for k in ('ruleRevision', 'analyzedAt', 'namespace', 'subjectId')):
            return None
        return p
    return None


# ---------------- 줄 대상
def _rows(rec, field, *keys):
    rows = rec.get(field)
    return [r for r in rows if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in keys)] if isinstance(rows, list) else []


def line_targets(lines_dir):
    """줄 기록(lines/<lineKey>.json, schema lv-stat-line/1, status mapped. cause가 있어도 읽는다)에 나온 칸 -> Counter{(field, C, key):
    그 칸이 나온 기록 수}. 이름은 C ≠ L만: kind language면 byLanguage, 아니면 byTech이고, 관계 example이면 (byKind, C, kind)도 센다.
    kinds → byKind, branches → byBranch. 기록마다 한 번 센다. 폴더가 없으면 빈 Counter."""
    got = collections.Counter()
    try:
        names = sorted(os.listdir(lines_dir))
    except OSError:
        return got
    for name in names:
        if not LINE_FILE.fullmatch(name):
            continue
        rec = A._load_json(os.path.join(lines_dir, name))
        if not (isinstance(rec, dict) and rec.get('schema') == lines.SCHEMA_LINE and rec.get('status') == 'mapped'):
            continue
        keys = set()
        for n in _rows(rec, 'names', 'name', 'kind', 'category'):
            if n['category'] == 'L':
                continue
            keys.add(('byLanguage' if n['kind'] == 'language' else 'byTech', n['category'], n['name']))
            if n.get('relation') == 'example':
                keys.add(('byKind', n['category'], n['kind']))
        keys.update(('byKind', k['category'], k['kind']) for k in _rows(rec, 'kinds', 'kind', 'category'))
        keys.update(('byBranch', b['category'], b['branch']) for b in _rows(rec, 'branches', 'branch', 'category'))
        got.update(keys)
    return got


# ---------------- 계획
def _items(tags, c, D):
    """카테고리 c의 칸 [(field, key, 단위)]: byTech(used[c]의 이름), byKind(정의 종류 중 c ∈ categories·ai_tool 아님, kinds[c][k]),
    byBranch(BRANCH_KEYS의 c 갈래, branches[c][b]), byLanguage(languages의 언어). 이 차례가 계획의 차례다."""
    used = (tags.get('used') or {}).get(c) or {}
    kinds = (tags.get('kinds') or {}).get(c) or {}
    branches = (tags.get('branches') or {}).get(c) or {}
    out = [('byTech', n, us) for n, us in used.items()]
    out += [('byKind', k, kinds.get(k) or []) for k, row in D.kinds.items() if c in row['categories'] and k != 'ai_tool']
    out += [('byBranch', b, branches.get(b) or []) for cc, b in techtags.BRANCH_KEYS if cc == c]
    out += [('byLanguage', lg, us) for lg, us in (tags.get('languages') or {}).items()]
    return out


def _unknown_target(tags):
    """꼬리표 unknownTarget.O: 배포 대상을 모르는 배포 항목(ssh·scp·self-hosted, providers [])의 단위. 키가 없으면 빈 목록."""
    units = (tags.get('unknownTarget') or {}).get('O') or []
    return list(units) if isinstance(units, list) else []


def _cloud_unknown(tags, D):
    """unknownTarget.O가 비지 않으면, 정의 종류 cloud의 members 중 categories에 O가 있고 used.O에 없는 이름(그 이름의 O 값은 모름:
    모르는 배포 대상이 그것일 수 있다). 비면 빈 집합."""
    if not _unknown_target(tags):
        return set()
    used_o = (tags.get('used') or {}).get('O') or {}
    return {n for n in (D.kinds.get('cloud') or {}).get('members') or []
            if n not in used_o and 'O' in (D.techs.get(n) or {}).get('categories', ())}


def _l_kind_lv(L):
    """L byKind.language의 lv(1단계와 같은 규칙, 판정 B10 검토): 언어가 있으면 그 LV 중 최고, 없으면 L lv가 null일 때 null(모름),
    수일 때만 0.0."""
    langs = L.get('languages') or {}
    if langs:
        return max(langs.values())
    return None if L.get('lv') is None else 0.0


def plan(tags, profile, targets, D, finals=None):
    """-> (cheap, fixed, queue). finals = 있는 마무리 파일의 키(_finals). None이면 모두 있는 것으로 본다.
    cheap = [{id: [field, C, key], c: C, units}](subset entries, C ∈ O·E·D·F·A이고 단위가 있는 칸. 단위가 빈 종류·갈래는 fixed ZERO_ENTRY).
    fixed = {(field, C, key): 칸}. queue = [{ids: [[field, 'B', key]…], units}](B 가상 사람 묶음).
    - L: byKind.language만(_l_kind_lv, repos = 언어 단위 수 = kinds.L.language의 수).
    - B 칸마다 단위 S: S가 모든 단위면 1단계 B 값, repos_of(S) ∩ (gate.passed ∪ gate.pending)가 비면 0.0, 그 밖은 줄 대상(targets)이면
      queue, 아니면 null(repos = len(S)). queue는 같은 S끼리 한 묶음이고, 줄 수가 많은 묶음부터, 같으면 첫 id가 나온 차례다.
    - 단위가 없는 이름(byTech·byLanguage)은 쓰지 않은 이름이라 칸이 없다(subset에 빈 단위를 보내면 확인된 0이 된다). 종류·갈래는 0이다.
    - O 0 칸: detectable.O에 있고 usedTechs에 있지만 used.O에 없는 이름(언어 빼고: 언어는 byLanguage가 맡음)은 byTech.O ZERO_ENTRY.
      다만 unknownTarget.O가 비지 않으면 _cloud_unknown의 이름은 0 칸을 두지 않고, used.O에 cloud 이름이 없으면 byKind.O.cloud는
      null(repos = 그 단위 수)이다.
    - 돌지 않은 근거(판정 고침 1): 마무리 파일이 없거나 마무리 오류가 난 값싼 계산·B 갈래·O 0 칸은 null이다. 게이트 근거인
      backend_a 마무리 파일이 없거나 오류면 B 칸도 null이다. 1단계 B lv가 null이면 전체 단위와 게이트 지름길도 null이다."""
    have = set(FINAL_KEYS) if finals is None else set(finals)
    cats = profile.get('categories') or {}
    cheap, fixed = [], {}
    for c in CHEAP:
        for field, key, units in _items(tags, c, D):
            if not units and field in ('byTech', 'byLanguage'):
                continue
            if CATEGORY_SOURCE[c] not in have:
                fixed[(field, c, key)] = _null(len(_repos_of(units)))
            elif units:
                cheap.append({'id': [field, c, key], 'c': c, 'units': list(units)})
            else:
                fixed[(field, c, key)] = dict(ZERO_ENTRY)
    if 'L' in (D.kinds.get('language') or {}).get('categories', ()):
        fixed[('byKind', 'L', 'language')] = {'lv': _l_kind_lv(cats.get('L') or {}), 'unknown': 0,
                                              'repos': len(((tags.get('kinds') or {}).get('L') or {}).get('language') or [])}
    B = cats.get('B') or {}
    every = {u for us in (tags.get('units') or {}).values() for u in us}
    gate = tags.get('gate') or {}
    backend = set(gate.get('passed') or []) | set(gate.get('pending') or [])
    groups = {}
    for field, key, units in _items(tags, 'B', D):
        S, ident = sorted(set(units)), (field, 'B', key)
        if not S and field in ('byTech', 'byLanguage'):
            continue
        if 'backend_a' not in have or (field == 'byBranch' and BRANCH_SOURCE[key] not in have):
            fixed[ident] = _null(len(S))
        elif set(S) == every:
            fixed[ident] = _null(len(S)) if B.get('lv') is None else {'lv': B['lv'], 'unknown': B.get('unknown', 0), 'repos': len(S)}
        elif not set(_repos_of(S)) & backend:
            fixed[ident] = _null(len(S)) if B.get('lv') is None else {'lv': 0.0, 'unknown': 0, 'repos': len(S)}
        elif targets.get(ident):
            groups.setdefault(tuple(S), []).append(list(ident))
        else:
            fixed[ident] = _null(len(S))
    used_o, used_all = (tags.get('used') or {}).get('O') or {}, set(tags.get('usedTechs') or [])
    cloud_unknown = _cloud_unknown(tags, D)
    for name in (tags.get('detectable') or {}).get('O') or []:
        if (name in used_all and name not in used_o and name not in cloud_unknown
                and (D.techs.get(name) or {}).get('kind') != 'language'):
            fixed[('byTech', 'O', name)] = dict(ZERO_ENTRY) if 'deploy' in have else _null(0)
    cloud = D.kinds.get('cloud') or {}
    if (_unknown_target(tags) and 'O' in cloud.get('categories', ())
            and not set(cloud.get('members') or []) & set(used_o)):
        cheap = [e for e in cheap if e['id'] != ['byKind', 'O', 'cloud']]
        fixed[('byKind', 'O', 'cloud')] = _null(len(set(_unknown_target(tags))))
    queue = [{'ids': ids, 'units': list(S)} for S, ids in groups.items()]
    # 묶음의 줄 수 = id마다 그 칸이 나온 줄 기록 수의 합(한 줄에 두 id가 있으면 두 번 센다). 안정 정렬: 같으면 첫 id가 나온 차례
    queue.sort(key=lambda g: -sum(targets[tuple(i)] for i in g['ids']))
    return cheap, fixed, queue


# ---------------- 가상 사람
def make_virtual(home, vpid, units, tags):
    """index/<vpid>/에 고른 단위의 레포마다 P01 색인을 둔다(전에 있던 index/<vpid>·out/<vpid>는 지운다).
    - 그 레포의 단위를 모두 골랐으면 hard link(안 되면 복사). 일부만 골랐으면 새 파일: files는 Units.of(경로)가 고른 단위와 겹치는
      것(공유 파일 포함), commits는 그런 경로를 바꾼 커밋만(files도 그만큼). git이 따옴표로 감싼 경로("…")는 어느 단위인지 몰라
      그 항목과 커밋을 남긴다.
    - person.json은 P01의 것에서 pid·repo_keys(고른 레포, P01 차례)만 바꾼다. 레포 키는 그대로라 가상 사람의 by_repo도 레포 키다."""
    src, dst = os.path.join(home, 'index', A.PID), os.path.join(home, 'index', vpid)
    for d in (dst, os.path.join(home, 'out', vpid)):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(dst)
    person = A._load_json(os.path.join(src, 'person.json'))
    if not isinstance(person, dict):
        raise ValueError('P01 색인이 없음')
    chosen, by_repo, folders = set(units), tags.get('units') or {}, tags.get('folders') or {}
    keys = []
    for rk in person.get('repo_keys') or []:
        mine = by_repo.get(rk) or [rk]
        if not chosen & set(mine):
            continue
        keys.append(rk)
        s, d = os.path.join(src, rk + '.json'), os.path.join(dst, rk + '.json')
        if not os.path.exists(s):
            continue                         # 색인 파일이 없는 레포(s2lib.Person도 읽지 않음)
        if set(mine) <= chosen:
            try:
                os.link(s, d)
            except OSError:
                shutil.copyfile(s, d)
            continue
        rec = A._load_json(s)
        if not isinstance(rec, dict):
            raise ValueError('색인 파일을 읽지 못함')
        u = techtags.Units(rk, [folders.get(k, '') for k in mine])

        def hit(path):
            return path.startswith('"') or bool(chosen & set(u.of(path)))

        commits = []
        for c in rec.get('commits') or []:
            kept = [x for x in c.get('files') or [] if hit(x['path'])]
            if kept:
                commits.append(dict(c, files=kept))
        A._write_json(d, dict(rec, files=[f for f in rec.get('files') or [] if hit(f['path'])], commits=commits))
    virtual = dict(person, pid=vpid, repo_keys=keys)
    if os.path.isfile(os.path.join(home, review_pipeline.SNAPSHOT)):
        virtual['reviewScopeUnits'] = sorted(chosen)
    A._write_json(os.path.join(dst, 'person.json'), virtual)


# ---------------- 단계
def _subset(home, name, req, wanted, timeout):
    """subset.py 한 번(P01, 요청 <home>/<name>.json → 결과 <home>/<name>-out.json).
    -> ({id 튜플: 칸}(wanted 안이고 모양이 맞는 것만), None) | (None, 실패 글(시간을 넘기면 TIMED_OUT))"""
    rq, ro = os.path.join(home, name + '.json'), os.path.join(home, name + '-out.json')
    A._write_json(rq, req)
    if os.path.exists(ro):
        os.remove(ro)
    ok, msg = A.run_step('subset.py', home, timeout, args=(rq, ro))
    if not ok:
        return None, msg
    out = A._load_json(ro)
    rows = out.get('results') if isinstance(out, dict) else None
    if not isinstance(rows, list):
        return None, '결과 파일 모양이 다름'
    got = {}
    for r in rows:
        ident = r.get('id') if isinstance(r, dict) else None
        if isinstance(ident, list) and all(isinstance(x, str) for x in ident) and tuple(ident) in wanted and _is_entry(r.get('entry')):
            got[tuple(ident)] = r['entry']
    return got, None


def _finals_ok(home, vpid):
    """가상 사람의 백엔드 마무리 파일이 다 있고 마무리 오류가 없는가."""
    for name in BATCH_FINALS:
        rec = A._load_json(os.path.join(home, 'out', vpid, name))
        if not isinstance(rec, dict) or rec.get('finalize_error'):
            return False
    return True


def _batch(home, vpid, group, tags, left, review_state=None):
    """B 묶음 하나 -> {id 튜플: 칸}. 실패하면(가상 사람 만들기·추출기·마무리·subset) 그 묶음은 null 칸이다. 끝나면 가상 사람 폴더를 지운다."""
    ids, units = [tuple(i) for i in group['ids']], list(group['units'])
    out = {i: _null(len(units)) for i in ids}

    def incomplete(reason):
        if review_state is not None:
            review_state.setdefault('reviewIssues', []).append(['B', reason, units])
        return out

    try:
        make_virtual(home, vpid, units, tags)
        for script in BATCH_STEPS:
            t = left()
            ok, msg = A.run_step(script, home, t, pid=vpid) if t is None or t > 0 else (False, A.TIMED_OUT)
            if not ok:
                log.warning('2단계 가상 사람 %s %s %s: %s', vpid, script, '시간 상한' if msg == A.TIMED_OUT else '실패', msg)
                return incomplete('phase2_cut' if msg == A.TIMED_OUT else
                                  'finalize_failed' if script == 's2_final.py' else 'extract_failed')
        if not _finals_ok(home, vpid):
            log.warning('2단계 가상 사람 %s 마무리 파일이 없거나 마무리 오류', vpid)
            return incomplete('finalize_failed')
        t = left()
        got, msg = (_subset(home, 'phase2-' + vpid, {'entries': [], 'backend': [{'id': list(i), 'vpid': vpid, 'units': units}
                                                                                 for i in ids]}, set(ids), t)
                    if t is None or t > 0 else (None, A.TIMED_OUT))
        if got is None:
            log.warning('2단계 가상 사람 %s subset 실패: %s', vpid, msg)
            return incomplete('phase2_cut' if msg == A.TIMED_OUT else 'finalize_failed')
        if set(got) != set(ids):
            incomplete('finalize_failed')
        elif review_state is not None and 'ruleRevision' in review_state:
            review_state.setdefault('reviewScopes', []).append(review_pipeline.scope_result(home, vpid, units))
        out.update(got)
        return out
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning('2단계 가상 사람 %s 실패: %s', vpid, type(e).__name__)
        return incomplete('extract_failed')
    finally:
        for d in (os.path.join(home, 'index', vpid), os.path.join(home, 'out', vpid)):
            shutil.rmtree(d, ignore_errors=True)


def _apply(profile_path, job_id, entries, write_json, expected=None):
    """프로필을 다시 읽어 jobId가 같을 때만 칸을 쓴다. -> 썼으면 참(다르면 거짓 = stale)"""
    p = _profile_of(profile_path, job_id, expected)
    if p is None:
        return False
    for (field, c, key), entry in entries.items():
        box = p['categories'].get(c)
        if isinstance(box, dict):
            box.setdefault(field, {})[key] = entry
    write_json(profile_path, p)
    return True


def detectable(tags, profile, D, finals=None):
    """detectable[C] = 꼬리표 detectable[C] 중 그 C의 byTech·byLanguage 칸이 lv null인 이름을 뺀 것. 썼는데(used[C]·languages, C ≠ L)
    칸이 없는 이름도 뺀다(잴 수 있어도 값이 없으면 웹이 0으로 보지 않게. Review Focus 2). unknownTarget.O가 비지 않으면 O에서
    _cloud_unknown의 이름도 뺀다(D는 그때만 쓴다). O의 이름은 배포 근거로만 재므로 deploy 마무리 파일이 없으면(finals, None이면
    모두 있음) O에는 잴 수 있는 이름이 없다."""
    used, langs = tags.get('used') or {}, tags.get('languages') or {}
    cats = profile.get('categories') or {}
    drop = {'O': _cloud_unknown(tags, D)} if _unknown_target(tags) else {}
    out = {}
    for c, names in (tags.get('detectable') or {}).items():
        box = cats.get(c) if isinstance(cats.get(c), dict) else {}
        keep = []
        if c == 'O' and finals is not None and 'deploy' not in finals:
            names = []
        for n in names:
            have = [e for e in ((box.get(f) or {}).get(n) for f in ('byTech', 'byLanguage')) if isinstance(e, dict)]
            if any(e.get('lv') is None for e in have) or n in drop.get(c, ()):
                continue
            if not have and c != 'L' and (n in (used.get(c) or {}) or n in langs):
                continue
            keep.append(n)
        out[c] = keep
    return out


def _end(home, profile_path, job_id, state, tags, write_json, defs_path=None, cause=None):
    """끝: 같은 job이면 phase2 = state를 쓰고, tags가 있으면(계획을 반영한 뒤) usedTechs·detectable도 쓴다. 작업 폴더를 지운다.
    정의(defs_path)는 unknownTarget.O가 비지 않을 때만 읽는다(cloud 종류 이름). -> state(다른 job이면 'stale')"""
    st = A._load_json(_state_path(home))
    p = _profile_of(profile_path, job_id, st)
    if p is not None:
        p['phase2'] = state
        if tags is not None:
            p['usedTechs'] = list(tags.get('usedTechs') or [])
            p['detectable'] = detectable(tags, p, A._defs(defs_path) if _unknown_target(tags) else None, _finals(home))
        if os.path.isfile(os.path.join(home, review_pipeline.SNAPSHOT)):
            issues = list(st.get('reviewIssues', []))
            if state != 'done':
                reason = cause or ('phase2_cut' if state == 'cut' else 'extract_failed')
                if st['step'] == 'backend':
                    issues.extend(['B', reason, g['units']] for g in st['queue'][st['next']:])
                else:
                    issues.extend([c, reason, []] for c in A.CODES)
            review_pipeline.publish_phase2(home, None if st.get('fullAccount') else profile_path, p, state,
                                           issues, tags, st.get('reviewScopes', []))
        write_json(profile_path, p)
    if not st.get('fullAccount'):
        shutil.rmtree(home, ignore_errors=True)
    return state if p is not None else 'stale'


def _stale(home):
    shutil.rmtree(home, ignore_errors=True)
    return 'stale'


# ---------------- 실행
def run(home, profile_path, lines_dir, should_yield, write_json, defs_path=None, clock=time.monotonic, progress=None):
    """2단계 한 조각(머리 설명). -> 'done' | 'cut' | 'paused' | 'stale' | 'skipped'"""
    t0 = clock()
    st = A._load_json(_state_path(home))
    if not _is_state(st):
        return _stale(home)
    job_id, used0 = st['jobId'], st['usedS']

    def left():
        return None if st.get('fullAccount') else BUDGET_S - used0 - (clock() - t0)

    def save(**kw):
        st.update(kw, usedS=round(used0 + clock() - t0, 1))
        write_json(_state_path(home), st)

    def end(state, tags=None):
        return _end(home, profile_path, job_id, state, tags, write_json, defs_path)

    p1 = _profile_of(profile_path, job_id, st)
    if p1 is None:
        return _stale(home)
    if st.get('fullAccount') and A.phase2_source_digest(home, p1) != st.get('sourceDigest'):
        raise A.UserError('기술별 계산 원본이 달라졌습니다. 다시 요청해 주세요.')
    if st['step'] == 'start':
        if not st.get('fullAccount') and left() <= 0:
            log.warning('2단계 시간 상한: 꼬리표 전에 씀 %.1f초', used0)
            return end('cut')
        ok, msg = A.run_step('techtags.py', home, left(), args=(defs_path,) if defs_path else ())
        if not ok:
            log.warning('2단계 꼬리표 %s: %s', '시간 상한' if msg == A.TIMED_OUT else '실패', msg)
            return end('cut' if msg == A.TIMED_OUT else 'skipped')
        save(step='cheap')
    tags = _tags(home)
    if tags is None:                         # 계획을 반영한 뒤(step backend)면 칸이 일부 있으므로 cut(남은 칸 null), 전이면 skipped
        log.warning('2단계 꼬리표 파일이 없거나 모양이 다름')
        return end('cut' if st['step'] == 'backend' else 'skipped')
    if st['step'] == 'cheap':
        p = _profile_of(profile_path, job_id, st)
        if p is None:
            return _stale(home)
        cheap, fixed, queue = plan(tags, p, line_targets(lines_dir), A._defs(defs_path), _finals(home))
        holes = {tuple(e['id']): _null(len(_repos_of(e['units']))) for e in cheap}
        holes.update((tuple(i), _null(len(g['units']))) for g in queue for i in g['ids'])
        got, msg = {}, None
        if cheap:
            if not st.get('fullAccount') and left() <= 0:
                got, msg = None, A.TIMED_OUT
            else:
                got, msg = _subset(home, 'phase2-cheap', {'entries': cheap, 'backend': []}, set(holes), left())
        if got is None and msg != A.TIMED_OUT:
            log.warning('2단계 값싼 계산 실패: %s', msg)
            return end('skipped')
        if st.get('fullAccount') and (got is None or set(got) != {tuple(e['id']) for e in cheap}):
            return end('cut')
        if got is not None and 'ruleRevision' in p1:
            for entry in cheap:
                if tuple(entry['id']) not in got:
                    st.setdefault('reviewIssues', []).append([entry['c'], 'finalize_failed', entry['units']])
        if not _apply(profile_path, job_id, {**holes, **fixed, **(got or {})}, write_json, st):
            return _stale(home)
        if got is None:
            log.warning('2단계 값싼 계산 시간 상한')
            return end('cut', tags)
        save(step='backend', queue=queue, next=0)
    queue = st['queue']
    limit = len(queue) if st.get('fullAccount') else min(len(queue), VPID_MAX)
    if progress:
        progress(st['next'], limit)
    for i in range(st['next'], limit):
        if not st.get('fullAccount') and left() <= 0:
            log.warning('2단계 시간 상한: B 묶음 %d개 중 %d개를 재지 못함', len(queue), len(queue) - i)
            return end('cut', tags)
        if should_yield():
            save(next=i)
            return 'paused'
        # 가상 폴더는 각 묶음 뒤에 지운다. P02~P99 이름은 다시 쓸 수 있다.
        vpid = 'P%02d' % (i % 98 + 2)
        entries = _batch(home, vpid, queue[i], tags, left, st if st.get('fullAccount') or 'ruleRevision' in p1 else None)
        if st.get('fullAccount') and st.get('reviewIssues'):
            return end('cut', tags)
        if not _apply(profile_path, job_id, entries, write_json, st):
            return _stale(home)
        save(next=i + 1)
        if progress:
            progress(i + 1, limit)
    if len(queue) > limit:
        log.warning('2단계 묶음 수 상한: B 묶음 %d개 중 %d개만 잼', len(queue), VPID_MAX)
    return end('cut' if len(queue) > limit else 'done', tags)


def pending(work_root):
    """2단계를 기다리는 작업 폴더 -> [(폴더, phase2.json 내용)](queuedAt 이른 차례, 같으면 폴더 이름 차례). 상태 파일이 없거나 깨진 폴더는 뺀다."""
    root = os.path.abspath(work_root)
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    out = []
    for name in names:
        home = os.path.join(root, name)
        if not os.path.isdir(home) or os.path.islink(home) or os.path.islink(_state_path(home)):
            continue
        st = A._load_json(_state_path(home))
        if _is_state(st) and not st.get('fullAccount'):
            out.append((home, st))
    out.sort(key=lambda x: x[1]['queuedAt'])
    return out


def cut(home, profile_path, write_json, defs_path=None):
    """작업자가 기다리는 2단계를 잘라 낸다(기다리는 수 상한·조각의 예외). 같은 job이면 phase2 = 'cut'. 계획을 반영한 뒤(step backend)면
    usedTechs·detectable도 쓴다(남은 B 칸은 이미 null). 작업 폴더를 지운다. defs_path는 run과 같은 정의(None = defs/techs.json)다.
    -> 'cut' | 'stale'"""
    st = A._load_json(_state_path(home))
    if not _is_state(st):
        return _stale(home)
    tags = _tags(home) if st['step'] == 'backend' else None
    return _end(home, profile_path, st['jobId'], 'cut', tags, write_json, defs_path)


def recover_review(home, profile_path, write_json):
    """작업자 재시작으로 중단된 새판의 실제 관측을 같은 프로필과 함께 닫는다."""
    if not os.path.isfile(os.path.join(home, review_pipeline.SNAPSHOT)):
        return None
    st = A._load_json(_state_path(home))
    if not _is_state(st) or st['jobId'] != os.path.basename(home):
        return None
    tags = _tags(home) if st['step'] == 'backend' else None
    return _end(home, profile_path, st['jobId'], 'skipped', tags, write_json, cause='phase2_cut')

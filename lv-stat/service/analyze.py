"""lv-stat 스테이징: GitHub 계정 하나를 분석한다(레포 찾기 → 레포 받기 → 색인 → 규칙 적용 → 계산). 2026-11-27 첫 판.

analyze(job, work_root, deadline, progress)가 CONTRACT.md의 profile 2판(1단계)을 돌려준다. 작업자(worker.py)가 부른다.
- 2판 1단계(2026-11-29, B10): 카테고리 LV에 변수 값(variables)·AI 도구 값(aiTool)과 기술별 자리(byTech·byKind·byBranch·
  byLanguage)를 더한다. 기술별 값은 2단계(phase2.py)가 채운다. 1단계의 byKind·byBranch는 lv null 칸(NULL_ENTRY)이고, L의
  byKind.language만 구성 언어의 L LV 중 최고다(언어가 없으면 L lv가 null이면 null, 확인된 수면 0.0. 2단계를 기다리지 않아도
  되는 값, 판정 Task 30 F2를 Task 25 고침 1이 바꿈).
- 정의 파일(defs/techs.json, A1 defs.load)은 처음 쓸 때 경로마다 한 번 읽는다(_defs). 읽지 못하면 분석 오류(DefsError)다.
- 2단계 규칙 코드(s2/)는 고치지 않고 감싼다. s2 모듈은 불러올 때 작업 폴더(LV_S2_HOME)를 정하므로, 단계마다 새 프로세스
  (python3 -I -B, LV_S2_HOME = 요청 작업 폴더의 절대 경로)로 돌린다. 계산(calc)도 자식 프로세스에서 한다(요청끼리 섞이지 않게).
  -B: -I는 PYTHONDONTWRITEBYTECODE를 읽지 않으므로, 코드 폴더에 컴파일 파일을 쓰지 않게 따로 준다.
- 레포 찾기(GitHub API, GET만): 본인 소유 공개 레포와 작성한 공개 커밋·PR에서 발견한 레포를 정식 이름·ID로 한 번씩 본다.
  포크와 기본 브랜치 밖의 본인 기여도 색인 대상으로 넘긴다. 검색이 잘리거나 한도에 닿으면 완료로 처리하지 않는다.
- 받기: git clone --no-checkout. 1MB 넘는 파일 내용은 받지 않고, 큰 레포는 내용 없이 받은 뒤 .git/lv-partial을 만든다(s2_index가
  내 경로만 받는다). 토큰 없이 받는다(s2lib.GENV). 토큰은 GitHub API(이 프로세스의 ghapi, 색인 단계)에만 쓴다.
  받은 레포의 코드는 실행하지 않는다(git 명령만).
- 전체 계정 분석(deadline=None)은 실제 확인한 저장소·본인 커밋을 모두 색인한다. 완료한 검색, clone, 색인을 재사용한다.
  디스크 여유 2GiB, HTTP·git 동작 시간 및 멈춘 프로세스 감시를 유지한다. GitHub 한도 대기 후 같은 페이지부터 계속한다.
  수집·규칙·계산의 오류는 요청 실패로 전달한다. 유한 마감을 직접 주는 기존 analyze 호출은 단계별 시간 배분을 사용한다.
- phase2=True이면 자료를 후속 계산에 넘긴다. 기본 작업자는 기술별 계산까지 끝난 프로필과 관측을 게시한다.
"""
import ast
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

S2DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 's2')
sys.path.insert(0, S2DIR)
import ghapi as G  # noqa: E402
import techtags  # noqa: E402  BRANCH_KEYS만 쓴다(맨 위가 순수: s2lib를 부르지 않는다)
import defs  # noqa: E402  서비스 폴더의 defs.py(defs/ 폴더에는 __init__.py가 없어 이 모듈을 집는다)
import lines  # noqa: E402  write_json(같은 폴더 임시 파일 → fsync → os.replace)만 쓴다
import github_supplement  # noqa: E402
import review_pipeline  # noqa: E402
import member_evidence  # noqa: E402
import repo_discovery  # noqa: E402
from lines import now_iso  # noqa: E402  지금 시각 글은 lines의 것 하나다(worker도 이 이름을 쓴다)

METHOD = 'lv-stat-s2-20261128'     # 2판(고침 5로 F 값이 바뀜)
SCHEMA = 'lv-stat-profile/2'
NULL_ENTRY = {'lv': None, 'unknown': 0, 'repos': 0}    # 안 잰 묶음(lv null = 모름, 0이 아님)
PHASE2_STATE = 'phase2.json'                           # 작업 폴더의 2단계 상태 파일(웹은 읽지 않음)
PHASE2_SCHEMA = 'lv-stat-phase2/1'
LABELS = ['2단계 규칙', 'LLM 보충 끔', '제안 기준', '본인 확인 안 됨']
EXTRACTORS = ['cat_prog_deploy', 'cat_backend_a', 'cat_backend_b', 'cat_db', 'cat_de', 'cat_fe', 'cat_ai']
# out/<pid>/vars-<키>.json → 그 파일을 쓰는 추출기(s2_final.MODULE_OF와 같은 표. 시험이 같은지 본다)
VARS_OF = {'prog': 'cat_prog_deploy', 'deploy': 'cat_prog_deploy', 'backend_a': 'cat_backend_a', 'backend_b': 'cat_backend_b',
           'de': 'cat_de', 'db': 'cat_db', 'fe': 'cat_fe', 'ai': 'cat_ai'}
CODES = ('L', 'O', 'B', 'E', 'D', 'F', 'A')    # CONTRACT categories
PID = 'P01'                                    # people.json의 사람 번호(cat_ai는 ^P\d\d$만 받는다)

BIG_KB = 400 * 1024        # GitHub size(KB)가 이보다 크면 큰 레포(400MB 넘음): --filter=blob:none + .git/lv-partial
CLONE_MIN_S = 60           # 받기 몫이 이만큼(초) 남지 않으면 더 받지 않는다
# 시간 계획: 모든 단계가 마감(deadline) 안에 끝난다. 끝의 마무리(s2_final)·계산(calc) 몫(각 FINISH_S)을 먼저 떼고, 시작할 때
# 남은 나머지(work = deadline − 2×FINISH_S − 시작 시각)를 앞 단계에 나눈다(받기가 길어져도 받은 레포는 분석한다).
# 20분이면 받기 8분·색인 12.8분째까지·추출기 16분째까지·마무리 18분째까지·계산 20분까지.
CLONE_SHARE = 0.5          # 「Claude 임시값」 받기는 work의 절반까지
INDEX_SHARE = 0.8          # 「Claude 임시값」 색인은 work의 8할까지. 추출기는 work 끝(deadline − 2×FINISH_S)까지
FINISH_S = 120             # 「Claude 임시값」 마무리는 deadline − FINISH_S까지, 계산은 deadline까지, 단계마다 이만큼(초)까지
# 디스크 여유: 작업 폴더는 운영 웹(SQLite)·스테이징 웹·백엔드와 같은 디스크다. 받기 전마다 남은 공간 − 그 레포의 예상 크기가
# DISK_FLOOR보다 작으면 그 레포부터는 받지 않고, 받기·색인 중에 DISK_FLOOR 밑으로 내려가면 그 단계를 멈춘다(_spawn 감시).
DISK_FLOOR = 2 * 1024 ** 3         # 「Claude 임시값」 남겨 둘 공간(2GiB). 첫 배포 로그의 디스크 줄을 보고 다시 정한다
BIG_REPO_EST = 500 * 1024 ** 2     # 「Claude 임시값」 큰 레포(400MB 넘음) 하나의 예상 크기(2단계 실측 최대 309MB, 3.4GB 레포)
MIB = 1024 ** 2                    # 로그에 남기는 크기의 단위(MiB, 버림)

MSG_NO_USER = 'GitHub 계정을 찾을 수 없습니다. 주소를 확인해 주세요.'
MSG_ORG = '개인 GitHub 계정 주소를 넣어 주세요(조직 계정은 분석하지 않습니다).'
MSG_NO_REPOS = '공개 레포에서 이 계정의 커밋을 찾지 못했습니다.'
MSG_NO_CLONE = '레포를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
MSG_NO_INDEX = '레포를 색인하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
NOTE_DISK_CLONE = '디스크 여유가 모자라 레포 {n}개는 받지 못함'
NOTE_DISK_INDEX = '디스크 여유가 모자라 레포 {n}개는 색인하지 못함'

TIMED_OUT = 'timeout'                          # run_step이 시간을 넘겼을 때 돌려주는 글
DISK_LOW = 'disk-low'                          # 디스크 감시가 자식을 끝냈을 때 _spawn의 종료 코드 자리·run_step의 글
API_STEPS = ('s2_index.py',)                   # GitHub API를 부르는 단계. 이 단계만 토큰을 받는다
DISK_STEPS = ('s2_index.py',)                  # 디스크를 쓰는 단계(큰 레포의 내 경로 받기). _spawn이 남은 공간을 본다
GITHUB_ENV = ('LV_GITHUB_API', 'LV_GITHUB_OFFLINE', 'LV_GITHUB_TOKEN')   # ghapi가 읽는 환경 변수
POLL_S = 1.0                                   # 자식 프로세스를 기다리며 진행을 보는 간격(초)
OPERATION_S = 1800  # 진행 신호가 없는 자식의 대기 상한. Linux는 CPU, 공통으로 출력·GitHub 대기를 관찰한다.
DRAFT = 'draft-profile.json'
MANIFEST = 'discovery.json'
TAIL = 2000                                    # 로그에 남기는 자식 출력의 끝 글자 수
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)
# 계산 자식: 카테고리 LV(calc)와 2판의 변수 값·AI 도구 값(B9 subset). argv[1] = s2 폴더, argv[2] = pid
CALC = ('import json, sys; sys.path.insert(0, sys.argv[1]); import calc, subset; d = calc.load(sys.argv[2]); '
        'print(json.dumps({"categories": calc.calc_person(sys.argv[2]), "variables": subset.variables(d), '
        '"aiTool": subset.ai_tool(d)}))')
CALC_KEYS = ('categories', 'variables', 'aiTool')
_DEFS = {}                                     # 정의 파일 경로(None = defs/techs.json) → Defs(_defs)

log = logging.getLogger(__name__)


class UserError(RuntimeError):
    """사용자에게 그대로 보이는 실패(짧은 한국어)."""


class DiskLow(Exception):
    """받는 중에 디스크 여유가 DISK_FLOOR 밑으로 내려가 받기를 멈춤(clone이 올리고 _clone_all이 받기를 그만둔다)."""


class CloneTimedOut(Exception):
    """받는 중에 받기 몫(clone의 timeout)을 넘겨 받기를 멈춤(clone이 올리고 _clone_all이 받기를 그만둔다. 받기 실패로 세지 않는다)."""


def _s2lib():
    """s2lib(GENV·PARTIAL_MARK)를 처음 쓸 때 불러온다. s2lib는 불러올 때 작업 폴더(LV_S2_HOME, 없으면 코드 폴더)를 정하고 그 아래
    빈 HOME 폴더를 만든다. 이 프로세스는 git 환경만 쓰고 s2 단계는 모두 자식 프로세스로 돌리므로, analyze를 불러오기만 해서는
    아무것도 생기지 않게 미룬다."""
    import s2lib
    return s2lib


# ---------------- 레포 찾기
def discover(login, notes):
    """분석할 공개 레포를 최근 push 순으로 돌려준다. 소유 레포의 실제 기여는 브랜치 색인 때 확인한다."""
    user = G.get(f'users/{G.q(login)}')
    if not isinstance(user, dict) or not user.get('login'):
        raise UserError(MSG_NO_USER)
    if user.get('type') != 'User':
        raise UserError(MSG_ORG)
    login = user['login']
    try:
        repos = repo_discovery.repositories(login, user.get('public_repos'))
    except (G.GitHubError, G.NotFound):
        raise UserError(repo_discovery.INCOMPLETE) from None
    repos.sort(key=lambda r: r['pushed_at'] or '', reverse=True)
    return login, repos


# ---------------- 자식 프로세스
def _disk_free(path):
    """path(요청 작업 폴더나 그 아래)가 있는 디스크의 남은 공간(바이트). 시험이 바꿔 끼운다."""
    return shutil.disk_usage(path).free


def _activity(pid, out, err):
    # 새 세션의 git 리더는 조용한 index-pack 자식을 기다릴 수 있다. 살아 있는 자식 CPU도 함께 샘플링한다.
    try:
        stats = subprocess.run(['/bin/ps', '-g', str(pid), '-o', 'pid=,time='], capture_output=True,
                               env={'LC_ALL': 'C'}, timeout=2)
        cpu = stats.stdout if stats.returncode == 0 else b''
    except (OSError, subprocess.TimeoutExpired):
        cpu = b''
    return cpu, os.fstat(out.fileno()).st_size, os.fstat(err.fileno()).st_size


def _spawn(argv, env, timeout, poll=None, watch=None):
    """argv를 새 세션(프로세스 묶음)의 자식으로 돌린다. timeout초를 넘기면 묶음 전체를 끝낸다(os.killpg: git 같은 손주까지).
    watch(폴더)를 주면 POLL_S초마다 그 디스크의 남은 공간을 보고, DISK_FLOOR 밑이면 시간을 넘겼을 때처럼 묶음 전체를 끝낸다.
    기다리다 예외가 나도(SIGTERM의 SystemExit 등) 묶음 전체를 끝내고 거둔다.
    출력은 임시 파일로 받는다(파이프가 차서 멈추지 않게). 기다리는 동안 POLL_S초마다 poll()을 부른다.
    -> (종료 코드(시간을 넘겼으면 None, 디스크 감시가 끝냈으면 DISK_LOW), stdout 글자, stderr 글자)"""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, start_new_session=True)
        interval = OPERATION_S if timeout is None else timeout
        end = time.monotonic() + interval
        activity = None
        rc, low = None, False
        try:
            while True:
                try:
                    rc = p.wait(timeout=max(0.0, min(POLL_S, end - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    if watch and _disk_free(watch) < DISK_FLOOR:
                        low = True
                        break
                    waiting = poll() if poll else False
                    if timeout is None:
                        observed = _activity(p.pid, out, err)
                        if waiting or observed != activity:
                            end = time.monotonic() + interval
                        activity = observed
                    if time.monotonic() >= end:
                        break
        finally:
            if rc is None:                   # 시간을 넘김·디스크 감시(또는 기다리다 예외). 아직 거두지 않아 묶음 번호(= pid)가 그대로다
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
        out.seek(0)
        err.seek(max(0, os.fstat(err.fileno()).st_size - 4 * TAIL))
        return DISK_LOW if low else rc, out.read().decode('utf-8', 'replace'), err.read().decode('utf-8', 'replace')


def _child_env(home, api):
    """s2 자식 프로세스의 환경: s2lib.GENV(토큰 없음, lazy fetch 막음, 빈 HOME) + LV_S2_HOME. ghapi 값(LV_GITHUB_*)은 빼고,
    GitHub API를 부르는 단계만 지금 값(토큰 포함)을 넣는다. 추출기에는 git을 GENV 없이 부르는 곳(cat_backend_a_oc)이 있어
    이 환경이 곧 그 git의 환경이다."""
    env = {k: v for k, v in _s2lib().GENV.items() if k not in GITHUB_ENV}
    env['LV_S2_HOME'] = home
    if api:
        env.update((k, os.environ[k]) for k in GITHUB_ENV if k in os.environ)
    return env


def run_step(script, home, timeout, poll=None, pid=PID, args=()):
    """s2 단계 하나(python3 -I -B <s2>/<script> <pid> <args…>)를 새 세션의 자식 프로세스로 돌린다. LV_S2_HOME은 home의 절대 경로다.
    GitHub API를 부르는 단계(s2_index)만 토큰을 받는다. timeout초를 넘기면 프로세스 묶음 전체를 끝낸다. 디스크를 쓰는 단계
    (DISK_STEPS)는 home 디스크의 남은 공간이 DISK_FLOOR 밑으로 내려가도 끝낸다.
    -> (0으로 끝났으면 참, 시간을 넘겼으면 TIMED_OUT, 디스크 감시가 끝냈으면 DISK_LOW, 아니면 출력의 끝 부분)"""
    home = os.path.abspath(home)
    name = os.path.basename(script)
    rc, out, err = _spawn([sys.executable, '-I', '-B', os.path.join(S2DIR, script), pid, *args],
                          _child_env(home, name in API_STEPS), timeout, poll, watch=home if timeout is None or name in DISK_STEPS else None)
    if rc is None:
        return False, TIMED_OUT
    if rc == DISK_LOW:
        return False, DISK_LOW
    return rc == 0, (out + err)[-TAIL:]


# ---------------- 받기
def clone(full_name, dest, big, timeout, run=None):
    """https://github.com/<full_name>.git을 dest에 받는다(--no-checkout, 토큰 없이 s2lib.GENV). 1MB 넘는 파일 내용은 받지 않고,
    큰 레포(big)는 내용 없이 받은 뒤 .git/lv-partial을 만든다. timeout초를 넘기면 그만두고 CloneTimedOut을 올린다. 받는 중에 dest
    디스크의 남은 공간이 DISK_FLOOR 밑으로 내려가면 그만두고 DiskLow를 올린다. run은 시험용 자리(기본은 새 세션 자식 프로세스와
    디스크 감시, 시간을 넘기거나 디스크가 모자라면 묶음 전체를 끝냄). -> 받았으면 참, 받기가 실패하면 거짓(멈추거나 못 받으면
    dest를 지운다)"""
    s2 = _s2lib()
    argv = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'protocol.file.allow=never', 'clone', '--no-checkout', '--no-tags',
            '--progress' if timeout is None else '--quiet', '--filter=blob:none' if big else '--filter=blob:limit=1m', f'https://github.com/{full_name}.git', dest]
    if run is None:
        rc, _, err = _spawn(argv, s2.GENV, timeout, watch=os.path.dirname(os.path.abspath(dest)))
    else:
        rc, _, err = run(argv, s2.GENV, timeout)
    if rc == DISK_LOW:
        log.warning('레포 받기 멈춤(디스크 여유 모자람) %s', full_name)
        shutil.rmtree(dest, ignore_errors=True)
        raise DiskLow(full_name)
    if rc is None:
        log.warning('레포 받기 멈춤(시간 상한) %s', full_name)
        shutil.rmtree(dest, ignore_errors=True)
        raise CloneTimedOut(full_name)
    if rc != 0:
        log.warning('레포 받기 실패 %s: %s', full_name, err.strip()[-300:])
        shutil.rmtree(dest, ignore_errors=True)
        return False
    if big:
        with open(os.path.join(dest, '.git', s2.PARTIAL_MARK), 'w'):
            pass
    return True


def _branches(d, strict=False):
    """받은 레포에 develop·dev 브랜치가 있는지(clone이 받은 refs/remotes/origin/*로 본다. API는 부르지 않는다)."""
    want = ('main', 'develop', 'dev')
    rc, out, _ = _spawn(['git', '-C', d, 'for-each-ref', '--format=%(refname)', *('refs/remotes/origin/' + b for b in want)],
                        _s2lib().GENV, 60)
    if rc != 0 and strict:
        raise UserError('받은 레포의 브랜치를 확인하지 못했습니다. 다시 시도해 주세요.')
    refs = set(out.split()) if rc == 0 else set()
    return {'has_' + b: 'refs/remotes/origin/' + b in refs for b in want}


def _clone_all(repos, home, clone_end, progress, clone_fn, notes):
    """레포를 차례로 받는다. 받기 몫(clone_end까지)이 CLONE_MIN_S초 아래로 남거나(받는 중에 다 되면 clone_fn이 CloneTimedOut)
    디스크 여유가 모자라면(받기 전: home 디스크의 남은 공간 − 예상 크기 < DISK_FLOOR, 받는 중: clone_fn이 DiskLow) 그 레포부터는
    받지 않고 notes에 한 줄을 남긴다(받기 실패로 세지 않음). 예상 크기는 큰 레포면 BIG_REPO_EST, 아니면 GitHub size(KB) × 1024다.
    -> (people.json의 레포 칸 목록, 받기가 실패한 수). 하나도 못 받으면 UserError."""
    full = clone_end is None
    os.makedirs(os.path.join(home, 'repos'), exist_ok=full)
    markers = os.path.join(home, 'clones')
    if full:
        os.makedirs(markers, exist_ok=True)
    entries, failed, total = [], 0, len(repos)
    progress('레포 받기', 0, total)
    for i, r in enumerate(repos):
        left = None if full else clone_end - time.time()
        key = '%02d-%s' % (i + 1, re.sub(r'[^A-Za-z0-9._-]', '_', r['full_name'].replace('/', '__'))[:80])
        dest = os.path.join(home, 'repos', key)
        if full and os.path.islink(os.path.join(dest, '.git')):
            raise UserError('받은 레포의 작업 폴더를 확인하지 못했습니다. 다시 요청해 주세요.')
        marker = os.path.join(markers, key + '.json')
        saved = _load_json(marker) if full else None
        if (isinstance(saved, dict) and saved.get('key') == key and saved.get('full_name') == r['full_name']
                and saved.get('dir') == dest and saved.get('repoId') == r.get('repoId')
                and saved.get('default_branch') == r['default_branch'] and os.path.isfile(os.path.join(dest, '.git', 'HEAD'))):
            entries.append(saved)
            progress('레포 받기', i + 1, total)
            continue
        if full:
            # SIGTERM 직전에 쓰던 clone·색인을 같은 저장소의 완료 기록으로 읽지 않는다.
            shutil.rmtree(dest, ignore_errors=True)
            idx = os.path.join(home, 'index', PID, key + '.json')
            if os.path.isfile(idx):
                os.remove(idx)
        if left is not None and left < CLONE_MIN_S:
            notes.append(f'시간 상한에 닿아 레포 {total - i}개는 받지 못함')
            break
        big = r['size'] > BIG_KB
        free, est = _disk_free(home), BIG_REPO_EST if big else r['size'] * 1024
        if free - est < DISK_FLOOR:
            if full:
                raise UserError('디스크 여유가 모자라 레포를 다 받지 못했습니다. 다시 시도해 주세요.')
            notes.append(NOTE_DISK_CLONE.format(n=total - i))
            # 작업자 로그(journal)에는 수만 남긴다(경로·레포 이름 없음). DISK_FLOOR를 다시 정할 때 본다
            log.warning('디스크 여유가 모자라 레포 받기를 멈춤: 레포 %d개 중 %d개 받음, %d개는 받기 실패, %d개는 받지 않음'
                        '(남은 공간 %d MiB, 다음 레포를 받으면 %d MiB < 남길 공간 %d MiB)',
                        total, len(entries), failed, total - i, free // MIB, (free - est) // MIB, DISK_FLOOR // MIB)
            break
        try:
            cloned = clone_fn(r['full_name'], dest, big, left)
        except DiskLow:                      # 받는 중에 모자람: 이 레포와 뒤의 레포는 받지 않음(받기 실패로 세지 않음)
            if full:
                raise UserError('디스크 여유가 모자라 레포를 다 받지 못했습니다. 다시 시도해 주세요.')
            notes.append(NOTE_DISK_CLONE.format(n=total - i))
            break
        except CloneTimedOut:                # 받는 중에 받기 몫이 다 됨: 이 레포와 뒤의 레포는 받지 않음(받기 실패로 세지 않음)
            if full:
                raise UserError(MSG_NO_CLONE)
            notes.append(f'시간 상한에 닿아 레포 {total - i}개는 받지 못함')
            break
        if cloned:
            # PR 목록은 본인 소유·포크 아님·400MB 이하 레포만 받는다(2단계 범위. s2_index는 레포의 PR을 끝까지 받는다)
            entries.append(dict(key=key, full_name=r['full_name'], dir=dest, default_branch=r['default_branch'],
                                **_branches(dest, strict=full), prs=r['owned'] and not r.get('fork') and not big, evidence=False))
            if 'repoId' in r:
                entries[-1]['repoId'] = r['repoId']
            if full:
                lines.write_json(marker, entries[-1])
        elif full:
            raise UserError(MSG_NO_CLONE)
        else:
            failed += 1
        progress('레포 받기', i + 1, total)
    if failed:
        notes.append(f'레포 {failed}개는 받지 못함')
    if not entries:
        raise UserError(MSG_NO_CLONE)
    return entries, failed


# ---------------- 색인
def _write_json(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


def _load_json(path):
    """JSON 파일 → 값. 없거나 깨졌으면 None."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _rate_limit_message(err):
    """색인 레코드의 error(repr(RateLimited(메시지))[:300]) → 그 메시지('GitHub 호출 한도에 걸렸습니다(N분 뒤 다시 시도)')."""
    try:
        msg = ast.literal_eval(err[len('RateLimited('):-1])
    except (ValueError, SyntaxError):
        msg = None
    return msg if isinstance(msg, str) and msg else err


def _index(home, login, entries, index_end, progress, notes):
    """색인 단계(s2_index). 레포 파일마다 결과를 읽는다. 시간을 넘기거나 디스크 여유가 모자라 멈추거나 실패하면 색인 파일이 있는
    레포만으로 person.json을 쓴다(s2_index와 같은 칸). 시간 상한·디스크 여유로 못 한 레포는 그 이유의 메모 한 줄로만 센다.
    -> (색인한 레포 수, 색인하지 못한 레포 수(시간 상한·디스크 여유로 못 한 것은 빼고))"""
    idx = os.path.join(home, 'index', PID)
    total, shown = len(entries), [0]
    progress('색인', 0, total)

    def poll():
        try:
            n = sum(1 for f in os.listdir(idx) if f.endswith('.json') and f != 'person.json')
        except OSError:
            return
        if n != shown[0]:
            shown[0] = n
            progress('색인', n, total)

    t = time.time()
    ok, msg = run_step('s2_index.py', home, index_end - time.time(), poll=poll)
    timed_out, disk_low = msg == TIMED_OUT, msg == DISK_LOW
    if not ok:
        log.warning('색인 %s: %s', '시간 상한' if timed_out else '디스크 여유 모자람' if disk_low else '실패', msg)
    keys, missing, failed, analyzed, unfetched, unblamed = [], 0, 0, 0, 0, 0
    for e in entries:
        path = os.path.join(idx, e['key'] + '.json')
        rec = _load_json(path)
        if not isinstance(rec, dict):        # 색인하지 못함(끝낸 순간에 쓰던 파일은 반쯤 쓴 채다). repo_keys에 넣지 않으므로
            missing += 1                     # 추출기는 읽지 않는다(s2lib.Person은 repo_keys의 파일만 읽음)
            continue
        keys.append(e['key'])
        err = rec.get('error')
        if err:
            if str(err).startswith('RateLimited('):
                raise UserError(_rate_limit_message(str(err)))
            failed += 1
            continue
        analyzed += 1
        part = rec.get('partial')            # 큰 레포(.git/lv-partial)만 있다
        if isinstance(part, dict):
            unfetched += part.get('fetched') is False
            count = (part.get('blame_failed') or {}).get('count')
            unblamed += count if isinstance(count, int) else 0
    if missing and timed_out:
        notes.append(f'시간 상한에 닿아 레포 {missing}개는 색인하지 못함')
    elif missing and disk_low:
        notes.append(NOTE_DISK_INDEX.format(n=missing))
    else:
        failed += missing
    if failed:
        notes.append(f'레포 {failed}개는 색인하지 못함')
    if unfetched:
        notes.append(f'큰 레포 {unfetched}개는 파일을 받지 못함')
    if unblamed:
        notes.append(f'큰 레포에서 내 줄을 세지 못한 파일 {unblamed}개')
    progress('색인', len(keys), total)
    if not analyzed:
        raise UserError(MSG_NO_INDEX)
    if not ok or not isinstance(_load_json(os.path.join(idx, 'person.json')), dict):
        _write_json(os.path.join(idx, 'person.json'), dict(pid=PID, login=login, role=None, level=None, repo_keys=keys,
                                                           index_s=round(time.time() - t, 1)))
    return analyzed, failed


# ---------------- 규칙 적용·계산
def _rules(home, rules_end, progress, notes):
    """추출기 7개를 차례로 돌린다(각자 rules_end까지). 오류로 실패한 추출기는 notes에 이름을 남기고 다음으로 간다.
    시간 상한에 닿아 끝낸 추출기와 시작하지 못한 추출기는 notes 한 줄로 센다.
    -> notes가 이미 다룬 추출기 이름(실패·시간 상한)"""
    total = len(EXTRACTORS)
    progress('규칙 적용', 0, total)
    covered, cut = set(), 0
    for i, name in enumerate(EXTRACTORS, 1):
        left = None if rules_end is None else rules_end - time.time()
        if left is not None and left <= 0:
            cut += 1                         # 시작하지 못함
        else:
            ok, msg = run_step(name + '.py', home, left)
            if not ok:
                if rules_end is None:
                    raise UserError('규칙 적용을 마치지 못했습니다. 다시 시도해 주세요.')
                covered.add(name)
                if msg == TIMED_OUT:
                    cut += 1
                else:
                    notes.append(f'규칙 적용 실패: {name}')
                log.warning('%s %s: %s', name, '시간 상한' if msg == TIMED_OUT else '실패', msg)
        progress('규칙 적용', i, total)
    if cut:
        notes.append(f'시간 상한에 닿아 규칙 {cut}개는 적용하지 못함')
    return covered


def _drop_broken_vars(home, covered, notes):
    """반쯤 쓴 vars-*.json(추출기가 쓰다가 끝남·멈춤)을 지운다. s2_final은 vars 파일을 모두 읽은 뒤 마무리하므로, 깨진 파일이
    하나라도 있으면 모든 카테고리를 마무리하지 못한다. 그 추출기를 notes가 아직 다루지 않았으면 '규칙 적용 실패: <이름>'을 남긴다."""
    out = os.path.join(home, 'out', PID)
    for name in sorted(os.listdir(out)) if os.path.isdir(out) else []:
        m = re.fullmatch(r'vars-(\w+)\.json', name)
        if not m or isinstance(_load_json(os.path.join(out, name)), dict):
            continue
        os.remove(os.path.join(out, name))
        extractor = VARS_OF.get(m.group(1), m.group(1))
        log.warning('반쯤 쓴 규칙 결과를 지움: %s', name)
        if extractor not in covered:
            covered.add(extractor)
            notes.append(f'규칙 적용 실패: {extractor}')


def _is_level(v):
    return type(v) in (int, float) and 0 <= v <= 5


def _categories(res):
    """calc_person 결과 → CONTRACT categories(이름·lv·unknown, L은 languages·best, B는 note). 모양이 다르면 ValueError
    (웹은 모양이 다른 프로필을 읽지 않으므로 여기서 실패로 드러낸다)."""
    out = {}
    for code in CODES:
        c = res.get(code) if isinstance(res, dict) else None
        if not (isinstance(c, dict) and isinstance(c.get('name'), str) and (c.get('lv') is None or _is_level(c['lv']))
                and type(c.get('unknown')) is int and c['unknown'] >= 0):
            raise ValueError(f'계산 결과 모양이 다름: {code}')
        box = dict(name=c['name'], lv=c['lv'], unknown=c['unknown'])
        if code == 'L':
            langs, best = c.get('languages'), c.get('best')
            if not (isinstance(langs, dict) and all(isinstance(k, str) and _is_level(v) for k, v in langs.items())
                    and (best in langs if langs else best is None)):
                raise ValueError('계산 결과 모양이 다름: L')
            box.update(languages=langs, best=best)
        elif code == 'B' and isinstance(c.get('note'), str):
            box['note'] = c['note']
        out[code] = box
    return out


def _is_number(v):
    """유한한 수(참·거짓·NaN·무한은 아님). JSON으로 쓸 수 있고 웹이 읽는 값."""
    return type(v) in (int, float) and math.isfinite(v)


def _v2_check(variables, ai_tool):
    """2판 계산 결과(B9 subset.variables·ai_tool)의 모양을 본다. 다르면 ValueError(_categories와 같은 까닭).
    variables = {C: {변수 id: {value: 유한한 수|None, stage: 0~5 정수|None, unknown: 참·거짓}}}(CODES 일곱 모두),
    ai_tool = {prStage: 0~5 정수, trace: 참·거짓|None(확인하지 못함)}."""
    if not (isinstance(variables, dict) and set(variables) == set(CODES)):
        raise ValueError('계산 결과 모양이 다름: variables')
    for code in CODES:
        cells = variables[code]
        if not isinstance(cells, dict):
            raise ValueError(f'계산 결과 모양이 다름: variables {code}')
        for vid, c in cells.items():
            if not (isinstance(c, dict) and set(c) == {'value', 'stage', 'unknown'}
                    and (c['value'] is None or _is_number(c['value']))
                    and (c['stage'] is None or (type(c['stage']) is int and 0 <= c['stage'] <= 5))
                    and type(c['unknown']) is bool):
                raise ValueError(f'계산 결과 모양이 다름: variables {code} {vid}')
    if not (isinstance(ai_tool, dict) and set(ai_tool) == {'prStage', 'trace'} and type(ai_tool['prStage']) is int
            and 0 <= ai_tool['prStage'] <= 5 and (ai_tool['trace'] is None or type(ai_tool['trace']) is bool)):
        raise ValueError('계산 결과 모양이 다름: aiTool')


def _finish(home, deadline, notes):
    """LLM 없는 마무리(s2_final, deadline − FINISH_S까지)와 계산(calc·subset, 자식 프로세스, deadline까지)
    -> (categories, variables, ai_tool). 단계마다 FINISH_S초까지다. 마무리하지 못한 카테고리는 notes에 남긴다.
    계산 결과의 모양(CALC_KEYS, 카테고리·변수·AI 도구 값)이 다르면 ValueError."""
    timeout = None if deadline is None else min(FINISH_S, deadline - FINISH_S - time.time())
    ok, msg = run_step('s2_final.py', home, timeout)
    if not ok:
        notes.append('규칙 마무리 실패')
        log.warning('s2_final 실패: %s', msg)
    out = os.path.join(home, 'out', PID)
    for name in sorted(os.listdir(out)) if os.path.isdir(out) else []:
        m = re.fullmatch(r'final-(\w+)\.json', name)
        if not m:
            continue
        rec = _load_json(os.path.join(out, name))
        if not isinstance(rec, dict):        # 마무리가 쓰다 만 파일(계산이 읽다 멈추지 않게 지운다)
            os.remove(os.path.join(out, name))
            notes.append(f'규칙 마무리 실패: {m.group(1)}')
        elif rec.get('finalize_error'):
            notes.append(f'규칙 마무리 실패: {m.group(1)}')
    if deadline is None and (notes or any(not isinstance(_load_json(os.path.join(out, 'final-' + key + '.json')), dict)
                                             for key in VARS_OF)):
        raise UserError('규칙 마무리를 완료하지 못했습니다. 다시 시도해 주세요.')
    rc, stdout, err = _spawn([sys.executable, '-I', '-B', '-c', CALC, S2DIR, PID], _child_env(home, False),
                             None if deadline is None else min(FINISH_S, deadline - time.time()),
                             watch=home if deadline is None else None)
    if rc != 0:
        raise RuntimeError(f'계산 실패({"시간 초과" if rc is None else rc}): {err.strip()[-300:]}')
    res = json.loads(stdout)
    if not (isinstance(res, dict) and set(res) == set(CALC_KEYS)):
        raise ValueError('계산 결과 모양이 다름')
    categories = _categories(res['categories'])
    _v2_check(res['variables'], res['aiTool'])
    return categories, res['variables'], res['aiTool']


# ---------------- 프로필 2판
def _defs(path=None):
    """정의(A1 defs.load)를 처음 쓸 때 읽고 경로마다 한 번 둔다(path None = 부를 때의 defs/techs.json). 읽지 못하면
    defs.DefsError(분석 오류). 잘못된 정의가 배포되지 않게 작업자 자체 점검(A10)이 막는다."""
    if path not in _DEFS:
        _DEFS[path] = defs.load(path)
    return _DEFS[path]


def profile_v2(job, login, repos, categories, variables, ai_tool, D, phase2):
    """1단계 결과 → CONTRACT.md profile 2판. 1판 칸(schema만 2판)은 그대로 두고 2판 칸을 더한다.
    - dictVersion = D.dict_version, phase2 = 그 상태, aiTool = ai_tool. usedTechs·detectable은 비운다(2단계 꼬리표가 채운다).
    - 카테고리마다 variables = variables[C], byTech = {}, byKind = 정의 종류 중 categories에 C가 있고 ai_tool이 아닌 것(정의 파일
      차례)마다 NULL_ENTRY, byBranch = techtags.BRANCH_KEYS의 C 갈래마다 NULL_ENTRY, C ≠ L이면 byLanguage = {}.
    - L byKind.language만 값이다: 구성 언어(categories.L.languages)의 L LV 중 최고(2단계가 쓰는 lv와 같다). 언어가 없으면
      L lv가 null일 때(final-prog가 없거나 깨짐) null(모름), 확인된 수(0.0)일 때 0.0이다(거짓 0을 내지 않게).
      unknown·repos는 NULL_ENTRY의 0이다(1단계에는 꼬리표(tags.json)가 없어 언어 단위를 모른다)."""
    cats = {}
    for code in CODES:
        kinds = {k: dict(NULL_ENTRY) for k, row in D.kinds.items() if code in row['categories'] and k != 'ai_tool'}
        box = dict(categories[code], variables=variables[code], byTech={}, byKind=kinds,
                   byBranch={b: dict(NULL_ENTRY) for c, b in techtags.BRANCH_KEYS if c == code})
        if code == 'L':
            langs = categories['L']['languages']
            if 'language' in kinds:
                kinds['language']['lv'] = (max(langs.values()) if langs else
                                           None if categories['L']['lv'] is None else 0.0)
        else:
            box['byLanguage'] = {}
        cats[code] = box
    return dict(schema=SCHEMA, method=METHOD, labels=list(LABELS), namespace=job['namespace'], subjectId=job['subjectId'],
                login=login, jobId=str(job['id']), analyzedAt=now_iso(), repos=repos, dictVersion=D.dict_version,
                phase2=phase2, usedTechs=[], detectable={}, aiTool=dict(ai_tool), categories=cats)


def _file_digest(path):
    content = hashlib.sha256()
    with open(path, 'rb') as stream:
        while block := stream.read(256 * 1024):
            content.update(block)
    return content.digest()


def phase2_source_digest(home, profile):
    """완료한 1단계의 입력 목록과 내용을 고정한다. 파일을 작은 블록으로 읽어 큰 색인도 검증한다."""
    root = Path(home)
    idx = Path('index', PID)
    person_path = idx / 'person.json'
    person = _load_json(root / person_path)
    keys = person.get('repo_keys') if isinstance(person, dict) else None
    message = '기술별 계산에 필요한 원본을 확인하지 못했습니다. 다시 요청해 주세요.'
    if (not isinstance(keys, list) or not all(isinstance(k, str) and re.fullmatch(r'[0-9]+-[A-Za-z0-9._-]+', k) for k in keys)
            or len(set(keys)) != len(keys) or len(keys) != profile['repos']['analyzed']):
        raise UserError(message)
    paths = [Path('people.json'), person_path]
    if 'ruleRevision' in profile:
        paths.extend([Path(review_pipeline.SNAPSHOT), Path(review_pipeline.OBSERVATION)])
    if (root / github_supplement.VERDICTS).exists():
        paths.append(Path(github_supplement.VERDICTS))
    for key in keys:
        if not (root / 'repos' / key / '.git' / 'objects').is_dir():
            raise UserError(message)
        paths.extend([idx / (key + '.json'), Path('repos', key, '.git', 'HEAD')])
    paths.extend(Path('out', PID, f'final-{key}.json') for key in VARS_OF)
    digest = hashlib.sha256()
    try:
        for path in paths:
            digest.update(os.fsencode(path) + b'\0' + _file_digest(root / path))
    except OSError as e:
        raise UserError(message) from e
    return digest.hexdigest()


def _write_phase2(home, job, profile=None, *, full=False):
    """2단계 상태 파일(<home>/PHASE2_STATE)을 lines.write_json으로 쓴다: 같은 폴더의 mkstemp 임시 파일(0600)에 다 쓰고 fsync한 뒤
    os.replace로 바꾸고, 실패하면 임시 파일을 지운다(반쯤 쓴 파일을 2단계가 읽지 않게)."""
    state = dict(schema=PHASE2_SCHEMA, jobId=str(job['id']), namespace=job['namespace'], subjectId=job['subjectId'],
                 queuedAt=now_iso(), usedS=0, step='start', queue=[], next=0)
    if full:
        state.update(fullAccount=True, sourceDigest=phase2_source_digest(home, profile))
    if profile is not None and 'ruleRevision' in profile:
        state.update(ruleRevision=profile['ruleRevision'], analyzedAt=profile['analyzedAt'])
    lines.write_json(os.path.join(home, PHASE2_STATE), state)


def check_work_home(work_root, job_id):
    """재개하는 서비스 파일과 상위 폴더의 링크를 따라가지 않는다."""
    root = Path(work_root)
    home = root / job_id
    if not UUID.fullmatch(job_id) or root.is_symlink() or home.is_symlink():
        raise UserError('작업 폴더를 확인하지 못했습니다. 다시 요청해 주세요.')
    for folder in (home, home / 'repos', home / 'clones', home / 'index', home / 'out',
                   home / 'index' / PID, home / 'out' / PID):
        if folder.is_dir() and any(child.is_symlink() for child in folder.iterdir()):
            raise UserError('작업 폴더에 잘못된 링크가 있습니다. 다시 요청해 주세요.')


def _discover_full(job, home, progress):
    path = os.path.join(home, MANIFEST)
    identity = {k: job[k] for k in ('id', 'namespace', 'subjectId', 'login')}
    saved = _load_json(path)
    if os.path.exists(path):
        if not isinstance(saved, dict) or saved.get('request') != identity or not isinstance(saved.get('repos'), list):
            raise UserError('저장한 검색 결과를 확인하지 못했습니다. 다시 요청해 주세요.')
        return saved['login'], saved['repos']

    def wait(reset):
        progress('GitHub 호출 한도 대기', None, None)
        G.sleep_until_reset(reset)
        progress('레포 찾기', None, None)

    with G.wait_for_rate_limit(wait):
        login, repos = discover(job['login'], [])
    lines.write_json(path, dict(request=identity, login=login, repos=repos))
    return login, repos


def _index_full(home, login, entries, progress):
    """성공한 레포 색인만 이어 쓴다. 규칙에 넘기는 person.json에는 본인 기여가 있는 키만 넣는다."""
    idx = os.path.join(home, 'index', PID)
    os.makedirs(idx, exist_ok=True)
    keys = []
    total = len(entries)
    progress('색인', 0, total)
    def valid(rec, entry):
        return (isinstance(rec, dict) and not rec.get('error')
                and all(rec.get(k) == entry[k] for k in ('full_name', 'key', 'dir'))
                and all(isinstance(rec.get(k), list) for k in ('refs', 'commits', 'files')))

    for i, entry in enumerate(entries):
        path = os.path.join(idx, entry['key'] + '.json')
        receipt = path + '.sha256'
        saved = _load_json(receipt)
        intact = isinstance(saved, str) and os.path.isfile(path) and _file_digest(path).hex() == saved
        rec = _load_json(path) if intact else None
        if not valid(rec, entry):
            if _disk_free(home) < DISK_FLOOR:
                raise UserError('디스크 여유가 모자라 색인을 마치지 못했습니다. 다시 시도해 주세요.')
            Path(path).unlink(missing_ok=True)
            ok, msg = run_step('s2_index.py', home, None, args=('--repo', entry['key'], login),
                               poll=_rate_poll(home, progress, i, total))
            rec = _load_json(path)
            if msg == DISK_LOW:
                raise UserError('디스크 여유가 모자라 색인을 마치지 못했습니다. 다시 시도해 주세요.')
            if not ok or not valid(rec, entry):
                raise UserError(MSG_NO_INDEX)
            lines.write_json(receipt, _file_digest(path).hex())
        if any(c.get('own') for c in rec['commits']):
            keys.append(entry['key'])
        del rec
        progress('색인', i + 1, total)
    if not keys:
        raise UserError(MSG_NO_REPOS)
    lines.write_json(os.path.join(idx, 'person.json'), dict(pid=PID, login=login, role=None, level=None, repo_keys=keys))
    return len(keys), 0


def _rate_poll(home, progress, done, total):
    path = os.path.join(home, 'github-wait.json')
    if os.path.isfile(path):
        os.remove(path)
    waiting = False
    def poll():
        nonlocal waiting
        reset = _load_json(path)
        active = _is_number(reset) and reset >= time.time() - 1
        if active != waiting:
            progress('GitHub 호출 한도 대기' if active else '색인', done, total)
            waiting = active
        return active
    return poll


# ---------------- 계정 하나
def analyze(job, work_root, deadline, progress, clone_fn=clone, phase2=False, defs_path=None, *, store_root=None):
    """기본 계정 작업(deadline=None)은 중단 뒤 재개할 수 있다. 명시적 epoch 마감은 기존 단계별 분석에 쓴다."""
    job_id = str(job.get('id') or '')
    if not UUID.fullmatch(job_id):
        raise ValueError('요청 id가 uuid가 아님')      # 작업 폴더 이름으로 쓴다
    D = _defs(defs_path)
    t0 = time.time()
    if job.get('fullAccount'):
        # worker가 명시적 시간 옵션까지 감시한다. 단계에는 전체 계정의 완전성 검사를 적용한다.
        deadline = None
    full = deadline is None
    if full:
        check_work_home(work_root, job_id)
    work = None if full else deadline - 2 * FINISH_S - t0      # 규칙 적용까지 쓸 시간(마무리·계산 몫을 뗌. 머리의 시간 계획)
    home = os.path.join(os.path.abspath(work_root), job_id)
    if not full:
        shutil.rmtree(home, ignore_errors=True)
    os.makedirs(home, mode=0o700, exist_ok=full)
    keep = False
    try:
        snapshot = job.get('reviewSnapshot')
        if snapshot is not None:
            lines.write_json(os.path.join(home, review_pipeline.SNAPSHOT), snapshot)
        notes = []
        progress('레포 찾기', None, None)
        login, repos = _discover_full(job, home, progress) if full else discover(job['login'], notes)
        if not repos:
            raise UserError(MSG_NO_REPOS)
        entries, clone_failed = _clone_all(repos, home, None if full else t0 + work * CLONE_SHARE, progress, clone_fn, notes)
        _write_json(os.path.join(home, 'people.json'), [dict(pid=PID, login=login, role=None, level=None, repos=entries)])
        if full:
            analyzed, index_failed = _index_full(home, login, entries, progress)
            # 중단 시 규칙 산출물은 재계산한다. 완료한 색인은 그대로 이어 쓴다.
            shutil.rmtree(os.path.join(home, 'out', PID), ignore_errors=True)
        else:
            analyzed, index_failed = _index(home, login, entries, t0 + work * INDEX_SHARE, progress, notes)
        covered = _rules(home, None if full else deadline - 2 * FINISH_S, progress, notes)
        _drop_broken_vars(home, covered, notes)
        supplement = None
        if snapshot is not None and store_root is not None:
            supplement = github_supplement.run(home, os.environ, progress, store_root=store_root)
        progress('계산', None, None)
        categories, variables, ai_tool = _finish(home, deadline, notes)
        profile = profile_v2(job, login, dict(found=len(repos), analyzed=analyzed, failed=clone_failed + index_failed,
                                              notes=notes),
                             categories, variables, ai_tool, D, 'running' if phase2 else 'skipped')
        try:
            evidence = member_evidence.build_member_evidence(home, profile, PID)
            if evidence is not None:
                profile['memberEvidence'] = evidence
        except Exception as e:
            if full:
                raise UserError('회원 근거를 생성하지 못했습니다. 다시 시도해 주세요.') from e
            log.warning('회원 근거 생성 실패 (%s)', type(e).__name__)
        if snapshot is not None:
            profile['ruleRevision'] = snapshot['ruleRevision']
            failed = {key for key, extractor in VARS_OF.items() if extractor in covered}
            observation = review_pipeline.collect(home, profile, snapshot, failed)
            profile['_reviewObservation'] = observation
            if supplement and supplement['status'] != 'disabled':
                counts = github_supplement.application_counts(observation['items'], observation['phase1ModelApplications'])
                profile['githubSupplement'] = github_supplement.with_applications(supplement, counts)
                applied = counts['applied']
                profile['labels'][1] = f'Haiku 보충 {applied}건 반영' if applied else 'Haiku 보충 반영 없음'
        if phase2:
            _write_phase2(home, job, profile, full=full)
            keep = True                      # 2단계가 이어 쓴다(지우는 것은 2단계)
        return profile
    except (KeyboardInterrupt, SystemExit):
        keep = full
        raise
    finally:
        if not keep:
            shutil.rmtree(home, ignore_errors=True)

"""lv-stat 스테이징: 분석 작업자. 웹이 만든 요청 파일(jobs/<id>.json)을 하나씩 집어 analyze로 분석하고 결과를 쓴다. 2026-11-27 첫 판.

python3 -I -u worker.py --data-dir <CAREER_DATA_DIR>/lv-stat [--once] [--max-minutes N] [--poll 5] [--self-check]
python3 -I -u worker.py --data-dir <CAREER_DATA_DIR>/lv-stat --map-postings [--retry-failed]
- 파일 형식은 CONTRACT.md. 요청은 queued → running(stage·progress·startedAt) → done(profileKey·finishedAt) | failed(error).
  error는 실패에만 쓴다(null로 쓰지 않음). 모든 쓰기는 같은 폴더의 임시 파일에 쓴 뒤 os.replace로 바꾼다.
- 성공하면 프로필(profiles/<profileKey>.json)을 먼저 쓰고, 그다음에 요청을 done으로 바꾼다. 웹은 요청이 done이면 묻기를
  멈추고 프로필을 읽으므로, done인 요청이 옛 프로필이나 없는 파일을 가리키면 안 된다.
- 사용자에게 보이는 실패: UserError·GitHub 호출 한도(ghapi.RateLimited)는 그 메시지, 그 밖은 MSG_ERROR(자세한 것은 로그에만).
- 기본 계정 분석은 시간 상한 없이 기술별 계산까지 같은 요청으로 진행한다. 재시작하면 완료한 검색·레포·색인·기술별 묶음을 이어 쓴다.
  결과와 검토 관측은 작업 폴더에서 완성한 뒤 게시한다. 실제 수집·계산 실패는 failed로 기록한다.
- 이전 버전의 공개 프로필에 연결된 2단계가 남아 있으면 대기 요청 사이에 이어 돈다. 유효한 작업 자료가 없는 구판 요청은 실패로 닫는다.
  같은 데이터 폴더에는 .worker.lock을 얻은 작업자만 진입한다.
- --self-check(배포 스크립트가 판을 바꾸기 전에 지금 데이터 폴더로 부른다): recover하지 않고 jobs·profiles·work를 고치지 않는다.
  Python ≥3.10, git, 데이터 폴더 쓰기(임시 파일을 만들고 지움), Linguist 자료, 정의 파일(defs/techs.json이 defs.load를 지남.
  잘못된 정의가 배포되지 않게), 서비스 폴더의 모든 .py 문법(메모리에서 compile).
  문제가 없으면 stdout에 OK 한 줄을 찍고 0으로 끝난다. git은 도는지만 보고 판은 stdout에도 stderr에도 찍지 않는다(배포
  출력은 공개 CI 로그에 남는다). git 판과 2.45보다 옛 판 경고는 작업자 시작 로그(journal)에 남긴다.
- 요청 하나를 처리하다 예외가 나가면(요청 파일 쓰기 실패 등) 로그에 파일 이름과 예외 종류만 남기고, 그 요청은 이 프로세스가
  도는 동안 다시 집지 않고 --poll 뒤 계속한다(죽으면 systemd가 다시 켜고 같은 요청을 또 집어 대기열 전체가 막힘).
- SIGTERM은 현재 자식 프로세스 묶음을 끝내고 검증 가능한 작업 자료와 running 요청을 남긴다.
- 토큰(LV_GITHUB_TOKEN)은 로그에 'token yes/no'만 남긴다. 값은 analyze가 GitHub API에만 쓴다.
- 공고 줄 매핑(mapping.run, CONTRACT '작업자 실행'·'매핑 실행')은 두 가지로 돈다.
  ① 시작 매핑: 반복 모드의 작업자가 시작할 때(배포·다시 시작) recover 다음에 같은 python3로 `--map-postings` 자식 프로세스를
     하나 띄우고 기다리지 않는다(분석 대기열을 막지 않음). 고리를 돌 때마다 끝난 자식을 거두고(종료 코드를 로그에), 작업자가 끝날
     때 아직 돌면 SIGTERM을 보낸다(systemd에서는 유닛의 cgroup도 함께 끝낸다). 자식의 환경에는 GitHub 토큰(GITHUB_SECRETS)이
     없다(매핑은 GitHub를 부르지 않는다). --once·--self-check·LV_MAP_POSTINGS=off(대소문자 무시)이면 띄우지 않는다.
  ② 서버에서 손으로 `--map-postings [--retry-failed]`: 이 프로세스에서 매핑 한 번을 돌리고 끝낸다. .worker.lock은 잡지 않고
     recover도 하지 않는다(매핑 잠금은 mapping의 .mapping.lock). 0 = 매핑 실행이 끝나 보고서를 냄(다 했는지는 로그의 '끝까지
     yes|no'와 report.json의 run.complete), 1 = 다른 매핑이 돌고 있음(Busy)·오류(로그에는 예외 종류 이름만. 예외 글에 경로·
     줄 글이 들 수 있다). --retry-failed는 시도 3번을 다 쓴 failed 줄도 다시 보낸다. 이 모드의 SIGTERM은 첫 번째만 받는다
     (_stop_once: systemctl stop의 cgroup SIGTERM과 작업자의 terminate()가 겹쳐도 정리가 끊기지 않게).
"""
import argparse
import datetime
from contextlib import contextmanager
import fcntl
import logging
import math
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# 배포·systemd는 python3 -I로 부른다. -I는 PYTHONDONTWRITEBYTECODE를 읽지 않으므로, 불러오는 모듈(analyze·ghapi·s2lib)의 컴파일
# 파일(__pycache__)이 코드 폴더(배포한 판)에 생기지 않게 여기서 끈다. -I(3.11부터 -P 포함)는 스크립트 폴더를 sys.path에 넣지 않는다.
sys.dont_write_bytecode = True
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import analyze as A  # noqa: E402
import defs  # noqa: E402
import review_queue  # noqa: E402
import review_store  # noqa: E402
from review_queue import profile_key  # noqa: E402
import phase2  # noqa: E402  (analyze 다음: analyze가 s2 폴더를 sys.path에 넣는다. phase2는 s2lib를 부르지 않는다)
from analyze import UserError  # noqa: E402,F401  (UserError는 시험·호출하는 쪽도 쓴다)
# 쓰기·읽기는 lines의 것 하나를 쓴다(한 데이터 폴더에 원자 쓰기 하나). worker.write_json·worker.read_json 이름은 그대로 둔다
from lines import _read_json as read_json, now_iso, write_json  # noqa: E402

RateLimited = A.G.RateLimited

MAX_MINUTES = None    # 계정 전체 분석에는 누적 마감이 없다
POLL_S = 5            # 「Claude 임시값」 대기 중인 요청이 없을 때 jobs/를 다시 보는 간격(초)
MIN_PYTHON = (3, 10)
GIT_WANT = (2, 45)    # GIT_NO_LAZY_FETCH(s2lib.GENV)를 아는 첫 git 판. 그 전 판이면 경고만 한다
LINGUIST = ('languages.yml', 'vendor.yml', 'documentation.yml')   # s2/data/linguist 아래. 없거나 비면 자체 점검 실패
LOCK = '.worker.lock'
GITHUB_SECRETS = ('LV_GITHUB_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'GH_ENTERPRISE_TOKEN',
                  'GITHUB_ENTERPRISE_TOKEN')   # 매핑 자식에 넘기지 않는 값(매핑은 GitHub를 부르지 않는다)
SECRET_ENV = GITHUB_SECRETS + ('ANTHROPIC_API_KEY',)   # 자체 점검의 git에 넘기지 않는 값(s2lib.SECRET_ENV와 같음)

MAX_STALLED_RESTARTS = 3  # 같은 진행 지점에서 연속 비정상 종료한 요청의 임시 복구 기준
PROGRESS_STAGES = ('레포 찾기', '레포 받기', '색인', '규칙 적용', '계산', '기술별 계산')
MSG_STALLED = '같은 단계에서 작업자가 반복 중단되어 분석을 마치지 못했습니다. 다시 요청해 주세요.'
MSG_RESTART = '작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.'
MSG_ERROR = '분석 중 오류가 났습니다. 잠시 뒤 다시 시도해 주세요.'
MSG_BAD_JOB = '요청 형식이 맞지 않습니다. 다시 요청해 주세요.'
MSG_BAD_LOGIN = 'GitHub 아이디 형식이 맞지 않습니다. 주소를 확인해 주세요.'

JOB_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')   # uuid v4(소문자)
JOB_FILE = re.compile(JOB_ID.pattern + r'\.json')
PROFILE_FILE = re.compile(r'[0-9a-f]{32}\.json')   # profiles/<profileKey>.json
LOGIN = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$')   # fullmatch로 쓴다(끝 줄바꿈도 막음)

log = logging.getLogger('worker')


# ---------------- 파일
class Dirs:
    """데이터 폴더(<CAREER_DATA_DIR>/lv-stat)와 그 아래 jobs·profiles·work(없으면 만든다)."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.jobs = os.path.join(self.root, 'jobs')
        self.profiles = os.path.join(self.root, 'profiles')
        self.work = os.path.join(self.root, 'work')
        for d in (self.jobs, self.profiles, self.work):
            if os.path.islink(d):
                raise UserError('작업 폴더를 확인하지 못했습니다. 다시 요청해 주세요.')
            os.makedirs(d, exist_ok=True)


# ---------------- 요청 목록
def valid_job(job):
    """요청 칸 모양: id(uuid v4)·namespace·subjectId(빈 글 아님)·login(글). login 형식은 process가 따로 본다."""
    return (isinstance(job, dict) and isinstance(job.get('id'), str) and bool(JOB_ID.fullmatch(job['id']))
            and all(isinstance(job.get(k), str) and job[k] != '' for k in ('namespace', 'subjectId'))
            and isinstance(job.get('login'), str))


def list_jobs(dirs):
    """jobs/에서 파일 이름이 '<uuid v4>.json'이고 내용이 JSON 객체인 요청 -> [(파일 이름, 요청)](이름 순).
    임시 파일·반쯤 쓴 파일·폴더·링크는 뺀다."""
    out = []
    try:
        names = sorted(os.listdir(dirs.jobs))
    except FileNotFoundError:
        return out
    for name in names:
        path = os.path.join(dirs.jobs, name)
        if not JOB_FILE.fullmatch(name) or os.path.islink(path) or not os.path.isfile(path):
            continue
        job = read_json(path)
        if isinstance(job, dict):
            out.append((name, job))
    return out


def _created(job):
    """createdAt(ISO 8601) → epoch 초. 읽지 못하면 무한대(맨 뒤). 시간대가 없으면 UTC로 본다."""
    s = job.get('createdAt')
    if not isinstance(s, str):
        return float('inf')
    try:
        t = datetime.datetime.fromisoformat(s[:-1] + '+00:00' if s.endswith(('Z', 'z')) else s)   # 3.10은 'Z'를 못 읽음
    except ValueError:
        return float('inf')
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    return t.timestamp()


def next_job(dirs, skip=()):
    """queued 중 createdAt이 가장 이른 요청(같으면 파일 이름 순) -> (파일 이름, 요청). 없으면 None.
    skip의 파일 이름은 뺀다(main이 처리하다 예외가 난 요청)."""
    queued = [(name, job) for name, job in list_jobs(dirs) if job.get('status') == 'queued' and name not in skip]
    return min(queued, key=lambda item: (_created(item[1]), item[0])) if queued else None


class ClaimFailed(Exception):
    """The worker could not start one request."""


class AnalysisCanceled(BaseException):
    """Abort the current analysis, including nested subprocess waits."""


def _canceled(dirs, job):
    if review_queue.timestamp(job.get('createdAt')) is None:
        return False
    namespace, subject = job['namespace'], job['subjectId']
    return not review_queue.member_jobs(dirs, [job], review_queue.digest(namespace), profile_key(namespace, subject))


def _claim_next(dirs, skip):
    # Use the same lock as the web editor and read the request while holding it.
    with review_queue.admission(dirs.root):
        while (found := next_job(dirs, skip)) is not None:
            name, job = found
            try:
                if valid_job(job) and name == job['id'] + '.json' and LOGIN.fullmatch(job['login']):
                    if _canceled(dirs, job):
                        skip.add(name)
                        continue
                    job['fullAccount'] = True
                job.update(status='running', stage='레포 찾기', progress=None)
                job['startedAt'] = job.get('startedAt') or now_iso()
                write_json(os.path.join(dirs.jobs, name), job)
                return name, job
            except Exception as error:
                log.error('요청 %s 시작 실패: %s', name, _reason(error))
                skip.add(name)
                raise ClaimFailed() from None
    return None


def _fail(path, job, message):
    job.pop('profileKey', None)
    job.update(status='failed', stage='실패', progress=None, error=message, finishedAt=now_iso())
    write_json(path, job)


def _done(path, job):
    key = profile_key(job['namespace'], job['subjectId'])
    job.update(status='done', stage='끝', progress=None, profileKey=key, finishedAt=now_iso())
    write_json(path, job)


def _reason(e):
    """로그용 예외 요약: 종류와 OSError의 strerror만. 예외 메시지에 든 경로·값은 남기지 않는다."""
    strerror = getattr(e, 'strerror', None)
    return f'{type(e).__name__}({strerror})' if isinstance(strerror, str) and strerror else type(e).__name__


def recover(dirs):
    """중단된 전체 계정 요청과 유효한 구판 2단계를 복구하고, 완료·실패한 작업 폴더를 정리한다."""
    keep = set()
    for name, job in list_jobs(dirs):
        matches = valid_job(job) and name == job['id'] + '.json'
        path = os.path.join(dirs.jobs, name)
        resumable = matches and job.get('fullAccount') is True
        try:
            if matches and job.get('status') in review_queue.ACTIVE and _canceled(dirs, job):
                Path(path).unlink(missing_ok=True)
                continue
            if resumable and job.get('status') == 'queued':
                keep.add(job['id'])
            if job.get('status') != 'running':
                continue
            if matches and review_store.published_before_crash(dirs, job):
                _done(path, job)
            elif resumable:
                if job.pop('cleanStop', False):
                    job['stalledRestarts'] = 0
                else:
                    job['stalledRestarts'] = job.get('stalledRestarts', 0) + 1
                if job['stalledRestarts'] >= MAX_STALLED_RESTARTS:
                    _fail(path, job, MSG_STALLED)
                    continue
                keep.add(job['id'])
                job.update(status='queued', stage='분석 재개 대기')
                write_json(path, job)
            else:
                _fail(path, job, MSG_RESTART)
        except Exception as e:
            log.error('진행 중이던 요청 %s 상태 복구 실패: %s', name, _reason(e))
    for name in sorted(os.listdir(dirs.profiles)):
        path = os.path.join(dirs.profiles, name)
        if not PROFILE_FILE.fullmatch(name) or os.path.islink(path) or not os.path.isfile(path):
            continue
        profile = read_json(path)
        if isinstance(profile, dict) and profile.get('phase2') == 'running':
            try:
                job_id = profile.get('jobId')
                writer = _phase2_writer(dirs, job_id, path)
                if isinstance(job_id, str) and job_id in keep:
                    # 전체 계정의 진행 중 초안은 작업 폴더에서 재개한다. 구판 복구로 그 자료를 소비하지 않는다.
                    writer(path, dict(profile, phase2='skipped'))
                    continue
                if isinstance(job_id, str) and JOB_ID.fullmatch(job_id):
                    home = os.path.join(dirs.work, job_id)
                    try:
                        A.check_work_home(dirs.work, job_id)
                    except UserError:
                        writer(path, dict(profile, phase2='skipped'))
                        continue
                    state = A._load_json(os.path.join(home, A.PHASE2_STATE))
                    if (phase2._is_state(state) and state.get('jobId') == job_id
                            and _profile_path(dirs, state) == path and phase2._profile_of(path, job_id, state)):
                        keep.add(job_id)
                        continue
                    if phase2.recover_review(home, path, writer) == 'skipped':
                        continue
                writer(path, dict(profile, phase2='skipped'))
            except Exception as e:
                log.error('2단계 상태 %s을 닫지 못함: %s', name, _reason(e))
    for entry in os.listdir(dirs.work):
        if entry in keep:
            continue
        path = os.path.join(dirs.work, entry)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)


# ---------------- 요청 하나
@contextmanager
def _worker_deadline(deadline, check=None):
    """취소나 명시적인 마감을 확인해 호출 한도 대기와 자식 프로세스도 중단한다."""
    if deadline is None and check is None:
        yield
        return

    def expire(signum, frame):
        if check is not None:
            check()
        interval = POLL_S if check is not None else 60
        if deadline is not None:
            left = deadline - time.time()
            if left <= 0:
                raise UserError('설정한 시간 안에 계정 분석을 마치지 못했습니다. 다시 요청해 주세요.')
            interval = min(interval, left)
        signal.setitimer(signal.ITIMER_REAL, interval)

    previous = signal.signal(signal.SIGALRM, expire)
    try:
        expire(None, None)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _calculate(dirs, home, request, deadline, progress, analyze_fn):
    full = request.get('fullAccount') is True
    if full:
        A.check_work_home(dirs.work, request['id'])
    snap = read_json(os.path.join(home, A.review_pipeline.SNAPSHOT)) if full else None
    request['reviewSnapshot'] = snap if snap is not None else review_store.snapshot(dirs, request)
    draft_path = os.path.join(home, A.DRAFT)
    state_path = os.path.join(home, A.PHASE2_STATE)
    state = read_json(state_path) if full else None

    def private(st):
        return phase2._is_state(st) and st.get('fullAccount') and st['jobId'] == request['id']

    profile = phase2._profile_of(draft_path, request['id'], state) if private(state) else None
    if profile is None:
        if analyze_fn is None:
            profile = A.analyze(request, dirs.work, deadline, progress, phase2=True,
                                store_root=Path(dirs.root) / 'github-llm')
        else:
            profile = analyze_fn(request, dirs.work, deadline, progress)
        state = read_json(state_path) if full else None
        if not private(state):
            if full and os.path.isfile(os.path.join(home, A.MANIFEST)):
                raise UserError('기술별 계산 준비를 마치지 못했습니다. 다시 시도해 주세요.')
            return profile, False  # 구판 상태를 남긴 호출
        profile.pop('_reviewObservation', None)  # collect가 작업 폴더에 보관한 관측으로 기술별 계산을 한다.
        write_json(draft_path, profile)
    progress('기술별 계산', None, None)
    if profile['phase2'] == 'running':
        phase2.run(home, draft_path, os.path.join(dirs.root, 'lines'), lambda: False, write_json,
                   progress=lambda done, total: progress('기술별 계산', done, total))
    profile = phase2._profile_of(draft_path, request['id'], state)
    if profile is None or profile.get('phase2') != 'done':
        raise UserError('기술별 계산을 마치지 못했습니다. 다시 시도해 주세요.')
    profile['_reviewObservation'] = read_json(os.path.join(home, A.review_pipeline.FINAL_OBSERVATION))
    if not review_store.complete_account_publication(profile, profile['_reviewObservation']):
        raise UserError('분석 근거를 확인하지 못했습니다. 다시 시도해 주세요.')
    return profile, True


def process(dirs, name, job, max_minutes=None, analyze_fn=None):
    """요청 하나를 분석하고 관측과 프로필을 게시한 뒤 끝 상태(done | failed)를 쓴다. analyze_fn은 시험용 자리(4인자로 부름).
    없으면 analyze.analyze를 phase2=True로 불러, 성공하면 작업 폴더(work/<id>, phase2.json)가 2단계를 기다린다.
    -> 마지막으로 쓴 요청. name이 '<uuid v4>.json'이 아니면 아무것도 쓰지 않고 ValueError(jobs/ 밖에 쓰지 않게)."""
    if not (isinstance(name, str) and JOB_FILE.fullmatch(name)):
        raise ValueError('요청 파일 이름이 uuid v4 .json이 아님')
    path = os.path.join(dirs.jobs, name)
    job = dict(job)
    if not valid_job(job) or name != job['id'] + '.json':
        log.warning('요청 형식이 맞지 않음: %s', name)
        _fail(path, job, MSG_BAD_JOB)
        return job
    if not LOGIN.fullmatch(job['login']):
        log.warning('GitHub 아이디 형식이 맞지 않음: %s', name)
        _fail(path, job, MSG_BAD_LOGIN)
        return job
    for k in ('error', 'finishedAt', 'profileKey'):
        job.pop(k, None)
    full = analyze_fn is None or max_minutes is None or job.get('fullAccount') is True
    if full:
        job['fullAccount'] = True
    job.update(status='running', stage='레포 찾기', progress=None)
    job['startedAt'] = job.get('startedAt') or now_iso()

    def check():
        if _canceled(dirs, job):
            raise AnalysisCanceled()

    def save_job():
        with review_queue.admission(dirs.root, timeout=2):
            check()
            write_json(path, job)

    def progress(stage, done, total):
        if full and stage in PROGRESS_STAGES:
            # 재시작 때 이미 끝낸 clone·색인을 다시 통과해도 실제 진전으로 세지 않는다.
            point = [PROGRESS_STAGES.index(stage), done or 0]
            if point > job.get('furthestProgress', [-1, 0]):
                job.update(furthestProgress=point, stalledRestarts=0)
        job['stage'] = stage
        job['progress'] = None if done is None or total is None else {'done': done, 'total': total}
        save_job()

    request = {k: job[k] for k in ('id', 'namespace', 'subjectId', 'login', 'input', 'createdAt') if k in job}
    t0 = time.time()
    log.info('분석 시작 %s: login %s', job['id'], job['login'])
    home = os.path.join(dirs.work, job['id'])
    deadline = None if max_minutes is None else t0 + max_minutes * 60
    if full:
        request['fullAccount'] = True
    def discard():
        Path(path).unlink(missing_ok=True)
        shutil.rmtree(home, ignore_errors=True)
        return job

    def fail(message):
        with review_queue.admission(dirs.root, timeout=2):
            canceled = _canceled(dirs, job)
            if not canceled:
                _fail(path, job, message)
        if canceled:
            return discard()
        if full:
            shutil.rmtree(home, ignore_errors=True)
        return job

    try:
        save_job()
        with _worker_deadline(deadline if full else None, check if full else None):
            profile, finished_draft = _calculate(dirs, home, request, deadline, progress, analyze_fn)
        if not isinstance(profile, dict):
            raise TypeError(f'분석 결과가 dict가 아님: {type(profile).__name__}')
        with review_queue.admission(dirs.root, timeout=2):
            check()
            if review_store.newer_profile(dirs, job):
                raise UserError('더 최근 분석이 이미 게시되어 이 요청을 종료합니다.')
            observation = profile.pop('_reviewObservation', None)
            if observation is not None:
                snap = request['reviewSnapshot']
                if (profile.get('ruleRevision') != snap['ruleRevision'] or profile.get('jobId') != job['id']
                        or profile.get('namespace') != job['namespace'] or profile.get('subjectId') != job['subjectId']
                        or observation.get('analyzedAt') != profile.get('analyzedAt')):
                    raise ValueError('profile does not match review snapshot')
                review_store.publish_observation(dirs, job, observation, snap)
            key = profile_key(job['namespace'], job['subjectId'])
            write_json(os.path.join(dirs.profiles, key + '.json'), profile)
            _done(path, job)
    except AnalysisCanceled:
        return discard()
    except SystemExit as e:
        if full and e.code == 143:
            job.update(cleanStop=True, stalledRestarts=0)
            try:
                save_job()
            except AnalysisCanceled:
                discard()
        raise
    except (UserError, RateLimited) as e:
        log.warning('분석 실패 %s(%.0f초): %s', job['id'], time.time() - t0, e)
        return fail(str(e) or MSG_ERROR)
    except Exception:
        log.exception('분석 오류 %s(%.0f초)', job['id'], time.time() - t0)
        return fail(MSG_ERROR)
    if finished_draft:
        shutil.rmtree(home, ignore_errors=True)
    repos = profile.get('repos') if isinstance(profile.get('repos'), dict) else {}
    log.info('분석 끝 %s(%.0f초): 레포 찾음 %s, 분석 %s, 실패 %s', job['id'], time.time() - t0, repos.get('found'),
             repos.get('analyzed'), repos.get('failed'))
    return job


# ---------------- 2단계 차례(머리 설명)
def _profile_path(dirs, state):
    """2단계 상태(phase2.json)의 사람 → profiles/<profile_key(namespace, subjectId)>.json"""
    return os.path.join(dirs.profiles, profile_key(state.get('namespace'), state.get('subjectId')) + '.json')


def _phase2_writer(dirs, job_id, profile_path):
    def write(path, value):
        if path != profile_path:
            write_json(path, value)
            return
        with review_queue.admission(dirs.root, timeout=2):
            current = read_json(profile_path)
            if isinstance(current, dict) and current.get('jobId') == job_id:
                write_json(profile_path, value)
    return write


def _cut(dirs, home, state):
    """phase2.cut. 자르기도 실패하면 종류만 로그에 남기고 작업 폴더를 지운다(남기면 고리가 같은 2단계를 쉬지 않고 다시 집는다).
    그 job의 프로필이 아직 running이면 skipped로 닫는다(웹이 끝없이 기다리지 않게. 같은 사람의 새 분석은 jobId가 달라 두고,
    이 쓰기도 실패하면 다음 시작의 recover가 닫는다). -> cut의 값, 실패면 None"""
    path = _profile_path(dirs, state)
    writer = _phase2_writer(dirs, state['jobId'], path)
    try:
        return phase2.cut(home, path, writer)
    except Exception as e:
        log.error('2단계 %s을 자르지 못해 작업 폴더를 지움: %s', state['jobId'], type(e).__name__)
        shutil.rmtree(home, ignore_errors=True)
    profile = read_json(path)
    if isinstance(profile, dict) and profile.get('jobId') == state['jobId'] and profile.get('phase2') == 'running':
        try:
            writer(path, dict(profile, phase2='skipped'))
        except Exception as e:
            log.error('2단계 %s의 프로필을 skipped로 닫지 못함: %s', state['jobId'], type(e).__name__)
    return None


def _phase2_slice(dirs, home, state, should_yield):
    """2단계 한 조각(phase2.run). 예외는 종류만 로그에 남기고(예외 글에 경로가 들 수 있다) 자른다. -> run의 값 | _cut의 값"""
    try:
        path = _profile_path(dirs, state)
        result = phase2.run(home, path, os.path.join(dirs.root, 'lines'), should_yield, _phase2_writer(dirs, state['jobId'], path))
    except Exception as e:
        log.error('2단계 %s 조각 실패: %s', state['jobId'], type(e).__name__)
        result = _cut(dirs, home, state)
    log.info('2단계 %s: %s', state['jobId'], result)
    return result


# ---------------- 자체 점검
def _py_version():
    return tuple(sys.version_info[:3])


def _git_version():
    """`git --version` → (판 튜플 또는 None, 출력 한 줄). git이 없거나 실패하면 None."""
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    try:
        p = subprocess.run(['git', '--version'], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env,
                           timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (p.stdout or '').strip()
    if p.returncode != 0 or not text:
        return None
    m = re.search(r'(\d+)\.(\d+)', text)
    return (tuple(int(x) for x in m.groups()) if m else None), text


def self_check(root, code_dir=HERE):
    """배포 전 점검(머리 설명). root = 데이터 폴더, code_dir = 서비스 폴더(시험용 자리). 문제가 없으면 'OK'를 찍고 0, 있으면
    '자체 점검 실패: …' 줄을 찍고 1. jobs·profiles·work는 읽기만 한다."""
    problems = []
    py = _py_version()
    if py < MIN_PYTHON:
        problems.append('Python %d.%d 이상이 필요합니다(지금 %s)' % (MIN_PYTHON + ('.'.join(map(str, py)),)))
    log.info('자체 점검: Python %s', '.'.join(map(str, py)))
    # git은 도는지만 본다. 판은 찍지 않는다: 배포 스크립트가 이 출력을 공개 CI 로그에 남기고, git은 남이 고른 레포를 받으므로
    # 그 판에 맞는 약점을 고르기 쉽다. 판과 옛 판 경고는 작업자 시작 로그(_log_git, journal)가 남긴다.
    if _git_version() is None:
        problems.append('git을 실행하지 못했습니다')

    if not os.path.isdir(root):
        problems.append(f'데이터 폴더가 없습니다: {root}')
    else:
        try:
            fd, tmp = tempfile.mkstemp(dir=root, prefix='.self-check-', suffix='.tmp')
            os.close(fd)
            os.remove(tmp)
        except OSError as e:
            problems.append(f'데이터 폴더에 쓸 수 없습니다: {root} ({e.strerror})')
        for sub in ('jobs', 'profiles', 'work'):
            p = os.path.join(root, sub)
            if os.path.lexists(p) and not (os.path.isdir(p) and os.access(p, os.W_OK | os.X_OK)):
                problems.append(f'{sub} 폴더에 쓸 수 없습니다: {p}')

    ling = os.path.join(code_dir, 's2', 'data', 'linguist')
    for name in LINGUIST:
        p = os.path.join(ling, name)
        if not (os.path.isfile(p) and os.path.getsize(p) > 0):
            problems.append(f'Linguist 자료가 없거나 비어 있습니다: {os.path.relpath(p, code_dir)}')

    try:   # 잘못된 정의 파일이 배포되지 않게 한다(매핑·분석이 읽는 것과 같은 검사)
        defs.load(os.path.join(code_dir, 'defs', 'techs.json'))
    except (defs.DefsError, OSError):
        problems.append('정의 파일이 맞지 않습니다: defs/techs.json')

    for dirpath, dirnames, filenames in os.walk(code_dir):
        dirnames[:] = sorted(d for d in dirnames if d != '__pycache__' and not d.startswith('.'))
        for f in sorted(filenames):
            if not f.endswith('.py'):
                continue
            p = os.path.join(dirpath, f)
            try:
                with open(p, 'rb') as fh:
                    compile(fh.read(), p, 'exec', dont_inherit=True)   # 메모리에서만(컴파일 파일을 쓰지 않음)
            except (SyntaxError, ValueError, OSError) as e:
                where = f' {e.lineno}줄' if getattr(e, 'lineno', None) else ''
                problems.append(f'문법 오류: {os.path.relpath(p, code_dir)}{where} ({type(e).__name__})')

    if problems:
        for p in problems:
            print('자체 점검 실패: ' + p)
        return 1
    print('OK')
    return 0


# ---------------- 독립 공고 평가 작업자
def detail_environment(env):
    allowed = ('LANG', 'LC_ALL', 'LV_DETAIL_ENABLED', 'LV_DETAIL_BUDGET_USD',
               'LV_DETAIL_WEB_URL', 'ANTHROPIC_API_KEY')
    return {name: env[name] for name in allowed if name in env}


class DetailSupervisor:
    """긴 계정 분석 중에도 자식의 종료를 거두고 간격을 두어 다시 시작한다."""

    def __init__(self, root, interval=5):
        self.root = root
        self.interval = interval
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._supervise, name='detail-supervisor', daemon=True)
        self.process = None

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.thread.join()

    def _supervise(self):
        argv = [sys.executable, '-I', '-u', os.path.join(HERE, 'detail_worker.py'),
                '--supervised', '--data-dir', self.root]
        try:
            while not self.stopping.is_set():
                if self.process is None:
                    try:
                        self.process = subprocess.Popen(argv, env=detail_environment(os.environ),
                                                        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                        stderr=subprocess.DEVNULL)
                    except OSError:
                        log.warning('세부 평가 작업자를 띄우지 못함')
                elif self.process.poll() is not None:
                    self.process.stdin.close()
                    self.process = None
                self.stopping.wait(self.interval)
        finally:
            if self.process is not None:
                self.process.stdin.close()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()


# ---------------- 줄 매핑(머리 설명)
def start_mapping(root, spawn=subprocess.Popen):
    """시작 매핑: 이 작업자와 같은 python3(판의 venv)로 `worker.py --data-dir root --map-postings` 자식 프로세스를 띄우고
    기다리지 않는다. env는 지금 환경에서 GITHUB_SECRETS를 뺀 것이다(ANTHROPIC_API_KEY·LV_LLM_ENABLED·LV_BACKEND_URL은 그대로).
    stdin은 DEVNULL, stdout·stderr는 물려받아 journal로 간다. -> 자식(spawn의 값). 띄우지 못하면(OSError) 로그를 남기고 None."""
    argv = [sys.executable, '-I', '-u', os.path.join(HERE, 'worker.py'), '--data-dir', root, '--map-postings']
    env = {k: v for k, v in os.environ.items() if k not in GITHUB_SECRETS}
    try:
        proc = spawn(argv, stdin=subprocess.DEVNULL, env=env)
    except OSError as e:
        log.error('줄 매핑을 띄우지 못함: %s', _reason(e))
        return None
    llm_on = 'yes' if env.get('LV_LLM_ENABLED') == 'on' else 'no'        # llm.open_llm과 같은 판단(값은 찍지 않음)
    llm_key = 'yes' if (env.get('ANTHROPIC_API_KEY') or '').strip() else 'no'
    log.info('줄 매핑을 띄움(pid %s, LLM 켜짐 %s, LLM 키 %s)', proc.pid, llm_on, llm_key)
    return proc


def _mapper_start(root, args):
    """반복 모드의 시작 매핑. --once·--self-check이거나 LV_MAP_POSTINGS가 off(대소문자 무시)이면 None, 아니면 start_mapping(root)."""
    if args.once or args.self_check or os.environ.get('LV_MAP_POSTINGS', '').strip().lower() == 'off':
        return None
    return start_mapping(root)


def _mapper_reap(proc):
    """끝난 매핑 자식을 거둔다(종료 코드를 로그에 남김). -> 아직 돌면 proc, 끝났거나 없으면 None."""
    if proc is None:
        return None
    rc = proc.poll()
    if rc is None:
        return proc
    log.log(logging.INFO if rc == 0 else logging.WARNING, '줄 매핑 끝(종료 코드 %s)', rc)
    return None


def _mapper_stop(proc):
    """작업자가 끝날 때: 매핑 자식이 아직 돌면 terminate()(SIGTERM)한다. 기다리지 않는다. 자식은 색인·점검 숫자를 쓰고 잠금을
    푼 뒤 143으로 끝난다(mapping.run). systemd에서는 유닛의 cgroup이 남은 자식을 함께 끝낸다."""
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass


def _map(args):
    """--map-postings: 이 프로세스에서 매핑 한 번(머리 설명 ②). -> 매핑 실행이 끝나 보고서를 내면 0(다 했는지는 로그의 '끝까지
    yes|no'와 report.json의 run.complete), Busy·오류면 1."""
    import mapping   # 분석만 하는 작업자와 자체 점검은 매핑 모듈(classify·llm·backend_api)을 불러오지 않는다
    try:
        rep = mapping.run(os.path.abspath(args.data_dir), retry_failed=args.retry_failed)
    except mapping.Busy:
        log.warning('다른 줄 매핑이 돌고 있어 멈춤')
        return 1
    except Exception as e:   # 예외 글·strerror에 경로·줄 글이 들 수 있어 종류 이름만 남긴다(SystemExit는 그대로 나간다)
        log.error('줄 매핑 실패: %s', type(e).__name__)
        return 1
    run = rep.get('run') if isinstance(rep.get('run'), dict) else {}
    log.info('줄 매핑 보고서: 공고 %s/목록 %s, 줄 %s, 공고 실패 %s, 남은 공고 %s, 끝까지 %s%s', rep.get('postings'),
             rep.get('listed'), rep.get('lines'), rep.get('postingsFailed'), rep.get('postingsPending'),
             'yes' if run.get('complete') else 'no', ', 시도를 다 쓴 줄도 보냄' if args.retry_failed else '')
    return 0


# ---------------- 실행
def _lock(root):
    """데이터 폴더의 .worker.lock을 잡는다(프로세스가 끝나면 풀림). -> 잡은 파일, 다른 작업자가 잡고 있으면 None."""
    f = open(os.path.join(root, LOCK), 'a')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def _setup_logging():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format='%(asctime)s %(levelname)s %(name)s: %(message)s')


def _log_git():
    """작업자 시작 로그(journal, 공개 안 됨)에 git 판을 남기고, GIT_WANT보다 옛 판이거나 판을 못 읽으면 경고만 한다."""
    git = _git_version()
    if git is None:
        log.error('git을 실행하지 못함: 레포를 받을 수 없어 분석이 실패합니다')
        return
    log.info('git: %s', git[1])
    if git[0] is None or git[0] < GIT_WANT:
        log.warning('%s: %d.%d보다 옛 판이거나 판을 읽지 못함. GIT_NO_LAZY_FETCH를 몰라 큰 레포에서 빠진 파일 내용을 받으러 갈 수'
                    ' 있습니다', git[1], *GIT_WANT)


def _positive(text):
    v = float(text)
    if not math.isfinite(v * 60) or not v > 0:
        raise argparse.ArgumentTypeError('0보다 커야 합니다')
    return v


def _stop(signum, frame):
    """SIGTERM(systemctl stop) 처리: SystemExit로 끝내 정리가 돌게 한다(머리 설명). 종료 코드 143 = 128 + SIGTERM(15)."""
    raise SystemExit(143)


def _stop_once(signum, frame):
    """--map-postings의 SIGTERM 처리: 첫 SIGTERM만 SystemExit(143)으로 끝내고, 뒤의 SIGTERM은 무시한다. systemctl stop은 cgroup의
    모든 프로세스(매핑 자식 포함)에 SIGTERM을 보내고 작업자의 _mapper_stop도 terminate()로 또 보내므로, 두 번째가 mapping.run의
    정리(색인·보고서 쓰기)를 끊지 않게 한다."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise SystemExit(143)


def main(argv=None):
    ap = argparse.ArgumentParser(description='lv-stat 스테이징 분석 작업자(CONTRACT.md)')
    ap.add_argument('--data-dir', required=True, help='<CAREER_DATA_DIR>/lv-stat')
    ap.add_argument('--once', action='store_true', help='대기 중인 요청 하나(있으면)만 처리하고 끝낸다')
    ap.add_argument('--max-minutes', type=_positive, default=MAX_MINUTES, help='요청 하나의 분석 시간 상한(분)')
    ap.add_argument('--poll', type=_positive, default=POLL_S, help='대기 중인 요청이 없을 때 다시 보는 간격(초)')
    ap.add_argument('--self-check', action='store_true', help='배포 전 점검(데이터는 고치지 않음)')
    ap.add_argument('--map-postings', action='store_true',
                    help='공고 줄 매핑 한 번만 돌리고 끝낸다(작업자 잠금을 잡지 않음. 다른 매핑이 돌고 있으면 1)')
    ap.add_argument('--retry-failed', action='store_true',
                    help='--map-postings와 같이: 시도 3번을 다 쓴 failed 줄도 다시 보낸다')
    args = ap.parse_args(argv)
    if args.retry_failed and not args.map_postings:
        ap.error('--retry-failed는 --map-postings와 같이만 씁니다')
    if args.map_postings and (args.once or args.self_check):
        ap.error('--map-postings는 --once·--self-check와 같이 쓰지 않습니다')
    _setup_logging()
    # 같은 프로세스에서 main을 부른 쪽(시험)에는 끝날 때 원래 SIGTERM 처리를 돌려준다
    previous = signal.signal(signal.SIGTERM, _stop_once if args.map_postings else _stop)
    try:
        return _run(args)
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run(args):
    root = os.path.abspath(args.data_dir)
    if args.self_check:
        return self_check(root)
    if args.map_postings:
        return _map(args)
    dirs = Dirs(root)
    lock = _lock(dirs.root)
    if lock is None:
        log.error('이 데이터 폴더에서 다른 작업자가 돌고 있어 멈춤: %s', dirs.root)
        return 1
    mapper = None
    detail = None
    try:
        # s2lib는 이 프로세스에서 처음 쓸 때 LV_S2_HOME 아래 빈 HOME(.emptyhome)을 만든다. 코드 폴더 대신 work 아래에 두고,
        # analyze는 s2 자식 프로세스마다 LV_S2_HOME을 요청 폴더로 따로 준다.
        os.environ['LV_S2_HOME'] = dirs.work
        token = 'yes' if os.environ.get('LV_GITHUB_TOKEN', '').strip() else 'no'
        log.info('작업자 시작: 데이터 %s, token %s, 상한 %s, 간격 %g초%s', dirs.root, token, '없음' if args.max_minutes is None else f'{args.max_minutes:g}분', args.poll,
                 ', 하나만' if args.once else '')
        _log_git()
        recover(dirs)
        mapper = _mapper_start(dirs.root, args)   # 기다리지 않고 바로 요청을 처리한다(매핑은 자식 프로세스에서 돈다)
        if not args.once:
            detail = DetailSupervisor(dirs.root)
            detail.start()
        skip = set()   # 처리하다 예외가 난 요청 파일 이름. 이 프로세스가 도는 동안 다시 집지 않는다(머리 설명)

        def queued():   # 2단계가 멈출 때. skip을 같이 봐야 건너뛰는 요청 때문에 2단계가 끝없이 멈추지 않는다
            return next_job(dirs, skip) is not None

        def pending():
            return [(home, st) for home, st in phase2.pending(dirs.work)
                    if JOB_ID.fullmatch(st['jobId']) and os.path.basename(home) == st['jobId']]

        while True:
            mapper = _mapper_reap(mapper)
            review_store.drain_requests(dirs)
            try:
                found = _claim_next(dirs, skip)
            except review_queue.Busy:
                time.sleep(min(args.poll, 0.1))
                continue
            except ClaimFailed:
                if args.once:
                    return 1
                time.sleep(args.poll)
                continue
            if found:
                stuck = False
                try:
                    process(dirs, found[0], found[1], args.max_minutes)
                except Exception as e:   # 경로·토큰이 든 메시지·traceback은 남기지 않는다
                    stuck = True
                    skip.add(found[0])
                    log.error('요청 %s을 처리하지 못해 이 작업자가 도는 동안 건너뜀: %s', found[0], _reason(e))
                if args.once:            # 그 요청의 2단계를 끝까지(멈추지 않음)
                    for home, state in pending():
                        if state['jobId'] + '.json' == found[0]:
                            _phase2_slice(dirs, home, state, lambda: False)
                    review_store.drain_requests(dirs)
                    return 1 if stuck else 0
                if stuck:
                    time.sleep(args.poll)
                continue
            if args.once:
                return 0
            waiting = pending()
            if waiting:
                _phase2_slice(dirs, *waiting[0], queued)
            else:
                time.sleep(args.poll)
    finally:
        if detail is not None:
            detail.stop()
        _mapper_stop(mapper)
        lock.close()


if __name__ == '__main__':
    sys.exit(main())

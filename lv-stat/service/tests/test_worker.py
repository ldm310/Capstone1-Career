"""worker.py(요청 파일을 하나씩 처리하는 작업자) 시험.

- analyze는 가짜(analyze_fn 자리, main은 worker.A.analyze를 바꿈)만 쓴다. GitHub·git clone·네트워크는 쓰지 않는다.
  자체 점검과 작업자 시작 로그만 이 컴퓨터의 `git --version`을 부른다(또는 가짜로 바꾼다).
- main을 끝없이 돌리는 시험은 가짜 sleep이 StopLoop를 던져 멈춘다.
- 데이터 폴더는 시험마다 새 임시 폴더다. 요청·프로필은 합성 값이고, 토큰은 시험용 가짜 값이다.
- 자체 점검의 문법 오류·Linguist 자료 시험은 서비스 폴더의 임시 사본을 고친다(진짜 코드 폴더는 건드리지 않는다).
- analyze의 남은 공간(_disk_free)은 시험마다 넉넉한 값으로 바꾼다(test_analyze.plenty_of_disk). 진짜 작업자 프로세스를 띄우는
  SIGTERM 시험에는 닿지 않으므로, 그 시험은 지금처럼 남은 공간이 모자라면 건너뛴다.
- 줄 매핑은 진짜 자식 프로세스를 띄우지 않는다. MainTest.main은 worker.start_mapping을 기록만 하는 가짜로 바꾸고, start_mapping
  시험은 spawn 자리에 기록기(Rec)를, --map-postings 시험은 mapping.run 자리에 합성 보고서(REPORT)를 준다. 줄 글은 쓰지 않는다.
"""
import argparse
import contextlib
import fcntl
import inspect
import io
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, ".."))
sys.path.insert(0, SERVICE)

import worker  # noqa: E402
import ghapi  # noqa: E402  worker가 불러온 analyze가 s2 폴더를 sys.path에 넣는다(같은 RateLimited 클래스)
import defs  # noqa: E402
import lines  # noqa: E402
import mapping  # noqa: E402
from test_analyze import FakeAPI, gone, kill_group, plenty_of_disk, slow_git  # noqa: E402  가짜 GitHub API·가짜 git(SIGTERM 시험)
from test_mapping import LLM_KEYS, REPORT_KEYS  # noqa: E402  A9 보고서의 칸

WORKER = os.path.join(SERVICE, "worker.py")
RESTART = "작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요."
GENERIC = "분석 중 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."
RATE_MESSAGE = r"^GitHub 호출 한도에 걸렸습니다\(\d+분 뒤 다시 시도\)$"
ISO_Z = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"
FAKE_TOKEN = "ghp_" + "Fake0Worker1Token2For3Tests4Only"   # 시험용 가짜 값
SECRET_ENV = ("LV_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "ANTHROPIC_API_KEY")
# profileKey = sha256("staging:user-1")의 16진수 앞 32자(셸 `printf 'staging:user-1' | shasum -a 256`로 따로 구한 값)
KEY_USER_1 = "25fe06252fe0c17000ef04955a49a533"
KEY_KOREAN = "8a55dd4c3b626699afcdcc41d6678601"   # sha256("staging:사용자 1"), UTF-8
OLD_GIT = "git version 2.39.5 (Apple Git-154)\n"   # GIT_WANT(2.45)보다 옛 판
NEW_GIT = "git version 2.45.0\n"


def git_says(text):
    """`git --version`이 text를 내놓는 것처럼 subprocess.run 자리에 넣는 가짜 결과."""
    return subprocess.CompletedProcess(["git", "--version"], 0, stdout=text, stderr="")


class StopLoop(Exception):
    """끝없이 도는 main을 시험에서 멈춘다(가짜 sleep이 던짐)."""


class FakeProc:
    """매핑 자식 프로세스(subprocess.Popen) 자리. poll()은 running이면 None, 아니면 rc. terminate()는 terminated를 1 늘린다."""

    def __init__(self, running=True, rc=0):
        self.pid = 4242
        self.running, self.rc, self.terminated = running, rc, 0

    def poll(self):
        return None if self.running else self.rc

    def terminate(self):
        self.terminated += 1


class Rec:
    """start_mapping의 spawn 자리 기록기. 부를 때마다 (argv, kwargs)를 calls에 붙이고 FakeProc()을 돌려준다."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        return FakeProc()


@contextlib.contextmanager
def held_lock(path):
    """path를 flock(LOCK_EX | LOCK_NB)으로 잡고 있다(다른 작업자가 도는 것처럼). 벗어나면 파일을 닫아 푼다."""
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield f


# mapping.run 대신 돌려줄 합성 보고서(A9 보고서의 칸을 모두 갖고 수는 0, 끝까지 돎, 줄 글 없음)
REPORT = {"schema": "lv-stat-report/1", "updatedAt": "2026-11-28T00:00:00Z", "mapVersion": "2026-11-28.1/test",
          "listed": 0, "listComplete": True, "postings": 0, "postingsFailed": 0, "postingsPending": 0, "lines": 0,
          "byStatus": dict.fromkeys(mapping.STATUS_KEYS, 0), "bySource": dict.fromkeys(lines.SOURCES, 0),
          "byCategory": dict.fromkeys(defs.CODES, 0), "topNames": [], "byCause": dict.fromkeys(lines.CAUSES, 0),
          "unknownTeamNames": 0,
          "llm": {"calls": 0, "timeouts": 0, "inputTokens": 0, "outputTokens": 0, "cacheWriteTokens": 0,
                  "cacheReadTokens": 0, "usd": 0.0, "capUsd": 10, "capReached": False, "byModel": {}, "pendingLines": 0,
                  "estimateUsd": 0.0},
          "run": {"startedAt": "2026-11-28T00:00:00Z", "finishedAt": "2026-11-28T00:00:00Z", "complete": True}}
LINE = "가나다 지어낸 줄 글 라마바"   # 예외 글에 든 줄 글이 로그에 남지 않는지 볼 때만 쓴다(지어낸 글)


def new_job(created="2026-11-28T00:00:00.000Z", status="queued", **extra):
    """웹이 만드는 요청(CONTRACT.md). id는 uuid v4."""
    job = {"id": str(uuid.uuid4()), "namespace": "staging", "subjectId": "user-1", "login": "tester",
           "input": "https://github.com/tester", "status": status, "createdAt": created}
    job.update(extra)
    return job


def fake_profile(request):
    """analyze가 돌려주는 profile과 같은 모양(합성 값)."""
    names = {"L": "프로그래밍 언어 활용", "O": "운영 배포", "B": "백엔드 개발", "E": "데이터 엔지니어", "D": "데이터베이스",
             "F": "프론트엔드 앱", "A": "AI 기술"}
    cats = {code: {"name": name, "lv": 0.0, "unknown": 0} for code, name in names.items()}
    cats["L"].update(lv=1.3, languages={"Python": 1.3}, best="Python")
    return {"schema": "lv-stat-profile/1", "method": "lv-stat-s2-20261127",
            "labels": ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
            "namespace": request["namespace"], "subjectId": request["subjectId"], "login": request["login"],
            "jobId": request["id"], "analyzedAt": "2026-11-28T00:05:00Z",
            "repos": {"found": 1, "analyzed": 1, "failed": 0, "notes": []}, "categories": cats}


def never_called(*args, **kwargs):
    raise AssertionError("analyze를 부르면 안 됨")


def snapshot(root):
    """폴더 아래 모든 경로 → 파일 내용(폴더는 None)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            out[os.path.relpath(os.path.join(dirpath, d), root)] = None
        for f in filenames:
            p = os.path.join(dirpath, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


def setUpModule():
    # 실패 경로의 경고·오류 로그가 시험 출력에 섞이지 않게 한다(assertLogs는 그대로 잡는다)
    logging.getLogger("worker").addHandler(logging.NullHandler())


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    env.update(extra)
    return env


class Base(unittest.TestCase):
    def setUp(self):
        plenty_of_disk(self, worker.A)   # 이 프로세스의 analyze만. SIGTERM 시험의 진짜 작업자는 자기 가드로 건너뜀
        self.tmp = tempfile.mkdtemp(prefix="lv-worker-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "lv-stat")
        self.dirs = worker.Dirs(self.root)

    def put(self, job, name=None):
        """요청 파일을 웹처럼 쓴다(worker.write_json을 쓰지 않음). -> 파일 이름"""
        name = name or job["id"] + ".json"
        with open(os.path.join(self.dirs.jobs, name), "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        return name

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return json.load(f)

    def job_file(self, name):
        return self.read(self.dirs.jobs, name)


class FilesTest(Base):
    def test_profile_key_matches_contract(self):
        self.assertEqual(worker.profile_key("staging", "user-1"), KEY_USER_1)
        self.assertEqual(worker.profile_key("staging", "사용자 1"), KEY_KOREAN)

    def test_dirs_creates_jobs_profiles_work(self):
        root = os.path.join(self.tmp, "new", "lv-stat")
        d = worker.Dirs(root)
        self.assertEqual((d.jobs, d.profiles, d.work),
                         tuple(os.path.join(root, sub) for sub in ("jobs", "profiles", "work")))
        for sub in ("jobs", "profiles", "work"):
            self.assertTrue(os.path.isdir(os.path.join(root, sub)))

    def test_write_json_replaces_whole_file_and_leaves_no_temp(self):
        path = os.path.join(self.dirs.profiles, "p.json")
        worker.write_json(path, {"a": "한글", "n": 1})
        worker.write_json(path, {"b": 2})
        self.assertEqual(self.read(path), {"b": 2})
        self.assertEqual(os.listdir(self.dirs.profiles), ["p.json"])
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("\\u", f.read())                 # 한글은 그대로(웹이 UTF-8로 읽음)
        worker.write_json(path, {"a": "한글"})
        with open(path, encoding="utf-8") as f:
            self.assertIn("한글", f.read())

    def test_write_json_failure_keeps_old_file(self):
        path = os.path.join(self.dirs.jobs, "x.json")
        worker.write_json(path, {"old": True})
        with self.assertRaises(TypeError):
            worker.write_json(path, {"bad": object()})        # JSON으로 못 바꿈(쓰다 실패)
        self.assertEqual(self.read(path), {"old": True})
        self.assertEqual(os.listdir(self.dirs.jobs), ["x.json"])   # 임시 파일이 남지 않음

    def test_read_json_missing_or_broken_is_none(self):
        broken = os.path.join(self.dirs.jobs, "broken.json")
        with open(broken, "w") as f:
            f.write('{"id": ')
        self.assertIsNone(worker.read_json(broken))
        self.assertIsNone(worker.read_json(os.path.join(self.dirs.jobs, "none.json")))


class QueueTest(Base):
    def test_claim_uses_the_same_lock_as_registration_changes(self):
        original = new_job()
        name = self.put(original)
        with worker.review_queue.admission(self.dirs.root):
            self.put(dict(original, login="corrected-user", input="https://github.com/corrected-user"))
            with self.assertRaises(worker.review_queue.Busy):
                worker._claim_next(self.dirs, set())
        claimed, updated = worker._claim_next(self.dirs, set())
        self.assertEqual(claimed, name)
        self.assertEqual(updated["login"], "corrected-user")
        self.assertEqual(self.job_file(name)["status"], "running")
        self.assertTrue(self.job_file(name)["fullAccount"])
        worker.recover(self.dirs)
        self.assertEqual(self.job_file(name)["status"], "queued")

    def test_claim_ignores_a_deleted_request_left_after_interrupted_cleanup(self):
        job = new_job(created="2026-11-28T00:00:00Z")
        self.put(job)
        deleted = os.path.join(self.dirs.root, "deleted")
        os.mkdir(deleted)
        member = worker.profile_key(job["namespace"], job["subjectId"])
        worker.write_json(os.path.join(deleted, member + ".json"), {
            "through": int(worker.review_queue.timestamp(job["createdAt"]).timestamp() * 1000),
        })
        self.assertIsNone(worker._claim_next(self.dirs, set()))
        self.assertEqual(worker.review_queue.queued_count(self.dirs, [job]), 0)

    def test_claim_skips_a_bad_deletion_record_and_advances_the_queue(self):
        first = new_job(created="2026-11-28T00:00:00Z")
        second = new_job(created="2026-11-28T01:00:00Z", subjectId="another-member")
        first_name = self.put(first)
        second_name = self.put(second)
        deleted = os.path.join(self.dirs.root, "deleted")
        os.mkdir(deleted)
        member = worker.profile_key(first["namespace"], first["subjectId"])
        worker.write_json(os.path.join(deleted, member + ".json"), {"through": "invalid"})
        skip = set()
        with self.assertLogs(worker.log, level="ERROR"):
            with self.assertRaises(worker.ClaimFailed):
                worker._claim_next(self.dirs, skip)
        claimed, _ = worker._claim_next(self.dirs, skip)
        self.assertEqual(claimed, second_name)
        self.assertEqual(skip, {first_name})

    def test_next_job_takes_oldest_queued(self):
        later = new_job(created="2026-11-28T01:00:00.000Z")
        first = new_job(created="2026-11-28T09:30:00+09:00")      # = 00:30Z. 글자 순서로는 later보다 뒤
        running = new_job(created="2026-11-27T00:00:00Z", status="running")
        done = new_job(created="2026-11-26T00:00:00Z", status="done", profileKey=KEY_USER_1)
        undated = new_job(created="언제인지 모름")
        names = {k: self.put(j) for k, j in dict(later=later, first=first, running=running, done=done,
                                                    undated=undated).items()}
        self.assertEqual(worker.next_job(self.dirs), (names["first"], first))
        self.put(dict(first, status="done"))
        self.assertEqual(worker.next_job(self.dirs), (names["later"], later))
        self.put(dict(later, status="failed", error="x"))
        self.assertEqual(worker.next_job(self.dirs), (names["undated"], undated))   # 날짜를 못 읽으면 맨 뒤
        self.put(dict(undated, status="done"))
        self.assertIsNone(worker.next_job(self.dirs))

    def test_three_abnormal_restarts_at_same_point_release_queue(self):
        first = new_job(created="2026-01-01T00:00:00Z", fullAccount=True)
        first_name = self.put(first)
        later_name = self.put(new_job(created="2026-01-02T00:00:00Z"))
        def crash(done, stop=None):
            def step(request, work, deadline, progress):
                progress("레포 찾기", None, None)
                progress("색인", done, 4)
                if stop:
                    raise SystemExit(143)
                raise KeyboardInterrupt()
            with self.assertRaises(SystemExit if stop else KeyboardInterrupt):
                worker.process(self.dirs, first_name, self.job_file(first_name), analyze_fn=step)
            worker.recover(self.dirs)
            return self.job_file(first_name)["status"]
        self.assertEqual([crash(1), crash(1), crash(2), crash(2)], ["queued"] * 4)
        self.assertEqual(crash(2, stop=True), "queued")
        self.assertEqual([crash(2), crash(2), crash(2)], ["queued", "queued", "failed"])
        self.assertEqual(worker.next_job(self.dirs)[0], later_name)

    def test_ignores_non_uuid_names(self):
        good = new_job(created="2026-11-28T05:00:00Z")
        good_name = self.put(good)
        early = "2026-11-01T00:00:00Z"
        v4 = lambda: str(uuid.uuid4())  # noqa: E731
        for name in ("not-a-uuid.json", str(uuid.uuid1()) + ".json", v4().upper() + ".json", v4() + ".json.tmp",
                     "." + v4() + ".json.abc123.tmp", v4() + ".txt", v4()):
            self.put(new_job(created=early), name=name)
        with open(os.path.join(self.dirs.jobs, v4() + ".json"), "w") as f:
            f.write('{"status": "queued", ')                     # 반쯤 쓴 파일
        self.put(["queued"], name=v4() + ".json")                # dict가 아님
        os.mkdir(os.path.join(self.dirs.jobs, v4() + ".json"))   # 폴더
        outside = os.path.join(self.tmp, "outside.json")
        with open(outside, "w") as f:
            json.dump(new_job(created=early), f)
        os.symlink(outside, os.path.join(self.dirs.jobs, v4() + ".json"))   # 링크는 읽지 않는다
        self.assertEqual(worker.list_jobs(self.dirs), [(good_name, good)])
        self.assertEqual(worker.next_job(self.dirs), (good_name, good))

    def test_resume_rejects_symlinked_workspace(self):
        job = new_job(status="queued", fullAccount=True)
        name = self.put(job)
        target = os.path.join(self.tmp, "foreign")
        os.makedirs(target)
        os.symlink(target, os.path.join(self.dirs.work, job["id"]))
        worker.recover(self.dirs)
        def forbidden(*args):
            raise AssertionError("재개 경로 밖으로 분석을 시작함")
        result = worker.process(self.dirs, name, job, analyze_fn=forbidden)
        self.assertEqual(result["status"], "failed")
        self.assertIn("작업 폴더", result["error"])
        self.assertEqual(os.listdir(target), [])

    def test_recover_closes_running(self):
        running = new_job(status="running", stage="색인", progress={"done": 1, "total": 3},
                          startedAt="2026-11-28T00:01:00Z")
        queued = new_job(created="2026-11-28T00:02:00Z")
        done = new_job(status="done", stage="끝", profileKey=KEY_USER_1, finishedAt="2026-11-28T00:03:00Z")
        names = [self.put(j) for j in (running, queued, done)]
        os.makedirs(os.path.join(self.dirs.work, running["id"], "repos", "01-x"))
        with open(os.path.join(self.dirs.work, running["id"], "repos", "01-x", "a.py"), "w") as f:
            f.write("x = 1\n")
        with open(os.path.join(self.dirs.work, "stray.txt"), "w") as f:
            f.write("x")
        worker.recover(self.dirs)
        closed = self.job_file(names[0])
        self.assertEqual(closed["status"], "failed")
        self.assertEqual(closed["stage"], "실패")
        self.assertEqual(closed["error"], RESTART)
        self.assertIsNone(closed["progress"])
        self.assertRegex(closed["finishedAt"], ISO_Z)
        self.assertEqual(closed["startedAt"], "2026-11-28T00:01:00Z")
        self.assertEqual(self.job_file(names[1]), queued)       # 대기 중인 요청은 그대로(다음에 집음)
        self.assertEqual(self.job_file(names[2]), done)
        self.assertTrue(os.path.isdir(self.dirs.work))
        self.assertEqual(os.listdir(self.dirs.work), [])
        self.assertEqual(worker.next_job(self.dirs), (names[1], queued))


class ProcessTest(Base):
    def test_canceled_running_job_cannot_publish_or_recreate_its_request(self):
        job = new_job()
        name = self.put(job)
        home = os.path.join(self.dirs.work, job['id'])
        os.mkdir(home)

        def analyze(request, *_):
            deleted = os.path.join(self.root, 'deleted')
            os.mkdir(deleted)
            worker.write_json(os.path.join(deleted, KEY_USER_1 + '.json'), {
                'through': int(worker._created(job) * 1000),
                'jobId': job['id'], 'analysisId': job['id'], 'profileId': None,
            })
            os.remove(os.path.join(self.dirs.jobs, name))
            return fake_profile(request)

        worker.process(self.dirs, name, job, 20, analyze_fn=analyze)
        self.assertFalse(os.path.exists(home))
        self.assertFalse(os.path.exists(os.path.join(self.dirs.jobs, name)))
        self.assertEqual(os.listdir(self.dirs.profiles), [])

    def test_cancel_interrupts_wait_without_publishing(self):
        job = new_job()
        name = self.put(job)
        returned = []

        def waiting(request, *_args, **_kwargs):
            deleted = os.path.join(self.root, 'deleted')
            os.mkdir(deleted)
            worker.write_json(os.path.join(deleted, KEY_USER_1 + '.json'), {
                'through': int(worker._created(job) * 1000),
                'jobId': job['id'], 'analysisId': job['id'], 'profileId': None,
            })
            time.sleep(0.25)
            returned.append(True)
            return fake_profile(request)

        with mock.patch.object(worker.A, 'analyze', waiting), mock.patch.object(worker, 'POLL_S', 0.05):
            worker.process(self.dirs, name, job)
        self.assertEqual(returned, [])
        self.assertEqual(os.listdir(self.dirs.jobs), [])
        self.assertEqual(os.listdir(self.dirs.profiles), [])

    def test_explicit_worker_deadline_refuses_partial_publication(self):
        job = new_job()
        name = self.put(job)
        old = {"jobId": "earlier"}
        path = os.path.join(self.dirs.profiles, KEY_USER_1 + ".json")
        worker.write_json(path, old)
        def slow(request, *args, **kwargs):
            time.sleep(0.2)
            return fake_profile(request)
        with mock.patch.object(worker.A, "analyze", slow):
            result = worker.process(self.dirs, name, job, 0.001)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.read(path), old)

    def run_job(self, job, analyze_fn, max_minutes=20):
        name = self.put(job)
        worker.process(self.dirs, name, job, max_minutes, analyze_fn=analyze_fn)
        return name, self.job_file(name)

    def assert_failed(self, saved, message):
        self.assertEqual(saved["status"], "failed")
        self.assertEqual(saved["stage"], "실패")
        self.assertEqual(saved["error"], message)
        self.assertRegex(saved["finishedAt"], ISO_Z)
        self.assertNotIn("profileKey", saved)
        self.assertEqual(os.listdir(self.dirs.profiles), [])

    def test_invalid_login_fails(self):
        for login in ("", "-tester", "tester-", "te--ster", "a" * 40, "te ster", "../x", "tester\n", "ｔｅｓｔ",
                      "te_ster", "tester/repo"):
            with self.subTest(login=login):
                _, saved = self.run_job(new_job(login=login), never_called)
                self.assertEqual(saved["status"], "failed")
                self.assertEqual(saved["stage"], "실패")
                self.assertIn("GitHub 아이디", saved["error"])
        for login in ("a" * 39, "te-st-er", "A1", "x"):
            with self.subTest(login=login):
                _, saved = self.run_job(new_job(login=login), lambda request, *a: fake_profile(request))
                self.assertEqual(saved["status"], "done")

    def test_malformed_request_fails_without_analyze(self):
        job = new_job()
        for bad, name in ((dict(job, namespace=""), None), (dict(job, subjectId=None), None),
                          (dict(job, login=7), None), (dict(job, id="x"), None),
                          (job, str(uuid.uuid4()) + ".json")):          # 파일 이름과 id가 다름
            with self.subTest(bad=bad, name=name):
                fname = self.put(bad, name=name or job["id"] + ".json")
                worker.process(self.dirs, fname, bad, 20, analyze_fn=never_called)
                saved = self.job_file(fname)
                self.assertEqual(saved["status"], "failed")
                self.assertIn("요청 형식", saved["error"])
        self.assertEqual(os.listdir(self.dirs.profiles), [])

    def test_process_refuses_file_name_outside_jobs(self):
        job = new_job()
        for name in ("../" + job["id"] + ".json", job["id"] + ".json/../../x.json", "x.json"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    worker.process(self.dirs, name, job, 20, analyze_fn=never_called)
        self.assertEqual(sorted(os.listdir(self.root)), ["jobs", "profiles", "work"])
        self.assertEqual(os.listdir(self.dirs.jobs), [])

    def test_process_success_writes_profile_and_key(self):
        calls = []

        def fake(request, work_root, deadline, progress):
            calls.append((request, work_root, deadline))
            return fake_profile(request)

        job = new_job()
        t = time.time()
        name, saved = self.run_job(job, fake)
        self.assertEqual(os.listdir(self.dirs.profiles), [KEY_USER_1 + ".json"])
        self.assertEqual(self.read(self.dirs.profiles, KEY_USER_1 + ".json"), fake_profile(job))
        self.assertEqual(saved["status"], "done")
        self.assertEqual(saved["stage"], "끝")
        self.assertEqual(saved["profileKey"], KEY_USER_1)
        self.assertRegex(saved["startedAt"], ISO_Z)
        self.assertRegex(saved["finishedAt"], ISO_Z)
        self.assertIsNone(saved["progress"])
        self.assertNotIn("error", saved)                       # error는 실패에만(null로도 쓰지 않음)
        for k in ("id", "namespace", "subjectId", "login", "input", "createdAt"):
            self.assertEqual(saved[k], job[k])
        (request, work_root, deadline), = calls
        self.assertEqual({k: request[k] for k in ("id", "namespace", "subjectId", "login")},
                         {k: job[k] for k in ("id", "namespace", "subjectId", "login")})
        self.assertEqual(work_root, self.dirs.work)
        self.assertAlmostEqual(deadline, t + 20 * 60, delta=5)
        self.assertEqual(sorted(os.listdir(self.dirs.jobs)), [name])   # 임시 파일이 남지 않음

    def test_profile_written_before_job_turns_done(self):
        """웹은 요청이 done이면 묻기를 멈추고 프로필을 읽는다. done이 된 순간 이 요청의 프로필이 이미 있어야 한다
        (같은 사람의 옛 프로필이나 없는 파일을 가리키면 안 됨)."""
        old = fake_profile(new_job())                                # 같은 사람의 지난 분석
        with open(os.path.join(self.dirs.profiles, KEY_USER_1 + ".json"), "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False)
        job = new_job()
        name = self.put(job)
        job_path = os.path.join(self.dirs.jobs, name)
        seen = []
        real = worker.write_json

        def spy(path, data):
            if os.path.abspath(path) == job_path and data.get("status") == "done":
                prof = worker.read_json(os.path.join(self.dirs.profiles, KEY_USER_1 + ".json"))
                seen.append(prof and prof.get("jobId"))
            return real(path, data)

        with mock.patch.object(worker, "write_json", side_effect=spy):
            worker.process(self.dirs, name, job, 20, analyze_fn=lambda request, *a: fake_profile(request))
        self.assertEqual(seen, [job["id"]])
        self.assertEqual(self.job_file(name)["status"], "done")

    def test_user_error_message_kept(self):
        msg = "공개 레포에서 이 계정의 커밋을 찾지 못했습니다."

        def fake(*a):
            raise worker.UserError(msg)

        _, saved = self.run_job(new_job(), fake)
        self.assert_failed(saved, msg)

    def test_rate_limited_job_fails_with_message(self):
        def fake(*a):
            raise ghapi.RateLimited(time.time() + 600)

        _, saved = self.run_job(new_job(), fake)
        self.assertRegex(saved["error"], RATE_MESSAGE)
        self.assert_failed(saved, saved["error"])

    def test_unexpected_error_generic_message(self):
        def fake(*a):
            raise RuntimeError("계산 실패: /secret/path detail-xyz")

        with self.assertLogs("worker", "ERROR") as logs:
            _, saved = self.run_job(new_job(), fake)
        self.assert_failed(saved, GENERIC)
        self.assertNotIn("detail-xyz", json.dumps(saved, ensure_ascii=False))
        self.assertIn("detail-xyz", "\n".join(logs.output))     # 자세한 것은 로그에만

    def test_bad_profile_or_profile_write_failure_is_generic(self):
        _, saved = self.run_job(new_job(), lambda *a: None)       # profile이 dict가 아님
        self.assert_failed(saved, GENERIC)
        os.rmdir(self.dirs.profiles)
        with open(self.dirs.profiles, "w") as f:                  # profiles가 폴더가 아니라 쓸 수 없음
            f.write("x")
        with self.assertLogs("worker", "ERROR"):
            _, saved = self.run_job(new_job(), lambda request, *a: fake_profile(request))
        self.assertEqual(saved["status"], "failed")
        self.assertEqual(saved["error"], GENERIC)

    def test_progress_updates_job_file(self):
        seen = []
        job = new_job()
        name = self.put(job)

        def fake(request, work_root, deadline, progress):
            seen.append(self.job_file(name))
            progress("색인", 1, 3)
            seen.append(self.job_file(name))
            progress("계산", None, None)
            seen.append(self.job_file(name))
            return fake_profile(request)

        worker.process(self.dirs, name, job, 20, analyze_fn=fake)
        start, index, calc = seen
        self.assertEqual(start["status"], "running")
        self.assertEqual(start["stage"], "레포 찾기")
        self.assertIsNone(start["progress"])
        self.assertRegex(start["startedAt"], ISO_Z)
        self.assertEqual(index["status"], "running")
        self.assertEqual(index["stage"], "색인")
        self.assertEqual(index["progress"], {"done": 1, "total": 3})
        self.assertEqual(calc["stage"], "계산")
        self.assertIsNone(calc["progress"])
        for saved in seen:
            self.assertNotIn("error", saved)
            self.assertNotIn("finishedAt", saved)
            self.assertNotIn("profileKey", saved)
        self.assertEqual(self.job_file(name)["status"], "done")


class MainTest(Base):
    def main(self, *args, env=None, stop_after_sleeps=None, on_sleep=None, start=None):
        """worker.main을 가짜 analyze로 돌린다. -> (종료 코드, analyze 호출 기록, 로그 줄)
        sleep은 가짜다(self.sleeps에 기록하고 on_sleep()을 부름). stop_after_sleeps번째 sleep에서 StopLoop로 멈추고,
        그때 종료 코드는 None. 시작 매핑(worker.start_mapping)도 가짜다: 데이터 폴더를 self.mapping_calls에 붙이고
        start(root)(없으면 None)를 돌려준다(진짜 자식 프로세스를 띄우지 않음)."""
        calls = []
        self.sleeps = []
        self.mapping_calls = []

        def fake(request, work_root, deadline, progress, **kw):   # process는 진짜 analyze에 phase2=True를 넘긴다
            calls.append(dict(id=request["id"], deadline=deadline, s2home=os.environ.get("LV_S2_HOME"), **kw))
            return fake_profile(request)

        def sleep(seconds):
            self.sleeps.append(seconds)
            if on_sleep:
                on_sleep()
            if stop_after_sleeps is not None and len(self.sleeps) >= stop_after_sleeps:
                raise StopLoop

        def start_mapping(root):
            self.mapping_calls.append(root)
            return start(root) if start else None

        with mock.patch.dict(os.environ, env or {}, clear=False), mock.patch.object(worker, "_setup_logging"), \
                mock.patch.object(worker.A, "analyze", fake), mock.patch.object(worker, "time", wraps=time, sleep=sleep), \
                mock.patch.object(worker, "start_mapping", start_mapping), self.assertLogs("worker", "INFO") as logs:
            if "LV_MAP_POSTINGS" not in (env or {}):
                os.environ.pop("LV_MAP_POSTINGS", None)   # 이 컴퓨터의 환경이 시작 매핑을 끄지 않게
            if env is None:
                for k in SECRET_ENV:
                    os.environ.pop(k, None)
            try:
                rc = worker.main(["--data-dir", self.root, *args])
            except StopLoop:
                rc = None
            logs_out = list(logs.output)
        return rc, calls, logs_out

    def test_once_recovers_then_processes_oldest_queued(self):
        crashed = self.put(new_job(status="running", stage="색인"))
        old = new_job(created="2026-11-28T00:01:00Z")
        new = new_job(created="2026-11-28T00:02:00Z")
        old_name, new_name = self.put(old), self.put(new)
        t = time.time()
        rc, calls, _ = self.main("--once")
        self.assertEqual(rc, 0)
        self.assertEqual(self.job_file(crashed)["error"], RESTART)
        self.assertEqual(self.job_file(old_name)["status"], "done")
        self.assertEqual(self.job_file(new_name)["status"], "queued")    # --once는 하나만
        (call,) = calls
        self.assertEqual(call["id"], old["id"])
        self.assertIsNone(call["deadline"])
        self.assertEqual(call["s2home"], self.dirs.work)                 # s2lib의 빈 HOME이 코드 폴더에 생기지 않게

    def test_max_minutes_option_sets_deadline(self):
        self.put(new_job())
        t = time.time()
        rc, calls, _ = self.main("--once", "--max-minutes", "1.5")
        self.assertEqual(rc, 0)
        self.assertAlmostEqual(calls[0]["deadline"], t + 90, delta=5)

    def test_once_without_jobs_exits_zero(self):
        rc, calls, _ = self.main("--once")
        self.assertEqual((rc, calls), (0, []))

    def test_start_log_says_token_yes_or_no_only(self):
        _, _, logs = self.main("--once", env={"LV_GITHUB_TOKEN": FAKE_TOKEN})
        text = "\n".join(logs)
        self.assertIn("token yes", text)
        self.assertNotIn(FAKE_TOKEN, text)
        self.assertNotIn(FAKE_TOKEN[4:], text)
        _, _, logs = self.main("--once")
        self.assertIn("token no", "\n".join(logs))

    def test_second_worker_on_same_data_dir_stops(self):
        """같은 데이터 폴더에 작업자가 이미 돌면, 그 작업자의 진행 중 요청을 닫거나 work를 비우지 않고 멈춘다."""
        running = self.put(new_job(status="running", stage="색인"))
        os.makedirs(os.path.join(self.dirs.work, "live"))
        with open(os.path.join(self.root, ".worker.lock"), "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            rc, calls, _ = self.main("--once")
        self.assertNotEqual(rc, 0)
        self.assertEqual(calls, [])
        self.assertEqual(self.job_file(running)["status"], "running")
        self.assertEqual(os.listdir(self.dirs.work), ["live"])

    # --- git 판은 작업자 시작 로그(journal)에만. 자체 점검은 찍지 않는다(배포가 그 출력을 공개 CI 로그에 남김)
    def test_start_log_has_git_version(self):
        _, _, logs = self.main("--once")
        self.assertRegex("\n".join(logs), r"git version \d+\.\d+")

    def test_start_log_warns_on_old_git(self):
        with mock.patch.object(worker.subprocess, "run", return_value=git_says(OLD_GIT)):
            rc, _, logs = self.main("--once")
        self.assertEqual(rc, 0)                                   # 경고만 하고 돈다
        warnings = [line for line in logs if line.startswith("WARNING:")]
        self.assertTrue(any("2.39.5" in line and "2.45" in line for line in warnings), logs)

    def test_start_log_new_git_does_not_warn(self):
        with mock.patch.object(worker.subprocess, "run", return_value=git_says(NEW_GIT)):
            rc, _, logs = self.main("--once")
        self.assertEqual(rc, 0)
        self.assertIn("git version 2.45.0", "\n".join(logs))
        self.assertEqual([line for line in logs if line.startswith("WARNING:")], [])

    def test_start_log_without_git_says_so_and_keeps_running(self):
        with mock.patch.object(worker.subprocess, "run", side_effect=FileNotFoundError("git")):
            rc, _, logs = self.main("--once")
        self.assertEqual(rc, 0)
        self.assertTrue(any(line.startswith("ERROR:") and "git" in line for line in logs), logs)

    # --- 요청 파일 쓰기가 실패해도 대기열이 막히지 않는다
    def unwritable(self, name):
        """그 요청 파일 쓰기만 PermissionError로 실패하는 write_json. -> (가짜, 그 파일에 쓰려던 status 기록)"""
        path = os.path.join(self.dirs.jobs, name)
        real = worker.write_json
        tried = []

        def flaky(p, data):
            if os.path.abspath(p) == path:
                tried.append(data.get("status"))
                raise PermissionError(13, "Permission denied", path)
            return real(p, data)

        return flaky, tried

    def test_job_file_write_failure_skips_that_job_and_keeps_queue_moving(self):
        """요청 파일을 못 쓰면 그 요청은 queued로 남는다. 작업자가 죽으면 systemd가 다시 켜고 같은 요청을 또 집어
        모든 사람이 막히므로, 그 이름을 이 프로세스가 도는 동안 건너뛰고 --poll 뒤 다음 요청으로 간다."""
        stuck = new_job(created="2026-11-28T00:01:00Z")
        other = new_job(created="2026-11-28T00:02:00Z")
        stuck_name, other_name = self.put(stuck), self.put(other)
        flaky, tried = self.unwritable(stuck_name)
        other_at_sleep = []
        with mock.patch.object(worker, "write_json", side_effect=flaky):
            rc, calls, logs = self.main("--poll", "7", stop_after_sleeps=3, env={"LV_GITHUB_TOKEN": FAKE_TOKEN},
                                        on_sleep=lambda: other_at_sleep.append(self.job_file(other_name)["status"]))
        self.assertIsNone(rc)                                     # 예외로 끝나지 않고 계속 돎(가짜 sleep이 멈춤)
        self.assertEqual(tried, ["running"])                      # 막힌 요청은 한 번만 집음
        self.assertEqual(self.job_file(stuck_name), stuck)        # 그대로 queued
        self.assertEqual(self.job_file(other_name)["status"], "done")
        self.assertEqual([c["id"] for c in calls], [other["id"]])
        self.assertEqual(self.sleeps, [7, 7, 7])
        self.assertEqual(other_at_sleep, ["queued", "done", "done"])   # 실패 뒤 --poll 쉬고 다음 요청으로, 그 뒤 대기
        failed = [line for line in logs if stuck_name in line]
        self.assertTrue(failed and all(line.startswith("ERROR:") for line in failed), logs)
        self.assertIn("PermissionError", "\n".join(failed))
        text = "\n".join(logs)
        self.assertNotIn(self.dirs.jobs, "\n".join(failed))      # 경로는 남기지 않고 파일 이름만
        self.assertNotIn(FAKE_TOKEN, text)
        self.assertNotIn(FAKE_TOKEN[4:], text)

    def test_once_job_file_write_failure_returns_one(self):
        stuck_name = self.put(new_job())
        flaky, tried = self.unwritable(stuck_name)
        with mock.patch.object(worker, "write_json", side_effect=flaky):
            rc, calls, logs = self.main("--once")
        self.assertEqual((rc, calls, tried), (1, [], ["running"]))
        self.assertEqual(self.job_file(stuck_name)["status"], "queued")
        self.assertTrue(any(line.startswith("ERROR:") and stuck_name in line for line in logs), logs)

    def test_recover_write_failure_does_not_stop_worker(self):
        """시작할 때 닫지 못한 진행 중 요청이 있어도 작업자는 멈추지 않는다(멈추면 systemd가 다시 켜도 또 멈춤)."""
        stuck_name = self.put(new_job(status="running", stage="색인", created="2026-11-28T00:00:00Z"))
        crashed_name = self.put(new_job(status="running", stage="색인", created="2026-11-28T00:00:30Z"))
        queued = new_job(created="2026-11-28T00:01:00Z")
        queued_name = self.put(queued)
        flaky, tried = self.unwritable(stuck_name)
        with mock.patch.object(worker, "write_json", side_effect=flaky):
            rc, calls, logs = self.main("--once")
        self.assertEqual(rc, 0)
        self.assertEqual(tried, ["failed"])
        self.assertEqual(self.job_file(stuck_name)["status"], "running")
        self.assertEqual(self.job_file(crashed_name)["error"], RESTART)   # 다른 요청은 닫음
        self.assertEqual(self.job_file(queued_name)["status"], "done")
        self.assertEqual([c["id"] for c in calls], [queued["id"]])
        failed = [line for line in logs if stuck_name in line and line.startswith("ERROR:")]
        self.assertTrue(failed, logs)
        self.assertNotIn(self.dirs.jobs, "\n".join(failed))


class MappingTest(Base):
    """줄 매핑: 작업자 시작 때의 자식 프로세스(start_mapping)와 서버에서 손으로 돌리는 --map-postings.
    Review Focus 3: 시작 매핑은 분석 대기열을 막지 않는다(기다리지 않고 바로 요청을 처리함)."""
    main = MainTest.main

    def map_main(self, *args):
        """--map-postings 같은 인자로 worker.main을 부른다(로그 설정은 가짜, 시작 매핑은 부르면 실패). -> (종료 코드, 로그 줄)"""
        with mock.patch.object(worker, "_setup_logging"), \
                mock.patch.object(worker, "start_mapping", side_effect=AssertionError("자식이 또 자식을 띄우면 안 됨")), \
                self.assertLogs("worker", "INFO") as logs:
            rc = worker.main(["--data-dir", self.root, *args])
        return rc, list(logs.output)

    def test_loop_starts_mapping_once_without_waiting(self):   # Review Focus 3
        crashed = self.put(new_job(status="running", stage="색인", created="2026-11-28T00:00:00Z"))
        name = self.put(new_job(created="2026-11-28T00:01:00Z"))
        proc = FakeProc(running=True)
        seen = []

        def start(root):
            seen.append((self.job_file(crashed)["status"], self.job_file(name)["status"]))
            return proc

        rc, calls, logs = self.main(stop_after_sleeps=1, start=start)
        self.assertIsNone(rc)
        self.assertEqual(self.mapping_calls, [self.root])            # 한 번만 띄움
        self.assertEqual(seen, [("failed", "queued")])               # recover 다음, 요청 처리 전에 띄움
        self.assertEqual(self.job_file(name)["status"], "done")      # 매핑이 아직 도는 동안(poll None) 요청을 처리함
        self.assertEqual(len(calls), 1)
        self.assertEqual(proc.terminated, 1)                          # 끝날 때 아직 돌던 매핑을 끝냄
        self.assertFalse(any("줄 매핑 끝" in line for line in logs), logs)

    def test_mapper_reaped_when_done(self):
        proc = FakeProc(running=False, rc=0)
        rc, _, logs = self.main(stop_after_sleeps=2, start=lambda root: proc)
        self.assertIsNone(rc)
        self.assertIn("INFO:worker:줄 매핑 끝(종료 코드 0)", logs)
        self.assertEqual(sum("줄 매핑 끝" in line for line in logs), 1)   # 한 번만 거둠
        self.assertEqual(proc.terminated, 0)

    def test_mapper_reap_and_stop_pieces(self):
        self.assertIsNone(worker._mapper_reap(None))
        worker._mapper_stop(None)                                    # 없으면 아무것도 하지 않음
        running = FakeProc(running=True)
        self.assertIs(worker._mapper_reap(running), running)
        worker._mapper_stop(running)
        self.assertEqual(running.terminated, 1)
        failed = FakeProc(running=False, rc=1)
        with self.assertLogs("worker", "INFO") as logs:
            self.assertIsNone(worker._mapper_reap(failed))
        self.assertIn("줄 매핑 끝(종료 코드 1)", "\n".join(logs.output))
        worker._mapper_stop(failed)                                  # 이미 끝났으면 보내지 않음
        self.assertEqual(failed.terminated, 0)

    def test_once_selfcheck_and_off_switch_do_not_start(self):
        self.put(new_job())
        rc, calls, _ = self.main("--once")
        self.assertEqual((rc, len(calls), self.mapping_calls), (0, 1, []))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc, _, _ = self.main("--self-check")
        self.assertEqual((rc, out.getvalue(), self.mapping_calls), (0, "OK\n", []))
        for value in ("off", "OFF", "Off"):
            with self.subTest(LV_MAP_POSTINGS=value):
                rc, _, _ = self.main(stop_after_sleeps=1, env={"LV_MAP_POSTINGS": value})
                self.assertEqual((rc, self.mapping_calls), (None, []))
        rc, _, _ = self.main(stop_after_sleeps=1, env={"LV_MAP_POSTINGS": "on"})
        self.assertEqual(self.mapping_calls, [self.root])            # off가 아니면 띄움
        with mock.patch.object(worker, "start_mapping", side_effect=AssertionError("띄우면 안 됨")):
            for once, check in ((True, False), (False, True)):
                args = argparse.Namespace(once=once, self_check=check)
                self.assertIsNone(worker._mapper_start(self.root, args))

    def test_start_mapping_argv_and_env(self):
        self.assertEqual(worker.GITHUB_SECRETS, ("LV_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                                                 "GITHUB_ENTERPRISE_TOKEN"))
        rec = Rec()
        env = {k: FAKE_TOKEN for k in worker.GITHUB_SECRETS}
        env.update(ANTHROPIC_API_KEY="sk-test-fake", LV_LLM_ENABLED="on", LV_BACKEND_URL="http://127.0.0.1:9")
        with mock.patch.dict(os.environ, env), self.assertLogs("worker", "INFO") as logs:
            proc = worker.start_mapping(self.root, spawn=rec)
            self.assertEqual(os.environ["LV_GITHUB_TOKEN"], FAKE_TOKEN)   # 작업자 자신의 환경은 그대로
        self.assertIsInstance(proc, FakeProc)
        ((argv, kw),) = rec.calls
        self.assertEqual(argv, [sys.executable, "-I", "-u", WORKER, "--data-dir", self.root, "--map-postings"])
        for k in worker.GITHUB_SECRETS:
            self.assertNotIn(k, kw["env"])
        self.assertEqual((kw["env"]["ANTHROPIC_API_KEY"], kw["env"]["LV_LLM_ENABLED"], kw["env"]["LV_BACKEND_URL"]),
                         ("sk-test-fake", "on", "http://127.0.0.1:9"))
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertNotIn("stdout", kw)                                # stdout·stderr는 물려받아 journal로
        self.assertNotIn("stderr", kw)
        text = "\n".join(logs.output)
        self.assertIn("줄 매핑을 띄움(pid 4242, LLM 켜짐 yes, LLM 키 yes)", text)
        self.assertNotIn("sk-test-fake", text)
        self.assertNotIn(FAKE_TOKEN, text)
        for llm_env in ({"LV_LLM_ENABLED": "off", "ANTHROPIC_API_KEY": "  "}, {"LV_LLM_ENABLED": "ON"}):
            with self.subTest(env=llm_env), mock.patch.dict(os.environ, llm_env), \
                    self.assertLogs("worker", "INFO") as logs:
                if "ANTHROPIC_API_KEY" not in llm_env:
                    os.environ.pop("ANTHROPIC_API_KEY", None)
                worker.start_mapping(self.root, spawn=Rec())
            self.assertIn("LLM 켜짐 no, LLM 키 no", "\n".join(logs.output))   # 'on'일 때만 켜짐, 공백뿐인 키는 없음

    def test_start_mapping_default_spawn_is_popen(self):   # Review Focus 3
        """기본 spawn이 기다리지 않는 subprocess.Popen이어야 시작 매핑이 대기열을 막지 않는다(subprocess.run 등으로 바뀌면 실패)."""
        self.assertIs(inspect.signature(worker.start_mapping).parameters["spawn"].default, subprocess.Popen)

    def test_start_mapping_spawn_error_logged(self):
        def boom(argv, **kwargs):
            raise FileNotFoundError(2, "No such file or directory", argv[0])

        with self.assertLogs("worker", "INFO") as logs:
            self.assertIsNone(worker.start_mapping(self.root, spawn=boom))
        errors = [line for line in logs.output if line.startswith("ERROR:") and "줄 매핑" in line]
        self.assertTrue(errors, logs.output)
        self.assertIn("FileNotFoundError", errors[0])
        self.assertNotIn(sys.executable, "\n".join(logs.output))     # 경로는 남기지 않음
        real = worker.start_mapping
        name = self.put(new_job())
        rc, calls, logs = self.main(stop_after_sleeps=1, start=lambda root: real(root, spawn=boom))
        self.assertIsNone(rc)                                         # 반복은 계속
        self.assertEqual(self.job_file(name)["status"], "done")
        self.assertTrue(any(line.startswith("ERROR:") and "줄 매핑" in line for line in logs), logs)

    def test_map_postings_runs_without_worker_lock(self):
        self.assertEqual((set(REPORT), set(REPORT["llm"])), (REPORT_KEYS, LLM_KEYS))
        running = self.put(new_job(status="running", stage="색인"))
        os.makedirs(os.path.join(self.dirs.work, "live"))
        with held_lock(os.path.join(self.root, ".worker.lock")), \
                mock.patch("mapping.run", return_value=REPORT) as run:
            rc1, logs1 = self.map_main("--map-postings")
            rc2, _ = self.map_main("--map-postings", "--retry-failed")
        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual([c.args for c in run.call_args_list], [(self.root,), (self.root,)])
        self.assertEqual([c.kwargs["retry_failed"] for c in run.call_args_list], [False, True])
        self.assertEqual(self.job_file(running)["status"], "running")   # recover하지 않음(작업자가 도는 중일 수 있다)
        self.assertEqual(os.listdir(self.dirs.work), ["live"])
        self.assertTrue(any(line.startswith("INFO:") and "줄 매핑" in line for line in logs1), logs1)

    def test_map_postings_busy_returns_1(self):
        with mock.patch("mapping.run", side_effect=mapping.Busy("다른 줄 매핑이 돌고 있습니다")):
            rc, logs = self.map_main("--map-postings")
        self.assertEqual(rc, 1)
        self.assertTrue(any(line.startswith("WARNING:") and "매핑" in line for line in logs), logs)

    def test_map_postings_error_logs_type_only(self):
        """매핑의 다른 예외는 종류 이름만 남기고 1이다(예외 글·strerror에 경로·줄 글이 들 수 있다)."""
        for error, name in ((ValueError(LINE), "ValueError"), (OSError(5, LINE, "/" + LINE), "OSError")):
            with self.subTest(error=name), mock.patch("mapping.run", side_effect=error):
                rc, logs = self.map_main("--map-postings")
                self.assertEqual(rc, 1)
                self.assertEqual([line for line in logs if line.startswith("ERROR:")],
                                 ["ERROR:worker:줄 매핑 실패: " + name])
                self.assertNotIn(LINE, "\n".join(logs))

    def test_map_postings_second_sigterm_does_not_abort_cleanup(self):
        """systemctl stop은 cgroup의 모든 프로세스에 SIGTERM을 보내고, 작업자의 _mapper_stop도 terminate()로 또 보낸다.
        --map-postings 프로세스는 첫 SIGTERM에서만 끝나기 시작하고, 뒤의 SIGTERM이 정리(색인·보고서 쓰기)를 끊지 않는다."""
        marks = []

        def run(data_dir, retry_failed=False):
            try:
                os.kill(os.getpid(), signal.SIGTERM)   # 첫 SIGTERM(systemd의 cgroup)
                time.sleep(5)
                marks.append("첫 SIGTERM이 끝내지 않음")
            finally:
                os.kill(os.getpid(), signal.SIGTERM)   # 두 번째(작업자의 terminate()). 정리 도중
                marks.append("정리 끝")

        before = signal.getsignal(signal.SIGTERM)
        with mock.patch("mapping.run", side_effect=run), mock.patch.object(worker, "_setup_logging"), \
                mock.patch.object(worker, "start_mapping", side_effect=AssertionError("띄우면 안 됨")):
            with self.assertRaises(SystemExit) as cm:
                worker.main(["--data-dir", self.root, "--map-postings"])
        self.assertEqual(cm.exception.code, 143)
        self.assertEqual(marks, ["정리 끝"])
        self.assertIs(signal.getsignal(signal.SIGTERM), before)       # 같은 프로세스의 부른 쪽에는 원래 처리를 돌려줌

    def test_map_postings_rejects_bad_combos(self):
        for argv in (["--retry-failed"], ["--once", "--retry-failed"], ["--map-postings", "--once"],
                     ["--map-postings", "--self-check"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch("mapping.run", side_effect=AssertionError("돌면 안 됨")), \
                    mock.patch.object(worker, "start_mapping", side_effect=AssertionError("띄우면 안 됨")):
                with self.assertRaises(SystemExit) as cm:
                    worker.main(["--data-dir", self.root, *argv])
                self.assertEqual(cm.exception.code, 2)


class HotLoop(BaseException):
    """2단계가 끝없이 돌면 가짜가 던진다(작업자의 except Exception에 잡히지 않게 BaseException)."""


class Phase2ScheduleTest(Base):
    """작업자 차례(B12): 대기 요청의 1단계가 늘 먼저 돌고, 대기 요청이 없을 때 기다리는 2단계 중 가장 이른 것 한 조각을 돌린다.
    가짜는 넷이다. A.analyze는 work/<id>/phase2.json을 쓰고 v2 모양 프로필(phase2 running)을 돌려준다. phase2.run·phase2.cut은
    차례를 self.order에 적고, 끝나면(paused 말고) 진짜처럼 작업 폴더를 지운다. worker.start_mapping은 lambda root: None이다(진짜
    매핑 자식도 127.0.0.1:18081 요청도 없음, R9). time.sleep은 stop_after_sleeps번째에 StopLoop. phase2.pending은 진짜다."""
    main = MainTest.main

    def setUp(self):
        super().setUp()
        self.label, self.by_label = {}, {}   # 요청 id → 이름표, 이름표 → 요청
        self.order, self.results, self.sleeps = [], [], []
        self.on_run = None
        self.queued = 0

    def jobs(self, *labels):
        """이름표마다 요청을 넣는다(createdAt은 넣은 차례로 1분씩 늦음, subjectId는 이름표마다 다름). -> {이름표: 요청}"""
        out = {}
        for label in labels:
            job = new_job(created="2026-11-29T00:%02d:00Z" % len(self.label), subjectId="user-" + label.lower())
            self.label[job["id"]], self.by_label[label] = label, job
            self.put(job)
            out[label] = job
        return out

    def step(self, entry):
        self.order.append(entry)
        if len(self.order) > 30:
            raise HotLoop

    def profile_path(self, label):
        return os.path.join(self.dirs.profiles, worker.profile_key("staging", self.by_label[label]["subjectId"]) + ".json")

    def check(self, home, profile_path, write_json):
        label = self.label[os.path.basename(home)]
        self.assertEqual(os.path.dirname(home), self.dirs.work)
        self.assertEqual(profile_path, self.profile_path(label))
        self.assertTrue(callable(write_json))
        return label

    def test_legacy_phase2_does_not_restore_deleted_profile(self):
        job = self.jobs("A")["A"]
        profile_path = self.profile_path("A")
        profile = dict(fake_profile(job), phase2='running')
        worker.write_json(profile_path, profile)
        writer = worker._phase2_writer(self.dirs, job['id'], profile_path)
        os.remove(profile_path)
        writer(profile_path, dict(profile, phase2='done'))
        self.assertFalse(os.path.exists(profile_path))

    def fake_analyze(self, request, work_root, deadline, progress, **kw):
        self.assertEqual(kw, {"phase2": True, "store_root": worker.Path(self.root) / "github-llm"})
        label = self.label[request["id"]]
        self.step("1:" + label)
        home = os.path.join(work_root, request["id"])
        os.makedirs(home)
        self.queued += 1                       # queuedAt은 1단계가 끝난 차례(진짜는 초 단위라 같을 수 있다)
        worker.write_json(os.path.join(home, "phase2.json"), {
            "schema": "lv-stat-phase2/1", "jobId": request["id"], "namespace": request["namespace"],
            "subjectId": request["subjectId"], "queuedAt": "2026-11-29T01:00:%02dZ" % self.queued, "usedS": 0,
            "step": "start", "queue": [], "next": 0})
        return dict(fake_profile(request), schema="lv-stat-profile/2", phase2="running")

    def fake_run(self, home, profile_path, lines_dir, should_yield, write_json):
        label = self.check(home, profile_path, write_json)
        self.assertEqual(lines_dir, os.path.join(self.root, "lines"))
        self.step("2:" + label)
        if self.on_run:
            self.on_run(label)
        if should_yield():
            self.results.append("paused")
            return "paused"
        shutil.rmtree(home)
        self.results.append("done")
        return "done"

    def fake_cut(self, home, profile_path, write_json):
        self.step("cut:" + self.check(home, profile_path, write_json))
        shutil.rmtree(home)
        return "cut"

    def run_main(self, *args, stop_after_sleeps=None, run=None, cut=None):
        """worker.main을 네 가짜로 돌린다. -> (종료 코드(StopLoop로 멈추면 None), 로그 줄)"""
        self.order, self.results, self.sleeps = [], [], []

        def sleep(seconds):
            self.sleeps.append(seconds)
            if stop_after_sleeps is not None and len(self.sleeps) >= stop_after_sleeps:
                raise StopLoop

        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(worker, "_setup_logging"), \
                mock.patch.object(worker.A, "analyze", self.fake_analyze), \
                mock.patch.object(worker.phase2, "run", run or self.fake_run), \
                mock.patch.object(worker.phase2, "cut", cut or self.fake_cut), \
                mock.patch.object(worker, "start_mapping", lambda root: None), \
                mock.patch.object(worker, "time", wraps=time, sleep=sleep), self.assertLogs("worker", "INFO") as logs:
            for k in SECRET_ENV + ("LV_MAP_POSTINGS",):
                os.environ.pop(k, None)
            try:
                rc = worker.main(["--data-dir", self.root, *args])
            except StopLoop:
                rc = None
            except HotLoop:
                self.fail("2단계가 끝없이 돎: %r" % self.order[:12])
            out = list(logs.output)
        return rc, out

    def test_git_exit_wait_does_not_count_as_worker_poll(self):
        real_waitpid = os.waitpid

        def waitpid(pid, flags):
            nonlocal pending
            if pending and flags == os.WNOHANG:
                pending = False
                return 0, 0   # git이 출력을 닫았지만 첫 종료 확인 때는 아직 실행 중
            return real_waitpid(pid, flags)

        for run_worker in (self.main, self.run_main):
            pending = True
            with self.subTest(helper=run_worker.__name__), mock.patch.object(os, "waitpid", waitpid):
                run_worker("--poll", "7", stop_after_sleeps=1)
                self.assertEqual(self.sleeps, [7])

    def test_recover_marks_running_phase2_skipped(self):
        base = dict(fake_profile(new_job()), schema="lv-stat-profile/2")
        paths = {s: os.path.join(self.dirs.profiles, worker.profile_key("staging", s) + ".json")
                 for s in ("user-1", "user-2", "user-3")}
        for s, data in (("user-1", dict(base, phase2="running")), ("user-2", dict(base, phase2="done")),
                        ("user-3", fake_profile(new_job()))):          # user-3은 1판(phase2 없음)
            with open(paths[s], "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        done, v1 = self.read(paths["user-2"]), self.read(paths["user-3"])
        os.makedirs(os.path.join(self.dirs.work, str(uuid.uuid4())))   # 기다리던 2단계의 작업 폴더
        worker.recover(self.dirs)
        self.assertEqual(self.read(paths["user-1"]), dict(base, phase2="skipped"))   # work를 비우므로 이어 돌 수 없다
        self.assertEqual(self.read(paths["user-2"]), done)
        self.assertEqual(self.read(paths["user-3"]), v1)
        self.assertEqual(os.listdir(self.dirs.work), [])

    def test_queued_phase1_runs_before_pending_phase2(self):
        jobs = self.jobs("A", "B")
        rc, _ = self.run_main(stop_after_sleeps=1)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:A", "1:B", "2:A", "2:B"])
        self.assertEqual(self.results, ["done", "done"])
        self.assertEqual([self.job_file(j["id"] + ".json")["status"] for j in jobs.values()], ["done", "done"])
        self.assertEqual(os.listdir(self.dirs.work), [])

    def test_phase2_yields_when_a_job_is_queued(self):
        self.jobs("A")

        def on_run(label):
            if "C" not in self.by_label:
                self.jobs("C")                 # 2단계가 도는 사이 새 요청이 들어옴

        self.on_run = on_run
        rc, _ = self.run_main(stop_after_sleeps=1)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:A", "2:A", "1:C", "2:A", "2:C"])
        self.assertEqual(self.results, ["paused", "done", "done"])
        self.assertEqual(self.job_file(self.by_label["C"]["id"] + ".json")["status"], "done")

    def test_pending_projects_are_all_measured(self):
        self.jobs("A", "B", "C")
        rc, logs = self.run_main(stop_after_sleeps=1)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:A", "1:B", "1:C", "2:A", "2:B", "2:C"])   # 기다리던 세 작업을 모두 계산한다.
        self.assertEqual(os.listdir(self.dirs.work), [])
        self.assertEqual(self.read(self.profile_path("A"))["phase2"], "running")   # 자른 프로필을 쓰는 것은 phase2.cut의 몫(가짜는 안 씀)

    def test_once_runs_phase2_to_end(self):
        self.jobs("A")
        seen = []

        def on_run(label):
            if "B" not in self.by_label:
                self.jobs("B")                 # 대기 요청이 생겨도 --once의 2단계는 멈추지 않는다

        self.on_run = on_run
        real_run = self.fake_run

        def run(home, profile_path, lines_dir, should_yield, write_json):
            def spy():
                seen.append(should_yield())
                return seen[-1]
            return real_run(home, profile_path, lines_dir, spy, write_json)

        rc, _ = self.run_main("--once", run=run)
        self.assertEqual(rc, 0)
        self.assertEqual(self.order, ["1:A", "2:A"])
        self.assertEqual((self.results, seen, self.sleeps), (["done"], [False], []))
        self.assertEqual(self.job_file(self.by_label["B"]["id"] + ".json")["status"], "queued")   # --once는 하나만
        self.assertEqual(os.listdir(self.dirs.work), [])

    def test_fake_analyze_without_state_has_no_phase2(self):
        """MainTest의 가짜 analyze는 phase2.json을 쓰지 않는다 → 2단계를 부르지 않는다(반복·--once 모두)."""
        for args, stop in (((), 2), (("--once",), None)):
            with self.subTest(args=args):
                name = self.put(new_job())
                with mock.patch.object(worker.phase2, "run") as run, mock.patch.object(worker.phase2, "cut") as cut:
                    rc, calls, _ = self.main(*args, stop_after_sleeps=stop)
                self.assertEqual((run.call_count, cut.call_count), (0, 0))
                self.assertEqual(self.job_file(name)["status"], "done")
                self.assertEqual([c["phase2"] for c in calls], [True])

    def test_contract_documents_worker_order(self):
        with open(os.path.join(SERVICE, "CONTRACT.md"), encoding="utf-8") as f:
            text = f.read()
        section = text.split("\n## 작업자 실행\n", 1)[1].split("\n## ", 1)[0]
        for word in ("1단계", "2단계", "--once", "skipped"):
            self.assertTrue(word in section, word)            # 실패할 때 절 전체를 찍지 않게

    # --- 시험이 정하지 않은 판단: 조각의 예외, 건너뛰는 요청(둘 다 끝없이 도는 고리를 막는다)
    def test_phase2_slice_error_cuts_and_logs_type_only(self):
        def boom(home, profile_path, lines_dir, should_yield, write_json):
            self.step("2:" + self.check(home, profile_path, write_json))
            raise ValueError(LINE)

        self.jobs("A")
        rc, logs = self.run_main(stop_after_sleeps=1, run=boom)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:A", "2:A", "cut:A"])
        errors = [line for line in logs if line.startswith("ERROR:")]
        self.assertEqual(len(errors), 1, logs)
        self.assertIn("ValueError", errors[0])
        self.assertNotIn(LINE, "\n".join(logs))

        def cut_fails(home, profile_path, write_json):   # 자르기도 실패 → 작업 폴더를 지우고 프로필을 skipped로 닫음
            self.step("cut:" + self.check(home, profile_path, write_json))
            raise OSError(28, LINE, os.path.join(home, LINE))

        self.jobs("B")
        rc, logs = self.run_main(stop_after_sleeps=1, run=boom, cut=cut_fails)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:B", "2:B", "cut:B"])         # 같은 2단계를 다시 집지 않는다
        self.assertEqual(os.listdir(self.dirs.work), [])
        errors = [line for line in logs if line.startswith("ERROR:")]
        self.assertEqual(len(errors), 2, logs)
        self.assertIn("ValueError", errors[0])
        self.assertIn("OSError", errors[1])
        self.assertNotIn(LINE, "\n".join(logs))
        self.assertEqual(self.read(self.profile_path("B"))["phase2"], "skipped")   # 웹이 running을 끝없이 기다리지 않게

    def test_failed_cut_closes_only_its_own_running_profile(self):
        """자르기가 실패해 작업 폴더만 지울 때: 그 job의 running 프로필만 skipped로 닫는다. 같은 사람의 새 분석(jobId가 다름)·
        이미 끝난 프로필·없는 프로필은 건드리지 않는다. 닫는 쓰기도 실패하면 종류만 로그에 남긴다(다음 시작의 recover가 닫는다)."""
        job = new_job()
        state = {"jobId": job["id"], "namespace": "staging", "subjectId": "user-1"}
        path = os.path.join(self.dirs.profiles, KEY_USER_1 + ".json")
        mine = dict(fake_profile(job), schema="lv-stat-profile/2", phase2="running")
        cases = (("내 running", mine, "skipped"), ("새 분석", dict(mine, jobId=str(uuid.uuid4())), "running"),
                 ("끝남", dict(mine, phase2="done"), "done"), ("없음", None, None))
        for label, profile, want in cases:
            with self.subTest(label), \
                    mock.patch.object(worker.phase2, "cut", side_effect=OSError(28, LINE, "/" + LINE)), \
                    self.assertLogs("worker", "ERROR") as logs:
                home = os.path.join(self.dirs.work, job["id"])
                os.makedirs(home)
                if profile is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    worker.write_json(path, profile)
                self.assertIsNone(worker._cut(self.dirs, home, state))
                self.assertFalse(os.path.exists(home))
                if want is None:
                    self.assertFalse(os.path.exists(path))           # 없는 프로필을 만들지 않음
                else:
                    self.assertEqual(self.read(path), dict(profile, phase2=want))
                self.assertNotIn(LINE, "\n".join(logs.output))
        worker.write_json(path, mine)
        os.makedirs(home)
        real = worker.write_json

        def flaky(p, data):
            if os.path.abspath(p) == path:
                raise PermissionError(13, LINE, p)
            return real(p, data)

        with mock.patch.object(worker.phase2, "cut", side_effect=OSError(28, LINE)), \
                mock.patch.object(worker, "write_json", flaky), self.assertLogs("worker", "ERROR") as logs:
            self.assertIsNone(worker._cut(self.dirs, home, state))
        self.assertEqual(self.read(path)["phase2"], "running")
        errors = [line for line in logs.output if line.startswith("ERROR:")]
        self.assertEqual(len(errors), 2, logs.output)
        self.assertIn("PermissionError", errors[1])
        self.assertNotIn(LINE, "\n".join(logs.output))
        self.assertNotIn(path, "\n".join(logs.output))

    def test_stuck_job_does_not_make_phase2_yield(self):
        """처리하지 못해 건너뛰는 요청(queued로 남음)은 2단계를 멈추게 하지 않는다(멈추면 2단계가 끝없이 paused)."""
        jobs = self.jobs("S", "A")
        stuck = os.path.join(self.dirs.jobs, jobs["S"]["id"] + ".json")
        real = worker.write_json

        def flaky(path, data):
            if os.path.abspath(path) == stuck:
                raise PermissionError(13, "Permission denied", path)
            return real(path, data)

        with mock.patch.object(worker, "write_json", flaky):
            rc, _ = self.run_main(stop_after_sleeps=2)
        self.assertIsNone(rc)
        self.assertEqual(self.order, ["1:A", "2:A"])
        self.assertEqual(self.results, ["done"])
        self.assertEqual(self.job_file(jobs["S"]["id"] + ".json")["status"], "queued")


class StopTest(Base):
    """systemctl stop은 작업자에 SIGTERM을 보낸다. 진짜 작업자 프로세스(python3 -I -u worker.py)에 진짜 SIGTERM을 보낸다.
    GitHub는 127.0.0.1의 가짜 API, git은 PATH 맨 앞의 가짜 git(clone이면 손주를 띄우고 잠, 아무것도 받지 않음)이다."""

    def test_sigterm_during_clone_kills_group_and_keeps_job_for_resume(self):
        if shutil.disk_usage(self.tmp).free < worker.A.DISK_FLOOR + 1024 ** 3:
            self.skipTest("디스크 여유가 모자라 작업자가 레포를 받으러 가지 않는다")
        api = FakeAPI()
        self.addCleanup(api.close)
        repo = {"full_name": "tester/demo", "fork": False, "private": False, "size": 0, "default_branch": "main",
                "pushed_at": "2026-11-01T00:00:00Z", "owner": {"login": "tester"}}
        api.routes.update({
            "/users/tester": (200, {"login": "tester", "type": "User"}, {}),
            "/users/tester/repos?type=owner&sort=pushed&per_page=100": (200, [repo], {}),
            "/search/issues?q=author%3Atester%20is%3Apublic%20is%3Apr&sort=created&order=desc&per_page=100":
                (200, {"total_count": 0, "incomplete_results": False, "items": []}, {}),
            "/search/commits?q=author%3Atester%20is%3Apublic&sort=committer-date&order=desc&per_page=100":
                (200, {"total_count": 0, "incomplete_results": False, "items": []}, {}),
            "/search/commits?q=author:tester&sort=committer-date&order=desc&per_page=100":
                (200, {"total_count": 0, "incomplete_results": False, "items": []}, {}),
            "/repos/tester/demo/commits?author=tester&per_page=1&sha=main": (200, [{"sha": "a" * 40}], {}),
        })
        fake_bin, pids = os.path.join(self.tmp, "fake-bin"), os.path.join(self.tmp, "clone.pids")
        os.makedirs(fake_bin)
        with open(os.path.join(fake_bin, "git"), "w", encoding="utf-8") as f:   # 작업자 시작 로그의 git --version도 답한다
            f.write(slow_git(pids).replace("#!/bin/sh\n", '#!/bin/sh\n[ "$1" = --version ] && { echo "git version 2.99.0"; exit 0; }\n', 1))
        os.chmod(os.path.join(fake_bin, "git"), 0o755)
        self.addCleanup(kill_group, pids)
        name = self.put(job := new_job())
        env = clean_env(PATH=fake_bin + os.pathsep + os.environ.get("PATH", ""), LV_GITHUB_API=api.base)
        env.pop("LV_GITHUB_OFFLINE", None)
        cmd = [sys.executable, "-I", "-u", WORKER, "--data-dir", self.root, "--once"]
        with tempfile.TemporaryFile() as log:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env)
            try:
                end = time.time() + 60
                while not os.path.exists(pids) and p.poll() is None and time.time() < end:
                    time.sleep(0.1)
                time.sleep(0.3)                               # 가짜 git이 번호를 다 쓰고 잠들 틈
                self.assertTrue(os.path.exists(pids), "레포 받기(가짜 git clone)가 시작되지 않음")
                self.assertTrue(os.path.isdir(os.path.join(self.dirs.work, job["id"])))
                p.send_signal(signal.SIGTERM)
                p.wait(timeout=60)
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            log.seek(0)
            output = log.read().decode("utf-8", "replace")
        self.assertEqual(p.returncode, 143, output)            # SystemExit(143) = 128 + SIGTERM(15)
        with open(pids, encoding="utf-8") as f:
            for pid in (int(n) for n in f.read().split()):
                self.assertTrue(gone(pid), "멈출 때 받던 git의 손주까지 끝내야 한다(_spawn의 os.killpg)")
        home = os.path.join(self.dirs.work, job["id"])
        self.assertTrue(os.path.isfile(os.path.join(home, worker.A.MANIFEST)))
        self.assertEqual(self.job_file(name)["status"], "running")
        worker.recover(self.dirs)
        self.assertEqual(self.job_file(name)["status"], "queued")
        self.assertTrue(os.path.isfile(os.path.join(home, worker.A.MANIFEST)))

    def test_main_restores_the_previous_sigterm_handler(self):
        # 시험이 같은 프로세스에서 main을 불러도 SIGTERM 처리가 남지 않는다(작업자 프로세스는 끝나므로 상관없음).
        before = signal.getsignal(signal.SIGTERM)
        with mock.patch.object(worker, "_setup_logging"), mock.patch.dict(os.environ, {}, clear=False), \
                self.assertLogs("worker", "INFO"):
            for k in SECRET_ENV:
                os.environ.pop(k, None)
            self.assertEqual(worker.main(["--data-dir", self.root, "--once"]), 0)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)


class SelfCheckTest(Base):
    def check(self, root=None, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertLogs("worker", "INFO") as logs:
            rc = worker.self_check(root or self.root, **kw)
        return rc, out.getvalue(), "\n".join(logs.output)

    def copy_service(self):
        dest = os.path.join(self.tmp, "release", "service")
        shutil.copytree(SERVICE, dest, ignore=shutil.ignore_patterns("__pycache__", ".emptyhome"))
        return dest

    def test_self_check_ok(self):
        running = self.put(new_job(status="running", stage="색인"))
        with open(os.path.join(self.dirs.profiles, KEY_USER_1 + ".json"), "w") as f:
            f.write("{}")
        os.makedirs(os.path.join(self.dirs.work, "live"))
        before = snapshot(self.root)
        rc, out, logs = self.check()
        self.assertEqual((rc, out), (0, "OK\n"))
        self.assertEqual(snapshot(self.root), before)           # recover하지 않고 jobs·profiles·work를 건드리지 않음
        self.assertEqual(self.job_file(running)["status"], "running")
        self.assertNotIn("git version", out + logs)              # git 판은 작업자 시작 로그에만

    def test_self_check_cli_prints_ok_and_leaves_code_alone(self):
        """배포 스크립트처럼 python3 -I -u로 부른다. 코드 폴더는 __pycache__가 없는 새 사본이다(남아 있던 컴파일 파일이
        있으면 새로 생겨도 못 본다)."""
        code = self.copy_service()
        before = snapshot(code)
        p = subprocess.run([sys.executable, "-I", "-u", os.path.join(code, "worker.py"), "--data-dir", self.root,
                            "--self-check"], capture_output=True, text=True, timeout=120,
                           env=clean_env(LV_GITHUB_TOKEN=FAKE_TOKEN))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout, "OK\n")
        self.assertNotIn("git version", p.stderr)
        self.assertNotIn(FAKE_TOKEN, p.stdout + p.stderr)
        self.assertEqual(snapshot(code), before)                # 컴파일 파일(__pycache__)·빈 HOME이 생기지 않음

    def test_self_check_cli_on_this_service_folder(self):
        p = subprocess.run([sys.executable, "-I", "-u", WORKER, "--data-dir", self.root, "--self-check"],
                           capture_output=True, text=True, timeout=120, env=clean_env())
        self.assertEqual((p.returncode, p.stdout), (0, "OK\n"), p.stdout + p.stderr)

    def test_self_check_output_never_has_git_version(self):
        """배포 스크립트는 자체 점검 출력을 공개 CI 로그에 남긴다. 받은 레포를 여는 git의 판은 stdout에도 stderr에도
        찍지 않는다(그 판에 맞는 약점을 고르기 쉬움). 이 컴퓨터의 git과, 2.45보다 옛 판인 가짜 git 둔 다로 본다."""
        real = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=30, env=clean_env())
        self.assertEqual(real.returncode, 0, real.stderr)
        bin_dir = os.path.join(self.tmp, "bin")
        os.mkdir(bin_dir)
        fake_git = os.path.join(bin_dir, "git")
        with open(fake_git, "w") as f:
            f.write('#!/bin/sh\n[ "$1" = --version ] && { echo "git version 2.39.5.synthetic"; exit 0; }\nexit 1\n')
        os.chmod(fake_git, 0o755)
        real_version = re.search(r"\d+\.\d+(?:\.\d+)?", real.stdout).group(0)
        for label, env, version in (("이 컴퓨터의 git", clean_env(), real_version),
                                    ("옛 판 가짜 git", clean_env(PATH=bin_dir + os.pathsep + os.environ["PATH"]),
                                     "2.39.5.synthetic")):
            with self.subTest(label):
                p = subprocess.run([sys.executable, "-I", "-u", WORKER, "--data-dir", self.root, "--self-check"],
                                   capture_output=True, text=True, timeout=120, env=env)
                self.assertEqual((p.returncode, p.stdout), (0, "OK\n"), p.stdout + p.stderr)
                for stream in (p.stdout, p.stderr):
                    self.assertNotIn("git version", stream)
                    self.assertNotIn(version, stream)

    def test_self_check_reports_bad_syntax(self):
        code = self.copy_service()
        with open(os.path.join(code, "s2", "bad_syntax.py"), "w") as f:
            f.write("def broken(:\n    pass\n")
        p = subprocess.run([sys.executable, "-I", "-u", os.path.join(code, "worker.py"), "--data-dir", self.root,
                            "--self-check"], capture_output=True, text=True, timeout=120, env=clean_env())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("bad_syntax.py", p.stdout)
        self.assertNotIn("OK", p.stdout.split())
        self.assertFalse(os.path.exists(os.path.join(code, "s2", "__pycache__")))   # 메모리에서만 compile

    def test_self_check_reports_missing_or_empty_linguist_data(self):
        code = self.copy_service()
        self.assertEqual(self.check(code_dir=code)[0], 0)
        ling = os.path.join(code, "s2", "data", "linguist")
        for name in ("languages.yml", "vendor.yml", "documentation.yml"):
            path = os.path.join(ling, name)
            with open(path, "rb") as f:
                saved = f.read()
            for broken in ("empty", "missing"):
                with self.subTest(name=name, broken=broken):
                    if broken == "empty":
                        open(path, "w").close()
                    else:
                        os.remove(path)
                    rc, out, _ = self.check(code_dir=code)
                    self.assertEqual(rc, 1)
                    self.assertIn(name, out)
            with open(path, "wb") as f:
                f.write(saved)

    def test_self_check_reports_bad_defs(self):
        """잘못된 정의 파일이 배포되지 않게 한다(깨진 JSON, 없는 파일)."""
        code = self.copy_service()
        path = os.path.join(code, "defs", "techs.json")
        for broken in ("json", "missing"):
            with self.subTest(broken=broken):
                if broken == "json":
                    with open(path, "w", encoding="utf-8") as f:
                        f.write("{")
                else:
                    os.remove(path)
                rc, out, _ = self.check(code_dir=code)
                self.assertEqual(rc, 1)
                self.assertIn("자체 점검 실패: 정의 파일이 맞지 않습니다: defs/techs.json\n", out)
                self.assertNotIn("OK", out.split())

    @unittest.skipIf(os.geteuid() == 0, "root는 폴더 권한을 무시한다")
    def test_self_check_reports_unwritable_or_missing_data_dir(self):
        os.chmod(self.root, 0o500)
        self.addCleanup(os.chmod, self.root, 0o700)
        rc, out, _ = self.check()
        self.assertEqual(rc, 1)
        self.assertIn(self.root, out)
        os.chmod(self.root, 0o700)
        os.chmod(self.dirs.jobs, 0o500)
        self.addCleanup(os.chmod, self.dirs.jobs, 0o700)
        rc, out, _ = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("jobs", out)
        rc, out, _ = self.check(root=os.path.join(self.tmp, "none"))
        self.assertEqual(rc, 1)

    def test_self_check_fails_without_git(self):
        with mock.patch.object(worker.subprocess, "run", side_effect=FileNotFoundError("git")):
            rc, out, _ = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("git", out)

    def test_self_check_old_or_new_git_passes_without_version(self):
        """옛 판 경고는 작업자 시작 로그가 한다(MainTest). 자체 점검은 판도 경고도 남기지 않고 통과한다."""
        for text, version in ((OLD_GIT, "2.39.5"), (NEW_GIT, "2.45.0")):
            with self.subTest(version=version):
                with mock.patch.object(worker.subprocess, "run", return_value=git_says(text)):
                    rc, out, logs = self.check()
                self.assertEqual((rc, out), (0, "OK\n"))
                self.assertNotIn(version, out + logs)
                self.assertNotIn("git version", out + logs)
                self.assertNotIn("WARNING", logs)

    def test_self_check_fails_when_git_does_not_work(self):
        broken = subprocess.CompletedProcess(["git", "--version"], 1, stdout="", stderr="error")
        with mock.patch.object(worker.subprocess, "run", return_value=broken):
            rc, out, _ = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("git", out)

    def test_old_python_fails(self):
        with mock.patch.object(worker, "_py_version", return_value=(3, 9, 18)):
            rc, out, _ = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("3.10", out)


if __name__ == "__main__":
    unittest.main()

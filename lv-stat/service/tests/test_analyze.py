"""analyze.py(GitHub 계정 하나 분석) 시험.

- GitHub는 127.0.0.1 빈 포트의 가짜 API로만 부른다(test_ghapi·test_s2_port와 같은 방식). 실제 GitHub는 부르지 않는다.
- 레포는 이 시험이 git으로 만든 합성 레포뿐이다. clone_fn(또는 진짜 clone의 runner 자리)이 그 레포를 받는다(git clone).
  받은 레포의 코드는 실행하지 않는다.
- analyze는 s2 단계를 새 프로세스(-I -B)로 돌린다. 시험마다 코드 폴더(s2)에 아무것도 안 생겼는지 본다.
- s2lib는 불러올 때 작업 폴더(LV_S2_HOME, 없으면 코드 폴더) 아래 빈 HOME 폴더를 만든다. analyze는 git 환경(GENV)을 쓰려고 이
  프로세스에서 s2lib를 처음 쓸 때 불러온다. 코드 폴더에 그 폴더가 생기지 않게 setUpModule에서 임시 폴더를 작업 폴더로 두고 먼저
  불러 둔다.
- 남은 공간(analyze._disk_free)은 시험마다 넉넉한 값(PLENTY_FREE)으로 바꾼다(plenty_of_disk). 디스크 여유 시험만 그 안에서 다시
  바꾼다. 그래서 이 컴퓨터의 남은 공간이 DISK_FLOOR(2GiB) 밑이어도 시험 결과가 같다.
"""
import datetime
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import uuid
from unittest import mock

from s2fixture import write_mini_defs
from test_s2_port import CODE, OTHER_EMAIL, OWN_EMAIL, base_env, code_tree, git_run

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CODE)                                          # s2lib(setUpModule)
sys.path.insert(0, os.path.realpath(os.path.join(HERE, "..")))   # analyze

import analyze  # noqa: E402

GITHUB_ENV = ("LV_GITHUB_API", "LV_GITHUB_TOKEN", "LV_GITHUB_OFFLINE")
OWNED = "/users/tester/repos?type=owner&sort=pushed&per_page=100"
SEARCH = "/search/commits?q=author%3Atester%20is%3Apublic&sort=committer-date&order=desc&per_page=100"
PR_SEARCH = "/search/issues?q=author%3Atester%20is%3Apublic%20is%3Apr&sort=created&order=desc&per_page=100"
BIG_KB = 400 * 1024 + 1      # GitHub size는 KB. 400MB를 넘음
LABELS = ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"]
NAMES = {"L": "프로그래밍 언어 활용", "O": "운영 배포", "B": "백엔드 개발", "E": "데이터 엔지니어", "D": "데이터베이스",
         "F": "프론트엔드 앱", "A": "AI 기술"}
STAGES = ["레포 찾기", "레포 받기", "색인", "규칙 적용", "계산"]
RATE_MESSAGE = r"^GitHub 호출 한도에 걸렸습니다\(\d+분 뒤 다시 시도\)$"
PLENTY_FREE = 10 ** 15       # 디스크 여유를 보는 시험이 아닐 때의 남은 공간(1PB)


def plenty_of_disk(test, module=analyze):
    """그 시험이 끝날 때까지 module(analyze)._disk_free가 PLENTY_FREE를 돌려주게 한다(받기 전 점검·받기와 색인 중 감시).
    디스크 여유를 보는 시험은 그 안에서 다시 바꾼다. 자식 프로세스(진짜 작업자 등)에는 닿지 않는다."""
    patcher = mock.patch.object(module, "_disk_free", lambda path: PLENTY_FREE)
    patcher.start()
    test.addCleanup(patcher.stop)


# 내 커밋 3개(noreply 이메일), 2026-01-03·06·09. 커밋 3(1단계)·바꾼 줄 2+4+2=8(1단계)·기간 7일(2단계) → Python LV (1+1+2)/3 = 1.3
PY_COMMITS = [
    (OWN_EMAIL, "add add", {"app.py": "def add(a, b):\n    return a + b\n"}),
    (OWN_EMAIL, "add sub", {"app.py": "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n"}),
    (OWN_EMAIL, "add util", {"util.py": "X = 1\nY = 2\n"}),
]
# Go LV도 1.3(커밋 3·줄 3+3+3=9·기간 7일). 제목은 PY_COMMITS와 겹치지 않게 둔다: 2단계는 같은 날짜·제목의 내 커밋을 레포가
# 달라도 사본으로 보고 한 번만 센다(cat_prog_deploy).
GO_COMMITS = [
    (OWN_EMAIL, "add go main", {"main.go": "package main\n\nfunc main() {}\n"}),
    (OWN_EMAIL, "print one", {"main.go": "package main\n\nfunc main() {\n\tprintln(1)\n}\n"}),
    (OWN_EMAIL, "add go util", {"util.go": "package main\n\nvar X = 1\n"}),
]


def lines10(**changed):
    """L1~L10 열 줄. changed = {"l2": "바꾼 줄", ...}"""
    rows = ["L%d" % n for n in range(1, 11)]
    for key, value in changed.items():
        rows[int(key[1:]) - 1] = value
    return "".join(row + "\n" for row in rows)


# 남이 q.py를 고친 뒤 고치면서 p.py로 옮겼고(내용이 달라 이름 바꿈을 트리만으로는 못 찾음), 내가 p.py를 고쳤다.
# 큰 레포(부분 받기)에서는 blame이 받지 않은 q.py의 첫 판을 읽다가 실패한다(test_s2_partial의 EDITED_RENAME).
EDITED_RENAME = [
    (OTHER_EMAIL, "add q", {"q.py": lines10()}),
    (OTHER_EMAIL, "edit q", {"q.py": lines10(l9="o9")}),
    (OTHER_EMAIL, "move q to p with edits", {"q.py": None, "p.py": lines10(l9="o9", l10="o10")}),
    (OWN_EMAIL, "mine p", {"p.py": lines10(l5="mine", l9="o9", l10="o10")}),
]

# run_step 시험용 자식 스크립트: 받은 환경 일부와 실행 방식(-I·-B)을 <LV_S2_HOME>/<스크립트 이름>.json에 쓴다(값은 시험용 가짜).
PROBE_ENV = r"""
import json, os, sys
keys = ("LV_GITHUB_TOKEN", "GH_TOKEN", "ANTHROPIC_API_KEY", "LV_GITHUB_API", "LV_S2_HOME", "GIT_NO_LAZY_FETCH")
out = {k: os.environ.get(k) for k in keys}
out["isolated"] = sys.flags.isolated
out["no_bytecode"] = sys.dont_write_bytecode
with open(os.path.join(os.environ["LV_S2_HOME"], os.path.basename(sys.argv[0]) + ".json"), "w") as f:
    json.dump(out, f)
"""

def slow_git(pids):
    """가짜 git(sh): 손주 프로세스(60초 잠)를 띄우고 자기와 손주 번호를 pids 파일에 남긴 뒤 60초 잔다. 디스크 감시가 묶음 전체를
    끝내야 한다(os.killpg). 받은 레포의 코드가 아니라 이 시험이 만든 껍데기다."""
    return ('#!/bin/sh\nsleep 60 &\nprintf "%%s %%s\\n" "$$" "$!" > "%s"\nexec sleep 60\n' % pids)


def kill_group(pids):
    """slow_git이 남긴 번호의 프로세스 묶음을 끝낸다(시험이 실패해 남은 것을 치움)."""
    try:
        with open(pids, encoding="utf-8") as f:
            numbers = [int(n) for n in f.read().split()]
    except (OSError, ValueError):
        return
    for n in numbers:
        for kill in (os.killpg, os.kill):
            try:
                kill(n, 9)
            except (ProcessLookupError, PermissionError):
                pass


def gone(pid, wait=10):
    """pid 프로세스가 wait초 안에 없어지면 참."""
    end = time.time() + wait
    while time.time() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


# 손주 프로세스(60초 잠)를 띄우고 그 번호를 남긴 뒤 자기도 잔다. 시간을 넘기면 묶음 전체가 끝나야 한다.
PROBE_SLOW = r"""
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
with open(os.path.join(os.environ["LV_S2_HOME"], "grandchild.pid"), "w") as f:
    f.write(str(child.pid))
time.sleep(60)
"""

def setUpModule():
    home = tempfile.mkdtemp(prefix="lv-analyze-s2lib-")
    unittest.addModuleCleanup(shutil.rmtree, home, True)   # 불러오기가 실패해도 지운다
    saved = os.environ.get("LV_S2_HOME")
    os.environ["LV_S2_HOME"] = home
    try:
        import s2lib  # noqa: F401  analyze가 쓰는 s2lib를 임시 작업 폴더로 먼저 불러 둔다(머리 설명)
    finally:
        if saved is None:
            os.environ.pop("LV_S2_HOME", None)
        else:
            os.environ["LV_S2_HOME"] = saved


def new_job(**extra):
    job = {"id": str(uuid.uuid4()), "namespace": "staging", "subjectId": "user-1", "login": "tester",
           "input": "https://github.com/tester", "status": "running", "createdAt": "2026-11-28T00:00:00Z"}
    job.update(extra)
    return job


def repo_obj(full, pushed, size=10, fork=False, private=False, branch="main"):
    """GitHub 레포 정보(목록·repos/{full} 응답에서 analyze가 읽는 칸)."""
    return {"full_name": full, "fork": fork, "private": private, "size": size, "default_branch": branch,
            "pushed_at": pushed, "owner": {"login": full.split("/")[0]}}


def index_commits(full, branch="main"):
    """색인(s2_index)이 내 커밋 SHA를 받는 요청."""
    return "/repos/%s/commits?author=tester&sha=%s&per_page=100" % (full, branch)


def pulls(full):
    return "/repos/%s/pulls?state=all&per_page=100" % full


def rate_limited():
    return 403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0",
                                                         "X-RateLimit-Reset": str(int(time.time()) + 150)}


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_level(v):
    return type(v) in (int, float) and 0 <= v <= 5


class FakeAPI:
    """127.0.0.1 빈 포트의 가짜 GitHub API. routes[요청 대상] = (상태, 본문, 헤더) 또는 그 셋을 돌려주는 함수. 없는 대상은 404."""

    def __init__(self):
        self.routes = {}
        self.seen = []
        self.release = threading.Event()   # block()으로 막은 응답을 푼다(닫을 때)
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                target = self.requestline.split()[1]  # 받은 그대로(퍼센트 인코딩 포함)
                owner.seen.append(target)
                route = owner.routes.get(target)
                if route is None:
                    status, body, headers = 404, {"message": "Not Found"}, {}
                else:
                    status, body, headers = route() if callable(route) else route
                raw = json.dumps(body).encode("utf-8")
                try:
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # 묻던 쪽이 먼저 끝남(시간 상한 시험)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def block(self):
        """응답을 release가 풀릴 때까지(최대 60초) 미루는 경로."""
        def route():
            self.release.wait(60)
            return 200, [], {}
        return route

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


class LocalClone:
    """analyze의 clone_fn 자리: full_name에 맞는 합성 원격을 git clone --no-checkout으로 받는다. 없는 이름은 받지 못함(False).
    부른 차례를 (full_name, big, timeout)으로 남긴다. delay초 기다린 뒤 받는다(받는 데 걸린 시간 흉내)."""

    def __init__(self, srcs, env, delay=0):
        self.srcs, self.env, self.delay, self.calls = srcs, env, delay, []

    def __call__(self, full_name, dest, big, timeout):
        self.calls.append((full_name, big, timeout))
        time.sleep(self.delay)
        src = self.srcs.get(full_name)
        if src is None:
            return False
        git_run(["clone", "-q", "--no-checkout", src, dest], self.env)
        return True


class Runner:
    """진짜 analyze.clone()의 runner 자리: 받은 (argv, env, timeout)을 남기고, 주소(https://github.com/...)를 합성 원격(file://)으로
    바꿔 argv와 같은 --filter로 받는다(네트워크 없음). drop_after의 원격은 받은 뒤 지운다(뒤의 받기가 실패하게)."""

    def __init__(self, srcs, drop_after=()):
        self.srcs, self.drop_after, self.calls = srcs, set(drop_after), []

    def __call__(self, argv, env, timeout):
        self.calls.append((argv, env, timeout))
        url, dest = argv[-2], argv[-1]
        full = url[len("https://github.com/"):-len(".git")]
        flt = [a for a in argv if a.startswith("--filter=")]
        git_run(["clone", "-q", "--no-checkout", "--no-tags", *flt, "file://" + self.srcs[full], dest], env)
        if full in self.drop_after:
            shutil.rmtree(self.srcs[full])
        return 0, "", ""


class Progress:
    """progress 기록. hooks = {단계 이름: 함수}: 그 단계를 처음 받을 때 한 번 부른다(작업 폴더가 남아 있을 때 중간 파일을 본다)."""

    def __init__(self, hooks=None):
        self.calls, self.times, self.hooks = [], [], dict(hooks or {})

    def __call__(self, stage, done, total):
        self.calls.append((stage, done, total))
        self.times.append(time.monotonic())
        hook = self.hooks.pop(stage, None)
        if hook:
            hook()

    def stages(self):
        out = []
        for stage, _, _ in self.calls:
            if not out or out[-1] != stage:
                out.append(stage)
        return out

    def last(self, stage):
        return [(d, t) for s, d, t in self.calls if s == stage][-1]


class Clock:
    """analyze가 보는 시계(analyze.time 자리). time()은 실제 시각 + skew다. 시험이 skew를 늘려 단계가 제 몫을 다 쓴 것처럼 만든다
    (실제로 기다리지 않고 마감 가까이로 간다). monotonic()(자식 프로세스 기다리기)은 실제 그대로다."""

    def __init__(self):
        self.skew = 0.0

    def time(self):
        return time.time() + self.skew

    def monotonic(self):
        return time.monotonic()

    def use_up(self, start, timeout):
        """start에 시작한 단계가 timeout초를 다 쓰고 끝난 시각으로 시계를 옮긴다."""
        self.skew += start + timeout - self.time()


def cut_in_half(path):
    """파일을 반만 남긴다(쓰던 중에 끝난 JSON 파일)."""
    with open(path, "r+", encoding="utf-8") as f:
        f.truncate(len(f.read()) // 2)


def s2_module_of():
    """s2_final.MODULE_OF(vars 키 → 그 파일을 쓰는 추출기)를 불러오지 않고 읽는다(불러오면 s2lib가 작업 폴더를 정한다)."""
    import ast
    with open(os.path.join(CODE, "s2_final.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    (value,) = [n.value for n in tree.body if isinstance(n, ast.Assign) and [getattr(t, "id", None) for t in n.targets] == ["MODULE_OF"]]
    return ast.literal_eval(value)


class AnalyzeTest(unittest.TestCase):
    def setUp(self):
        plenty_of_disk(self)   # 디스크 여유 시험은 그 안에서 _disk_free를 다시 바꾼다
        saved = {k: os.environ.get(k) for k in GITHUB_ENV}
        for k in GITHUB_ENV:
            os.environ.pop(k, None)
        self.addCleanup(self._restore_env, saved)
        self.tmp = tempfile.mkdtemp(prefix="lv-analyze-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.api = FakeAPI()
        self.addCleanup(self.api.close)
        os.environ["LV_GITHUB_API"] = self.api.base
        self.work = os.path.join(self.tmp, "work")
        githome = os.path.join(self.tmp, "githome")
        os.makedirs(githome)
        self.genv = base_env(HOME=githome, XDG_CONFIG_HOME=githome, GIT_CONFIG_NOSYSTEM="1",
                             GIT_AUTHOR_NAME="Tester", GIT_COMMITTER_NAME="Tester", GIT_COMMITTER_EMAIL="committer@example.com")
        before = code_tree()
        self.addCleanup(lambda: self.assertEqual(code_tree(), before, "s2 코드 폴더에 파일이 생기면 안 된다"))

    @staticmethod
    def _restore_env(saved):
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # ---------------- 준비
    def make_src(self, name, commits, branches=(), partial_ok=False):
        """tmp/src/<name>에 합성 원격(main)을 만든다. commits = [(이메일, 제목, {경로: 내용 또는 None(지움)})],
        i번째 커밋은 2026-01-<3i>. branches: main 끝에서 만들 브랜치. partial_ok: 부분 clone과 blob id 받기를 허락한다."""
        src = os.path.join(self.tmp, "src", name)
        git_run(["init", "-q", src], self.genv)
        git_run(["-C", src, "symbolic-ref", "HEAD", "refs/heads/main"], self.genv)
        if partial_ok:
            git_run(["-C", src, "config", "uploadpack.allowFilter", "true"], self.genv)
            git_run(["-C", src, "config", "uploadpack.allowAnySHA1InWant", "true"], self.genv)
        for i, (email, subject, files) in enumerate(commits, 1):
            for path, text in files.items():
                full = os.path.join(src, path)
                if text is None:
                    os.remove(full)
                    continue
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write(text)
            when = "2026-01-%02dT10:00:00+09:00" % (3 * i)
            git_run(["-C", src, "add", "-A"], self.genv)
            git_run(["-C", src, "-c", "commit.gpgsign=false", "commit", "-q", "-m", subject],
                    dict(self.genv, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))
        for b in branches:
            git_run(["-C", src, "branch", b], self.genv)
        return src

    def user(self, asked="tester", login="tester", kind="User"):
        self.api.routes["/users/" + asked] = (200, {"login": login, "type": kind}, {})

        for path in (SEARCH, PR_SEARCH):
            self.api.routes[path] = (200, {"total_count": 0, "incomplete_results": False, "items": []}, {})

    def owned(self, repos):
        self.api.routes[OWNED] = (200, repos, {})

    def search(self, repos):
        """커밋 검색 결과(레포마다 커밋 하나)와 그 레포 정보(repos/{full})."""
        items = [{"sha": "b" * 40, "repository": {k: r[k] for k in ("full_name", "fork", "private", "owner")}} for r in repos]
        self.api.routes[SEARCH] = (200, {"total_count": len(items), "incomplete_results": False, "items": items}, {})
        for r in repos:
            self.api.routes["/repos/" + r["full_name"]] = (200, r, {})

    def account(self, names):
        """계정 tester가 본인 소유 레포 names(앞일수록 최근에 push)를 가짐. -> 레포 정보 목록"""
        repos = [repo_obj(n, "2026-02-%02dT00:00:00Z" % (28 - i)) for i, n in enumerate(names)]
        self.user()
        self.owned(repos)
        return repos

    def run_analyze(self, job, clone_fn, seconds=1200, progress=None):
        return analyze.analyze(job, self.work, time.time() + seconds, progress or Progress(), clone_fn=clone_fn,
                               defs_path=write_mini_defs(self.tmp))

    def home(self, job):
        return os.path.join(self.work, job["id"])

    # ---------------- 확인
    def check_profile(self, p, job, login="tester"):
        """CONTRACT.md의 profile 2판 모양 그대로인지(웹 readProfile이 받는 모양). 칸 이름·종류·범위를 모두 본다."""
        self.assertEqual(set(p) - {"memberEvidence"}, {"schema", "method", "labels", "namespace", "subjectId", "login", "jobId",
                                  "analyzedAt", "repos", "categories", "dictVersion", "phase2", "usedTechs", "detectable",
                                  "aiTool"})
        self.assertEqual((p["schema"], p["method"], p["labels"]), ("lv-stat-profile/2", "lv-stat-s2-20261128", LABELS))
        self.assertIsInstance(p["dictVersion"], str)
        self.assertIn(p["phase2"], ("done", "running", "cut", "skipped"))
        self.assertIsInstance(p["usedTechs"], list)
        self.assertTrue(all(isinstance(n, str) for n in p["usedTechs"]), p["usedTechs"])
        self.assertIsInstance(p["detectable"], dict)
        for code, names in p["detectable"].items():
            self.assertIn(code, NAMES)
            self.assertTrue(isinstance(names, list) and all(isinstance(n, str) for n in names), (code, names))
        ai = p["aiTool"]
        self.assertEqual(set(ai), {"prStage", "trace"})
        self.assertIs(type(ai["prStage"]), int)
        self.assertTrue(0 <= ai["prStage"] <= 5, ai)
        self.assertTrue(ai["trace"] is None or type(ai["trace"]) is bool, ai)   # 확인하지 못했으면 null(약속 C3)
        self.assertEqual((p["namespace"], p["subjectId"], p["login"], p["jobId"]),
                         (job["namespace"], job["subjectId"], login, job["id"]))
        when = datetime.datetime.fromisoformat(p["analyzedAt"].replace("Z", "+00:00"))
        self.assertIsNotNone(when.tzinfo)
        repos = p["repos"]
        self.assertEqual(set(repos), {"found", "analyzed", "failed", "notes"})
        for k in ("found", "analyzed", "failed"):
            self.assertIs(type(repos[k]), int, k)
            self.assertGreaterEqual(repos[k], 0, k)
        self.assertIsInstance(repos["notes"], list)
        self.assertTrue(all(isinstance(n, str) for n in repos["notes"]), repos["notes"])
        cats = p["categories"]
        self.assertEqual(set(cats), set(NAMES))
        for code, c in cats.items():
            maps = ("byTech", "byKind", "byBranch") + (() if code == "L" else ("byLanguage",))
            want = ({"name", "lv", "unknown", "variables", *maps} | ({"languages", "best"} if code == "L" else set())
                    | ({"note"} if code == "B" else set()))
            self.assertEqual(set(c), want, code)
            self.assertEqual(c["name"], NAMES[code])
            self.assertTrue(c["lv"] is None or is_level(c["lv"]), (code, c["lv"]))
            self.assertIs(type(c["unknown"]), int, code)
            self.assertGreaterEqual(c["unknown"], 0, code)
            self.assertIsInstance(c["variables"], dict, code)
            for vid, cell in c["variables"].items():     # 변수 하나 = {value: 수|null, stage: 0~5 정수|null, unknown: 참·거짓}
                self.assertIsInstance(vid, str)
                self.assertEqual(set(cell), {"value", "stage", "unknown"}, (code, vid))
                self.assertTrue(cell["value"] is None or type(cell["value"]) in (int, float), (code, vid, cell))
                self.assertTrue(cell["stage"] is None or (type(cell["stage"]) is int and 0 <= cell["stage"] <= 5),
                                (code, vid, cell))
                self.assertIs(type(cell["unknown"]), bool, (code, vid))
            for field in maps:                           # 묶음 하나 = {lv: 0~5|null, unknown: 0 이상 정수, repos: 0 이상 정수}
                self.assertIsInstance(c[field], dict, (code, field))
                for name, e in c[field].items():
                    self.assertIsInstance(name, str)
                    self.assertEqual(set(e), {"lv", "unknown", "repos"}, (code, field, name))
                    self.assertTrue(e["lv"] is None or is_level(e["lv"]), (code, field, name, e))
                    for k in ("unknown", "repos"):
                        self.assertIs(type(e[k]), int, (code, field, name, k))
                        self.assertGreaterEqual(e[k], 0, (code, field, name, k))
        langs = cats["L"]["languages"]
        self.assertIsInstance(langs, dict)
        self.assertTrue(all(isinstance(k, str) and is_level(v) for k, v in langs.items()), langs)
        if langs:
            self.assertIn(cats["L"]["best"], langs)
        else:
            self.assertIsNone(cats["L"]["best"])
        self.assertIsInstance(cats["B"]["note"], str)
        json.dumps(p, allow_nan=False)  # JSON으로 쓸 수 있다

    # ---------------- 레포 찾기
    def test_discover_filters_and_orders(self):
        self.user(asked="Tester", login="tester")  # 정식 login은 응답의 login
        mine = repo_obj("tester/app", "2026-03-01T00:00:00Z")
        fork = repo_obj("tester/forked", "2026-03-05T00:00:00Z", fork=True)
        private = repo_obj("tester/secret", "2026-03-06T00:00:00Z", private=True)
        self.owned([mine, fork, private])
        other = repo_obj("someone/lib", "2026-03-03T00:00:00Z")
        other_fork = repo_obj("someone/forklib", "2026-03-04T00:00:00Z", fork=True)
        self.search([other, other_fork])
        notes = []
        login, repos = analyze.discover("Tester", notes)
        self.assertEqual(login, "tester")
        self.assertEqual([(r["full_name"], r["owned"]) for r in repos],
                         [("tester/forked", True), ("someone/forklib", False), ("someone/lib", False), ("tester/app", True)])
        self.assertEqual(notes, [])

    def test_discover_keeps_owned_when_only_develop_has_my_work(self):
        self.user()
        project = repo_obj("tester/branch-work", "2026-03-01T00:00:00Z")
        self.owned([project])
        self.api.routes[index_commits("tester/branch-work")] = (200, [], {})
        self.api.routes[index_commits("tester/branch-work", "develop")] = (200, [{"sha": "a" * 40}], {})
        _, repos = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in repos], ["tester/branch-work"])

    def test_discover_org_rejected(self):
        self.user(asked="acme", login="acme", kind="Organization")
        with self.assertRaises(analyze.UserError) as cm:
            analyze.discover("acme", [])
        self.assertEqual(str(cm.exception), "개인 GitHub 계정 주소를 넣어 주세요(조직 계정은 분석하지 않습니다).")
        self.assertEqual(self.api.seen, ["/users/acme"])

    def test_discover_missing_user(self):
        with self.assertRaises(analyze.UserError) as cm:
            analyze.discover("ghost", [])
        self.assertEqual(str(cm.exception), "GitHub 계정을 찾을 수 없습니다. 주소를 확인해 주세요.")
        self.assertEqual(self.api.seen, ["/users/ghost"])

    def test_discover_keeps_all_45_owned_repositories(self):
        self.user()
        start = datetime.datetime(2026, 1, 1)
        repos = [repo_obj("tester/r%02d" % i, (start + datetime.timedelta(hours=i)).isoformat())
                 for i in range(45)]
        self.owned(repos)
        notes = []
        _, got = analyze.discover("tester", notes)
        self.assertEqual([r["full_name"] for r in got], [r["full_name"] for r in reversed(repos)])
        self.assertEqual(notes, [])

    def test_discover_reads_four_pages_of_each_source(self):
        self.user()
        own = [repo_obj("tester/o%d" % n, None) for n in range(4)]
        others = [repo_obj("someone/s%d" % n, None) for n in range(4)]
        self.search(others)
        for first, bodies in ((OWNED, [[r] for r in own]),
                              (SEARCH, [dict(total_count=4, incomplete_results=False,
                                             items=[{"sha": "b" * 40, "repository": r}]) for r in others])):
            for n, body in enumerate(bodies, 1):
                target = first if n == 1 else "%s&page=%d" % (first, n)
                headers = {"Link": '<%s&page=%d>; rel="next"' % (first, n + 1)} if n < 4 else {}
                self.api.routes[target] = (200, body, headers)
        _, got = analyze.discover("tester", [])
        self.assertCountEqual([r["full_name"] for r in got], [r["full_name"] for r in own + others])

    @mock.patch.object(analyze.G, "_sleep", lambda _: None)
    def test_discover_rejects_incomplete_or_unavailable_pages(self):
        self.user()
        self.owned([])
        repo = repo_obj("someone/lib", None)
        self.api.routes["/repos/someone/lib"] = (200, repo, {})
        item = {"sha": "b" * 40, "repository": repo}
        for path, response in [
                (SEARCH, (200, dict(total_count=1, incomplete_results=True, items=[item]), {})),
                (SEARCH, (200, dict(total_count=2, incomplete_results=False, items=[item]), {})),
                (SEARCH, (200, dict(total_count=2, incomplete_results=False, items=[item, item]), {})),
                (PR_SEARCH, (404, {}, {})),
                (OWNED, (200, [], {"Link": '</missing>; rel="next"'})),
                (OWNED, (200, [], {"Link": '<https://outside.invalid/x>; rel="next"'})),
                (OWNED, (200, [], {"Link": '<%s>; rel="next"' % OWNED}))]:
            with self.subTest(path=path, response=response), mock.patch.dict(self.api.routes, {path: response}):
                with self.assertRaises(analyze.UserError):
                    analyze.discover("tester", [])

    def test_discover_search_rate_limits_and_metadata_failures_stop_the_job(self):
        self.user()
        self.owned([repo_obj("tester/app", None)])
        self.search([repo_obj("someone/lib", None)])
        for path, response, error in [
                (SEARCH, rate_limited(), analyze.G.RateLimited),
                ("/repos/someone/lib", (403, {}, {"Retry-After": "60"}), analyze.G.RateLimited),
                ("/repos/someone/lib", (404, {}, {}), analyze.UserError)]:
            with self.subTest(path=path), mock.patch.dict(self.api.routes, {path: response}):
                with self.assertRaises(error):
                    analyze.discover("tester", [])

    def test_discover_uses_known_owned_total_to_detect_a_missing_repository(self):
        self.user()
        self.api.routes["/users/tester"] = (200, {"login": "tester", "type": "User", "public_repos": 2}, {})
        self.owned([repo_obj("tester/one", None)])
        with self.assertRaises(analyze.UserError):
            analyze.discover("tester", [])

    def test_discover_collects_unmerged_authored_pr_head_and_base(self):
        self.user()
        self.owned([])
        base, head = repo_obj("group/product", None), repo_obj("other/proposed", None, fork=True)
        url = self.api.base + "/repos/group/product/pulls/17"
        pr = {"id": 7, "pull_request": {"url": url}}
        self.api.routes[PR_SEARCH] = (200, dict(total_count=1, incomplete_results=False, items=[pr]), {})
        self.api.routes["/repos/group/product/pulls/17"] = (200, {"base": {"repo": base}, "head": {"repo": head}}, {})
        _, repos = analyze.discover("tester", [])
        self.assertCountEqual([r["full_name"] for r in repos], ["group/product", "other/proposed"])
        head.update(private=True)
        _, repos = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in repos], ["group/product"])

    def test_discover_rejects_conflicting_public_repository_identities(self):
        self.user()
        original = dict(repo_obj("tester/first", None), id=71)
        self.owned([original])
        pr = {"id": 7, "pull_request": {"url": self.api.base + "/repos/tester/first/pulls/17"}}
        self.api.routes[PR_SEARCH] = (200, dict(total_count=1, incomplete_results=False, items=[pr]), {})
        for changed in (dict(original, id=72), dict(original, full_name="tester/renamed")):
            with self.subTest(changed=changed):
                self.api.routes["/repos/tester/first/pulls/17"] = (200, {"base": {"repo": changed}, "head": {"repo": None}}, {})
                with self.assertRaises(analyze.UserError):
                    analyze.discover("tester", [])

    def test_discover_rejects_missing_pr_base_but_allows_deleted_head(self):
        self.user()
        self.owned([])
        base = repo_obj("group/base", None)
        detail = {"base": {"repo": base}, "head": {"repo": None}}
        self.api.routes["/repos/group/base/pulls/17"] = (200, detail, {})
        pr = {"id": 7, "pull_request": {"url": self.api.base + "/repos/group/base/pulls/17"}}
        self.api.routes[PR_SEARCH] = (200, dict(total_count=1, incomplete_results=False, items=[pr]), {})
        _, found = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in found], ["group/base"])
        detail["base"]["repo"] = None
        with self.assertRaises(analyze.UserError):
            analyze.discover("tester", [])

    def test_discover_splits_over_1000_prs_by_creation_and_keeps_both_sides(self):
        self.user()
        self.owned([])
        stamps = ["2010-01-01T00:00:00Z", "2010-01-01T00:00:01Z"]
        def page(n, items, following=None):
            return (200, dict(total_count=n, incomplete_results=False, items=items),
                    {"Link": '<%s>; rel="next"' % following} if following else {})
        for side, count in enumerate((500, 501)):
            path = "/repos/group/base%d/pulls/1" % side
            base, head = repo_obj("group/base%d" % side, None), repo_obj("fork/head%d" % side, None)
            self.api.routes[path] = (200, {"base": {"repo": base}, "head": {"repo": head}}, {})
            items = [dict(id=side * 500 + i, created_at=stamps[side], pull_request={"url": self.api.base + path})
                     for i in range(1, count + 1)]
            if side:
                self.api.routes[PR_SEARCH] = page(1001, items[:100])
            else:
                self.api.routes[PR_SEARCH.replace("desc&per_page=100", "asc&per_page=1")] = page(1001, items[:1])
            window = urllib.parse.quote(" created:" + stamps[side] + ".." + stamps[side], safe="")
            first = PR_SEARCH.replace("&sort=", window + "&sort=")
            for offset in range(0, count, 100):
                num = offset // 100 + 1
                current = first if num == 1 else first + "&page=%d" % num
                following = first + "&page=%d" % (num + 1) if offset + 100 < count else None
                self.api.routes[current] = page(count, items[offset:offset+100], following)
        _, repos = analyze.discover("tester", [])
        self.assertCountEqual([r["full_name"] for r in repos], ["group/base0", "group/base1", "fork/head0", "fork/head1"])

    def test_discover_splits_over_1000_commits_and_checks_children(self):
        self.user()
        self.owned([])
        first = "2010-01-01T00:00:00Z"
        last = "2010-01-01T00:00:01Z"
        repos = [repo_obj("other/old", None), repo_obj("other/new", None)]
        self.search(repos)

        def commits(ts, n, r):
            return [{"sha": "%040x" % i, "commit": {"committer": {"date": ts}}, "repository": r} for i in range(n)]

        def page(total, items, nxt=None):
            return (200, dict(total_count=total, incomplete_results=False, items=items),
                    {"Link": '<%s>; rel="next"' % nxt} if nxt else {})

        oldest = SEARCH.replace("order=desc&per_page=100", "order=asc&per_page=1")
        self.api.routes[oldest] = page(1001, commits(first, 1, repos[0]))
        self.api.routes[SEARCH] = page(1001, commits(last, 100, repos[1]))
        for stamp, count, repo in ((first, 500, repos[0]), (last, 501, repos[1])):
            term = urllib.parse.quote(" committer-date:" + stamp + ".." + stamp, safe="")
            path = SEARCH.replace("&sort=", term + "&sort=")
            items = commits(stamp, count, repo)
            for offset in range(0, count, 100):
                n = offset // 100 + 1
                target = path if n == 1 else path + "&page=%d" % n
                nxt = path + "&page=%d" % (n + 1) if offset + 100 < count else None
                self.api.routes[target] = page(count, items[offset:offset + 100], nxt)
        _, found = analyze.discover("tester", [])
        self.assertCountEqual([r["full_name"] for r in found], ["other/old", "other/new"])

        self.api.routes[oldest] = page(1001, commits(last, 1, repos[1]))
        with self.assertRaises(analyze.UserError):
            analyze.discover("tester", [])

    def test_search_result_renamed_to_a_known_repo_is_counted_once(self):
        # 커밋 검색이 옛 이름을 줄 수 있다. repos/{옛 이름}은 지금 이름의 정보를 준다. 이미 찾은 레포면 다시 넣지 않는다.
        self.user()
        app, lib = repo_obj("tester/app", "2026-03-01T00:00:00Z"), repo_obj("someone/lib", "2026-03-02T00:00:00Z")
        self.owned([app])
        items = [{"sha": "b" * 40, "repository": {"full_name": f, "fork": False, "private": False,
                                                    "owner": {"login": f.split("/")[0]}}}
                 for f in ("olduser/app", "someone/lib", "someone/old-lib")]
        self.api.routes[SEARCH] = (200, {"total_count": 3, "incomplete_results": False, "items": items}, {})
        self.api.routes["/repos/olduser/app"] = (200, app, {})
        self.api.routes["/repos/someone/lib"] = (200, lib, {})
        self.api.routes["/repos/someone/old-lib"] = (200, lib, {})
        _, repos = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in repos], ["someone/lib", "tester/app"])
        self.assertEqual({r["full_name"]: r["owned"] for r in repos}, {"someone/lib": False, "tester/app": True})
        # 옛 이름이 먼저 와도(someone/old-lib → someone/lib → olduser/app) 한 번만: 옛 이름으로 넣은 레포는 정식 이름도 찾은 이름이다
        self.api.routes[SEARCH] = (200, {"total_count": 3, "incomplete_results": False, "items": items[::-1]}, {})
        _, repos = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in repos], ["someone/lib", "tester/app"])

    def test_discover_uses_stable_repository_id_after_name_reuse(self):
        self.user()
        self.owned([])
        old = dict(repo_obj("other/old-name", None), id=78)
        renamed = dict(old, full_name="group/new-name")
        replacement = dict(old, id=79)
        self.search([old])
        self.api.routes[SEARCH] = (200, dict(total_count=1, incomplete_results=False,
                                              items=[{"sha": "a" * 40, "repository": old}]), {})
        self.api.routes["/repos/other/old-name"] = (200, replacement, {})
        self.api.routes["/repositories?since=77"] = (200, [renamed], {})
        self.api.routes["/repos/group/new-name"] = (200, renamed, {})
        _, projects = analyze.discover("tester", [])
        self.assertEqual([(r["full_name"], r["repoId"]) for r in projects], [("group/new-name", 78)])

    def test_discover_rate_limit_is_raised(self):
        self.user()
        self.owned([])
        for path in ("/users/tester", OWNED, PR_SEARCH):
            with self.subTest(path=path), mock.patch.dict(self.api.routes, {path: rate_limited()}):
                with self.assertRaisesRegex(analyze.G.RateLimited, RATE_MESSAGE):
                    analyze.discover("tester", [])

    # ---------------- 받기
    def test_clone_command_and_env(self):
        calls = []

        def run(argv, env, timeout):
            calls.append((argv, env, timeout))
            os.makedirs(os.path.join(argv[-1], ".git"))   # 받은 것처럼
            return 0, "", ""

        import s2lib
        for big, flt in ((False, "--filter=blob:limit=1m"), (True, "--filter=blob:none")):
            with self.subTest(big=big):
                calls.clear()
                dest = os.path.join(self.tmp, "c-%s" % big)
                self.assertTrue(analyze.clone("tester/demo", dest, big, 30, run=run))
                argv, env, timeout = calls[0]
                self.assertEqual(argv, ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never", "clone",
                                        "--no-checkout", "--no-tags", "--quiet", flt, "https://github.com/tester/demo.git", dest])
                self.assertEqual(timeout, 30)
                self.assertEqual(env, s2lib.GENV)  # 토큰 없는 git 환경(test_s2_port가 GENV에 토큰이 없음을 본다)
                self.assertEqual([k for k in s2lib.SECRET_ENV if k in env], [])
                self.assertIs(os.path.exists(os.path.join(dest, ".git", "lv-partial")), big)

        def fail(argv, env, timeout):
            os.makedirs(os.path.join(argv[-1], ".git"))   # 받다 만 폴더
            return 128, "", "fatal: repository not found"

        def hang(argv, env, timeout):
            os.makedirs(os.path.join(argv[-1], ".git"))   # 받다 만 폴더
            return None, "", ""                          # 시간을 넘김

        with self.subTest("fail"):
            dest = os.path.join(self.tmp, "c-fail")
            with self.assertLogs("analyze", "WARNING"):
                self.assertFalse(analyze.clone("tester/demo", dest, True, 30, run=fail))
            self.assertFalse(os.path.exists(dest))       # 받다 만 폴더는 지운다(표시도 없음)
        with self.subTest("timeout"):                    # 시간을 넘김: 받기 실패(거짓)가 아니라 CloneTimedOut
            dest = os.path.join(self.tmp, "c-timeout")
            with self.assertLogs("analyze", "WARNING"), self.assertRaises(analyze.CloneTimedOut):
                analyze.clone("tester/demo", dest, True, 30, run=hang)
            self.assertFalse(os.path.exists(dest))       # 받다 만 폴더는 지운다(표시도 없음)

    # ---------------- 단계 실행
    def test_run_step_passes_token_only_to_index(self):
        scripts = os.path.join(self.tmp, "scripts")
        os.makedirs(scripts)
        for name in ("probe.py", "s2_index.py"):
            with open(os.path.join(scripts, name), "w", encoding="utf-8") as f:
                f.write(PROBE_ENV)
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        os.environ["LV_GITHUB_TOKEN"] = "test-token"     # 시험용 가짜 값
        for name in ("probe.py", "s2_index.py"):
            ok, _ = analyze.run_step(os.path.join(scripts, name), os.path.relpath(home), 30)
            self.assertTrue(ok, name)
        probe = read_json(os.path.join(home, "probe.py.json"))
        index = read_json(os.path.join(home, "s2_index.py.json"))
        common = {"GH_TOKEN": None, "ANTHROPIC_API_KEY": None, "LV_S2_HOME": home, "GIT_NO_LAZY_FETCH": "1",
                  "isolated": 1, "no_bytecode": True}  # 작업 폴더는 절대 경로, -I -B로 띄움
        self.assertEqual(probe, dict(common, LV_GITHUB_TOKEN=None, LV_GITHUB_API=None))
        self.assertEqual(index, dict(common, LV_GITHUB_TOKEN="test-token", LV_GITHUB_API=self.api.base))

    def test_run_step_timeout_kills_group(self):
        script = os.path.join(self.tmp, "slow.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(PROBE_SLOW)
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        t = time.time()
        self.assertEqual(analyze.run_step(script, home, 2), (False, analyze.TIMED_OUT))
        self.assertLess(time.time() - t, 20)
        with open(os.path.join(home, "grandchild.pid"), encoding="utf-8") as f:
            pid = int(f.read())
        end = time.time() + 10
        while time.time() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            os.kill(pid, 9)
            self.fail("시간을 넘기면 손주 프로세스까지 끝내야 한다(os.killpg)")

    # ---------------- 분석
    def index_page(self, full, clone):
        tip = git_run(["-C", clone.srcs[full], "rev-parse", "HEAD"], self.genv).strip()
        return index_commits(full, tip)

    def test_full_account_resumes_validated_clones_after_twenty_minutes(self):
        job, clock = new_job(), Clock()
        repos = [dict(full_name="tester/" + key, default_branch="main", owned=True, size=1)
                 for key in ("first", "second", "untouched")]
        local = LocalClone({"tester/first": self.make_src("first", PY_COMMITS),
                            "tester/second": self.make_src("second", GO_COMMITS),
                            "tester/untouched": self.make_src("untouched", [(OTHER_EMAIL, "other", {"other.rb": "puts 1"})])},
                           self.genv)
        for repo in repos:
            for path in (self.index_page(repo["full_name"], local), pulls(repo["full_name"])):
                self.api.routes[path] = (200, [], {})
        attempts = []

        def clone(full, dest, big, timeout):
            attempts.append(full)
            if len(attempts) == 2:
                raise SystemExit(143)
            clock.skew += 1201
            return local(full, dest, big, timeout)
        with mock.patch.object(analyze, "discover", return_value=("tester", repos)) as lookup, mock.patch.object(analyze, "time", clock):
            with self.assertRaises(SystemExit):
                analyze.analyze(job, self.work, None, Progress(), clone_fn=clone)
            self.assertTrue(os.path.isdir(self.home(job)))
            profile = analyze.analyze(job, self.work, None, Progress(), clone_fn=clone)
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(attempts, ["tester/first", "tester/second", "tester/second", "tester/untouched"])
        self.assertEqual(profile["repos"], dict(found=3, analyzed=2, failed=0, notes=[]))
        self.assertEqual(set(profile["categories"]["L"]["languages"]), {"Python", "Go"})

    def test_active_child_can_outlive_idle_timeout_but_stuck_child_stops(self):
        args = [sys.executable, "-I", "-B", "-u", "-c"]
        with mock.patch.object(analyze, "OPERATION_S", 0.6), mock.patch.object(analyze, "POLL_S", 0.05):
            rc, _, _ = analyze._spawn(args + ["import time;\nfor _ in range(8): print(1); time.sleep(.15)"], {}, None)
            self.assertEqual(rc, 0)
            rc, _, _ = analyze._spawn(args + ["import time; time.sleep(5)"], {}, None)
            self.assertIsNone(rc)

    def test_active_quiet_grandchild_survives_until_it_completes(self):
        # git clone과 같이 리더는 기다리고, 손주가 오랫동안 조용히 CPU를 쓴다.
        inner = "import time; end = time.monotonic() + 3.5\nwhile time.monotonic() < end: pass"
        leader = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1]], check=True)"
        with mock.patch.object(analyze, "OPERATION_S", 1.7), mock.patch.object(analyze, "POLL_S", 0.1):
            rc, _, _ = analyze._spawn([sys.executable, "-I", "-B", "-c", leader, inner], {}, None)
        self.assertEqual(rc, 0)

    def test_strict_index_queries_the_cloned_tip_after_the_remote_branch_moves(self):
        full = "tester/replaced"
        src = self.make_src("replaced", [(OTHER_EMAIL, "original", {"owned.py": "x = 1\n"})])
        sha = git_run(["-C", src, "rev-parse", "HEAD"], self.genv).strip()
        local = LocalClone({full: src}, self.genv)
        def clone(*args):
            cloned = local(*args)
            git_run(["-C", src, "-c", "user.email=fixture@example.invalid", "commit", "--amend", "-qm", "replacement"],
                    self.genv)
            return cloned
        self.api.routes[index_commits(full)] = (200, [], {})
        self.api.routes[index_commits(full, sha)] = (200, [{"sha": sha}], {})
        repo = dict(full_name=full, default_branch="main", owned=False, size=1)
        with mock.patch.object(analyze, "discover", return_value=("tester", [repo])):
            profile = analyze.analyze(new_job(), self.work, None, Progress(), clone_fn=clone)
        self.assertEqual(profile['repos']['analyzed'], 1)
        self.assertIn(index_commits(full, sha), self.api.seen)
        self.assertNotIn(index_commits(full), self.api.seen)

    def index_branch_fixture(self, src):
        from pathlib import Path
        import s2_index
        import s2lib
        home, key = Path(self.work), "01-branches"
        clone = str(home / "repos" / key)
        git_run(["clone", "-q", "--no-checkout", src, clone], self.genv)
        entry = dict(dir=clone, key=key, full_name="tester/branches", default_branch="main", has_develop=True)
        with mock.patch.object(s2_index, "api_shas", return_value=[]):
            rec = s2_index.index_repo("P01", "tester", entry, strict=True)
        idx = home / "index" / "P01"
        idx.mkdir(parents=True)
        analyze.lines.write_json(idx / (key + ".json"), rec)
        analyze.lines.write_json(idx / "person.json", dict(pid="P01", login="tester", role=None, level=None, repo_keys=[key]))
        analyze.lines.write_json(home / "people.json", [dict(pid="P01", login="tester", role=None, level=None, repos=[entry])])
        repo = s2lib.Repo("P01", rec)
        return repo, home

    def commit_branch_files(self, src, tip, files):
        from pathlib import Path
        git_run(["-C", src, "checkout", "-q", tip], self.genv)
        for path, body in files.items():
            dest = Path(src, path)
            if body is None:
                dest.unlink()
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(body)
        git_run(["-C", src, "add", "-A"], self.genv)
        git_run(["-C", src, "commit", "-qm", tip], dict(self.genv, GIT_AUTHOR_EMAIL=OWN_EMAIL))

    def test_disjoint_branch_trees_cannot_satisfy_gate_together(self):
        import backend_gate
        from s2fixture import express_api, out_json, run_s2
        src = self.make_src("disjoint", [(OTHER_EMAIL, "base", {"README.md": "fixture"})], branches=("develop",))
        files = express_api(routes=1, schedule=False, queue=False)[0][2]
        self.commit_branch_files(src, "main", files)
        other = "const express = require('express');\n" + "".join("const v%d = %d;\n" % (i, i) for i in range(55))
        self.commit_branch_files(src, "develop", {"helpers.js": other})
        repo, home = self.index_branch_fixture(src)
        self.assertFalse(backend_gate.project_gate(repo)["pass"])
        views = {v.refs[0]["name"]: {f["path"] for f in v.files} for v in repo.snapshots()}
        self.assertEqual(views, {"main": {"README.md", "package.json", "server.js"}, "develop": {"README.md", "helpers.js"}})
        run_s2(str(home), "cat_backend_a.py")
        candidates = [t for t in out_json(str(home), "vars-backend_a.json")["s5_targets"] if t["var"] == "backend.gate"]
        self.assertEqual([(t.get("snapshotRef"), [f["path"] for f in t["material"]["files"]]) for t in candidates],
                         [(repo.refs[1]["ref"], ["helpers.js"])])

    def test_gate_review_uses_eligible_unsupported_stack_tip(self):
        from s2fixture import out_json, run_s2
        src = self.make_src("flask", [(OTHER_EMAIL, "docs", {"README.md": "fixture"})], branches=("develop",))
        code = "from flask import Flask\napp = Flask(__name__)\n" + "".join("v%d = %d\n" % (i, i) for i in range(60))
        self.commit_branch_files(src, "develop", {"app.py": code})
        repo, home = self.index_branch_fixture(src)
        run_s2(str(home), "cat_backend_a.py")
        result = out_json(str(home), "vars-backend_a.json")
        targets = [t for t in result["s5_targets"] if t["var"] == "backend.gate"]
        self.assertEqual([(t["template"], t.get("snapshotRef")) for t in targets],
                         [("gate_other_stack", repo.refs[1]["ref"])])
        self.assertEqual(targets[0]["rule_result"]["my_code_lines"], 62)
        self.assertEqual([f["path"] for f in targets[0]["material"]["files"]], ["app.py"])

    def test_gate_review_prefers_real_database_trace_over_longer_ineligible_tip(self):
        from s2fixture import express_api, out_json, run_s2
        src = self.make_src("review", [(OTHER_EMAIL, "docs", {"README.md": "fixture"})], branches=("develop",))
        main = express_api(routes=116, schedule=False, queue=False)[0][2]
        main["package.json"] = '{"dependencies":{"express":"4"}}'
        main["server.js"] = main["server.js"].replace("await Item.find()", "[]")
        self.commit_branch_files(src, "main", main)
        develop = express_api(routes=60, schedule=False, queue=False)[0][2]
        develop["server.js"] = develop["server.js"].replace("Item.find()", "Item.distinct('name')")
        self.commit_branch_files(src, "develop", develop)
        repo, home = self.index_branch_fixture(src)
        run_s2(str(home), "cat_backend_a.py")
        result = out_json(str(home), "vars-backend_a.json")
        targets = [t for t in result["s5_targets"] if t["var"] == "backend.gate"]
        self.assertEqual([(t["template"], t.get("snapshotRef")) for t in targets], [("gate_db", repo.refs[1]["ref"])])
        self.assertEqual(targets[0]["rule_result"]["my_backend_lines"], 67)
        self.assertTrue(targets[0]["review"]["anchors"])

    def test_renamed_branch_file_counts_only_unique_original_lines(self):
        from s2fixture import out_json, run_s2
        common = "".join("common%d = %d\n" % (i, i) for i in range(4))
        src = self.make_src("renamed", [(OWN_EMAIL, "base", {"old.py": common})], branches=("develop",))
        self.commit_branch_files(src, "develop", {"old.py": None, "renamed.py": common + "added = 1\n"})
        repo, home = self.index_branch_fixture(src)
        run_s2(str(home), "cat_prog_deploy.py")
        prog = out_json(str(home), "vars-prog.json")
        self.assertEqual(prog["stats"]["languages"]["Python"]["lines_remaining"], 5)
        views = list(repo.snapshots())
        self.assertEqual(views[0].line_key("old.py", 2), views[1].line_key("renamed.py", 2))

    def test_backend_cap_reads_confirmed_hit_on_later_tip(self):
        from s2fixture import express_api, out_json, run_s2
        main = express_api(routes=52, schedule=True, queue=False)[0][2]
        src = self.make_src("cap", [(OWN_EMAIL, "base", main)], branches=("develop",))
        changes = express_api(routes=52, schedule=False, queue=True)[0][2]
        changes["server.js"] += "app.post('/items', async (req, res) => { res.json(await Item.find()); });\n"
        changes["Dockerfile"] = "FROM node\nCMD node server.js --reload\n"
        self.commit_branch_files(src, "develop", changes)
        repo, home = self.index_branch_fixture(src)
        run_s2(str(home), "cat_backend_a.py")
        variables = out_json(str(home), "vars-backend_a.json")["variables"]
        with self.subTest("확실한 상한"):
            cap = variables["backend.was.WAS-C1"]
            self.assertEqual(cap["by_repo"], {repo.key: True})
            self.assertEqual(cap["value"], 2)
            self.assertIn("Dockerfile", [i["path"] for i in cap["instances"]])
        with self.subTest("쓰기 API 적용 대상"):
            self.assertEqual(variables["backend.login.SEC2"]["by_repo"][repo.key]["score"], 0)
        with self.subTest("각자 점수를 얻은 두 작업 갈래"):
            jobs = variables["backend.was.WAS4"]
            self.assertEqual(jobs["value"], 1)
            self.assertEqual(jobs["detail_by_repo"][repo.key]["branches"], ["async", "schedule"])

    def test_same_api_migrated_between_frameworks_keeps_actual_source(self):
        from s2fixture import express_api, fastapi_api, out_json, run_s2
        src = self.make_src("migration", [(OTHER_EMAIL, "base", {"README.md": "base"})], branches=("develop",))
        main = express_api(routes=4, schedule=False, queue=False)[0][2]
        main["server.js"] += "".join("const v%d = %d;\n" % (i, i) for i in range(55))
        main["server.js"] += "const level = LOG_LEVEL;\nconst keep = maxFiles;\ncache.set('item', item);\n"
        self.commit_branch_files(src, "main", main)
        develop = fastapi_api()[0][2]
        develop["main.py"] = develop["main.py"].split("@app.get('/items4')", 1)[0] + "".join("v%d = %d\n" % (i, i) for i in range(55))
        self.commit_branch_files(src, "develop", develop)
        repo, home = self.index_branch_fixture(src)
        run_s2(str(home), "cat_backend_b.py")
        result = out_json(str(home), "vars-backend_b.json")
        with self.subTest("두 프레임워크의 동일 라우트"):
            count = result["variables"]["backend.api.API1"]
            self.assertEqual((count["by_repo"][repo.key], count["value"]), (4, 0))
        with self.subTest("로그 설정의 실제 판"):
            log = result["variables"]["backend.log.LOG4"]
            self.assertEqual(log["value"], 1)
            self.assertEqual({(e["path"], e.get("ref")) for e in log["evidence"]}, {("server.js", repo.refs[0]["ref"])})
        with self.subTest("캐시 검토의 실제 판"):
            candidates = [t for t in result["s5_targets"] if t["var"] == "backend.api.API8"]
            self.assertEqual([(t["material"]["files"][0]["path"], t.get("snapshotRef")) for t in candidates],
                             [("server.js", repo.refs[0]["ref"])])

    def test_divergent_branch_blobs_keep_own_lines_and_shared_apis_once(self):
        from pathlib import Path
        from s2fixture import express_api, out_json, run_rules
        files = {"package.json": '{"dependencies":{"react":"18"}}',
                 "src/pages/Home.jsx": "export const common = () => fetch('/api/common');\n",
                 "app.py": "common = 1\n"}
        files.update(express_api(routes=52, schedule=False, queue=False, folder="api")[0][2])
        files["db/schema.sql"] = "CREATE TABLE shared (id INTEGER);\n"
        files["dags/jobs.py"] = "from airflow import DAG\nshared = DAG(dag_id='shared')\n"
        files["model.js"] = "import ollama from 'ollama';\n"
        files[".github/workflows/ship.yml"] = "name: ship\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
        src = self.make_src("branches", [(OWN_EMAIL, "common", files)], branches=("develop",))
        for tip in ("main", "develop"):
            git_run(["-C", src, "checkout", "-q", tip], self.genv)
            for path, new in [("src/pages/Home.jsx", "export const %s = () => fetch('/api/%s');\n" % (tip, tip)),
                              ("app.py", "%s = 1\n" % tip),
                              ("api/server.js", "app.get('/%s', async (req, res) => { res.json(await Item.find()); });\n" % tip),
                              ("db/schema.sql", "CREATE TABLE %s (id INTEGER);\n" % tip),
                              ("dags/jobs.py", "%s = DAG(dag_id='%s')\n" % (tip, tip)),
                              ("model.js", ("export function run() { return ollama.chat({model:'m', messages:[]}); }\n"
                                            if tip == 'main' else "import OpenAI from 'openai';\nconst client = new OpenAI();\n"
                                            "export function run() { return client.embeddings.create({model:'m',input:'a'}); }\n")),
                              (".github/workflows/ship.yml", "      - run: %s\n" % ("kubectl apply -f app.yml" if tip == 'main'
                                                                                     else "aws s3 sync build s3://fixture"))]:
                with open(os.path.join(src, path), "a") as writer:
                    writer.write(new)
            with open(os.path.join(src, "api/server.js"), "a") as writer:
                paging = ".limit(10)" if tip == "develop" else ""
                writer.write("app.get('/paged', async (req, res) => { res.json(await Item.find()%s); });\n" % paging)
            if tip == "develop":
                Path(src, "same.rb").write_text("puts 1\n")
            git_run(["-C", src, "add", "-A"], self.genv)
            git_run(["-C", src, "commit", "-qm", tip], dict(self.genv, GIT_AUTHOR_EMAIL=OWN_EMAIL))
            if tip == "main":
                Path(src, "same.rb").write_text("puts 1\n")
                git_run(["-C", src, "add", "same.rb"], self.genv)
                git_run(["-C", src, "commit", "-qm", "other ruby"], dict(self.genv, GIT_AUTHOR_EMAIL=OTHER_EMAIL))
        repo, home = self.index_branch_fixture(src)
        key = repo.key
        run_rules(str(home))
        pvars = out_json(str(home), "vars-prog.json")
        fe = out_json(str(home), "final-fe.json")["variables"]["api_calls"]
        with self.subTest("언어 활동"):
            self.assertEqual(pvars["variables"]["prog.commits:Python"]["value"], 3)
            self.assertEqual(pvars["stats"]["languages"]["Python"]["lines_remaining"], 7)
        with self.subTest("같은 프로젝트의 API 키"):
            self.assertEqual(fe["value"], 3)
            self.assertEqual(len(fe["keys_by_repo"][key]), 3)
        with self.subTest("두 브랜치의 서버 라우트"):
            backend = out_json(str(home), "vars-backend_b.json")
            self.assertEqual(backend["variables"]["backend.api.API1"]["ratio"]["count"], 55)
            self.assertEqual(backend["variables"]["backend.api.API6"]["by_repo"][key], "1/55")
        with self.subTest("두 브랜치의 데이터베이스 테이블"):
            tables = out_json(str(home), "final-db.json")["variables"]["database.tables"]
            self.assertEqual(tables["value"], 4)  # mongoose 모델 하나와 SQL 테이블 세 개
        with self.subTest("두 브랜치의 DAG"):
            dags = out_json(str(home), "final-de.json")["variables"]["dataeng.dags"]
            self.assertEqual(dags["value"], 3)
        with self.subTest("두 브랜치의 AI 연동"):
            ai = out_json(str(home), "final-ai.json")["variables"]["ai.integrations"]
            self.assertEqual(len(ai["pairs_by_repo"][key]), 2)
        with self.subTest("두 브랜치의 배포"):
            deploy = out_json(str(home), "final-deploy.json")
            items = deploy["stats"]["repos"][key]["items"]
            self.assertGreaterEqual(len({i["rule"] for i in items if i["cls"] == "deploy"}), 2)
            self.assertEqual(deploy["variables"]["deploy.repos"]["value"], 1)
        with self.subTest("같은 blob의 다른 작성자"):
            self.assertEqual(repo.file("same.rb", ref="main")["my_lines"], 0)
            self.assertEqual(repo.file("same.rb", ref="develop")["my_lines"], 1)
            self.assertEqual(pvars["stats"]["languages"]["Ruby"]["lines_remaining"], 1)
        with self.subTest("실제 브랜치 파일"):
            for ref in repo.refs:
                self.assertIn(ref["name"] + " = 1", repo.text("app.py", ref=ref["ref"]))
                self.assertEqual(repo.file("app.py", ref=ref["ref"])["commit"], ref["sha"])

    def test_strict_index_rejects_failed_pr_history_reads(self):
        import s2_index
        src = self.make_src("merges", PY_COMMITS)
        git_run(["-C", src, "checkout", "-qb", "topic"], self.genv)
        git_run(["-C", src, "-c", "user.email=fixture@example.invalid", "commit", "-qm", "topic", "--allow-empty"], self.genv)
        git_run(["-C", src, "checkout", "-q", "main"], self.genv)
        git_run(["-C", src, "-c", "user.email=fixture@example.invalid", "merge", "--no-ff", "-qm",
                 "Merge pull request #12", "topic"], self.genv)
        original = s2_index.L.git
        for operation in (("log", "--merges"), ("rev-list",)):
            def fail(d, *args, **kwargs):
                return (128, b"") if args[:len(operation)] == operation else original(d, *args, **kwargs)
            with self.subTest(operation=operation), mock.patch.object(s2_index.L, "git", fail), self.assertRaises(RuntimeError):
                s2_index.commits_of(src, ["HEAD"], set(), "tester", strict=True)

    def test_resume_reindexes_only_changed_valid_json(self):
        entries = [dict(full_name="tester/" + k, key=k, dir=self.tmp) for k in ("01-one", "02-two")]
        indexed = []
        def run(script, home, deadline, *, args, poll):
            entry = next(e for e in entries if e["key"] == args[1])
            indexed.append(entry["key"])
            analyze.lines.write_json(os.path.join(home, "index", analyze.PID, args[1] + ".json"),
                                    dict(entry, refs=[], files=[], commits=[dict(own=True)]))
            return True, ""
        with mock.patch.object(analyze, "run_step", run):
            self.assertEqual(analyze._index_full(self.work, "tester", entries, Progress()), (2, 0))
            path = os.path.join(self.work, "index", analyze.PID, "01-one.json")
            tampered = read_json(path)
            tampered["commits"][0]["own"] = False
            analyze.lines.write_json(path, tampered)
            self.assertEqual(analyze._index_full(self.work, "tester", entries, Progress()), (2, 0))
        self.assertEqual(indexed, ["01-one", "02-two", "01-one"])

    def test_full_worker_publishes_only_completed_draft_and_resumes_index(self):
        import worker
        job = new_job()
        dirs = worker.Dirs(self.work)
        path = os.path.join(dirs.profiles, worker.profile_key(job['namespace'], job['subjectId']) + '.json')
        old = {"jobId": "older"}
        worker.write_json(path, old)
        name = job["id"] + ".json"
        worker.write_json(os.path.join(dirs.jobs, name), job)
        repos = [dict(full_name="tester/" + key, default_branch="main", owned=True, size=1, repoId=i)
                 for i, key in enumerate(("first", "second"), 1)]
        clone = LocalClone({"tester/first": self.make_src("first", PY_COMMITS),
                            "tester/second": self.make_src("second", GO_COMMITS)}, self.genv)
        for repo in repos:
            for url in (self.index_page(repo['full_name'], clone), pulls(repo['full_name'])):
                self.api.routes[url] = (200, [], {})
        calls = []
        first_page = self.index_page("tester/first", clone)
        def limited_once():
            self.api.routes[first_page] = (200, [], {})
            return 429, {}, {"X-RateLimit-Reset": str(int(time.time()) + 2)}
        self.api.routes[first_page] = limited_once

        def analyze_job(request, root, deadline, progress):
            def record(stage, done, total):
                calls.append(stage)
                progress(stage, done, total)
            return analyze.analyze(request, root, deadline, record, clone_fn=clone, phase2=True)

        original = analyze.run_step
        def interrupt(script, *args, **kwargs):
            if script == 's2_index.py' and kwargs['args'][1].startswith('02-'):
                raise SystemExit(143)
            return original(script, *args, **kwargs)
        with mock.patch.object(analyze, "discover", return_value=("tester", repos)) as lookup:
            with mock.patch.object(analyze, "run_step", side_effect=interrupt), self.assertRaises(SystemExit):
                worker.process(dirs, name, job, analyze_fn=analyze_job)
            worker.recover(dirs)
            self.assertEqual(read_json(path), old)
            again = worker.next_job(dirs)
            with mock.patch.object(worker.phase2, "run", side_effect=SystemExit(143)), self.assertRaises(SystemExit):
                worker.process(dirs, *again, analyze_fn=analyze_job)
            worker.recover(dirs)
            self.assertEqual(read_json(path), old)
            result = worker.process(dirs, *worker.next_job(dirs), analyze_fn=analyze_job)
        self.assertEqual(result["status"], "done", result.get("error"))
        self.assertEqual((read_json(path)["jobId"], read_json(path)["phase2"]), (job["id"], "done"))
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(self.api.seen.count(first_page), 2)  # 한도 뒤 같은 페이지를 재시도하고, 재시작 때는 저장한 색인을 쓴다.
        self.assertIn("GitHub 호출 한도 대기", calls)

    def test_full_account_rejects_missing_clone_or_rules(self):
        src = self.make_src("project", PY_COMMITS)
        repos = [dict(full_name="tester/" + key, default_branch="main", owned=True, size=1) for key in ("one", "two")]
        clone = LocalClone({"tester/one": src}, self.genv)
        for path in (self.index_page("tester/one", clone), pulls("tester/one")):
            self.api.routes[path] = (200, [], {})
        with mock.patch.object(analyze, "discover", return_value=("tester", repos)):
            with self.assertRaises(analyze.UserError):
                analyze.analyze(new_job(), self.work, None, Progress(), clone_fn=clone)
            with mock.patch.object(analyze, "_disk_free", return_value=analyze.DISK_FLOOR):
                with self.assertRaisesRegex(analyze.UserError, "디스크"):
                    analyze.analyze(new_job(), self.work, None, Progress(), clone_fn=clone)
        original = analyze.run_step
        def fail(script, *args, **kwargs):
            return (False, "synthetic failure") if script == "cat_db.py" else original(script, *args, **kwargs)
        with mock.patch.object(analyze, "discover", return_value=("tester", repos[:1])), mock.patch.object(analyze, "run_step", fail):
            with self.assertRaises(analyze.UserError):
                analyze.analyze(new_job(), self.work, None, Progress(), clone_fn=clone)

    def test_analyze_end_to_end_synthetic(self):
        repos = self.account(["tester/demo"])
        repos[0]["id"] = 17
        clone = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        job = new_job()
        prog = Progress()
        p = self.run_analyze(job, clone, progress=prog)
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 1, "analyzed": 1, "failed": 0, "notes": []})
        L = p["categories"]["L"]                          # 1판 칸만 본다(2판 칸은 test_profile_v2)
        self.assertEqual({k: L[k] for k in ("name", "lv", "unknown", "languages", "best")},
                         {"name": "프로그래밍 언어 활용", "lv": 1.3, "unknown": 0, "languages": {"Python": 1.3}, "best": "Python"})
        evidence = p["memberEvidence"]
        self.assertEqual((evidence["jobId"], evidence["analyzedAt"]), (job["id"], p["analyzedAt"]))
        self.assertEqual(evidence["variables"]["prog.commits:Python"], {
            "aggregation": "sum", "availability": "available", "repositories": [{"name": "tester/demo", "value": 3}]})
        self.assertEqual(prog.stages(), STAGES)
        self.assertEqual([prog.last(s) for s in STAGES], [(None, None), (1, 1), (1, 1), (7, 7), (None, None)])
        self.assertEqual([(f, b) for f, b, _ in clone.calls], [("tester/demo", False)])
        self.assertFalse(os.path.exists(self.home(job)))  # 작업 폴더를 지웠다

    def test_analyze_member_evidence_requires_public_visibility_at_discovery(self):
        owned, internal = self.account(["tester/visible", "tester/internal-example"])
        owned.update(id=17, private=False, visibility="public")
        internal.update(id=18, private=False, visibility="internal")
        clone = LocalClone({owned["full_name"]: self.make_src("visible", PY_COMMITS),
                            internal["full_name"]: self.make_src("internal", GO_COMMITS)}, self.genv)
        p = self.run_analyze(new_job(), clone)
        snapshot = p["memberEvidence"]
        self.assertEqual(snapshot["variables"]["prog.commits:Python"]["repositories"],
                         [{"name": owned["full_name"], "value": 3}])
        self.assertNotIn(internal["full_name"], json.dumps(snapshot))

    def test_analyze_member_evidence_failure_keeps_levels_and_logs_only_error_type(self):
        self.account(["tester/demo"])
        clone = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        with mock.patch.object(analyze.member_evidence, "build_member_evidence", side_effect=ValueError("synthetic-private")), \
                self.assertLogs("analyze", "WARNING") as logs:
            p = self.run_analyze(new_job(), clone)
        self.assertEqual(p["categories"]["L"]["lv"], 1.3)
        self.assertNotIn("memberEvidence", p)
        self.assertIn("ValueError", str(logs.output))
        self.assertNotIn("synthetic-private", str(logs.output) + str(p["repos"]["notes"]))

    def test_two_jobs_in_one_process_keep_their_own_folders(self):
        # s2 모듈은 불러올 때 작업 폴더를 정한다. 같은 프로세스에서 두 요청을 차례로 분석해도 결과가 섞이지 않아야 한다.
        self.account(["tester/py"])
        srcs = {"tester/py": self.make_src("py", PY_COMMITS), "tester/go": self.make_src("go", GO_COMMITS)}
        first, second = new_job(), new_job()
        p1 = self.run_analyze(first, LocalClone(srcs, self.genv))
        self.owned([repo_obj("tester/go", "2026-03-01T00:00:00Z")])
        p2 = self.run_analyze(second, LocalClone(srcs, self.genv))
        self.assertEqual(p1["categories"]["L"]["languages"], {"Python": 1.3})
        self.assertEqual(p2["categories"]["L"]["languages"], {"Go": 1.3})
        self.assertEqual((p1["jobId"], p2["jobId"]), (first["id"], second["id"]))
        self.assertEqual(os.listdir(self.work), [])

    def test_job_id_must_be_uuid(self):
        # 요청 id는 작업 폴더 이름이 되고 끝나면 그 폴더를 지운다. uuid가 아니면('..' 등) 아무것도 만들거나 지우지 않고 멈춘다.
        os.makedirs(self.work)
        keep = os.path.join(self.tmp, "keep.txt")
        with open(keep, "w", encoding="utf-8") as f:
            f.write("x")
        clone, prog = LocalClone({}, self.genv), Progress()
        for bad in ("..", "", "../x", "0b8f3c1e-2d4a-4f6b-9c7d-1e2f3a4b5c6d/.."):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    analyze.analyze(new_job(id=bad), self.work, time.time() + 1200, prog, clone_fn=clone)
        self.assertTrue(os.path.exists(keep))
        self.assertEqual(os.listdir(self.work), [])
        self.assertEqual((clone.calls, prog.calls, self.api.seen), ([], [], []))

    def test_no_repos_user_error(self):
        self.user()
        self.owned([])
        clone = LocalClone({}, self.genv)
        job = new_job()
        with self.assertRaises(analyze.UserError) as cm:
            self.run_analyze(job, clone)
        self.assertEqual(str(cm.exception), "공개 레포에서 이 계정의 커밋을 찾지 못했습니다.")
        self.assertEqual(clone.calls, [])
        self.assertFalse(os.path.exists(self.home(job)))

    def test_deadline_stops_cloning_with_note(self):
        self.account(["tester/demo"])
        clone = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        job = new_job()
        with self.assertRaises(analyze.UserError) as cm:
            self.run_analyze(job, clone, seconds=-1)   # 마감이 이미 지남 → 받지 않음 → 받은 레포 0개
        self.assertEqual(str(cm.exception), "레포를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
        self.assertEqual(clone.calls, [])
        self.assertFalse(os.path.exists(self.home(job)))
        notes, home = [], tempfile.mkdtemp(dir=self.tmp)
        with self.assertRaises(analyze.UserError):
            analyze._clone_all([dict(full_name="tester/demo", default_branch="main", size=10, pushed_at=None, owned=True)],
                               home, time.time() - 1, Progress(), clone, notes)
        self.assertEqual(notes, ["시간 상한에 닿아 레포 1개는 받지 못함"])

    def test_time_limit_keeps_cloned_repos(self):
        # 받는 중에 받기 몫이 60초 아래로 남으면 더 받지 않고, 받은 레포만으로 끝까지 분석한다(검토 1).
        self.account(["tester/new", "tester/old"])
        srcs = {"tester/new": self.make_src("new", PY_COMMITS), "tester/old": self.make_src("old", GO_COMMITS)}
        clone = LocalClone(srcs, self.genv, delay=5)
        job = new_job()
        # 받기 몫은 마무리·계산 몫(2×FINISH_S)을 뺀 시간의 CLONE_SHARE다. 처음엔 받기 몫이 64초 남고, 5초 뒤 59초
        seconds = 2 * analyze.FINISH_S + (analyze.CLONE_MIN_S + 4) / analyze.CLONE_SHARE
        p = self.run_analyze(job, clone, seconds=seconds)
        self.check_profile(p, job)
        self.assertEqual([f for f, _, _ in clone.calls], ["tester/new"])
        self.assertGreaterEqual(clone.calls[0][2], analyze.CLONE_MIN_S)  # 받기 몫 안에서만 받는다
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 0, "notes": ["시간 상한에 닿아 레포 1개는 받지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})

    def test_clone_failure_counted_as_failed(self):
        self.account(["tester/ok", "tester/gone"])
        clone = LocalClone({"tester/ok": self.make_src("ok", PY_COMMITS)}, self.genv)   # tester/gone은 받지 못함
        job = new_job()
        p = self.run_analyze(job, clone)
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 1, "notes": ["레포 1개는 받지 못함"]})

    def test_clone_cut_by_the_clone_share_is_a_time_limit_note_not_a_failure(self):
        # 받는 중에 받기 몫이 다 되어 clone이 끊기면(CloneTimedOut) 그 레포와 뒤의 레포는 '시간 상한' 메모 한 줄로 센다(받기 실패 아님)
        self.account(["tester/new", "tester/cut", "tester/later"])
        local, calls = LocalClone({"tester/new": self.make_src("new", PY_COMMITS)}, self.genv), []

        def clone_fn(full, dest, big, timeout):
            calls.append(full)
            if full == "tester/cut":
                raise analyze.CloneTimedOut(full)
            return local(full, dest, big, timeout)

        job = new_job()
        p = self.run_analyze(job, clone_fn)
        self.check_profile(p, job)
        self.assertEqual(calls, ["tester/new", "tester/cut"])
        self.assertEqual(p["repos"], {"found": 3, "analyzed": 1, "failed": 0, "notes": ["시간 상한에 닿아 레포 2개는 받지 못함"]})

    # ---------------- 디스크 여유(「Claude 임시값」 DISK_FLOOR 2GiB, 운영 웹과 같은 디스크)
    def test_disk_floor_stops_cloning_with_note(self):
        # 받기 전마다 남은 공간에서 그 레포의 예상 크기(GitHub size KB × 1024)를 뺀 값이 DISK_FLOOR보다 작으면 그 레포부터는
        # 받지 않고 메모를 남긴다(시간 상한과 같은 꼴). 받은 레포로 끝까지 분석한다. 남은 공간은 요청 작업 폴더에서 잰다.
        self.user()
        self.owned([repo_obj("tester/new", "2026-03-02T00:00:00Z", size=10),
                    repo_obj("tester/old", "2026-03-01T00:00:00Z", size=50)])
        srcs = {"tester/new": self.make_src("new", PY_COMMITS), "tester/old": self.make_src("old", GO_COMMITS)}
        clone = LocalClone(srcs, self.genv)
        job, asked = new_job(), []

        def disk_free(path):
            asked.append(path)
            return analyze.DISK_FLOOR + 10 * 1024   # 10KB 레포는 딱 받을 수 있고(같으면 받음), 50KB 레포는 못 받음

        with mock.patch.object(analyze, "_disk_free", disk_free), self.assertLogs("analyze", "WARNING") as logs:
            p = self.run_analyze(job, clone)
        self.check_profile(p, job)
        self.assertEqual([f for f, _, _ in clone.calls], ["tester/new"])
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 0,
                                      "notes": ["디스크 여유가 모자라 레포 1개는 받지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})
        self.assertTrue(asked)
        self.assertTrue(all(a == self.home(job) or a.startswith(self.home(job) + os.sep) for a in asked), asked)
        # 작업자 로그(journal)에 경고 한 줄: 수만 남긴다(경로·레포 이름 없음). 남은 공간 2GiB+10KB = 2048MiB,
        # 50KB 레포를 받으면 2GiB−40KB = 2047MiB, 남길 공간 2048MiB
        stops = [r.getMessage() for r in logs.records if "디스크" in r.getMessage()]
        self.assertEqual(stops, ["디스크 여유가 모자라 레포 받기를 멈춤: 레포 2개 중 1개 받음, 0개는 받기 실패, 1개는 받지 않음"
                                 "(남은 공간 2048 MiB, 다음 레포를 받으면 2047 MiB < 남길 공간 2048 MiB)"])
        self.assertNotIn("tester/", stops[0])
        self.assertNotIn(self.tmp, stops[0])

    def test_disk_estimate_is_github_size_or_big_repo_estimate(self):
        # 예상 크기는 400MB 이하 레포면 GitHub size(KB) × 1024, 큰 레포(400MB 넘음, blob 없이 받음)면 BIG_REPO_EST(500MB,
        # 2단계 실측 최대 309MB)다. 남은 공간 − 예상 크기 = DISK_FLOOR면 받고, 1바이트 모자라면 받지 않는다.
        floor, big_est, mib = analyze.DISK_FLOOR, analyze.BIG_REPO_EST, 1024 * 1024
        # 받지 않으면 작업자 로그에 남는 수(MiB, 버림): (남은 공간, 그 레포를 받으면 남을 공간). 남길 공간은 2048MiB
        rows = [  # (GitHub size KB, 남은 공간, 받는가, 로그의 수)
            (10, floor + 10 * 1024, True, None),
            (10, floor + 10 * 1024 - 1, False, (2048, 2047)),
            (400 * 1024, floor + 400 * mib, True, None),         # 딱 400MB는 큰 레포가 아님: GitHub size로 잰다
            (BIG_KB, floor + big_est, True, None),
            (BIG_KB, floor + big_est - 1, False, (2547, 2047)),
            (BIG_KB, floor + 401 * mib, False, (2449, 1949)),     # 큰 레포는 GitHub size가 아니라 500MB로 잰다
        ]
        for size, free, cloned, logged in rows:
            with self.subTest(size=size, free=free - floor):
                home = tempfile.mkdtemp(dir=self.tmp)
                calls, notes = [], []

                def fake_clone(full, dest, big, timeout):
                    calls.append((full, big))
                    os.makedirs(os.path.join(dest, ".git"))
                    return True

                repo = dict(full_name="tester/r", default_branch="main", size=size, pushed_at=None, owned=True)
                with mock.patch.object(analyze, "_disk_free", lambda path: free):
                    if cloned:
                        with self.assertNoLogs("analyze", "WARNING"):
                            entries, failed = analyze._clone_all([repo], home, time.time() + 600, Progress(), fake_clone,
                                                                 notes)
                        self.assertEqual((len(entries), failed, notes), (1, 0, []))
                        self.assertEqual(calls, [("tester/r", size > 400 * 1024)])
                    else:
                        # 하나도 못 받았으면 지금처럼 MSG_NO_CLONE. 첫 레포에서 멈춰도 경고 한 줄을 남긴다(경로·레포 이름 없음)
                        with self.assertLogs("analyze", "WARNING") as logs, self.assertRaises(analyze.UserError) as cm:
                            analyze._clone_all([repo], home, time.time() + 600, Progress(), fake_clone, notes)
                        self.assertEqual(str(cm.exception), "레포를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
                        self.assertEqual((calls, notes), ([], ["디스크 여유가 모자라 레포 1개는 받지 못함"]))
                        self.assertEqual([r.getMessage() for r in logs.records],
                                         ["디스크 여유가 모자라 레포 받기를 멈춤: 레포 1개 중 0개 받음, 0개는 받기 실패, 1개는 받지 않음"
                                          "(남은 공간 %d MiB, 다음 레포를 받으면 %d MiB < 남길 공간 2048 MiB)" % logged])
                        self.assertNotIn("tester/", logs.output[0])
                        self.assertNotIn(home, logs.output[0])

    def test_disk_stop_log_counts_failed_clones(self):
        # 받기 전 점검이 멈출 때의 경고 한 줄: 받음 + 받기 실패 + 받지 않음 = 전체
        self.user()
        self.owned([repo_obj("tester/gone", "2026-03-03T00:00:00Z", size=10),
                    repo_obj("tester/new", "2026-03-02T00:00:00Z", size=10),
                    repo_obj("tester/old", "2026-03-01T00:00:00Z", size=50)])
        clone = LocalClone({"tester/new": self.make_src("new", PY_COMMITS),
                            "tester/old": self.make_src("old", GO_COMMITS)}, self.genv)   # tester/gone은 받지 못함
        job = new_job()
        with mock.patch.object(analyze, "_disk_free", lambda path: analyze.DISK_FLOOR + 10 * 1024), \
                self.assertLogs("analyze", "WARNING") as logs:
            p = self.run_analyze(job, clone)
        self.check_profile(p, job)
        self.assertEqual([f for f, _, _ in clone.calls], ["tester/gone", "tester/new"])
        self.assertEqual(p["repos"], {"found": 3, "analyzed": 1, "failed": 1,
                                      "notes": ["디스크 여유가 모자라 레포 1개는 받지 못함", "레포 1개는 받지 못함"]})
        stops = [r.getMessage() for r in logs.records if "디스크" in r.getMessage()]
        self.assertEqual(stops, ["디스크 여유가 모자라 레포 받기를 멈춤: 레포 3개 중 1개 받음, 1개는 받기 실패, 1개는 받지 않음"
                                 "(남은 공간 2048 MiB, 다음 레포를 받으면 2047 MiB < 남길 공간 2048 MiB)"])

    def test_disk_watchdog_stops_a_running_clone_with_note(self):
        # 받는 중에 남은 공간이 DISK_FLOOR 밑으로 내려가면 시간 초과처럼 그 clone의 프로세스 묶음 전체를 끝낸다(시간 초과와는
        # 다른 결과). 그 레포와 뒤의 레포는 받지 않았다고 메모 한 줄을 남기고(받기 실패로 세지 않음), 받은 레포로 끝까지 분석한다.
        import s2lib
        self.account(["tester/fast", "tester/slow", "tester/later"])
        local = LocalClone({"tester/fast": self.make_src("fast", PY_COMMITS)}, self.genv)
        fake_bin = os.path.join(self.tmp, "fake-bin")
        os.makedirs(fake_bin)
        pids = os.path.join(self.tmp, "slow-clone.pids")
        with open(os.path.join(fake_bin, "git"), "w", encoding="utf-8") as f:
            f.write(slow_git(pids))
        os.chmod(os.path.join(fake_bin, "git"), 0o755)
        self.addCleanup(kill_group, pids)
        state, calls = {"cloning": False}, []

        def clone_fn(full, dest, big, timeout):
            calls.append(full)
            if full == "tester/fast":
                return local(full, dest, big, timeout)
            if full != "tester/slow":
                return False                                  # 감시가 받기를 멈췄으면 불리지 않는다
            state["cloning"] = True                           # 진짜 clone(새 세션 자식 + 감시), git만 가짜
            try:
                with mock.patch.dict(s2lib.GENV, PATH=fake_bin + os.pathsep + s2lib.GENV.get("PATH", "")):
                    return analyze.clone(full, dest, big, timeout)
            finally:
                state["cloning"] = False

        def disk_free(path):   # 느린 clone이 시작된 뒤(가짜 git이 번호를 남김)에만 여유가 모자람
            low = state["cloning"] and os.path.exists(pids)
            return analyze.DISK_FLOOR - 1 if low else analyze.DISK_FLOOR + 10 ** 12

        job, t = new_job(), time.time()
        with mock.patch.object(analyze, "_disk_free", disk_free), self.assertLogs("analyze", "WARNING"):
            p = self.run_analyze(job, clone_fn)
        self.assertLess(time.time() - t, 40)                  # 60초 자는 clone을 기다리지 않았다
        self.assertEqual(calls, ["tester/fast", "tester/slow"])
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 3, "analyzed": 1, "failed": 0,
                                      "notes": ["디스크 여유가 모자라 레포 2개는 받지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})
        with open(pids, encoding="utf-8") as f:
            for pid in (int(n) for n in f.read().split()):
                self.assertTrue(gone(pid), "디스크 감시는 clone의 손주 프로세스까지 끝내야 한다(os.killpg)")
        self.assertFalse(os.path.exists(self.home(job)))

    def test_index_rate_limit_fails(self):
        self.account(["tester/demo"])
        self.api.routes[index_commits("tester/demo")] = rate_limited()
        clone = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        job = new_job()
        with self.assertRaises(analyze.UserError) as cm:
            self.run_analyze(job, clone)
        self.assertRegex(str(cm.exception), RATE_MESSAGE)
        self.assertIn(index_commits("tester/demo"), self.api.seen)
        self.assertFalse(os.path.exists(self.home(job)))

    def test_index_error_counted_as_failed(self):
        self.account(["tester/ok", "tester/bad"])
        self.api.routes[index_commits("tester/bad")] = (403, {"message": "Forbidden"}, {})   # 한도가 아닌 GitHub 오류
        srcs = {"tester/ok": self.make_src("ok", PY_COMMITS), "tester/bad": self.make_src("bad", GO_COMMITS)}
        job = new_job()
        p = self.run_analyze(job, LocalClone(srcs, self.genv))
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 1, "notes": ["레포 1개는 색인하지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})

    def test_nothing_indexed_user_error(self):
        # 색인한 레포가 하나도 없으면 LV를 0으로 보이지 않고 실패로 끝낸다.
        self.account(["tester/bad"])
        self.api.routes[index_commits("tester/bad")] = (403, {"message": "Forbidden"}, {})
        job = new_job()
        with self.assertRaises(analyze.UserError) as cm:
            self.run_analyze(job, LocalClone({"tester/bad": self.make_src("bad", PY_COMMITS)}, self.genv))
        self.assertEqual(str(cm.exception), "레포를 색인하지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
        self.assertFalse(os.path.exists(self.home(job)))

    def test_prs_only_owned_small(self):
        self.user()
        small = repo_obj("tester/small", "2026-03-03T00:00:00Z")
        big = repo_obj("tester/big", "2026-03-02T00:00:00Z", size=BIG_KB)
        other = repo_obj("someone/lib", "2026-03-01T00:00:00Z")
        self.owned([small, big])
        self.search([other])
        srcs = {"tester/small": self.make_src("small", PY_COMMITS, branches=["develop"]),
                "tester/big": self.make_src("big", GO_COMMITS), "someone/lib": self.make_src("lib", GO_COMMITS)}
        job = new_job()
        seen = {}
        prog = Progress({"색인": lambda: seen.update(people=read_json(os.path.join(self.home(job), "people.json")))})
        self.run_analyze(job, LocalClone(srcs, self.genv), progress=prog)
        (person,) = seen["people"]
        self.assertEqual((person["pid"], person["login"]), ("P01", "tester"))
        repos = {r["full_name"]: r for r in person["repos"]}
        self.assertEqual({n: r["prs"] for n, r in repos.items()}, {"tester/small": True, "tester/big": False, "someone/lib": False})
        for r in person["repos"]:
            self.assertEqual(set(r), {"key", "full_name", "dir", "default_branch", "has_main", "has_develop", "has_dev", "prs", "evidence"})
            self.assertRegex(r["key"], r"^[A-Za-z0-9._-]+$")  # 파일 이름으로 쓰는 키
            self.assertEqual(r["dir"], os.path.join(self.home(job), "repos", r["key"]))
            self.assertIs(r["evidence"], False)
        self.assertEqual(len({r["key"] for r in person["repos"]}), 3)
        self.assertEqual((repos["tester/small"]["has_develop"], repos["tester/small"]["has_dev"]), (True, False))
        self.assertEqual((repos["tester/big"]["has_develop"], repos["tester/big"]["has_dev"]), (False, False))
        # PR 목록은 본인 소유·400MB 이하 레포만 받는다
        self.assertEqual([t for t in self.api.seen if "/pulls?" in t], [pulls("tester/small")])

    def test_big_repo_uses_partial(self):
        self.user()
        huge = repo_obj("tester/huge", "2026-03-02T00:00:00Z", size=BIG_KB)
        edge = repo_obj("tester/edge", "2026-03-01T00:00:00Z", size=400 * 1024)   # 딱 400MB는 큰 레포가 아님
        self.owned([huge, edge])
        runner = Runner({"tester/huge": self.make_src("huge", PY_COMMITS, partial_ok=True),
                         "tester/edge": self.make_src("edge", GO_COMMITS, partial_ok=True)})
        job = new_job()
        marks = {}

        def look():
            for r in read_json(os.path.join(self.home(job), "people.json"))[0]["repos"]:
                marks[r["full_name"]] = os.path.exists(os.path.join(r["dir"], ".git", "lv-partial"))

        p = self.run_analyze(job, lambda f, d, b, t: analyze.clone(f, d, b, t, run=runner), progress=Progress({"색인": look}))
        self.assertEqual(marks, {"tester/huge": True, "tester/edge": False})
        filters = {argv[-2]: [a for a in argv if a.startswith("--filter")] for argv, _, _ in runner.calls}
        self.assertEqual(filters, {"https://github.com/tester/huge.git": ["--filter=blob:none"],
                                   "https://github.com/tester/edge.git": ["--filter=blob:limit=1m"]})
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 2, "failed": 0, "notes": []})   # 큰 레포도 내 경로는 다 받음
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3, "Go": 1.3})

    def test_big_repo_partial_notes(self):
        # 표시한 레포의 partial: 파일을 받지 못함(fetched 거짓) → '큰 레포 n개는 파일을 받지 못함',
        # blame이 실패한 파일(blame_failed.count) → '큰 레포에서 내 줄을 세지 못한 파일 n개'(레포마다 더함).
        self.user()
        self.owned([repo_obj("tester/renamed", "2026-03-02T00:00:00Z", size=BIG_KB),
                    repo_obj("tester/lost", "2026-03-01T00:00:00Z", size=BIG_KB)])
        runner = Runner({"tester/renamed": self.make_src("renamed", EDITED_RENAME, partial_ok=True),
                         "tester/lost": self.make_src("lost", PY_COMMITS, partial_ok=True)},
                        drop_after={"tester/lost"})   # 받은 뒤 원격이 없어짐 → 내 경로의 파일을 받지 못함
        job = new_job()
        p = self.run_analyze(job, lambda f, d, b, t: analyze.clone(f, d, b, t, run=runner))
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 2, "failed": 0,
                                      "notes": ["큰 레포 1개는 파일을 받지 못함", "큰 레포에서 내 줄을 세지 못한 파일 1개"]})

    def test_index_timeout_keeps_indexed(self):
        self.account(["tester/fast", "tester/slow"])
        self.api.routes[index_commits("tester/slow")] = self.api.block()   # 두 번째 레포 색인이 끝나지 않음
        srcs = {"tester/fast": self.make_src("fast", PY_COMMITS), "tester/slow": self.make_src("slow", GO_COMMITS)}
        job = new_job()
        seen = {}
        prog = Progress({"규칙 적용": lambda: seen.update(person=read_json(os.path.join(self.home(job), "index", "P01", "person.json")))})
        t = time.time()
        with mock.patch.object(analyze, "INDEX_SHARE", 0.04), self.assertLogs("analyze", "WARNING"):
            # 색인은 8초 안에(마무리·계산 몫을 뺀 200초의 0.04)
            p = self.run_analyze(job, LocalClone(srcs, self.genv), seconds=2 * analyze.FINISH_S + 200, progress=prog)
        self.assertLess(time.time() - t, 40)   # 막힌 색인을 기다리지 않았다(프로세스 묶음을 끝냄)
        # 색인을 기다리는 동안에도 진행(레포 1/2)을 알렸다: 색인이 끝나고 규칙 적용을 시작하기 한참 전이다
        first = {}
        for call, at in zip(prog.calls, prog.times):
            first.setdefault(call, at)
        self.assertLess(first[("색인", 1, 2)], first[("규칙 적용", 0, 7)] - 3)
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 0, "notes": ["시간 상한에 닿아 레포 1개는 색인하지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})
        person = seen["person"]
        self.assertEqual(set(person), {"pid", "login", "role", "level", "repo_keys", "index_s"})   # s2_index와 같은 칸
        self.assertEqual((person["pid"], person["login"], person["role"], person["level"]), ("P01", "tester", None, None))
        self.assertEqual(len(person["repo_keys"]), 1)
        self.assertIn("fast", person["repo_keys"][0])

    def test_index_timeout_ignores_half_written_file(self):
        # 색인을 끝낸 순간에 쓰던 레포 파일은 반쯤 쓴 채 남을 수 있다. 그 레포는 색인하지 못한 것으로 세고 person.json에 넣지 않는다
        # (추출기가 읽다 멈추지 않게).
        self.account(["tester/fast", "tester/slow"])
        srcs = {"tester/fast": self.make_src("fast", PY_COMMITS), "tester/slow": self.make_src("slow", GO_COMMITS)}
        job = new_job()
        real = analyze.run_step

        def step(script, home, timeout, poll=None):
            ok, msg = real(script, home, timeout, poll)
            if script != "s2_index.py":
                return ok, msg
            idx = os.path.join(home, "index", "P01")
            os.remove(os.path.join(idx, "person.json"))
            (slow,) = [n for n in os.listdir(idx) if "slow" in n]
            with open(os.path.join(idx, slow), "r+", encoding="utf-8") as f:
                f.truncate(len(f.read()) // 2)
            return False, analyze.TIMED_OUT

        with mock.patch.object(analyze, "run_step", step), self.assertLogs("analyze", "WARNING"):
            p = self.run_analyze(job, LocalClone(srcs, self.genv))
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 0, "notes": ["시간 상한에 닿아 레포 1개는 색인하지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})

    def test_disk_watchdog_stops_indexing_and_keeps_indexed_repos(self):
        # 색인 중에 남은 공간이 DISK_FLOOR 밑으로 내려가면(큰 레포의 내 경로 받기 등) 시간 초과처럼 색인 프로세스 묶음을 끝내고,
        # 색인한 레포만으로 계속한다. 메모는 시간 상한과 다른 한 줄이고, 못 한 레포를 '색인하지 못함'으로 또 세지 않는다.
        self.account(["tester/fast", "tester/slow"])
        self.api.routes[index_commits("tester/slow")] = self.api.block()   # 두 번째 레포 색인이 끝나지 않음
        srcs = {"tester/fast": self.make_src("fast", PY_COMMITS), "tester/slow": self.make_src("slow", GO_COMMITS)}
        job = new_job()

        def disk_free(path):   # 첫 레포의 색인 파일을 다 쓴 뒤로는 여유가 모자람
            idx = os.path.join(self.home(job), "index", "P01")
            try:
                names = os.listdir(idx)
            except OSError:
                names = []
            done = [n for n in names if "fast" in n and isinstance(analyze._load_json(os.path.join(idx, n)), dict)]
            return analyze.DISK_FLOOR - 1 if done else analyze.DISK_FLOOR + 10 ** 12

        t = time.time()
        with mock.patch.object(analyze, "INDEX_SHARE", 0.04), mock.patch.object(analyze, "_disk_free", disk_free), \
                self.assertLogs("analyze", "WARNING"):
            # 색인 몫은 8초(마무리·계산 몫을 뺀 200초의 0.04). 감시가 그보다 먼저 끝내야 시간 상한 메모가 아니다
            p = self.run_analyze(job, LocalClone(srcs, self.genv), seconds=2 * analyze.FINISH_S + 200)
        self.assertLess(time.time() - t, 40)
        self.check_profile(p, job)
        self.assertEqual(p["repos"], {"found": 2, "analyzed": 1, "failed": 0,
                                      "notes": ["디스크 여유가 모자라 레포 1개는 색인하지 못함"]})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})
        self.assertFalse(os.path.exists(self.home(job)))

    def test_rule_failures_are_notes(self):
        # 추출기가 실패하면 notes에 이름을 남기고 계속한다. 마무리(s2_final)가 모듈을 마무리하지 못하면(finalize_error) 그 카테고리를,
        # 마무리 단계 자체가 실패하면 그 사실을 notes에 남긴다. 어느 경우든 프로필은 CONTRACT 모양이다(모른 카테고리는 null).
        real = analyze.run_step

        def broken(script, home, timeout, poll=None):
            if script == "cat_de.py":
                return False, "boom"
            ok, msg = real(script, home, timeout, poll)
            if script == "cat_db.py":   # 모듈의 finalize가 읽지 못하는 vars(마무리 실패 → finalize_error)
                with open(os.path.join(home, "out", "P01", "vars-db.json"), "w", encoding="utf-8") as f:
                    json.dump({"s5_targets": []}, f)
            return ok, msg

        def no_final(script, home, timeout, poll=None):
            return (False, "boom") if script == "s2_final.py" else real(script, home, timeout, poll)

        def half_final(script, home, timeout, poll=None):
            ok, msg = real(script, home, timeout, poll)
            if script != "s2_final.py":
                return ok, msg
            path = os.path.join(home, "out", "P01", "final-fe.json")   # 마무리가 시간을 넘겨 끝난 순간에 쓰던 파일
            with open(path, "r+", encoding="utf-8") as f:
                f.truncate(len(f.read()) // 2)
            return False, analyze.TIMED_OUT

        for name, step, notes, nulls in (
                ("extractor and module", broken, ["규칙 적용 실패: cat_de", "규칙 마무리 실패: db"], {"E", "D"}),
                ("final step", no_final, ["규칙 마무리 실패"], set(NAMES)),
                ("half-written final", half_final, ["규칙 마무리 실패", "규칙 마무리 실패: fe"], {"F"})):
            with self.subTest(name):
                self.api.routes.clear()
                self.account(["tester/demo"])
                job = new_job()
                clone = LocalClone({"tester/demo": self.make_src("demo-" + name.replace(" ", "-"), PY_COMMITS)}, self.genv)
                with mock.patch.object(analyze, "run_step", step), self.assertLogs("analyze", "WARNING"):
                    p = self.run_analyze(job, clone)
                self.check_profile(p, job)
                self.assertEqual(p["repos"], {"found": 1, "analyzed": 1, "failed": 0, "notes": notes})
                self.assertEqual({c for c, v in p["categories"].items() if v["lv"] is None}, nulls)
                self.assertFalse(os.path.exists(self.home(job)))

    def test_half_written_vars_keeps_other_categories(self):
        # 추출기가 vars 파일을 쓰다가 끝나면(오류로 멈춤, 또는 0으로 끝났지만 끝날 때 저장 실패) 반쯤 쓴 vars-*.json이 남는다.
        # 마무리(s2_final)는 vars를 모두 읽고 시작하므로 그대로 두면 일곱 카테고리가 모두 null이 된다. 마무리 전에 그 파일을 지우고
        # '규칙 적용 실패: <추출기>'를 한 번만 남긴다. 같은 추출기가 쓴 다른 파일(vars-deploy)과 다른 카테고리는 값이 남는다.
        real = analyze.run_step

        def crashed(script, home, timeout, poll=None):
            ok, msg = real(script, home, timeout, poll)
            if script != "cat_prog_deploy.py":
                return ok, msg
            cut_in_half(os.path.join(home, "out", "P01", "vars-prog.json"))
            return False, "Traceback (most recent call last): ..."

        def exit0(script, home, timeout, poll=None):
            ok, msg = real(script, home, timeout, poll)
            if script == "cat_prog_deploy.py":
                cut_in_half(os.path.join(home, "out", "P01", "vars-prog.json"))
            return ok, msg

        for name, step in (("crashed", crashed), ("exit 0", exit0)):
            with self.subTest(name):
                self.api.routes.clear()
                self.account(["tester/demo"])
                job = new_job()
                clone = LocalClone({"tester/demo": self.make_src("demo-" + name.replace(" ", "-"), PY_COMMITS)}, self.genv)
                with mock.patch.object(analyze, "run_step", step), self.assertLogs("analyze", "WARNING"):
                    p = self.run_analyze(job, clone)
                self.check_profile(p, job)
                self.assertEqual(p["repos"]["notes"], ["규칙 적용 실패: cat_prog_deploy"])
                cats = p["categories"]
                self.assertEqual({c for c, v in cats.items() if v["lv"] is None}, {"L"})
                self.assertEqual((cats["L"]["languages"], cats["L"]["best"]), ({}, None))
                self.assertIsNone(cats["L"]["byKind"]["language"]["lv"])   # L lv가 null이면 종류 칸도 모름(거짓 0이 아님)
                self.assertFalse(os.path.exists(self.home(job)))
        self.assertEqual(analyze.VARS_OF, s2_module_of())   # vars 키 → 추출기 이름은 마무리(s2_final)와 같은 표

    def test_rules_deadline_is_one_note(self):
        # 규칙 적용 중 시간 상한에 닿으면, 시간을 넘겨 끝낸 추출기와 시작하지 못한 추출기를 notes 한 줄로 센다(추출기마다
        # '규칙 적용 실패'를 남기지 않음). 오류로 실패한 추출기는 이름을 남긴다. 끝낸 추출기가 쓰던 vars 파일(반쯤 씀)은 지우고
        # 이름을 따로 남기지 않으며, 나머지 카테고리는 마무리한다.
        self.account(["tester/demo"])
        clone = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        clock, started = Clock(), []
        real = analyze.run_step

        def step(script, home, timeout, poll=None):
            started.append(script)
            if script == "cat_backend_b.py":
                return False, "Traceback (most recent call last): ..."      # 시간과 관계없는 오류
            if script != "cat_db.py":
                return real(script, home, timeout, poll)
            start = clock.time()
            real(script, home, timeout, poll)
            cut_in_half(os.path.join(home, "out", "P01", "vars-db.json"))   # 쓰던 중에 끝냄
            clock.use_up(start, timeout)                                      # 제 몫을 다 씀
            return False, analyze.TIMED_OUT

        job, prog = new_job(), Progress()
        with mock.patch.multiple(analyze, time=clock, run_step=step), self.assertLogs("analyze", "WARNING"):
            p = self.run_analyze(job, clone, progress=prog)
        self.check_profile(p, job)
        self.assertEqual(started, ["s2_index.py", "cat_prog_deploy.py", "cat_backend_a.py", "cat_backend_b.py", "cat_db.py",
                                   "s2_final.py"])   # 뒤의 추출기 셋은 시작하지 않음
        self.assertEqual(p["repos"]["notes"], ["규칙 적용 실패: cat_backend_b", "시간 상한에 닿아 규칙 4개는 적용하지 못함"])
        self.assertEqual({c for c, v in p["categories"].items() if v["lv"] is None}, {"D", "E", "F", "A"})
        self.assertEqual(p["categories"]["L"]["languages"], {"Python": 1.3})
        self.assertEqual(prog.last("규칙 적용"), (7, 7))
        self.assertFalse(os.path.exists(self.home(job)))

    def test_steps_fit_inside_deadline(self):
        # 시간 계획: 마감(deadline)에서 마무리(s2_final)·계산(calc) 몫(각 FINISH_S)을 뺀 시간(work)을 나눈다. 받기는 work의
        # CLONE_SHARE까지, 색인은 INDEX_SHARE까지, 추출기는 deadline − 2×FINISH_S까지, 마무리는 deadline − FINISH_S까지,
        # 계산은 deadline까지. 마지막 추출기와 마무리가 제 몫보다 LATE초 늦게 끝난 것처럼 시계를 옮겨도, 다음 단계가 남은 시간만
        # 받아 어느 단계도 마감을 넘겨 돌지 않는다.
        self.account(["tester/demo"])
        local = LocalClone({"tester/demo": self.make_src("demo", PY_COMMITS)}, self.genv)
        clock, steps, late = Clock(), [], 30                # steps = [(단계, 시작(analyze 시계), timeout)]
        real_step, real_spawn = analyze.run_step, analyze._spawn

        def clone_fn(full, dest, big, timeout):
            steps.append(("clone", clock.time(), timeout))
            return local(full, dest, big, timeout)

        def step(script, home, timeout, poll=None):
            start = clock.time()
            steps.append((script, start, timeout))
            ok, msg = real_step(script, home, timeout, poll)
            if script in ("cat_ai.py", "s2_final.py"):     # 제 몫을 다 쓰고 late초 늦게 끝남
                clock.use_up(start, timeout + late)
            return ok, msg

        def spawn(argv, env, timeout, poll=None, watch=None):
            if "-c" in argv:                                 # 계산(calc)
                steps.append(("calc", clock.time(), timeout))
            return real_spawn(argv, env, timeout, poll, watch)

        job, seconds, fin, tol = new_job(), 1200, analyze.FINISH_S, 1.0
        t0 = time.time()
        deadline = t0 + seconds
        with mock.patch.multiple(analyze, time=clock, run_step=step, _spawn=spawn):
            p = analyze.analyze(job, self.work, deadline, Progress(), clone_fn=clone_fn)
        self.check_profile(p, job)
        self.assertEqual(p["repos"]["notes"], [])
        self.assertEqual([s for s, _, _ in steps],
                         ["clone", "s2_index.py"] + [e + ".py" for e in analyze.EXTRACTORS] + ["s2_final.py", "calc"])
        ends = {s: start + timeout for s, start, timeout in steps}
        for e in analyze.EXTRACTORS:                         # 추출기는 마무리·계산 몫을 남기고 멈춘다
            self.assertAlmostEqual(ends[e + ".py"], deadline - 2 * fin, delta=tol, msg=e)
        (_, final_start, final_timeout), (_, _, calc_timeout) = steps[-2:]
        self.assertGreater(final_start, deadline - 2 * fin + late - tol)   # 추출기가 늦게 끝난 뒤(마감 가까이)에 마무리한다
        self.assertAlmostEqual(final_timeout, fin - late, delta=tol)        # 늦은 만큼 줄어 계산 몫을 남김
        self.assertAlmostEqual(ends["s2_final.py"], deadline - fin, delta=tol)
        self.assertAlmostEqual(calc_timeout, fin - late, delta=tol)         # 마감까지 남은 만큼만
        self.assertAlmostEqual(ends["calc"], deadline, delta=tol)
        self.assertLessEqual(max(ends.values()), deadline + tol)
        work = seconds - 2 * fin                             # 「Claude 임시값」 몫은 work에 곱한다(20분이면 받기 8분·색인 12.8분째까지)
        self.assertAlmostEqual(ends["clone"], t0 + work * analyze.CLONE_SHARE, delta=tol)
        self.assertAlmostEqual(ends["s2_index.py"], t0 + work * analyze.INDEX_SHARE, delta=tol)
        self.assertFalse(os.path.exists(self.home(job)))


class NowIsoTest(unittest.TestCase):
    def test_one_copy_from_lines(self):   # 최종 검토 고침 7: 지금 시각 글은 lines.now_iso 하나다. analyze·worker는 그 이름을 불러 쓴다
        import lines
        import worker
        self.assertIs(analyze.now_iso, lines.now_iso)
        self.assertIs(worker.now_iso, lines.now_iso)
        self.assertRegex(analyze.now_iso(), r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")


if __name__ == "__main__":
    unittest.main()

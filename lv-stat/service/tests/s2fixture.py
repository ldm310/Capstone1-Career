"""s2 규칙 시험 도구: 합성 레포로 사람 하나(P01)를 만들고 s2 단계를 새 하위 프로세스로 돌린다. 2판(2026-11-28)에서 만듦.

- s2 모듈은 불러올 때 작업 폴더(LV_S2_HOME)를 정한다. 그래서 언제나 새 하위 프로세스(python3 -I -B)로 부르고, 환경은 PATH와
  LV_S2_HOME(절대 경로), LV_GITHUB_OFFLINE=1(GitHub API는 모두 '없음'이라 네트워크를 쓰지 않는다)뿐이다. 부를 때마다 코드 폴더
  (s2)가 그대로인지 본다(test_s2_port.code_tree).
- 레포는 이 도구가 git으로 만든 합성 레포뿐이다. 내 커밋은 noreply 이메일(OWN, 로그인 tester)이고, 색인은 그 이메일로만 내 커밋을
  찾는다. 받은 레포의 코드는 실행하지 않는다(s2 규칙은 git으로 읽기만 한다).
- 시험 클래스 밖의 도구라 실패는 AssertionError로 낸다(assert 문은 -O에서 빠지므로 쓰지 않는다).
"""
import json
import os
import subprocess
import sys

from test_calc import PROBE_CALC  # noqa: F401  test_calc와 같은 글(argv[1] = 코드 폴더, argv[2] = pid)
from test_s2_port import CODE, OTHER_EMAIL, OWN_EMAIL, base_env, code_tree, git_run

OWN = OWN_EMAIL        # 내 커밋 작성자 이메일(로그인 tester의 noreply)
OTHER = OTHER_EMAIL    # 남의 커밋 작성자 이메일
PID = "P01"
# analyze.EXTRACTORS와 같은 7개(같은 차례)
EXTRACTORS = ["cat_prog_deploy", "cat_backend_a", "cat_backend_b", "cat_db", "cat_de", "cat_fe", "cat_ai"]
COPY = "copy"          # 커밋 목록 자리의 (COPY, "<앞 레포 이름>"): 그 레포의 원격을 한 번 더 받는다
TIMEOUT_S = 120        # s2 단계 하나의 상한(초)


def _is_copy(commits):
    return isinstance(commits, tuple) and len(commits) == 2 and commits[0] == COPY


def _make_remote(src, commits, env):
    """src에 원격(main)을 만들고 commits = [(이메일, 제목, {경로: 글 | None(지움)}, "YYYY-MM-DD")]를 차례로 커밋한다.
    커밋 시각은 그날 10:00:00+09:00이다(작성·커미터 같음)."""
    git_run(["init", "-q", src], env)
    git_run(["-C", src, "symbolic-ref", "HEAD", "refs/heads/main"], env)
    for email, subject, files, day in commits:
        for path, text in files.items():
            full = os.path.join(src, path)
            if text is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        when = "%sT10:00:00+09:00" % day
        git_run(["-C", src, "add", "-A"], env)
        git_run(["-C", src, "-c", "commit.gpgsign=false", "commit", "-q", "-m", subject],
                dict(env, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))


def build_person(tmp, repos, login="tester"):
    """합성 사람 P01을 만들고 색인(s2_index.py)까지 돌린다. -> home(<tmp>/home)
    repos = [(이름, 커밋 목록 | ("copy", "<앞 레포 이름>")), ...], 커밋 = (이메일, 제목, {경로: 글 | None(지움)}, "YYYY-MM-DD").
    - 레포 키는 "%02d-%s" % (차례, 이름)이다. 원격 <tmp>/src/<키>(main)를 만들어 <home>/repos/<키>로 git clone -q --no-checkout 한다.
      ("copy", 이름)이면 그 레포의 원격을 한 번 더 받는다(첫 커밋이 같은 사본 = 같은 프로젝트).
    - people.json의 레포 칸은 prs·has_develop·has_dev·evidence가 거짓이다. 색인은 LV_GITHUB_OFFLINE=1로 돈다.
      색인이 실패한(error가 있는) 레포가 있으면 AssertionError.
    - 같은 tmp로 두 번 부르면 home이 이미 있어 실패한다(옛 색인 파일을 그대로 쓰지 않게)."""
    home = os.path.join(tmp, "home")
    os.makedirs(os.path.join(home, "repos"))
    githome = os.path.join(tmp, "githome")
    os.makedirs(githome, exist_ok=True)
    env = base_env(HOME=githome, XDG_CONFIG_HOME=githome, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="Tester", GIT_COMMITTER_NAME="Tester", GIT_COMMITTER_EMAIL="committer@example.com")
    remotes, entries = {}, []
    for i, (name, commits) in enumerate(repos):
        key = "%02d-%s" % (i + 1, name)
        if _is_copy(commits):
            if commits[1] not in remotes:
                raise AssertionError("사본의 원래 레포가 앞에 없다: %s" % commits[1])
            src = remotes[commits[1]]
        else:
            src = os.path.join(tmp, "src", key)
            _make_remote(src, commits, env)
        remotes[name] = src
        dest = os.path.join(home, "repos", key)
        git_run(["clone", "-q", "--no-checkout", src, dest], env)
        entries.append(dict(key=key, full_name="%s/%s" % (login, name), dir=dest, default_branch="main",
                            has_develop=False, has_dev=False, prs=False, evidence=False))
    with open(os.path.join(home, "people.json"), "w", encoding="utf-8") as f:
        json.dump([dict(pid=PID, login=login, role=None, level=None, repos=entries)], f, ensure_ascii=False)
    run_s2(home, "s2_index.py")
    for e in entries:
        with open(os.path.join(home, "index", PID, e["key"] + ".json"), encoding="utf-8") as f:
            error = json.load(f).get("error")
        if error:
            raise AssertionError("색인 실패 %s: %s" % (e["key"], error))
    return home


def _run(home, what, args):
    """python3 -I -B <args>를 새 프로세스로 돌린다. 0으로 끝나고 코드 폴더가 그대로여야 한다(what은 실패 글의 이름). -> stdout 글"""
    before = code_tree()
    p = subprocess.run([sys.executable, "-I", "-B", *args], capture_output=True, timeout=TIMEOUT_S,
                       env=base_env(LV_S2_HOME=os.path.abspath(home), LV_GITHUB_OFFLINE="1"))
    if code_tree() != before:
        raise AssertionError("s2 코드 폴더에 파일이 생기면 안 된다(%s)" % what)
    if p.returncode != 0:
        raise AssertionError("%s 실패(rc %d): %s" % (what, p.returncode, p.stderr.decode("utf-8", "replace")[-3000:]))
    return p.stdout.decode("utf-8", "replace")


def run_s2(home, script, *args, pid=PID):
    """s2 단계 하나(python3 -I -B <s2>/<script> <pid> *args)를 돌린다. -> stdout 글"""
    return _run(home, script, [os.path.join(CODE, script), pid, *args])


def probe(home, code, *argv):
    """python3 -I -B -c <code> <s2 코드 폴더> *argv가 찍은 JSON -> 값"""
    return json.loads(_run(home, "탐침", ["-c", code, CODE, *argv]))


def run_rules(home, pid=PID, final=True):
    """추출기 7개(EXTRACTORS 차례)를 돌리고, final이면 마무리(s2_final.py)도 돌린다."""
    for name in EXTRACTORS:
        run_s2(home, name + ".py", pid=pid)
    if final:
        run_s2(home, "s2_final.py", pid=pid)


def out_json(home, name, pid=PID):
    """<home>/out/<pid>/<name>(추출기·마무리 결과 파일) -> dict"""
    with open(os.path.join(home, "out", pid, name), encoding="utf-8") as f:
        return json.load(f)

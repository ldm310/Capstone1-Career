"""s2 규칙 시험 도구: 합성 레포로 사람 하나(P01)를 만들고 s2 단계를 새 하위 프로세스로 돌린다. 2판(2026-11-28)에서 만듦.

- s2 모듈은 불러올 때 작업 폴더(LV_S2_HOME)를 정한다. 그래서 언제나 새 하위 프로세스(python3 -I -B)로 부르고, 환경은 PATH와
  LV_S2_HOME(절대 경로), LV_GITHUB_OFFLINE=1(GitHub API는 모두 '없음'이라 네트워크를 쓰지 않는다)뿐이다. 부를 때마다 코드 폴더
  (s2)가 그대로인지 본다(test_s2_port.code_tree).
- 레포는 이 도구가 git으로 만든 합성 레포뿐이다. 내 커밋은 noreply 이메일(OWN, 로그인 tester)이고, 색인은 그 이메일로만 내 커밋을
  찾는다. 받은 레포의 코드는 실행하지 않는다(s2 규칙은 git으로 읽기만 한다).
- 시험 클래스 밖의 도구라 실패는 AssertionError로 낸다(assert 문은 -O에서 빠지므로 쓰지 않는다).
- MINI_DEFS는 A1 defs 꼴의 합성 정의(판 MINI_VERSION, 갈래 12줄은 test_defs.BRANCH_WORDS)이고, write_mini_defs가 파일로 쓴다.
"""
import json
import os
import subprocess
import sys

from test_calc import PROBE_CALC  # noqa: F401  test_calc와 같은 글(argv[1] = 코드 폴더, argv[2] = pid)
from test_defs import BRANCH_WORDS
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


# ---- 합성 정의 파일(A1 defs 꼴, R4). 진짜 defs/techs.json이 아니다. 판은 합성 판이다.
MINI_VERSION = "2000-01-01.1"


def _mini_tech(name, kind, categories, deps=(), imports=(), files=(), configs=(), aliases=(), detectable=True, case=()):
    return {"name": name, "aliases": list(aliases), "kind": kind, "categories": list(categories),
            "detect": {"deps": list(deps), "imports": list(imports), "files": list(files), "configs": list(configs)},
            "detectable": detectable, "qsh": False, "noScan": [], "caseSensitive": list(case)}


_MINI_LANGS = ("Java", "JavaScript", "Kotlin", "Python", "Swift", "TypeScript")
_MINI_TECHS = [
    _mini_tech("React", "frontend_framework", ["F"], deps=["npm:react"], imports=["js:react"]),
    _mini_tech("Next.js", "frontend_framework", ["F"], deps=["npm:next"], imports=["js:next"]),
    _mini_tech("React Native", "mobile_framework", ["F"], deps=["npm:react-native", "npm:react-native-*"],
               imports=["js:react-native", "js:react-native-*"]),
    _mini_tech("Express", "backend_framework", ["B"], deps=["npm:express"], imports=["js:express"]),
    _mini_tech("FastAPI", "backend_framework", ["B"], deps=["pypi:fastapi"], imports=["py:fastapi"]),
    _mini_tech("Spring Boot", "backend_framework", ["B"], deps=["maven:org.springframework.boot:*"],
               imports=["java:org.springframework.boot"]),
    _mini_tech("MongoDB", "nosql", ["D"], aliases=["mongo"], deps=["npm:mongoose", "pypi:pymongo"],
               configs=["mongodb://", "mongodb+srv://"]),
    _mini_tech("MySQL", "rdbms", ["D"], configs=["jdbc:mysql:"]),
    _mini_tech("PostgreSQL", "rdbms", ["D"], deps=["npm:pg"]),
    _mini_tech("Aurora", "rdbms", ["D"], detectable=False),
    _mini_tech("Supabase", "baas", ["D", "F"], deps=["npm:@supabase/"], imports=["js:@supabase/"]),
    _mini_tech("AWS", "cloud", ["O"], configs=["aws-actions/"]),
    _mini_tech("S3", "cloud", ["O", "B"], deps=["npm:@aws-sdk/client-s3"], imports=["js:@aws-sdk/client-s3", "py:boto3"]),
    _mini_tech("Vercel", "serverless", ["O"], files=["vercel.json"]),
    _mini_tech("Docker", "container", ["O"], files=["Dockerfile", "**/Dockerfile"]),
    _mini_tech("GitHub Actions", "ci", ["O"], files=[".github/workflows/*.yml", ".github/workflows/*.yaml"]),
    _mini_tech("OpenAI", "llm_api", ["A"], aliases=["OpenAI API"], deps=["pypi:openai", "npm:openai"],
               imports=["py:openai", "js:openai"]),
    _mini_tech("Cursor", "ai_tool", ["A"], detectable=False, case=["Cursor"]),
    _mini_tech("Figma", "other", [], detectable=False),
] + [_mini_tech(n, "language", ["L"]) for n in _MINI_LANGS]
# (종류, categories, 말). members는 그 종류를 가진 기술 이름의 (casefold, 글) 차례다(defs 검사 7).
_MINI_KINDS = [("language", ["L"], []), ("frontend_framework", ["F"], ["프론트엔드 프레임워크"]), ("mobile_framework", ["F"], []),
               ("backend_framework", ["B"], ["백엔드 프레임워크"]), ("nosql", ["D"], []), ("rdbms", ["D"], ["RDBMS"]),
               ("baas", ["D", "F"], []), ("cloud", ["O"], ["클라우드"]), ("serverless", ["O"], []), ("container", ["O"], []),
               ("ci", ["O"], []), ("llm_api", ["A"], []), ("ai_tool", ["A"], ["AI 코딩 도구"]), ("other", [], [])]
MINI_DEFS = {
    "dictVersion": MINI_VERSION,
    "source": {},
    "techs": _MINI_TECHS,
    "kinds": [{"name": k, "words": list(words), "categories": list(cats),
               "members": sorted((t["name"] for t in _MINI_TECHS if t["kind"] == k), key=lambda s: (s.casefold(), s))}
              for k, cats, words in _MINI_KINDS],
    "branches": [{"name": n, "category": c, "words": [w], "evidence": "합성"} for n, c, w in BRANCH_WORDS],
    "capabilities": [],
    "exclusions": {"qsh_words": [], "none_words": [], "conflict_words": []},
}


def write_mini_defs(folder):
    """MINI_DEFS를 <folder>/mini-techs.json에 쓴다. -> 그 경로"""
    path = os.path.join(folder, "mini-techs.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(MINI_DEFS, f, ensure_ascii=False, indent=1)
    return path


# ---- 합성 레포의 커밋 목록(build_person의 커밋 목록 자리에 넣는다)
# prefix는 커밋 제목 앞말("<prefix> init")이다. cat_prog_deploy가 같은 (시각, 제목)을 레포가 달라도 한 번만 세므로 레포마다 다르게 준다.
# folder를 주면 모든 경로 앞에 "<folder>/"를 붙인다(모노레포 시험).
REACT_PKG = '{"dependencies": {"react": "18.2.0", "next": "14.2.0"}}\n'
REACT_HOME = """import { useState } from 'react';

export default function Home() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const load = async () => {
    setLoading(true);
    try {
      await fetch('/api/items');
    } catch (e) {
      setError('실패');
    } finally {
      setLoading(false);
    }
  };
  const weather = () => fetch('https://api.open-meteo.com/v1/forecast');
  return (
    <div>
      {loading && <p>로딩</p>}
      {error && <p>{error}</p>}
      <button onClick={load}>a</button>
      <button onClick={weather}>b</button>
    </div>
  );
}
"""


def react_web(prefix="web", date="2026-02-01", folder=""):
    """React·Next.js 웹 레포: package.json(react·next 의존성)과 화면 src/pages/Home.jsx를 내 커밋 하나로 넣는다.
    Home은 /api/items를 로딩 표시·보이는 실패 처리와 함께 부르고, 외부 주소(api.open-meteo.com)는 처리 없이 부른다(버튼 onClick 2개).
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    files = {"package.json": REACT_PKG, "src/pages/Home.jsx": REACT_HOME}
    if folder:
        files = {"%s/%s" % (folder, p): t for p, t in files.items()}
    return [(OWN, "%s init" % prefix, files, date)]


RN_PKG = '{"dependencies": {"react-native": "0.74.0", "expo": "51.0.0"}}\n'
RN_APP_JSON = '{"expo": {"name": "app"}}\n'
RN_APP = """import React from 'react';
import { Button } from 'react-native';

export default function App() {
  const go = () => fetch('/v1/items');
  return <Button onPress={go} title="go" />;
}
"""


def rn_app(prefix="app", date="2026-02-02", folder=""):
    """Expo·React Native 앱 레포: package.json(react-native·expo 의존성)·app.json(expo 설정)과 화면 App.js를 내 커밋 하나로 넣는다.
    App은 /v1/items를 부르는 이름 있는 처리 함수 go를 버튼 onPress 하나에 붙인다(로딩 표시·실패 처리 없음).
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    files = {"package.json": RN_PKG, "app.json": RN_APP_JSON, "App.js": RN_APP}
    if folder:
        files = {"%s/%s" % (folder, p): t for p, t in files.items()}
    return [(OWN, "%s init" % prefix, files, date)]


EXPRESS_PKG = '{"dependencies": {"express": "4.19.2", "mongoose": "8.4.0", "node-cron": "3.0.3", "bull": "4.12.9"}}\n'


def express_api(prefix="api", date="2026-02-03", routes=60, schedule=True, queue=True, fail=True, folder=""):
    """Express·Mongoose API 레포: package.json(express·mongoose·node-cron·bull 의존성)과 server.js를 내 커밋 하나로 넣는다.
    server.js는 GET 라우트 routes개(/items0, /items1, …)를 두고, 핸들러마다 Item.find로 DB까지 이어진다(routes 60이면 내 백엔드 코드 50줄 이상).
    schedule이면 node-cron 정해진 시간 작업(cron.schedule), queue면 bull 큐 작업(new Queue + q.process)을 그 뒤에 둔다.
    작업 몸통은 Item.deleteMany이고, fail이면 try/catch(console.error)로 감싼다(줄을 나눠). 끝은 app.listen(3000)이다.
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    body = (["  try {", "    await Item.deleteMany({ old: true });", "  } catch (e) {", "    console.error(e);", "  }"] if fail
            else ["  await Item.deleteMany({ old: true });"])
    lines = ["const express = require('express')", "const mongoose = require('mongoose')", "const cron = require('node-cron')",
             "const Queue = require('bull')", "const Item = mongoose.model('Item', new mongoose.Schema({ name: String }))", "const app = express()"]
    lines += ["app.get('/items%d', async (req, res) => { const rows = await Item.find(); res.json(rows); });" % i for i in range(routes)]
    if schedule:
        lines += ["cron.schedule('0 * * * *', async () => {", *body, "});"]
    if queue:
        lines += ["const q = new Queue('mail');", "q.process(async (job) => {", *body, "});"]
    lines.append("app.listen(3000);")
    files = {"package.json": EXPRESS_PKG, "server.js": "\n".join(lines) + "\n"}
    if folder:
        files = {"%s/%s" % (folder, p): t for p, t in files.items()}
    return [(OWN, "%s init" % prefix, files, date)]


FASTAPI_REQ = "fastapi==0.111.0\nsqlalchemy==2.0.30\n"
FASTAPI_HEAD = """from fastapi import Depends, FastAPI
from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

engine = create_engine('sqlite:///./app.db')
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()


class Item(Base):
    __tablename__ = 'items'
    id = Column(Integer, primary_key=True)
    name = Column(String)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


app = FastAPI()
"""


def fastapi_api(prefix="py", date="2026-02-04", folder=""):
    """FastAPI·SQLAlchemy API 레포: requirements.txt(fastapi·sqlalchemy 의존성)와 main.py를 내 커밋 하나로 넣는다.
    main.py는 SQLAlchemy 모델 Item·세션 get_db 뒤에 GET 라우트 20개(@app.get('/items0'), …)를 두고, 핸들러마다
    db.query(Item).all()로 DB까지 이어진다(내 백엔드 코드 50줄 이상).
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    routes = "".join("\n\n@app.get('/items%d')\ndef items%d(db: Session = Depends(get_db)):\n    return db.query(Item).all()\n" % (i, i)
                     for i in range(20))
    files = {"requirements.txt": FASTAPI_REQ, "main.py": FASTAPI_HEAD + routes}
    if folder:
        files = {"%s/%s" % (folder, p): t for p, t in files.items()}
    return [(OWN, "%s init" % prefix, files, date)]


CELERY_REQ = "django==5.0.6\ncelery==5.4.0\n"
CELERY_MODELS = """from django.db import models


class Item(models.Model):
    name = models.CharField(max_length=100)
    old = models.BooleanField(default=False)
"""
CELERY_APP = """import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'proj.settings')
app = Celery('proj')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
"""
CELERY_SETTINGS = "INSTALLED_APPS = ['app']\nCELERY_TIMEZONE = 'UTC'\n"
CELERY_BEAT = """{
    'cleanup-every-hour': {
        'task': 'app.tasks.cleanup',
        'schedule': 3600.0,
    },
}
"""


def celery_api(prefix="api", date="2026-02-04", beat="celery", retry=True):
    """Django·Celery API 레포: requirements.txt(django·celery 의존성), 앱 app(models·views·urls·tasks), 프로젝트 proj(celery.py와 설정)를
    내 커밋 하나로 넣는다. 함수 뷰 60개(item_list0, …)가 Item.objects로 DB까지 이어지고 app/urls.py가 뷰를 잇는다(내 백엔드 코드 50줄 이상).
    app/tasks.py의 Celery 작업 cleanup(@shared_task)은 오래된 Item을 지운다. retry면 데코레이터에 autoretry_for=(Exception,),
    max_retries=3을 단다(실패 처리). proj/celery.py는 Celery 앱이다.
    beat는 cleanup을 정해진 시간에 돌리는 beat 일정의 자리다. "celery"는 proj/celery.py의 app.conf.beat_schedule, "settings"는
    proj/settings.py(설정 파일)의 CELERY_BEAT_SCHEDULE, "package"는 settings 패키지(proj/settings/__init__.py·base.py)의 base.py
    CELERY_BEAT_SCHEDULE이다. None이면 beat 일정이 없다.
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    views = "".join("def item_list%d(request):\n    return JsonResponse(list(Item.objects.values()), safe=False)\n\n\n" % i for i in range(60))
    urls = "".join("    path('items%d/', views.item_list%d),\n" % (i, i) for i in range(60))
    task = "(autoretry_for=(Exception,), max_retries=3)" if retry else ""
    files = {"requirements.txt": CELERY_REQ, "app/__init__.py": "", "app/models.py": CELERY_MODELS,
             "app/views.py": "from django.http import JsonResponse\n\nfrom .models import Item\n\n\n" + views,
             "app/urls.py": "from django.urls import path\n\nfrom . import views\n\nurlpatterns = [\n" + urls + "]\n",
             "app/tasks.py": ("from celery import shared_task\n\nfrom .models import Item\n\n\n@shared_task%s\ndef cleanup():\n"
                              "    Item.objects.filter(old=True).delete()\n" % task),
             "proj/__init__.py": "", "proj/celery.py": CELERY_APP + ("\napp.conf.beat_schedule = " + CELERY_BEAT if beat == "celery" else "")}
    settings = CELERY_SETTINGS + ("\nCELERY_BEAT_SCHEDULE = " + CELERY_BEAT if beat in ("settings", "package") else "")
    if beat == "package":
        files.update({"proj/settings/__init__.py": "from .base import *  # noqa: F401,F403\n", "proj/settings/base.py": settings})
    else:
        files["proj/settings.py"] = settings
    return [(OWN, "%s init" % prefix, files, date)]


SPRING_GRADLE = """plugins {
    id 'java'
    id 'org.springframework.boot' version '3.3.0'
}

dependencies {
    implementation 'org.springframework.boot:spring-boot-starter-web'
    implementation 'org.springframework.boot:spring-boot-starter-data-jpa'
}
"""
SPRING_DIR = "src/main/java/com/shop/api/"
SPRING_APP = """package com.shop.api;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@EnableAsync
@EnableScheduling
public class ApiApplication {
    public static void main(String[] args) {
        SpringApplication.run(ApiApplication.class, args);
    }
}
"""
SPRING_ITEM = """package com.shop.api;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.Id;

@Entity
public class Item {
    @Id
    @GeneratedValue
    private Long id;
    private String name;
    private boolean old;
}
"""
SPRING_REPO = """package com.shop.api;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ItemRepository extends JpaRepository<Item, Long> {
}
"""


def spring_api(prefix="api", date="2026-02-05", routes=20, jobs=(("async", True), ("schedule", True))):
    """Spring Boot API 레포: build.gradle(spring-boot web·data-jpa)과 src/main/java/com/shop/api의 자바 파일을 내 커밋 하나로 넣는다.
    ApiApplication은 @EnableAsync·@EnableScheduling을 켠다. ItemController는 GET 라우트 routes개(/items0, …)를 두고, 핸들러마다
    itemRepository.findAll()로 DB까지 이어진다(routes 20이면 내 백엔드 코드 50줄 이상).
    ItemJobs는 jobs = ((종류, 실패 처리), ...)를 그 차례로 둔다. 종류 "async"는 @Async, "schedule"은 @Scheduled(cron = ...) 메서드이고
    (job0, job1, …), 몸통은 itemRepository.deleteAll()이다. 실패 처리가 참이면 몸통을 try/catch(System.err.println)로 감싼다(줄을 나눠).
    -> 커밋 목록 [(OWN, "<prefix> init", {경로: 글}, date)]"""
    ctrl = ["package com.shop.api;", "", "import java.util.List;", "", "import org.springframework.web.bind.annotation.GetMapping;",
            "import org.springframework.web.bind.annotation.RestController;", "", "@RestController", "public class ItemController {",
            "    private final ItemRepository itemRepository;", "", "    public ItemController(ItemRepository itemRepository) {",
            "        this.itemRepository = itemRepository;", "    }"]
    for i in range(routes):
        ctrl += ["", '    @GetMapping("/items%d")' % i, "    public List<Item> items%d() {" % i, "        return itemRepository.findAll();", "    }"]
    work = ["package com.shop.api;", "", "import org.springframework.scheduling.annotation.Async;",
            "import org.springframework.scheduling.annotation.Scheduled;", "import org.springframework.stereotype.Component;", "",
            "@Component", "public class ItemJobs {", "    private final ItemRepository itemRepository;", "",
            "    public ItemJobs(ItemRepository itemRepository) {", "        this.itemRepository = itemRepository;", "    }"]
    for i, (kind, fail) in enumerate(jobs):
        body = (["        try {", "            itemRepository.deleteAll();", "        } catch (Exception e) {", "            System.err.println(e);", "        }"]
                if fail else ["        itemRepository.deleteAll();"])
        work += ["", "    @Async" if kind == "async" else '    @Scheduled(cron = "0 0 * * * *")', "    public void job%d() {" % i, *body, "    }"]
    files = {"build.gradle": SPRING_GRADLE, SPRING_DIR + "ApiApplication.java": SPRING_APP, SPRING_DIR + "Item.java": SPRING_ITEM,
             SPRING_DIR + "ItemRepository.java": SPRING_REPO, SPRING_DIR + "ItemController.java": "\n".join(ctrl + ["}"]) + "\n",
             SPRING_DIR + "ItemJobs.java": "\n".join(work + ["}"]) + "\n"}
    return [(OWN, "%s init" % prefix, files, date)]

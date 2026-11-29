"""B8 기술 꼬리표(s2/techtags.py, 2판 고침 1) 시험.

- 순수 함수·상수와 진짜 정의 읽기(defs.load())는 같은 프로세스에서 부른다(techtags 맨 위는 depnames·cat_ai_rules만 부름).
- CLI(python3 -I -B techtags.py P01 [<정의 경로>])는 합성 사람(s2fixture.build_person)에 추출기·마무리를 돌린 뒤 새 하위
  프로세스로 돌린다. 정의 경로를 주지 않으면 진짜 defs/techs.json을 읽는다.
- 정의는 합성 정의(s2fixture.MINI_DEFS)와 진짜 정의뿐이다. 레포·글은 모두 지어낸 것이다. 네트워크는 쓰지 않는다.
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "s2"))
sys.path.insert(0, os.path.join(HERE, ".."))

import cat_ai_rules as AIR  # noqa: E402  re만 부르는 순수 모듈
import defs  # noqa: E402
import techtags as T  # noqa: E402
from s2fixture import (MINI_DEFS, MINI_VERSION, OTHER, OWN, build_person, express_api, out_json, probe,  # noqa: E402
                       react_web, run_rules, run_s2, write_mini_defs)


def _sorted(names):
    return sorted(names, key=lambda s: (s.casefold(), s))


def _ai_providers():
    """cat_ai 규칙 표(cat_ai_rules)가 내는 AI 제공자 이름 모두(pairs_by_repo의 '/' 앞 자리)."""
    names = {t[1] for t in AIR.PY_API} | {v[0] for v in AIR.LC_CTOR.values()} | {b for _, b in AIR.AI_HOSTS}
    names |= set(AIR.JS_PKG.values()) | {b for _, b in AIR.JS_PKG_PREFIX} | {b for _, b in AIR.JVM_PKG} | {b for _, b in AIR.DART_PKG}
    names |= {c for _, _, c, _ in AIR.PY_SUFFIX}
    for table in (AIR.JS_CALLS, AIR.JVM_CALLS, AIR.DART_CALLS):
        for _, need, fixed, _ in table:
            names |= set(need or ()) | ({fixed} if fixed else set())
    return names


# 진짜 정의에서 풀리지 않는 cat_ai 제공자 이름(검토한 목록, 2026-11-29). 정의에 그 기술이 없다. Hugging Face API(추론 API)는
# Hugging Face Transformers(라이브러리)가 아니라서 둔다. Vertex AI는 여러 회사 모델을 올리는 곳이라 한 기술로 잇지 않는다(사용자 결정).
# Azure OpenAI·TensorFlow.js·TensorFlow Lite는 NATIVE_ALIAS로 OpenAI·TensorFlow에 잇는다(사용자 결정, 2026-11-29).
# 새 이름이 풀리지 않으면 이 시험이 실패한다(NATIVE_ALIAS나 정의를 고칠 일).
AI_UNRESOLVED = ['AWS Bedrock', 'Cohere', 'DeepFace(로컬)', 'DeepSeek', 'EasyOCR(로컬)', 'ElevenLabs', 'Google Cloud NL',
                 'Google Cloud Speech', 'Google Cloud TTS', 'Google Cloud Vision', 'Groq', 'Hugging Face API', 'HyperCLOVA X', 'Instructor(LLM)',
                 'Kakao Brain', 'LiteLLM', 'ML Kit(로컬)', 'MediaPipe(로컬)', 'Mistral', 'Naver Clova AI', 'ONNX(로컬)', 'OpenRouter', 'Perplexity',
                 'Replicate', 'Stability', 'Tesseract(로컬)', 'Together', 'Upstage', 'Vercel AI SDK', 'Vertex AI', 'Whisper(로컬)', 'face-api(로컬)',
                 'pyannote(로컬)', 'xAI']
NATIVE_ALIAS_WANT = {"Gemini": "Gemini API", "Azure OpenAI": "OpenAI", "TensorFlow.js": "TensorFlow", "TensorFlow Lite": "TensorFlow"}


class TechTagsPureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="lv-techtags-")
        cls.D = defs.load(write_mini_defs(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_mini_defs_pass_a_validate(self):              # R4: 합성 정의도 A 꼴
        self.assertEqual(defs.validate(MINI_DEFS), [])
        self.assertEqual(self.D.canonical("OpenAI API"), "OpenAI")
        self.assertEqual(self.D.dict_version, MINI_VERSION)

    def test_canon(self):
        self.assertEqual([T.canon(self.D, x) for x in ("openai", "Mongo", "OpenAI(로컬)", "ECS")], ["OpenAI", "MongoDB", "OpenAI", None])

    def test_units(self):
        u = T.Units("01-mono", ["api", "web"])
        self.assertEqual(u.keys, ["01-mono/api", "01-mono/web"])
        self.assertEqual(u.folders, {"01-mono/api": "api", "01-mono/web": "web"})
        self.assertEqual(u.of("api/src/a.js"), ["01-mono/api"])
        self.assertEqual(u.of(".github/workflows/d.yml"), ["01-mono/api", "01-mono/web"])       # 어느 빌드 폴더에도 없음 = 공유
        self.assertEqual(u.of("apix/a.js"), ["01-mono/api", "01-mono/web"])                     # 폴더 이름의 앞부분만 같으면 그 폴더가 아님
        self.assertEqual(T.Units("01-one", [""]).keys, ["01-one"])
        self.assertEqual(T.Units("01-one", ["server"]).of("README.md"), ["01-one"])
        self.assertEqual(T.Units("01-one", ["server"]).folders, {"01-one": ""})
        self.assertEqual(T.Units("01-x", []).keys, ["01-x"])
        w = T.Units("01-ws", ["", "packages/a"])
        self.assertEqual(w.keys, ["01-ws", "01-ws/packages/a"])
        self.assertEqual((w.of("packages/a/x.js"), w.of("src/y.js")), (["01-ws/packages/a"], ["01-ws"]))
        self.assertEqual(T.build_roots([{"path": "api/pom.xml", "kind": "config"}, {"path": "web/package.json", "kind": "config"},
                                        {"path": "web/node_modules/x/package.json", "kind": "vendor"},
                                        {"path": "api/src/A.java", "kind": "code"}]), ["api", "web"])
        self.assertEqual(T.build_roots([{"path": "package.json", "kind": "config"}, {"path": "requirements.txt", "kind": "config"},
                                        {"path": "svc/App.csproj", "kind": "other"}, {"path": "dist/package.json", "kind": "generated"}]),
                         ["", "svc"])

    def test_code_tags_my_lines_only(self):
        det = T.index_detect(self.D)
        PKG = '{\n  "dependencies": {\n    "express": "4.0.0",\n    "mongoose": "8.0.0"\n  }\n}\n'
        self.assertEqual(T.code_tags("api/package.json", PKG, {3}, det), [("Express", 3, "dep")])          # 4줄(mongoose)은 남의 줄
        self.assertEqual(T.code_tags("app/application.yml", "spring:\n  data:\n    mongodb:\n      uri: MONGODB+SRV://x\n", {4}, det),
                         [("MongoDB", 4, "config")])
        self.assertEqual(T.code_tags("api/Dockerfile", "FROM x\nRUN y\n", {2}, det), [("Docker", 2, "file")])
        NB = '{\n "cells": [\n  {\n   "cell_type": "code",\n   "source": [\n    "import openai\\n",\n    "x = 1"\n   ]\n  }\n ]\n}\n'
        self.assertEqual(T.code_tags("n.ipynb", NB, {6}, det), [("OpenAI", 6, "import")])
        self.assertEqual(T.code_tags("a.py", "from fastapi import FastAPI\n", set(), det), [])
        # 줄 차례, 같은 (이름, 줄, how)는 한 번(React Native는 react-native 줄과 react-native-* 줄 둘 다에 맞음)
        RN = '{"dependencies": {"react-native": "0.74.0"}}\n'
        self.assertEqual(T.code_tags("package.json", RN, {1}, det), [("React Native", 1, "dep")])
        JS = "import x from './x';\nimport { S3Client } from '@aws-sdk/client-s3';\nconst r = require('react');\n"
        self.assertEqual(T.code_tags("web/a.js", JS, {1, 2, 3}, det), [("S3", 2, "import"), ("React", 3, "import")])

    def test_code_repo_skips_files_without_my_lines_before_globs(self):
        # 큰 레포(30만 파일)에서 느리지 않게: 내 커밋이 건드리지 않았고(own_touched 밖) 내 줄 범위(my_ranges)도 없는 파일은 detect.files
        # glob을 맞춰 보기 전에 건너뛴다. 그런 파일은 own_lines가 빈 set이라 앞판에도 꼬리표가 없었다(꼬리표·근거는 그대로).
        det = T.index_detect(self.D)
        calls, real = [], det.file_names
        det.file_names = lambda p: calls.append(p) or real(p)
        files = [{"path": "assets/img%05d.png" % i, "kind": "other", "size": 10, "my_ranges": None} for i in range(2000)]
        files += [{"path": "Dockerfile", "kind": "other", "size": 20, "my_ranges": [[2, 2]]},         # 내 줄 범위가 있음
                  {"path": "deploy/Dockerfile", "kind": "other", "size": 20, "my_ranges": []},      # 남의 파일(범위 빔, 안 건드림)
                  {"path": "api/Dockerfile", "kind": "other", "size": 20, "my_ranges": None}]       # 내 커밋이 건드림(색인이 blame 안 함)

        class Repo:
            pass

        class Cx:
            own_touched = {"api/Dockerfile"}

            def own_lines(self, path):           # RepoCtx.own_lines와 같은 뜻의 합성 값
                return {"Dockerfile": {2}, "api/Dockerfile": {1}}.get(path, set())

            def texts(self, paths):
                return {p: "FROM x\nRUN y\n" for p in paths}

        repo = Repo()
        repo.files = files
        tags = T._Tags(self.D)
        T._code_repo(repo, Cx(), T.Units("01-big", [""]), det, tags, lambda f: f["kind"])
        self.assertEqual(sorted(set(calls)), ["Dockerfile", "api/Dockerfile"])            # glob을 맞춰 본 경로는 내 줄이 있을 수 있는 둘뿐
        self.assertEqual(tags.evidence, {"01-big": {"Docker": [{"path": "Dockerfile", "line": 2, "how": "file"},
                                                               {"path": "api/Dockerfile", "line": 1, "how": "file"}]}})

    def test_index_detect_rules(self):
        """잴 수 없는(detectable 거짓) 기술의 detect 줄은 꼬리표를 내지 않는다(Review Focus 2). 모르는 접두어는 ValueError."""
        data = copy.deepcopy(MINI_DEFS)
        figma = next(t for t in data["techs"] if t["name"] == "Figma")
        figma["detect"]["deps"] = ["npm:figma-api"]
        self.assertEqual(defs.validate(data), [])
        det = T.index_detect(defs.Defs(data))
        self.assertEqual(T.code_tags("package.json", '{"dependencies": {"figma-api": "1.0.0"}}\n', {1}, det), [])
        figma["detect"]["deps"] = ["cargo:figma"]
        with self.assertRaises(ValueError):
            T.index_detect(defs.Defs(data))

    def test_branch_repos(self):
        d = {"backend_a": {"variables": {"backend.was.WAS4": {"by_repo": {"r1": {"score": 1}, "r2": {"score": 1}, "r3": {"score": 0}},
                                                             "detail_by_repo": {"r1": {"branches": ["schedule"]}, "r2": {"branches": ["async"]},
                                                                                "r3": {"jobs": 1}}}}},
             "backend_b": {"variables": {"backend.extras.EXT2": {"by_repo": {"r1": 0, "r2": 2}},
                                         "backend.api.API7": {"by_repo": {"r1": "1/2", "r3": "0/0"}}}},
             "fe": {"variables": {"api_calls": {"external_keys_by_repo": {"r4": ["ab12cd34"]}}}, "stats": {"mobile": {"repos": ["r5"]}}},
             "de": {"variables": {"dataeng.extras": {"by_tech": {"Snowflake": {"repos": ["r6"]}, "Kafka": {"repos": ["r7"]}}}}},
             "ai": {"variables": {"ai.integrations": {"pairs_by_repo": {"r8": ["OpenAI/chat"], "r9": ["YOLO(로컬)/vision"]},
                                                      "parts": {"local_pairs": ["YOLO(로컬)/vision"]}},
                                  "ai.techniques": {"techs_by_repo": {"r10": ["model_training"], "r11": ["fine_tuning"], "r12": ["data_versioning"]}}}}}
        self.assertEqual(T.branch_repos(d), {
            "B": {"async": ["r2"], "batch": ["r1"], "realtime": ["r2"], "external": ["r1"]},
            "F": {"external": ["r4"], "mobile": ["r5"]}, "E": {"dataplatform": ["r6"]},
            "A": {"llm": ["r11", "r8"], "ml": ["r10", "r12", "r9"], "finetune_serving": ["r11"], "mlops": ["r12"], "vision": ["r9"]}})
        self.assertEqual(T.branch_repos({}), {c: {b: [] for cc, b in T.BRANCH_KEYS if cc == c} for c in "BFEA"})   # 재료가 없으면 빈 목록

    def test_kind_units_union_and_language_members(self):
        k = T.kind_units({"D": {"MySQL": ["r1"], "PostgreSQL": ["r2"]}}, {"Java": ["r1", "r3"]}, self.D)
        self.assertEqual((k["D"]["rdbms"], k["L"]["language"], k["F"]["baas"], k["E"]), (["r1", "r2"], ["r1", "r3"], [], {}))
        self.assertNotIn("ai_tool", k["A"])

    def test_static_detectable(self):   # Review Focus 2(작업자 쪽): 잴 수 없는 이름은 detectable에 없다
        det = T.static_detectable(self.D)
        self.assertIn("React", det["F"]); self.assertNotIn("Cursor", det["A"]); self.assertNotIn("Aurora", det["D"])
        self.assertFalse(any("Figma" in v for v in det.values()))
        self.assertIn("Kotlin", det["B"]); self.assertNotIn("Swift", det["B"]); self.assertIn("Swift", det["F"])
        self.assertLessEqual({"Java", "JavaScript", "Kotlin", "Python", "Swift", "TypeScript"}, set(det["O"]))
        self.assertLessEqual({"AWS", "S3", "Vercel", "Docker", "GitHub Actions"}, set(det["O"])); self.assertIn("S3", det["B"])
        self.assertEqual(det["L"], ["Java", "JavaScript", "Kotlin", "Python", "Swift", "TypeScript"])
        self.assertEqual(sorted(det), sorted("LOBEDFA"))
        self.assertTrue(all(v == _sorted(set(v)) for v in det.values()))

    def test_real_defs_tag_python_s3_sdk(self):             # 최종 검토 고침: 진짜 정의에서 boto3.client('s3')·resource("s3")로 쓴 S3(Django·FastAPI 업로드)는 config 꼬리표
        det = T.index_detect(defs.load())
        PY = "import boto3\ns3 = boto3.client('s3')\nbucket = boto3.resource(\"s3\").Bucket('b')\nsqs = boto3.client('sqs')\n"
        self.assertEqual(T.code_tags("app/storage.py", PY, {1, 2, 3, 4}, det), [("S3", 2, "config"), ("S3", 3, "config")])
        self.assertEqual(T.code_tags("app/storage.py", PY, {1, 4}, det), [])     # boto3만 불러온 줄·SQS 줄은 S3가 아니다(남의 줄은 보지 않음)
        self.assertEqual(T.code_tags("app/storage.py", "S3 = BOTO3.CLIENT('S3')\n", {1}, det), [("S3", 1, "config")])   # 대소문자를 가리지 않음

    def test_real_defs_resolve_native_names(self):          # 진짜 defs.load()(A3·A4): R17·R30·R38
        R = defs.load()
        self.assertEqual([n for n in T.REQUIRED_NATIVE if T.canon(R, n) is None], [])
        self.assertEqual([n for n in T.O_EVIDENCE_NATIVE if "O" not in R.techs[T.canon(R, n)]["categories"]], [])
        self.assertEqual([n for n in T.O_EVIDENCE_NATIVE if not R.techs[T.canon(R, n)]["detectable"]], [])
        self.assertIn("Firebase Hosting", T.O_EVIDENCE_NATIVE); self.assertNotIn("Firebase", T.O_EVIDENCE_NATIVE)       # R30: 배포 근거의 이름은 Hosting
        self.assertEqual((set(R.techs["Firebase"]["categories"]), R.techs["Firebase Hosting"]["categories"]), ({"D", "F"}, ["O"]))
        T.index_detect(R)                                    # 진짜 정의의 detect 글에 모르는 접두어가 없다
        # cat_ai 제공자 이름: 'Gemini'는 정의의 'Gemini API'다(NATIVE_ALIAS). 풀리는 이름은 A의 잴 수 있는 기술이고, 안 풀리는 이름은 검토한 목록이다.
        self.assertEqual(T.NATIVE_ALIAS, NATIVE_ALIAS_WANT)
        self.assertEqual(T.canon(R, "Gemini"), "Gemini API")
        # canon은 끝 '(로컬)'을 먼저 떼고 NATIVE_ALIAS를 쓴다: cat_ai가 내는 '(로컬)' 꼴도 풀린다. Vertex AI는 잇지 않는다.
        self.assertEqual([T.canon(R, n) for n in ("Azure OpenAI", "TensorFlow.js(로컬)", "TensorFlow Lite(로컬)", "TensorFlow.js", "TensorFlow Lite",
                                                  "Vertex AI")], ["OpenAI", "TensorFlow", "TensorFlow", "TensorFlow", "TensorFlow", None])
        providers = _ai_providers()
        self.assertLessEqual({"Azure OpenAI", "TensorFlow.js(로컬)", "TensorFlow Lite(로컬)"}, providers)   # 진짜 cat_ai가 내는 이름
        self.assertEqual(sorted(n for n in providers if T.canon(R, n) is None), AI_UNRESOLVED)
        self.assertEqual([n for n in providers if T.canon(R, n) and not ("A" in R.techs[T.canon(R, n)]["categories"]
                                                                       and R.techs[T.canon(R, n)]["detectable"])], [])


WF = "name: deploy\non: push\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1\n        with:\n          cluster: c\n"
API = [(OTHER, "api deps", {"requirements.txt": "fastapi\nboto3\n"}, "2026-01-02"),
       (OWN, "api code", {"main.py": "from fastapi import FastAPI\nimport boto3\napp = FastAPI()\n", "Dockerfile": "FROM python:3.12\n",
                          ".github/workflows/deploy.yml": WF}, "2026-01-03")]
SDK = [(OWN, "sdk code", {"s3.py": "import boto3\nc = boto3.client('s3')\n", "vercel.json": '{"version": 2}\n'}, "2026-01-04")]
OPS = [(OTHER, "ops docker", {"Dockerfile": "FROM nginx\n"}, "2026-01-05"), (OWN, "ops note", {"note.py": "N = 1\n"}, "2026-01-06")]
# Python LangChain으로 부른 Gemini: cat_ai는 제공자 'Gemini'(LC_CTOR)로 낸다. 진짜 정의의 import 줄(py:google.genai 등)에는 맞지 않아
# 코드 꼬리표가 없고, 'Gemini API'는 그 쌍으로만 붙는다.
GEMINI = [(OWN, "gemini chat", {"requirements.txt": "langchain-google-genai==2.0.0\n",
                                "bot.py": ("from langchain_google_genai import ChatGoogleGenerativeAI\n\n\n"
                                           "def answer(q):\n    llm = ChatGoogleGenerativeAI(model='gemini-1.5-flash')\n    return llm.invoke(q)\n")},
           "2026-01-08")]
# Azure OpenAI(LangChain AzureChatOpenAI → cat_ai 제공자 'Azure OpenAI')와 TensorFlow.js(@tensorflow/tfjs의 tf.loadLayersModel →
# 'TensorFlow.js(로컬)'): NATIVE_ALIAS로 정의의 OpenAI·TensorFlow 꼬리표가 붙는다(사용자 결정, 2026-11-29)
AZURE = [(OWN, "azure chat", {"requirements.txt": "langchain-openai==0.2.0\n",
                              "bot.py": ("from langchain_openai import AzureChatOpenAI\n\n\n"
                                         "def answer(q):\n    llm = AzureChatOpenAI(azure_deployment='chat')\n    return llm.invoke(q)\n")},
          "2026-01-14")]
TFJS = [(OWN, "tfjs model", {"package.json": '{"dependencies": {"@tensorflow/tfjs": "4.20.0", "react": "18.2.0"}}\n',
                             "src/model.js": ("import * as tf from '@tensorflow/tfjs';\n\n"
                                              "export async function predict(x) {\n  const model = await tf.loadLayersModel('/model/model.json');\n"
                                              "  return model.predict(x);\n}\n")},
         "2026-01-15")]
# 받은 레포의 .env 파일은 이름·.gitignore 여부·커밋 기록만 본다(사용자 결정 2026-11-26). 내용(설정 글·import 꼴 줄)은 읽지 않는다.
ENV = [(OWN, "env files", {".env.example": "MONGO_URL=mongodb://localhost/app\nimport openai\n",
                           ".envrc": "export DATABASE_URL=jdbc:mysql://localhost/app\n",
                           "conf/.env.local": "PG=mongodb+srv://u@h/app\n", "main.py": "N = 1\n"}, "2026-01-09")]
# ssh·scp로 서버(EC2 등)에 올리는 배포: 대상을 모른다(부록 A 23번). 배포 항목은 ssh 배포 액션 둘(대상 이름 [])이다.
SCP_WF = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
          "      - uses: appleboy/scp-action@v0.1.7\n        with:\n          host: h\n          source: build/\n          target: /srv/app\n"
          "      - uses: appleboy/ssh-action@v1\n        with:\n          host: h\n          script: cd /srv/app && docker compose up -d\n")
EC2 = [(OWN, "ec2 ship", {".github/workflows/ship.yml": SCP_WF}, "2026-01-10")]
ECS = [(OWN, "ecs ship", {".github/workflows/deploy.yml": WF}, "2026-01-11")]
# 남의 줄인 ssh 배포(센 근거가 아님): 워크플로를 남이 썼고 나는 다른 파일만 썼다
EC2_OTHER = [(OTHER, "ec2 ship", {".github/workflows/ship.yml": SCP_WF}, "2026-01-12"), (OWN, "note", {"note.py": "N = 1\n"}, "2026-01-13")]
# 프로브: argv[1] = s2 코드 폴더
PROBE_DEPLOY = ("import json, sys; sys.path.insert(0, sys.argv[1]); import cat_prog_deploy as C, techtags as T; "
                "names = {n for _, ns in C.PROVIDERS for n in ns} | {n for ns in C.RULE_PROVIDERS.values() for n in ns}; "
                "print(json.dumps([sorted(names | {'GitHub Actions', 'Docker'}), list(T.O_EVIDENCE_NATIVE)]))")
PROBE_CONST = ("import json, sys; sys.path.insert(0, sys.argv[1]); import backend_gate as G, cat_de as E, cat_ai_rules as A, techtags as T; "
               "print(json.dumps([[T.GATE_FW, G.FW_NAME], [list(T.BUILD_FILES), list(G.NODE_BUILD + G.JVM_BUILD + G.PY_BUILD + tuple(G.OTHER_BUILD))], "
               "[list(T.DE_TECHS), list(E.TECHS)], [sorted(T.TECH_LLM), sorted(A.TECH_LLM)], [sorted(T.TECH_ML), sorted(A.TECH_ML)]]))")


class TechTagsRepoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-techtags-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_my_lines_only_and_o_from_deploy_evidence(self):
        home = build_person(self.tmp, [("web", react_web()), ("api", API), ("sdk", SDK), ("ops", OPS)]); run_rules(home)
        run_s2(home, "techtags.py", write_mini_defs(self.tmp)); t = out_json(home, "tags.json")
        self.assertEqual(t["schema"], "lv-stat-tags/1")
        self.assertEqual(t["used"]["F"], {"React": ["01-web"], "Next.js": ["01-web"]})
        self.assertEqual(t["used"]["B"]["FastAPI"], ["02-api"])              # 의존성 줄은 남의 것, import 줄이 내 것
        self.assertEqual(t["used"]["B"]["S3"], ["02-api", "03-sdk"])          # import boto3: S3의 B 쪽
        self.assertEqual(t["used"]["O"]["Docker"], ["02-api"])                # 04-ops의 Dockerfile은 남의 것
        self.assertEqual(t["used"]["O"]["AWS"], ["02-api"])                   # 배포 근거로만(03-sdk의 boto3는 아님)
        self.assertNotIn("S3", t["used"]["O"])                                 # S3로 내보낸 근거 없음
        self.assertEqual(t["used"]["O"]["Vercel"], ["03-sdk"])
        self.assertEqual(t["used"]["O"]["GitHub Actions"], ["02-api"])
        self.assertIn("ECS", t["unmapped"])
        self.assertEqual(t["languages"]["JavaScript"], ["01-web"])
        self.assertEqual(t["kinds"]["F"]["frontend_framework"], ["01-web"])
        self.assertEqual(t["units"], {k: [k] for k in t["repos"]})            # 빌드 폴더가 둘 이상인 레포 없음
        self.assertEqual(t["folders"], {k: "" for k in t["repos"]})
        self.assertEqual(t["repos"], ["01-web", "02-api", "03-sdk", "04-ops"])
        self.assertLessEqual({"React", "FastAPI", "Docker", "AWS", "S3"}, set(t["usedTechs"]))
        self.assertEqual(t["dictVersion"], MINI_VERSION)
        self.assertEqual(t["detectable"], T.static_detectable(defs.load(write_mini_defs(self.tmp))))
        self.assertEqual(t["evidence"]["02-api"]["FastAPI"], [{"path": "main.py", "line": 1, "how": "import"}])
        self.assertEqual(t["unknownTarget"], {"O": []})                       # 센 배포 근거는 모두 대상을 앎(ECS·Vercel). 칸은 늘 있다

    def test_unknown_deploy_targets_are_listed(self):
        # 센 배포 근거(cls deploy·내 줄) 중 대상을 모르는 것(규칙 끝 마디가 UNKNOWN_TARGET이거나 providers가 빔)의 단위(부록 A 23번):
        # scp·ssh 액션으로 EC2에 올린 레포는 unknownTarget.O에 들고, O 이름은 GitHub Actions뿐이다(AWS 없음). 대상을 아는 ECS 레포와
        # 남이 쓴 ssh 배포 레포(센 근거가 아님)는 들지 않는다. B11이 이 단위의 detectable[O] 클라우드 이름을 모름으로 돌린다.
        home = build_person(self.tmp, [("ec2", EC2), ("ecs", ECS), ("other", EC2_OTHER)]); run_rules(home)
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ec2"]["items"]
        self.assertEqual([(i["cls"], i["rule"], i["providers"], i["mine"][0]) for i in items if i["cls"] == "deploy"],
                         [("deploy", "deploy.wf.uses.ssh-deploy-action@spike1", [], True)] * 2)     # 앞 조건: 대상을 모르는 센 근거 둘
        run_s2(home, "techtags.py", write_mini_defs(self.tmp)); t = out_json(home, "tags.json")
        self.assertEqual(t["unknownTarget"], {"O": ["01-ec2"]})
        self.assertEqual(t["used"]["O"], {"AWS": ["02-ecs"], "GitHub Actions": ["01-ec2", "02-ecs"]})

    def test_monorepo_tags_by_build_folder(self):           # R20
        MONO = express_api(prefix="mono api", folder="api") + react_web(prefix="mono web", folder="web")
        home = build_person(self.tmp, [("mono", MONO)]); run_rules(home); run_s2(home, "techtags.py", write_mini_defs(self.tmp))
        t = out_json(home, "tags.json")
        self.assertEqual(t["units"], {"01-mono": ["01-mono/api", "01-mono/web"]})
        self.assertEqual(t["folders"], {"01-mono/api": "api", "01-mono/web": "web"})
        self.assertEqual(t["gate"]["passed"], ["01-mono"])
        self.assertEqual(t["used"]["B"]["Express"], ["01-mono/api"])          # import·의존성, 게이트(빌드 파일이 express인 단위)
        self.assertIn("derived", {e["how"] for e in t["evidence"]["01-mono/api"]["Express"]})
        self.assertEqual(t["used"]["F"]["React"], ["01-mono/web"])
        self.assertEqual(t["languages"]["JavaScript"], ["01-mono/api", "01-mono/web"])
        self.assertEqual({e["path"] for e in t["evidence"]["01-mono/api"]["Express"] if e["how"] == "dep"}, {"api/package.json"})

    def test_real_defs_tags_detect_strings(self):           # R3: 진짜 defs.load()의 detect 글을 그대로 읽는다
        MIX = [(OWN, "mix init", {"Dockerfile": "FROM node:20\n", ".github/workflows/d.yml": WF,
                "package.json": '{\n  "dependencies": {\n    "react-native-maps": "1.0.0",\n    "@supabase/supabase-js": "2.0.0"\n  }\n}\n',
                "pom.xml": ("<project>\n<dependencies>\n<dependency>\n<groupId>org.springframework.boot</groupId>\n"
                            "<artifactId>spring-boot-starter-web</artifactId>\n</dependency>\n</dependencies>\n</project>\n"),
                "src/main/resources/application.yml": "spring:\n  data:\n    mongodb:\n      uri: mongodb+srv://user@cluster0.example.net/app\n"},
                "2026-01-07")]
        home = build_person(self.tmp, [("mix", MIX)]); run_rules(home); run_s2(home, "techtags.py"); t = out_json(home, "tags.json")
        self.assertEqual(t["dictVersion"], defs.load().dict_version)
        self.assertEqual(t["used"]["F"]["React Native"], ["01-mix"])          # npm:react-native-*
        self.assertEqual((t["used"]["F"]["Supabase"], t["used"]["D"]["Supabase"]), (["01-mix"], ["01-mix"]))   # npm:@supabase/
        self.assertEqual(t["used"]["B"]["Spring Boot"], ["01-mix"])           # maven:org.springframework.boot:*
        self.assertEqual(t["used"]["D"]["MongoDB"], ["01-mix"])               # configs mongodb+srv://
        self.assertIn("config", {e["how"] for e in t["evidence"]["01-mix"]["MongoDB"]})
        self.assertLessEqual({"Docker", "GitHub Actions", "AWS", "ECS"}, set(t["used"]["O"]))   # glob 'Dockerfile'·'**/Dockerfile'로 죽지 않음
        self.assertIn("file", {e["how"] for e in t["evidence"]["01-mix"]["Docker"]})             # detect.files glob이 진짜로 맞음

    def test_ai_pair_gemini_tags_gemini_api(self):          # 진짜 정의: 제공자 'Gemini' → 'Gemini API'(NATIVE_ALIAS)
        home = build_person(self.tmp, [("bot", GEMINI)]); run_rules(home)
        pairs = out_json(home, "final-ai.json")["variables"]["ai.integrations"]["pairs_by_repo"]
        self.assertEqual(pairs, {"01-bot": ["Gemini/chat"]})                     # 앞 조건: cat_ai가 낸 쌍
        run_s2(home, "techtags.py"); t = out_json(home, "tags.json")
        self.assertEqual(t["used"]["A"], {"Gemini API": ["01-bot"]})
        self.assertEqual(t["evidence"]["01-bot"]["Gemini API"], [{"path": "", "line": 0, "how": "derived"}])   # 코드 꼬리표 없음
        self.assertNotIn("Gemini", t["unmapped"])
        self.assertIn("Gemini API", t["usedTechs"])

    def test_ai_pairs_azure_openai_and_tfjs_tag_defs_names(self):    # 진짜 정의: 'Azure OpenAI' → OpenAI, 'TensorFlow.js(로컬)' → TensorFlow
        home = build_person(self.tmp, [("azure", AZURE), ("tfjs", TFJS)]); run_rules(home)
        pairs = out_json(home, "final-ai.json")["variables"]["ai.integrations"]["pairs_by_repo"]
        self.assertEqual(pairs, {"01-azure": ["Azure OpenAI/chat"], "02-tfjs": ["TensorFlow.js(로컬)/model-inference"]})   # 앞 조건: cat_ai가 낸 쌍
        run_s2(home, "techtags.py"); t = out_json(home, "tags.json")
        self.assertEqual(t["used"]["A"].get("OpenAI"), ["01-azure"])
        self.assertEqual(t["used"]["A"].get("TensorFlow"), ["02-tfjs"])
        self.assertIn("derived", {e["how"] for e in t["evidence"]["01-azure"]["OpenAI"]})      # 쌍에서 끌어온 이름
        self.assertIn("derived", {e["how"] for e in t["evidence"]["02-tfjs"]["TensorFlow"]})
        self.assertFalse({"Azure OpenAI", "TensorFlow.js(로컬)"} & set(t["unmapped"]))
        self.assertLessEqual({"OpenAI", "TensorFlow"}, set(t["usedTechs"]))

    def test_env_files_are_not_read(self):                  # .env 파일은 내용을 읽지 않는다: 설정 글·import 꼴 줄이 있어도 꼬리표·근거 없음
        home = build_person(self.tmp, [("env", ENV)]); run_rules(home)
        run_s2(home, "techtags.py", write_mini_defs(self.tmp)); t = out_json(home, "tags.json")
        self.assertEqual((t["used"]["D"], t["used"]["A"]), ({}, {}))
        self.assertEqual([e for names in t["evidence"].values() for rows in names.values() for e in rows if re.search(r"(^|/)\.env", e["path"])], [])
        self.assertEqual(t["evidence"], {})

    def test_o_evidence_names_cover_deploy_tables(self):    # 하위 프로세스: cat_prog_deploy 두 표의 이름 ∪ {'GitHub Actions','Docker'} == O_EVIDENCE_NATIVE
        names, native = probe(self.tmp, PROBE_DEPLOY)
        self.assertEqual(set(native), set(names))
        self.assertEqual(native, _sorted(set(native)))                       # 정렬한 literal, 겹침 없음

    def test_constants_match_s2(self):                      # 하위 프로세스: GATE_FW·BUILD_FILES·DE_TECHS·TECH_LLM·TECH_ML이 s2 표와 같다
        for mine, s2 in probe(self.tmp, PROBE_CONST):
            self.assertEqual(mine, s2)


if __name__ == "__main__":
    unittest.main()

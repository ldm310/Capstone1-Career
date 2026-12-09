#!/usr/bin/env python3
"""lv-stat 2판 B8(고침 1): 레포·빌드 폴더마다 내 줄로 쓴 기술 꼬리표(2026-11-29).

usage: python3 -I -B techtags.py P01 [<techs.json>]  → out/<pid>/tags.json (schema lv-stat-tags/1)
- 정의는 A1 defs.load(<techs.json>)다. 경로가 없으면 defs/techs.json이다. 서비스 폴더를 sys.path 끝에 더해 build 안에서 부른다.
- 맨 위는 순수하다: json·os·re·sys·depnames·cat_ai_rules(re만 부름)만 부른다. s2lib·calc·cat_prog_deploy·backend_gate·defs는
  build·main 안에서만 부른다(같은 프로세스 시험이 s2 작업 폴더를 정하지 않고 순수 함수·상수를 쓰게).
- 재료는 마무리 파일(out/<pid>/final-*.json, calc.load)과 색인(index/<pid>/)이다. 받은 레포는 git으로 읽기만 한다.

단위(R20, 읽는 법 R35)
- 빌드 파일(BUILD_FILES와 *.csproj. vendor·generated는 뺌)이 있는 폴더가 2개 이상인 레포만 폴더마다 단위다. 키는 '<레포>/<폴더>'이고
  루트 폴더는 '<레포>'다. 1개 이하면 레포 하나가 단위다(folders 값 '').
- 경로의 단위는 그 경로를 품는 가장 긴 폴더의 단위다. 어느 폴더에도 없는 파일(루트에 빌드 파일이 없을 때의 .github/ 등)은 그 레포의
  모든 단위다. 단위는 꼬리표의 단위다. 값을 폴더마다 따로 세는 것은 B뿐이고(B11), L·O·E·D·F·A는 B9가 단위를 레포로 바꿔 센다.

코드 꼬리표(code_tags, 내 줄만)
- 읽는 파일: kind(backend_gate.kind_of)가 vendor·generated·doc·test가 아니고 MAX_READ 이하이며, 의존성 파일(depnames.dep_eco)이거나,
  import 생태계가 있고 kind가 code·notebook이거나, kind가 code·config·notebook이거나, detect.files에 맞는 파일. 경로가 ENV_FILE
  (이름이나 폴더 이름이 '.env'로 시작, cat_backend_a와 같은 꼴)에 맞는 파일은 읽지 않는다(받은 레포의 .env는 이름·.gitignore 여부·
  커밋 기록만 본다. 사용자 결정 2026-11-26).
- 내 줄은 cat_prog_deploy.RepoCtx.own_lines다(색인이 blame하지 않은 파일은 내 커밋이 건드렸으면 다시 blame한다). 없거나 비면 건너뛴다.
- 근거 넷: dep(의존성 이름의 줄이 내 줄), import(import 줄이 내 줄. code·notebook만), config(내 줄에 configs 글. 의존성 파일·code·
  config·notebook만), file(detect.files glob에 맞으면 그 파일의 첫 내 줄). (이름, 줄, how)마다 한 번, 줄 차례로 낸다.
- detect 글의 생태계는 접두어로 정한다(deps·imports 어느 칸에 있어도 같다. imports 칸의 pub: 글도 pubspec 의존성으로 맞춘다).
  모르는 접두어는 ValueError다(index_detect). 잴 수 없는(detectable 거짓) 기술의 detect 줄은 꼬리표를 내지 않는다: 그 이름이 적힌
  줄은 '모름'이다(Review Focus 2).

used[C] (C ≠ L)
- 코드 꼬리표: 그 기술의 categories 중 L·O가 아닌 C에 넣는다(L은 languages가, O는 배포 근거가 맡는다. 부록 A 23번). kind ai_tool
  (줄 규칙 7)·language인 기술은 넣지 않는다. 근거(evidence)는 O 이름(Docker 등)도 남긴다.
- 끌어온 이름(derived): 원어 이름 → canon → 정규 이름. 그 C가 categories에 있고 잴 수 있는 이름만 넣는다. 못 풀면 unmapped에 남긴다.
  s2 원어 이름이 정의 이름과 다른 것은 canon이 NATIVE_ALIAS로 먼저 바꾼다(cat_ai 'Gemini' → 정의 'Gemini API', 'Azure OpenAI' → 'OpenAI',
  'TensorFlow.js(로컬)'·'TensorFlow Lite(로컬)' → 'TensorFlow'. Vertex AI는 잇지 않음).
  - O: 배포 항목 중 cls deploy·example 아님·mine[0] 참(제안 A로 센 근거)인 항목의 providers, 그 항목이 .github/workflows/에 있으면
    'GitHub Actions'. cls trace-docker 항목은 그 경로에 내 줄이 있으면 'Docker'. 단위 = 항목 경로의 단위. O의 Firebase 이름은
    'Firebase Hosting'이고 배포 근거로만 생긴다(R30). 'Firebase'(F·D)는 코드 꼬리표로만 붙는다.
  - B: backend.gate.by_repo[r].frameworks[fw].pass_가 참이면 GATE_FW[fw]. 단위 = 빌드 파일이 fw를 가리키는 단위
    (backend_gate.fw_from_build, manage.py의 django는 backend_gate처럼 본다). 그런 단위가 없으면 레포의 모든 단위다.
  - D: database.posting_db.by_repo[r]('(미상)'이 든 이름은 버림). E: dataeng.extras.by_tech[t].repos(t ∈ DE_TECHS)와
    stats.tech_records.Airflow.repos('Airflow'). A: ai.integrations.pairs_by_repo[r]의 '/' 앞(제공자, 끝 '(로컬)'은 뗌).
    D·E·A의 단위는 레포의 모든 단위다(그 값은 레포로 센다).
  - derived 근거의 path·line은 아는 만큼이다: O는 항목 위치, B는 그 빌드 파일(줄 0), D·E·A는 ''·0(그 레포의 s2 결과).
- branches(BRANCH_KEYS 12쌍, branch_repos)와 kinds·languages는 아래 함수 설명. gate.passed는 게이트 통과 레포, gate.pending은
  final-backend_a의 s5_targets 중 var backend.gate인 대상의 레포다. usedTechs = used의 모든 이름 ∪ languages.
- detectable = static_detectable(D). 이름 목록의 차례는 (casefold, 글), 단위 목록은 글 차례다.
- unknownTarget = {'O': [단위]}(칸은 늘 있고, 없으면 []): 센 배포 항목(cls deploy·mine[0] 참) 중 대상을 모르는 것(규칙 이름의 끝 마디가
  cat_prog_deploy.UNKNOWN_TARGET이거나 providers가 빔. ssh·scp·rsync·셀프 호스트·배포 스크립트로 EC2 등에 올림, 부록 A 23번)의
  단위(항목 경로의 단위). 최종 검토 고침: 2판 B11이 그 사람의 detectable[O]에서 쓰지 않은 클라우드 종류 이름을 빼는 데 쓴다
  (대상을 모르는 배포가 있는데 'AWS' 줄이 거짓 0이 되지 않게).

tags.json 칸: schema·dictVersion·repos·units·folders·gate{passed, pending}·used·languages·kinds·branches·usedTechs·detectable·
unmapped·evidence·unknownTarget(위 설명 차례).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import depnames as DN  # noqa: E402
from cat_ai_rules import TECH_LLM, TECH_ML  # noqa: E402

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA = 'lv-stat-tags/1'
CODES = ('L', 'O', 'B', 'E', 'D', 'F', 'A')              # defs.CODES와 같은 차례
MAX_READ = 600_000
EVIDENCE_MAX = 5                                          # (단위, 이름)마다 남기는 근거 수
SKIP_KINDS = ('vendor', 'generated', 'doc', 'test')
NO_TAG_KINDS = ('ai_tool', 'language')
LOCAL = '(로컬)'                                          # cat_ai 로컬 모델 제공자 끝 표시
# s2 원어 이름 → 정의의 정규 이름. 정의에 그 별칭이 없는 것만 둔다(정의 파일은 다른 작업이 맡는다). 'Hugging Face API'(추론 API)는
# Hugging Face Transformers(라이브러리)가 아니라서 두지 않는다(unmapped에 남음). 사용자 결정(2026-11-29): Azure OpenAI는 OpenAI,
# TensorFlow.js·TensorFlow Lite는 TensorFlow로 잇는다(canon이 끝 '(로컬)'을 먼저 떼므로 cat_ai의 '(로컬)' 꼴도 풀린다).
# Vertex AI는 여러 회사 모델을 올리는 곳이라 잇지 않는다.
NATIVE_ALIAS = {'Gemini': 'Gemini API', 'Azure OpenAI': 'OpenAI', 'TensorFlow.js': 'TensorFlow', 'TensorFlow Lite': 'TensorFlow'}
ENV_FILE = re.compile(r'(^|/)\.env')                      # 내용을 읽지 않는 .env 파일(cat_backend_a sec6와 같은 꼴)
BRANCH_KEYS = (('B', 'async'), ('B', 'batch'), ('B', 'realtime'), ('B', 'external'), ('F', 'external'), ('F', 'mobile'),
               ('E', 'dataplatform'), ('A', 'llm'), ('A', 'ml'), ('A', 'finetune_serving'), ('A', 'mlops'), ('A', 'vision'))
# backend_gate.NODE_BUILD + JVM_BUILD + PY_BUILD + tuple(OTHER_BUILD)(시험이 같은지 본다). *.csproj도 빌드 파일이다.
BUILD_FILES = ('package.json', 'build.gradle', 'build.gradle.kts', 'pom.xml', 'requirements.txt', 'requirements-dev.txt',
               'requirements_dev.txt', 'pyproject.toml', 'Pipfile', 'setup.py', 'manage.py', 'go.mod', 'Gemfile', 'composer.json')
GATE_FW = {'spring': 'Spring Boot', 'nest': 'NestJS', 'express': 'Express', 'django': 'Django', 'fastapi': 'FastAPI'}   # backend_gate.FW_NAME
DE_TECHS = ('Spark', 'Kafka', 'dbt', 'Databricks', 'Snowflake', 'BigQuery', 'Iceberg', 'Hadoop')                         # cat_de.TECHS
PLATFORM = ('Databricks', 'Snowflake', 'BigQuery', 'Iceberg', 'Hadoop')
LLM_KINDS = ('chat', 'embedding', 'rerank', 'moderation', 'fine-tuning')
FINETUNE_SERVING = frozenset({'fine_tuning', 'serving'})
MLOPS = frozenset({'model_save', 'serving', 'data_versioning'})
LANG_DETECTABLE = {'B': ['Java', 'Kotlin', 'JavaScript', 'TypeScript', 'Python'],                          # backend_gate.FW_LANG
                   'F': ['JavaScript', 'TypeScript', 'Dart', 'Kotlin', 'Swift', 'Java'],                   # cat_fe COMP·SCRIPT·MOBILE_EXT
                   'A': ['Python', 'JavaScript', 'TypeScript', 'Java', 'Kotlin', 'Dart'],                  # cat_ai PY·JS·JVM·DART_EXT
                   'D': ['Java', 'Kotlin', 'Python', 'JavaScript', 'TypeScript', 'SQL', 'PHP', 'Go', 'C#', 'Dart', 'Ruby', 'C'],  # cat_db REL_STACKS
                   'E': ['Python', 'SQL', 'Java', 'Scala', 'Kotlin', 'JavaScript', 'TypeScript', 'Shell']}  # cat_de LINE_EXT
# cat_prog_deploy PROVIDERS·RULE_PROVIDERS의 이름 모두 + GitHub Actions·Docker((casefold, 글) 차례, 시험이 같은지 본다).
# Firebase Hosting은 들고 Firebase는 없다(R30).
O_EVIDENCE_NATIVE = ('Amplify', 'Ansible', 'App Runner', 'ArgoCD', 'AWS', 'AWS CDK', 'Azure', 'CapRover', 'Cloudflare', 'CloudFormation',
                     'DigitalOcean', 'Docker', 'Dokku', 'ECS', 'Elastic Beanstalk', 'Firebase Hosting', 'Fly.io', 'GCP', 'GitHub Actions',
                     'Helm', 'Heroku', 'Koyeb', 'Kubernetes', 'Lambda', 'Netlify', 'Pulumi', 'Railway', 'Render', 'S3',
                     'Serverless Framework', 'Terraform', 'Vercel')
# 정의에서 풀려야 하는 원어 이름(시험이 진짜 정의로 본다): 배포 대상, 게이트 프레임워크, DB(cat_db), 데이터 엔지니어 부가 기술, Airflow,
# AI 제공자.
REQUIRED_NATIVE = (O_EVIDENCE_NATIVE + tuple(GATE_FW.values())
                   + ('MySQL', 'PostgreSQL', 'MariaDB', 'Oracle', 'SQL Server', 'SQLite', 'MongoDB', 'Cassandra', 'Elasticsearch', 'Redis',
                      'DynamoDB')
                   + DE_TECHS + ('Airflow', 'OpenAI', 'Anthropic'))


# ---------------- 도움
def _sort_key(s):
    return (s.casefold(), s)


def _names_sorted(names):
    return sorted(set(names), key=_sort_key)


def _unique(items):
    """차례를 지킨 채 겹침을 뺀다."""
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _dirname(path):
    return path.rsplit('/', 1)[0] if '/' in path else ''


def _under(path, folder):
    return folder == '' or path.startswith(folder + '/')


def _positive(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def _denominator(v):
    """'n/d' 글의 d. 꼴이 아니면 0."""
    try:
        return int(str(v).split('/', 1)[1])
    except (IndexError, ValueError):
        return 0


def _var(d, key, vid):
    """마무리 파일 d[key]의 variables[vid](없으면 {})."""
    return (((d.get(key) or {}).get('variables') or {}).get(vid)) or {}


def _stats(d, key):
    return (d.get(key) or {}).get('stats') or {}


# ---------------- 순수 함수
def canon(D, raw):
    """원어 이름 → 정규 이름(D.canonical). 끝의 '(로컬)'은 떼고, NATIVE_ALIAS에 있으면 그 이름으로 바꾼 뒤 찾는다. 못 풀면 None."""
    name = raw.strip()
    if name.endswith(LOCAL):
        name = name[:-len(LOCAL)]
    return D.canonical(NATIVE_ALIAS.get(name, name))


def is_build_file(path):
    base = path.rsplit('/', 1)[-1]
    return base in BUILD_FILES or base.endswith('.csproj')


def build_roots(files, kind_of=lambda f: f['kind']):
    """빌드 파일이 있는 폴더(''= 루트)의 정렬. kind_of가 vendor·generated로 보는 파일은 뺀다."""
    return sorted({_dirname(f['path']) for f in files if is_build_file(f['path']) and kind_of(f) not in ('vendor', 'generated')})


class Units:
    """레포 하나의 꼬리표 단위. roots(빌드 파일 폴더)가 2개 이상이면 폴더마다, 아니면 레포 하나가 단위다.
    .keys = 단위 키(폴더 차례), .folders = {단위 키: 폴더}, .of(경로) = 그 경로의 단위 목록."""

    def __init__(self, repo_key, roots):
        roots = sorted(set(roots))
        if len(roots) < 2:
            roots = ['']
        self.repo = repo_key
        self.folders = {(repo_key + '/' + r if r else repo_key): r for r in roots}
        self.keys = list(self.folders)
        self._longest_first = sorted(self.folders.items(), key=lambda kv: -len(kv[1]))

    def of(self, path):
        """그 경로를 품는 가장 긴 폴더의 단위. 어느 폴더에도 없으면 레포의 모든 단위."""
        for key, folder in self._longest_first:
            if _under(path, folder):
                return [key]
        return list(self.keys)


class Detect:
    """index_detect의 결과. entries: 생태계 → [(detect 글, 이름)], files: [(glob, 이름)], configs: [(소문자 글, 이름)]. 정의 차례다."""

    def __init__(self):
        self.entries, self.files, self.configs = {}, [], []
        self._memo = {}

    def names(self, eco, raw):
        """생태계 eco의 이름 raw에 맞는(depnames.match) 기술 이름(정의 차례, 겹침 없음). 같은 (eco, raw)는 한 번만 맞춰 본다."""
        key = (eco, raw)
        if key not in self._memo:
            self._memo[key] = _unique(name for entry, name in self.entries.get(eco, ()) if DN.match(entry, eco, raw))
        return self._memo[key]

    def file_names(self, path):
        """레포 상대 경로가 맞는 detect.files glob의 기술 이름(정의 차례, 겹침 없음)."""
        return _unique(name for glob, name in self.files if DN.match_file(glob, path))


def index_detect(D):
    """정의의 detect 글을 생태계(접두어)마다 모은다. 잴 수 있는 기술의 글만 쓰고, 접두어는 모든 기술에서 검사한다(모르면 ValueError)."""
    det = Detect()
    for name, t in D.techs.items():
        rows = t['detect']
        for entry in rows['deps'] + rows['imports']:
            eco = DN.parse_entry(entry)[0]
            if t['detectable']:
                det.entries.setdefault(eco, []).append((entry, name))
        if t['detectable']:
            det.files += [(glob, name) for glob in rows['files']]
            det.configs += [(sub.lower(), name) for sub in rows['configs']]
    return det


def code_tags(path, text, own, det):
    """파일 하나의 내 줄(own, 1부터)에서 찾은 [(이름, 줄, how)]. how는 dep·import·config·file이고 (이름, 줄, how)마다 한 번, 줄 차례다.
    config는 depnames.match_config와 같은 뜻이다(줄을 한 번만 소문자로 바꾼다). 파일 종류로 근거를 거르는 것은 부르는 쪽이 한다."""
    if not own:
        return []
    hits = []
    eco = DN.dep_eco(path)
    if eco:
        hits += [(n, line, 'dep') for raw, line in DN.dep_names(path, text) if line in own for n in det.names(eco, raw)]
    eco = DN.import_eco(path)
    if eco:
        hits += [(n, line, 'import') for raw, line in DN.import_names(path, text) if line in own for n in det.names(eco, raw)]
    if det.configs:
        lines = text.split('\n')
        for no in sorted(x for x in own if 0 < x <= len(lines)):
            low = lines[no - 1].lower()
            hits += [(n, no, 'config') for sub, n in det.configs if sub in low]
    hits += [(n, min(own), 'file') for n in det.file_names(path)]
    return sorted(_unique(hits), key=lambda h: h[1])


def branch_repos(d):
    """갈래마다 근거가 있는 레포. d = calc.load(pid)(마무리 파일 키 → 내용). -> {C: {갈래: [레포]}}(BRANCH_KEYS 12쌍 모두)
    B async·batch: WAS4 by_repo[r].score == 1이고 detail_by_repo[r].branches에 'async'·'schedule'. B realtime: EXT2.by_repo[r] > 0.
    B external: API7.by_repo[r] 'n/d'의 d > 0. F external: api_calls.external_keys_by_repo. F mobile: stats.mobile.repos.
    E dataplatform: dataeng.extras.by_tech[t].repos(t ∈ PLATFORM). A llm: techs ∩ TECH_LLM 또는 pairs 종류 ∈ LLM_KINDS.
    A ml: techs ∩ TECH_ML 또는 parts.local_pairs에 든 쌍. A finetune_serving: techs ∩ {fine_tuning, serving}.
    A mlops: techs ∩ {model_save, serving, data_versioning}. A vision: pairs 종류 'vision'."""
    out = {}
    for c, b in BRANCH_KEYS:
        out.setdefault(c, {})[b] = set()
    B, F, E, A = out['B'], out['F'], out['E'], out['A']
    was = _var(d, 'backend_a', 'backend.was.WAS4')
    detail = was.get('detail_by_repo') or {}
    for r, rec in (was.get('by_repo') or {}).items():
        if isinstance(rec, dict) and rec.get('score') == 1:
            got = (detail.get(r) or {}).get('branches') or []
            if 'async' in got:
                B['async'].add(r)
            if 'schedule' in got:
                B['batch'].add(r)
    B['realtime'].update(r for r, n in (_var(d, 'backend_b', 'backend.extras.EXT2').get('by_repo') or {}).items() if _positive(n))
    B['external'].update(r for r, v in (_var(d, 'backend_b', 'backend.api.API7').get('by_repo') or {}).items() if _denominator(v) > 0)
    F['external'].update(r for r, keys in (_var(d, 'fe', 'api_calls').get('external_keys_by_repo') or {}).items() if keys)
    F['mobile'].update((_stats(d, 'fe').get('mobile') or {}).get('repos') or [])
    by_tech = _var(d, 'de', 'dataeng.extras').get('by_tech') or {}
    for t in PLATFORM:
        E['dataplatform'].update((by_tech.get(t) or {}).get('repos') or [])
    integrations = _var(d, 'ai', 'ai.integrations')
    local = set((integrations.get('parts') or {}).get('local_pairs') or [])
    for r, pairs in (integrations.get('pairs_by_repo') or {}).items():
        for pair in pairs:
            kind = pair.partition('/')[2]
            if kind in LLM_KINDS:
                A['llm'].add(r)
            if kind == 'vision':
                A['vision'].add(r)
            if pair in local:
                A['ml'].add(r)
    for r, techs in (_var(d, 'ai', 'ai.techniques').get('techs_by_repo') or {}).items():
        techs = set(techs)
        for branch, group in (('llm', TECH_LLM), ('ml', TECH_ML), ('finetune_serving', FINETUNE_SERVING), ('mlops', MLOPS)):
            if techs & set(group):
                A[branch].add(r)
    return {c: {b: sorted(rs) for b, rs in bs.items()} for c, bs in out.items()}


def kind_units(used, languages, D):
    """kinds[C][종류] = 그 종류 기술(members)을 쓴 단위의 합집합. C ∈ 종류의 categories, ai_tool은 뺀다. language 종류는
    languages[언어]의 합집합이다. -> {C: {종류: [단위]}}(CODES 모두, 쓴 단위가 없는 종류는 [])"""
    out = {c: {} for c in CODES}
    for k in D.kinds.values():
        if k['name'] == 'ai_tool':
            continue
        for c in k['categories']:
            if k['name'] == 'language':
                got = {u for m in k['members'] for u in languages.get(m, ())}
            else:
                got = {u for m in k['members'] for u in (used.get(c) or {}).get(m, ())}
            out[c][k['name']] = sorted(got)
    return out


def static_detectable(D):
    """카테고리마다 작업자가 잴 수 있는 이름. L = 정의의 언어. O = O_EVIDENCE_NATIVE를 푼 이름 중 categories에 O가 있고 잴 수 있는
    기술 ∪ 언어(O는 배포 근거로만 잰다). 그 밖 C = D.detectable_names(C) 중 언어가 아닌 이름 ∪ (언어 ∩ LANG_DETECTABLE[C])."""
    langs = D.languages()
    out = {}
    for c in CODES:
        if c == 'L':
            names = langs
        elif c == 'O':
            resolved = (canon(D, n) for n in O_EVIDENCE_NATIVE)
            names = [n for n in resolved if n and 'O' in D.techs[n]['categories'] and D.techs[n]['detectable']] + langs
        else:
            names = ([n for n in D.detectable_names(c) if D.techs[n]['kind'] != 'language']
                     + [n for n in langs if n in LANG_DETECTABLE[c]])
        out[c] = _names_sorted(names)
    return out


# ---------------- 꼬리표 모으기(build가 쓴다)
class _Tags:
    def __init__(self, D):
        self.D = D
        self.used = {c: {} for c in CODES if c != 'L'}
        self.evidence = {}
        self.unmapped = set()

    def _note(self, units, name, path, line, how):
        row = {'path': path, 'line': line, 'how': how}
        for u in units:
            rows = self.evidence.setdefault(u, {}).setdefault(name, [])
            if len(rows) < EVIDENCE_MAX and row not in rows:
                rows.append(row)

    def code(self, name, units, path, line, how):
        """코드 꼬리표 하나(정규 이름, 잴 수 있는 기술). 근거는 늘 남기고, used에는 L·O가 아닌 categories에만 넣는다."""
        t = self.D.techs[name]
        self._note(units, name, path, line, how)
        if t['kind'] in NO_TAG_KINDS:
            return
        for c in t['categories']:
            if c not in ('L', 'O'):
                self.used[c].setdefault(name, set()).update(units)

    def derived(self, c, raw, units, path='', line=0):
        """s2 결과에서 끌어온 원어 이름 하나를 카테고리 c에 넣는다(머리 설명의 derived)."""
        if not isinstance(raw, str) or not raw.strip():
            return
        name = canon(self.D, raw)
        if name is None:
            self.unmapped.add(raw)
            return
        t = self.D.techs[name]
        if c not in t['categories'] or not t['detectable'] or t['kind'] in NO_TAG_KINDS:
            return
        self.used[c].setdefault(name, set()).update(units)
        self._note(units, name, path, line, 'derived')


def _code_repo(repo, cx, units, det, tags, kind_of):
    """레포 하나의 코드 꼬리표(머리 설명의 읽는 파일·근거 넷). 내 커밋이 건드리지 않았고(own_touched 밖) 내 줄 범위(my_ranges)도 없는
    파일은 내 줄이 없으므로(RepoCtx.own_lines가 빈 set) 파일 종류·detect.files glob을 보기 전에 건너뛴다(큰 레포에서 느리지 않게)."""
    want = []
    for f in repo.files:
        if f['path'] not in cx.own_touched and not f.get('my_ranges'):
            continue
        path, kind = f['path'], kind_of(f)
        if kind in SKIP_KINDS or (f.get('size') or 0) > MAX_READ or ENV_FILE.search(path):
            continue
        dep = DN.dep_eco(path) is not None
        imp = DN.import_eco(path) is not None and kind in ('code', 'notebook')
        cfg = dep or kind in ('code', 'config', 'notebook')
        if not (imp or cfg or det.file_names(path)):
            continue
        own = cx.own_lines(path)
        if own:
            want.append((path, own, imp, cfg))
    want.sort(key=lambda w: w[0])
    texts = cx.texts([w[0] for w in want])
    for path, own, imp, cfg in want:
        for name, line, how in code_tags(path, texts.get(path) or '', own, det):
            if (how == 'import' and not imp) or (how == 'config' and not cfg):
                continue
            tags.code(name, units.of(path), path, line, how)


def _deploy_repo(info, cx, units, tags, unknown_target=frozenset()):
    """레포 하나의 O 이름(배포 항목 stats.repos[r].items). -> 대상을 모르는 센 배포 항목(cls deploy·mine[0] 참, 규칙 끝 마디가
    unknown_target(cat_prog_deploy.UNKNOWN_TARGET)이거나 providers가 빔)의 단위 set(머리 설명의 unknownTarget)."""
    unknown = set()
    for it in info.get('items') or []:
        if it.get('ref') and cx.r.snapshot_ref and it['ref'] != cx.r.snapshot_ref:
            continue
        path, line = it.get('path') or '', it.get('line') or 0
        if it.get('cls') == 'deploy' and (it.get('mine') or [False])[0]:
            tail = str(it.get('rule') or '').split('@', 1)[0].rsplit('.', 1)[-1]
            if tail in unknown_target or not it.get('providers'):
                unknown.update(units.of(path))
        if it.get('cls') == 'deploy' and not it.get('example') and (it.get('mine') or [False])[0]:
            names = list(it.get('providers') or [])
            if path.startswith('.github/workflows/'):
                names.append('GitHub Actions')
        elif it.get('cls') == 'trace-docker' and cx.own_lines(path):
            names = ['Docker']
        else:
            continue
        for raw in names:
            tags.derived('O', raw, units.of(path), path, line)
    return unknown


def _gate_repo(rec, repo, cx, units, tags, G):
    """레포 하나의 B 게이트 프레임워크 이름. 단위 = 빌드 파일이 그 프레임워크를 가리키는 단위(없으면 모든 단위)."""
    passed = [fw for fw, x in (rec.get('frameworks') or {}).items() if isinstance(x, dict) and x.get('pass_') and fw in GATE_FW]
    if not passed:
        return
    builds = sorted(f['path'] for f in repo.files if is_build_file(f['path']) and G.kind_of(f) not in ('vendor', 'generated'))
    texts = cx.texts(builds)
    points = {}
    for path in builds:
        base, text = path.rsplit('/', 1)[-1], texts.get(path)
        fws = set(G.fw_from_build(base, text)[0])
        if base == 'manage.py' and 'django' in (text or ''):        # backend_gate._build_context와 같이
            fws.add('django')
        for fw in fws:
            points.setdefault(fw, []).append(path)
    for fw in passed:
        for path in points.get(fw) or ['']:
            tags.derived('B', GATE_FW[fw], units.of(path) if path else units.keys, path, 0)


def _language_units(repo, units, lg):
    """언어 lg의 단위: 단위가 여럿이면 내 줄이 있는 그 언어 파일(prog_lang)의 단위만, 하나도 없으면 모든 단위."""
    if len(units.keys) == 1:
        return set(units.keys)
    got = {u for f in repo.files if f.get('prog_lang') == lg and (f.get('my_lines') or 0) > 0 for u in units.of(f['path'])}
    return got or set(units.keys)


def build(pid, defs_path=None):
    """사람 하나의 꼬리표(tags.json 내용). defs_path가 None이면 defs/techs.json이다. CLI가 부른다."""
    service = os.path.dirname(CODE_DIR)
    if service not in sys.path:
        sys.path.append(service)
    import defs
    import s2lib as L
    import calc
    import cat_prog_deploy as P
    import backend_gate as G

    D = defs.load(defs_path)
    det = index_detect(D)
    d = calc.load(pid)
    person = L.load_person(pid)
    tags = _Tags(D)
    gate = _var(d, 'backend_a', 'backend.gate').get('by_repo') or {}
    deploy = _stats(d, 'deploy').get('repos') or {}
    lang_repos = {vid.split(':', 1)[1]: {r for r, n in (rec.get('by_repo') or {}).items() if _positive(n)}
                  for vid, rec in ((d.get('prog') or {}).get('variables') or {}).items() if vid.startswith('prog.commits:')}
    units, languages, unknown_o = {}, {}, set()
    for repo in person.repos:
        u = Units(repo.key, build_roots(repo.files, G.kind_of))
        units[repo.key] = u
        for view in repo.snapshots():
            cx = P.RepoCtx(view)
            _code_repo(view, cx, u, det, tags, G.kind_of)
            unknown_o |= _deploy_repo(deploy.get(repo.key) or {}, cx, u, tags, P.UNKNOWN_TARGET)
            _gate_repo(gate.get(repo.key) or {}, view, cx, u, tags, G)
            for lg, repos in lang_repos.items():
                if repo.key in repos:
                    languages.setdefault(lg, set()).update(_language_units(view, u, lg))

    def all_units(r):
        return units[r].keys if r in units else [r]

    for r, names in (_var(d, 'db', 'database.posting_db').get('by_repo') or {}).items():
        for raw in names or []:
            if '(미상)' not in raw:
                tags.derived('D', raw, all_units(r))
    by_tech = _var(d, 'de', 'dataeng.extras').get('by_tech') or {}
    for t in DE_TECHS:
        for r in (by_tech.get(t) or {}).get('repos') or []:
            tags.derived('E', t, all_units(r))
    for r in ((_stats(d, 'de').get('tech_records') or {}).get('Airflow') or {}).get('repos') or []:
        tags.derived('E', 'Airflow', all_units(r))
    for r, pairs in (_var(d, 'ai', 'ai.integrations').get('pairs_by_repo') or {}).items():
        for pair in pairs or []:
            tags.derived('A', pair.partition('/')[0], all_units(r))

    used = {c: {n: sorted(us) for n, us in sorted(names.items(), key=lambda kv: _sort_key(kv[0]))} for c, names in tags.used.items()}
    langs = {lg: sorted(us) for lg, us in sorted(languages.items(), key=lambda kv: _sort_key(kv[0]))}
    rank = {k: i for i, k in enumerate(k for u in units.values() for k in u.keys)}
    return {
        'schema': SCHEMA, 'dictVersion': D.dict_version, 'repos': list(units),
        'units': {r: list(u.keys) for r, u in units.items()},
        'folders': {k: f for u in units.values() for k, f in u.folders.items()},
        'gate': {'passed': sorted(r for r, x in gate.items() if isinstance(x, dict) and x.get('pass_')),
                 'pending': sorted({t['repo'] for t in (d.get('backend_a') or {}).get('s5_targets') or []
                                    if t.get('var') == 'backend.gate' and t.get('repo')})},
        'used': used, 'languages': langs, 'kinds': kind_units(used, langs, D),
        'branches': {c: {b: sorted({u for r in rs for u in all_units(r)}) for b, rs in bs.items()} for c, bs in branch_repos(d).items()},
        'usedTechs': _names_sorted([n for names in used.values() for n in names] + list(langs)),
        'detectable': static_detectable(D), 'unmapped': sorted(tags.unmapped),
        'evidence': {u: {n: tags.evidence[u][n] for n in _names_sorted(tags.evidence[u])}
                     for u in sorted(tags.evidence, key=lambda k: rank.get(k, len(rank)))},
        'unknownTarget': {'O': sorted(unknown_o)},
    }


def main():
    args = sys.argv[1:]
    if len(args) not in (1, 2):
        sys.exit('usage: python3 -I -B techtags.py P01 [<techs.json>]')
    pid = args[0]
    tags = build(pid, args[1] if len(args) == 2 else None)
    import s2lib as L
    out = os.path.join(L.OUT, pid)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'tags.json'), 'w', encoding='utf-8') as f:
        json.dump(tags, f, ensure_ascii=False, indent=1)
    print(pid, 'tags', sum(len(v) for v in tags['used'].values()), 'languages', len(tags['languages']),
          'unmapped', len(tags['unmapped']), file=sys.stderr, flush=True)


if __name__ == '__main__':
    main()

"""lv-stat 2판: LLM으로 남은 공고 줄 분류. 규칙(classify.Rules)이 정하지 못한 줄(Decision.ask)만 보낸다. 2026-11-28.

anthropic을 쓰는 모듈은 이것 하나다(작업자 venv, requirements-llm.lock). 그것도 open_llm 안에서만 불러온다. 결과를 줄 칸으로 바꾸는
일은 classify.from_llm이, 줄 기록과 다시 보내기(줄마다 3번까지)는 매핑(A9)이 한다.

① 비용 상한은 두 겹이다. 하나는 이 일만 쓰는 Anthropic 워크스페이스의 한도 $10이고, 다른 하나는 이 모듈이 서버에 쌓는 누계
   (<data_dir>/llm-spend.json, CAP_USD $10)다. 부르기 전마다(다시 부르기 포함) '누계 + 이번 호출의 상한(call_bound_usd)'으로
   모델을 고른다(pick_model): $5(SONNET_UNTIL_USD) 안이면 Sonnet 5.5, $10 안이면 Haiku 5.5, 둘 다 넘으면 부르지 않는다
   (cap_reached). 비용 기록 파일이 있는데 읽지 못하면 누계를 모르므로 부르지 않는다(cap_reached. 파일은 그대로 둔다).
② LV_LLM_ENABLED가 'on'이고 ANTHROPIC_API_KEY가 있을 때만 부른다. 아니면 규칙만 쓰고 줄에 원인(llm_off·no_key·no_sdk·
   cap_reached·key_rejected)이 남는다. 스위치와 키는 anthropic을 불러오기 전에 본다.
③ 공고 줄 글은 요청의 user 메시지에만 담긴다. 지시문(system)은 정의만으로 만든다. 비용 기록에는 모델·토큰 수·값만, 로그에는
   예외 종류·HTTP 상태·몇 번째인지·모델(그리고 답의 stop_reason·멈춘 원인·누계·받지 못한 줄 수)만 남는다. 키는 client에 넘길 뿐 찍지 않는다.
④ 서버 쪽 fallbacks(베타)를 쓰지 않는다(2026-11-28 사용자 결정). 그것은 거절된 요청을 대신 돈 모델의 값으로 청구해 비용을 미리
   알 수 없다. 대신 Sonnet이 거절하면 이 모듈이 그 묶음의 남은 줄을 Haiku로 한 번 더 보낸다. Haiku가 거절하면 그 줄은
   refusal이다(Haiku 5.5에는 서버 쪽 fallback이 없다). 거절은 묶음이 아니라 줄의 것이다: Haiku가 줄 둘 이상인 묶음을 거절하면
   남은 줄을 반으로 나눠(앞 반이 하나 더 많다) 반쪽마다 새 묶음처럼 Haiku로 보내고, 줄 하나가 거절될 때까지 되풀이한다. 반쪽도
   부르기 전마다 pick_model·비용 기록을 보므로 $5 바꿈과 $10 상한은 그대로다. 반쪽은 다시 하기 횟수를 새로 센다(묶음 20줄이면
   나눈 묶음은 많아야 38개다).
⑤ 지시문(카테고리 정의·부록 A 능력표·이름 표)은 같은 정의에서 늘 같은 글이라 system 블록 하나에 두고 cache_control
   {type: 'ephemeral'}(5분)을 붙인다. 묶음 사이가 5분 안이면 다음 묶음은 캐시 읽기 값을 낸다. 줄 글이 든 user 메시지와 요청 맨
   위에는 캐시 표시를 두지 않는다. 캐시는 모델마다 따로라 Haiku로 넘어가면 한 번 더 쓴다. 값표(PRICES·LONG_PRICES)와 캐시
   배수(CACHE_WRITE_X·CACHE_READ_X)의 출처는 claude-api 스킬의 shared/prompt-caching.md(Economics)와
   shared/model-migration.md(Sonnet 5.5·Haiku 5.5 값)다. 2026-11-28에 옮겼고 2026-11-29에 다시 읽어 같음을 확인했다.
⑥ 클라이언트 시간 초과(timeout_errors)는 답이 없어도 서버가 끝까지 처리해 청구했을 수 있다. 그래서 그 호출의 상한
   (call_bound_usd)을 누계에 더한다(R31, 보수적). 시간 초과가 많으면 누계가 실제보다 커져 Haiku로 일찍 넘어가거나 일찍 멈출 수
   있다(안전한 쪽).

다시 부르기(묶음마다, 호출 수·기다림·원인은 tests/test_classify_llm.py가 정한다): SDK는 다시 부르지 않고(max_retries=0) 이 모듈이
다시 부른다. 실패(오류·시간 초과·쓸 수 없는 답)는 묶음마다 함께 RETRIES번까지 다시 부른다. 오류·시간 초과는 2·4·8초 기다리고,
쓸 수 없는 답(bad_output: JSON이 깨짐·id가 빠짐·max_tokens)은 기다리지 않고 받지 못한 줄만 다시 보낸다. 401·403은 key_rejected로
멈추고(다음 묶음도 부르지 않음), 400·404·413·422는 다시 해도 같으므로 그 묶음을 api_error로 끝낸다. 그 밖의 예외(429·5xx·529·
연결 끊김 등)는 다시 부른다. Sonnet의 거절을 Haiku로 다시 보내는 것은 횟수에 넣지 않는다. 답을 받은 호출은 답이 나빠도 기록한다.
남은 줄의 원인은 쓸 수 없게 됐으면(cap_reached·key_rejected) 그 원인, 아니면 마지막 실패 원인(api_error·bad_output·refusal)이다.

「Claude 임시값」: EFFORT·BATCH·MAX_TOKENS·RETRIES·TIMEOUT_S·FRAME_BYTES와 추정 상수(BYTES_PER_TOKEN·LINE_TOKENS·
OUT_TOKENS_PER_LINE, estimate_usd의 user 메시지 틀 200토큰).
"""
import copy
import datetime
import json
import logging
import math
import os
import time

from defs import BRANCHES, CODES
from lines import UNAVAILABLE, write_json

# 모델(2026-11-28 사용자 결정)
SONNET = 'claude-sonnet-5-5'
HAIKU = 'claude-haiku-5-5'
SONNET_UNTIL_USD = 5.0
CAP_USD = 10.0
# 값(claude-api 표 2026-11-03, 100만 토큰당 입력/출력). Haiku는 프롬프트가 LONG_PROMPT 토큰을 넘으면 긴 값이다. Sonnet 5.5에는
# 긴 프롬프트 값이 없다.
PRICES = {SONNET: (2.00, 10.00), HAIKU: (0.10, 0.50)}
LONG_PRICES = {HAIKU: (0.50, 2.50)}
LONG_PROMPT = 100_000
# 캐시 배수(R32): 그 값표(Haiku 긴 값 포함)의 입력 값에 곱한다. 쓰기는 5분 캐시(두 모델)다. 1시간 캐시는 쓰지 않는다.
CACHE_WRITE_X = 1.25
CACHE_READ_X = {SONNET: 0.05, HAIKU: 0.1}
# 「Claude 임시값」
EFFORT = 'low'
BATCH = 20
MAX_TOKENS = 8000
RETRIES = 3
TIMEOUT_S = 120
FRAME_BYTES = 2000             # 메시지 틀·구조화 출력 덧붙임의 위 한도
BYTES_PER_TOKEN = 2            # 아래 셋은 추정(estimate_usd)에만 쓴다
LINE_TOKENS = 60
OUT_TOKENS_PER_LINE = 150
SCHEMA_SPEND = 'lv-stat-spend/1'

_SPEND_FILE = 'llm-spend.json'        # <data_dir>/llm-spend.json(lines.LineStore.spend_path와 같은 파일)
_USER_HEAD = '다음 줄들을 분류해 results에 id마다 하나씩 넣어라.\n'
_FIELDS = ('id', 'categories', 'names', 'kinds', 'branches', 'aiTool', 'exclude')
_EXCLUDE = ('no', 'none', 'qsh')
_ENTRY = ('calls', 'timeouts', 'inputTokens', 'outputTokens', 'cacheWriteTokens', 'cacheReadTokens', 'usd')
_KEY_REJECTED = (401, 403)
_FINAL = (400, 404, 413, 422)          # 다시 해도 같다

log = logging.getLogger(__name__)

_HEAD = """\
너는 채용 공고의 자격요건·우대사항 줄을 우리 카테고리에 잇는다. 줄마다 결과 하나를 JSON으로만 낸다.
카테고리는 우리 변수가 그 줄의 핵심 뜻을 실제로 잴 때만 붙인다(좁게). 작은 조각만 닿으면 붙이지 않는다.
- L 프로그래밍 활용: 언어별 커밋 수·바꾼 줄 수·기간
- O 운영 배포: 서버·클라우드·PaaS로 내보낸 배포 근거(배포 워크플로·스크립트·IaC 적용·컨테이너 배포)와 그 기간
- B 백엔드 개발: 서버 프레임워크로 만든 API의 로그인·보안, WAS 설정·백그라운드 작업, API 설계, 로그, DB 깊이
- E 데이터 엔지니어: DAG·데이터 파이프라인(Airflow·Spark·Kafka·dbt·DW 플랫폼)과 그 기간
- D 데이터베이스: DB 연결·테이블 설계·인덱스·트랜잭션·쿼리 튜닝, 설계 테이블 수, DB 기간
- F 프론트엔드 앱: 웹·모바일 화면에서 서버 API 연동, 로딩·실패 처리, UI 이벤트 처리
- A AI 기술: LLM·ML 연동, AI 기법(RAG·에이전트·학습·서빙 등), AI 기능, AI 코딩 도구
exclude: 코드 품질·테스트, 보안 일반, 임베디드만 말하는 줄은 "qsh". 경력·학력·자격증·근무 조건·소프트 스킬처럼
위 변수가 재지 않는 줄은 "none". 카테고리가 하나라도 있으면 "no".
names에는 줄에 적힌 이름을 넣는다. 아래 이름 표에 있으면 표의 철자 그대로, 표에 없는 기술·프레임워크·도구 이름도 줄에 적힌 철자 그대로 넣는다. 모델 이름(GPT-4·Claude·Gemini 등)은 넣지 않는다.
kinds에는 줄이 이름 없이 종류만 말할 때 그 종류를 넣는다. branches에는 줄이 아래 갈래의 일을 말할 때만 넣는다.
aiTool은 Cursor·Copilot 같은 AI 코딩 도구를 쓰라는 줄이면 true다. results에는 입력의 모든 id를 한 번씩 넣는다."""


# 값·상한·추정

def _priced(model):
    """값표의 모델: 같은 이름이거나 '이름-'으로 시작하는 이름(날짜 붙은 판). 모르는 이름은 가장 비싼 Sonnet으로 센다."""
    return next((name for name in PRICES if model == name or model.startswith(name + '-')), SONNET)


def cost_usd(model, input_tokens, output_tokens, cache_write_tokens=0, cache_read_tokens=0) -> float:
    """값(달러). input_tokens는 캐시 밖 나머지다. Haiku는 프롬프트(input + cache_write + cache_read 토큰)가 LONG_PROMPT를 넘으면
    긴 값이다. 값 = (input × 입력 + cache_write × 입력 × CACHE_WRITE_X + cache_read × 입력 × CACHE_READ_X + output × 출력) / 10^6."""
    name = _priced(model)
    prompt = input_tokens + cache_write_tokens + cache_read_tokens
    inp, out = LONG_PRICES[name] if name in LONG_PRICES and prompt > LONG_PROMPT else PRICES[name]
    return (input_tokens * inp + cache_write_tokens * inp * CACHE_WRITE_X + cache_read_tokens * inp * CACHE_READ_X[name]
            + output_tokens * out) / 10 ** 6


def call_bound_usd(model, prompt_bytes) -> float:
    """한 번 부를 때의 비용 상한. 토큰 하나는 1바이트 이상이고, 입력 토큰 값 중 캐시 쓰기가 가장 비싸며(1.25배), 출력(thinking
    포함)은 MAX_TOKENS 이하다(R32: 모델 고르기 상한에 캐시 값이 든다)."""
    return cost_usd(model, 0, MAX_TOKENS, cache_write_tokens=prompt_bytes)


def pick_model(spent, prompt_bytes, haiku_only=False) -> str | None:
    """누계 + 이번 호출의 상한이 SONNET_UNTIL_USD 안이면 SONNET(haiku_only가 아닐 때), CAP_USD 안이면 HAIKU, 아니면 None."""
    if not haiku_only and spent + call_bound_usd(SONNET, prompt_bytes) <= SONNET_UNTIL_USD:
        return SONNET
    if spent + call_bound_usd(HAIKU, prompt_bytes) <= CAP_USD:
        return HAIKU
    return None


def estimate_usd(n_lines, fixed_bytes, spent=0.0) -> float:
    """n_lines줄을 보낼 때의 추정 비용(누계 spent에서). BATCH줄씩(끝은 남은 줄) 묶음마다 cost_usd(모델, 200 + k × LINE_TOKENS,
    k × OUT_TOKENS_PER_LINE, cache_write_tokens=fixed_bytes / BYTES_PER_TOKEN)다. 고정 몫(지시문·스키마)은 캐시를 늘 못 읽는다고
    보고 묶음마다 캐시 쓰기 값으로 센다(실제로는 5분 안의 다음 묶음이 읽기 값을 내므로 추정이 실제보다 크다). 모델은 pick_model과
    같은 두 모델 규칙이되 상한 대신 추정 비용으로 고른다. CAP_USD를 넘는 묶음부터는 더하지 않는다."""
    total, fixed_tokens = 0.0, fixed_bytes / BYTES_PER_TOKEN
    for start in range(0, n_lines, BATCH):
        k = min(BATCH, n_lines - start)
        shape = (200 + k * LINE_TOKENS, k * OUT_TOKENS_PER_LINE)
        cost = cost_usd(SONNET, *shape, cache_write_tokens=fixed_tokens)
        if spent + cost > SONNET_UNTIL_USD:
            cost = cost_usd(HAIKU, *shape, cache_write_tokens=fixed_tokens)
            if spent + cost > CAP_USD:
                break
        spent += cost
        total += cost
    return total


# 요청에 담는 글

def _codes(categories):
    """카테고리들을 CODES 차례로 'L, D'처럼 쓴다."""
    return ', '.join(sorted(categories, key=CODES.index))


def build_system(defs) -> str:
    """지시문: 머리 글 다음에 정의에서 만든 네 구역(능력 → 카테고리, 이름 표, 종류 말, 갈래)을 붙인다. 정의만으로 만들고 줄 글이나
    시각·실행 번호처럼 바뀌는 값을 넣지 않는다(캐시되는 앞부분이라 같은 정의에서는 같은 글이어야 한다).
    - 능력 → 카테고리: 능력마다 '- 이름: L, D'(카테고리가 없으면 '없음'), 갈래가 있으면 ' (갈래 llm)'.
    - 이름 표: 카테고리가 있는 이름을 종류마다 '- rdbms(D): MySQL, …'로 쓴다. 이름의 카테고리가 종류와 다르면 이름 뒤에 제 카테고리를
      적는다(설계 3장의 엇갈림: Kafka(E)·Redis(B, D)·SQL(L, D)). 종류에 카테고리가 없으면 종류 이름만 쓴다('- other: FCM(F)').
    - 종류 말: 카테고리와 말이 있는 종류마다 '- rdbms: 관계형 DB, …'. 갈래: 갈래 줄마다 '- llm/A: evidence — 말: …'."""
    out = [_HEAD, '', '능력 → 카테고리:']
    for cap in defs.capabilities.values():
        branch = f' (갈래 {cap["branch"]})' if cap['branch'] else ''
        out.append(f'- {cap["name"]}: {_codes(cap["categories"]) or "없음"}{branch}')
    out += ['', '이름 표:']
    for kind in defs.kinds.values():
        names = [n for n in kind['members'] if defs.techs[n]['categories']]
        if not names:
            continue
        own = set(kind['categories'])
        cells = [n if set(defs.techs[n]['categories']) == own else f'{n}({_codes(defs.techs[n]["categories"])})'
                 for n in names]
        label = f'{kind["name"]}({_codes(own)})' if own else kind['name']
        out.append(f'- {label}: {", ".join(cells)}')
    out += ['', '종류 말:']
    for kind in defs.kinds.values():
        if kind['categories'] and kind['words']:
            out.append(f'- {kind["name"]}: {", ".join(kind["words"])}')
    out += ['', '갈래:']
    for row in defs.branch_rows:
        out.append(f'- {row["name"]}/{row["category"]}: {row["evidence"]} — 말: {", ".join(row["words"])}')
    return '\n'.join(out) + '\n'


def schema(defs) -> dict:
    """구조화 출력 스키마. 칸 이름은 results이고, 결과 항목의 모든 칸이 required이며 객체마다 additionalProperties가 false다.
    kinds의 enum은 카테고리가 있는 종류다."""
    def strings(enum=None):
        return {'type': 'array', 'items': {'type': 'string'} if enum is None else {'type': 'string', 'enum': list(enum)}}

    branch = {'type': 'object',
              'properties': {'branch': {'type': 'string', 'enum': list(BRANCHES)},
                             'category': {'type': 'string', 'enum': list(CODES)}},
              'required': ['branch', 'category'], 'additionalProperties': False}
    item = {'type': 'object',
            'properties': {'id': {'type': 'integer'}, 'categories': strings(CODES), 'names': strings(),
                           'kinds': strings(name for name, row in defs.kinds.items() if row['categories']),
                           'branches': {'type': 'array', 'items': branch}, 'aiTool': {'type': 'boolean'},
                           'exclude': {'type': 'string', 'enum': list(_EXCLUDE)}},
            'required': list(_FIELDS), 'additionalProperties': False}
    return {'type': 'object', 'properties': {'results': {'type': 'array', 'items': item}},
            'required': ['results'], 'additionalProperties': False}


def fixed_bytes(defs) -> int:
    """지시문과 스키마 JSON의 UTF-8 바이트 수 합(요청마다 같은 몫)."""
    return len(build_system(defs).encode('utf-8')) + len(json.dumps(schema(defs), ensure_ascii=False).encode('utf-8'))


def user_message(items) -> str:
    """user 메시지: 머리 한 줄 + [{id, text}]의 JSON. 줄 글은 여기에만 담긴다. items는 (id, 글) 목록이다."""
    return _USER_HEAD + json.dumps([{'id': i, 'text': t} for i, t in items], ensure_ascii=False)


# 답 읽기

def _strings(value, allowed=None):
    return isinstance(value, list) and all(isinstance(v, str) and (allowed is None or v in allowed) for v in value)


def _result(row):
    """스키마에 맞는 결과 하나를 스키마 칸만 남긴 새 객체로. 칸이 빠졌거나 값이 스키마 밖이면 None. kinds는 정의 없이 글 목록인지만
    본다(뜻은 from_llm이 본다)."""
    if not (isinstance(row, dict) and all(k in row for k in _FIELDS)):
        return None
    branches = row['branches']
    if not (type(row['id']) is int and _strings(row['categories'], CODES) and _strings(row['names'])
            and _strings(row['kinds']) and isinstance(branches, list)
            and all(isinstance(b, dict) and b.get('branch') in BRANCHES and b.get('category') in CODES for b in branches)
            and isinstance(row['aiTool'], bool) and row['exclude'] in _EXCLUDE):
        return None
    return {'id': row['id'], 'categories': list(row['categories']), 'names': list(row['names']), 'kinds': list(row['kinds']),
            'branches': [{'branch': b['branch'], 'category': b['category']} for b in branches],
            'aiTool': row['aiTool'], 'exclude': row['exclude']}


def parse_results(text, ids) -> dict[int, dict]:
    """답 글(JSON) → id → 결과. 스키마에 맞는 칸만 남기고, 모르는 id·칸이 빠졌거나 값이 스키마 밖인 결과는 버린다. 같은 id는 처음
    것만 쓴다. JSON이 아니거나 results 목록이 없으면 {}."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return {}
    rows = data.get('results') if isinstance(data, dict) else None
    out = {}
    for row in rows if isinstance(rows, list) else ():
        res = _result(row)
        if res is not None and res['id'] in ids and res['id'] not in out:
            out[res['id']] = res
    return out


def _text(resp):
    """답에서 type이 text인 첫 블록의 글(앞에 thinking 블록이 올 수 있다). 없으면 None."""
    return next((getattr(b, 'text', None) for b in getattr(resp, 'content', None) or ()
                 if getattr(b, 'type', None) == 'text'), None)


def _tokens(usage, field):
    """usage의 토큰 수. 칸이 없거나 None(정수가 아님)이면 0."""
    value = getattr(usage, field, None)
    return value if type(value) is int and value > 0 else 0


# 비용 기록

def _empty():
    return {'schema': SCHEMA_SPEND, 'totalUsd': 0.0, 'byModel': {}, 'days': {}}


def _zero():
    return {'calls': 0, 'timeouts': 0, 'inputTokens': 0, 'outputTokens': 0, 'cacheWriteTokens': 0, 'cacheReadTokens': 0,
            'usd': 0.0}


def _money(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _spend_ok(data):
    """비용 기록의 꼴이 맞는가: 칸 schema totalUsd byModel days, 0 이상인 totalUsd, byModel·days의 줄마다 _ENTRY 칸(수는 0 이상 정수,
    usd는 0 이상)."""
    def entry_ok(e):
        return (isinstance(e, dict) and set(e) == set(_ENTRY) and _money(e['usd'])
                and all(type(e[k]) is int and e[k] >= 0 for k in _ENTRY if k != 'usd'))
    return (isinstance(data, dict) and set(data) == {'schema', 'totalUsd', 'byModel', 'days'}
            and data['schema'] == SCHEMA_SPEND and _money(data['totalUsd'])
            and all(isinstance(data[k], dict) and all(map(entry_ok, data[k].values())) for k in ('byModel', 'days')))


class SpendLog:
    """LLM 비용 기록(C2의 llm-spend.json): {schema, totalUsd, byModel: {모델: 칸}, days: {'YYYY-MM-DD': 칸}}이고 칸은 calls timeouts
    inputTokens outputTokens cacheWriteTokens cacheReadTokens usd다. 쌓을 때마다 파일 전체를 lines.write_json으로 바꿔 쓴다(0600).
    파일이 없으면 빈 기록이다. 파일이 있는데 읽지 못하거나 꼴이 맞지 않으면 ok가 거짓이고(누계를 모른다) 빈 기록처럼 보인다.
    그때 open_llm은 부르지 않는다."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            data = _empty()
        except (OSError, ValueError):
            data = None
        self.ok = _spend_ok(data)
        self.data = data if self.ok else _empty()

    def total_usd(self) -> float:
        return self.data['totalUsd']

    def _book(self, model, day, usd, counts):
        self.data['totalUsd'] += usd
        for entry in (self.data['byModel'].setdefault(model, _zero()), self.data['days'].setdefault(day, _zero())):
            for k, v in counts.items():
                entry[k] += v
            entry['usd'] += usd
        write_json(self.path, self.data)

    def add(self, model, input_tokens, output_tokens, day, cache_write_tokens=0, cache_read_tokens=0) -> float:
        """답을 받은 호출 하나: cost_usd로 값을 매겨 totalUsd·byModel[model]·days[day]에 쌓고 calls를 1 늘린다. 그 값을 돌려준다."""
        usd = cost_usd(model, input_tokens, output_tokens, cache_write_tokens, cache_read_tokens)
        self._book(model, day, usd, {'calls': 1, 'inputTokens': input_tokens, 'outputTokens': output_tokens,
                                     'cacheWriteTokens': cache_write_tokens, 'cacheReadTokens': cache_read_tokens})
        return usd

    def add_timeout(self, model, usd, day) -> float:
        """답이 없는 시간 초과 하나: byModel[model]·days[day]의 timeouts를 1 늘리고 세 곳(totalUsd 포함)에 usd를 더한다. 토큰 칸은
        그대로다. usd를 돌려준다."""
        self._book(model, day, usd, {'timeouts': 1})
        return usd

    def totals(self) -> dict:
        """{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, byModel}. 수는 byModel의 합이고
        usd는 totalUsd다."""
        by = self.data['byModel']
        out = {k: sum(e[k] for e in by.values()) for k in _ENTRY if k != 'usd'}
        out.update(usd=self.data['totalUsd'], byModel=copy.deepcopy(by))
        return out


# LLM 손잡이

def _utc_day() -> str:
    """지금(UTC)의 'YYYY-MM-DD'."""
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')


class _Handle:
    """Llm과 Unusable이 같이 쓰는 몫(매핑 A9가 report.json의 llm에 옮기는 칸). 하위 클래스가 cause·spend·fixed를 둔다."""

    def totals(self) -> dict:
        """비용 기록의 totals + capUsd·capReached(원인이 cap_reached인가)."""
        return {**self.spend.totals(), 'capUsd': CAP_USD, 'capReached': self.cause == 'cap_reached'}

    def estimate_usd(self, n_lines) -> float:
        """지금 누계에서 n_lines줄을 보낼 때의 추정 비용(모듈의 estimate_usd)."""
        return estimate_usd(n_lines, self.fixed, self.spend.total_usd())


class Llm(_Handle):
    """쓸 수 있는 LLM. client는 anthropic.Anthropic(이나 같은 messages.create를 가진 것)이고 today()는 UTC 'YYYY-MM-DD'다.
    timeout_errors는 클라이언트 시간 초과로 볼 예외 종류다. 쓸 수 없게 되면(cap_reached·key_rejected) usable이 거짓이 되고, 남은
    줄과 다음 classify는 부르지 않고 그 원인이다."""

    def __init__(self, client, defs, spend, sleep=time.sleep, today=_utc_day, timeout_errors=()):
        self.client, self.spend, self.sleep, self.today = client, spend, sleep, today
        self.timeout_errors = tuple(timeout_errors)
        self.system, self.schema, self.fixed = build_system(defs), schema(defs), fixed_bytes(defs)
        self.usable, self.cause = True, None

    def prompt_bytes(self, items) -> int:
        """요청 하나의 바이트 위 한도: 고정 몫 + user 메시지 + FRAME_BYTES. items는 (id, 글) 목록이다."""
        return self.fixed + len(user_message(items).encode('utf-8')) + FRAME_BYTES

    def classify(self, items) -> dict:
        """items는 (줄 키, 글) 목록이다. 줄 키 → ('ok', 결과) 또는 ('cause', 원인). BATCH줄씩 묶어 보내고 id는 묶음 안의 차례다."""
        out = {}
        for start in range(0, len(items), BATCH):
            chunk = items[start:start + BATCH]
            if self.usable:
                self._send(chunk, out)
            else:
                out.update((key, ('cause', self.cause)) for key, _ in chunk)
        return out

    def _send(self, chunk, out, haiku_only=False):
        """묶음 하나를 보내 out에 채운다. 판단은 머리 설명의 '다시 부르기'다. haiku_only면 Haiku만 쓴다(거절로 나눈 반쪽)."""
        keys = [key for key, _ in chunk]
        pending = {i: text for i, (_, text) in enumerate(chunk)}
        retries, wait, last, n = 0, 0, None, 0
        while pending:
            items = sorted(pending.items())
            pb = self.prompt_bytes(items)
            model = pick_model(self.spend.total_usd(), pb, haiku_only)
            if model is None:
                self._stop('cap_reached')
                break
            if wait:
                self.sleep(wait)
            n += 1
            try:
                resp = self.client.messages.create(
                    model=model, max_tokens=MAX_TOKENS,
                    system=[{'type': 'text', 'text': self.system, 'cache_control': {'type': 'ephemeral'}}],
                    messages=[{'role': 'user', 'content': user_message(items)}],
                    output_config={'effort': EFFORT, 'format': {'type': 'json_schema', 'schema': self.schema}})
            except Exception as e:                     # SDK 오류·연결 끊김·시간 초과. 그 밖의 예외도 다시 부른다
                timeout = isinstance(e, self.timeout_errors)
                status = None if timeout else getattr(e, 'status_code', None)
                log.warning('LLM 부르기 실패(%d번째, 모델 %s): %s%s', n, model, type(e).__name__,
                            '' if status is None else f' HTTP {status}')
                if timeout:                            # 서버가 청구했을 수 있다: 그 호출의 상한을 누계에 더한다(R31)
                    self.spend.add_timeout(model, call_bound_usd(model, pb), self.today())
                if status in _KEY_REJECTED:
                    self._stop('key_rejected')
                    break
                last = 'api_error'
                if status in _FINAL or retries == RETRIES:
                    break
                retries += 1
                wait = 2 ** retries
                continue
            self._book(resp, model)
            stop = getattr(resp, 'stop_reason', None)
            if stop == 'refusal':
                log.warning('LLM 거절(%d번째, 모델 %s)', n, model)
                if model == SONNET:                    # 남은 줄을 Haiku로 한 번 더(다시 하기 횟수에 넣지 않는다)
                    haiku_only, wait = True, 0
                    continue
                if len(pending) > 1:                   # 거절은 그 줄만: 남은 줄을 반으로 나눠 따로 보낸다(줄 하나까지)
                    rest = [chunk[i] for i in sorted(pending)]
                    half = (len(rest) + 1) // 2
                    for part in (rest[:half], rest[half:]):
                        if self.usable:                # 반쪽도 부르기 전마다 pick_model로 비용 상한을 본다
                            self._send(part, out, haiku_only=True)
                        else:
                            out.update((key, ('cause', self.cause)) for key, _ in part)
                    return
                last = 'refusal'
                break
            if stop != 'max_tokens':                   # max_tokens인 답은 잘렸으므로 읽지 않는다
                for i, res in parse_results(_text(resp), pending).items():
                    out[keys[i]] = ('ok', res)
                    del pending[i]
                if not pending:
                    break
            log.warning('LLM 답을 쓰지 못함(%d번째, 모델 %s): %s, 받지 못한 줄 %d개', n, model, stop, len(pending))
            last = 'bad_output'
            if retries == RETRIES:
                break
            retries += 1
            wait = 0
        for i in pending:
            out[keys[i]] = ('cause', last if self.usable else self.cause)

    def _book(self, resp, model):
        """답을 받은 호출을 답의 model과 usage로 기록한다(답이 나빠도). 답에 model이 없으면 고른 모델로 센다."""
        usage, name = getattr(resp, 'usage', None), getattr(resp, 'model', None)
        self.spend.add(name if isinstance(name, str) and name else model,
                       _tokens(usage, 'input_tokens'), _tokens(usage, 'output_tokens'), self.today(),
                       cache_write_tokens=_tokens(usage, 'cache_creation_input_tokens'),
                       cache_read_tokens=_tokens(usage, 'cache_read_input_tokens'))

    def _stop(self, cause):
        """쓸 수 없게 됐다(cap_reached·key_rejected): 남은 줄과 다음 묶음은 부르지 않는다."""
        self.usable, self.cause = False, cause
        log.warning('LLM을 더 부르지 않음: %s(누계 $%.4f / $%.0f)', cause, self.spend.total_usd(), CAP_USD)


class Unusable(_Handle):
    """쓸 수 없는 LLM(원인은 UNAVAILABLE 안). classify는 부르지 않고 모든 줄이 ('cause', 원인)이다. estimate_usd는 키 없이 처음
    배포한 뒤 알릴 금액에도 쓴다."""
    usable = False

    def __init__(self, cause, spend, fixed_bytes):
        if cause not in UNAVAILABLE:
            raise ValueError('Unusable의 원인은 UNAVAILABLE 안이어야 합니다')
        self.cause, self.spend, self.fixed = cause, spend, fixed_bytes

    def classify(self, items) -> dict:
        return {key: ('cause', self.cause) for key, _ in items}


def open_llm(data_dir, defs, env=None, *, http_client=None, sleep=time.sleep):
    """LLM 손잡이(Llm 또는 Unusable). 예외를 내지 않는다. env가 None이면 os.environ을 읽는다. 비용 기록은 <data_dir>/llm-spend.json.
    차례:
    1. env['LV_LLM_ENABLED'] != 'on' → llm_off(LLM 스위치, 기본 꺼짐). anthropic을 불러오지 않는다.
    2. ANTHROPIC_API_KEY가 비면(공백만이어도) → no_key. 불러오지 않는다.
    3. anthropic을 불러오지 못하면 → no_sdk(client를 만들다 실패해도 no_sdk다).
    4. 비용 기록을 읽지 못했거나 pick_model(누계, 고정 몫)이 None → cap_reached.
    5. client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=TIMEOUT_S, http_client가 있으면 그것도). SDK는 다시 부르지
       않고 이 모듈이 다시 부른다. 키를 꼭 넘겨 디스크의 다른 자격 증명을 집지 않게 한다. 시간 초과는 anthropic.APITimeoutError다."""
    env = os.environ if env is None else env
    spend = SpendLog(os.path.join(os.path.abspath(data_dir), _SPEND_FILE))
    fixed = fixed_bytes(defs)
    if env.get('LV_LLM_ENABLED') != 'on':
        return Unusable('llm_off', spend, fixed)
    key = (env.get('ANTHROPIC_API_KEY') or '').strip()
    if not key:
        return Unusable('no_key', spend, fixed)
    try:
        import anthropic
        timeout_errors = (anthropic.APITimeoutError,)
    except Exception as e:                             # 꾸러미가 없거나(venv 밖) 깨졌다
        log.warning('LLM 꾸러미를 불러오지 못함: %s', type(e).__name__)
        return Unusable('no_sdk', spend, fixed)
    if not spend.ok:
        log.warning('LLM 비용 기록 파일을 읽지 못해 부르지 않음(누계를 모름)')
        return Unusable('cap_reached', spend, fixed)
    if pick_model(spend.total_usd(), fixed) is None:
        return Unusable('cap_reached', spend, fixed)
    kwargs = {'api_key': key, 'max_retries': 0, 'timeout': TIMEOUT_S}
    if http_client is not None:
        kwargs['http_client'] = http_client
    try:
        client = anthropic.Anthropic(**kwargs)
    except Exception as e:                             # 예외 글에 키가 들 수 있으므로 종류만 남긴다
        log.warning('LLM 클라이언트를 만들지 못함: %s', type(e).__name__)
        return Unusable('no_sdk', spend, fixed)
    return Llm(client, defs, spend, sleep=sleep, timeout_errors=timeout_errors)

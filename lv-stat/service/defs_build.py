"""lv-stat 2판: 정의 파일(defs/techs.json) 만들기. 개발 때 쓰는 생성기다(표준 라이브러리만). 2026-11-28.

- 이 파일이 정의의 원본이다. defs/techs.json은 이 생성기가 쓴다. 손으로 고치지 않는다.
- 이 파일의 표를 고치면 DICT_VERSION을 올리고 다시 만든다: python3 -I lv-stat/service/defs_build.py
  (--check는 정의 파일이 만든 결과와 같은지만 본다. --out PATH는 다른 경로에 쓰거나 그 경로를 본다.)
- 재료(읽기만). 둘 중 하나가 바뀌면 다시 만들고 DICT_VERSION을 올린다. source에는 만든 때의 두 파일 해시를 적는다.
  - 팀 사전 job-skill/db/seed_dictionary.sql(능력·기술·상위 기술·기술-능력 연결·뺄 낱말): source.seedSha256
  - 옛 내 줄 뽑기의 라이브러리 사전 lv-stat/pipeline/lv_dict.py(JAVA·PY·NPM·NPM_EXACT·NPM_SCOPE → detect): source.lvDictSha256
- 카테고리는 설계 부록 A(팀 능력 → 우리 카테고리, 좁게)와 3장의 엇갈리는 기술 표를 따른다.
- 팀 사전에 없는 기술·더한 별칭·코드 탐지(detect)·잴 수 있는지(detectable)는 A4 표(EXTRA_TECHS 아래)가 정한다.
- 표가 앞서는 차례: 기술 > 종류 > 갈래 > 뺄 말 > 능력. 능력 말은 앞선 표에 이미 있는 말을 뺀다. 같은 말인지는 defs.py
  검사 13과 같은 키로 본다(norm에서 빈칸을 모두 지운 글. 대소문자를 가리는 짧은 말끼리는 글 그대로 비교).
- 목록은 (casefold, 글) 차례로 쓰고 겹치는 글은 뺀다. 예외: 능력 줄은 팀 차례, 갈래 줄은 BRANCHES 차례, 카테고리는 CODES 차례.
- 표의 이름이 팀 사전·lv_dict·정의와 맞지 않거나(틀린 이름은 조용히 무시되므로), 만든 정의가 defs.validate를 지나지
  못하면 ValueError로 멈추고 아무것도 쓰지 않는다.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import unicodedata

DICT_VERSION = '2026-11-29.1'

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..'))
SEED = os.path.join(REPO, 'job-skill', 'db', 'seed_dictionary.sql')
LV_DICT = os.path.join(REPO, 'lv-stat', 'pipeline', 'lv_dict.py')
OUT = os.path.join(HERE, 'defs', 'techs.json')
REBUILD = 'python3 -I lv-stat/service/defs_build.py'

# python3 -I는 스크립트 폴더를 sys.path에 넣지 않는다(worker.py와 같은 방식).
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import defs  # noqa: E402


def _sort_key(s):
    """defs.py 검사 7과 같은 차례: casefold, 그다음 글."""
    return (s.casefold(), s)


def _words(items):
    """겹치는 글을 뺀 (casefold, 글) 차례의 목록."""
    return sorted(set(items), key=_sort_key)


def _codes(categories):
    """카테고리 목록을 CODES 차례로 쓴다. CODES 밖의 값이 있으면 ValueError."""
    bad = sorted(set(categories) - set(defs.CODES))
    if bad:
        raise ValueError(f'CODES에 없는 카테고리입니다: {bad}')
    return [c for c in defs.CODES if c in categories]


# ---- 뺄 말·화면 말 ----

# 화면 말: 5·20·48번 능력의 줄이 화면에서 연동·개발한다는 뜻인지 가른다(LLM을 못 부르면 F). 「Claude 임시값」
SCREEN_WORDS = _words(['화면', '프론트엔드', '프론트', '클라이언트', 'UI', '웹 페이지', '앱 화면'])
# 보안 일반 말(S): 8번 능력 줄에서 인증·인가가 아닌 뜻을 가른다. QSH_WORDS에도 든다. 「Claude 임시값」
SEC_WORDS = _words(['시큐어 코딩', '보안 취약점', '취약점 분석', '취약점 진단', '모의 해킹', '모의해킹', '침투 테스트', '정보보안',
                    '정보 보안', '보안 정책', 'ISMS', 'OWASP', 'Zero Trust', '개인정보보호', '웹 보안', '보안 관제'])
# 코드 품질·테스트(Q) 말. 「Claude 임시값」
_Q_WORDS = ['테스트 코드', '단위 테스트', '통합 테스트', '테스트 케이스', '테스트 자동화', 'TDD', 'BDD', 'E2E', '코드 리뷰',
            '코드 품질', '정적 분석', '리팩토링', '리팩터링', '클린 코드', 'Clean Code', 'QA']
# 임베디드(H) 말. 「Claude 임시값」
_H_WORDS = ['임베디드', 'Embedded', '펌웨어', 'Firmware', 'RTOS', 'MCU', '마이크로컨트롤러', '아두이노', 'Arduino', '라즈베리파이',
            'Raspberry Pi', 'FPGA', '디바이스 드라이버', 'PLC', '회로 설계']
# Q·S·H 줄은 역량을 뽑지 않는다(2026-11-28 사용자 결정). Q + 보안 일반 + H. 「Claude 임시값」
QSH_WORDS = _words(_Q_WORDS + SEC_WORDS + _H_WORDS)
# 우리 변수가 재지 않는 줄(경력·학력·어학·근무 조건·소프트 스킬). 「Claude 임시값」
NONE_WORDS = _words(['경력', '년 이상', '년차', '신입', '학력', '학사', '석사', '박사', '전공', '졸업', '대졸', '외국어', '영어',
                     '일본어', '중국어', '토익', 'TOEIC', 'OPIc', '병역', '군필', '출퇴근', '거주', '근무 가능', '재택', '입사 가능',
                     '커뮤니케이션', '소통', '협업', '책임감', '주도적', '적극적', '열정', '성실', '논리적', '문제 해결', '팀워크',
                     '원활한', '학습 의지', '태도', '도메인 지식', '이해도'])
# 자격증 말: 카테고리와 같은 줄에 있으면 LLM에 묻는다(A6). 「Claude 임시값」
CONFLICT_WORDS = _words(['자격증', '자격 보유', '자격 소지', '자격 취득', 'Certified', 'Certification', '인증 보유', 'SQLD', 'SQLP',
                         'ADsP', '정보처리기사', 'SAA', 'CKA', 'CKAD'])
# 능력 말에서 뺄 낱말: 팀 '일반 낱말' 11개(팀 사전 exclude_word)와 너무 넓은 말 4개. 「Claude 임시값」
CAP_WORD_STOP = frozenset({'AI', 'AP', 'Data', 'Database', 'Embedding', 'Lifecycle', 'ML', '성능 튜닝', '최적화', '튜닝', '파이프라인',
                           'API', '프론트엔드', '모바일', '기타'})

# ---- 종류 30개: 이름 → (categories, 말). C2의 kind 값이다. 말은 「Claude 임시값」 ----

KINDS = {
    'language': (('L',), ()),
    'backend_framework': (('B',), ('백엔드 프레임워크', '웹 프레임워크', '서버 프레임워크')),
    'frontend_framework': (('F',), ('프론트엔드 프레임워크', '프론트 프레임워크', 'SPA 프레임워크')),
    'mobile_framework': (('F',), ()),
    'markup': (('F',), ()),
    'orm': (('D',), ('ORM',)),
    'rdbms': (('D',), ('RDBMS', 'RDB', '관계형 DB', '관계형 데이터베이스', '관계형')),
    'nosql': (('D',), ('NoSQL', '비관계형 DB', '비관계형')),
    'mq': (('B', 'E'), ('메시지 큐', '메시지 브로커', 'Message Queue', 'Message Broker', 'MQ', 'Queue')),
    'data_tool': (('E',), ()),
    'data_platform': (('E',), ()),
    'cloud': (('O',), ('클라우드', 'Cloud', '퍼블릭 클라우드', '클라우드 환경', 'Cloud Native', '클라우드 네이티브')),
    'container': (('O',), ('컨테이너', 'Container', '컨테이너 오케스트레이션')),
    'serverless': (('O',), ('서버리스', 'Serverless')),
    'baas': (('D', 'F'), ('BaaS',)),
    'iac': (('O',), ('IaC', 'laC', 'Infrastructure as Code')),
    'ci': (('O',), ('CI/CD', 'CICD', 'Cl/CD', '배포 파이프라인', '배포 자동화', 'DevOps', 'GitOps')),
    'api': (('B',), ()),
    'auth': (('B',), ()),
    'was': (('B',), ('WAS',)),
    'realtime_tech': (('B',), ()),
    'external_api': (('B', 'F'), ()),
    'ml_framework': (('A',), ('딥러닝 프레임워크', 'AI 프레임워크', 'AI프레임워크', 'ML 프레임워크', '머신러닝 프레임워크')),
    'llm_framework': (('A',), ('LLM 프레임워크',)),
    'llm_api': (('A',), ('LLM API',)),
    'llm_serving': (('A',), ()),
    'vector_db': (('A',), ('벡터 DB', '벡터DB', 'Vector DB', 'VectorDB', '벡터 데이터베이스')),
    'ml_technique': (('A',), ()),
    'ai_tool': (('A',), ('AI 코딩 도구', 'AI 개발 도구', 'AI개발 도구', 'AI 코딩 어시스턴트', '코딩 어시스턴트', '바이브 코딩',
                         'Vibe Coding', '에이전틱 코딩 도구')),
    'other': ((), ()),
}

# ---- 갈래 12줄: (이름, 카테고리, 말, evidence). BRANCHES 차례이고 external은 B 줄이 먼저다(branch_default) ----
# evidence는 부록 A '이유' 칸을 줄인 글이다. 말은 「Claude 임시값」.
# - 'Open API'는 넣지 않는다. Swagger의 별칭 OpenAPI(A4)와 빈칸만 다른 말이라 검사 13에 걸리고, 줄 훑기에서도 Swagger를 가린다.
# - 팀 별칭 SLLM·sLLM은 casefold가 같고 짧은 말이 아니라 대소문자를 가리지 않고 찾으므로 sLLM 하나만 둔다.
BRANCH_ROWS = [
    ('async', 'B', ('비동기', 'Async', 'asynchronous', '이벤트 기반 처리', '메시지 기반 처리'),
     '비동기·이벤트 기반 처리: B WAS 백그라운드 작업(큐 리스너·비동기 작업 + 실패 처리)'),
    ('realtime', 'B', ('실시간 통신', '실시간 동기화', '실시간 채팅', '양방향 통신'),
     '실시간 통신: B 부가 영역 실시간 통신(서버 쪽 WebSocket: Spring·NestJS·Django Channels·FastAPI·socket.io·ws). SSE는 세지 않음'),
    ('batch', 'B', ('배치 처리', '배치 프로그램', '배치 작업', '배치 시스템', '배치 서버', '스케줄러', '스케줄링', '정기 작업',
                    'Batch'),
     '배치·정해진 시간 실행: B WAS 백그라운드 작업 중 스케줄 실행(@Scheduled·Celery beat·node-cron·APScheduler 등 + 실패 처리). '
     '데이터 ETL 배치는 E'),
    ('external', 'B', ('외부 API', '외부 시스템 연동', '외부 플랫폼', '외부 서비스 연동', '서드파티', '써드파티', '3rd party',
                       'Third Party', '결제 연동', '결제 API', '결제 시스템 연동', 'PG 연동', 'PG사', '오픈 API'),
     '외부 플랫폼 연동(서버): B API 변수의 외부 API 호출(결제·메일·지도·AI·파일 저장소 등, 타임아웃 + 실패 처리)'),
    ('external', 'F', ('지도 API', '지도 SDK', '결제 SDK', '클라이언트 SDK'),
     '외부 플랫폼 연동(화면): F API 연동 수의 외부 REST(경로마다)와 외부 SDK(서비스당 1)'),
    ('dataplatform', 'E', ('데이터 웨어하우스', 'Data Warehouse', 'DW', 'DataLake', '데이터 레이크', 'Data Lake', '레이크하우스',
                           'Lakehouse', '데이터 마트', 'Data Mart', '데이터 플랫폼'),
     '데이터 플랫폼(DW·레이크하우스): E 부가 기술(Databricks·Snowflake·BigQuery·Iceberg·Hadoop)을 쓴 파일과 기간'),
    ('mobile', 'F', ('모바일 앱', '모바일 애플리케이션', '하이브리드 앱', '크로스 플랫폼 앱', '네이티브 앱', 'Android', '안드로이드',
                     'iOS'),
     '모바일 앱: 모바일 앱 화면 코드의 F API 연동·이벤트 처리(모바일 데이터 송수신은 재지 않음)'),
    ('ml', 'A', ('머신러닝', '머신 러닝', '딥러닝', '딥 러닝', '답러닝', 'Machine Learning', 'Deep Learning', 'NLP', '자연어 처리',
                 '모델 학습', '학습 데이터', 'ML 모델', '추천 모델', '예측 모델', '피처 엔지니어링', 'Feature Engineering'),
     '머신러닝·딥러닝: A의 ML 기법(학습·데이터 나누기·전처리·교차 검증·평가 지표·서빙)과 로컬 모델 연동'),
    ('llm', 'A', ('LLM', '생성형 AI', '생성 AI', 'Generative AI', 'GenAI', 'Gen AI', '프롬프트', 'Prompt', '프롬프트 설계',
                  'AI 에이전트', 'AI Agent', 'Agent', '에이전트', '에이전트 도구 호출', 'AI 오케스트레이션', '챗봇', 'Chatbot', 'GPT'),
     'LLM 응용: A의 LLM 연동(제공자·API 종류)·LLM 기법(RAG·도구 호출·에이전트·프롬프트 체인)·AI 기능'),
    ('finetune_serving', 'A', ('파인튜닝', '파인 튜닝', 'Fine-Tuning', 'Fine Tuning', 'Finetuning', 'sLLM', '모델 서빙',
                               'Model Serving', '추론 서버', '추론 서빙'),
     'LLM 파인튜닝·서빙: A 기법 fine_tuning(peft·trl·파인튜닝 API)과 serving(모델을 불러 API·화면에서 추론)'),
    ('mlops', 'A', ('MLOps', 'ML 파이프라인', '모델 배포', '모델 운영', '모델 모니터링', 'Kubeflow', 'MLflow'),
     'MLOps: A ML 기법 중 모델 저장·서빙·데이터 버전 관리(DVC). 의존성에만 있는 mlflow는 세지 않음'),
    ('vision', 'A', ('컴퓨터 비전', 'Computer Vision', '머신비전', '머신 비전', 'AI·머신비전', '영상처리', '영상 처리', '비전 AI',
                     '이미지 인식', '객체 탐지', 'Object Detection', 'OCR'),
     '컴퓨터 비전: A AI 연동의 vision 종류(YOLO·MediaPipe·EasyOCR·DeepFace·Cloud Vision·HF 이미지 작업). '
     'AI가 아닌 영상처리(OpenCV 등)는 재지 않음'),
]

# ---- 능력 62줄(팀 차례, 카테고리는 부록 A 그대로) ----


def _cap(*categories, apply=None, branch=None, kind=None, qsh=False, ai_tool=False, when=()):
    """능력 줄의 칸(name·words 빼고). 적지 않은 칸은 기본값: apply = categories, branch·kind None, qsh·aiTool 거짓, when []."""
    return {'categories': list(categories), 'apply': list(categories if apply is None else apply), 'branch': branch,
            'kind': kind, 'qsh': qsh, 'aiTool': ai_tool, 'when': list(when)}


# when 줄: ask이면 apply는 LLM을 부를 수 없을 때 쓰는 대체 답이다. 화면 말은 부록 A대로 F(연동·화면 개발 뜻).
_SCREEN = {'words': SCREEN_WORDS, 'apply': ['F'], 'qsh': False, 'ask': True}
_SECURITY = {'words': SEC_WORDS, 'apply': [], 'qsh': True, 'ask': False}

CAPABILITIES = {
    '프로그래밍 언어': _cap('L'),                                                         # 1
    'SQL': _cap('L', 'D'),                                                                # 2 「결정」
    '백엔드 프레임워크': _cap('B', kind='backend_framework'),                             # 3
    'ORM·데이터 접근': _cap('D', kind='orm'),                                             # 4
    'API 설계': _cap('B', when=[_SCREEN]),                                                # 5
    'MSA': _cap(),                                                                        # 6
    '이벤트 기반 아키텍처': _cap(branch='async'),                                         # 7 '비동기 처리' 뜻만 B(갈래 말)
    '보안·인증': _cap('B', when=[_SECURITY]),                                             # 8 「결정」 보안 일반은 없음
    '프론트엔드 프레임워크': _cap('F', kind='frontend_framework'),                        # 9
    '테스트 자동화': _cap(qsh=True),                                                      # 10 「결정」 Q는 뺌
    '빌드·모노레포': _cap(),                                                              # 11
    '모바일 앱': _cap('F', branch='mobile'),                                              # 12
    '데이터베이스': _cap('D'),                                                            # 13
    '관계형 DB': _cap('D', kind='rdbms'),                                                 # 14
    'NoSQL DB': _cap('D', kind='nosql'),                                                  # 15
    'DB 설계·튜닝': _cap('D'),                                                            # 16
    '데이터 마이그레이션': _cap(),                                                        # 17
    '데이터 파이프라인': _cap('E'),                                                       # 18
    '데이터 플랫폼': _cap('E', branch='dataplatform'),                                    # 19
    'BI·시각화': _cap(when=[_SCREEN]),                                                    # 20 '대시보드'가 화면 개발 뜻이면 F
    '의료정보 표준': _cap(),                                                              # 21
    '메시지 브로커': _cap('B', 'E', kind='mq'),                                           # 22
    '클라우드': _cap('O', kind='cloud'),                                                  # 23
    '컨테이너': _cap('O', kind='container'),                                              # 24
    '컨테이너 오케스트레이션': _cap('O', kind='container'),                               # 25
    '서버리스·호스팅': _cap('O', 'D', 'F', apply=[]),                                     # 26 구성 기술별로만
    'IaC': _cap('O', kind='iac'),                                                         # 27
    'CI/CD': _cap('O', kind='ci'),                                                        # 28
    '버전 관리': _cap(),                                                                  # 29 「결정」
    '운영체제': _cap(),                                                                   # 30
    '웹·WAS 서버': _cap('B', kind='was'),                                                 # 31 WAS만
    '모니터링·관측': _cap(),                                                              # 32
    '네트워크': _cap(),                                                                   # 33
    '머신러닝·딥러닝': _cap('A', branch='ml'),                                            # 34
    '딥러닝 프레임워크': _cap('A', kind='ml_framework'),                                  # 35
    'LLM 응용': _cap('A', branch='llm'),                                                  # 36
    'LLM 파인튜닝·서빙': _cap('A', branch='finetune_serving'),                            # 37
    '모델 경량화·최적화': _cap('A'),                                                      # 38 「모름」
    'MLOps': _cap('A', branch='mlops'),                                                   # 39
    '수학·통계 기초': _cap(),                                                             # 40
    '개발 도구': _cap(),                                                                  # 41
    'AI 코딩 도구': _cap('A', ai_tool=True),                                              # 42 「결정」 줄 규칙 7
    '디자인 협업': _cap(),                                                                # 43
    'CMS': _cap(),                                                                        # 44
    '개발 방법론': _cap(),                                                                # 45
    '벡터 DB': _cap('A', kind='vector_db'),                                               # 46
    '실시간 처리': _cap('B', branch='realtime'),                                          # 47
    '외부 플랫폼 연동': _cap('B', 'F', apply=['B'], branch='external', when=[_SCREEN]),   # 48
    '배치 처리': _cap('B', branch='batch'),                                               # 49
    '백엔드 개발': _cap('B'),                                                             # 50
    '레거시 현대화': _cap(),                                                              # 51
    '데이터 수집·크롤링': _cap(),                                                         # 52
    '데이터 처리·분석': _cap(),                                                           # 53
    '데이터 품질·표준화': _cap(),                                                         # 54
    '가상화': _cap(),                                                                     # 55
    '디버깅·트러블슈팅': _cap(),                                                          # 56
    '컴퓨터 비전': _cap('A', branch='vision'),                                            # 57
    '3D 데이터 처리': _cap(),                                                             # 58
    'GIS·공간 데이터': _cap(),                                                            # 59
    '물류 시스템': _cap(),                                                                # 60
    '방송·스트리밍 도구': _cap(),                                                         # 61
    '기타': _cap(),                                                                       # 62
}

# ---- 기술(팀 사전 184개 몫) ----

# 다른 기술로 합칠 이름. 합친 이름(과 그 팀 별칭)은 대상 기술의 별칭이 된다.
MERGE = {'PL/SQL': 'SQL', 'Torch': 'PyTorch', 'Spring Framework': 'Spring'}

# 주 능력 → 기술 종류. 없으면 other다.
TECH_KIND_BY_CAP = {
    '프로그래밍 언어': 'language', 'SQL': 'language', '백엔드 프레임워크': 'backend_framework', 'ORM·데이터 접근': 'orm',
    'API 설계': 'api', '보안·인증': 'auth', '프론트엔드 프레임워크': 'frontend_framework', '모바일 앱': 'mobile_framework',
    '관계형 DB': 'rdbms', 'NoSQL DB': 'nosql', '데이터 파이프라인': 'data_tool', '데이터 플랫폼': 'data_platform',
    '메시지 브로커': 'mq', '클라우드': 'cloud', '컨테이너': 'container', '컨테이너 오케스트레이션': 'container',
    '서버리스·호스팅': 'serverless', 'IaC': 'iac', 'CI/CD': 'ci', '웹·WAS 서버': 'was', '딥러닝 프레임워크': 'ml_framework',
    'LLM 응용': 'llm_framework', 'LLM 파인튜닝·서빙': 'llm_serving', '모델 경량화·최적화': 'ml_technique',
    'AI 코딩 도구': 'ai_tool', '벡터 DB': 'vector_db', '실시간 처리': 'realtime_tech', '외부 플랫폼 연동': 'external_api',
}

# 기술별 카테고리(부록 A '구성 기술별' 칸과 3장의 엇갈리는 기술 표). 없는 기술은 주 능력의 카테고리를 쓴다.
CATEGORY_OVERRIDES = {
    'Kafka': ['E'], 'Athena': ['E'],                                 # Kafka → E만 「결정」(22번). Athena → E 「모름」(23번)
    'RabbitMQ': ['B'], 'NATS': ['B'], 'SQS': ['B'],                  # 22번: B는 WAS 백그라운드 작업의 큐 소비
    'Redis': ['B', 'D'], 'ElastiCache': ['B', 'D'],                  # 3장 「결정」: D + B(캐시)
    'S3': ['O', 'B'],                                                # 23번: B(파일 저장소·외부 API) + O(s3 sync 배포)
    'RDS': ['D'], 'Aurora': ['D'], 'DynamoDB': ['D'],                # 23번: 하위 서비스는 재는 카테고리로
    'Lambda': ['O'], 'EC2': ['O'], 'ECS': ['O'], 'EKS': ['O'], 'CloudFormation': ['O'],
    'Serverless Framework': ['O'], 'Vercel': ['O'],
    'Supabase': ['D', 'F'],                                          # 26번: BaaS는 F(API 연동) + D(그 DB)
    # Firebase(부록 A 26번)는 이름 둘로 나눈다(R30). 'Firebase'는 D·F(BaaS·Firestore)이고 SDK(Firestore·인증 등)를 쓴 근거로
    # 잰다. 배포(firebase.json의 hosting·functions, `firebase deploy`)는 O만 가진 이름 'Firebase Hosting'(A4)이 맡고, B5가
    # `paas.firebase` 근거에서 그 이름을 낸다. 그래서 'Firebase'만 적힌 줄은 D·F 축만 받고 O 축은 받지 않는다.
    'Firebase': ['D', 'F'],
    'GraphQL': ['B', 'F'],                                           # 5번: B·F 「모름」
    'API Gateway': [], 'DMS': [], 'HashiCorp Vault': [], 'Boundary': [], 'Phaser': [], 'Apache': [], 'Nginx': [],
    'Lakeview': [],                                                  # 없음(부록 A 5·8·9·17·19·20·31번)
}

# 기술별 종류. 없으면 TECH_KIND_BY_CAP[주 능력], 그것도 없으면 other다. categories가 비면 언제나 other다.
KIND_OVERRIDES = {
    'S3': 'cloud', 'EC2': 'cloud', 'RDS': 'rdbms', 'Aurora': 'rdbms', 'DynamoDB': 'nosql', 'ElastiCache': 'nosql',
    'SQS': 'mq', 'Lambda': 'serverless', 'Serverless Framework': 'serverless', 'Vercel': 'serverless', 'ECS': 'container',
    'EKS': 'container', 'CloudFormation': 'iac', 'Athena': 'data_platform', 'Supabase': 'baas', 'Firebase': 'baas',
    'HTML': 'markup', 'CSS': 'markup',
    # 부록 A 12번: FCM(푸시 SDK) 줄은 F 「모름」(s2에 푸시 SDK 규칙이 없음). 주 능력(모바일 앱)대로 mobile_framework면
    # '예시' 줄이 회원의 그 종류 값(Flutter·React Native)을 빌린다(C4 규칙 2).
    'FCM': 'other',
    # 부록 A 47번: Webhook은 실시간 통신이 아니라 API 변수로 잰다(실시간 처리 종류에 넣지 않음).
    'Webhook': 'api',
}

QSH_TECHS = frozenset({'Jest', 'Storybook'})        # Q·S·H 기술(줄에 이 이름만 있으면 뺀다)
DROP_ALIASES = frozenset({'노드'})                  # 팀 별칭이지만 '쿠버네티스 노드' 같은 줄의 오탐이라 뺀다(Node.js)

# ---- A4: 팀 사전에 없는 기술·더한 별칭·찾기만 하는 글·lv_dict 이름 대응·코드 탐지·잴 수 있는 이름 ----

# 팀 사전에 없는 기술: (종류, 카테고리, Q·S·H, ((이름, 별칭…), …)). 이름·별칭은 「Claude 임시값」(계획 A4 표)
EXTRA_TECHS = (
    ('language', ('L',), False, (     # score.ts의 24개 언어와 맞춘다(팀 13개 + 11개)
        ('Dart', '다트'), ('Ruby', '루비'), ('Scala', '스칼라'), ('Objective-C',),
        ('Shell', 'Bash', 'Shell Script', '쉘', '셸', '쉘 스크립트', '셸 스크립트'),
        ('PowerShell', 'Power Shell', '파워쉘', '파워셸'), ('R',), ('Lua',), ('Groovy',), ('Cuda',), ('F#',))),
    ('orm', ('D',), False, (
        ('Prisma',), ('TypeORM',), ('Sequelize',), ('Drizzle', 'Drizzle ORM'), ('jOOQ',), ('Exposed',), ('SQLModel',),
        ('Peewee',), ('Tortoise ORM',))),
    ('backend_framework', ('B',), False, (
        ('Spring Batch', '스프링 배치'), ('Spring Cloud', '스프링 클라우드'), ('Koa', 'Koa.js'), ('Fastify',), ('Hono',),
        ('Ktor',), ('Servlet', 'JSP', '서블릿', 'Servlet/JSP'))),
    ('auth', ('B',), False, (('JWT', 'JSON Web Token'), ('Keycloak',))),
    ('api', ('B',), False, (('Swagger', 'OpenAPI', 'Swagger/OpenAPI', 'SpringDoc'),)),
    ('mq', ('B',), False, (('Celery',), ('BullMQ',), ('ActiveMQ',), ('RocketMQ',))),
    ('data_tool', ('E',), False, (('dbt',), ('Flink', 'Apache Flink'))),
    ('frontend_framework', ('F',), False, (('Svelte', 'SvelteKit'),)),
    ('markup', ('F',), False, (('Tailwind CSS', 'Tailwind', 'TailwindCSS'),)),
    ('mobile_framework', ('F',), False, (('Expo',),)),
    ('llm_api', ('A',), False, (      # 정규 이름은 OpenAI다(OpenAI API는 별칭)
        ('OpenAI', 'OpenAI API', '오픈AI'), ('Anthropic', 'Anthropic API', 'Claude API'), ('Gemini API',), ('Ollama',))),
    ('ml_framework', ('A',), False, (
        ('Hugging Face Transformers', 'Transformers', 'Hugging Face', 'HuggingFace', '허깅페이스'),
        ('scikit-learn', 'sklearn', '사이킷런'), ('XGBoost',), ('YOLO',))),
    ('llm_framework', ('A',), False, (('Spring AI',), ('LangChain4j',), ('MCP', 'MCP SDK', 'Model Context Protocol'))),
    ('vector_db', ('A',), False, (('pgvector',),)),
    ('ai_tool', ('A',), False, (('GitHub Copilot', 'Copilot', '코파일럿'), ('Claude Code', '클로드 코드'), ('Windsurf',))),
    ('iac', ('O',), False, (('Pulumi',), ('AWS CDK', 'CDK'))),      # AWS CDK는 B5가 `cdk deploy`에서 내는 대상 이름(R38)
    ('ci', ('O',), False, (('GitLab CI', 'GitLab CI/CD'),)),
    # 아래 O 이름은 B5가 배포 근거에서 내는 대상 이름이다(Firebase Hosting은 paas.firebase, R30). 정의에 없으면 그 근거는
    # 작업자에서 unmapped로 버려지고, 그 이름이 적힌 줄은 O 전체 LV를 받는다(설계 2장 '실패로 볼 것'). 그래서 O 기술로 둔다.
    ('serverless', ('O',), False, (
        ('Heroku', '헤로쿠'), ('Netlify',), ('Render', 'Render.com'), ('Railway',), ('Fly.io',), ('Koyeb',), ('Dokku',),
        ('CapRover',), ('Elastic Beanstalk', 'AWS Elastic Beanstalk', 'Beanstalk'), ('Amplify', 'AWS Amplify'),
        ('App Runner', 'AWS App Runner', 'AppRunner'), ('Firebase Hosting', 'Firebase 호스팅', '파이어베이스 호스팅'))),
    ('cloud', ('O',), False, (('DigitalOcean', 'Digital Ocean', '디지털오션'),)),
    ('container', ('O',), False, (('Helm',),)),
    ('external_api', ('B',), False, (
        ('Toss Payments', '토스페이먼츠', '토스 페이먼츠'), ('PortOne', '포트원', '아임포트', 'Iamport'), ('Stripe',))),
    ('other', (), False, (('Jira', '지라'), ('Confluence', '컨플루언스'), ('OpenCV',))),
    ('other', (), True, (             # 시험·품질 도구: Q·S·H 기술(줄에 이 이름만 있으면 뺀다)
        ('JUnit',), ('pytest',), ('Mockito',), ('Cypress',), ('Playwright',), ('Selenium',), ('Vitest',), ('k6',),
        ('nGrinder',), ('JMeter',), ('Locust',), ('Gatling',), ('SonarQube',))),
)

# 팀 기술에 더하는 별칭(keys.py의 한글·영문 표기 포함). 「Claude 임시값」(계획 A4 표)
# 오탐 고침: '노드'는 DROP_ALIASES로 빼고, '뷰'·'깃'·'네스트'는 별칭으로 두지 않는다. 팀 'LLM 모델' 낱말(gpt·claude 등)은
# 어느 기술의 이름·별칭도 아니다(keys.py의 gpt → OpenAI, chatgpt·claude → AI 도구 대응은 옮기지 않는다).
EXTRA_ALIASES = {
    'Spring': ('스프링', 'Spring MVC'), 'Spring Boot': ('Spring-Boot',), 'Java': ('자바',),
    'JavaScript': ('자바스크립트', '자바 스크립트', 'Java Script'), 'TypeScript': ('타입스크립트',), 'Kotlin': ('코틀린',),
    'Python': ('파이썬',), 'Node.js': ('노드JS', '노드 JS'), 'NestJS': ('네스트JS', 'Nest.js'), 'Django': ('장고',),
    'React': ('리액트', 'React.js', 'ReactJS'), 'React Native': ('리액트 네이티브',), 'Vue': ('뷰JS',),
    'MyBatis': ('마이바티스',), 'Spring Security': ('스프링 시큐리티',),
    'PostgreSQL': ('포스트그레스', '포스트그레SQL', 'Postgres'), 'Oracle': ('오라클', 'Oracle DB'),
    'MongoDB': ('몽고DB', '몽고 DB'), 'Redis': ('레디스',), 'Elasticsearch': ('엘라스틱서치', '엘라스틱 서치', 'OpenSearch', 'ELK'),
    'Kafka': ('카프카', 'Apache Kafka'), 'Docker': ('도커',), 'Kubernetes': ('쿠버네티스', 'k8s'), 'Jenkins': ('젠킨스',),
    'Terraform': ('테라폼',), 'AWS': ('Amazon Web Services', '아마존 웹 서비스'),
    'GCP': ('Google Cloud', 'Google Cloud Platform', '구글 클라우드'), 'Azure': ('애저', 'Microsoft Azure'),
    'Linux': ('리눅스',), 'GitHub': ('깃허브',), 'WebSocket': ('웹 소켓', 'Socket.IO'), 'Prometheus': ('프로메테우스',),
    'Grafana': ('그라파나',), 'LangChain': ('랭체인',), 'PyTorch': ('파이토치',), 'TensorFlow': ('텐서플로',),
    'C#': ('.NET', '닷넷'), 'Flutter': ('플러터',), 'Firebase': ('파이어베이스',), 'Apache Airflow': ('Airflow', '에어플로우'),
    'Spark': ('Apache Spark',), 'Iceberg': ('Apache Iceberg',), 'Hadoop': ('Apache Hadoop',),
    'Tanstack Query': ('TanStack Query', 'React Query'), 'Lambda': ('AWS Lambda',),
    # ChromaDB는 팀 별칭과 같다. 띄어 쓴 'Chroma DB'도 이름이어야 그 안의 'DB'가 데이터베이스 능력으로 잡히지 않는다
    # (linescan: 첫째 훑기 말 안에 다 든 능력 말은 버림. 부록 A 46번: 벡터 DB 줄은 A만)
    'Chroma': ('ChromaDB', 'Chroma DB'),
}

# 찾기(Defs.canonical)에만 쓰고 줄 글 훑기(phrases)에는 쓰지 않는 글. Render는 'React render 최적화' 같은 줄의 오탐을 막는다
# (줄 글에서는 Render.com으로 찾는다).
NO_SCAN = {'Lambda': ['Lambda'], 'YouTube API': ['YouTube'], 'Boundary': ['Boundary'], 'Render': ['Render']}
# 대소문자를 가려 훑는 글(2자 이하이고 ASCII 글자가 있는 글은 적지 않아도 가린다). 소문자 cursor(커서 기반 페이지네이션 같은
# 일반 낱말)는 Cursor로 세지 않는다.
CASE_SENSITIVE = {'Cursor': ['Cursor']}

# lv_dict 도구 이름 241개 → 정의의 정규 이름(None이면 옮기지 않는다). 손으로 적는다(계획 A4).
# - 같은 이름의 기술이 있으면 그 기술이다. 예외: Azure는 None이다(부록 A 23번: 클라우드 이름은 배포 근거로만 붙인다.
#   SDK를 써서는 세지 않는다).
# - 벡터 DB는 여러 기술을 묶은 이름이라 None이다(DETECT_EXTRA가 기술마다 준다). 상태 관리·입력 검증과 정의에 없는 도구
#   (유틸·캐시·스케줄러·HTTP 도구 등)도 None이다.
LVDICT_NAME_MAP = {
    # 같은 이름의 기술(팀 사전·EXTRA_TECHS)
    'ActiveMQ': 'ActiveMQ', 'Angular': 'Angular', 'AWS CDK': 'AWS CDK', 'BullMQ': 'BullMQ', 'Celery': 'Celery',
    'Cypress': 'Cypress', 'Datadog': 'Datadog', 'Django': 'Django', 'Drizzle': 'Drizzle', 'Elasticsearch': 'Elasticsearch',
    'Expo': 'Expo', 'Exposed': 'Exposed', 'Express': 'Express', 'FastAPI': 'FastAPI', 'Fastify': 'Fastify',
    'Firebase': 'Firebase', 'Flask': 'Flask', 'Flink': 'Flink', 'Gatling': 'Gatling', 'Gemini API': 'Gemini API',
    'GraphQL': 'GraphQL', 'gRPC': 'gRPC', 'Hono': 'Hono', 'Jest': 'Jest', 'jOOQ': 'jOOQ', 'JPA': 'JPA', 'JUnit': 'JUnit',
    'JWT': 'JWT', 'k6': 'k6', 'Kafka': 'Kafka', 'Keycloak': 'Keycloak', 'Koa': 'Koa', 'Ktor': 'Ktor', 'LangChain': 'LangChain',
    'LangChain4j': 'LangChain4j', 'LangGraph': 'LangGraph', 'LlamaIndex': 'LlamaIndex', 'Locust': 'Locust',
    'Mockito': 'Mockito', 'MongoDB': 'MongoDB', 'MyBatis': 'MyBatis', 'MySQL': 'MySQL', 'NATS': 'NATS', 'NestJS': 'NestJS',
    'Next.js': 'Next.js', 'nGrinder': 'nGrinder', 'Ollama': 'Ollama', 'OpenCV': 'OpenCV', 'OpenTelemetry': 'OpenTelemetry',
    'Pandas': 'Pandas', 'Peewee': 'Peewee', 'pgvector': 'pgvector', 'Playwright': 'Playwright', 'PostgreSQL': 'PostgreSQL',
    'Prisma': 'Prisma', 'Prometheus': 'Prometheus', 'Pulumi': 'Pulumi', 'pytest': 'pytest', 'PyTorch': 'PyTorch',
    'QueryDSL': 'QueryDSL', 'RabbitMQ': 'RabbitMQ', 'React': 'React', 'React Native': 'React Native', 'Redis': 'Redis',
    'RocketMQ': 'RocketMQ', 'scikit-learn': 'scikit-learn', 'Selenium': 'Selenium', 'Sentry': 'Sentry',
    'Sequelize': 'Sequelize', 'Servlet': 'Servlet', 'Spring': 'Spring', 'Spring AI': 'Spring AI',
    'Spring Batch': 'Spring Batch', 'Spring Cloud': 'Spring Cloud', 'Spring Security': 'Spring Security',
    'SQLAlchemy': 'SQLAlchemy', 'SQLModel': 'SQLModel', 'Stripe': 'Stripe', 'Supabase': 'Supabase', 'Svelte': 'Svelte',
    'Tailwind CSS': 'Tailwind CSS', 'TensorFlow': 'TensorFlow', 'Tortoise ORM': 'Tortoise ORM',
    'Toss Payments': 'Toss Payments', 'TypeORM': 'TypeORM', 'Vitest': 'Vitest', 'Vue': 'Vue', 'WebSocket': 'WebSocket',
    'XGBoost': 'XGBoost', 'YOLO': 'YOLO',
    # 이름을 바꾸는 것
    'Anthropic API': 'Anthropic', 'AWS SQS': 'SQS', 'Django REST framework': 'Django', 'Eureka': 'Spring Cloud',
    'Iamport': 'PortOne', 'Kotlin JDSL': 'JPA', 'MCP SDK': 'MCP', 'NestJS Microservices': 'NestJS', 'OpenAI API': 'OpenAI',
    'OpenFeign': 'Spring Cloud', 'OpenSearch': 'Elasticsearch', 'React Router': 'React', 'Spring AOP': 'Spring',
    'Spring Cloud Gateway': 'Spring Cloud', 'Spring Cloud Stream': 'Spring Cloud', 'Spring Data': 'Spring',
    'Spring JDBC': 'Spring', 'Spring Mail': 'Spring', 'Spring Retry': 'Spring', 'SQL Server': 'MS-SQL',
    'Swagger/OpenAPI': 'Swagger', 'TanStack Query': 'Tanstack Query', 'Transformers': 'Hugging Face Transformers',
    '아임포트': 'PortOne', '포트원': 'PortOne',
    # None: 클라우드 SDK(부록 A 23번)
    'AWS SDK': None, 'Azure': None, 'Azure SDK': None, 'Google Cloud': None, 'Google Cloud SDK': None,
    'Google Pub/Sub': None, 'OCI SDK': None,
    # None: 여러 기술을 묶은 이름·상태 관리·입력 검증
    '벡터 DB': None, '상태 관리': None, '입력 검증': None,
    # None: 정의에 없는 도구 — 캐시
    'aiocache': None, 'cache-manager': None, 'cachetools': None, 'Caffeine': None, 'Ehcache': None,
    'fastapi-cache': None, 'Hazelcast': None, 'lru-cache': None, 'node-cache': None,
    # 스케줄러
    'APScheduler': None, 'node-cron': None, 'Quartz': None,
    # HTTP
    'aiohttp': None, 'axios': None, 'got': None, 'HttpClient': None, 'httpx': None, 'ky': None, 'node-fetch': None,
    'OkHttp': None, 'requests': None, 'Retrofit': None,
    # 큐·메시징(정의의 mq 기술이 아님)
    'arq': None, 'Dramatiq': None, 'FastStream': None, 'Huey': None, 'Inngest': None, 'JMS': None, 'MQTT': None,
    'pg-boss': None, 'Pulsar': None, 'RQ': None, 'Taskiq': None,
    # 결제(정의의 결제 기술은 Toss Payments·PortOne·Stripe)
    'Adyen': None, 'Bootpay': None, 'Braintree': None, 'Mercado Pago': None, 'Midtrans': None, 'PayOS': None,
    'PayPal': None, 'Paystack': None, 'Razorpay': None, 'Square': None, 'Xendit': None,
    # 인증
    'Auth.js': None, 'Auth0': None, 'Authlib': None, 'Better Auth': None, 'Clerk': None, 'django-allauth': None,
    'NextAuth': None, 'Okta': None, 'Passport': None,
    # 시험
    'ArchUnit': None, 'AssertJ': None, 'Hamcrest': None, 'Hypothesis': None, 'Kotest': None, 'Mocha': None,
    'MockK': None, 'REST Assured': None, 'Supertest': None, 'Testcontainers': None, 'Testing Library': None,
    'WireMock': None,
    # 모니터링
    'Elastic APM': None, 'Logfire': None, 'Micrometer': None, 'New Relic': None, 'Zipkin': None,
    # DB 도구·그 밖의 DB
    'Alembic': None, 'Flyway': None, 'Liquibase': None, 'Neo4j': None,
    # AI·데이터 라이브러리
    'DJL': None, 'GeoPandas': None, 'Groq': None, 'Matplotlib': None, 'NumPy': None, 'ONNX Runtime': None, 'SciPy': None,
    # 화면·앱 라이브러리
    'D3': None, 'Electron': None, 'MUI': None, 'Recharts': None, 'Three.js': None, 'Vite': None,
    # 그 밖의 유틸
    'Apache POI': None, 'Apache Tika': None, 'BeautifulSoup': None, 'Bean Validation': None, 'Bucket4j': None,
    'Cloudinary': None, 'Google API': None, 'Gson': None, 'Jackson': None, 'JavaMail': None, 'Jinja2': None,
    'Jsoup': None, 'Kotlin Coroutines': None, 'Lombok': None, 'MapStruct': None, 'MinIO': None, 'Netty': None,
    'Nodemailer': None, 'PDFBox': None, 'Pillow': None, 'Pydantic': None, 'Reactor': None, 'Resilience4j': None,
    'Scrapy': None, 'SOLAPI': None, 'Stellar SDK': None, 'Tesseract OCR': None, 'Thymeleaf': None, 'trafilatura': None,
}

# 코드 탐지에 더하는 줄(lv_dict에서 옮긴 줄에 더한다). 꼴은 C1 'detect 꼴' 표가 유일한 기준이다(B7·B8이 그대로 읽는다).
# 「Claude 임시값」(계획 A4 표. Node.js 줄은 Task 8 사전 판정)
# - O 이름의 배포 파일·배포 명령 칸은 '잴 수 있는지'를 정하고 근거를 적어 두는 몫이다. 작업자(B8)는 O 이름을 B5의 배포
#   근거로만 붙인다. 그래서 O와 다른 카테고리를 함께 가진 이름(S3)의 detect에는 다른 카테고리의 '썼다' 근거(SDK)만 둔다.
#   배포 글을 두면 B8이 그 글로 B에도 '썼다'를 붙인다(S3의 `aws s3 sync|cp`를 뺀 까닭이다. S3의 O는 B5가 그 명령으로 낸다).
# - Firebase는 O가 아니므로(R30) SDK만 두고, firebase.json·`firebase deploy`는 O만 가진 Firebase Hosting에 둔다.
DETECT_EXTRA = {
    'Spring Boot': {'deps': ['maven:org.springframework.boot:*'], 'imports': ['java:org.springframework.boot']},
    'Node.js': {'deps': ['npm:express', 'npm:@nestjs/core', 'npm:koa', 'npm:fastify', 'npm:hono'],
                'imports': ['js:express', 'js:@nestjs/core', 'js:@nestjs/common']},
    'Tomcat': {'deps': ['maven:org.springframework.boot:spring-boot-starter-web',
                        'maven:org.springframework.boot:spring-boot-starter-tomcat'],
               'configs': ['server.tomcat.']},
    'REST API': {'imports': ['java:org.springframework.web.bind.annotation', 'py:fastapi', 'py:rest_framework', 'js:express',
                             'js:@nestjs/common']},
    'JWT': {'deps': ['npm:jsonwebtoken', 'pypi:pyjwt', 'maven:io.jsonwebtoken:*'],
            'imports': ['java:io.jsonwebtoken', 'java:com.auth0.jwt', 'py:jwt', 'js:jsonwebtoken', 'js:jose',
                        'java:com.nimbusds.jose', 'java:com.nimbusds.jwt']},     # lv_dict의 com.nimbusds 대신(DETECT_DROP)
    'OAuth': {'imports': ['java:org.springframework.security.oauth2', 'py:authlib', 'js:passport-google-oauth20',
                          'js:@react-oauth/google']},
    'Swagger': {'deps': ['maven:org.springdoc:*', 'maven:io.springfox:*']},
    'MySQL': {'deps': ['maven:com.mysql:mysql-connector-j', 'maven:mysql:mysql-connector-java', 'npm:mysql', 'npm:mysql2',
                       'pypi:mysqlclient', 'pypi:pymysql'],
              'configs': ['jdbc:mysql:', 'mysql://']},
    'PostgreSQL': {'deps': ['maven:org.postgresql:postgresql', 'npm:pg', 'pypi:psycopg', 'pypi:psycopg2',
                            'pypi:psycopg2-binary', 'pypi:asyncpg'],
                   'configs': ['jdbc:postgresql:', 'postgres://', 'postgresql://']},
    'MariaDB': {'deps': ['maven:org.mariadb.jdbc:mariadb-java-client', 'npm:mariadb'], 'configs': ['jdbc:mariadb:']},
    'Oracle': {'deps': ['maven:com.oracle.database.jdbc:*', 'npm:oracledb', 'pypi:oracledb'], 'configs': ['jdbc:oracle:']},
    'MS-SQL': {'deps': ['maven:com.microsoft.sqlserver:mssql-jdbc', 'npm:mssql', 'pypi:pymssql'],
               'configs': ['jdbc:sqlserver:']},
    'SQLite': {'deps': ['npm:sqlite3', 'npm:better-sqlite3', 'maven:org.xerial:sqlite-jdbc'], 'imports': ['py:sqlite3'],
               'configs': ['jdbc:sqlite:', 'sqlite:///']},
    'Tibero': {'configs': ['jdbc:tibero:']},
    'MongoDB': {'configs': ['mongodb://', 'mongodb+srv://']},
    'Redis': {'configs': ['redis://', 'rediss://', 'spring.data.redis', 'spring.redis']},
    'Supabase': {'deps': ['pub:supabase_flutter', 'pub:supabase'], 'imports': ['pub:supabase_flutter', 'pub:supabase']},
    'Firebase': {'deps': ['pub:firebase_core', 'pub:cloud_firestore', 'pub:firebase_auth'],
                 'imports': ['pub:firebase_core', 'pub:cloud_firestore', 'pub:firebase_auth']},
    'Firebase Hosting': {'files': ['firebase.json', '**/firebase.json'], 'configs': ['firebase deploy']},
    'Flutter': {'deps': ['pub:flutter'], 'imports': ['pub:flutter'], 'files': ['pubspec.yaml', '**/pubspec.yaml']},
    'Chroma': {'deps': ['pypi:chromadb', 'npm:chromadb'], 'imports': ['py:chromadb', 'js:chromadb']},
    'Qdrant': {'deps': ['pypi:qdrant-client', 'npm:@qdrant/js-client-rest'],
               'imports': ['py:qdrant_client', 'js:@qdrant/js-client-rest']},
    'Milvus': {'deps': ['pypi:pymilvus', 'npm:@zilliz/milvus2-sdk-node'],
               'imports': ['py:pymilvus', 'js:@zilliz/milvus2-sdk-node']},
    'Pinecone': {'deps': ['pypi:pinecone', 'pypi:pinecone-client', 'npm:@pinecone-database/pinecone'],
                 'imports': ['py:pinecone', 'js:@pinecone-database/pinecone']},
    'Weaviate': {'deps': ['pypi:weaviate-client', 'npm:weaviate-client', 'npm:weaviate-ts-client'],
                 'imports': ['py:weaviate', 'js:weaviate-client', 'js:weaviate-ts-client']},
    'Docker': {'files': ['Dockerfile', '**/Dockerfile', '*.dockerfile', '**/*.dockerfile']},
    'Kubernetes': {'files': ['**/kustomization.yaml', '**/Chart.yaml'],
                   'configs': ['kubectl apply', 'helm upgrade', 'helm install']},
    'Helm': {'files': ['Chart.yaml', '**/Chart.yaml'], 'configs': ['helm upgrade', 'helm install']},
    'GitHub Actions': {'files': ['.github/workflows/*.yml', '.github/workflows/*.yaml']},
    'Terraform': {'files': ['*.tf', '**/*.tf'], 'configs': ['terraform apply']},
    'Ansible': {'files': ['ansible.cfg'], 'configs': ['ansible-playbook']},
    'ArgoCD': {'configs': ['argocd app sync']},
    'Serverless Framework': {'files': ['serverless.yml', 'serverless.yaml', 'serverless.ts']},
    'Vercel': {'files': ['vercel.json'], 'configs': ['vercel deploy']},
    'CloudFormation': {'configs': ['aws cloudformation deploy']},
    'Pulumi': {'files': ['Pulumi.yaml'], 'configs': ['pulumi up']},
    'AWS CDK': {'files': ['cdk.json'], 'configs': ['cdk deploy']},
    'AWS': {'configs': ['aws-actions/configure-aws-credentials', 'aws s3 sync', 'aws ecs update-service', 'aws deploy']},
    'GCP': {'configs': ['google-github-actions/', 'gcloud run deploy', 'gcloud app deploy']},
    'Azure': {'configs': ['azure/login', 'azure/webapps-deploy', 'az webapp']},
    'Cloudflare': {'files': ['wrangler.toml'], 'configs': ['wrangler deploy', 'cloudflare/wrangler-action']},
    'Lambda': {'files': ['template.yaml', 'samconfig.toml'], 'configs': ['aws lambda update-function-code', 'sam deploy']},
    'ECS': {'configs': ['aws-actions/amazon-ecs-deploy-task-definition', 'aws ecs update-service']},
    'Heroku': {'files': ['Procfile', '**/Procfile', 'heroku.yml', '**/heroku.yml'], 'configs': ['heroku']},
    'Netlify': {'files': ['netlify.toml', '**/netlify.toml'], 'configs': ['netlify']},
    'Render': {'files': ['render.yaml', 'render.yml', '**/render.yaml', '**/render.yml'],
               'configs': ['api.render.com', 'render-deploy']},
    'Railway': {'files': ['railway.json', 'railway.toml', '**/railway.json', '**/railway.toml'],
                'configs': ['railway up', 'railway deploy', 'railway-deploy']},
    'Fly.io': {'files': ['fly.toml', '**/fly.toml'], 'configs': ['superfly/', 'flyctl deploy', 'fly deploy']},
    'Koyeb': {'configs': ['koyeb']},
    'Dokku': {'configs': ['dokku']},
    'CapRover': {'files': ['captain-definition', '**/captain-definition'], 'configs': ['caprover']},
    'Elastic Beanstalk': {'files': ['Dockerrun.aws.json', '**/Dockerrun.aws.json', '.ebextensions/*.config',
                                    '**/.ebextensions/*.config'],
                          'configs': ['eb deploy', 'elasticbeanstalk', 'beanstalk-deploy']},
    'Amplify': {'files': ['amplify.yml', 'amplify.yaml', '**/amplify.yml', '**/amplify.yaml'], 'configs': ['aws amplify']},
    'App Runner': {'files': ['apprunner.yaml', 'apprunner.yml', '**/apprunner.yaml', '**/apprunner.yml'],
                   'configs': ['aws apprunner']},
    'DigitalOcean': {'files': ['.do/*.yaml', '.do/*.yml', '**/.do/*.yaml', '**/.do/*.yml'], 'configs': ['doctl apps']},
    # S3의 configs는 Python SDK(boto3)로 S3 클라이언트를 만드는 글이다(SDK 근거라 B 쪽. 최종 검토 고침: Django·FastAPI 업로드가
    # boto3.client('s3')만 써서 S3 줄이 거짓 0이었다). boto3 import는 AWS 서비스 전부의 SDK라 S3 근거로 쓰지 않는다.
    'S3': {'deps': ['npm:@aws-sdk/client-s3', 'maven:software.amazon.awssdk:s3'],
           'imports': ['java:software.amazon.awssdk.services.s3', 'java:com.amazonaws.services.s3', 'js:@aws-sdk/client-s3'],
           'configs': ["client('s3'", 'client("s3"', "resource('s3'", 'resource("s3"']},
    'Apache Airflow': {'imports': ['py:airflow']},
    'dbt': {'files': ['dbt_project.yml', '**/dbt_project.yml']},
    'Spark': {'imports': ['py:pyspark', 'java:org.apache.spark']},
    'Databricks': {'imports': ['py:databricks'], 'files': ['databricks.yml']},
    'Snowflake': {'deps': ['pypi:snowflake-connector-python'], 'imports': ['py:snowflake']},
    'BigQuery': {'deps': ['pypi:google-cloud-bigquery', 'npm:@google-cloud/bigquery'], 'imports': ['py:google.cloud.bigquery']},
    'Iceberg': {'deps': ['pypi:pyiceberg'], 'imports': ['py:pyiceberg']},
    'Hadoop': {'deps': ['maven:org.apache.hadoop:*'], 'imports': ['java:org.apache.hadoop']},
    'HTML': {'files': ['*.html', '**/*.html']},
    'CSS': {'files': ['*.css', '**/*.css', '**/*.scss']},
    'RAG': {'imports': ['py:langchain.retrievers', 'py:llama_index', 'py:chromadb', 'py:faiss']},
    # Task 8 수정 1회 판정
    # - F1 Gemini API: s2(cat_ai_rules)가 Gemini로 세는 JS·Android·Dart·Python SDK. lv_dict는 @google/…를 'Google API'(None)로,
    #   @langchain/google-genai를 LangChain으로만 세고 Android·Dart SDK 규칙이 없어, 그 앱에서 Gemini를 쓴 회원이 0이 됐다.
    'Gemini API': {'deps': ['npm:@google/genai', 'npm:@google/generative-ai', 'npm:@langchain/google-genai',
                            'pub:google_generative_ai', 'pypi:google-genai', 'pypi:google-generativeai'],
                   'imports': ['js:@google/genai', 'js:@google/generative-ai', 'js:@langchain/google-genai',
                               'java:com.google.ai.client.generativeai', 'pub:google_generative_ai']},
    # - F4: 부록 A가 잴 수 있다고 본 팀 기술 넷. 규칙이 없으면 이 이름이 적힌 줄은 늘 「모름」이었다.
    #   Hibernate는 Hibernate ORM만이다(org.hibernate.validator 아래는 Bean Validation이라 넣지 않는다).
    'Hibernate': {'deps': ['maven:org.hibernate.orm:hibernate-core', 'maven:org.hibernate:hibernate-core'],
                  'imports': ['java:org.hibernate.annotations', 'java:org.hibernate.query', 'java:org.hibernate.Session',
                              'java:org.hibernate.SessionFactory', 'java:org.hibernate.cfg', 'java:org.hibernate.criterion',
                              'java:org.hibernate.orm']},
    'Keras': {'deps': ['pypi:keras'], 'imports': ['py:keras', 'py:tensorflow.keras']},
    'Cassandra': {'deps': ['maven:com.datastax.oss:java-driver-core', 'npm:cassandra-driver', 'pypi:cassandra-driver',
                           'maven:org.springframework.data:spring-data-cassandra'],
                  'imports': ['java:com.datastax.oss.driver', 'java:com.datastax.driver', 'js:cassandra-driver', 'py:cassandra',
                              'java:org.springframework.data.cassandra']},
    'DynamoDB': {'deps': ['npm:@aws-sdk/client-dynamodb', 'npm:@aws-sdk/lib-dynamodb', 'maven:software.amazon.awssdk:dynamodb',
                          'maven:com.amazonaws:aws-java-sdk-dynamodb'],
                 'imports': ['js:@aws-sdk/client-dynamodb', 'js:@aws-sdk/lib-dynamodb',
                             'java:software.amazon.awssdk.services.dynamodb', 'java:com.amazonaws.services.dynamodbv2']},
}

# lv_dict에서 옮기지 않는 detect 줄: 기술 → 줄(Task 8 수정 1회 판정 F2). lv_dict lookup()은 가장 긴 접두어 하나만 고르지만
# (첫 맞춤) C1 detect는 맞는 줄을 모두 센다. 그래서 더 긴 키가 다른 도구(None 포함)로 가는 넓은 접두어를 그대로 옮기면, 그 긴
# 키의 import도 넓은 쪽 기술로 센다. 줄마다 lv_dict가 그 기술에 주는 줄이어야 하고, DETECT_EXTRA가 다시 더하면 안 된다.
# - JPA의 java:org.hibernate: org.hibernate.validator(lv_dict Bean Validation)까지 JPA로 셌다. JPA는 jakarta.persistence·
#   javax.persistence·Spring Data JPA로 잰다. Hibernate ORM은 Hibernate(DETECT_EXTRA)가 잰다.
# - JWT의 java:com.nimbusds: com.nimbusds.oauth2(lv_dict 도구 없음)까지 JWT로 셌다. JWT는 DETECT_EXTRA의 com.nimbusds.jose·
#   com.nimbusds.jwt로 잰다.
DETECT_DROP = {'JPA': ('java:org.hibernate',), 'JWT': ('java:com.nimbusds',)}

# 잴 수 없는 이름: 부록 A의 「모름」과, '썼다' 규칙을 주지 않은 「꼬리표」. 이 이름이 적힌 줄은 0이 아니라 '모름'이다
# (Review Focus 2: 거짓 0 금지). Tomcat·Tibero는 DETECT_EXTRA가 '썼다' 규칙을 주므로 잴 수 있다.
UNDETECTABLE = frozenset({
    'Flask', 'GraphQL', 'gRPC', 'FCM', 'DataStage', 'TeraStream', 'Athena', 'Deeplearning4j', 'vLLM', 'SGLang',
    'Quantization', 'Pruning', 'Distillation',
    'Jenkins', 'Tekton', 'GitLab CI',
    'WebLogic', 'JEUS', 'Lena', 'NATS', 'Colyseus', 'Webhook',
    'Koa', 'Fastify', 'Hono', 'Ktor', 'Flink',
    'RDS', 'Aurora', 'ElastiCache', 'EC2', 'EKS', 'NCP',
    'Unity Catalog', 'SQL Warehouse'})

_DETECT_FIELDS = ('deps', 'imports', 'files', 'configs')

# ---- 팀 사전 읽기 ----

_Q = r"'(?:[^']|'')*'"                              # SQL 글 하나('' 는 ')
_LIST = rf"(?:ARRAY\[(?P<items>(?:{_Q}(?:, {_Q})*)?)\]|'\{{\}}')::text\[\]"
_PAIR = re.compile(rf"\((?P<a>{_Q}), (?P<b>{_Q})\)[,;]?")
_ROWS = {   # 구역 → 행 정규식. is_active가 true가 아닌 줄은 뜻을 아직 정하지 않았으므로 읽지 못한 줄로 멈춘다.
    'capabilities': re.compile(rf"\((?P<a>{_Q}), (?P<b>NULL|{_Q}), {_LIST}, true\)[,;]?"),
    'techs': re.compile(rf"\((?P<a>{_Q}), {_LIST}, true\)[,;]?"),
    'capability_parent': _PAIR,
    'tech_parent': _PAIR,
    'links': re.compile(rf"\((?P<a>{_Q}), (?P<b>{_Q}), (?P<p>true|false)\)[,;]?"),
    'exclude_words': _PAIR,
}
_HEADS = (('INSERT INTO capability', 'capabilities'), ('INSERT INTO tech (', 'techs'),
          ('UPDATE capability', 'capability_parent'), ('UPDATE tech', 'tech_parent'),
          ('INSERT INTO tech_capability', 'links'), ('INSERT INTO exclude_word', 'exclude_words'))


def _text(quoted):
    return quoted[1:-1].replace("''", "'")


def parse_seed(sql: str) -> dict:
    """팀 사전 SQL을 줄 단위로 읽는다. 구역 머리(_HEADS)로 구역을 바꾸고 구역마다 행 정규식으로 읽는다.

    돌려주는 칸: capabilities [(이름, 묶음 | None, [별칭])](팀 차례), techs [(이름, [별칭])], tech_parent {자식: 부모},
    links [(기술, 능력, is_primary)], exclude_words [(종류, 낱말)]. 능력 상위(UPDATE capability) 줄은 읽고 버린다.
    구역 안에서 '('로 시작하는데 행 정규식에 맞지 않는 줄은 ValueError다(조용히 버리지 않는다).
    """
    out = {'capabilities': [], 'techs': [], 'tech_parent': {}, 'links': [], 'exclude_words': []}
    section = None
    for number, line in enumerate(sql.splitlines(), 1):
        s = line.strip()
        head = next((name for prefix, name in _HEADS if s.startswith(prefix)), None)
        if head:
            section = head
            continue
        if section is None or not s.startswith('('):
            continue
        m = _ROWS[section].fullmatch(s)
        if m is None:
            raise ValueError(f'팀 사전 {number}번 줄을 읽지 못했습니다({section} 구역)')
        a = _text(m['a'])
        if section in ('capabilities', 'techs'):
            items = [_text(q) for q in re.findall(_Q, m['items'] or '')]
            if section == 'capabilities':
                out['capabilities'].append((a, None if m['b'] == 'NULL' else _text(m['b']), items))
            else:
                out['techs'].append((a, items))
        elif section == 'tech_parent':
            out['tech_parent'][a] = _text(m['b'])
        elif section == 'links':
            out['links'].append((a, _text(m['b']), m['p'] == 'true'))
        elif section == 'exclude_words':
            out['exclude_words'].append((a, _text(m['b'])))
    return out


# ---- lv_dict 읽기 ----


def load_lv_dict(path=LV_DICT):
    """lv_dict.py를 파일 경로에서 불러온 모듈. sys.modules에는 넣지 않는다(같은 이름의 다른 모듈을 가리지 않게)."""
    spec = importlib.util.spec_from_file_location('lv_dict', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _lv_dict_rules(mod):
    """lv_dict 규칙 하나마다 (도구 이름 | None, deps 글, imports 글). 글의 꼴은 C1 'detect 꼴'이다."""
    for prefix, tool, _ in mod.JAVA:
        yield tool, (), (f'java:{prefix}',)
    for module, (tool, _) in mod.PY.items():
        yield tool, (), (f'py:{module}',)
    for table in (mod.NPM, mod.NPM_EXACT):
        for package, (tool, _) in table.items():
            yield tool, (f'npm:{package}',), (f'js:{package}',)
    for prefix, tool, _ in mod.NPM_SCOPE:
        yield tool, (f'npm:{prefix}',), (f'js:{prefix}',)


def lv_dict_names(mod) -> set[str]:
    """lv_dict의 다섯 표(JAVA·PY·NPM·NPM_EXACT·NPM_SCOPE)에 나온 도구 이름 중 None이 아닌 것."""
    return {tool for tool, _, _ in _lv_dict_rules(mod) if tool is not None}


def _lv_dict_detect(mod):
    """lv_dict 규칙을 정의 이름별 {'deps': [...], 'imports': [...]}로 옮긴다. 도구 이름은 LVDICT_NAME_MAP으로 바꾸고, 바꾼
    이름이 None이면 옮기지 않는다. lookup()의 react-native- 규칙은 React Native의 접두사 줄(끝의 '*')이 된다."""
    out = {}
    for tool, deps, imports in [*_lv_dict_rules(mod), ('React Native', ('npm:react-native-*',), ('js:react-native-*',))]:
        name = LVDICT_NAME_MAP.get(tool)
        if name is not None:
            row = out.setdefault(name, {'deps': [], 'imports': []})
            row['deps'] += deps
            row['imports'] += imports
    return out


# ---- 만들기 ----


def _key(word):
    """defs.py 검사 13의 키: norm에서 빈칸을 모두 지운 글."""
    return defs.norm(word).replace(' ', '')


class _Taken:
    """앞선 표의 말. 검사 13과 같은 말로 본다: 키가 같고, 둘 다 대소문자를 가리는 짧은 말이면 글도 같다."""

    def __init__(self, words=()):
        self._by_key = {}
        self.add(*words)

    def add(self, *words):
        for w in words:
            self._by_key.setdefault(_key(w), []).append(w)

    def __contains__(self, word):
        short = defs.is_case_sensitive(word)
        return any(not (short and defs.is_case_sensitive(v) and v != word) for v in self._by_key.get(_key(word), ()))


def _one_char(word):
    """한글 1음절 글이나 ASCII 1자 글."""
    s = unicodedata.normalize('NFC', word).strip()
    return len(s) == 1 and (s.isascii() or 0xAC00 <= ord(s) <= 0xD7A3)


def _check_tables(seed, lv):
    """표의 이름이 팀 사전·lv_dict·정의에 있는지 본다. 틀린 이름은 조용히 무시되므로 여기서 멈춘다."""
    caps = [c[0] for c in seed['capabilities']]
    techs = {t[0] for t in seed['techs']}
    aliases = {a for _, team in seed['techs'] for a in team}
    problems = []

    def unknown(what, names, known):
        bad = sorted(set(names) - set(known), key=_sort_key)
        if bad:
            problems.append(f'{what}: {bad}')

    unknown('CAPABILITIES에 없는 팀 능력', caps, CAPABILITIES)
    unknown('팀 사전에 없는 능력(CAPABILITIES)', CAPABILITIES, caps)
    unknown('팀 사전에 없는 능력(TECH_KIND_BY_CAP)', TECH_KIND_BY_CAP, caps)
    for what, names in (('MERGE', [*MERGE, *MERGE.values()]), ('CATEGORY_OVERRIDES', CATEGORY_OVERRIDES),
                        ('KIND_OVERRIDES', KIND_OVERRIDES), ('QSH_TECHS', QSH_TECHS)):
        unknown(f'팀 사전에 없는 기술({what})', names, techs)
    unknown('팀 별칭이 아닌 글(DROP_ALIASES)', DROP_ALIASES, aliases)
    # A4 표의 이름은 정의의 기술이다(팀 사전에서 MERGE한 이름을 뺀 것 + EXTRA_TECHS). 겹치는 이름은 defs.validate가 막는다.
    names = (techs - set(MERGE)) | {row['name'] for row in _extra_rows()}
    for what, table in (('EXTRA_ALIASES', EXTRA_ALIASES), ('NO_SCAN', NO_SCAN), ('CASE_SENSITIVE', CASE_SENSITIVE),
                        ('DETECT_EXTRA', DETECT_EXTRA), ('UNDETECTABLE', UNDETECTABLE)):
        unknown(f'정의에 없는 기술({what})', table, names)
    unknown('detect 칸이 아닌 글(DETECT_EXTRA)', [key for row in DETECT_EXTRA.values() for key in row], _DETECT_FIELDS)
    lv_names = lv_dict_names(lv)
    unknown('LVDICT_NAME_MAP에 없는 lv_dict 이름', lv_names, LVDICT_NAME_MAP)
    unknown('lv_dict에 없는 이름(LVDICT_NAME_MAP)', LVDICT_NAME_MAP, lv_names)
    unknown('정의에 없는 기술(LVDICT_NAME_MAP의 값)', [v for v in LVDICT_NAME_MAP.values() if v is not None], names)
    # DETECT_DROP의 줄은 lv_dict가 그 기술에 주는 줄이다(없는 기술·틀린 줄이면 아무것도 빼지 못한다). DETECT_EXTRA가 같은
    # 기술에 다시 더하면 뺀 것이 무른다.
    found = _lv_dict_detect(lv)
    drops = [(name, entry) for name, entries in DETECT_DROP.items() for entry in entries]
    unknown('lv_dict가 그 기술에 주지 않는 줄(DETECT_DROP)', [f'{n} {e}' for n, e in drops],
            [f'{n} {e}' for n, row in found.items() for e in (*row['deps'], *row['imports'])])
    readded = [f'{n} {e}' for n, e in drops if any(e in DETECT_EXTRA.get(n, {}).get(key, ()) for key in _DETECT_FIELDS)]
    if readded:
        problems.append(f'DETECT_EXTRA가 다시 더한 줄(DETECT_DROP): {sorted(readded, key=_sort_key)}')
    if problems:
        raise ValueError('표가 팀 사전·lv_dict와 맞지 않습니다: ' + '; '.join(problems))


def _extra_rows():
    """EXTRA_TECHS를 기술 줄(name·aliases·kind·categories·qsh)로 편다. 표 차례."""
    return [{'name': name, 'aliases': list(aliases), 'kind': kind, 'categories': list(categories), 'qsh': qsh}
            for kind, categories, qsh, entries in EXTRA_TECHS for name, *aliases in entries]


def _detectable(name, kind, categories, detect):
    """잴 수 있는지: categories가 있고, kind가 ai_tool이 아니고, (언어이거나 detect가 한 줄 이상 있고), UNDETECTABLE에 없다."""
    return (bool(categories) and kind != 'ai_tool' and (kind == 'language' or any(detect.values()))
            and name not in UNDETECTABLE)


def _techs(seed, lv):
    """기술 줄: 팀 사전(MERGE한 이름은 대상 기술의 별칭)과 EXTRA_TECHS. detect는 lv_dict에서 옮긴 줄 - DETECT_DROP + DETECT_EXTRA.
    이름 차례."""
    aliases = {name: list(team) for name, team in seed['techs'] if name not in MERGE}
    for name, team in seed['techs']:
        if name in MERGE:
            aliases[MERGE[name]] += [name, *team]
    primary = {}
    for tech, cap, is_primary in seed['links']:
        if is_primary:
            primary.setdefault(tech, cap)                # 주 능력: is_primary 연결 중 첫 줄
    rows = []
    for name in sorted(aliases, key=_sort_key):
        if name in CATEGORY_OVERRIDES:
            categories = _codes(CATEGORY_OVERRIDES[name])
        elif name in primary:
            categories = _codes(CAPABILITIES[primary[name]]['categories'])
        else:
            raise ValueError(f'주 능력(is_primary 연결)이 없는 기술입니다: {name}')
        kind = KIND_OVERRIDES.get(name) or TECH_KIND_BY_CAP.get(primary.get(name)) or 'other'
        rows.append({'name': name, 'aliases': aliases[name], 'kind': kind, 'categories': categories,
                     'qsh': name in QSH_TECHS})
    rows += [dict(row, categories=_codes(row['categories'])) for row in _extra_rows()]
    found = _lv_dict_detect(lv)
    out = []
    for row in sorted(rows, key=lambda r: _sort_key(r['name'])):
        name, categories = row['name'], row['categories']
        kind = row['kind'] if categories else 'other'             # categories가 비면 언제나 other
        detect = {key: _words([*(e for e in found.get(name, {}).get(key, ()) if e not in DETECT_DROP.get(name, ())),
                               *DETECT_EXTRA.get(name, {}).get(key, ())])
                  for key in _DETECT_FIELDS}
        out.append({'name': name,
                    'aliases': _words(a for a in (*row['aliases'], *EXTRA_ALIASES.get(name, ())) if a not in DROP_ALIASES),
                    'kind': kind, 'categories': categories, 'detect': detect,
                    'detectable': _detectable(name, kind, categories, detect), 'qsh': row['qsh'],
                    'noScan': _words(NO_SCAN.get(name, ())), 'caseSensitive': _words(CASE_SENSITIVE.get(name, ()))})
    return out


def _capabilities(seed, taken):
    """능력 62줄(팀 차례). 말 = [이름] + 팀 별칭 - 멈춤 말 - 1자 글 - 앞선 표의 말(taken). 앞 능력의 말도 뒤 능력에서 빠진다."""
    stop = _Taken(CAP_WORD_STOP)
    rows = []
    for name, _group, aliases in seed['capabilities']:
        row = CAPABILITIES[name]
        words = _words(w for w in (name, *aliases) if not (_one_char(w) or w in stop or w in taken))
        taken.add(*words)
        when = [{'words': _words(w['words']), 'apply': _codes(w['apply']), 'qsh': w['qsh'], 'ask': w['ask']}
                for w in row['when']]
        rows.append({'name': name, 'categories': _codes(row['categories']), 'apply': _codes(row['apply']),
                     'branch': row['branch'], 'kind': row['kind'], 'qsh': row['qsh'], 'aiTool': row['aiTool'],
                     'when': when, 'words': words})
    return rows


def build(seed_text=None) -> dict:
    """팀 사전(글. None이면 SEED 파일)과 lv_dict(LV_DICT 파일)로 정의를 만든다. 같은 입력이면 같은 결과다. 맞지 않으면
    ValueError."""
    if seed_text is None:
        with open(SEED, 'rb') as f:
            raw = f.read()
        seed_text = raw.decode('utf-8')
    else:
        raw = seed_text.encode('utf-8')
    with open(LV_DICT, 'rb') as f:
        lv_raw = f.read()
    seed = parse_seed(seed_text)
    lv = load_lv_dict(LV_DICT)
    _check_tables(seed, lv)
    techs = _techs(seed, lv)
    kinds = [{'name': name, 'words': _words(words), 'members': _words(t['name'] for t in techs if t['kind'] == name),
              'categories': _codes(categories)}
             for name, (categories, words) in sorted(KINDS.items(), key=lambda item: _sort_key(item[0]))]
    branches = [{'name': name, 'category': category, 'words': _words(words), 'evidence': evidence}
                for name, category, words, evidence in BRANCH_ROWS]
    exclusions = {'qsh_words': list(QSH_WORDS), 'none_words': list(NONE_WORDS), 'conflict_words': list(CONFLICT_WORDS)}
    taken = _Taken()                                     # 기술 > 종류 > 갈래 > 뺄 말 > 능력
    for t in techs:
        taken.add(t['name'], *t['aliases'])
    for k in kinds:
        taken.add(*k['words'])
    for b in branches:
        taken.add(*b['words'])
    for words in exclusions.values():
        taken.add(*words)
    source = {'seedSha256': hashlib.sha256(raw).hexdigest(), 'lvDictSha256': hashlib.sha256(lv_raw).hexdigest()}
    data = {'dictVersion': DICT_VERSION, 'source': source, 'techs': techs, 'kinds': kinds, 'branches': branches,
            'capabilities': _capabilities(seed, taken), 'exclusions': exclusions}
    problems = defs.validate(data)
    if problems:
        more = f' 외 {len(problems) - 1}개' if len(problems) > 1 else ''
        raise ValueError(f'만든 정의가 맞지 않습니다: {problems[0]}{more}')
    return data


def dump(data) -> str:
    """정의 파일 글."""
    return json.dumps(data, ensure_ascii=False, indent=1) + '\n'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='정의 파일(defs/techs.json)을 팀 사전과 이 파일의 표로 만든다.')
    parser.add_argument('--check', action='store_true', help='쓰지 않고, 정의 파일이 만든 결과와 같은지만 본다')
    parser.add_argument('--out', metavar='PATH', help='정의 파일 경로(기본: lv-stat/service/defs/techs.json)')
    args = parser.parse_args(argv)
    path = args.out or OUT
    text = dump(build())
    if args.check:
        try:
            with open(path, encoding='utf-8') as f:
                same = f.read() == text
        except (OSError, UnicodeDecodeError):            # 없거나 읽지 못하는 파일도 다른 파일이다
            same = False
        if same:
            print('OK')
            return 0
        print(f'정의 파일이 만든 결과와 다릅니다: {REBUILD}', file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())

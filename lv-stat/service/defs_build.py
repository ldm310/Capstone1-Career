"""lv-stat 2판: 정의 파일(defs/techs.json) 만들기. 개발 때 쓰는 생성기다(표준 라이브러리만). 2026-11-28.

- 이 파일이 정의의 원본이다. defs/techs.json은 이 생성기가 쓴다. 손으로 고치지 않는다.
- 이 파일의 표를 고치면 DICT_VERSION을 올리고 다시 만든다: python3 -I lv-stat/service/defs_build.py
  (--check는 정의 파일이 만든 결과와 같은지만 본다. --out PATH는 다른 경로에 쓰거나 그 경로를 본다.)
- 재료(읽기만): 팀 사전 job-skill/db/seed_dictionary.sql(능력·기술·상위 기술·기술-능력 연결·뺄 낱말). 팀이 사전을 DB에서
  다시 내려받으면 다시 만들고 DICT_VERSION을 올린다. source.seedSha256은 만든 때의 팀 사전 파일 해시다.
- 카테고리는 설계 부록 A(팀 능력 → 우리 카테고리, 좁게)와 3장의 엇갈리는 기술 표를 따른다.
- 표가 앞서는 차례: 기술 > 종류 > 갈래 > 뺄 말 > 능력. 능력 말은 앞선 표에 이미 있는 말을 뺀다. 같은 말인지는 defs.py
  검사 13과 같은 키로 본다(norm에서 빈칸을 모두 지운 글. 대소문자를 가리는 짧은 말끼리는 글 그대로 비교).
- 목록은 (casefold, 글) 차례로 쓰고 겹치는 글은 뺀다. 예외: 능력 줄은 팀 차례, 갈래 줄은 BRANCHES 차례, 카테고리는 CODES 차례.
- 표의 이름이 팀 사전과 맞지 않거나(틀린 이름은 조용히 무시되므로), 만든 정의가 defs.validate를 지나지 못하면 ValueError로
  멈추고 아무것도 쓰지 않는다.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata

DICT_VERSION = '2026-11-28.1'

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..'))
SEED = os.path.join(REPO, 'job-skill', 'db', 'seed_dictionary.sql')
LV_DICT = os.path.join(REPO, 'lv-stat', 'pipeline', 'lv_dict.py')       # A4가 읽는다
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
}

QSH_TECHS = frozenset({'Jest', 'Storybook'})        # Q·S·H 기술(줄에 이 이름만 있으면 뺀다)
DROP_ALIASES = frozenset({'노드'})                  # 팀 별칭이지만 '쿠버네티스 노드' 같은 줄의 오탐이라 뺀다(Node.js)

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


def _check_tables(seed):
    """표의 이름이 팀 사전에 있는지 본다. 틀린 이름은 조용히 무시되므로 여기서 멈춘다."""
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
    if problems:
        raise ValueError('표가 팀 사전과 맞지 않습니다: ' + '; '.join(problems))


def _techs(seed):
    """팀 사전의 기술 줄(MERGE한 이름은 대상 기술의 별칭). 이름 차례."""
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
        if not categories:
            kind = 'other'
        rows.append({'name': name, 'aliases': _words(a for a in aliases[name] if a not in DROP_ALIASES), 'kind': kind,
                     'categories': categories, 'detect': {'deps': [], 'imports': [], 'files': [], 'configs': []},
                     'detectable': kind == 'language', 'qsh': name in QSH_TECHS, 'noScan': [], 'caseSensitive': []})
    return rows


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
    """팀 사전(글. None이면 SEED 파일)으로 정의를 만든다. 같은 입력이면 같은 결과다. 맞지 않으면 ValueError."""
    if seed_text is None:
        with open(SEED, 'rb') as f:
            raw = f.read()
        seed_text = raw.decode('utf-8')
    else:
        raw = seed_text.encode('utf-8')
    seed = parse_seed(seed_text)
    _check_tables(seed)
    techs = _techs(seed)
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
    data = {'dictVersion': DICT_VERSION, 'source': {'seedSha256': hashlib.sha256(raw).hexdigest()}, 'techs': techs,
            'kinds': kinds, 'branches': branches, 'capabilities': _capabilities(seed, taken), 'exclusions': exclusions}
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

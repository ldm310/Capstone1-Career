"""defs_build.py(정의 파일 만들기)와 그것이 만든 defs/techs.json 시험(A3·A4).

- 만든 파일(defs/techs.json)을 보는 시험은 팀 사전 없이도 돈다.
- 팀 사전(job-skill/db/seed_dictionary.sql)이 있어야 하는 시험은 그 파일이 없는 사본에서 건너뛴다.
- 팀 사전 내용에 기대는 시험(팀 사전을 읽는 시험)과 build()를 부르는 시험은 정의 파일에 적힌 팀 사전 해시
  (source.seedSha256)가 지금 파일과 다르면 건너뛴다. 팀 사전은 lv-stat 밖에서 바뀌므로, 팀이 사전을 다시 내려받아도
  상관없는 lv-stat PR의 CI가 빨개지지 않게 하려는 것이다(정의 파일은 그때 다시 만든다).
- lv_dict(lv-stat/pipeline/lv_dict.py)는 lv-stat 파일이라 건너뛰지 않는다. 고치고 정의 파일을 다시 만들지 않으면
  test_committed_file_matches_lv_dict가 다시 만드는 명령을 알리며 실패하고, build()를 부르는 시험도 실패한다.
- 생성기를 돌리는 시험도 저장소의 정의 파일은 고치지 않는다(쓰는 시험은 임시 폴더에 쓴다). 네트워크는 쓰지 않는다.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
REPO = os.path.realpath(os.path.join(SERVICE, '..', '..'))
SEED = os.path.join(REPO, 'job-skill', 'db', 'seed_dictionary.sql')
LV_DICT = os.path.join(REPO, 'lv-stat', 'pipeline', 'lv_dict.py')
sys.path.insert(0, SERVICE)

import defs  # noqa: E402
import defs_build  # noqa: E402

NO_SEED = '팀 사전이 없는 사본'
REBUILD = 'python3 -I lv-stat/service/defs_build.py'
STALE = f'팀 사전이 바뀜: {REBUILD}로 다시 만들고 DICT_VERSION을 올린다'
LV_DICT_STALE = f'lv_dict.py가 바뀜: {REBUILD}로 다시 만들고 DICT_VERSION을 올린다'
needs_seed = unittest.skipUnless(os.path.isfile(SEED), NO_SEED)

# 부록 A '종류' 표의 이름 30개(C2의 kind 값)
KIND_NAMES = {'language', 'backend_framework', 'frontend_framework', 'mobile_framework', 'markup', 'orm', 'rdbms', 'nosql',
              'mq', 'data_tool', 'data_platform', 'cloud', 'container', 'serverless', 'baas', 'iac', 'ci', 'api', 'auth',
              'was', 'realtime_tech', 'external_api', 'ml_framework', 'llm_framework', 'llm_api', 'llm_serving',
              'vector_db', 'ml_technique', 'ai_tool', 'other'}
# 부록 A: 카테고리가 있는 능력 35줄(CODES 차례). 나머지 27줄은 카테고리 없음
APPENDIX_A = {
    '프로그래밍 언어': 'L', 'SQL': 'L D', '백엔드 프레임워크': 'B', 'ORM·데이터 접근': 'D', 'API 설계': 'B', '보안·인증': 'B',
    '프론트엔드 프레임워크': 'F', '모바일 앱': 'F', '데이터베이스': 'D', '관계형 DB': 'D', 'NoSQL DB': 'D', 'DB 설계·튜닝': 'D',
    '데이터 파이프라인': 'E', '데이터 플랫폼': 'E', '메시지 브로커': 'B E', '클라우드': 'O', '컨테이너': 'O',
    '컨테이너 오케스트레이션': 'O', '서버리스·호스팅': 'O D F', 'IaC': 'O', 'CI/CD': 'O', '웹·WAS 서버': 'B',
    '머신러닝·딥러닝': 'A', '딥러닝 프레임워크': 'A', 'LLM 응용': 'A', 'LLM 파인튜닝·서빙': 'A', '모델 경량화·최적화': 'A',
    'MLOps': 'A', 'AI 코딩 도구': 'A', '벡터 DB': 'A', '실시간 처리': 'B', '외부 플랫폼 연동': 'B F', '배치 처리': 'B',
    '백엔드 개발': 'B', '컴퓨터 비전': 'A'}
CAPABILITY_KINDS = {
    '백엔드 프레임워크': 'backend_framework', 'ORM·데이터 접근': 'orm', '프론트엔드 프레임워크': 'frontend_framework',
    '관계형 DB': 'rdbms', 'NoSQL DB': 'nosql', '메시지 브로커': 'mq', '클라우드': 'cloud', '컨테이너': 'container',
    '컨테이너 오케스트레이션': 'container', 'IaC': 'iac', 'CI/CD': 'ci', '웹·WAS 서버': 'was', '딥러닝 프레임워크': 'ml_framework',
    '벡터 DB': 'vector_db'}

# A4 이름 표: 이름 → (kind, categories, detectable). FCM(부록 A 12번)·Webhook(47번)은 사전 판정(Task 8)대로다.
MUST = {
 'Java': ('language', ['L'], True), 'SQL': ('language', ['L', 'D'], True), 'Dart': ('language', ['L'], True),
 'Shell': ('language', ['L'], True), 'Kafka': ('mq', ['E'], True), 'RabbitMQ': ('mq', ['B'], True),
 'NATS': ('mq', ['B'], False), 'SQS': ('mq', ['B'], True), 'Redis': ('nosql', ['B', 'D'], True),
 'ElastiCache': ('nosql', ['B', 'D'], False), 'MySQL': ('rdbms', ['D'], True), 'Tibero': ('rdbms', ['D'], True),
 'RDS': ('rdbms', ['D'], False), 'Supabase': ('baas', ['D', 'F'], True), 'Firebase': ('baas', ['D', 'F'], True),
 'Firebase Hosting': ('serverless', ['O'], True),
 'Git': ('other', [], False), 'GitHub Actions': ('ci', ['O'], True), 'Jenkins': ('ci', ['O'], False),
 'GitLab CI': ('ci', ['O'], False), 'AWS': ('cloud', ['O'], True), 'S3': ('cloud', ['O', 'B'], True),
 'EC2': ('cloud', ['O'], False), 'DigitalOcean': ('cloud', ['O'], True), 'Lambda': ('serverless', ['O'], True),
 'Heroku': ('serverless', ['O'], True), 'Render': ('serverless', ['O'], True), 'Elastic Beanstalk': ('serverless', ['O'], True),
 'Dokku': ('serverless', ['O'], True), 'Docker': ('container', ['O'], True), 'Kubernetes': ('container', ['O'], True),
 'Helm': ('container', ['O'], True), 'Terraform': ('iac', ['O'], True), 'AWS CDK': ('iac', ['O'], True),
 'Spring': ('backend_framework', ['B'], True), 'Spring Boot': ('backend_framework', ['B'], True),
 'Node.js': ('backend_framework', ['B'], True), 'Flask': ('backend_framework', ['B'], False),
 'Koa': ('backend_framework', ['B'], False), 'Spring Security': ('auth', ['B'], True), 'OAuth': ('auth', ['B'], True),
 'JWT': ('auth', ['B'], True), 'HashiCorp Vault': ('other', [], False), 'Tomcat': ('was', ['B'], True),
 'WebLogic': ('was', ['B'], False), 'WebSocket': ('realtime_tech', ['B'], True), 'Webhook': ('api', ['B'], False),
 'REST API': ('api', ['B'], True), 'GraphQL': ('api', ['B', 'F'], False), 'Swagger': ('api', ['B'], True),
 'React': ('frontend_framework', ['F'], True), 'Tanstack Query': ('frontend_framework', ['F'], True),
 'HTML': ('markup', ['F'], True), 'React Native': ('mobile_framework', ['F'], True), 'Flutter': ('mobile_framework', ['F'], True),
 'FCM': ('other', ['F'], False), 'YouTube API': ('external_api', ['B', 'F'], False),
 'Toss Payments': ('external_api', ['B'], True), 'Apache Airflow': ('data_tool', ['E'], True),
 'dbt': ('data_tool', ['E'], True), 'DataStage': ('data_tool', ['E'], False), 'Snowflake': ('data_platform', ['E'], True),
 'Hadoop': ('data_platform', ['E'], True), 'Athena': ('data_platform', ['E'], False), 'Pandas': ('other', [], False),
 'JPA': ('orm', ['D'], True), 'Prisma': ('orm', ['D'], True), 'PyTorch': ('ml_framework', ['A'], True),
 'Deeplearning4j': ('ml_framework', ['A'], False), 'LangChain': ('llm_framework', ['A'], True),
 'RAG': ('llm_framework', ['A'], True), 'OpenAI': ('llm_api', ['A'], True), 'Chroma': ('vector_db', ['A'], True),
 'Qdrant': ('vector_db', ['A'], True), 'Milvus': ('vector_db', ['A'], True), 'Pinecone': ('vector_db', ['A'], True),
 'Weaviate': ('vector_db', ['A'], True), 'pgvector': ('vector_db', ['A'], True), 'vLLM': ('llm_serving', ['A'], False),
 'Quantization': ('ml_technique', ['A'], False),
 'Cursor': ('ai_tool', ['A'], False), 'GitHub Copilot': ('ai_tool', ['A'], False), 'Claude Code': ('ai_tool', ['A'], False),
 'JUnit': ('other', [], False), 'Phaser': ('other', [], False), 'Nginx': ('other', [], False), 'OpenCV': ('other', [], False)}
# B5·B8이 배포 근거에서 내는 이름(R30 Firebase Hosting, R38 AWS CDK)
DEPLOY_NAMES = ['AWS', 'ECS', 'Lambda', 'S3', 'Elastic Beanstalk', 'CloudFormation', 'GCP', 'Azure', 'Vercel', 'Netlify',
                'Fly.io', 'Railway', 'Render', 'Heroku', 'Firebase Hosting', 'Cloudflare', 'Serverless Framework', 'Kubernetes',
                'Helm', 'ArgoCD', 'Terraform', 'Pulumi', 'AWS CDK', 'Ansible', 'Dokku', 'CapRover', 'Koyeb', 'DigitalOcean',
                'Amplify', 'App Runner', 'GitHub Actions', 'Docker']
# (글, 정규 이름): 계획 A4의 별칭 표
ALIASES = [
    ('스프링 부트', 'Spring Boot'), ('스프링', 'Spring'), ('자바', 'Java'), ('Java Script', 'JavaScript'),
    ('자바 스크립트', 'JavaScript'), ('코틀린', 'Kotlin'), ('파이썬', 'Python'), ('타입스크립트', 'TypeScript'),
    ('노드JS', 'Node.js'), ('장고', 'Django'), ('리액트', 'React'), ('React.js', 'React'), ('리액트 네이티브', 'React Native'),
    ('마이바티스', 'MyBatis'), ('스프링 시큐리티', 'Spring Security'), ('스프링 배치', 'Spring Batch'),
    ('포스트그레스', 'PostgreSQL'), ('오라클', 'Oracle'), ('몽고DB', 'MongoDB'), ('레디스', 'Redis'),
    ('엘라스틱서치', 'Elasticsearch'), ('OpenSearch', 'Elasticsearch'), ('카프카', 'Kafka'), ('도커', 'Docker'),
    ('k8s', 'Kubernetes'), ('쿠버네티스', 'Kubernetes'), ('젠킨스', 'Jenkins'), ('테라폼', 'Terraform'),
    ('아마존 웹 서비스', 'AWS'), ('Google Cloud', 'GCP'), ('애저', 'Azure'), ('리눅스', 'Linux'), ('깃허브', 'GitHub'),
    ('웹 소켓', 'WebSocket'), ('Socket.IO', 'WebSocket'), ('프로메테우스', 'Prometheus'), ('그라파나', 'Grafana'),
    ('서블릿', 'Servlet'), ('랭체인', 'LangChain'), ('파이토치', 'PyTorch'), ('텐서플로', 'TensorFlow'), ('닷넷', 'C#'),
    ('플러터', 'Flutter'), ('파이어베이스', 'Firebase'), ('Firebase 호스팅', 'Firebase Hosting'),
    ('파이어베이스 호스팅', 'Firebase Hosting'), ('CDK', 'AWS CDK'), ('지라', 'Jira'), ('토스페이먼츠', 'Toss Payments'),
    ('Airflow', 'Apache Airflow'), ('OpenAI API', 'OpenAI'), ('Claude API', 'Anthropic'), ('Copilot', 'GitHub Copilot'),
    ('AWS Lambda', 'Lambda'), ('Bash', 'Shell'), ('Render.com', 'Render'), ('헤로쿠', 'Heroku'),
    ('AWS Elastic Beanstalk', 'Elastic Beanstalk'), ('AWS Amplify', 'Amplify'), ('AppRunner', 'App Runner'),
    ('디지털오션', 'DigitalOcean'),
    ('Chroma DB', 'Chroma')]          # 판정(Task 10): 띄어 쓴 'Chroma DB'의 'DB'가 데이터베이스 능력이 아니게(부록 A 46번)
# 팀 사전의 'LLM 모델' 낱말 16개: 어느 기술의 이름·별칭도 아니다
MODEL_NAMES = ['chatgpt', 'claude', 'deepseek', 'exaone', 'gemini', 'gpt', 'grok', 'hyperclova', 'llama', 'mistral', 'qwen',
               '엑사원', '제미나이', '챗gpt', '클로드', '하이퍼클로바']
# score.ts의 24개 언어(팀 13개 + A4 11개)
LANGUAGES = {'Java', 'Kotlin', 'Python', 'JavaScript', 'TypeScript', 'Go', 'C', 'C++', 'C#', 'Swift', 'Dart', 'Ruby', 'PHP',
             'Rust', 'Scala', 'Objective-C', 'SQL', 'Shell', 'PowerShell', 'R', 'Lua', 'Groovy', 'Cuda', 'F#'}
# Q·S·H 기술: 팀 Jest·Storybook과 A4의 시험·품질 도구 13개
QSH_NAMES = {'Jest', 'Storybook', 'JUnit', 'pytest', 'Mockito', 'Cypress', 'Playwright', 'Selenium', 'Vitest', 'k6', 'nGrinder',
             'JMeter', 'Locust', 'Gatling', 'SonarQube'}
AI_TOOLS = ['Claude Code', 'CodeRabbit', 'Cursor', 'GitHub Copilot', 'Windsurf']
# 잴 수 없는 이름: 부록 A의 「모름」과 규칙을 주지 않은 「꼬리표」(계획 A4)
UNDETECTABLE_NAMES = {
    'Flask', 'GraphQL', 'gRPC', 'FCM', 'DataStage', 'TeraStream', 'Athena', 'Deeplearning4j', 'vLLM', 'SGLang',
    'Quantization', 'Pruning', 'Distillation', 'Jenkins', 'Tekton', 'GitLab CI', 'WebLogic', 'JEUS', 'Lena', 'NATS', 'Colyseus',
    'Webhook', 'Koa', 'Fastify', 'Hono', 'Ktor', 'Flink', 'RDS', 'Aurora', 'ElastiCache', 'EC2', 'EKS', 'NCP', 'Unity Catalog',
    'SQL Warehouse'}
# lv_dict 도구 이름 중 이름을 바꾸는 것(계획 A4 표 전부)
LVDICT_RENAMED = {
    'OpenAI API': 'OpenAI', 'Anthropic API': 'Anthropic', 'AWS SQS': 'SQS', 'SQL Server': 'MS-SQL',
    'TanStack Query': 'Tanstack Query', 'OpenSearch': 'Elasticsearch', 'Transformers': 'Hugging Face Transformers',
    'MCP SDK': 'MCP', 'Swagger/OpenAPI': 'Swagger', 'Django REST framework': 'Django', 'NestJS Microservices': 'NestJS',
    'React Router': 'React', 'Kotlin JDSL': 'JPA', 'Spring Data': 'Spring', 'Spring JDBC': 'Spring', 'Spring AOP': 'Spring',
    'Spring Mail': 'Spring', 'Spring Retry': 'Spring', 'Spring Cloud Gateway': 'Spring Cloud',
    'Spring Cloud Stream': 'Spring Cloud', 'Eureka': 'Spring Cloud', 'OpenFeign': 'Spring Cloud', '포트원': 'PortOne',
    '아임포트': 'PortOne', 'Iamport': 'PortOne'}
# lv_dict 키에 그 키의 도구(LVDICT_NAME_MAP[lookup(키)]) 말고도 맞아도 되는 (기술, detect 줄). lv_dict lookup()은 가장 긴 접두어
# 하나만 고르지만(첫 맞춤) C1 detect는 맞는 줄을 모두 센다. 여기 없는 기술이 lv_dict 키에 맞으면 넓은 줄이 lv_dict의 첫 맞춤을
# 잃은 것이다(Task 8 수정 1회 F2: java:org.hibernate가 org.hibernate.validator를 JPA로, java:com.nimbusds가 com.nimbusds.oauth2를
# JWT로 셌다).
LVDICT_OVERLAP_OK = {
    # 같은 생태계의 부모: 키의 도구를 쓴 코드는 부모도 쓴 것이다
    ('Spring', 'java:org.springframework'), ('Spring', 'java:org.springframework.data'),   # org.springframework.* 키(Kafka·JPA …)
    ('Spring Boot', 'java:org.springframework.boot'),                   # org.springframework.boot.test(lv_dict Spring)
    ('Spring Security', 'java:org.springframework.security'),           # org.springframework.security.oauth2.jwt(lv_dict JWT)
    ('OAuth', 'java:org.springframework.security.oauth2'),              # Spring Security OAuth2의 client·server·jwt 키
    ('NestJS', 'npm:@nestjs/'), ('NestJS', 'js:@nestjs/'),              # @nestjs/* 키(TypeORM·GraphQL·JWT·WebSocket …)
    ('Hono', 'npm:@hono/'), ('Hono', 'js:@hono/'),                      # @hono/node-ws(lv_dict WebSocket)
    ('Node.js', 'npm:express'), ('Node.js', 'js:express'), ('Node.js', 'npm:koa'), ('Node.js', 'npm:fastify'),
    ('Node.js', 'npm:hono'),                                            # Node.js에서 도는 서버 프레임워크(Task 8 사전 판정)
    ('REST API', 'js:express'), ('REST API', 'py:fastapi'), ('REST API', 'py:rest_framework'),   # REST API를 내는 웹 프레임워크
    ('RAG', 'py:llama_index'),                                          # 검색 증강 라이브러리(lv_dict LlamaIndex)
    # lv_dict 도구가 정의에 없는 키(None·Authlib·묶은 이름 '벡터 DB'): 계획 A4의 DETECT_EXTRA가 기술을 준다
    ('OAuth', 'js:@react-oauth/google'), ('OAuth', 'py:authlib'), ('RAG', 'py:chromadb'), ('RAG', 'py:faiss'),
    ('Chroma', 'py:chromadb'), ('Qdrant', 'py:qdrant_client'), ('Milvus', 'py:pymilvus'), ('Pinecone', 'py:pinecone'),
    # lv_dict는 keras를 TensorFlow로 센다. Keras 줄도 keras import로 잰다(Task 8 수정 1회 판정 F4)
    ('Keras', 'py:keras'),
}
# (생태계, import·의존성 이름, 정의의 detect가 맞추는 기술 전부). C1 맞춤이다. npm은 deps, 나머지는 imports 줄을 본다.
DETECT_EXAMPLES = [
    ('java', 'org.hibernate.validator.constraints.Length', set()),       # Hibernate Validator(lv_dict Bean Validation → None)
    ('java', 'org.hibernate.annotations.CreationTimestamp', {'Hibernate'}), ('java', 'org.hibernate.Session', {'Hibernate'}),
    ('java', 'jakarta.persistence.Entity', {'JPA'}), ('java', 'javax.persistence.Id', {'JPA'}),
    ('java', 'org.springframework.data.jpa.repository.JpaRepository', {'JPA', 'Spring'}),
    ('java', 'com.nimbusds.oauth2.sdk.TokenRequest', set()),             # lv_dict com.nimbusds.oauth2: 도구 없음
    ('java', 'com.nimbusds.jose.JWSAlgorithm', {'JWT'}), ('java', 'com.nimbusds.jwt.SignedJWT', {'JWT'}),
    ('java', 'com.google.ai.client.generativeai.GenerativeModel', {'Gemini API'}),
    ('js', '@google/genai', {'Gemini API'}), ('js', '@google/generative-ai', {'Gemini API'}),
    ('js', '@langchain/google-genai', {'Gemini API', 'LangChain'}), ('npm', '@google/generative-ai', {'Gemini API'}),
    ('py', 'keras.layers', {'Keras', 'TensorFlow'}), ('py', 'tensorflow.keras.layers', {'Keras', 'TensorFlow'}),
    ('java', 'com.datastax.oss.driver.api.core.CqlSession', {'Cassandra'}),
    ('java', 'org.springframework.data.cassandra.core.CassandraTemplate', {'Cassandra', 'Spring'}),
    ('py', 'cassandra.cluster', {'Cassandra'}), ('js', 'cassandra-driver', {'Cassandra'}),
    ('java', 'software.amazon.awssdk.services.dynamodb.DynamoDbClient', {'DynamoDB'}),
    ('java', 'com.amazonaws.services.dynamodbv2.AmazonDynamoDB', {'DynamoDB'}), ('js', '@aws-sdk/lib-dynamodb', {'DynamoDB'}),
]

# 여섯 구역이 다 있는 합성 사전. '' 는 ' 로 읽고, 능력 상위 줄(UPDATE capability)은 기술 상위로 읽지 않는다.
SYNTHETIC_SQL = """-- 합성 사전(시험용)
BEGIN;
DO $seed$
BEGIN
    INSERT INTO capability (name, group_name, aliases, is_active) VALUES
            ('가 능력', '묶음 가', ARRAY['가1', 'It''s']::text[], true),
            ('나 능력', NULL, '{}'::text[], true);
    INSERT INTO tech (name, aliases, is_active) VALUES
            ('Tom''s', ARRAY['T1']::text[], true),
            ('Bee', '{}'::text[], true);
    UPDATE capability x SET parent_id = p.id FROM (VALUES
            ('나 능력', '가 능력')
        ) AS v (name, parent), capability p
    WHERE x.name = v.name AND p.name = v.parent;
    UPDATE tech x SET parent_id = p.id FROM (VALUES
            ('Bee', 'Tom''s')
        ) AS v (name, parent), tech p
    WHERE x.name = v.name AND p.name = v.parent;
    INSERT INTO tech_capability (tech_id, capability_id, is_primary)
    SELECT t.id, c.id, v.is_primary FROM (VALUES
            ('Tom''s', '가 능력', true),
            ('Bee', '나 능력', false)
        ) AS v (tech, cap, is_primary)
    JOIN tech t ON t.name = v.tech JOIN capability c ON c.name = v.cap;
    INSERT INTO exclude_word (kind, word) VALUES
            ('일반 낱말', 'X''y'),
            ('기술 아님', 'Z');
END $seed$;
COMMIT;
"""
SYNTHETIC_PARSED = {
    'capabilities': [('가 능력', '묶음 가', ['가1', "It's"]), ('나 능력', None, [])],
    'techs': [("Tom's", ['T1']), ('Bee', [])],
    'tech_parent': {'Bee': "Tom's"},
    'links': [("Tom's", '가 능력', True), ('Bee', '나 능력', False)],
    'exclude_words': [('일반 낱말', "X'y"), ('기술 아님', 'Z')],
}


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def file_sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


# 정의 판 지킴이(최종 검토 고침 5): 판(dictVersion) → 그 판의 techs.json 내용 해시(tables_sha256: dictVersion 칸을 뺀 JSON).
# 표(defs_build.py)·팀 사전·lv_dict가 바뀌어 techs.json을 다시 만들면 내용 해시가 바뀐다. DICT_VERSION을 올리지 않았으면
# test_dict_version_moves_with_tables가 실패한다.
# 고치는 법: defs_build.DICT_VERSION을 올리고 다시 만든 뒤(python3 -I lv-stat/service/defs_build.py), 새 판과 시험이 실패하며
# 알린 해시를 아래에 한 줄로 더한다. 이미 적힌 줄은 고치지 않는다(판 하나에 내용 하나. 판을 올리지 않고 해시만 바꾸면 안 된다).
DICT_PINS = {
    '2026-11-28.1': '8099f71969ac34edec1184b95928176feeb4146c950b0dd3ba5f53096cce2bea',
    '2026-11-29.1': 'a4cdf2a7211c440bad47f888afa1b95bf1ba198f762bc3b9943c1ed26322225a',   # S3 boto3 configs
}


# S3를 Python SDK(boto3.client('s3')·boto3.resource('s3'))로 쓴 줄(최종 검토 고침: Django·FastAPI 업로드의 거짓 0). (casefold, 글) 차례
S3_SDK_CONFIGS = ['client("s3"', "client('s3'", 'resource("s3"', "resource('s3'"]


def tables_sha256(data):
    """정의(JSON 값)에서 dictVersion 칸을 뺀 내용의 sha256. 글 꼴(들여쓰기·칸 차례)과 관계없게 sort_keys·빈칸 없는 꼴로 센다."""
    body = {k: v for k, v in data.items() if k != 'dictVersion'}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def c1_match(entry, eco, name):
    """C1 'detect 꼴'의 맞춤(B7 depnames.match와 같은 뜻. 이 시험이 쓰는 java·py·js·npm만): 생태계가 같고, 소문자로 같거나,
    import의 하위 모듈(java·py는 '.', js는 '/')이거나, 끝이 '/'·'*'인 접두사 줄이면 그 앞으로 시작한다."""
    prefix, _, body = entry.partition(':')
    if prefix != eco:
        return False
    is_prefix = body.endswith(('/', '*'))
    body, name = body.removesuffix('*').lower(), name.lower()
    sep = {'java': '.', 'py': '.', 'js': '/'}.get(eco)
    return name == body or (is_prefix and name.startswith(body)) or (sep is not None and name.startswith(body + sep))


class DefsBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()
        cls.fresh = os.path.isfile(SEED) and file_sha256(SEED) == cls.d.source.get('seedSha256')
        cls.seed = defs_build.parse_seed(read(SEED)) if cls.fresh else None

    def skip_if_seed_changed(self):
        """팀 사전 내용에 기대는 시험과 build()를 부르는 시험: 정의 파일을 만든 뒤 팀 사전이 바뀌었으면 건너뛴다.
        lv_dict가 바뀐 것으로는 건너뛰지 않는다(test_committed_file_matches_lv_dict)."""
        if not self.fresh:
            self.skipTest(STALE)

    def techs_matching(self, eco, name):
        """정의의 detect 줄(npm은 deps, 나머지는 imports) 중 (eco, name)에 C1로 맞는 기술 이름."""
        field = 'deps' if eco == 'npm' else 'imports'
        return {n for n, t in self.d.techs.items() if any(c1_match(e, eco, name) for e in t['detect'][field])}

    def tmpdir(self):
        path = tempfile.mkdtemp(prefix='lv-defs-build-')
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = defs_build.main(argv)
        return code, out.getvalue(), err.getvalue()

    # 팀 사전 읽기

    @needs_seed
    def test_parse_seed_counts(self):
        self.skip_if_seed_changed()
        s = defs_build.parse_seed(read(SEED))
        self.assertEqual([len(s[k]) for k in ('capabilities', 'techs', 'tech_parent', 'links', 'exclude_words')],
                         [62, 184, 17, 212, 61])
        self.assertEqual(s['capabilities'][0], ('프로그래밍 언어', '언어', ['개발언어', '개발 언어', '백엔드 언어']))
        self.assertEqual(s['capabilities'][-1], ('기타', None, []))
        self.assertIn(('Spring Boot', ['SpringBoot', '스프링 부트']), s['techs'])
        self.assertEqual(s['tech_parent']['S3'], 'AWS')
        self.assertIn(('Kafka', '메시지 브로커', True), s['links'])
        self.assertIn(('LLM 모델', 'gpt'), s['exclude_words'])

    def test_parse_seed_synthetic(self):   # 팀 사전 없이: 여섯 구역, '' → ', NULL → None, '{}' → [], 끝줄의 ;·쉼표 없음
        self.assertEqual(defs_build.parse_seed(SYNTHETIC_SQL), SYNTHETIC_PARSED)
        self.assertEqual(defs_build.parse_seed(SYNTHETIC_SQL.replace('\n', '\r\n')), SYNTHETIC_PARSED)   # CRLF로 내려받은 파일
        broken = [("            ('Bee', '{}'::text[], true);", "            ('Bee', '{}'::text[], yes);"),      # 기술 줄
                  ("            ('Bee', '{}'::text[], true);", "            ('Bee', '{}'::text[], false);"),    # 쉬는 줄: 뜻을 정하지 않음
                  ("            ('Bee', '나 능력', false)", "            ('Bee', '나 능력')"),                     # 연결 줄
                  ("            ('기술 아님', 'Z');", "            ('기술 아님', Z);")]                              # 뺄 낱말 줄
        for good, bad in broken:
            with self.subTest(bad=bad):
                self.assertIn(good, SYNTHETIC_SQL)
                with self.assertRaisesRegex(ValueError, '팀 사전'):     # 행처럼 보이는데 읽지 못한 줄은 조용히 버리지 않는다
                    defs_build.parse_seed(SYNTHETIC_SQL.replace(good, bad))

    # 만든 정의 파일

    def test_committed_file_is_valid(self):        # 사전 파일 없이도 돎
        d = defs.load()
        self.assertEqual(d.dict_version, defs_build.DICT_VERSION)
        self.assertEqual(sorted(d.source), ['lvDictSha256', 'seedSha256'])
        self.assertRegex(d.source.get('seedSha256', ''), r'\A[0-9a-f]{64}\Z')    # 없으면 사전 시험이 늘 건너뛴다
        self.assertRegex(d.source.get('lvDictSha256', ''), r'\A[0-9a-f]{64}\Z')  # 없으면 build() 시험이 늘 건너뛴다
        self.assertEqual(os.path.realpath(defs_build.OUT), os.path.realpath(defs.DEFAULT_PATH))   # 만드는 파일 = 읽는 파일
        self.assertEqual(os.path.realpath(defs_build.SEED), SEED)
        self.assertEqual(os.path.realpath(defs_build.LV_DICT), LV_DICT)

    def test_dict_version_moves_with_tables(self):   # 표를 고쳐 다시 만들고 DICT_VERSION을 올리지 않으면 실패(팀 사전 없이도 돎, 건너뛰지 않음)
        with open(defs.DEFAULT_PATH, encoding='utf-8') as f:
            data = json.load(f)
        version, sha = data['dictVersion'], tables_sha256(data)
        self.assertEqual(version, defs_build.DICT_VERSION)
        self.assertIn(version, DICT_PINS, f'새 판 {version}: DICT_PINS에 {version!r}: {sha!r} 줄을 더한다')
        self.assertEqual(DICT_PINS[version], sha, f'판 {version}의 내용이 바뀜: DICT_VERSION을 올리고 {REBUILD}로 다시 만든다')
        self.assertEqual(len(set(DICT_PINS.values())), len(DICT_PINS))           # 내용 하나에 판 하나

    def test_dict_version_guard_sees_any_table_change(self):   # 지킴이는 칸 하나만 바뀌어도 알아채고, 판 칸과 글 꼴은 보지 않는다
        with open(defs.DEFAULT_PATH, encoding='utf-8') as f:
            text = f.read()
        data = json.loads(text)
        base = tables_sha256(data)
        changed = json.loads(text)
        changed['techs'][0]['aliases'].append('합성 별칭')
        self.assertNotEqual(tables_sha256(changed), base)
        self.assertEqual(tables_sha256({**data, 'dictVersion': '9999-12-31.1'}), base)
        self.assertEqual(tables_sha256(json.loads(json.dumps(data, indent=4))), base)

    def test_committed_file_matches_lv_dict(self):   # lv_dict는 lv-stat 파일이다: 고치고 정의 파일을 다시 만들지 않으면 실패(건너뛰지 않음)
        self.assertEqual(self.d.source.get('lvDictSha256'), file_sha256(LV_DICT), LV_DICT_STALE)

    @needs_seed
    def test_capabilities_follow_appendix_a(self):
        self.skip_if_seed_changed()
        caps = list(self.d.capabilities.values())
        self.assertEqual([c['name'] for c in caps], [c[0] for c in self.seed['capabilities']])
        self.assertEqual(sum(1 for c in caps if c['categories']), 35)
        self.assertEqual({k: sum(k in c['categories'] for c in caps) for k in defs.CODES},
                         {'L': 2, 'O': 6, 'B': 9, 'E': 3, 'D': 7, 'F': 4, 'A': 9})
        self.assertEqual({(c['name'], c['branch']) for c in caps if c['branch']}, {
            ('이벤트 기반 아키텍처', 'async'), ('모바일 앱', 'mobile'), ('데이터 플랫폼', 'dataplatform'),
            ('머신러닝·딥러닝', 'ml'), ('LLM 응용', 'llm'), ('LLM 파인튜닝·서빙', 'finetune_serving'), ('MLOps', 'mlops'),
            ('실시간 처리', 'realtime'), ('외부 플랫폼 연동', 'external'), ('배치 처리', 'batch'), ('컴퓨터 비전', 'vision')})

    def test_decided_capability_rows(self):
        c = self.d.capabilities
        self.assertEqual((c['이벤트 기반 아키텍처']['categories'], c['이벤트 기반 아키텍처']['apply']), ([], []))
        self.assertEqual(c['보안·인증']['when'], [{'words': defs_build.SEC_WORDS, 'apply': [], 'qsh': True, 'ask': False}])
        self.assertTrue(c['테스트 자동화']['qsh'])
        self.assertEqual(c['버전 관리']['categories'], [])
        self.assertEqual((c['메시지 브로커']['apply'], c['메시지 브로커']['kind']), (['B', 'E'], 'mq'))
        self.assertEqual(c['SQL']['categories'], ['L', 'D'])
        self.assertTrue(c['AI 코딩 도구']['aiTool'])
        self.assertEqual((c['외부 플랫폼 연동']['categories'], c['외부 플랫폼 연동']['apply']), (['B', 'F'], ['B']))
        screen = [{'words': defs_build.SCREEN_WORDS, 'apply': ['F'], 'qsh': False, 'ask': True}]   # 부록 A 5·20·48번: 화면 뜻이면 F
        for name in ('API 설계', 'BI·시각화', '외부 플랫폼 연동'):
            self.assertEqual(c[name]['when'], screen, name)
        self.assertEqual(c['서버리스·호스팅']['apply'], [])
        # 능력 표 전체(팀 사전 없이): 카테고리·종류·apply·when·qsh·aiTool
        caps = list(c.values())
        self.assertEqual((len(caps), {x['name']: ' '.join(x['categories']) for x in caps if x['categories']}), (62, APPENDIX_A))
        self.assertEqual({x['name']: x['kind'] for x in caps if x['kind']}, CAPABILITY_KINDS)
        self.assertEqual({x['name']: x['apply'] for x in caps if x['apply'] != x['categories']},
                         {'서버리스·호스팅': [], '외부 플랫폼 연동': ['B']})
        self.assertEqual({x['name'] for x in caps if x['when']}, {'API 설계', '보안·인증', 'BI·시각화', '외부 플랫폼 연동'})
        self.assertEqual(({x['name'] for x in caps if x['qsh']}, {x['name'] for x in caps if x['aiTool']}),
                         ({'테스트 자동화'}, {'AI 코딩 도구'}))
        self.assertIn('시큐어 코딩', defs_build.SEC_WORDS)
        self.assertEqual(set(defs_build.SCREEN_WORDS), {'화면', '프론트엔드', '프론트', '클라이언트', 'UI', '웹 페이지', '앱 화면'})

    def test_exclusion_words(self):   # QSH = Q + 보안 일반 + H, 경력 등은 none, 자격증 말은 conflict
        ex = self.d.exclusions
        self.assertTrue(set(defs_build.SEC_WORDS) <= set(ex['qsh_words']))
        self.assertTrue({'TDD', '코드 리뷰', 'QA', '임베디드', 'Arduino', '회로 설계'} <= set(ex['qsh_words']))
        self.assertTrue({'경력', '년 이상', '협업', 'TOEIC'} <= set(ex['none_words']))
        self.assertTrue({'자격증', 'SQLD', 'CKAD'} <= set(ex['conflict_words']))

    def test_branch_rows(self):   # 12줄, 이름 모음 == BRANCHES, external 줄의 카테고리 ['B', 'F'] 차례, 줄마다 words·evidence 있음
        rows = self.d.branch_rows
        self.assertEqual([(r['name'], r['category']) for r in rows], [
            ('async', 'B'), ('realtime', 'B'), ('batch', 'B'), ('external', 'B'), ('external', 'F'), ('dataplatform', 'E'),
            ('mobile', 'F'), ('ml', 'A'), ('llm', 'A'), ('finetune_serving', 'A'), ('mlops', 'A'), ('vision', 'A')])
        self.assertEqual(list(dict.fromkeys(r['name'] for r in rows)), list(defs.BRANCHES))
        for r in rows:
            self.assertTrue(r['words'] and r['evidence'].strip(), r)
        w = {(r['name'], r['category']): r['words'] for r in rows}
        self.assertEqual(w['async', 'B'], ['Async', 'asynchronous', '메시지 기반 처리', '비동기', '이벤트 기반 처리'])
        self.assertEqual(w['external', 'F'], ['결제 SDK', '지도 API', '지도 SDK', '클라이언트 SDK'])
        self.assertIn('오픈 API', w['external', 'B'])
        self.assertNotIn('Open API', w['external', 'B'])     # Swagger 별칭 OpenAPI(A4)와 빈칸만 다른 말
        self.assertEqual([x for x in w['finetune_serving', 'A'] if x.casefold() == 'sllm'], ['sLLM'])

    def test_kinds(self):          # 이름 30개가 위 표와 같음, mq ['B','E'], baas ['D','F'], external_api ['B','F'], other []
        k = self.d.kinds
        self.assertEqual((len(k), set(k)), (30, KIND_NAMES))
        self.assertEqual({n: k[n]['categories'] for n in ('mq', 'baas', 'external_api', 'other', 'language', 'cloud')},
                         {'mq': ['B', 'E'], 'baas': ['D', 'F'], 'external_api': ['B', 'F'], 'other': [],
                          'language': ['L'], 'cloud': ['O']})
        self.assertEqual(k['rdbms']['words'], ['RDB', 'RDBMS', '관계형', '관계형 DB', '관계형 데이터베이스'])
        self.assertEqual((k['other']['words'], k['language']['words']), ([], []))
        self.assertTrue({'MySQL', 'RDS', 'Aurora', 'Tibero'} <= set(k['rdbms']['members']))
        self.assertTrue({'GraphQL', 'gRPC', 'REST API'} <= set(k['api']['members']))
        self.assertTrue({'Supabase', 'Firebase'} <= set(k['baas']['members']))
        self.assertTrue({'Git', 'Nginx', 'Jest', 'Pandas'} <= set(k['other']['members']))

    # 기술

    @needs_seed
    def test_seed_techs_resolve_and_merge(self):
        self.skip_if_seed_changed()
        merged = {'PL/SQL': 'SQL', 'Torch': 'PyTorch', 'Spring Framework': 'Spring'}
        for name, aliases in self.seed['techs']:
            self.assertEqual(self.d.canonical(name), merged.get(name, name), name)
            for a in aliases:       # 팀 별칭도 그 기술로 찾는다(합친 기술의 별칭은 대상 기술로). '노드'만 뺀다
                if a != '노드':
                    self.assertEqual(self.d.canonical(a), merged.get(name, name), a)
        self.assertEqual([self.d.canonical(x) for x in ('PL/SQL', 'Torch', 'Spring Framework')], ['SQL', 'PyTorch', 'Spring'])
        self.assertEqual(set(merged) & set(self.d.techs), set())    # 합친 이름은 따로 된 기술이 아니다
        self.assertIsNone(self.d.canonical('노드'))                 # 팀 별칭이지만 오탐이라 뺌

    def test_decided_tech_categories(self):
        want = {'Kafka': ['E'], 'Redis': ['B', 'D'], 'SQL': ['L', 'D'], 'Git': [], 'GitHub': [], 'GitHub Actions': ['O'],
                'Spring Security': ['B'], 'OAuth': ['B'], 'HashiCorp Vault': [], 'Node.js': ['B'], 'S3': ['O', 'B'],
                'ElastiCache': ['B', 'D'], 'SQS': ['B'], 'RDS': ['D'], 'Supabase': ['D', 'F'], 'Firebase': ['D', 'F'],
                'Pandas': [], 'Phaser': [], 'Jest': [], 'Nginx': [], 'YouTube API': ['B', 'F'], 'GraphQL': ['B', 'F'],
                'Tanstack Query': ['F'], 'HTML': ['F']}
        self.assertEqual({n: self.d.techs[n]['categories'] for n in want}, want)
        self.assertTrue(self.d.techs['Jest']['qsh'])
        self.assertEqual(self.d.techs['Git']['kind'], 'other')
        self.assertTrue(self.d.techs['Storybook']['qsh'])
        self.assertFalse(self.d.techs['React']['qsh'])
        kinds = {'Kafka': 'mq', 'Redis': 'nosql', 'S3': 'cloud', 'EC2': 'cloud', 'RDS': 'rdbms', 'SQS': 'mq',
                 'Lambda': 'serverless', 'ECS': 'container', 'CloudFormation': 'iac', 'Athena': 'data_platform',
                 'Supabase': 'baas', 'Firebase': 'baas', 'HTML': 'markup', 'SQL': 'language', 'Tomcat': 'was',
                 'YouTube API': 'external_api', 'Spring Security': 'auth', 'Hadoop': 'data_platform',
                 'Nginx': 'other', 'Phaser': 'other', 'HashiCorp Vault': 'other'}   # 마지막 셋: categories가 비면 언제나 other
        self.assertEqual({n: self.d.techs[n]['kind'] for n in kinds}, kinds)

    def test_detectable_only_when_measurable(self):   # 잴 수 있다고 하려면 언어이거나 코드 탐지 줄이 있어야 한다(거짓 0 금지)
        langs = [t for t in self.d.techs.values() if t['kind'] == 'language']
        self.assertTrue({'Java', 'SQL', 'TypeScript'} <= {t['name'] for t in langs})
        self.assertTrue(all(t['detectable'] for t in langs))
        for t in self.d.techs.values():
            if t['detectable']:
                self.assertTrue(t['kind'] == 'language' or any(t['detect'].values()), t['name'])

    def test_fcm_kind_is_other(self):   # 부록 A 12번: FCM(푸시 SDK) 줄은 F 「모름」(s2에 푸시 SDK 규칙이 없음)
        # mobile_framework면 '예시' 줄이 회원의 그 종류 값(Flutter·React Native)을 빌린다(C4 규칙 2)
        t = self.d.techs['FCM']
        self.assertEqual((t['kind'], t['categories'], t['detectable']), ('other', ['F'], False))
        # 잴 수 있는 기술에는 kind other가 없다: 회원의 byKind에 other 칸이 생기지 않는다
        self.assertEqual([n for n, x in self.d.techs.items() if x['detectable'] and x['kind'] == 'other'], [])

    @needs_seed
    def test_fcm_kind_is_other_when_built(self):   # 생성기가 만든 FCM 줄도 같다(손으로 고친 정의 파일이 아님)
        self.skip_if_seed_changed()
        t = next(x for x in defs_build.build()['techs'] if x['name'] == 'FCM')
        self.assertEqual((t['kind'], t['categories'], t['detectable']), ('other', ['F'], False))

    # A4: 이름 표·별칭·코드 탐지·잴 수 있는지

    def test_must_table(self):
        self.assertEqual({n: (t['kind'], t['categories'], t['detectable']) for n, t in self.d.techs.items() if n in MUST},
                         MUST)
        self.assertTrue(self.d.techs['JUnit']['qsh'])

    def test_qsh_techs(self):   # Q·S·H 기술은 팀의 Jest·Storybook과 A4의 시험·품질 도구 13개뿐이고, 모두 categories가 없다
        qsh = {n for n, t in self.d.techs.items() if t['qsh']}
        self.assertEqual(qsh, QSH_NAMES)
        self.assertEqual(sorted(n for n in qsh if self.d.techs[n]['categories']), [])

    def test_deploy_target_names(self):   # 배포 대상 이름은 모두 O 기술이고 잴 수 있다(줄이 그 이름의 O 근거만 씀)
        for n in DEPLOY_NAMES:
            self.assertEqual(self.d.canonical(n), n, n)
            self.assertIn('O', self.d.techs[n]['categories'], n)
            self.assertTrue(self.d.techs[n]['detectable'], n)

    def test_o_detect_does_not_leak_into_other_categories(self):   # S3·Firebase의 detect에는 배포 파일·명령이 없다(S3의 configs는 SDK 부르는 글뿐)
        for n in ('S3', 'Firebase'):
            self.assertEqual(self.d.techs[n]['detect']['files'], [], n)
        self.assertEqual(self.d.techs['Firebase']['detect']['configs'], [])
        self.assertEqual(self.d.techs['S3']['detect']['configs'], S3_SDK_CONFIGS)
        for sub in self.d.techs['S3']['detect']['configs']:
            self.assertNotIn('aws s3', sub)                                                 # 배포 명령(aws s3 sync|cp)은 B5가 O로 낸다
        self.assertTrue({'npm:firebase', 'pub:firebase_core'} <= set(self.d.techs['Firebase']['detect']['deps']))
        self.assertIn('java:com.google.firebase', self.d.techs['Firebase']['detect']['imports'])
        self.assertNotIn('O', self.d.techs['Firebase']['categories'])                     # R30: 'Firebase' 줄에는 O 축이 없다
        h = self.d.techs['Firebase Hosting']['detect']                                      # 배포 글은 O만 가진 이름에
        self.assertEqual((h['deps'], h['imports'], h['files'], h['configs']),
                         ([], [], ['**/firebase.json', 'firebase.json'], ['firebase deploy']))

    def test_vector_db_detect(self):
        want = {'Chroma': 'py:chromadb', 'Qdrant': 'py:qdrant_client', 'Milvus': 'py:pymilvus', 'Pinecone': 'py:pinecone',
                'Weaviate': 'py:weaviate', 'pgvector': 'py:pgvector'}
        for n, imp in want.items():
            self.assertIn(imp, self.d.techs[n]['detect']['imports'], n)

    def test_lvdict_names_all_mapped(self):
        mod = defs_build.load_lv_dict()
        names = defs_build.lv_dict_names(mod)
        self.assertEqual(len(names), 241)
        self.assertEqual(set(defs_build.LVDICT_NAME_MAP), names)
        for v in defs_build.LVDICT_NAME_MAP.values():
            self.assertTrue(v is None or v in self.d.techs, v)

    def test_lvdict_spec_names(self):
        m = defs_build.LVDICT_NAME_MAP
        self.assertEqual([m['OpenAI API'], m['Anthropic API'], m['AWS SQS'], m['SQL Server'], m['TanStack Query']],
                         ['OpenAI', 'Anthropic', 'SQS', 'MS-SQL', 'Tanstack Query'])
        for k in ('AWS SDK', 'Azure', 'Google Cloud', '벡터 DB', '상태 관리', 'Lombok'):
            self.assertIsNone(m[k], k)

    def test_lvdict_name_rules(self):   # 241개 전부: 바꾸는 이름은 계획 표대로, 나머지는 같은 이름의 기술이 있으면 그 기술, 없으면 None
        # Azure는 같은 이름의 기술이 있어도 None이다(부록 A 23번: 클라우드 이름은 배포 근거로만 붙이고 SDK로는 세지 않는다)
        self.assertTrue(set(LVDICT_RENAMED) <= set(defs_build.LVDICT_NAME_MAP))
        for k, v in defs_build.LVDICT_NAME_MAP.items():
            same = k if k in self.d.techs and k != 'Azure' else None
            self.assertEqual(v, LVDICT_RENAMED.get(k, same), k)

    def test_lv_dict_loads_from_path(self):   # 파일 경로에서 불러오고(sys.modules에 넣지 않음), 다섯 표의 None이 아닌 이름만 모은다
        path = os.path.join(self.tmpdir(), 'lv_dict.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write("JAVA = [('a.b', 'Ja', None), ('a.c', None, None)]\n"
                    "PY = {'p': ('Py', 'ai'), 'q': (None, 'http')}\n"
                    "NPM = {'n': ('Np', None), 'm': ('Ja', None)}\n"
                    "NPM_EXACT = {'@x/y': ('Ex', 'queue')}\n"
                    "NPM_SCOPE = [('@s/', 'Sc', None), ('@t/', None, None)]\n")
        mod = defs_build.load_lv_dict(path)
        self.assertEqual(defs_build.lv_dict_names(mod), {'Ja', 'Py', 'Np', 'Ex', 'Sc'})
        self.assertFalse(any(m is mod for m in sys.modules.values()))   # 앞 시험이 넣은 이름이 있어도 이 모듈은 없어야 한다

    def test_detect_from_lv_dict_and_extra(self):
        t = self.d.techs
        self.assertTrue({'java:org.springframework.kafka', 'java:org.apache.kafka'} <= set(t['Kafka']['detect']['imports']))
        self.assertTrue({'npm:react', 'npm:react-dom'} <= set(t['React']['detect']['deps']))
        self.assertIn('py:langchain', t['LangChain']['detect']['imports'])
        self.assertIn('npm:@supabase/', t['Supabase']['detect']['deps'])
        self.assertTrue({'js:react-native', 'js:react-native-*'} <= set(t['React Native']['detect']['imports']))
        self.assertTrue({'Dockerfile', '**/Dockerfile'} <= set(t['Docker']['detect']['files']))
        self.assertEqual(t['GitHub Actions']['detect']['files'], ['.github/workflows/*.yaml', '.github/workflows/*.yml'])
        self.assertIn('jdbc:mysql:', t['MySQL']['detect']['configs'])
        self.assertEqual(t['AWS']['detect']['imports'], [])
        self.assertIn('pub:flutter', t['Flutter']['detect']['deps'])
        self.assertIn('pub:supabase_flutter', t['Supabase']['detect']['imports'])
        # Gemini API: lv_dict의 Python·Java 줄 + s2(cat_ai_rules)가 Gemini로 세는 JS·Android·Dart SDK(수정 1회 판정 F1).
        # lv_dict는 @google/…를 'Google API'(None)로, @langchain/google-genai를 LangChain으로만 센다
        self.assertEqual(t['Gemini API']['detect'], {
            'deps': ['npm:@google/genai', 'npm:@google/generative-ai', 'npm:@langchain/google-genai', 'pub:google_generative_ai',
                     'pypi:google-genai', 'pypi:google-generativeai'],
            'imports': ['java:com.google.ai.client.generativeai', 'java:com.google.genai', 'js:@google/genai',
                        'js:@google/generative-ai', 'js:@langchain/google-genai', 'pub:google_generative_ai', 'py:google.genai',
                        'py:google.generativeai'],
            'files': [], 'configs': []})

    def test_detect_ports_every_lv_dict_table(self):   # JAVA·PY·NPM·NPM_EXACT·NPM_SCOPE를 바꾼 이름으로 옮기고, None은 옮기지 않는다
        t = self.d.techs
        self.assertEqual(t['SQS']['detect'], {     # 'AWS SQS' → SQS: JAVA 셋, NPM 둘, NPM_EXACT 하나
            'deps': ['npm:@aws-sdk/client-sqs', 'npm:sqs-consumer', 'npm:sqs-producer'],
            'imports': ['java:com.amazonaws.services.sqs', 'java:io.awspring.cloud.sqs',
                        'java:software.amazon.awssdk.services.sqs', 'js:@aws-sdk/client-sqs', 'js:sqs-consumer',
                        'js:sqs-producer'],
            'files': [], 'configs': []})
        self.assertEqual(t['PortOne']['detect'], {     # 'Iamport'(JAVA)·'아임포트'(PY·NPM)·'포트원'(PY·NPM_SCOPE) → PortOne
            'deps': ['npm:@portone/', 'npm:iamport'],
            'imports': ['java:com.siot.IamportRestClient', 'js:@portone/', 'js:iamport', 'py:iamport', 'py:portone'],
            'files': [], 'configs': []})
        self.assertEqual(t['Tibero']['detect'], {'deps': [], 'imports': [], 'files': [], 'configs': ['jdbc:tibero:']})
        ported = {e for x in t.values() for key in ('deps', 'imports') for e in x['detect'][key]}
        for gone in ('java:software.amazon.awssdk', 'npm:@aws-sdk/', 'py:boto3', 'js:@azure/', 'java:com.azure',
                     'py:google.cloud', 'npm:zustand', 'java:lombok', 'py:requests', 'npm:axios'):
            self.assertNotIn(gone, ported, gone)   # AWS SDK·Azure·Google Cloud·상태 관리·유틸·HTTP 도구(None)는 옮기지 않는다

    def test_detect_keeps_lv_dict_first_match(self):   # lv_dict 키마다: detect가 맞추는 기술 ⊆ {키의 도구} + LVDICT_OVERLAP_OK
        # JAVA·PY 키는 imports(java:·py:), NPM·NPM_EXACT·NPM_SCOPE 키는 imports(js:)와 deps(npm:)를 C1로 맞춘다
        lv = defs_build.load_lv_dict()
        probes = ([('java', key, (('imports', 'java'),)) for key, _, _ in lv.JAVA]
                  + [('py', key, (('imports', 'py'),)) for key in lv.PY]
                  + [('npm', key, (('imports', 'js'), ('deps', 'npm')))
                     for key in (*lv.NPM, *lv.NPM_EXACT, *(prefix for prefix, _, _ in lv.NPM_SCOPE))])
        lost, used = [], set()
        for eco, key, fields in probes:
            hit = lv.lookup(eco, key)
            tool = hit[0] if hit else None
            want = defs_build.LVDICT_NAME_MAP.get(tool) if tool else None
            for field, entry_eco in fields:
                for name, t in self.d.techs.items():
                    for entry in t['detect'][field]:
                        if name != want and c1_match(entry, entry_eco, key):
                            if (name, entry) in LVDICT_OVERLAP_OK:
                                used.add((name, entry))
                            else:
                                lost.append(f'{key} → {name}({entry}), lv_dict {tool}')
        self.assertEqual(sorted(lost), [])
        self.assertEqual(used, LVDICT_OVERLAP_OK)   # 허용 목록에는 lv_dict 키가 실제로 겹치는 줄만 둔다

    def test_detect_examples(self):   # import·의존성 하나를 정의의 detect로 기술에 잇는다(C1). Hibernate Validator는 JPA·Hibernate 아님
        self.maxDiff = None             # 틀린 예를 모두 보인다(작은 목록)
        wrong = []
        for eco, name, want in DETECT_EXAMPLES:
            got = self.techs_matching(eco, name)
            if got != want:
                wrong.append(f'{eco}:{name} → {sorted(got)}, 기대 {sorted(want)}')
        self.assertEqual(wrong, [])

    def test_appendix_a_measurable_techs(self):   # 부록 A가 잴 수 있다고 본 팀 기술 넷의 '썼다' 규칙(수정 1회 판정 F4)
        want = {
            'Hibernate': ('orm', ['D'], {
                'deps': ['maven:org.hibernate.orm:hibernate-core', 'maven:org.hibernate:hibernate-core'],
                'imports': ['java:org.hibernate.annotations', 'java:org.hibernate.cfg', 'java:org.hibernate.criterion',
                            'java:org.hibernate.orm', 'java:org.hibernate.query', 'java:org.hibernate.Session',
                            'java:org.hibernate.SessionFactory'],
                'files': [], 'configs': []}),
            'Keras': ('ml_framework', ['A'], {
                'deps': ['pypi:keras'], 'imports': ['py:keras', 'py:tensorflow.keras'], 'files': [], 'configs': []}),
            'Cassandra': ('nosql', ['D'], {
                'deps': ['maven:com.datastax.oss:java-driver-core', 'maven:org.springframework.data:spring-data-cassandra',
                         'npm:cassandra-driver', 'pypi:cassandra-driver'],
                'imports': ['java:com.datastax.driver', 'java:com.datastax.oss.driver', 'java:org.springframework.data.cassandra',
                            'js:cassandra-driver', 'py:cassandra'],
                'files': [], 'configs': []}),
            'DynamoDB': ('nosql', ['D'], {
                'deps': ['maven:com.amazonaws:aws-java-sdk-dynamodb', 'maven:software.amazon.awssdk:dynamodb',
                         'npm:@aws-sdk/client-dynamodb', 'npm:@aws-sdk/lib-dynamodb'],
                'imports': ['java:com.amazonaws.services.dynamodbv2', 'java:software.amazon.awssdk.services.dynamodb',
                            'js:@aws-sdk/client-dynamodb', 'js:@aws-sdk/lib-dynamodb'],
                'files': [], 'configs': []})}
        t = self.d.techs
        self.maxDiff = None             # 다른 칸을 모두 보인다(기술 넷)
        self.assertEqual({n: (t[n]['kind'], t[n]['categories'], t[n]['detect']) for n in want}, want)
        self.assertEqual([n for n in want if not t[n]['detectable']], [])    # 이 이름이 적힌 줄은 「모름」이 아니라 잰다

    def test_aliases(self):   # (글, 정규 이름) 표 전부 self.d.canonical(글) == 이름
        for text, name in ALIASES:
            self.assertEqual(self.d.canonical(text), name, text)

    def test_extra_tables_written(self):   # A4 표의 기술·별칭이 정의 파일에 빠짐없이 쓰였다(조용히 빠진 줄이 없음)
        for kind, categories, qsh, entries in defs_build.EXTRA_TECHS:
            for name, *aliases in entries:
                t = self.d.techs[name]
                self.assertEqual((t['kind'], set(t['categories']), t['qsh']), (kind, set(categories), qsh), name)
                for a in aliases:
                    self.assertEqual(self.d.canonical(a), name, a)
        for name, aliases in defs_build.EXTRA_ALIASES.items():
            for a in aliases:
                self.assertEqual(self.d.canonical(a), name, a)

    def test_false_positive_fixes(self):
        for w in ('노드', '뷰', '깃', '네스트', 'Reactive'):
            self.assertIsNone(self.d.canonical(w), w)
        for w in MODEL_NAMES:        # keys.py의 gpt → OpenAI, chatgpt·claude → AI 도구 대응은 옮기지 않았다
            self.assertIsNone(self.d.canonical(w), w)
        self.assertIn('Cursor', self.d.techs['Cursor']['caseSensitive'])
        self.assertIn('Lambda', self.d.techs['Lambda']['noScan'])
        self.assertIn('Render', self.d.techs['Render']['noScan'])
        self.assertEqual({n: t['noScan'] for n, t in self.d.techs.items() if t['noScan']},
                         {'Boundary': ['Boundary'], 'Lambda': ['Lambda'], 'Render': ['Render'], 'YouTube API': ['YouTube']})
        self.assertEqual({n: t['caseSensitive'] for n, t in self.d.techs.items() if t['caseSensitive']}, {'Cursor': ['Cursor']})
        # noScan 글은 찾기(canonical)에는 쓰고 줄 글 훑기(phrases)에는 쓰지 않는다. Cursor는 대소문자를 가려 훑는다
        scan = {(w, cs) for w, cs, effect in self.d.phrases() if effect[0] == 'name'}
        words = {w for w, _ in scan}
        for w, owner in (('Lambda', 'Lambda'), ('YouTube', 'YouTube API'), ('Boundary', 'Boundary'), ('Render', 'Render')):
            self.assertEqual(self.d.canonical(w), owner, w)
            self.assertNotIn(w, words, w)
        self.assertTrue({'AWS Lambda', 'YouTube API', 'Render.com'} <= words)
        self.assertIn(('Cursor', True), scan)

    @needs_seed
    def test_seed_exclude_words_are_not_names(self):   # 팀 뺄 낱말 61개(모델 이름·기술 아님·일반 낱말)는 어느 이름·별칭도 아니다
        self.skip_if_seed_changed()
        for kind, w in self.seed['exclude_words']:
            self.assertIsNone(self.d.canonical(w), w)

    def test_undetectable_have_categories(self):   # Review Focus 2(정의 쪽): 잴 수 없는 이름은 categories가 있고 detectable False
        for n in defs_build.UNDETECTABLE:
            self.assertTrue(self.d.techs[n]['categories'], n)
            self.assertFalse(self.d.techs[n]['detectable'], n)
        for n in UNDETECTABLE_NAMES:   # 계획 A4의 목록 전부
            self.assertEqual((bool(self.d.techs[n]['categories']), self.d.techs[n]['detectable']), (True, False), n)

    def test_languages(self):   # score.ts의 24개 언어와 같고, 언어는 모두 잴 수 있다
        self.assertEqual(set(self.d.languages()), LANGUAGES)
        self.assertTrue(all(self.d.techs[n]['detectable'] for n in self.d.languages()))

    def test_ai_tools_never_detectable(self):   # kind ai_tool은 모두 categories ['A'], detectable False(줄 규칙 7로 잰다)
        tools = {n: (t['categories'], t['detectable']) for n, t in self.d.techs.items() if t['kind'] == 'ai_tool'}
        self.assertEqual(tools, dict.fromkeys(AI_TOOLS, (['A'], False)))

    def test_detectable_rule(self):   # 넷을 모두 만족할 때만 참: categories 있음·ai_tool 아님·(언어이거나 detect 한 줄 이상)·「모름」 아님
        for n, t in self.d.techs.items():
            want = (bool(t['categories']) and t['kind'] != 'ai_tool'
                    and (t['kind'] == 'language' or any(t['detect'].values())) and n not in UNDETECTABLE_NAMES)
            self.assertEqual(t['detectable'], want, n)
        # 규칙마다 하나씩: 1 JUnit(detect 있음·categories 없음) · 3 YouTube API(detect 없음) · 3 Dart(언어, detect 없음) ·
        # 4 Flask(lv_dict에서 옮긴 detect가 있지만 「모름」)
        self.assertEqual([any(self.d.techs[n]['detect'].values()) for n in ('JUnit', 'YouTube API', 'Dart', 'Flask')],
                         [True, False, False, True])

    @needs_seed
    def test_detectable_rule_when_built(self):   # 생성기가 규칙으로 정한다(목록을 손으로 적은 것이 아님)
        self.skip_if_seed_changed()

        def detectable(patch, *names):
            with patch:
                techs = {t['name']: t for t in defs_build.build()['techs']}
            return [techs[n]['detectable'] for n in names]

        no_tibero = {k: v for k, v in defs_build.DETECT_EXTRA.items() if k != 'Tibero'}
        self.assertEqual(detectable(mock.patch.dict(defs_build.DETECT_EXTRA, no_tibero, clear=True), 'Tibero', 'MySQL'),
                         [False, True])                                                   # detect 줄이 없으면 거짓
        self.assertEqual(detectable(mock.patch.object(defs_build, 'UNDETECTABLE', defs_build.UNDETECTABLE | {'Tibero'}),
                                    'Tibero'), [False])                                   # 「모름」이면 거짓
        rows = {'Cursor': {'files': ['.cursorrules']}, 'YouTube API': {'deps': ['npm:googleapis']}}
        self.assertEqual(detectable(mock.patch.dict(defs_build.DETECT_EXTRA, rows), 'Cursor', 'YouTube API'),
                         [False, True])                                                   # ai_tool은 detect가 있어도 거짓

    @needs_seed
    def test_build_is_deterministic(self):   # 두 번 만들어도 같다(만들기가 표를 고치지 않는다). 다른 해시 시드는 격리 실행 시험이 본다
        self.skip_if_seed_changed()
        self.assertEqual(defs_build.dump(defs_build.build()), defs_build.dump(defs_build.build()))

    # 능력 말

    def test_capability_words_dedupe(self):
        c = self.d.capabilities
        self.assertEqual(c['기타']['words'], [])
        self.assertTrue({'백엔드 개발', 'Backend 개발', '서버 개발'} <= set(c['백엔드 개발']['words']))
        self.assertNotIn('DW', c['데이터 플랫폼']['words'])   # 갈래 말로 감
        self.assertEqual(c['SQL']['words'], ['쿼리 작성'])                    # 'SQL'은 기술 이름(기술 > 능력)
        self.assertEqual(c['API 설계']['words'], ['API 개발', 'API 설계', 'REST'])   # 'API'는 멈춤 말, 같은 말은 한 번
        self.assertEqual(c['메시지 브로커']['words'], [])                    # 종류 말, '큐'는 한글 1음절
        self.assertEqual(c['보안·인증']['words'], ['보안·인증', '인증/인가'])  # 'Zero Trust'는 뺄 말(보안 일반)
        self.assertEqual(c['LLM 파인튜닝·서빙']['words'], ['LLM 파인튜닝·서빙'])   # 'SLLM'은 갈래 말 'sLLM'과 같은 말
        self.assertEqual(c['딥러닝 프레임워크']['words'], ['Al프레임워크', 'A프레임워크'])   # 종류 말은 빠짐

    @needs_seed
    def test_capability_word_rules(self):   # 멈춤 말·1자 글·앞선 표의 말(검사 13과 같은 키)은 빠지고, 앞 능력이 이긴다
        self.skip_if_seed_changed()
        self.assertEqual(defs_build.CAP_WORD_STOP,
                         {w for kind, w in self.seed['exclude_words'] if kind == '일반 낱말'} | {'API', '프론트엔드', '모바일', '기타'})
        head = "('데이터 플랫폼', '데이터', ARRAY["
        text = read(SEED)
        self.assertIn(head, text)
        text = text.replace(head, head + "'데이터플랫폼', 'Dw', 'X', '판', 'api', 'rest', '플랫폼 운영', ", 1)
        words = {c['name']: c['words'] for c in defs_build.build(text)['capabilities']}
        # 데이터플랫폼: 갈래 말 '데이터 플랫폼'과 빈칸만 다름 → 뺌. Dw: 짧은 말끼리는 글 그대로 비교('DW'와 다름) → 둠.
        # X·판: 1자 글 → 뺌. api: 멈춤 말 'API' → 뺌. rest: 앞 능력(API 설계)의 'REST' → 뺌.
        self.assertEqual(words['데이터 플랫폼'], ['Dw', '플랫폼 운영'])
        self.assertEqual(words['API 설계'], ['API 개발', 'API 설계', 'REST'])

    def test_lists_are_sorted_and_unique(self):   # 목록은 (casefold, 글) 차례이고 겹치지 않음. 예외: 능력·갈래 줄 차례, 카테고리는 CODES 차례
        data = json.loads(read(defs.DEFAULT_PATH))

        def words(at, items):
            self.assertEqual(items, sorted(set(items), key=lambda s: (s.casefold(), s)), at)

        def codes(at, cats):
            self.assertEqual(cats, [c for c in defs.CODES if c in cats], at)

        words('techs', [t['name'] for t in data['techs']])
        words('kinds', [k['name'] for k in data['kinds']])
        for t in data['techs']:
            words(t['name'], t['aliases'])
            codes(t['name'], t['categories'])
            for key, items in t['detect'].items():
                words(f"{t['name']}.{key}", items)
        for k in data['kinds']:
            words(k['name'], k['words'])
            words(k['name'], k['members'])
            codes(k['name'], k['categories'])
        for b in data['branches']:
            words(b['name'], b['words'])
        for c in data['capabilities']:
            words(c['name'], c['words'])
            codes(c['name'], c['categories'])
            codes(c['name'], c['apply'])
            for row in c['when']:
                words(c['name'], row['words'])
                codes(c['name'], row['apply'])
        for key, items in data['exclusions'].items():
            words(key, items)

    # 생성기

    @needs_seed
    def test_build_refuses_tables_that_do_not_fit(self):   # 표의 틀린 이름은 조용히 무시되지 않고 멈춘다
        self.skip_if_seed_changed()
        text = read(SEED)
        last_cap = "            ('기타', NULL, '{}'::text[], true);"
        drop_cap = "            ('가상화', '인프라', ARRAY['Virtualization']::text[], true),\n"
        drop_link = "            ('Figma', '디자인 협업', true),\n"
        for line in (last_cap, drop_cap, drop_link):
            self.assertIn(line, text)
        seeds = [('새 능력', text.replace(last_cap, "            ('새 능력', NULL, '{}'::text[], true),\n" + last_cap)),
                 ('가상화', text.replace(drop_cap, '')),
                 ('Figma', text.replace(drop_link, ''))]                 # 주 능력이 없는 기술
        for word, seed_text in seeds:
            with self.subTest(word=word):
                with self.assertRaisesRegex(ValueError, word):
                    defs_build.build(seed_text)
        patches = [('Elasticache', mock.patch.dict(defs_build.CATEGORY_OVERRIDES, {'Elasticache': ['B', 'D']})),
                   ('Supabse', mock.patch.dict(defs_build.KIND_OVERRIDES, {'Supabse': 'baas'})),
                   ('Storybok', mock.patch.object(defs_build, 'QSH_TECHS', defs_build.QSH_TECHS | {'Storybok'})),
                   ('PL-SQL', mock.patch.dict(defs_build.MERGE, {'PL-SQL': 'SQL'})),
                   ('Pytorch', mock.patch.dict(defs_build.MERGE, {'Torch': 'Pytorch'})),
                   ('노드JS', mock.patch.object(defs_build, 'DROP_ALIASES', defs_build.DROP_ALIASES | {'노드JS'})),
                   ('웹·WAS서버', mock.patch.dict(defs_build.TECH_KIND_BY_CAP, {'웹·WAS서버': 'was'})),
                   ('CODES', mock.patch.dict(defs_build.CATEGORY_OVERRIDES, {'S3': ['O', 'Q']})),
                   ('말 겹침', mock.patch.dict(defs_build.KINDS, {'other': ((), ('Kafka',))}))]   # 만든 정의가 검사를 지나지 못함
        # A4 표: 정의에 없는 기술 이름, lv_dict와 맞지 않는 이름 대응, 팀 기술·A4 기술과 겹치는 더한 기술
        lv_copy = os.path.join(self.tmpdir(), 'lv_dict.py')
        with open(lv_copy, 'w', encoding='utf-8') as f:
            f.write(read(LV_DICT) + "\nNPM['brand-new-lib'] = ('BrandNewTool', None)\n")     # lv_dict에 새 도구 이름
        no_lombok = {k: v for k, v in defs_build.LVDICT_NAME_MAP.items() if k != 'Lombok'}
        extra = defs_build.EXTRA_TECHS
        patches += [
            ('Sprng', mock.patch.dict(defs_build.EXTRA_ALIASES, {'Sprng': ('스프렝',)})),
            ('Lamda', mock.patch.dict(defs_build.NO_SCAN, {'Lamda': ['Lamda']})),
            ('Cursr', mock.patch.dict(defs_build.CASE_SENSITIVE, {'Cursr': ['Cursr']})),
            ('Tibro', mock.patch.dict(defs_build.DETECT_EXTRA, {'Tibro': {'configs': ['jdbc:tibero:']}})),
            ("'config'", mock.patch.dict(defs_build.DETECT_EXTRA, {'Tibero': {'config': ['jdbc:tibero:']}})),  # 칸 이름이 틀림
            ('Jenkin', mock.patch.object(defs_build, 'UNDETECTABLE', defs_build.UNDETECTABLE | {'Jenkin'})),
            ('Lombok', mock.patch.dict(defs_build.LVDICT_NAME_MAP, no_lombok, clear=True)),   # lv_dict 이름이 표에 없음
            ('Old Tool', mock.patch.dict(defs_build.LVDICT_NAME_MAP, {'Old Tool': None})),   # lv_dict에 없는 이름
            ('Lombk', mock.patch.dict(defs_build.LVDICT_NAME_MAP, {'Lombok': 'Lombk'})),     # 대응한 이름이 정의에 없음
            ('BrandNewTool', mock.patch.object(defs_build, 'LV_DICT', lv_copy)),
            ('Kafka', mock.patch.object(defs_build, 'EXTRA_TECHS', extra + (('mq', ('E',), False, (('Kafka',),)),))),
            ('Dart', mock.patch.object(defs_build, 'EXTRA_TECHS', extra + (('language', ('L',), False, (('Dart',),)),))),
            ("'framework'", mock.patch.object(defs_build, 'EXTRA_TECHS',
                                              extra + (('framework', ('B',), False, (('Nuxt',),)),))),   # 없는 종류
            # 옮기지 않는 lv_dict 줄(DETECT_DROP): 정의에 없는 기술, lv_dict가 그 기술에 주지 않는 줄, DETECT_EXTRA가 다시 더한 줄
            ("'JPAA java:org.hibernate'", mock.patch.dict(defs_build.DETECT_DROP, {'JPAA': ('java:org.hibernate',)})),
            ("'JPA java:org.hibernat'", mock.patch.dict(defs_build.DETECT_DROP, {'JPA': ('java:org.hibernat',)})),
            ("'JWT java:com.nimbusds'", mock.patch.dict(defs_build.DETECT_EXTRA, {'JWT': {'imports': ['java:com.nimbusds']}}))]
        for word, patch in patches:
            with self.subTest(word=word):
                with patch, self.assertRaisesRegex(ValueError, word):
                    defs_build.build(text)

    @needs_seed
    def test_categories_written_in_codes_order(self):   # 표에 적은 차례와 관계없이 CODES 차례로 쓴다
        self.skip_if_seed_changed()
        with mock.patch.dict(defs_build.CATEGORY_OVERRIDES, {'S3': ['B', 'O']}), \
                mock.patch.dict(defs_build.KINDS, {'mq': (('E', 'B'), defs_build.KINDS['mq'][1])}):
            data = defs_build.build()
        self.assertEqual(next(t['categories'] for t in data['techs'] if t['name'] == 'S3'), ['O', 'B'])
        self.assertEqual(next(k['categories'] for k in data['kinds'] if k['name'] == 'mq'), ['B', 'E'])

    @needs_seed
    def test_build_records_source_hashes(self):   # source = 팀 사전·lv_dict 파일 바이트의 sha256. 정의 파일에 적힌 값과 따로 잰다
        try:
            from_file, from_text = defs_build.build(), defs_build.build(read(SEED))
        except ValueError:
            if self.fresh:
                raise                   # lv_dict가 바뀌어 생성기가 맞지 않으면 실패다(lv-stat 파일)
            self.skipTest(STALE)        # 바뀐 팀 사전에 생성기가 아직 맞지 않음
        want = {'seedSha256': file_sha256(SEED), 'lvDictSha256': file_sha256(LV_DICT)}
        self.assertEqual((from_file['source'], from_text['source']), (want, want))

    def test_dump_format(self):
        self.assertEqual(defs_build.dump({'a': ['가', 1]}), '{\n "a": [\n  "가",\n  1\n ]\n}\n')

    @needs_seed
    def test_committed_file_matches_build(self):   # source의 두 해시가 지금 파일과 같을 때만 dump(build()) == OUT 파일 글
        self.skip_if_seed_changed()
        text = read(defs_build.OUT)
        self.assertEqual(defs_build.dump(defs_build.build()), text)
        self.assertEqual(defs_build.dump(defs_build.build(read(SEED))), text)   # 글로 받아도 같은 결과(같은 해시)

    @needs_seed
    def test_check_cli(self):   # main(['--check']) == 0, 한 글자 바꾼 임시 사본으로 main(['--check', '--out', tmp]) == 1
        self.skip_if_seed_changed()
        tmp = self.tmpdir()
        copy = os.path.join(tmp, 'techs.json')
        text = read(defs_build.OUT)
        with open(copy, 'w', encoding='utf-8') as f:
            f.write(text[:-2] + ('x' if text[-2] != 'x' else 'y') + text[-1])
        self.assertEqual(self.run_main(['--check']), (0, 'OK\n', ''))
        code, out, err = self.run_main(['--check', '--out', copy])
        self.assertEqual((code, out), (1, ''))
        self.assertIn(REBUILD, err)
        self.assertEqual(self.run_main(['--check', '--out', os.path.join(tmp, 'none.json')])[0], 1)   # 없는 파일도 다름
        self.assertEqual(self.run_main(['--out', copy]), (0, '', ''))      # 쓰기: 고친 사본을 만든 결과로 덮음
        self.assertEqual(read(copy), text)
        self.assertEqual(self.run_main(['--check', '--out', copy]), (0, 'OK\n', ''))
        default = os.path.join(tmp, 'default.json')
        with mock.patch.object(defs_build, 'OUT', default):                 # 경로를 주지 않으면 OUT에 쓴다
            self.assertEqual(self.run_main([]), (0, '', ''))
        self.assertEqual(read(default), text)

    @needs_seed
    def test_check_runs_as_isolated_script(self):   # 안내 글의 명령(python3 -I …)이 그대로 돈다. -I는 스크립트 폴더를 sys.path에 넣지 않는다
        self.skip_if_seed_changed()
        r = subprocess.run([sys.executable, '-I', 'lv-stat/service/defs_build.py', '--check'], cwd=REPO,
                           capture_output=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, 'OK\n', ''))


if __name__ == '__main__':
    unittest.main()

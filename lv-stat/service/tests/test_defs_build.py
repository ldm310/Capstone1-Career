"""defs_build.py(정의 파일 만들기)와 그것이 만든 defs/techs.json 시험(A3).

- 만든 파일(defs/techs.json)을 보는 시험은 팀 사전 없이도 돈다.
- 팀 사전(job-skill/db/seed_dictionary.sql)이 있어야 하는 시험은 그 파일이 없는 사본에서 건너뛴다.
- 팀 사전 내용에 기대는 시험(팀 사전을 읽거나 build()를 부르는 시험)은 정의 파일에 적힌 팀 사전 해시(source.seedSha256)가
  지금 파일과 다르면 건너뛴다. A4의 test_committed_file_matches_build와 같은 조건·같은 글이다. 팀이 사전을 다시 내려받아도
  상관없는 lv-stat PR의 CI가 빨개지지 않게 하려는 것이다(정의 파일은 그때 다시 만든다).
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
sys.path.insert(0, SERVICE)

import defs  # noqa: E402
import defs_build  # noqa: E402

NO_SEED = '팀 사전이 없는 사본'
STALE = '팀 사전이나 lv_dict가 바뀜: python3 -I lv-stat/service/defs_build.py로 다시 만들고 DICT_VERSION을 올린다'
REBUILD = 'python3 -I lv-stat/service/defs_build.py'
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


class DefsBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()
        cls.fresh = os.path.isfile(SEED) and file_sha256(SEED) == cls.d.source.get('seedSha256')
        cls.seed = defs_build.parse_seed(read(SEED)) if cls.fresh else None

    def skip_if_seed_changed(self):
        """팀 사전 내용에 기대는 시험: 정의 파일을 만든 뒤 팀 사전이 바뀌었으면 건너뛴다."""
        if not self.fresh:
            self.skipTest(STALE)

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
        self.assertRegex(d.source.get('seedSha256', ''), r'\A[0-9a-f]{64}\Z')    # 없으면 사전 시험이 늘 건너뛴다
        self.assertEqual(os.path.realpath(defs_build.OUT), os.path.realpath(defs.DEFAULT_PATH))   # 만드는 파일 = 읽는 파일
        self.assertEqual(os.path.realpath(defs_build.SEED), SEED)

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
    def test_build_records_seed_hash(self):   # source.seedSha256 = 팀 사전 파일 바이트의 sha256. 정의 파일에 적힌 값과 따로 잰다
        try:
            from_file, from_text = defs_build.build(), defs_build.build(read(SEED))
        except ValueError:
            if self.fresh:
                raise
            self.skipTest(STALE)        # 바뀐 팀 사전에 생성기가 아직 맞지 않음
        self.assertEqual((from_file['source']['seedSha256'], from_text['source']['seedSha256']), (file_sha256(SEED),) * 2)

    def test_dump_format(self):
        self.assertEqual(defs_build.dump({'a': ['가', 1]}), '{\n "a": [\n  "가",\n  1\n ]\n}\n')

    @needs_seed
    def test_committed_file_matches_build(self):   # dump(build()) == OUT 파일 글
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

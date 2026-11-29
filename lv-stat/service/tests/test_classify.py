"""classify.py(규칙으로 공고 줄 분류) 시험.

- 진짜 정의(defs/techs.json)를 setUpClass에서 한 번 읽는다(defs.load()). _DefsWithCap은 진짜 정의에 지어낸 능력 하나를 더한다
  (진짜 정의에 없는 when 줄 꼴을 볼 때만).
- 줄 글과 팀 요건은 모두 지어낸 것이다. 공고 글은 쓰지 않는다. 네트워크는 쓰지 않는다.
- req(cap, rel, techs)는 백엔드 상세의 requirements[] 한 줄 모양, nm(n, k, c, r)은 줄 기록의 이름 칸이다.
"""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import classify  # noqa: E402
import defs  # noqa: E402
import lines  # noqa: E402
from classify import Decision  # noqa: E402


def req(cap, rel, techs):
    return {'capabilityName': cap, 'relation': rel, 'otherName': '',
            'techs': [{'techName': a, 'writtenName': b} for a, b in techs]}


def nm(n, k, c, r):
    return {'name': n, 'kind': k, 'category': c, 'relation': r}


EMPTY_LLM = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}


class _DefsWithCap:
    """진짜 정의에 지어낸 능력 하나를 더한 것(진짜 정의에 없는 when 줄 꼴을 볼 때만 쓴다). capabilities 밖은 진짜 정의를 읽는다."""

    def __init__(self, base, cap):
        self._base = base
        self.capabilities = {**base.capabilities, cap['name']: cap}

    def __getattr__(self, name):
        return getattr(self._base, name)


class ClassifyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()
        cls.r = classify.Rules(cls.d)

    def test_team_names_and_language_expansion(self):
        d = self.r.decide('Java/Spring Boot 기반 백엔드 개발 경험',
                          [req('프로그래밍 언어', '모두', [('Java', 'Java')]), req('백엔드 프레임워크', '택1', [('Spring Boot', 'Spring Boot')])])
        self.assertEqual(d, Decision({'status': 'mapped', 'reason': None, 'categories': ['L', 'B'],
            'names': [nm('Java', 'language', 'L', 'all'), nm('Java', 'language', 'B', 'all'),
                      nm('Spring Boot', 'backend_framework', 'B', 'choose')],
            'kinds': [], 'branches': [], 'aiTool': False, 'source': 'team'}, False, 0))

    def test_spec_example_aws_backend(self):   # 설계 3장 줄 규칙 2의 예
        f = self.r.decide('AWS 기반 백엔드 개발', []).fields
        self.assertEqual((f['categories'], f['names'], f['source']), (['O', 'B'], [nm('AWS', 'cloud', 'O', 'none')], 'rule'))

    def test_example_relation_and_kind(self):
        f = self.r.decide('MySQL 등 관계형 DB 경험', [req('관계형 DB', '예시', [('MySQL', 'MySQL')])]).fields
        self.assertEqual((f['categories'], f['names'], f['kinds']),
                         (['D'], [nm('MySQL', 'rdbms', 'D', 'example')], [{'kind': 'rdbms', 'category': 'D'}]))

    def test_kafka_is_e_only(self):
        self.assertEqual(self.r.decide('Kafka 기반 메시지 처리', [req('메시지 브로커', '모두', [('Kafka', 'Kafka')])]).fields['categories'], ['E'])

    def test_abstract_mq_kind(self):
        f = self.r.decide('메시지 큐 사용 경험', [req('메시지 브로커', '능력만', [])]).fields
        self.assertEqual((f['categories'], f['kinds']), (['B', 'E'], [{'kind': 'mq', 'category': 'B'}, {'kind': 'mq', 'category': 'E'}]))

    def test_redis_two_categories(self):
        f = self.r.decide('Redis 캐시 경험', []).fields
        self.assertEqual((f['categories'], f['names']), (['B', 'D'], [nm('Redis', 'nosql', 'B', 'none'), nm('Redis', 'nosql', 'D', 'none')]))

    def test_firebase_is_d_f_and_hosting_is_o(self):   # R30: 'Firebase'만 적힌 줄은 D·F 축, 배포는 Firebase Hosting(O)
        f = self.r.decide('Firebase 사용 경험', []).fields
        self.assertEqual((f['categories'], f['names']),
                         (['D', 'F'], [nm('Firebase', 'baas', 'D', 'none'), nm('Firebase', 'baas', 'F', 'none')]))
        f = self.r.decide('Firebase Hosting 사용 경험', []).fields
        self.assertEqual((f['categories'], f['names']), (['O'], [nm('Firebase Hosting', 'serverless', 'O', 'none')]))

    def test_branch_line(self):
        f = self.r.decide('LLM 기반 서비스 개발 경험', [req('LLM 응용', '능력만', [])]).fields
        self.assertEqual((f['categories'], f['branches']), (['A'], [{'branch': 'llm', 'category': 'A'}]))

    def test_async_only_with_words(self):
        e = self.r.decide('이벤트 기반 아키텍처 이해', [req('이벤트 기반 아키텍처', '능력만', [])]).fields
        self.assertEqual((e['status'], e['reason'], e['source']), ('excluded', 'none', 'team'))
        m = self.r.decide('비동기 처리 시스템 개발', [req('이벤트 기반 아키텍처', '능력만', [])]).fields
        self.assertEqual((m['categories'], m['branches']), (['B'], [{'branch': 'async', 'category': 'B'}]))

    def test_security_general_vs_auth(self):
        self.assertEqual(self.r.decide('시큐어 코딩 경험', [req('보안·인증', '능력만', [])]).fields['reason'], 'qsh')
        self.assertEqual(self.r.decide('로그인·인증 기능 구현', [req('보안·인증', '능력만', [])]).fields['categories'], ['B'])
        self.assertEqual(self.r.decide('Spring Security 경험', [req('보안·인증', '모두', [('Spring Security', 'Spring Security')])])
                         .fields['names'], [nm('Spring Security', 'auth', 'B', 'all')])

    def test_screen_ambiguity_asks_with_fallback(self):   # 대체 답은 when 줄의 apply(부록 A 5번 → F)
        d = self.r.decide('프론트엔드 화면과 API 연동 경험', [req('API 설계', '능력만', [])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories']), (True, 'mapped', ['F']))

    def test_screen_fallback_for_external_and_bi(self):   # 부록 A 48·20번
        d = self.r.decide('앱 화면에서 외부 연동 구현', [req('외부 플랫폼 연동', '능력만', [])])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['branches']), (True, ['F'], [{'branch': 'external', 'category': 'F'}]))
        d = self.r.decide('대시보드 화면 개발', [req('BI·시각화', '능력만', [])])
        self.assertEqual((d.ask, d.fields['categories']), (True, ['F']))

    def test_no_decision_asks_without_fallback(self):
        d = self.r.decide('가나다라 마바사 아자차', [])
        self.assertEqual((d.ask, d.fields['status'], d.fields['source']), (True, 'undecided', 'rule'))

    def test_exclusions(self):
        self.assertEqual(self.r.decide('관련 분야 경력 3년 이상', []).fields['reason'], 'none')
        self.assertEqual(self.r.decide('TDD 기반 테스트 코드 작성 경험', []).fields['reason'], 'qsh')
        self.assertEqual(self.r.decide('Jest 테스트 작성', [req('테스트 자동화', '모두', [('Jest', 'Jest')])]).fields['reason'], 'qsh')
        d = self.r.decide('Git을 이용한 협업', [req('버전 관리', '모두', [('Git', 'Git')])])
        self.assertEqual((d.ask, d.fields['reason'], d.fields['source']), (False, 'none', 'team'))

    def test_conflict_words_ask(self):
        d = self.r.decide('AWS 자격증 보유자 우대', [])
        self.assertEqual((d.ask, d.fields['categories']), (True, ['O']))

    def test_ai_tool_line(self):
        f = self.r.decide('Cursor, Copilot 등 AI 코딩 도구 활용 경험', [req('AI 코딩 도구', '능력만', [])]).fields
        self.assertEqual((f['categories'], f['aiTool'], f['kinds'], [x['name'] for x in f['names']]),
                         (['A'], True, [], ['Cursor', 'GitHub Copilot']))

    def test_unknown_team_tech(self):   # 판정 F1(2차 고침): 정의에 없는 팀 기술은 줄 글 없이 예약 이름 칸을 둔다(웹이 '모름'을 낸다)
        d = self.r.decide('XyzFramework 경험', [req('백엔드 프레임워크', '모두', [(None, 'XyzFramework')])])
        self.assertEqual((d.fields['categories'], d.fields['kinds'], d.unknown), (['B'], [], 1))
        self.assertEqual(d.fields['names'], [nm('정의에 없는 이름', 'backend_framework', 'B', 'all')])
        self.assertEqual(classify.UNKNOWN_NAME, '정의에 없는 이름')

    def test_undetectable_name_kept(self):   # Review Focus 2: 잴 수 없는 이름도 줄 기록에 남아 웹이 '모름'을 낸다
        f = self.r.decide('Flask 기반 API 개발', [req('백엔드 프레임워크', '모두', [('Flask', 'Flask')])]).fields
        self.assertEqual(f['names'], [nm('Flask', 'backend_framework', 'B', 'all')])

    def test_example_wins_over_other_relation(self):   # 두 요건에 같은 이름: 예시 + 모두 → example
        line = 'MySQL 등 관계형 DB 경험'
        both = (req('관계형 DB', '모두', [('MySQL', 'MySQL')]), req('데이터베이스', '예시', [('MySQL', 'MySQL')]))
        for reqs in (list(both), list(reversed(both))):          # 예시가 뒤에 와도, 앞에 와도 example
            with self.subTest(first=reqs[0]['relation']):
                self.assertEqual(self.r.decide(line, reqs).fields['names'], [nm('MySQL', 'rdbms', 'D', 'example')])
        f = self.r.decide(line, [req('관계형 DB', '택1', [('MySQL', 'MySQL')]), req('데이터베이스', '모두', [('MySQL', 'MySQL')])]).fields
        self.assertEqual(f['names'], [nm('MySQL', 'rdbms', 'D', 'choose')])    # 예시가 없으면 먼저 들어온 관계

    def test_from_llm(self):   # 판정 F1(2차 고침): 'Unknown X'는 LLM 자신의 카테고리(B)에 other·all 예약 칸이다
        res = {'categories': ['B'], 'names': ['spring boot', 'Unknown X'], 'kinds': ['rdbms'],
               'branches': [{'branch': 'external', 'category': 'F'}], 'aiTool': False, 'exclude': 'no'}
        f, unk = classify.from_llm(res, self.d)
        self.assertEqual((f['categories'], f['names'], f['kinds'], f['branches'], f['source'], unk),
            (['B', 'D', 'F'], [nm('Spring Boot', 'backend_framework', 'B', 'none'), nm('정의에 없는 이름', 'other', 'B', 'all')],
             [{'kind': 'rdbms', 'category': 'D'}], [{'branch': 'external', 'category': 'F'}], 'llm', 1))
        empty = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}
        self.assertEqual(classify.from_llm({**empty, 'exclude': 'qsh'}, self.d)[0]['reason'], 'qsh')
        self.assertEqual(classify.from_llm({**empty, 'exclude': 'no'}, self.d)[0]['reason'], 'none')

    def test_map_version(self): self.assertEqual(classify.map_version(self.d), self.d.dict_version + '/2026-11-29.4')

    # ---- 아래는 계획 A6 Step 1 밖의 시험: 브리프의 차례·판정 중 위 시험이 지키지 못하는 것 ----

    def test_chroma_db_is_a_only(self):   # 판정(Task 9에서): 'Chroma DB'는 Chroma의 별칭이라 그 안의 'DB'가 데이터베이스(D)가 아니다(부록 A 46번)
        f = self.r.decide('Chroma DB 경험', []).fields
        self.assertEqual((f['categories'], f['names']), (['A'], [nm('Chroma', 'vector_db', 'A', 'none')]))

    def test_relation_values(self):   # 팀 관계 → 이름 칸의 relation. 그 밖의 값과 관계가 없는 요건은 none
        for rel, want in (('예시', 'example'), ('택1', 'choose'), ('모두', 'all'), ('능력만', 'none'), (None, 'none'),
                          ('하나 이상', 'none')):
            with self.subTest(rel=rel):
                f = self.r.decide('AWS 운영 경험', [req('클라우드', rel, [('AWS', 'AWS')])]).fields
                self.assertEqual(f['names'], [nm('AWS', 'cloud', 'O', want)])

    def test_team_branch_needs_its_category(self):   # 기술이 정한 요건의 갈래는 그 기술들에 갈래 카테고리가 있을 때만
        f = self.r.decide('WebSocket 기반 실시간 서버 개발', [req('실시간 처리', '모두', [('WebSocket', 'WebSocket')])]).fields
        self.assertEqual((f['categories'], f['branches']), (['B'], [{'branch': 'realtime', 'category': 'B'}]))
        f = self.r.decide('Kafka 기반 이벤트 처리 시스템', [req('이벤트 기반 아키텍처', '모두', [('Kafka', 'Kafka')])]).fields
        self.assertEqual((f['categories'], f['branches']), (['E'], []))     # Kafka는 E뿐이라 async(B)가 없다

    def test_unknown_and_other_capability_are_not_team(self):   # 모르는 능력·'기타'는 팀 자료가 아니다(이름만 쓴다)
        d = self.r.decide('Docker 기반 배포 경험', [req('없는 능력', '모두', [('Docker', 'Docker')])])
        self.assertEqual((d.fields['names'], d.fields['source'], d.unknown), ([nm('Docker', 'container', 'O', 'all')], 'rule', 1))
        d = self.r.decide('Docker 기반 배포 경험', [req('기타', '택1', [('Docker', 'Docker')])])
        self.assertEqual((d.fields['names'], d.fields['source'], d.unknown), ([nm('Docker', 'container', 'O', 'choose')], 'rule', 0))

    def test_cap_words_only_without_team_data(self):   # 팀 자료가 있는 줄은 줄 글의 능력 말을 쓰지 않는다
        line = 'Spring Boot 기반 데이터 파이프라인 개발'
        f = self.r.decide(line, [req('백엔드 프레임워크', '모두', [('Spring Boot', 'Spring Boot')])]).fields
        self.assertEqual((f['categories'], f['source']), (['B'], 'team'))
        f = self.r.decide(line, []).fields
        self.assertEqual((f['categories'], f['source']), (['B', 'E'], 'rule'))

    def test_rule_only_caps_use_when_rows(self):   # 팀 자료가 없는 줄의 능력 말도 when 줄(대체 답)과 none 신호를 쓴다
        d = self.r.decide('대시보드 화면 개발 경험', [])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['source']), (True, ['F'], 'rule'))
        d = self.r.decide('대시보드 구축 경험', [])
        self.assertEqual((d.ask, d.fields['status'], d.fields['reason']), (False, 'excluded', 'none'))

    def test_conflict_without_category_not_asked(self):   # 자격증 말만 있고 카테고리가 없으면 묻지 않고 뺀다
        d = self.r.decide('SQLD 자격증 보유', [])
        self.assertEqual((d.ask, d.fields['status'], d.fields['reason']), (False, 'excluded', 'none'))

    def test_ai_tool_kind_without_names(self):   # 종류 말만 있는 AI 코딩 도구 줄도 aiTool이고 종류 칸은 없다
        f = self.r.decide('AI 코딩 도구 활용 경험', []).fields
        self.assertEqual((f['status'], f['categories'], f['aiTool'], f['kinds'], f['names']), ('mapped', ['A'], True, [], []))

    def test_sort_orders(self):   # 이름은 (casefold, CODES), 종류는 (종류, CODES), 갈래는 (BRANCHES, CODES) 차례
        self.assertEqual(self.r.decide('Docker, dbt 사용 경험', []).fields['names'],
                         [nm('dbt', 'data_tool', 'E', 'none'), nm('Docker', 'container', 'O', 'none')])
        self.assertEqual(self.r.decide('BaaS와 CI/CD 경험', []).fields['kinds'],
                         [{'kind': 'baas', 'category': 'D'}, {'kind': 'baas', 'category': 'F'}, {'kind': 'ci', 'category': 'O'}])
        self.assertEqual(self.r.decide('배치 작업과 실시간 통신 경험', []).fields['branches'],
                         [{'branch': 'realtime', 'category': 'B'}, {'branch': 'batch', 'category': 'B'}])

    def test_parts_merge(self):   # merge는 새 합집합(둘 다 그대로), merge_in은 제자리. 겹친 이름은 example, 아니면 먼저 것
        a = classify.Parts(categories={'B'}, names={'MySQL': 'all', 'Redis': 'choose'}, kinds={('rdbms', 'D')},
                           reserved={('other', 'B', 'all')})
        b = classify.Parts(categories={'F'}, names={'MySQL': 'example', 'Redis': 'all'}, branches={('external', 'F')},
                           ai=True, none=True, reserved={('rdbms', 'D', 'example')})
        c = a.merge(b)
        self.assertEqual((c.categories, c.names, c.kinds, c.branches, c.ai, c.qsh, c.none, c.reserved),
                         ({'B', 'F'}, {'MySQL': 'example', 'Redis': 'choose'}, {('rdbms', 'D')}, {('external', 'F')},
                          True, False, True, {('other', 'B', 'all'), ('rdbms', 'D', 'example')}))
        self.assertEqual((a.categories, a.names, a.branches, a.reserved, b.categories, b.names, b.reserved),
                         ({'B'}, {'MySQL': 'all', 'Redis': 'choose'}, set(), {('other', 'B', 'all')}, {'F'},
                          {'MySQL': 'example', 'Redis': 'all'}, {('rdbms', 'D', 'example')}))
        a.merge_in(b)
        self.assertEqual(a, c)

    def test_team_tech_name_then_written_name(self):   # 팀 기술은 techName으로 찾고, 팀 사전에 없어 techName이 null이면 writtenName으로
        d = self.r.decide('Spring Boot 3.x 기반 서버 개발', [req('백엔드 프레임워크', '모두', [('Spring Boot', 'Spring Boot 3.x')])])
        self.assertEqual((d.fields['names'], d.unknown), ([nm('Spring Boot', 'backend_framework', 'B', 'all')], 0))
        d = self.r.decide('스프링 부트 기반 서버 개발', [req('백엔드 프레임워크', '모두', [(None, '스프링 부트')])])
        self.assertEqual((d.fields['names'], d.unknown), ([nm('Spring Boot', 'backend_framework', 'B', 'all')], 0))

    def test_category_less_name_is_none(self):   # 카테고리가 없는 이름(qsh 기술이 아님)뿐인 줄은 묻지 않고 뺀다(설계 3장: Git → 없음)
        for text, reqs in (('Git 사용 경험', [req('버전 관리', '모두', [('Git', 'Git')])]), ('Figma 사용 경험', [])):
            with self.subTest(text=text):
                d = self.r.decide(text, reqs)
                self.assertEqual((d.ask, d.fields['status'], d.fields['reason']), (False, 'excluded', 'none'))

    def test_qsh_with_other_category_keeps_it(self):   # 설계 3장: Q·S·H와 다른 카테고리가 같이 있으면 그 카테고리로만 낸다
        f = self.r.decide('Spring Boot 기반 TDD 경험', []).fields
        self.assertEqual((f['status'], f['reason'], f['categories']), ('mapped', None, ['B']))
        f = self.r.decide('Spring Boot 테스트 코드 작성 경험', [req('백엔드 프레임워크', '모두', [('Spring Boot', 'Spring Boot')]),
                                                       req('테스트 자동화', '능력만', [])]).fields
        self.assertEqual((f['status'], f['reason'], f['categories']), ('mapped', None, ['B']))

    def test_ai_capability_with_other_tech(self):   # 팀이 AI 코딩 도구 능력에 AI 도구가 아닌 기술을 달아도 aiTool이다
        f = self.r.decide('VS Code 확장 활용 경험', [req('AI 코딩 도구', '모두', [('VS Code', 'VS Code')])]).fields
        self.assertEqual((f['status'], f['categories'], f['aiTool'], f['names']), ('mapped', ['A'], True, []))

    # ---- 2차 고침 판정 F1: 정의에 없는 팀 기술 → 예약 이름 칸(줄 글 없음) ----

    def test_unknown_team_tech_example_keeps_kind(self):   # '예시' 줄: 종류 칸은 여전히 없고(kinds=not unresolved) 예약 칸이 능력의 종류를 지닌다
        f = self.r.decide('XyzDB 등 사용 경험', [req('관계형 DB', '예시', [(None, 'XyzDB')])]).fields
        self.assertEqual((f['categories'], f['names'], f['kinds']), (['D'], [nm('정의에 없는 이름', 'rdbms', 'D', 'example')], []))

    def test_unknown_team_tech_cells(self):   # 능력 apply의 카테고리마다 한 칸, 종류가 없는 능력은 other, 같은 칸은 한 번, 관계가 다르면 따로
        u = '정의에 없는 이름'
        d = self.r.decide('XyzA·XyzB·XyzC 경험', [req('백엔드 프레임워크', '모두', [(None, 'XyzA'), (None, 'XyzB')]),
                                               req('백엔드 프레임워크', '모두', [(None, 'XyzC')]),
                                               req('백엔드 프레임워크', '예시', [(None, 'XyzD')])])
        self.assertEqual((d.fields['names'], d.unknown),
                         ([nm(u, 'backend_framework', 'B', 'example'), nm(u, 'backend_framework', 'B', 'all')], 4))
        f = self.r.decide('XyzMQ 기반 메시지 처리', [req('메시지 브로커', '모두', [(None, 'XyzMQ')])]).fields
        self.assertEqual((f['categories'], f['names']), (['B', 'E'], [nm(u, 'mq', 'B', 'all'), nm(u, 'mq', 'E', 'all')]))
        f = self.r.decide('XyzAPI 설계 경험', [req('API 설계', '택1', [(None, 'XyzAPI')])]).fields
        self.assertEqual((f['categories'], f['names']), (['B'], [nm(u, 'other', 'B', 'choose')]))
        f = self.r.decide('XyzPay 결제 연동 경험', [req('외부 플랫폼 연동', '모두', [(None, 'XyzPay')])]).fields
        self.assertEqual((f['categories'], f['names']), (['B'], [nm(u, 'other', 'B', 'all')]))   # 능력의 categories(B·F)가 아니라 apply(B)
        d = self.r.decide('XyzA·XyzB 경험', [req('API 설계', '모두', [(None, 'XyzB')]), req('백엔드 프레임워크', '모두', [(None, 'XyzA')])])
        self.assertEqual(d.fields['names'], [nm(u, 'backend_framework', 'B', 'all'), nm(u, 'other', 'B', 'all')])   # 같은 (이름, 카테고리)는 종류 차례
        d = self.r.decide('Spring 또는 XyzFramework 경험',
                          [req('백엔드 프레임워크', '택1', [('Spring', 'Spring'), (None, 'XyzFramework')])])
        self.assertEqual((d.fields['names'], d.unknown),
                         ([nm('Spring', 'backend_framework', 'B', 'choose'), nm(u, 'backend_framework', 'B', 'choose')], 1))

    def test_unknown_team_tech_needs_capability_codes(self):   # 모르는 능력·'기타'·apply가 빈 능력(categories가 있어도)에는 능력의 예약 칸이 없다. 최종 고침 2: 그래서 묻는다
        for cap, want in (('기타', (True, 'undecided', None, 1)), ('없는 능력', (True, 'undecided', None, 2)),
                          ('MSA', (True, 'excluded', 'none', 1)), ('서버리스·호스팅', (True, 'excluded', 'none', 1))):
            with self.subTest(cap=cap):
                d = self.r.decide('XyzTool 사용 경험', [req(cap, '모두', [(None, 'XyzTool')])])
                self.assertEqual((d.ask, d.fields['status'], d.fields['reason'], d.unknown), want)
                self.assertEqual(d.fields['names'], [])

    # ---- 최종 검토 고침 2: 칸을 둘 수 없는 정의에 없는 팀 기술 → 묻고, 규칙만 쓸 때는 줄의 카테고리마다 예약 칸(「모름」) ----

    def test_unknown_team_tech_without_capability_cell_asks(self):   # '기타'·모르는 능력: 줄 글이 B를 정해도 카테고리 LV 전체가 아니라 「모름」
        u = '정의에 없는 이름'
        for cap, unknown in (('기타', 1), ('없는 능력', 2)):
            with self.subTest(cap=cap):
                self.assertIsNone(self.d.canonical('Laravel'))                   # 전제: 정의에 없는 기술
                d = self.r.decide('Laravel 기반 백엔드 개발 경험', [req(cap, '모두', [(None, 'Laravel')])])
                self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.fields['source'],
                                  d.unknown), (True, 'mapped', ['B'], [nm(u, 'other', 'B', 'all')], 'rule', unknown))

    def test_unknown_team_tech_cells_on_every_final_category(self):   # 칸은 규칙 답의 카테고리마다, 팀 관계로. 아는 이름이 있으면 웹은 그 값을 쓴다(C4 규칙 2)
        u = '정의에 없는 이름'
        d = self.r.decide('XyzMesh·Kubernetes 기반 MSA 경험', [req('MSA', '택1', [(None, 'XyzMesh')])])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['names'], d.fields['source']),
                         (True, ['O'], [nm('Kubernetes', 'container', 'O', 'none'), nm(u, 'other', 'O', 'choose')], 'team'))
        d = self.r.decide('Spring 또는 Laravel 기반 AWS 서버 개발', [req('기타', '택1', [('Spring', 'Spring'), (None, 'Laravel')])])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['names']),
                         (True, ['O', 'B'], [nm('AWS', 'cloud', 'O', 'none'), nm('Spring', 'backend_framework', 'B', 'choose'),
                                             nm(u, 'other', 'O', 'choose'), nm(u, 'other', 'B', 'choose')]))

    def test_unknown_team_tech_with_capability_cell_not_asked(self):   # 능력의 칸을 둘 수 있으면 묻지 않는다(줄기 그대로)
        d = self.r.decide('XyzFramework 기반 백엔드 개발', [req('백엔드 프레임워크', '모두', [(None, 'XyzFramework')])])
        self.assertEqual((d.ask, d.fields['names']), (False, [nm('정의에 없는 이름', 'backend_framework', 'B', 'all')]))

    def test_unknown_team_tech_cell_reaches_llm_answer(self):   # LLM을 쓰면 규칙의 칸은 LLM 카테고리 안의 것만 남고 팀 관계를 지킨다
        u = '정의에 없는 이름'
        rule = self.r.decide('Laravel 기반 백엔드 개발 경험', [req('기타', '택1', [(None, 'Laravel')])])
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'names': ['Laravel'], 'exclude': 'no'}, self.d, rule.fields)
        self.assertEqual((f['categories'], f['names'], f['source'], unk), (['B'], [nm(u, 'other', 'B', 'choose')], 'llm', 1))

    def test_from_llm_fills_categories_without_a_kept_reserved_cell(self):
        unknown = '정의에 없는 이름'
        rule = self.r.decide('XyzAPI 기반 백엔드 개발', [req('기타', '택1', [(None, 'XyzAPI')])])
        self.assertEqual(rule.fields['names'], [nm(unknown, 'other', 'B', 'choose')])
        result = {**EMPTY_LLM, 'categories': ['B', 'F'], 'names': ['XyzAPI'], 'exclude': 'no'}
        f, count = classify.from_llm(result, self.d, rule.fields)
        self.assertEqual((f['categories'], f['names'], count),
                         (['B', 'F'], [nm(unknown, 'other', 'B', 'choose'), nm(unknown, 'other', 'F', 'all')], 1))

    def test_unknown_team_tech_on_screen_line(self):   # 화면 말 줄: 예약 칸(능력 apply B)에 when 줄의 대체 답 F를 더해 묻는다
        d = self.r.decide('XyzAPI 연동 화면 개발', [req('API 설계', '모두', [(None, 'XyzAPI')])])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['names']),
                         (True, ['B', 'F'], [nm('정의에 없는 이름', 'other', 'B', 'all')]))

    def test_reserved_cell_passes_line_record_check(self):   # 예약 칸은 C2 줄 기록 검사(lines.record_problems)를 그대로 지난다
        fields = self.r.decide('XyzDB 등 사용 경험', [req('관계형 DB', '예시', [(None, 'XyzDB')])]).fields
        rec = lines.make_record(lines.line_key('지어낸 줄 하나'), fields, classify.map_version(self.d), '2026-11-29T00:00:00Z')
        self.assertEqual(lines.record_problems(rec), [])

    # ---- 3차 고침 판정 F4: 예약 칸의 apply는 능력이 줄 글로 정한 것(처음 맞는 when 줄이 ask가 아니면 그 줄의 apply) ----

    def test_unknown_team_tech_with_general_security_words(self):   # 보안 일반 when 줄(ask 아님, apply [], qsh)이 맞으면 예약 칸이 없고 excluded/qsh다(부록 A 8번 '보안 일반은 없음', 설계 3장)
        for text, rel, tech in (('XyzSecure 기반 정보보안 운영', '모두', 'XyzSecure'),
                                ('XyzScan 등 웹 보안 취약점 점검 이해', '예시', 'XyzScan'),
                                ('모의해킹 도구(XyzProbe 등) 활용 경험', '예시', 'XyzProbe')):
            with self.subTest(text=text):
                self.assertIsNone(self.d.canonical(tech))                       # 전제: 정의에 없는 기술
                d = self.r.decide(text, [req('보안·인증', rel, [(None, tech)])])
                self.assertEqual((d.ask, d.fields['status'], d.fields['reason'], d.fields['categories'], d.fields['names'],
                                  d.fields['source'], d.unknown), (False, 'excluded', 'qsh', [], [], 'team', 1))

    def test_named_and_unknown_tech_on_general_security_line(self):   # 기술이 정한 요건에서도 보안 일반 줄의 정의에 없는 기술은 칸이 없다. B는 이름(Spring Security)이 정한다
        d = self.r.decide('Spring Security·XyzSecure 기반 시큐어 코딩 경험',
                          [req('보안·인증', '모두', [('Spring Security', 'Spring Security'), (None, 'XyzSecure')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.unknown),
                         (False, 'mapped', ['B'], [nm('Spring Security', 'auth', 'B', 'all')], 1))

    def test_unknown_team_tech_on_auth_line_keeps_cell(self):   # when 줄이 맞지 않는 보안·인증 줄(로그인·인증 뜻)은 그대로 능력의 apply(B)에 예약 칸
        d = self.r.decide('XyzAuth 기반 로그인 구현', [req('보안·인증', '모두', [(None, 'XyzAuth')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.unknown),
                         (False, 'mapped', ['B'], [nm('정의에 없는 이름', 'other', 'B', 'all')], 1))

    def test_unknown_team_tech_uses_non_ask_row_apply(self):   # ask가 아닌 when 줄이 맞으면 예약 칸은 (빈 칸이 아니라) 그 줄의 apply다. 진짜 정의에는 그런 줄이 apply가 빈 보안 일반 줄뿐이라 지어낸 능력 하나를 더해 본다
        cap = {'name': 'Xyz 능력', 'categories': ['O', 'B'], 'apply': ['B'], 'branch': None, 'kind': None, 'qsh': False,
               'aiTool': False, 'words': [], 'when': [{'words': ['xyzrowword'], 'apply': ['O'], 'qsh': False, 'ask': False}]}
        r = classify.Rules(_DefsWithCap(self.d, cap), scanner=self.r.scanner)
        u = '정의에 없는 이름'
        f = r.decide('XyzTool xyzrowword 경험', [req('Xyz 능력', '모두', [(None, 'XyzTool')])]).fields
        self.assertEqual((f['categories'], f['names']), (['O'], [nm(u, 'other', 'O', 'all')]))
        f = r.decide('XyzTool 사용 경험', [req('Xyz 능력', '모두', [(None, 'XyzTool')])]).fields
        self.assertEqual((f['categories'], f['names']), (['B'], [nm(u, 'other', 'B', 'all')]))      # 맞는 줄이 없으면 능력의 apply

    # ---- 2차 고침 판정 F3: 기술이 정한 요건도 능력의 ask when 줄(화면 말)을 본다(부록 A 5·20·48번) ----

    def test_named_screen_line_asks_with_fallback(self):   # 대체 답 = 기술의 답 + when 줄의 답(F, 48번은 external/F도)
        d = self.r.decide('프론트엔드 화면에서 REST API 연동 경험', [req('API 설계', '모두', [('REST API', 'REST API')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.fields['source']),
                         (True, 'mapped', ['B', 'F'], [nm('REST API', 'api', 'B', 'all')], 'team'))
        d = self.r.decide('앱 화면에서 토스페이먼츠 결제 연동 경험', [req('외부 플랫폼 연동', '모두', [('Toss Payments', '토스페이먼츠')])])
        self.assertEqual((d.ask, d.fields['categories'], d.fields['names'], d.fields['branches']),
                         (True, ['B', 'F'], [nm('Toss Payments', 'external_api', 'B', 'all')],
                          [{'branch': 'external', 'category': 'B'}, {'branch': 'external', 'category': 'F'}]))
        d = self.r.decide('Tableau 대시보드 화면 개발', [req('BI·시각화', '모두', [('Tableau', 'Tableau')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names']), (True, 'mapped', ['F'], []))

    def test_named_line_without_ask_row_not_asked(self):   # 화면 말이 없으면 기술이 정한다. ask가 아닌 when 줄(보안 일반)은 기술 요건에서 보지 않는다
        d = self.r.decide('REST API 설계 경험', [req('API 설계', '모두', [('REST API', 'REST API')])])
        self.assertEqual((d.ask, d.fields['categories']), (False, ['B']))
        d = self.r.decide('Spring Security 기반 시큐어 코딩 경험', [req('보안·인증', '모두', [('Spring Security', 'Spring Security')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories']), (False, 'mapped', ['B']))

    def test_from_llm_adds_rule_names_only_when_mapped(self):   # 규칙이 찾은 이름은 확실하다: LLM 몫에 카테고리가 있고 그 이름의 칸이 거기에 닿을 때만 더한다
        rule = self.r.decide('AWS 자격증 보유자 우대', []).fields                 # 규칙의 대체 답: AWS(O)
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['O', 'B'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], f['source']), (['O', 'B'], [nm('AWS', 'cloud', 'O', 'none')], 'llm'))
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], f['source']), (['B'], [], 'llm'))   # 최종 고침 3: LLM이 O를 버리면 AWS도 없다
        f, _ = classify.from_llm({**EMPTY_LLM, 'exclude': 'none'}, self.d, rule)
        self.assertEqual((f['status'], f['reason'], f['names']), ('excluded', 'none', []))
        f, _ = classify.from_llm({**EMPTY_LLM, 'names': ['Unknown X'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['status'], f['reason'], f['names']), ('excluded', 'none', []))   # 'no'여도 LLM 몫이 비면 더하지 않는다
        rule = self.r.decide('MySQL 등 관계형 DB 경험', [req('관계형 DB', '택1', [('MySQL', 'MySQL')])]).fields
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['D'], 'names': ['MySQL'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual(f['names'], [nm('MySQL', 'rdbms', 'D', 'choose')])    # 팀 관계가 LLM의 none보다 앞선다

    def test_from_llm_ai_tool(self):   # aiTool은 A다. ai_tool 종류도 칸 없이 aiTool이다
        f, _ = classify.from_llm({**EMPTY_LLM, 'kinds': ['ai_tool'], 'exclude': 'no'}, self.d)
        self.assertEqual((f['status'], f['categories'], f['aiTool'], f['kinds']), ('mapped', ['A'], True, []))
        f, _ = classify.from_llm({**EMPTY_LLM, 'aiTool': True, 'exclude': 'no'}, self.d)
        self.assertEqual((f['categories'], f['aiTool']), (['A'], True))

    def test_from_llm_drops_what_defs_lack(self):   # CODES 밖 카테고리, 카테고리가 없거나 모르는 종류, 정의에 없는 갈래 짝은 버린다
        res = {**EMPTY_LLM, 'categories': ['Q'], 'kinds': ['other', 'nope'], 'branches': [{'branch': 'llm', 'category': 'B'}],
               'exclude': 'no'}
        f, unk = classify.from_llm(res, self.d)
        self.assertEqual((f['status'], f['reason'], unk), ('excluded', 'none', 0))      # 남는 것이 없으니 none 신호

    def test_from_llm_exclusion_wins_without_categories(self):   # 판정 F2(설계 5.2): exclude가 qsh·none이고 LLM 자신의 카테고리 ∩ CODES가 비면 뺀다
        rule = self.r.decide('AWS 자격증 보유자 우대', []).fields                 # 규칙의 대체 답: AWS(O)
        for extra, reason in (({'names': ['AWS']}, 'none'), ({'kinds': ['rdbms']}, 'none'), ({'aiTool': True}, 'qsh'),
                              ({'branches': [{'branch': 'llm', 'category': 'A'}]}, 'qsh'),
                              ({'categories': ['Q'], 'names': ['AWS']}, 'qsh')):
            with self.subTest(extra=extra):
                f, _ = classify.from_llm({**EMPTY_LLM, **extra, 'exclude': reason}, self.d, rule)
                self.assertEqual((f['status'], f['reason'], f['categories'], f['names'], f['kinds'], f['branches'],
                                  f['aiTool'], f['source']), ('excluded', reason, [], [], [], [], False, 'llm'))
        f, unk = classify.from_llm({**EMPTY_LLM, 'names': ['Unknown X'], 'exclude': 'none'}, self.d)
        self.assertEqual((f['status'], f['reason'], f['names'], unk), ('excluded', 'none', [], 1))   # 빼도 정의에 없는 이름은 센다
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'exclude': 'none'}, self.d, rule)
        self.assertEqual((f['status'], f['categories']), ('mapped', ['B']))   # LLM이 카테고리를 냈으면 뺌보다 카테고리가 앞선다(규칙의 AWS/O는 LLM 카테고리 밖)

    # ---- 최종 검토 고침 3: LLM 답을 쓰면 LLM이 정한다(Task 10 F4 판정). 규칙 칸은 LLM 카테고리에 닿는 것만 ----

    def test_from_llm_can_drop_rule_categories_on_screen_lines(self):   # 화면 말 줄: LLM이 F만 내면 B(REST API 칸)가 돌아오지 않는다
        rule = self.r.decide('프론트엔드 화면에서 REST API 연동 경험', [req('API 설계', '모두', [('REST API', 'REST API')])]).fields
        self.assertEqual((rule['categories'], rule['names']), (['B', 'F'], [nm('REST API', 'api', 'B', 'all')]))   # 전제: 대체 답 B + F
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['F'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['status'], f['categories'], f['names'], f['source']), ('mapped', ['F'], [], 'llm'))
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names']), (['B'], [nm('REST API', 'api', 'B', 'all')]))
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['B', 'F'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names']), (['B', 'F'], [nm('REST API', 'api', 'B', 'all')]))
        rule = self.r.decide('앱 화면에서 토스페이먼츠 결제 연동 경험', [req('외부 플랫폼 연동', '모두', [('Toss Payments', '토스페이먼츠')])]).fields
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['F'], 'branches': [{'branch': 'external', 'category': 'F'}],
                                  'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], f['branches']), (['F'], [], [{'branch': 'external', 'category': 'F'}]))

    def test_from_llm_rule_reserved_cells_follow_llm_categories(self):   # 규칙의 예약 칸도 LLM 카테고리 밖이면 버리고, 그때 LLM이 낸 정의에 없는 이름은 LLM 자신의 칸(other·all)
        u = '정의에 없는 이름'
        rule = self.r.decide('XyzAPI 연동 화면 개발', [req('API 설계', '모두', [(None, 'XyzAPI')])]).fields
        self.assertEqual((rule['categories'], rule['names']), (['B', 'F'], [nm(u, 'other', 'B', 'all')]))   # 전제
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['F'], 'names': ['XyzAPI'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], unk), (['F'], [nm(u, 'other', 'F', 'all')], 1))
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['F'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], unk), (['F'], [], 0))
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'names': ['XyzAPI'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], unk), (['B'], [nm(u, 'other', 'B', 'all')], 1))   # 닿는 규칙 칸(팀 능력의 칸)이 대신한다

    def test_from_llm_kept_name_keeps_its_categories(self):   # 이름의 칸 하나가 닿으면 그 이름을 둔다. 그 이름의 카테고리는 정의대로 다 든다(설계 3장의 엇갈림: Redis → D + B)
        rule = self.r.decide('Redis 캐시 경험', []).fields
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['D'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names']), (['B', 'D'], [nm('Redis', 'nosql', 'B', 'none'), nm('Redis', 'nosql', 'D', 'none')]))
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['F'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names']), (['F'], []))

    def test_from_llm_unknown_name_cell(self):   # 판정 F1: LLM이 낸 정의에 없는 이름은 LLM 자신의 카테고리마다 other·all 칸. 규칙 칸이 능력을 주면 그 칸이다
        u = '정의에 없는 이름'
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['B', 'F'], 'names': ['Unknown X', 'Unknown Y', 'React'],
                                    'exclude': 'no'}, self.d)
        self.assertEqual((f['categories'], f['names'], unk),
                         (['B', 'F'], [nm('React', 'frontend_framework', 'F', 'none'), nm(u, 'other', 'B', 'all'),
                                       nm(u, 'other', 'F', 'all')], 2))
        rule = self.r.decide('XyzDB 자격증 보유자 우대', [req('관계형 DB', '예시', [(None, 'XyzDB')])])
        self.assertEqual((rule.ask, rule.fields['names']), (True, [nm(u, 'rdbms', 'D', 'example')]))   # 자격증 말 + 카테고리 → 묻는 줄
        f, unk = classify.from_llm({**EMPTY_LLM, 'categories': ['D'], 'names': ['XyzDB'], 'exclude': 'no'}, self.d, rule.fields)
        self.assertEqual((f['categories'], f['names'], f['source'], unk), (['D'], [nm(u, 'rdbms', 'D', 'example')], 'llm', 1))

    # ---- 최종 검토 고침 1: 보안 일반 말과 인증 말이 같이 있는 줄(부록 A 8번은 인증 뜻을 B로, 보안 일반을 없음으로 가른다) ----

    AUTH_AND_GENERAL = ('인증/인가 및 웹 보안에 대한 이해', '로그인 인증 기능 개발 및 보안 취약점 점검 경험',
                        '회원 인증 및 개인정보보호 처리 경험')

    def test_auth_line_with_general_security_words_asks(self):   # 팀 능력 보안·인증/능력만이든 팀 자료가 없든 묻고, 대체 답은 B(설계 3장: 다른 카테고리가 같이 있으면 그것으로)
        forms = ('보안·인증', '인가', '사용자 인증', '본인 인증', '인증 기능', '인증 처리', '인증 로직', '인증 및 인가',
                 '토큰 인증', '권한 부여', '권한 분리', '사용자 권한')
        for text in self.AUTH_AND_GENERAL + tuple(f'{form} 및 웹 보안 점검' for form in forms):
            for reqs in ([req('보안·인증', '능력만', [])], []):
                with self.subTest(text=text, team=bool(reqs)):
                    d = self.r.decide(text, reqs)
                    self.assertEqual((d.ask, d.fields['status'], d.fields['reason'], d.fields['categories'], d.fields['names'],
                                      d.fields['source'], d.unknown),
                                     (True, 'mapped', None, ['B'], [], 'team' if reqs else 'rule', 0))

    def test_general_security_words_alone_still_excluded(self):   # 인증 말이 없으면 그대로 묻지 않고 excluded/qsh
        for text in ('웹 보안 취약점 점검 경험', '개인정보보호 정책 수립 경험', 'OWASP 기반 시큐어 코딩 이해'):
            for reqs in ([req('보안·인증', '능력만', [])], []):
                with self.subTest(text=text, team=bool(reqs)):
                    d = self.r.decide(text, reqs)
                    self.assertEqual((d.ask, d.fields['status'], d.fields['reason']), (False, 'excluded', 'qsh'))

    def test_auth_line_with_general_security_words_unknown_tech(self):   # 정의에 없는 팀 기술은 능력의 apply(B)에 예약 칸을 둔다
        d = self.r.decide('XyzAuth 기반 로그인 인증 및 보안 취약점 점검 경험', [req('보안·인증', '모두', [(None, 'XyzAuth')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.unknown),
                         (True, 'mapped', ['B'], [nm('정의에 없는 이름', 'other', 'B', 'all')], 1))

    def test_weak_auth_words_ask_with_excluded_fallback(self):
        probes = ('ISMS 인증 취득', 'ISMS 인증 취득 경험', 'ISMS-P 인증 대응 경험', 'SSL 인증서 관리 및 웹 보안',
                  '접근 권한 관리', '정보 보안 인증 대응', '인증서 갱신 관리')
        for text in probes:
            for reqs in ([req('보안·인증', '능력만', [])], []):
                with self.subTest(text=text, team=bool(reqs)):
                    d = self.r.decide(text, reqs)
                    self.assertEqual((d.ask, d.fields['status'], d.fields['reason'], d.fields['categories'], d.fields['names']),
                                     (True, 'excluded', 'qsh', [], []))

    def test_weak_auth_words_do_not_reserve_backend_for_unknown_team_tech(self):
        d = self.r.decide('XyzCert 인증서 관리 및 AWS 운영', [req('보안·인증', '모두', [(None, 'XyzCert')])])
        self.assertEqual((d.ask, d.fields['status'], d.fields['categories'], d.fields['names'], d.unknown),
                         (True, 'mapped', ['O'], [nm('AWS', 'cloud', 'O', 'none')], 1))

    def test_map_version_order(self):   # 정의 판이 앞, 규칙 판이 뒤(두 판 글이 같아도 차례를 가린다)
        self.assertEqual(classify.map_version(types.SimpleNamespace(dict_version='2026-11-28.99')), '2026-11-28.99/2026-11-29.4')


if __name__ == '__main__':
    unittest.main()

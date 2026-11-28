"""classify.py(규칙으로 공고 줄 분류) 시험.

- 진짜 정의(defs/techs.json)를 setUpClass에서 한 번 읽는다(defs.load()).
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
from classify import Decision  # noqa: E402


def req(cap, rel, techs):
    return {'capabilityName': cap, 'relation': rel, 'otherName': '',
            'techs': [{'techName': a, 'writtenName': b} for a, b in techs]}


def nm(n, k, c, r):
    return {'name': n, 'kind': k, 'category': c, 'relation': r}


EMPTY_LLM = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}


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

    def test_unknown_team_tech(self):
        d = self.r.decide('XyzFramework 경험', [req('백엔드 프레임워크', '모두', [(None, 'XyzFramework')])])
        self.assertEqual((d.fields['categories'], d.fields['kinds'], d.unknown), (['B'], [], 1))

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

    def test_from_llm(self):
        res = {'categories': ['B'], 'names': ['spring boot', 'Unknown X'], 'kinds': ['rdbms'],
               'branches': [{'branch': 'external', 'category': 'F'}], 'aiTool': False, 'exclude': 'no'}
        f, unk = classify.from_llm(res, self.d)
        self.assertEqual((f['categories'], f['names'], f['kinds'], f['branches'], f['source'], unk),
            (['B', 'D', 'F'], [nm('Spring Boot', 'backend_framework', 'B', 'none')], [{'kind': 'rdbms', 'category': 'D'}],
             [{'branch': 'external', 'category': 'F'}], 'llm', 1))
        empty = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}
        self.assertEqual(classify.from_llm({**empty, 'exclude': 'qsh'}, self.d)[0]['reason'], 'qsh')
        self.assertEqual(classify.from_llm({**empty, 'exclude': 'no'}, self.d)[0]['reason'], 'none')

    def test_map_version(self): self.assertEqual(classify.map_version(self.d), self.d.dict_version + '/2026-11-28.1')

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
        a = classify.Parts(categories={'B'}, names={'MySQL': 'all', 'Redis': 'choose'}, kinds={('rdbms', 'D')})
        b = classify.Parts(categories={'F'}, names={'MySQL': 'example', 'Redis': 'all'}, branches={('external', 'F')},
                           ai=True, none=True)
        c = a.merge(b)
        self.assertEqual((c.categories, c.names, c.kinds, c.branches, c.ai, c.qsh, c.none),
                         ({'B', 'F'}, {'MySQL': 'example', 'Redis': 'choose'}, {('rdbms', 'D')}, {('external', 'F')},
                          True, False, True))
        self.assertEqual((a.categories, a.names, a.branches, b.categories, b.names),
                         ({'B'}, {'MySQL': 'all', 'Redis': 'choose'}, set(), {'F'}, {'MySQL': 'example', 'Redis': 'all'}))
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

    def test_from_llm_adds_rule_names_only_when_mapped(self):   # 규칙이 찾은 이름은 확실하다: LLM 몫에 카테고리가 있을 때만 더한다
        rule = self.r.decide('AWS 자격증 보유자 우대', []).fields                 # 규칙의 대체 답: AWS(O)
        f, _ = classify.from_llm({**EMPTY_LLM, 'categories': ['B'], 'exclude': 'no'}, self.d, rule)
        self.assertEqual((f['categories'], f['names'], f['source']), (['O', 'B'], [nm('AWS', 'cloud', 'O', 'none')], 'llm'))
        f, _ = classify.from_llm({**EMPTY_LLM, 'exclude': 'none'}, self.d, rule)
        self.assertEqual((f['status'], f['reason'], f['names']), ('excluded', 'none', []))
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

    def test_map_version_order(self):   # 정의 판이 앞, 규칙 판이 뒤(지금은 두 판 글이 같아 test_map_version은 차례를 못 가린다)
        self.assertEqual(classify.map_version(types.SimpleNamespace(dict_version='2026-11-28.99')), '2026-11-28.99/2026-11-28.1')


if __name__ == '__main__':
    unittest.main()

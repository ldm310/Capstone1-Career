"""linescan.py(공고 줄 글 훑기) 시험.

- 진짜 정의(defs/techs.json)를 setUpClass에서 한 번 읽는다(defs.load()).
- 줄 글은 모두 지어낸 것이다. 공고 글은 쓰지 않는다. 네트워크는 쓰지 않는다.
- 전각 글자(U+FF21 등)는 날 글자 금지 목록(공백 종류·폭 없는 글자)에 들지 않는다.
"""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import defs  # noqa: E402
import linescan  # noqa: E402
from linescan import Found  # noqa: E402


def n(text):
    """그 줄에서 찾은 이름(정규 이름, 처음 나온 차례)."""
    return ScanTest.s.scan(text).names


def found_effect(found, effect):
    """Defs.phrases()의 효과 하나가 scan 결과에 있는가."""
    what = effect[0]
    if what == 'name':
        return effect[1] in found.names
    if what == 'kind':
        return effect[1] in found.kinds
    if what == 'branch':
        return effect[1:] in found.branches
    if what == 'cap':
        return effect[1] in found.caps
    return getattr(found, what)          # qsh·none·conflict


class ScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()
        cls.s = linescan.Scanner(cls.d)

    def test_java_vs_javascript(self):
        self.assertEqual(n('Java/JavaScript 개발'), ['Java', 'JavaScript'])
        self.assertEqual(n('자바스크립트와 자바'), ['JavaScript', 'Java'])
        self.assertEqual(n('Java Script 경험'), ['JavaScript'])

    def test_c_family(self):
        self.assertEqual(n('C/C++ 및 C# 경험'), ['C', 'C++', 'C#']); self.assertEqual(n('Objective-C 앱'), ['Objective-C'])
        self.assertEqual(n('B2C 서비스'), []); self.assertEqual(n('C언어 경험'), ['C'])

    def test_go_and_r_case(self):
        self.assertEqual(n('Go 언어 개발'), ['Go']); self.assertEqual(n('go to market 전략'), [])
        self.assertEqual(n('Golang 서버'), ['Go']); self.assertEqual(n('Google 서비스'), [])
        self.assertEqual(n('R&D 경험'), []); self.assertEqual(n('R 언어 통계'), ['R'])

    def test_version_suffix(self):
        self.assertEqual(n('Python3, Vue3 개발'), ['Python', 'Vue'])

    def test_react_and_spring(self):
        self.assertEqual(n('Reactive 프로그래밍'), [])                     # 오탐 고침
        self.assertEqual(n('React.js와 React Native'), ['React', 'React Native'])
        self.assertEqual(n('리액트 네이티브 앱'), ['React Native'])
        self.assertEqual(n('Spring, Spring Boot, Spring Security'), ['Spring', 'Spring Boot', 'Spring Security'])
        self.assertEqual(n('스프링부트를 이용한 개발'), ['Spring Boot']); self.assertEqual(n('Spring   Boot'), ['Spring Boot'])

    def test_cursor_node_lambda_render_fixes(self):
        self.assertEqual(self.s.scan('커서 기반 페이지네이션'), Found([], [], [], [], False, False, False))
        self.assertEqual(n('cursor 기반 페이징'), [])
        f = self.s.scan('Cursor, Copilot 등 AI 코딩 도구 활용')
        self.assertEqual((f.names, f.kinds), (['Cursor', 'GitHub Copilot'], ['ai_tool']))
        self.assertEqual(n('쿠버네티스 노드 관리'), ['Kubernetes']); self.assertEqual(n('Java 8 Lambda와 Stream'), ['Java'])
        f = self.s.scan('AWS Lambda 기반 서버리스'); self.assertEqual((f.names, f.kinds), (['Lambda'], ['serverless']))
        self.assertEqual(n('React 컴포넌트 render 최적화'), ['React'])       # 'Render'는 noScan
        self.assertEqual(n('Render.com, Heroku 배포'), ['Render', 'Heroku'])

    def test_firebase_and_hosting(self):   # R30: 긴 이름이 먼저 맞음
        self.assertEqual(n('Firebase Hosting과 Firebase 인증'), ['Firebase Hosting', 'Firebase'])

    def test_model_names_are_not_names(self):
        f = self.s.scan('GPT-4, Claude 등 LLM 활용'); self.assertEqual((f.names, f.branches), ([], [('llm', 'A')]))
        self.assertEqual(n('OpenAI API 연동'), ['OpenAI'])

    def test_sql_family(self):
        f = self.s.scan('NoSQL(MongoDB, Redis) 경험'); self.assertEqual((f.names, f.kinds), (['MongoDB', 'Redis'], ['nosql']))
        f = self.s.scan('MySQL 등 관계형 DB'); self.assertEqual((f.names, f.kinds), (['MySQL'], ['rdbms']))
        self.assertEqual(n('PL/SQL 작성'), ['SQL'])
        f = self.s.scan('SQLD 자격증'); self.assertEqual((f.names, f.conflict), ([], True))

    def test_fullwidth(self): self.assertEqual(n('ＪＡＶＡ 개발'), ['Java'])

    def test_exclusion_signals(self):
        self.assertTrue(self.s.scan('TDD 기반 테스트 코드 작성').qsh); self.assertTrue(self.s.scan('관련 분야 경력 3년 이상').none)
        f = self.s.scan('AWS 자격증 보유'); self.assertEqual((f.names, f.conflict), (['AWS'], True))

    def test_branches_and_caps(self):
        self.assertEqual(self.s.scan('비동기 처리 시스템').branches, [('async', 'B')])
        self.assertEqual(self.s.scan('데이터 레이크 구축').branches, [('dataplatform', 'E')])
        self.assertEqual(self.s.scan('지도 API 연동').branches, [('external', 'F')])
        f = self.s.scan('외부 API 연동'); self.assertEqual((f.branches, f.caps), ([('external', 'B')], ['외부 플랫폼 연동']))
        self.assertEqual(self.s.scan('백엔드 개발 경험').caps, ['백엔드 개발'])
        self.assertEqual(self.s.scan('Backend 개발').caps, ['백엔드 개발'])
        self.assertEqual(self.s.scan('형상 관리 경험').caps, ['버전 관리'])

    def test_any_of(self):
        self.assertTrue(self.s.any_of(['화면', 'UI'], 'UI 화면에서 API 연동')); self.assertFalse(self.s.any_of(['화면'], 'API 설계'))

    def test_phrase_pattern_shapes(self):
        self.assertEqual(linescan.phrase_pattern('Go', True), r'(?-i:(?<![A-Za-z0-9_&-])Go(?![A-Za-z0-9_#+&-]))')
        self.assertEqual(linescan.phrase_pattern('스프링 부트', False), r'(?:스프링\s*부트)')

    # ---- 아래는 계획 A5 Step 1 밖의 시험: Task 9 사전 판정('판정:'. 정의 파일이 가진 훑기 위험 넷과 갈래 차례)과 훑기 규칙 ----

    def test_two_passes(self):   # 능력 말('비동기 처리')을 따로 훑으므로 그 안의 갈래 말('비동기')이 가려지지 않는다
        f = self.s.scan('비동기 처리 시스템')
        self.assertEqual((f.branches, f.caps), ([('async', 'B')], ['이벤트 기반 아키텍처']))

    def test_cap_inside_first_pass_word_dropped(self):   # 고침 1 판정: 첫째 훑기 말의 자리 안에 다 든 능력 말은 버린다(부록 A 46번: 벡터 DB는 A만)
        f = self.s.scan('벡터 DB 구축 경험')
        self.assertEqual((f.names, f.kinds, f.caps), ([], ['vector_db'], []))
        for text in ('벡터DB 구축', 'Vector DB 활용', '벡터 데이터베이스 운영'):
            with self.subTest(text=text):
                self.assertEqual(self.s.scan(text).caps, [])
        f = self.s.scan('모델 모니터링 경험')                  # 갈래 말 안의 '모니터링'
        self.assertEqual((f.branches, f.caps), ([('mlops', 'A')], []))
        f = self.s.scan('벡터 DB와 DB 운영 경험')              # 맞은 자리마다 본다: 밖의 'DB'는 센다
        self.assertEqual((f.kinds, f.caps), (['vector_db'], ['데이터베이스']))

    def test_cap_containing_first_pass_word_kept(self):   # 고침 1 판정: 첫째 훑기 말을 품은 더 긴 능력 말은 센다
        f = self.s.scan('SQL 튜닝 경험')                       # 이름을 품음
        self.assertEqual((f.names, f.caps), (['SQL'], ['DB 설계·튜닝']))
        f = self.s.scan('NoSQL DB 사용')                       # 종류를 품음
        self.assertEqual((f.kinds, f.caps), (['nosql'], ['NoSQL DB']))
        f = self.s.scan('REST API 개발')                       # 'API 개발'은 'REST API'에 걸칠 뿐 다 들지 않으므로 센다
        self.assertEqual((f.names, f.caps), (['REST API'], ['API 설계']))

    def test_cap_inside_exclusion_word_dropped(self):   # 고침 1 판정: 뺄 말도 첫째 훑기 말이다. 진짜 정의에는 이 겹침이 없어 지어낸 정의로 본다
        fake = types.SimpleNamespace(phrases=lambda: [('문서 작성 능력', False, ('none',)), ('문서', False, ('cap', '문서화'))])
        f = linescan.Scanner(fake).scan('기술 문서 작성 능력')
        self.assertEqual((f.caps, f.none), ([], True))

    def test_no_cap_inside_any_first_pass_word(self):   # 고침 1 판정을 정의 파일 전체에: 첫째 훑기 말 하나뿐인 글(빈칸을 지운 꼴도)에는 능력이 없다
        for word, _, effect in self.d.phrases():
            if effect[0] != 'cap':
                for text in sorted({word, word.replace(' ', '')}):
                    with self.subTest(text=text, effect=effect):
                        self.assertEqual(self.s.scan(text).caps, [])

    def test_first_seen_and_deduplicated(self):   # 판정: 갈래도 이름·종류·능력처럼 처음 나온 차례이고 겹치지 않는다
        self.assertEqual(n('자바와 Kotlin, JAVA'), ['Java', 'Kotlin'])
        self.assertEqual(self.s.scan('NoSQL·RDBMS·NoSQL').kinds, ['nosql', 'rdbms'])
        self.assertEqual(self.s.scan('배치 작업, 비동기 처리, 배치 서버').branches, [('batch', 'B'), ('async', 'B')])
        self.assertEqual(self.s.scan('API 설계와 백엔드 개발, API 설계').caps, ['API 설계', '백엔드 개발'])

    def test_long_word_edges(self):   # 긴 말: 뒤의 판 숫자·'-'·'.'는 열어 두고, 붙은 영문은 막는다
        self.assertEqual(n('Java8, docker-compose, Express.js'), ['Java', 'Docker', 'Express'])
        self.assertEqual(n('Springfield, Rusty'), [])

    def test_shell_syllables_not_inside_words(self):   # 판정: 한 음절 한글 별칭 '쉘'·'셸'
        self.assertEqual(n('리눅스 쉘 사용'), ['Linux', 'Shell']); self.assertEqual(n('쉘을 다루는 능력'), ['Shell'])
        self.assertEqual(n('셸스크립트 작성'), ['Shell']); self.assertEqual(n('쉘명령어 작성'), ['Shell'])
        for text in ('미쉘린 가이드', '에그쉘 색상', '미셸 님'):
            with self.subTest(text=text):
                self.assertEqual(n(text), [])

    def test_exposed_not_inside_words(self):   # 판정: 흔한 영어 낱말 'Exposed'(Kotlin ORM)
        self.assertEqual(n('Kotlin Exposed 사용'), ['Kotlin', 'Exposed'])
        for text in ('unexposed 필드', 'Overexposed 사진', 'is_exposed 값', 'Exposedness 점수'):
            with self.subTest(text=text):
                self.assertEqual(n(text), [])

    def test_elk_not_inside_words(self):   # 판정: 짧은 낱말 'ELK'(Elasticsearch 별칭)
        self.assertEqual(n('ELK 스택 구축'), ['Elasticsearch'])
        for text in ('Welkin 서비스', 'ELKO 장비', 'elk_index 이름'):
            with self.subTest(text=text):
                self.assertEqual(n(text), [])

    def test_dotnet_not_inside_words(self):   # 판정: 짧은 낱말 '.NET'(C# 별칭). 앞은 열어 둔다(ASP.NET도 .NET이다)
        self.assertEqual(n('.NET 개발'), ['C#']); self.assertEqual(n('ASP.NET Core 경험'), ['C#'])
        for text in ('.NETWORK 장비', 'a.network 주소'):
            with self.subTest(text=text):
                self.assertEqual(n(text), [])

    def test_any_of_rules(self):   # scan과 같은 꼴: 짧은 말은 대소문자·넓은 경계를 쓴다. 말이 없으면 아무것도 맞지 않는다
        self.assertFalse(self.s.any_of(['UI'], 'GUI 도구')); self.assertFalse(self.s.any_of(['UI'], 'ui 화면'))
        self.assertTrue(self.s.any_of(('프론트엔드',), '프론트엔드와 연동')); self.assertFalse(self.s.any_of([], 'UI 화면'))

    def test_every_word_finds_itself(self):   # 차례·경계·NFKC 때문에 찾을 수 없는 말이 없다(빈칸을 지운 꼴도)
        for word, _, effect in self.d.phrases():
            for text in sorted({word, word.replace(' ', '')}):
                with self.subTest(text=text, effect=effect):
                    self.assertTrue(found_effect(self.s.scan(text), effect))
        for cap in self.d.capabilities.values():
            for row in cap['when']:
                for word in row['words']:
                    with self.subTest(when=word):
                        self.assertTrue(self.s.any_of(row['words'], word))


if __name__ == '__main__':
    unittest.main()

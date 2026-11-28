"""defs.py(정의 파일 읽기) 시험.

- 합성 정의(minimal)만 쓴다. 진짜 defs/techs.json은 A3·A4 시험(test_defs_build.py)이 본다.
- 정의 파일은 시험마다 새 임시 폴더에 쓴다. 네트워크는 쓰지 않는다.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import defs  # noqa: E402

PREFIX = '정의 파일이 맞지 않습니다: '
# 갈래 12줄(이름, 카테고리, 말). external은 B 줄이 먼저다.
BRANCH_WORDS = [('async', 'B', '비동기'), ('realtime', 'B', '실시간 통신'), ('batch', 'B', '배치 작업'),
                ('external', 'B', '외부 API'), ('external', 'F', '지도 API'), ('dataplatform', 'E', '데이터 레이크'),
                ('mobile', 'F', '모바일 앱'), ('ml', 'A', '머신러닝'), ('llm', 'A', 'LLM'),
                ('finetune_serving', 'A', '파인튜닝'), ('mlops', 'A', 'MLOps'), ('vision', 'A', '컴퓨터 비전')]


def _tech(name, kind, categories, aliases=(), detectable=False, imports=(), configs=(), case=()):
    return {'name': name, 'aliases': list(aliases), 'kind': kind, 'categories': list(categories),
            'detect': {'deps': [], 'imports': list(imports), 'files': [], 'configs': list(configs)},
            'detectable': detectable, 'qsh': False, 'noScan': [], 'caseSensitive': list(case)}


def _cap(name, words=(), when=()):
    """A3의 능력 줄 꼴. categories·apply는 [B]."""
    return {'name': name, 'categories': ['B'], 'apply': ['B'], 'branch': None, 'kind': None, 'qsh': False,
            'aiTool': False, 'when': list(when), 'words': list(words)}


def minimal():
    """검사를 지나는 합성 정의: 기술 5개, 종류 5개, 갈래 12줄, 능력 2줄, 뺄 말 3개."""
    return {
        'dictVersion': '2026-11-28.1',
        'techs': [
            _tech('Java', 'language', ['L'], detectable=True),
            _tech('Go', 'language', ['L'], aliases=['Golang'], detectable=True),
            _tech('Spring Boot', 'backend_framework', ['B'], aliases=['SpringBoot', '스프링 부트'], detectable=True,
                  imports=['java:org.springframework.boot']),
            _tech('MySQL', 'rdbms', ['D'], configs=['jdbc:mysql:']),
            _tech('Cursor', 'ai_tool', ['A'], case=['Cursor']),
        ],
        'kinds': [
            {'name': 'language', 'words': [], 'members': ['Go', 'Java'], 'categories': ['L']},
            {'name': 'backend_framework', 'words': ['백엔드 프레임워크'], 'members': ['Spring Boot'], 'categories': ['B']},
            {'name': 'rdbms', 'words': ['RDBMS'], 'members': ['MySQL'], 'categories': ['D']},
            {'name': 'ai_tool', 'words': ['AI 코딩 도구'], 'members': ['Cursor'], 'categories': ['A']},
            {'name': 'other', 'words': [], 'members': [], 'categories': []},
        ],
        'branches': [{'name': n, 'category': c, 'words': [w], 'evidence': '합성'} for n, c, w in BRANCH_WORDS],
        'capabilities': [
            _cap('백엔드 개발', words=['백엔드 개발']),
            _cap('보안·인증', when=[{'words': ['시큐어 코딩'], 'apply': [], 'qsh': True, 'ask': False}]),
        ],
        'exclusions': {'qsh_words': ['TDD'], 'none_words': ['경력'], 'conflict_words': ['자격증']},
    }


def tech(m, name):
    return next(t for t in m['techs'] if t['name'] == name)


def kind(m, name):
    return next(k for k in m['kinds'] if k['name'] == name)


def branch(m, name, category):
    return next(b for b in m['branches'] if (b['name'], b['category']) == (name, category))


def cap(m, name):
    return next(c for c in m['capabilities'] if c['name'] == name)


def mysql_detect(**kw):
    """MySQL의 detect 칸을 바꾸는 함수."""
    return lambda m: tech(m, 'MySQL')['detect'].update(kw)


def mysql_as_qsh(m):
    """MySQL을 Q·S·H 기술(categories 없음, kind other)로 바꾼다."""
    tech(m, 'MySQL').update(qsh=True, categories=[], kind='other')
    kind(m, 'rdbms')['members'] = []
    kind(m, 'other')['members'] = ['MySQL']


# 검사마다 (문제 글에 든 낱말, minimal을 고치는 함수). 앞 19줄은 계획의 경우이고, 뒤는 이 시험이 더 보는 꼴이다.
REJECT = [
    ('dictVersion', lambda m: m.update(dictVersion='2026-11-28')),                                  # 검사 1
    ('techs[Java]', lambda m: m['techs'].append(copy.deepcopy(tech(m, 'Java')))),                    # 검사 2
    ('.categories', lambda m: tech(m, 'Java').update(categories=['Q'])),                             # 검사 3
    ('.kind', lambda m: tech(m, 'Java').update(kind='nope')),                                        # 검사 4
    ('.detect', mysql_detect(imports=['foo:x'])),                                                    # 검사 5
    ('.detect', mysql_detect(deps=['java:x'])),
    ('.detect', mysql_detect(deps=['maven:com.mysql'])),
    ('.detect', mysql_detect(deps=['pypi:Py_JWT'])),
    ('.detect', mysql_detect(files=['/Dockerfile'])),
    ('.detect', mysql_detect(configs=['JDBC:mysql:'])),
    ('.detectable', lambda m: tech(m, 'MySQL').update(detectable=True, categories=[])),             # 검사 6
    ('.detectable', lambda m: tech(m, 'Cursor').update(detectable=True)),
    ('kinds[rdbms]', lambda m: kind(m, 'rdbms').update(members=[])),                                 # 검사 7
    ('branches', lambda m: m['branches'].remove(branch(m, 'vision', 'A'))),                         # 검사 8
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(branch='nope')),            # 검사 9
    ('exclusions', lambda m: m['exclusions'].pop('conflict_words')),                                 # 검사 10
    ('.noScan', lambda m: tech(m, 'Java').update(noScan=['X'])),                                     # 검사 11
    ('이름 겹침', lambda m: tech(m, 'Go')['aliases'].append('java')),                                # 검사 12
    ('말 겹침', lambda m: branch(m, 'async', 'B')['words'].append('TDD')),                           # 검사 13
    # 그 밖의 꼴
    ('dictVersion', lambda m: m.update(dictVersion='2026-11-28.1\n')),          # 끝 줄바꿈('$'가 지나보냄)
    ('dictVersion', lambda m: m.update(dictVersion='2026-11-28.\U0000ff11')),   # 전각 숫자(ASCII 숫자만)
    ('source', lambda m: m.update(source=[])),
    ('techs[Java]', lambda m: tech(m, 'Java').update(text='Java 개발')),        # 칸이 남음
    ('techs[Java]', lambda m: tech(m, 'Java').pop('qsh')),                      # 칸이 모자람
    ('techs[Java]', lambda m: tech(m, 'Java').update(qsh='no')),
    ('techs[#0]', lambda m: tech(m, 'Java').update(name='  ')),                 # 공백만 있는 이름은 이름이 아님
    ('.categories', lambda m: tech(m, 'Java').update(categories=['L', 'L'])),
    ('.detect', mysql_detect(deps=[''])),
    ('.detect', mysql_detect(deps=['npm:*'])),                                  # '*'는 접두사 표시일 뿐이다
    ('.detect', mysql_detect(imports=['py:'])),
    ('.detect', mysql_detect(deps=['maven:com.mysql:mysql-connector-j:8.3.0'])),
    ('.detect', mysql_detect(deps=['maven:com.mysql:mysql-*'])),                # maven의 '*'는 <group>:*뿐
    ('.detect', mysql_detect(deps=['maven:com.*:mysql-connector-j'])),
    ('.detect', mysql_detect(deps=['maven:com.mysql:'])),
    ('.detect', mysql_detect(deps=['maven::mysql-connector-j'])),
    ('.detect', mysql_detect(deps=['pypi:PyMySQL'])),                           # PEP 503: 소문자
    ('.detect', mysql_detect(deps=['pypi:mysql--connector'])),                  # PEP 503: -_. 묶음은 - 하나
    ('.detect', lambda m: tech(m, 'MySQL')['detect'].pop('files')),
    ('.detect', lambda m: tech(m, 'MySQL')['detect'].update(text=[])),
    ('.detectable', lambda m: tech(m, 'Spring Boot').update(detectable='yes')),
    ('kinds[other]', lambda m: m['kinds'].append(copy.deepcopy(kind(m, 'other')))),
    ('kinds[rdbms]', lambda m: kind(m, 'rdbms').update(categories=['Q'])),
    ('kinds[rdbms]', lambda m: kind(m, 'rdbms').update(words=[''])),
    ('kinds[language]', lambda m: kind(m, 'language').update(members=['Java', 'Go'])),   # 정렬이 아님
    ('branches', lambda m: m['branches'].append(copy.deepcopy(branch(m, 'async', 'B')))),
    ('branches', lambda m: m['branches'].append({'name': 'nope', 'category': 'B', 'words': ['없는 갈래'],
                                                 'evidence': '합성'})),
    ('branches', lambda m: branch(m, 'async', 'B').update(evidence='')),
    ('branches', lambda m: branch(m, 'async', 'B').update(words=[])),
    ('branches', lambda m: branch(m, 'async', 'B').update(category='Q')),
    ('capabilities[백엔드 개발]', lambda m: m['capabilities'].append(copy.deepcopy(cap(m, '백엔드 개발')))),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(categories=['Q'])),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(apply=['Q'])),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(qsh='no')),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(kind='nope')),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').pop('branch')),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').pop('aiTool')),
    ('capabilities[백엔드 개발]', lambda m: cap(m, '백엔드 개발').update(words=[''])),
    ('capabilities[보안·인증]', lambda m: cap(m, '보안·인증')['when'][0].update(words=[])),
    ('capabilities[보안·인증]', lambda m: cap(m, '보안·인증')['when'][0].update(ask='no')),
    ('capabilities[보안·인증]', lambda m: cap(m, '보안·인증')['when'][0].update(qsh='yes')),
    ('capabilities[보안·인증]', lambda m: cap(m, '보안·인증')['when'][0].update(apply=['Q'])),
    ('exclusions', lambda m: m['exclusions'].update(none_words=[''])),
    ('.caseSensitive', lambda m: tech(m, 'Java').update(caseSensitive=['X'])),
    ('이름 겹침', lambda m: tech(m, 'Java').update(aliases=['golang'], noScan=['golang'])),   # noScan 글도 본다
    ('말 겹침', lambda m: branch(m, 'async', 'B')['words'].append('스프링부트')),             # 빈칸을 지우고 비교
    ('말 겹침', lambda m: cap(m, '보안·인증').update(words=['RDBMS'])),                       # 능력 말과 첫째 훑기 말
    ('말 겹침', lambda m: cap(m, '보안·인증').update(words=['백엔드 개발'])),                 # 능력 말끼리
    ('말 겹침', lambda m: kind(m, 'other').update(words=['Go'])),                            # 짧은 말이 글 그대로 같음
    ('말 겹침', lambda m: kind(m, 'other').update(words=['cursor'])),                        # 긴 말은 대소문자 무시
    ('말 겹침', lambda m: branch(m, 'external', 'B')['words'].append('지도 API')),           # 한 갈래의 두 줄도 다른 주인
]

# 이상한 꼴: validate가 예외 없이 문제를 내고, load는 DefsError만 낸다.
ODD = [
    lambda m: m.pop('techs'), lambda m: m.update(techs='x'), lambda m: m.update(techs=['x', None, 3]),
    lambda m: m.update(techs={'Java': {}}),
    lambda m: tech(m, 'Java').update(name=1), lambda m: tech(m, 'Java').update(name=['Java']),
    lambda m: tech(m, 'Java').update(name='  '),
    lambda m: tech(m, 'Java').update(aliases='Golang'), lambda m: tech(m, 'Java').update(aliases=[['a'], None]),
    lambda m: tech(m, 'Java').update(categories=[['L']]), lambda m: tech(m, 'Java').update(categories='L'),
    lambda m: tech(m, 'Java').update(kind=['language']), lambda m: tech(m, 'Java').update(kind={'a': 1}),
    lambda m: tech(m, 'Java').update(detect=None),
    lambda m: tech(m, 'Java').update(detect={'deps': 'npm:x', 'imports': [1], 'files': [None], 'configs': [{}]}),
    lambda m: tech(m, 'Java').update(noScan=[{}]), lambda m: tech(m, 'Java').update(caseSensitive='Java'),
    lambda m: tech(m, 'Java').update({1: 'x'}),
    lambda m: m.pop('kinds'), lambda m: m.update(kinds='x'), lambda m: m.update(kinds=[None, 'x']),
    lambda m: kind(m, 'language').update(members='Go'), lambda m: kind(m, 'language').update(members=[['Go']]),
    lambda m: kind(m, 'language').update(words=[1]), lambda m: kind(m, 'language').update(name=['language']),
    lambda m: m.pop('branches'), lambda m: m.update(branches=None), lambda m: m.update(branches=[None]),
    lambda m: m['branches'][0].update(category=['B']), lambda m: m['branches'][0].update(name={'a': 1}),
    lambda m: m['branches'][0].update(words='x'),
    lambda m: m.pop('capabilities'), lambda m: m.update(capabilities='x'), lambda m: m.update(capabilities=[None]),
    lambda m: cap(m, '백엔드 개발').update(branch=['async']), lambda m: cap(m, '백엔드 개발').update(kind={'x': 1}),
    lambda m: cap(m, '백엔드 개발').update(when=['x']),
    lambda m: cap(m, '백엔드 개발').update(when=[{'words': 'x', 'apply': 'B', 'qsh': 1, 'ask': None}]),
    lambda m: cap(m, '백엔드 개발').update(words=[None]), lambda m: cap(m, '백엔드 개발').update(categories=[[]]),
    lambda m: m.pop('exclusions'), lambda m: m.update(exclusions=[]),
    lambda m: m['exclusions'].update(qsh_words=[None]), lambda m: m['exclusions'].update(qsh_words='TDD'),
    lambda m: m.update(source='x'), lambda m: m.update(dictVersion=20261128), lambda m: m.pop('dictVersion'),
]


class DefsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lv-defs-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.d = defs.load(self.write(minimal()))

    def write(self, data):
        path = os.path.join(self.tmp, 'techs.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        return path

    def test_minimal_is_valid(self):
        self.assertEqual(defs.validate(minimal()), [])
        d = defs.load(self.write(minimal()))
        self.assertEqual(d.dict_version, '2026-11-28.1')

    def test_load_default_path(self):   # load()와 load(None)은 부를 때의 DEFAULT_PATH를 읽는다
        self.assertTrue(os.path.isabs(defs.DEFAULT_PATH))
        self.assertEqual(os.path.realpath(defs.DEFAULT_PATH), os.path.join(SERVICE, 'defs', 'techs.json'))
        with mock.patch.object(defs, 'DEFAULT_PATH', self.write(minimal())):
            self.assertEqual((defs.load().dict_version, defs.load(None).dict_version), ('2026-11-28.1', '2026-11-28.1'))

    def test_norm(self):
        self.assertEqual(defs.norm('  Spring \t\n Boot '), 'spring boot')
        self.assertEqual(defs.norm(unicodedata.normalize('NFD', '스프링 부트')), '스프링 부트')   # NFC로 모음
        self.assertEqual(defs.norm('Straße'), 'strasse')                                        # lower가 아니라 casefold

    def test_is_case_sensitive(self):
        for p in ('C', 'R', 'Go', 'JS', 'C#', 'MQ', 'DW', 'DB', 'k6'):
            self.assertTrue(defs.is_case_sensitive(p), p)
        for p in ('Java', 'LLM', '자바', '경력', 'Cursor'):    # 3자 이상이거나 ASCII 글자가 없음
            self.assertFalse(defs.is_case_sensitive(p), p)
        self.assertTrue(defs.is_case_sensitive('Cursor', ['Cursor']))
        self.assertFalse(defs.is_case_sensitive('cursor', ['Cursor']))

    def test_canonical(self):
        for s in ('spring  boot', '스프링 부트', 'SpringBoot', 'Spring Boot', ' Spring\tBoot\n',
                  unicodedata.normalize('NFD', '스프링 부트')):
            self.assertEqual(self.d.canonical(s), 'Spring Boot', ascii(s))
        self.assertEqual(self.d.canonical('golang'), 'Go')
        self.assertIsNone(self.d.canonical('Nope'))
        self.assertIsNone(self.d.canonical(''))
        self.assertIsNone(self.d.canonical(' \t'))
        self.assertIsNone(self.d.canonical('Spring'))

    def test_no_scan_is_found_but_not_scanned(self):
        m = minimal()
        tech(m, 'Spring Boot')['noScan'] = ['SpringBoot']
        d = defs.load(self.write(m))
        self.assertEqual(d.canonical('springboot'), 'Spring Boot')
        self.assertNotIn('SpringBoot', [w for w, _, _ in d.phrases()])
        self.assertIn(('스프링 부트', False, ('name', 'Spring Boot')), d.phrases())

    def test_categories_of(self):
        self.assertEqual(self.d.categories_of(['Spring Boot', 'MySQL']), {'B', 'D'})
        self.assertEqual(self.d.categories_of(['스프링 부트', 'Nope']), {'B'})   # 별칭도 찾고 모르는 이름은 뺌
        self.assertEqual(self.d.categories_of([]), set())

    def test_detectable_names(self):
        self.assertEqual(self.d.detectable_names('B'), ['Spring Boot'])
        self.assertEqual(self.d.detectable_names('L'), ['Go', 'Java'])
        self.assertEqual(self.d.detectable_names('A'), [])
        self.assertEqual(self.d.detectable_names('D'), [])        # MySQL은 잴 수 없음
        self.assertEqual(self.d.languages(), ['Go', 'Java'])

    def test_sort_key_is_casefold_then_text(self):   # 검사 7·detectable_names·languages는 모두 (casefold, 글) 차례
        m = minimal()
        m['techs'] += [_tech('SQL', 'language', ['L'], detectable=True),
                       _tech('Scala', 'language', ['L'], detectable=True), _tech('Rust', 'language', ['L']),
                       _tech('dbt', 'other', []), _tech('Docker', 'other', [])]
        kind(m, 'language')['members'] = ['Go', 'Java', 'Rust', 'Scala', 'SQL']
        kind(m, 'other')['members'] = ['dbt', 'Docker']
        self.assertEqual(defs.validate(m), [])
        d = defs.load(self.write(m))
        self.assertEqual(d.languages(), ['Go', 'Java', 'Rust', 'Scala', 'SQL'])   # sorted면 SQL이 Scala 앞
        self.assertEqual(d.detectable_names('L'), ['Go', 'Java', 'Scala', 'SQL'])   # Rust는 잴 수 없음
        with self.subTest('소문자로 시작하는 이름을 뒤에 둔 정렬(sorted)은 틀림'):
            kind(m, 'other')['members'] = ['Docker', 'dbt']
            self.assertTrue(any('kinds[other]' in msg for msg in defs.validate(m)), defs.validate(m))

    def test_branch_rows(self):
        self.assertEqual(self.d.branch_default('external')['category'], 'B')
        self.assertEqual(self.d.branch_row('external', 'F')['words'], ['지도 API'])
        self.assertIsNone(self.d.branch_row('external', 'A'))
        self.assertIsNone(self.d.branch_row('nope', 'B'))
        self.assertRaises(KeyError, self.d.branch_default, 'nope')
        self.assertEqual([(r['name'], r['category']) for r in self.d.branch_rows], [(n, c) for n, c, _ in BRANCH_WORDS])
        m = minimal()
        m['branches'].insert(0, m['branches'].pop(4))          # external/F를 맨 앞으로
        self.assertEqual(defs.load(self.write(m)).branch_default('external')['category'], 'F')   # 파일 차례의 첫 줄

    def test_tables(self):
        self.assertEqual(self.d.source, {})
        self.assertEqual(set(self.d.techs), {'Java', 'Go', 'Spring Boot', 'MySQL', 'Cursor'})
        self.assertEqual(self.d.kinds['rdbms']['words'], ['RDBMS'])
        self.assertEqual(list(self.d.capabilities), ['백엔드 개발', '보안·인증'])
        self.assertEqual(self.d.exclusions, {'qsh_words': ['TDD'], 'none_words': ['경력'], 'conflict_words': ['자격증']})
        m = minimal()
        m['source'] = {'seedSha256': 'a' * 64}
        m['capabilities'].reverse()
        d = defs.load(self.write(m))
        self.assertEqual(d.source, {'seedSha256': 'a' * 64})
        self.assertEqual(list(d.capabilities), ['보안·인증', '백엔드 개발'])   # 파일 차례

    def test_phrases(self):
        p = set(self.d.phrases())
        for row in [('Java', False, ('name', 'Java')), ('Go', True, ('name', 'Go')), ('Golang', False, ('name', 'Go')),
                    ('Cursor', True, ('name', 'Cursor')), ('RDBMS', False, ('kind', 'rdbms')),
                    ('비동기', False, ('branch', 'async', 'B')), ('백엔드 개발', False, ('cap', '백엔드 개발')),
                    ('TDD', False, ('qsh',)), ('경력', False, ('none',)), ('자격증', False, ('conflict',))]:
            self.assertIn(row, p)

    def test_phrases_are_exactly_these(self):   # when 말·noScan 글은 없고 같은 줄은 한 번
        want = {('Java', False, ('name', 'Java')), ('Go', True, ('name', 'Go')), ('Golang', False, ('name', 'Go')),
                ('Spring Boot', False, ('name', 'Spring Boot')), ('SpringBoot', False, ('name', 'Spring Boot')),
                ('스프링 부트', False, ('name', 'Spring Boot')), ('MySQL', False, ('name', 'MySQL')),
                ('Cursor', True, ('name', 'Cursor')), ('백엔드 프레임워크', False, ('kind', 'backend_framework')),
                ('RDBMS', False, ('kind', 'rdbms')), ('AI 코딩 도구', False, ('kind', 'ai_tool')),
                ('백엔드 개발', False, ('cap', '백엔드 개발')),
                ('TDD', False, ('qsh',)), ('경력', False, ('none',)), ('자격증', False, ('conflict',))}
        want |= {(w, False, ('branch', n, c)) for n, c, w in BRANCH_WORDS}
        got = self.d.phrases()
        self.assertEqual((len(got), set(got)), (27, want))
        got.clear()
        self.assertEqual(len(self.d.phrases()), 27)        # 돌려준 목록을 고쳐도 Defs는 그대로
        m = minimal()                                       # 한 주인 안에서 같은 말이 또 나와도 한 줄
        tech(m, 'Spring Boot')['aliases'].append('Spring Boot')
        kind(m, 'rdbms')['words'].append('RDBMS')
        got = defs.load(self.write(m)).phrases()
        self.assertEqual((len(got), set(got)), (27, want))

    def test_detect_prefixes(self):   # C1 detect 꼴: 접두어 여덟 가지와 끝 '/'·'*' 접두사 표시를 받는다
        m = minimal()
        tech(m, 'MySQL')['detect'] = {
            'deps': ['npm:mysql2', 'npm:@x/', 'pypi:mysql-connector-python', 'maven:com.mysql:mysql-connector-j', 'maven:com.mysql:*',
                     'pub:mysql1', 'go:github.com/go-sql-driver/mysql'],
            'imports': ['java:com.mysql', 'py:pymysql', 'js:mysql2', 'js:mysql-*', 'pub:mysql1', 'go:github.com/go-sql-driver/mysql'],
            'files': ['**/my.cnf'], 'configs': ['jdbc:mysql:']}
        self.assertEqual(defs.validate(m), [])

    def test_each_rule_rejects(self):   # 검사마다 subTest 하나: 문제 글에 그 낱말이 있고, load는 첫 문제로 DefsError
        for i, (word, change) in enumerate(REJECT):
            with self.subTest(i=i, word=word):
                broken = minimal()
                change(broken)
                problems = defs.validate(broken)
                self.assertTrue(any(word in msg for msg in problems), problems)
                with self.assertRaises(defs.DefsError) as cm:
                    defs.load(self.write(broken))
                self.assertEqual(str(cm.exception), PREFIX + problems[0])

    def test_known_values_accepted(self):   # 검사가 맞는 값까지 막지는 않는다
        cases = [
            ('능력의 kind·branch가 정의에 있는 이름', lambda m: cap(m, '백엔드 개발').update(kind='backend_framework', branch='async')),
            ('when의 apply·ask', lambda m: cap(m, '보안·인증')['when'].append({'words': ['화면'], 'apply': ['F'], 'qsh': False,
                                                                                'ask': True})),
            ('능력의 qsh·aiTool이 참', lambda m: cap(m, '보안·인증').update(qsh=True, aiTool=True)),
            ('qsh 기술(categories 없음)', mysql_as_qsh),
            ('noScan 별칭', lambda m: tech(m, 'Go').update(noScan=['Golang'])),
            ('source 객체', lambda m: m.update(source={'seedSha256': 'a' * 64, 'lvDictSha256': 'b' * 64})),
        ]
        for why, change in cases:
            with self.subTest(why):
                m = minimal()
                change(m)
                self.assertEqual(defs.validate(m), [])

    def test_word_clash_scope(self):   # 검사 13이 겹침으로 보지 않는 것
        cases = [
            ('짧은 말은 대소문자가 다르면 다른 말', lambda m: kind(m, 'other').update(words=['GO'])),
            ('when 말은 훑는 말이 아님(뺄 말과 같아도 됨)', lambda m: m['exclusions']['qsh_words'].append('시큐어 코딩')),
            ('when 말은 능력 말과 같아도 됨', lambda m: cap(m, '보안·인증')['when'][0].update(words=['백엔드 개발'])),
            ('한 주인의 말은 겹쳐도 됨', lambda m: tech(m, 'Spring Boot')['aliases'].append('Spring  Boot')),
        ]
        for why, change in cases:
            with self.subTest(why):
                m = minimal()
                change(m)
                self.assertEqual(defs.validate(m), [])

    def test_odd_shapes_never_raise(self):
        for i, change in enumerate(ODD):
            with self.subTest(i=i):
                broken = minimal()
                change(broken)
                problems = defs.validate(broken)
                self.assertTrue(problems)
                self.assertTrue(all(isinstance(p, str) for p in problems), problems)
                self.assertRaises(defs.DefsError, defs.load, self.write(broken))
        for top in ([], 'x', None, 1):
            with self.subTest(top=top):
                self.assertTrue(defs.validate(top))

    def test_load_missing_or_broken_file(self):   # 없는 경로·'{' 글 → DefsError
        self.assertTrue(issubclass(defs.DefsError, ValueError))
        with self.assertRaises(defs.DefsError) as cm:
            defs.load(os.path.join(self.tmp, 'none.json'))
        self.assertTrue(str(cm.exception).startswith(PREFIX), str(cm.exception))
        path = os.path.join(self.tmp, 'broken.json')
        for raw in (b'{', b'\xff\xfe{}', b'[]', b''):     # 깨진 JSON, UTF-8이 아님, 맨 위가 객체가 아님, 빈 파일
            with self.subTest(raw=raw):
                with open(path, 'wb') as f:
                    f.write(raw)
                with self.assertRaises(defs.DefsError) as cm:
                    defs.load(path)
                self.assertTrue(str(cm.exception).startswith(PREFIX), str(cm.exception))
        self.assertRaises(defs.DefsError, defs.load, self.tmp)   # 폴더


if __name__ == '__main__':
    unittest.main()

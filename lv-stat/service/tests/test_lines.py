"""lines.py(줄 키·줄 기록·공고 색인 파일) 시험.

- 줄 글은 모두 지어낸 것이다. 공고 글은 쓰지 않는다. 네트워크는 쓰지 않는다.
- 데이터 폴더는 시험마다 새 임시 폴더다.
- lineKey 표(VECTORS)는 하나뿐이다. A9가 CONTRACT.md에 그대로 옮기고, 웹(C9)도 같은 행·차례를 쓴다. 값은 sha256으로 따로 구했다.
- 특수 글자는 모두 이스케이프로 쓴다(날 글자 금지). 공통 규칙의 날 글자 검사가 이 파일을 훑는다.
- 거절 표(REJECT)의 줄마다 맞는 기록에서 칸 하나만 바꾼다. 그래서 문제는 그 칸을 보는 검사 하나에서만 나온다.
"""
import copy
import datetime
import json
import os
import shutil
import stat
import sys
import tempfile
import unicodedata
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import lines  # noqa: E402

K1 = '50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec'   # 'Java 기반 백엔드 개발 경험'
K2 = '8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd'   # '자바 개발 경험'
KD = 'd8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35'   # 'Java / Spring 경험'
KAB = 'c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65'  # 'a b'
KJ = 'c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d'   # 'Java'
VECTORS = [
    ('Java 기반 백엔드 개발 경험', K1), ('  Java\t기반 백엔드\n\n개발\U00003000경험 ', K1),
    ('자바 개발 경험', K2), (unicodedata.normalize('NFD', '자바 개발 경험'), K2),
    (' Java\U00003000/\t Spring\n경험 ', KD), (unicodedata.normalize('NFD', 'Java / Spring 경험'), KD),
    ('a b', KAB), ('a\x85b', KAB), ('a\xa0b', KAB), ('a\U00002028b', KAB),
    ('a\x1fb', 'f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13'),   # U+001F는 White_Space가 아님
    ('\x01Java', KJ), ('Java', KJ), ('\xa0Java\U00002028', KJ),                      # 앞뒤 U+0000–0020은 지움(Java trim). 앞뒤 특수 공백은 한 칸이 된 뒤 지움
    ('a\U0000feffb', '47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7'),
    ('a\U0000200bb', '8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884'),
    ('\U0000200bReact 경험', '58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4'),   # 폭 없는 공백은 공백이 아님
    ('React 경험', '842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89'),
    (' \t\n', None)]
WHITE_SPACE = [chr(c) for c in (*range(0x9, 0xe), 0x20, 0x85, 0xa0, 0x1680, *range(0x2000, 0x200b), 0x2028, 0x2029,
                                0x202f, 0x205f, 0x3000)]

T = '2026-11-28T00:00:00Z'
MAP_V = '2026-11-28.1/2026-11-28.1'
LINE = 'Java 기반 백엔드 개발 경험'   # 지어낸 줄. 기록·문제 글 어디에도 나오면 안 된다
UNAVAILABLE = ('llm_off', 'no_key', 'no_sdk', 'cap_reached', 'key_rejected')   # LLM을 쓸 수 없어 남은 원인(C2)
FAILED = ('api_error', 'bad_output', 'refusal')                                 # LLM에 보냈는데 답을 못 받은 원인

# 기록의 fields(make_record의 둘째 인자). 상태마다 맞는 모양이다.
EMPTY = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}
F_MAPPED = {'status': 'mapped', 'reason': None, 'categories': ['B', 'D', 'A'],
            'names': [{'name': 'Spring Boot', 'kind': 'backend_framework', 'category': 'B', 'relation': 'choose'}],
            'kinds': [{'kind': 'rdbms', 'category': 'D'}], 'branches': [{'branch': 'llm', 'category': 'A'}],
            'aiTool': False, 'source': 'team'}
F_EXCLUDED = {'status': 'excluded', 'reason': 'qsh', **EMPTY, 'source': 'rule'}
F_UNDECIDED = {'status': 'undecided', 'reason': None, **EMPTY, 'source': 'rule'}
F_FAILED = {'status': 'failed', 'reason': None, **EMPTY, 'source': 'rule'}
F_LLM = {**F_MAPPED, 'source': 'llm'}


def record(fields=F_MAPPED, cause=None, attempts=0, **top):
    """make_record로 만든 기록(깊은 사본)에 top 칸을 덮어쓴 것."""
    rec = copy.deepcopy(lines.make_record(K1, fields, MAP_V, T, cause=cause, attempts=attempts))
    rec.update(top)
    return rec


def entry(field, **kw):
    """F_MAPPED 기록에서 field 목록의 첫 줄을 kw로 바꾼 것."""
    rec = record()
    rec[field][0].update(kw)
    return rec


def without(name, rec=None):
    """기록에서 name 칸을 뺀 것."""
    rec = record() if rec is None else rec
    del rec[name]
    return rec


# 맞는 기록: 네 상태, 세 출처, 원인 8가지가 모두 나온다(대체 답 + 원인, 앞 실행에서 보냈던 줄 포함).
VALID = [
    record(),                                                                  # 팀 자료로 정함
    record({**F_LLM, 'aiTool': True}, attempts=1),                             # LLM 답
    *[record({**F_MAPPED, 'source': 'rule'}, cause=c) for c in UNAVAILABLE],   # 대체 답: LLM을 쓸 수 없음
    *[record({**F_MAPPED, 'source': 'rule'}, cause=c, attempts=2) for c in FAILED],   # 대체 답: LLM 실패
    record(F_EXCLUDED),
    record({**F_EXCLUDED, 'reason': 'none', 'source': 'llm'}, attempts=1),
    record(F_EXCLUDED, cause='llm_off'),
    *[record(F_UNDECIDED, cause=c) for c in UNAVAILABLE],
    record(F_UNDECIDED, cause='cap_reached', attempts=1),                      # 앞 실행에서 실패했던 줄
    *[record(F_FAILED, cause=c, attempts=3) for c in FAILED],
]

# 거절: 맞는 기록에서 칸 하나만 바꾼 것. 앞 19줄은 계획의 경우이고, 뒤는 이 시험이 더 보는 꼴이다.
REJECT = [
    lambda: record(text=LINE),                                        # 줄 글 칸
    lambda: without('attempts'),
    lambda: record(F_EXCLUDED, status='x', reason=None),
    lambda: record(reason='none'),                                    # mapped인데 reason
    lambda: record(F_EXCLUDED, reason=None),
    lambda: record(categories=['Q']),
    lambda: entry('names', relation='maybe'),
    lambda: record(lineKey='abc'),
    lambda: record(cause='zzz'),
    lambda: record(source='haiku'),
    lambda: record(F_FAILED, cause=None, attempts=1),
    lambda: record(F_UNDECIDED, cause='api_error', attempts=1),
    lambda: record(F_LLM, cause='no_key', attempts=1),
    lambda: record(attempts=-1),
    lambda: record(attempts=True),
    lambda: record(attempts='1'),
    lambda: record(F_FAILED, cause='api_error', attempts=0),
    lambda: record(F_LLM, attempts=0),
    lambda: record(cause='bad_output', attempts=0),
    # 그 밖의 꼴
    lambda: None,
    lambda: [record()],
    lambda: record(schema='lv-stat-line/2'),
    lambda: record(lineKey=K1.upper()),                               # 대문자 16진수
    lambda: record(lineKey=K1 + '\n'),
    lambda: record(mapVersion=None),
    lambda: record(mappedAt=''),
    lambda: record(F_EXCLUDED, status=LINE, reason=None),             # 값에 줄 글이 와도 문제 글에는 없음
    lambda: record(F_EXCLUDED, reason=LINE),
    lambda: record(F_UNDECIDED, cause='llm_off', reason='qsh'),       # excluded가 아닌데 reason
    lambda: record(source=LINE),
    lambda: record(cause=LINE),
    lambda: record(names='Spring Boot'),
    lambda: entry('names', text=LINE),                                # 목록 칸 안의 줄 글 칸
    lambda: entry('names', category='Q'),
    lambda: entry('names', name=''),
    lambda: entry('names', kind=None),
    lambda: entry('names', relation=LINE),
    lambda: record(kinds=[{'kind': 'rdbms'}]),                        # 목록 칸 줄의 칸이 모자람
    lambda: entry('kinds', category='Q'),
    lambda: entry('kinds', kind=''),
    lambda: entry('branches', branch='nope'),
    lambda: entry('branches', category='Q'),
    lambda: record(aiTool='no'),
    lambda: record(F_EXCLUDED, categories=['B']),                     # mapped가 아닌데 카테고리
    lambda: record(F_EXCLUDED, names=copy.deepcopy(F_MAPPED['names'])),
    lambda: record(F_UNDECIDED, cause='llm_off', kinds=copy.deepcopy(F_MAPPED['kinds'])),
    lambda: record(F_FAILED, cause='api_error', attempts=1, branches=copy.deepcopy(F_MAPPED['branches'])),
    lambda: record(F_UNDECIDED, cause='llm_off', aiTool=True),
    *[lambda c=c: record(F_FAILED, cause=c, attempts=1) for c in UNAVAILABLE],     # failed인데 LLM을 못 쓴 원인
    *[lambda c=c: record(F_UNDECIDED, cause=c, attempts=1) for c in FAILED],       # undecided인데 실패 원인
]


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def put(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class LineKeyTest(unittest.TestCase):
    def test_line_key_vectors(self):
        for text, want in VECTORS:
            with self.subTest(text=ascii(text)):
                self.assertEqual(lines.line_key(text), want)
        self.assertEqual(lines.normalize('  Java\t기반 백엔드\n\n개발\U00003000경험 '), 'Java 기반 백엔드 개발 경험')
        self.assertEqual(lines.normalize('\x00Java\x00'), 'Java')

    def test_ws_is_exactly_white_space(self):
        self.assertEqual([c for c in map(chr, range(0x110000)) if lines.WS.fullmatch(c)], WHITE_SPACE)

    def test_now_iso_is_utc_seconds(self):
        before = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        got = lines.now_iso()
        after = datetime.datetime.now(datetime.timezone.utc)
        self.assertRegex(got, r'^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$')
        parsed = datetime.datetime.strptime(got, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        self.assertTrue(before <= parsed <= after, (before, got, after))   # 지역 시각이면 몇 시간 어긋남


class RecordTest(unittest.TestCase):
    def test_make_record_shape(self):
        f = {'status': 'mapped', 'reason': None, 'categories': ['B'], 'names': [{'name': 'Spring Boot',
             'kind': 'backend_framework', 'category': 'B', 'relation': 'choose'}], 'kinds': [], 'branches': [],
             'aiTool': False, 'source': 'team'}
        self.assertEqual(lines.make_record(K1, f, '2026-11-28.1/2026-11-28.1', '2026-11-28T00:00:00Z'),
                         {'schema': 'lv-stat-line/1', 'lineKey': K1, 'mapVersion': '2026-11-28.1/2026-11-28.1', **f,
                          'cause': None, 'attempts': 0, 'mappedAt': '2026-11-28T00:00:00Z'})
        self.assertEqual(lines.make_record(K1, {**f, 'source': 'llm'}, 'v', 'T', attempts=2)['attempts'], 2)
        self.assertEqual(lines.make_record(K1, f, 'v', 'T', cause='no_key')['cause'], 'no_key')

    def test_valid_records_have_no_problems(self):
        for i, rec in enumerate(VALID):
            with self.subTest(i=i, status=rec['status'], source=rec['source'], cause=rec['cause']):
                self.assertEqual(lines.record_problems(rec), [])

    def test_record_problems_compares_key(self):
        self.assertEqual(lines.record_problems(record(), K1), [])
        self.assertEqual(len(lines.record_problems(record(), K2)), 1)   # 파일 키와 다른 lineKey


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='lv-lines-')
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.store = lines.LineStore(self.root)

    def test_paths_under_data_dir(self):
        self.assertEqual((self.store.dir, self.store.spend_path, self.store.lock_path),
                         (os.path.join(self.root, 'lines'), os.path.join(self.root, 'llm-spend.json'),
                          os.path.join(self.root, '.mapping.lock')))
        self.assertTrue(os.path.isdir(os.path.join(self.root, 'lines')))

    def test_write_rejects_text_and_bad_values(self):
        for i, make in enumerate(REJECT):
            bad = make()
            with self.subTest(i=i, bad=ascii(bad)):
                problems = lines.record_problems(bad)
                self.assertEqual(len(problems), 1, problems)          # 바꾼 칸을 보는 검사 하나만
                with self.assertRaises(ValueError) as cm:
                    self.store.write(bad)
                self.assertNotIn(LINE, str(cm.exception))             # 문제 글에 값(줄 글)을 넣지 않음
        self.assertEqual(os.listdir(self.store.dir), [])              # 아무것도 쓰지 않음

    def test_valid_records_round_trip(self):
        for i, rec in enumerate(VALID):
            with self.subTest(i=i, status=rec['status'], source=rec['source'], cause=rec['cause']):
                self.store.write(rec)
                self.assertEqual(read_json(os.path.join(self.store.dir, K1 + '.json')), rec)
                self.assertEqual(self.store.read(K1), rec)

    def test_modes_and_no_temp_left(self):
        self.assertEqual(mode(self.store.dir), 0o700)                 # 새로 만든 lines/
        other = os.path.join(self.root, 'other')
        os.makedirs(os.path.join(other, 'lines'))
        os.chmod(os.path.join(other, 'lines'), 0o755)
        self.assertEqual(mode(lines.LineStore(other).dir), 0o700)     # 있던 lines/도 0700으로 바꿈
        self.store.write(record())
        self.store.write_index({'12': {'jobId': 'be:12', 'lineKeys': [K1], 'mappedAt': T}}, T)
        self.store.write_report({'schema': 'lv-stat-report/1'})
        self.store.write(record(F_LLM, attempts=1))                   # 같은 키를 다시 씀
        names = sorted(os.listdir(self.store.dir))
        self.assertEqual(names, sorted([K1 + '.json', 'postings.json', 'report.json']))   # '.'으로 시작하는 임시 파일 없음
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(mode(os.path.join(self.store.dir, name)), 0o600)

    def test_write_json_failure_keeps_old_file(self):
        path = os.path.join(self.store.dir, 'report.json')
        lines.write_json(path, {'n': 1})
        with self.assertRaises(TypeError):
            lines.write_json(path, {'n': 2, 'bad': object()})          # 쓰는 도중 실패
        self.assertEqual(read_json(path), {'n': 1})                    # 옛 파일 그대로
        self.assertEqual(os.listdir(self.store.dir), ['report.json'])  # 임시 파일을 지움

    def test_read_ignores_broken_or_mismatched(self):
        self.store.write(record())
        self.assertEqual(self.store.read(K1), record())
        put(os.path.join(self.store.dir, K2 + '.json'), '{')                                  # 깨진 파일
        put(os.path.join(self.store.dir, KD + '.json'), json.dumps(record()))                 # 다른 lineKey(K1)를 담음
        put(os.path.join(self.store.dir, KAB + '.json'), json.dumps(without('attempts', record(lineKey=KAB))))
        put(os.path.join(self.store.dir, KJ + '.json'), json.dumps([record(lineKey=KJ)]))     # 객체가 아님
        for key in (K2, KD, KAB, KJ, 'f' * 64):                                               # 'f' * 64: 파일 없음
            with self.subTest(key=key):
                self.assertIsNone(self.store.read(key))
        for key in ('../x', K1.upper(), K1 + '\n', K1[:63], None):
            with self.subTest(key=ascii(key)), self.assertRaises(ValueError):
                self.store.read(key)

    def test_index_roundtrip(self):
        e12 = {'jobId': 'be:12', 'lineKeys': [K1, K2], 'mappedAt': T}
        path = os.path.join(self.store.dir, 'postings.json')
        self.store.write_index({'12': e12}, T)
        self.assertEqual(read_json(path), {'schema': 'lv-stat-postings/1', 'updatedAt': T, 'postings': {'12': e12}})
        self.assertEqual(self.store.read_index(), {'12': e12})
        bad_postings = [
            {'12': {**e12, 'jobId': 'be:13'}},                         # 공고 번호와 다른 jobId
            {'12': {**e12, 'lineKeys': ['x']}},
            {'12': {**e12, 'lineKeys': K1}},                           # 목록이 아님
            {'abc': {**e12, 'jobId': 'be:abc'}},                       # 숫자 글이 아님
            {'': {**e12, 'jobId': 'be:'}},
            {'\U0000ff11\U0000ff12': {**e12, 'jobId': 'be:\U0000ff11\U0000ff12'}},   # 전각 숫자(ASCII 숫자만)
            {12: {**e12, 'jobId': 'be:12'}},                           # 글이 아님
            {'12': {**e12, 'title': '지어낸 공고 제목'}},              # 다른 칸(공고 글)
            {'12': {k: v for k, v in e12.items() if k != 'mappedAt'}},
            {'12': {**e12, 'mappedAt': None}},
            {'12': None},
            [e12],
        ]
        for bad in bad_postings:
            with self.subTest(bad=ascii(bad)), self.assertRaises(ValueError):
                self.store.write_index(bad, T)
        with self.assertRaises(ValueError):
            self.store.write_index({}, None)                           # updatedAt이 글이 아님
        self.assertEqual(read_json(path)['postings'], {'12': e12})     # 거절한 색인은 쓰지 않음
        self.store.write_index({}, T)
        self.assertEqual((read_json(path), self.store.read_index()),
                         ({'schema': 'lv-stat-postings/1', 'updatedAt': T, 'postings': {}}, {}))

    def test_read_index_missing_or_broken(self):
        self.assertEqual(self.store.read_index(), {})                  # 파일 없음
        path = os.path.join(self.store.dir, 'postings.json')
        good = {'schema': 'lv-stat-postings/1', 'updatedAt': T,
                'postings': {'12': {'jobId': 'be:12', 'lineKeys': [K1], 'mappedAt': T}}}
        broken = ['{', json.dumps([good]), json.dumps({**good, 'schema': 'lv-stat-postings/2'}),
                  json.dumps({**good, 'postings': []}),
                  json.dumps({**good, 'postings': {'12': {'jobId': 'be:12', 'lineKeys': ['x'], 'mappedAt': T}}})]
        for text in broken:
            with self.subTest(text=text):
                put(path, text)
                self.assertEqual(self.store.read_index(), {})
        put(path, json.dumps(good))
        self.assertEqual(self.store.read_index(), good['postings'])

    def test_report_schema_checked(self):
        path = os.path.join(self.store.dir, 'report.json')
        for bad in ({'schema': 'lv-stat-report/2'}, {}, None, [{'schema': 'lv-stat-report/1'}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.write_report(bad)
        self.assertFalse(os.path.exists(path))
        rep = {'schema': 'lv-stat-report/1', 'updatedAt': T, 'lines': 3}
        self.store.write_report(rep)
        self.assertEqual(read_json(path), rep)
        self.assertEqual(mode(path), 0o600)


if __name__ == '__main__':
    unittest.main()

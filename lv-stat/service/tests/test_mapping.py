"""mapping.py(공고 줄 매핑 실행) 시험.

- 백엔드는 메모리 안의 가짜(FakeApi), LLM도 가짜(FakeLlm)다. 네트워크·진짜 SDK·키는 쓰지 않는다. 줄 나누기는 진짜
  backend_api.posting_lines다(상세 모양은 test_backend_api의 detail·item·req).
- 줄 글과 팀 요건은 모두 지어낸 것이다(짝 없는 surrogate 같은 특수 글자 없음). 공고 글은 쓰지 않는다.
- 데이터 폴더는 시험마다 새 임시 폴더다. 정의는 진짜 정의(defs.load())를 setUpClass에서 한 번 읽는다.
- Review Focus 3(백엔드 실패·느림)과 4(LLM 스위치·키·$10)의 매핑 쪽 시험이 여기 있다.
- 특수 글자는 이스케이프로만 쓴다(날 글자 금지).
"""
import ast
import contextlib
import copy
import errno
import fcntl
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import backend_api  # noqa: E402
import classify  # noqa: E402
import defs  # noqa: E402
import lines  # noqa: E402
import llm  # noqa: E402
import mapping  # noqa: E402
from lines import line_key  # noqa: E402
from test_backend_api import R1 as REQ_JAVA, R2 as REQ_BACKEND, detail as backend_detail, item, req  # noqa: E402
from test_lines import VECTORS  # noqa: E402

CONTRACT = os.path.join(SERVICE, 'CONTRACT.md')

L1 = 'Java 기반 백엔드 개발 경험'          # 요건(Java·모두 + 백엔드 개발·능력만) → mapped(team, L·B, 이름 Java)
L2 = '관련 분야 경력 3년 이상'             # → excluded/none
L3 = 'TDD 기반 테스트 코드 작성 경험'      # → excluded/qsh
L4 = '가나다라 마바사 아자차'              # → ask(규칙이 정하지 못함)
L5 = '하나둘셋 넷다섯 여섯'                # → ask
L6 = '일이삼사 오육칠 팔구'                # → ask
LF = '프론트엔드 화면과 API 연동 경험'     # 요건(API 설계·능력만) → ask, 대체 답 mapped ['F']
LU = '가나다 라마바 사아자'                # 요건(정의에 없는 팀 기술) → mapped(예약 이름 칸), unknown 1
ALL_TEXTS = (L1, L2, L3, L4, L5, L6, LF, LU)
R1 = [REQ_JAVA, REQ_BACKEND]
RF = [req('API 설계', '능력만')]
RU = [req('백엔드 프레임워크', '모두', ['없는기술X'])]

MAPPED_A = {'id': 0, 'categories': ['A'], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False, 'exclude': 'no'}
EMPTY = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}
F_FAILED = {'status': 'failed', 'reason': None, **EMPTY, 'source': 'rule'}
F_UNDECIDED = {'status': 'undecided', 'reason': None, **EMPTY, 'source': 'rule'}
F_MAPPED = {'status': 'mapped', 'reason': None, **EMPTY, 'categories': ['A'], 'source': 'llm'}

REPORT_KEYS = {'schema', 'updatedAt', 'mapVersion', 'listed', 'listComplete', 'postings', 'postingsFailed', 'postingsPending',
               'lines', 'byStatus', 'bySource', 'byCategory', 'topNames', 'byCause', 'unknownTeamNames', 'llm', 'run'}
LLM_KEYS = {'calls', 'timeouts', 'inputTokens', 'outputTokens', 'cacheWriteTokens', 'cacheReadTokens', 'usd', 'capUsd',
            'capReached', 'byModel', 'pendingLines', 'estimateUsd'}
TOTALS = {'calls': 0, 'timeouts': 0, 'inputTokens': 0, 'outputTokens': 0, 'cacheWriteTokens': 0, 'cacheReadTokens': 0,
          'usd': 0.0, 'byModel': {}, 'capUsd': 10, 'capReached': False}


def detail(pid, rows):
    """백엔드 상세 모양. rows는 [(구분, 글, 요건)]이다."""
    return backend_detail(pid, [item(c, t, r) for c, t, r in rows])


class FakeApi:
    """메모리 안의 백엔드. postings는 번호 → 상세다. calls는 posting_detail에 간 번호다.
    - listed가 None이 아니면 목록은 그것이다(없는 번호의 상세는 Gone). complete는 목록이 끝까지인지다.
    - fail(번호 모음)이면 BackendError, list_error면 목록이 BackendError, on_detail이 있으면 상세를 줄 때마다 부른다.
    - 번호가 정수가 아니면 진짜처럼 ValueError다(postings.json의 글 키를 넘기면 안 된다)."""

    def __init__(self, postings):
        self.postings = dict(postings)
        self.calls, self.fail = [], set()
        self.listed, self.complete, self.list_error, self.on_detail = None, True, False, None

    def list_postings(self):
        if self.list_error:
            raise backend_api.BackendError('HTTP 500')
        return list(self.postings if self.listed is None else self.listed), self.complete

    def posting_detail(self, pid):
        if not (isinstance(pid, int) and not isinstance(pid, bool)):
            raise ValueError('공고 번호는 양의 정수여야 합니다')
        self.calls.append(pid)
        if self.on_detail:
            self.on_detail(pid)
        if pid in self.fail:
            raise backend_api.BackendError('HTTP 500')
        if pid not in self.postings:
            raise backend_api.Gone('HTTP 404')
        return copy.deepcopy(self.postings[pid])

    def posting_lines(self, d):
        return backend_api.posting_lines(d)


class FakeLlm:
    """가짜 LLM 손잡이. answers는 줄 글 → ('ok', 결과) | ('cause', 원인)이고 없는 글은 ('ok', MAPPED_A)다.
    calls는 classify에 간 묶음마다 [(키, 글)]이다. 쓸 수 없으면 모든 줄이 ('cause', cause)다.
    after_first면 첫 묶음 뒤 쓸 수 없게 된다(cap_reached). error가 있으면 classify가 그것을 낸다(비용 기록 쓰기 실패 흉내)."""

    def __init__(self, usable, cause, answers=None, after_first=False, error=None):
        self.usable, self.cause, self.answers = usable, cause, dict(answers or {})
        self.after_first, self.error, self.calls = after_first, error, []

    def classify(self, items):
        self.calls.append(list(items))
        if self.error is not None:
            raise self.error
        if not self.usable:
            return {k: ('cause', self.cause) for k, _ in items}
        out = {k: self.answers.get(t, ('ok', MAPPED_A)) for k, t in items}
        if self.after_first:
            self.usable, self.cause = False, 'cap_reached'
        return out

    def totals(self):
        return copy.deepcopy(TOTALS)

    def estimate_usd(self, n):
        return 0.001 * n


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


@contextlib.contextmanager
def held_lock(path):
    """path를 flock(LOCK_EX | LOCK_NB)으로 잡고 있다. 벗어나면 닫아 푼다."""
    with open(path, 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield f


def can_lock(path):
    """지금 path를 잡을 수 있는가(잡았다 곧 푼다)."""
    try:
        with held_lock(path):
            return True
    except BlockingIOError:
        return False


class MappingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='lv-mapping-')
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.sleeps = []
        self.mv = classify.map_version(self.d)

    # 도우미
    def run_map(self, api, llm_handle, **kw):
        kw.setdefault('sleep', self.sleeps.append)
        return mapping.run(self.root, api=api, llm=llm_handle, defs=self.d, **kw)

    def record(self, text):
        path = os.path.join(self.root, 'lines', line_key(text) + '.json')
        return read_json(path) if os.path.exists(path) else None

    def index(self):
        path = os.path.join(self.root, 'lines', 'postings.json')
        return read_json(path)['postings'] if os.path.exists(path) else None

    def preset(self, text, fields, cause, attempts, map_version=None):
        lines.LineStore(self.root).write(lines.make_record(line_key(text), fields, map_version or self.mv,
                                                           lines.now_iso(), cause=cause, attempts=attempts))

    def preset_index(self, postings):
        lines.LineStore(self.root).write_index(
            {str(pid): {'jobId': f'be:{pid}', 'lineKeys': sorted(line_key(t) for t in texts), 'mappedAt': lines.now_iso()}
             for pid, texts in postings.items()}, lines.now_iso())

    def all_files(self):
        return [os.path.join(top, n) for top, _, names in os.walk(self.root) for n in names]

    # 첫 실행·보고서
    def test_first_run_writes_records_index_report_without_text(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L2, [])]), 12: detail(12, [('필수', L1, R1), ('우대', L3, [])])})
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual((rep['listed'], rep['postings'], rep['lines'], rep['postingsFailed']), (2, 2, 3, 0))
        self.assertEqual(rep['byStatus'], {'mapped': 1, 'excluded_qsh': 1, 'excluded_none': 1, 'undecided': 0, 'failed': 0})
        self.assertEqual(rep['bySource'], {'team': 1, 'rule': 0, 'llm': 0})
        self.assertEqual(rep['byCategory'], {'L': 1, 'O': 0, 'B': 1, 'E': 0, 'D': 0, 'F': 0, 'A': 0})
        self.assertEqual(rep['topNames'], [['Java', 1]])
        self.assertTrue(rep['run']['complete'])
        self.assertEqual((rep['mapVersion'], rep['unknownTeamNames'], rep['postingsPending']), (self.mv, 0, 0))
        self.assertEqual(self.index()['11'], {'jobId': 'be:11', 'lineKeys': sorted([line_key(L1), line_key(L2)]),
                                              'mappedAt': self.index()['11']['mappedAt']})
        self.assertEqual(api.calls, [11, 12])
        rec = self.record(L1)
        self.assertEqual((rec['status'], rec['source'], rec['cause'], rec['attempts'], rec['mapVersion']),
                         ('mapped', 'team', None, 0, self.mv))
        self.assertEqual((self.record(L2)['reason'], self.record(L3)['reason']), ('none', 'qsh'))
        for path in self.all_files():                      # 줄 글이 어디에도 없음
            with open(path, encoding='utf-8') as f:
                body = f.read()
            for text in ALL_TEXTS:
                self.assertNotIn(text, body)
        lock = os.path.join(self.root, '.mapping.lock')
        self.assertEqual(stat.S_IMODE(os.stat(lock).st_mode) & 0o077, 0)
        out = '\n'.join(logs.output)
        self.assertIn('줄 매핑 시작: 목록 2, 받을 공고 2, LLM no(llm_off)', out)
        self.assertIn('줄 매핑 끝: 공고 2/목록 2, 줄 3, 매핑 1, 뺌 2, 못 정함 0, 실패 0(시도를 다 쓴 줄 0), 공고 실패 0, 남은 공고 0', out)
        for text in ALL_TEXTS:
            self.assertNotIn(text, out)

    def test_report_shape_for_web(self):   # C2·C8·C10이 읽는 칸 전부
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L4, [])]), 12: detail(12, [('필수', LU, RU)])})
        rep = self.run_map(api, FakeLlm(False, 'no_key'))
        self.assertEqual(set(rep), REPORT_KEYS)
        self.assertEqual(set(rep['llm']), LLM_KEYS)
        self.assertEqual(set(rep['byCause']), set(lines.CAUSES))
        self.assertEqual(set(rep['run']), {'startedAt', 'finishedAt', 'complete'})
        self.assertEqual(rep['schema'], 'lv-stat-report/1')
        self.assertEqual(read_json(os.path.join(self.root, 'lines', 'report.json')), rep)
        self.assertEqual(rep['llm'], {**TOTALS, 'pendingLines': 1, 'estimateUsd': 0.001})
        self.assertEqual(rep['byCause'], {**dict.fromkeys(lines.CAUSES, 0), 'no_key': 1})

    def test_unknown_team_name_counted_not_listed_as_top_name(self):   # 판정: 예약 이름은 기술 이름이 아니라 topNames에 없다
        api = FakeApi({11: detail(11, [('필수', LU, RU), ('우대', L1, R1)])})
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        rec = self.record(LU)
        self.assertEqual((rec['status'], [n['name'] for n in rec['names']]), ('mapped', [classify.UNKNOWN_NAME]))
        self.assertNotIn('없는기술X', json.dumps(rec, ensure_ascii=False))
        self.assertEqual((rep['unknownTeamNames'], rep['byStatus']['mapped'], rep['byCategory']['B']), (1, 2, 2))
        self.assertEqual(rep['topNames'], [['Java', 1]])

    def test_top_names_order_and_limit(self):   # 수가 큰 차례, 같으면 이름 차례, TOP_NAMES개
        names = ['Kotlin', 'Go', 'Java', 'Python', 'Rust', 'Swift']
        rows = [('필수', f'{n} 기반 백엔드 개발 경험', [req('프로그래밍 언어', '모두', [n])]) for n in names]
        rows.append(('우대', 'Go 언어 개발 경험', [req('프로그래밍 언어', '모두', ['Go'])]))
        api = FakeApi({11: detail(11, rows)})
        with mock.patch.object(mapping, 'TOP_NAMES', 3):
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(rep['topNames'], [['Go', 2], ['Java', 1], ['Kotlin', 1]])

    def test_second_run_fetches_nothing(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L4, [])]), 12: detail(12, [('필수', L3, [])])})
        first = self.run_map(api, FakeLlm(False, 'llm_off'))
        api.calls.clear()
        second = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, [])
        strip = lambda r: {k: v for k, v in r.items() if k not in ('updatedAt', 'run')}   # noqa: E731
        self.assertEqual(strip(second), strip(first))
        self.assertTrue(second['run']['complete'])

    def test_new_posting_only(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])])})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        api.calls.clear()
        api.postings[13] = detail(13, [('필수', L3, [])])
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, [13])
        self.assertEqual((rep['postings'], rep['lines']), (3, 3))
        self.assertEqual(sorted(self.index()), ['11', '12', '13'])

    def test_posting_without_lines_is_indexed_empty(self):
        api = FakeApi({11: detail(11, []), 12: {'postingId': 12, 'analysis': None}})
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual((self.index()['11']['lineKeys'], self.index()['12']['lineKeys']), ([], []))
        self.assertEqual((rep['postings'], rep['lines']), (2, 0))

    def test_duplicate_keys_written_once(self):   # C2: 공고의 lineKeys는 겹침 없이
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L2, [])])})
        api.posting_lines = lambda d: backend_api.posting_lines(d) * 2
        self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(self.index()['11']['lineKeys'], sorted([line_key(L1), line_key(L2)]))

    # Review Focus 3: 백엔드 실패·느림
    def test_detail_failure_is_counted_and_others_continue(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])]), 13: detail(13, [('필수', L3, [])])})
        api.fail = {12}
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(sorted(self.index()), ['11', '13'])
        self.assertEqual((rep['postingsFailed'], rep['postingsPending'], rep['run']['complete']), (1, 0, False))
        self.assertIn('공고 상세 실패 12: BackendError', '\n'.join(logs.output))
        api.fail, api.calls = set(), []
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))   # 다음 실행은 실패한 공고만 받는다
        self.assertEqual(api.calls, [12])
        self.assertEqual((rep['postingsFailed'], rep['postings'], rep['run']['complete']), (0, 3, True))

    def test_backend_down_stops_after_five_failures(self):
        api = FakeApi({pid: detail(pid, [('필수', L1, R1)]) for pid in range(11, 19)})
        api.fail = set(range(11, 19))
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(sum('공고 상세 실패' in line for line in logs.output), 5)
        self.assertEqual(api.calls, [11, 12, 13, 14, 15])
        self.assertEqual((rep['postingsFailed'], rep['postingsPending'], rep['run']['complete']), (5, 3, False))
        self.assertEqual(self.sleeps, [1.0] * 4)

    def test_success_or_gone_resets_failure_run(self):   # '연속' 실패만 센다. 404는 백엔드가 답한 것이라 실패가 아니다
        ids = list(range(11, 22))
        api = FakeApi({pid: detail(pid, [('필수', L1, R1)]) for pid in ids})
        api.fail = {11, 12, 13, 14, 16, 17, 18, 19}
        api.listed = ids
        del api.postings[15]                                     # 15는 404: 연속 실패를 끊는다
        with self.assertLogs('mapping', 'INFO'):
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, ids)
        self.assertEqual((rep['postingsFailed'], rep['postingsPending']), (8, 0))
        self.assertEqual(sorted(self.index()), ['20', '21'])

    def test_time_limit_leaves_rest_pending(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])]), 13: detail(13, [('필수', L3, [])])})
        clock = FakeClock()
        api.on_detail = lambda pid: clock.advance(mapping.RUN_LIMIT_S + 1) if pid == 11 else None
        rep = self.run_map(api, FakeLlm(False, 'llm_off'), clock=clock)
        self.assertEqual(api.calls, [11])
        self.assertEqual((rep['postingsPending'], rep['postingsFailed'], rep['run']['complete']), (2, 0, False))
        self.assertEqual(sorted(self.index()), ['11'])

    def test_list_failure_keeps_index(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])])})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        lines.LineStore(self.root).write_index(self.index(), '2000-01-01T00:00:00Z')   # 다시 쓰면 바뀌는 시각
        with open(os.path.join(self.root, 'lines', 'postings.json'), encoding='utf-8') as f:
            before = f.read()
        api.list_error, api.calls = True, []
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        with open(os.path.join(self.root, 'lines', 'postings.json'), encoding='utf-8') as f:
            self.assertEqual(f.read(), before)                   # 색인 파일은 그대로(updatedAt까지)
        self.assertEqual(api.calls, [])
        self.assertEqual((rep['listComplete'], rep['listed'], rep['postings'], rep['lines'], rep['run']['complete']),
                         (False, 0, 2, 2, False))
        self.assertEqual(read_json(os.path.join(self.root, 'lines', 'report.json')), rep)
        self.assertIn('공고 목록 실패: BackendError', '\n'.join(logs.output))

    def test_gone_and_pruned(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])])})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        del api.postings[12]
        api.listed, api.calls = [11, 13], []                     # 12는 목록에서 빠짐, 13은 목록에 있지만 상세 404
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, [13])
        self.assertEqual(sorted(self.index()), ['11'])
        self.assertEqual((rep['postings'], rep['lines'], rep['postingsFailed'], rep['run']['complete']), (1, 1, 0, True))

    def test_no_prune_when_list_incomplete_or_postings_pending(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])])})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        api.listed, api.complete = [11], False                   # 목록이 끝까지가 아님 → 12를 지우지 않음
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual((sorted(self.index()), rep['listComplete'], rep['run']['complete']), (['11', '12'], False, False))
        api.postings[13] = detail(13, [('필수', L3, [])])
        api.postings[14] = detail(14, [('필수', L3, [])])
        api.listed, api.complete = [13, 14], True                # 시간 상한으로 남은 공고 → 지우지 않음
        clock = FakeClock()
        api.on_detail = lambda pid: clock.advance(mapping.RUN_LIMIT_S + 1)
        rep = self.run_map(api, FakeLlm(False, 'llm_off'), clock=clock)
        self.assertEqual((sorted(self.index()), rep['postingsPending']), (['11', '12', '13'], 1))

    def test_throttle_between_details(self):
        api = FakeApi({pid: detail(pid, [('필수', L1, R1)]) for pid in (11, 12, 13)})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(self.sleeps, [1.0, 1.0])

    def test_index_flushed_every_index_flush_postings(self):
        api = FakeApi({pid: detail(pid, [('필수', L1, R1)]) for pid in (11, 12, 13)})
        seen = []
        api.on_detail = lambda pid: seen.append(sorted(self.index() or ()))
        with mock.patch.object(mapping, 'INDEX_FLUSH', 2):
            self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(seen, [[], [], ['11', '12']])

    # Review Focus 4: LLM 스위치·키·$10
    def test_llm_off_leaves_undecided_then_llm_maps_them(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L4, [])]), 12: detail(12, [('필수', L1, R1)])})
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual((self.record(L4)['status'], self.record(L4)['cause'], self.record(L4)['attempts']),
                         ('undecided', 'llm_off', 0))
        self.assertEqual((rep['byStatus']['undecided'], rep['byCause']['llm_off'], rep['llm']['pendingLines']), (1, 1, 1))
        self.assertAlmostEqual(rep['llm']['estimateUsd'], 0.001)
        api.calls.clear()
        before = self.record(L4)
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'no_key'))   # 여전히 쓸 수 없음 → 받지 않고 기록 그대로
        self.assertEqual((api.calls, self.record(L4)), ([], before))
        self.assertEqual(rep['byCause']['llm_off'], 1)
        self.assertIn('줄 매핑 시작: 목록 2, 받을 공고 0, LLM no(no_key)', '\n'.join(logs.output))
        llm_on = FakeLlm(True, None, {L4: ('ok', MAPPED_A)})
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, llm_on)                     # 그 공고만 다시 받아 그 줄만 보낸다
        self.assertEqual(api.calls, [11])
        self.assertEqual(llm_on.calls, [[(line_key(L4), L4)]])
        rec = self.record(L4)
        self.assertEqual((rec['status'], rec['categories'], rec['source'], rec['cause'], rec['attempts']),
                         ('mapped', ['A'], 'llm', None, 1))
        self.assertEqual((rep['byStatus']['undecided'], rep['bySource']['llm'], rep['llm']['pendingLines']), (0, 1, 0))
        self.assertIn('LLM yes', '\n'.join(logs.output))

    def test_cap_reached_mid_run_leaves_rest_undecided(self):
        api = FakeApi({11: detail(11, [('필수', L4, []), ('필수', L5, []), ('우대', L6, [])])})
        fake = FakeLlm(True, None, after_first=True)
        with mock.patch.object(mapping, 'BATCH', 1):
            rep = self.run_map(api, fake)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual((self.record(L4)['source'], self.record(L4)['attempts']), ('llm', 1))
        for text in (L5, L6):
            rec = self.record(text)
            self.assertEqual((rec['status'], rec['cause'], rec['attempts']), ('undecided', 'cap_reached', 0))
        self.assertEqual((rep['byCause']['cap_reached'], rep['llm']['pendingLines']), (2, 2))
        self.assertTrue(rep['run']['complete'])

    def test_llm_stopping_mid_posting_leaves_unavailable_record_as_is(self):   # 쓸 때 다시 본다: 그때 needs_work가 거짓이면 그대로
        self.preset(L5, F_UNDECIDED, 'llm_off', 0)
        self.preset_index({11: [L5]})
        api = FakeApi({11: detail(11, [('필수', L4, []), ('필수', L5, [])])})
        before = self.record(L5)
        fake = FakeLlm(True, None, after_first=True)
        with mock.patch.object(mapping, 'BATCH', 1):
            self.run_map(api, fake)
        self.assertEqual(fake.calls, [[(line_key(L4), L4)]])
        self.assertEqual(self.record(L5), before)

    def test_spend_write_failure_stops_llm_for_the_run(self):   # 판정(Task 11): 비용 기록을 쓰지 못하면 더 보내지 않는다
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('필수', L4, [])]), 12: detail(12, [('필수', L5, []), ('우대', LF, RF)])})
        fake = FakeLlm(True, None, error=PermissionError(13, '합성 경로 표시'))
        with mock.patch.object(mapping, 'BATCH', 1), self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, fake)
        self.assertEqual(fake.calls, [[(line_key(L4), L4)]])      # 한 묶음만 보내고 멈춘다
        for text in (L4, L5):
            rec = self.record(text)
            self.assertEqual((rec['status'], rec['cause'], rec['attempts']), ('undecided', 'cap_reached', 0))
        rec = self.record(LF)                                     # 대체 답이 있는 줄은 그 답 + cap_reached
        self.assertEqual((rec['status'], rec['categories'], rec['cause'], rec['attempts']), ('mapped', ['F'], 'cap_reached', 0))
        self.assertEqual(self.record(L1)['cause'], None)
        self.assertEqual((rep['byCause']['cap_reached'], rep['llm']['pendingLines'], rep['llm']['capReached']), (3, 3, True))
        self.assertEqual(sorted(self.index()), ['11', '12'])
        warned = [line for line in logs.output if 'PermissionError' in line]
        self.assertEqual(len(warned), 1)
        self.assertNotIn('합성 경로 표시', '\n'.join(logs.output))
        api.calls.clear()
        good = FakeLlm(True, None)                                 # cap_reached는 UNAVAILABLE이라 다음 실행이 다시 보낸다
        self.run_map(api, good)
        self.assertEqual(sorted(k for batch in good.calls for k, _ in batch), sorted(line_key(t) for t in (L4, L5, LF)))
        self.assertEqual((self.record(L4)['source'], self.record(L4)['attempts']), ('llm', 1))

    def test_fallback_line_kept_when_llm_unusable(self):
        api = FakeApi({11: detail(11, [('필수', LF, RF)])})
        rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        rec = self.record(LF)
        self.assertEqual((rec['status'], rec['categories'], rec['source'], rec['cause'], rec['attempts']),
                         ('mapped', ['F'], 'team', 'llm_off', 0))
        self.assertEqual((rep['byStatus']['mapped'], rep['byCategory']['F'], rep['llm']['pendingLines']), (1, 1, 1))

    def test_failed_lines_retried_up_to_three_attempts(self):   # R28: 작업자 시작마다 다시, 줄마다 3번까지
        api = FakeApi({11: detail(11, [('필수', L4, [])])})
        bad = lambda: FakeLlm(True, None, {L4: ('cause', 'bad_output')})   # noqa: E731
        for n in (1, 2, 3):
            rep = self.run_map(api, bad())
            self.assertEqual((self.record(L4)['status'], self.record(L4)['cause'], self.record(L4)['attempts']),
                             ('failed', 'bad_output', n))
        self.assertEqual((rep['byStatus']['failed'], rep['llm']['pendingLines']), (1, 0))   # 3번을 다 쓴 줄은 남은 줄이 아님
        api.calls.clear()
        llm4 = bad()
        with self.assertLogs('mapping', 'INFO') as logs:
            self.run_map(api, llm4)
        self.assertEqual((api.calls, llm4.calls), ([], []))                                    # 4번째 시작: 받지도 보내지도 않음
        self.assertIn('실패 1(시도를 다 쓴 줄 1)', '\n'.join(logs.output))
        self.run_map(api, bad(), retry_failed=True)
        self.assertEqual(self.record(L4)['attempts'], 4)                                       # --retry-failed는 다 쓴 줄도 보냄

    def test_failed_cause_keeps_fallback_and_counts_attempt(self):   # 대체 답이 있는 줄이 FAILED로 끝나면 그 답 + 원인, 시도 1
        api = FakeApi({11: detail(11, [('필수', LF, RF)])})
        self.run_map(api, FakeLlm(True, None, {LF: ('cause', 'refusal')}))
        rec = self.record(LF)
        self.assertEqual((rec['status'], rec['categories'], rec['cause'], rec['attempts']), ('mapped', ['F'], 'refusal', 1))

    def test_refetched_posting_sends_only_lines_needing_work(self):   # R28
        self.preset(L4, F_FAILED, 'bad_output', 3)
        self.preset(L5, F_UNDECIDED, 'llm_off', 0)
        self.preset_index({11: [L4, L5]})
        api = FakeApi({11: detail(11, [('필수', L4, []), ('필수', L5, [])])})
        before = self.record(L4)
        fake = FakeLlm(True, None, {L5: ('ok', MAPPED_A)})
        self.run_map(api, fake)
        self.assertEqual(api.calls, [11])
        self.assertEqual(fake.calls, [[(line_key(L5), L5)]])
        self.assertEqual((self.record(L5)['source'], self.record(L5)['attempts']), ('llm', 1))
        self.assertEqual(self.record(L4), before)

    def test_needs_work_table(self):
        rec = lambda cause, attempts=0, mv=None, fields=F_UNDECIDED: lines.make_record(   # noqa: E731
            line_key(L4), fields, mv or self.mv, lines.now_iso(), cause=cause, attempts=attempts)
        failed = lambda cause, attempts: rec(cause, attempts, fields=F_FAILED)           # noqa: E731
        rows = [
            (None, False, False, True),
            (rec('llm_off', mv='2026-01-01.1/old'), False, False, True),   # mapVersion이 다르면 LLM과 무관하게 참
            (rec(None, fields=F_MAPPED, attempts=1), True, True, False),
            (rec('llm_off'), False, False, False),
            (rec('llm_off'), True, False, True),
            (rec('cap_reached'), True, False, True),
            (failed('bad_output', 2), True, False, True),
            (failed('bad_output', 3), True, False, False),
            (failed('bad_output', 3), True, True, True),
            (failed('api_error', 1), False, True, False),
        ]
        for r, usable, retry, want in rows:
            with self.subTest(cause=r and r['cause'], attempts=r and r['attempts'], usable=usable, retry=retry):
                self.assertEqual(mapping.needs_work(r, self.mv, usable, retry), want)

    def test_map_version_change_reclassifies(self):
        self.preset(L4, F_FAILED, 'bad_output', 3)
        self.preset_index({11: [L4]})
        api = FakeApi({11: detail(11, [('필수', L4, [])]), 12: detail(12, [('필수', L1, R1), ('우대', L5, [])])})
        self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, [12])
        api.calls.clear()
        with mock.patch.object(classify, 'RULES_VERSION', '2026-11-29.9'):
            fake = FakeLlm(True, None, {L4: ('ok', MAPPED_A), L5: ('cause', 'api_error')})
            rep = self.run_map(api, fake)
        new = f'{self.d.dict_version}/2026-11-29.9'
        self.assertEqual((api.calls, rep['mapVersion']), ([11, 12], new))
        self.assertEqual({self.record(t)['mapVersion'] for t in (L1, L4, L5)}, {new})
        self.assertEqual((self.record(L4)['attempts'], self.record(L5)['attempts'], self.record(L1)['attempts']), (1, 1, 0))

    def test_shared_line_classified_once(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L4, [])]), 12: detail(12, [('필수', L1, R1), ('우대', L4, [])])})
        seen = []
        real = classify.Rules.decide

        def spy(self_, text, requirements):
            seen.append(text)
            return real(self_, text, requirements)

        fake = FakeLlm(True, None)
        with mock.patch.object(classify.Rules, 'decide', spy):
            rep = self.run_map(api, fake)
        self.assertEqual(sorted(seen), sorted([L1, L4]))
        self.assertEqual(fake.calls, [[(line_key(L4), L4)]])
        self.assertEqual((rep['postings'], rep['lines']), (2, 2))

    def test_posting_handling_error_counted_and_others_continue(self):   # 판정: 모양이 틀린 공고 하나가 뒤 공고를 막지 않는다
        bad = [req('백엔드 프레임워크', '모두')]
        bad[0]['techs'] = ['Spring']                             # techs[]의 항목이 객체가 아님(상세 모양 검사는 지난다)
        api = FakeApi({11: detail(11, [('필수', L1, R1)]),
                       12: detail(12, [('필수', L2, []), ('필수', L5, bad)]),
                       13: detail(13, [('필수', L5, []), ('우대', L3, [])])})
        with self.assertLogs('mapping', 'INFO') as logs:
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(api.calls, [11, 12, 13])
        self.assertEqual(sorted(self.index()), ['11', '13'])     # 12는 색인에 없다(일부만 넣지 않음)
        self.assertIsNone(self.record(L2))                       # 12의 줄은 하나도 쓰지 않는다
        self.assertEqual(self.record(L5)['cause'], 'llm_off')    # 같은 줄이 뒤 공고에 있으면 그 공고에서 정한다
        self.assertEqual((rep['postingsFailed'], rep['postingsPending'], rep['postings'], rep['run']['complete']),
                         (1, 0, 2, False))
        out = '\n'.join(logs.output)
        self.assertEqual([line.split('mapping:', 1)[1] for line in logs.output if '처리 실패' in line],
                         ['공고 처리 실패 12: AttributeError'])
        for text in ALL_TEXTS:
            self.assertNotIn(text, out)
        self.assertNotIn('Spring', out)

    # 잠금·끊김
    def test_lock_fd_closed_when_flock_fails(self):   # flock이 실패하면(잠금 때문이 아니어도) 파일 설명자를 닫는다
        api = FakeApi({11: detail(11, [('필수', L1, R1)])})
        for error, raised in ((BlockingIOError(errno.EAGAIN, '합성'), mapping.Busy), (OSError(errno.ENOLCK, '합성'), OSError)):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.object(mapping.fcntl, 'flock', side_effect=error) as flock, \
                    mock.patch.object(mapping.os, 'close', wraps=os.close) as close:
                with self.assertRaises(raised) as cm:
                    mapping.run(self.root, api=api, llm=FakeLlm(False, 'llm_off'), defs=self.d, sleep=self.sleeps.append)
                self.assertIs(type(cm.exception), raised)
                self.assertEqual([c.args[0] for c in close.call_args_list], [flock.call_args.args[0]])
        self.assertEqual(api.calls, [])

    def test_busy_when_locked(self):
        opened = mock.Mock(side_effect=AssertionError('잠금 전에 LLM을 열면 안 됨'))
        api = FakeApi({11: detail(11, [('필수', L1, R1)])})
        with held_lock(os.path.join(self.root, '.mapping.lock')), mock.patch.object(mapping, 'open_llm', opened):
            with self.assertRaises(mapping.Busy):
                mapping.run(self.root, api=api, defs=self.d, sleep=self.sleeps.append)
        self.assertEqual((api.calls, opened.call_count), ([], 0))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'lines', 'report.json')))

    def test_worker_lock_does_not_block(self):   # .mapping.lock은 .worker.lock과 따로다
        api = FakeApi({11: detail(11, [('필수', L1, R1)])})
        with held_lock(os.path.join(self.root, '.worker.lock')):
            rep = self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertTrue(rep['run']['complete'])

    def test_open_llm_after_lock_by_default(self):   # 판정(Task 11): open_llm은 .mapping.lock을 잡은 뒤에만
        lock = os.path.join(self.root, '.mapping.lock')
        seen = []

        def opened(data_dir, d):
            seen.append((data_dir, d is self.d, can_lock(lock)))
            return llm.open_llm(data_dir, d, env={})              # 스위치 꺼짐 → Unusable(llm_off)
        api = FakeApi({11: detail(11, [('필수', L4, [])])})
        with mock.patch.object(mapping, 'open_llm', opened):
            rep = mapping.run(self.root, api=api, defs=self.d, sleep=self.sleeps.append)
        self.assertEqual(seen, [(self.root, True, False)])
        self.assertEqual((self.record(L4)['cause'], rep['llm']['capUsd'], rep['llm']['calls']), ('llm_off', 10.0, 0))
        self.assertTrue(can_lock(lock))

    def test_sigterm_flushes_index_and_report(self):
        api = FakeApi({11: detail(11, [('필수', L1, R1)]), 12: detail(12, [('필수', L2, [])])})

        def stop(pid):
            if pid == 12:
                raise SystemExit(143)
        api.on_detail = stop
        with self.assertRaises(SystemExit) as cm:
            self.run_map(api, FakeLlm(False, 'llm_off'))
        self.assertEqual(cm.exception.code, 143)
        self.assertEqual(sorted(self.index()), ['11'])
        rep = read_json(os.path.join(self.root, 'lines', 'report.json'))
        self.assertFalse(rep['run']['complete'])
        self.assertTrue(rep['run']['finishedAt'])
        self.assertEqual((rep['postings'], rep['lines']), (1, 1))
        self.assertEqual(rep['postingsPending'], 1)              # 끊긴 공고(12)는 받지 않은 공고다
        self.assertTrue(can_lock(os.path.join(self.root, '.mapping.lock')))

    def test_cut_counts_unfetched_postings_pending(self):   # 끊김: 처리하던 공고와 그 뒤 공고가 남은 공고다
        api = FakeApi({pid: detail(pid, [('필수', L1, R1)]) for pid in (11, 12, 13)})

        def stop(pid):
            if pid == 12:
                raise SystemExit(143)
        api.on_detail = stop
        with self.assertRaises(SystemExit), self.assertLogs('mapping', 'INFO') as logs:
            self.run_map(api, FakeLlm(False, 'llm_off'))
        rep = read_json(os.path.join(self.root, 'lines', 'report.json'))
        self.assertEqual((rep['postingsPending'], rep['postingsFailed'], rep['postings']), (2, 0, 1))
        self.assertIn('공고 실패 0, 남은 공고 2', '\n'.join(logs.output))

    def test_cut_in_last_batch_leaves_no_unfetched_posting(self):   # 다 받은 뒤 마지막 묶음에서 끊기면 남은 공고는 0
        api = FakeApi({11: detail(11, [('필수', L4, [])])})
        with self.assertRaises(SystemExit):
            self.run_map(api, FakeLlm(True, None, error=SystemExit(143)))
        rep = read_json(os.path.join(self.root, 'lines', 'report.json'))
        self.assertEqual((rep['postingsPending'], rep['postings'], rep['run']['complete']), (0, 0, False))
        self.assertIsNone(self.record(L4))

    def test_cut_run_drops_unsent_batch(self):   # 끊기면 묶음에 남은 줄은 기록하지 않고, 그 공고는 색인에 넣지 않는다
        api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L4, [])]), 12: detail(12, [('필수', L5, [])])})

        def stop(pid):
            if pid == 12:
                raise SystemExit(143)
        api.on_detail = stop
        fake = FakeLlm(True, None)
        with self.assertRaises(SystemExit):
            self.run_map(api, fake)
        self.assertEqual((fake.calls, self.record(L4)), ([], None))
        self.assertEqual(self.index(), {})                       # 11의 줄 L4가 아직 기록이 없다
        self.assertEqual(self.record(L1)['status'], 'mapped')
        api.on_detail, api.calls = None, []
        fake = FakeLlm(True, None)
        rep = self.run_map(api, fake)
        self.assertEqual(api.calls, [11, 12])
        self.assertEqual(fake.calls, [[(line_key(L4), L4), (line_key(L5), L5)]])
        self.assertEqual((self.record(L4)['attempts'], rep['postings'], rep['run']['complete']), (1, 2, True))

    def test_batch_flush_indexes_waiting_postings(self):   # BATCH마다 보내고, 묶음을 기다리던 공고는 보낸 뒤 색인에 들어간다
        api = FakeApi({11: detail(11, [('필수', L4, [])]), 12: detail(12, [('필수', L5, [])]), 13: detail(13, [('필수', L6, [])])})
        fake = FakeLlm(True, None)
        seen = []
        api.on_detail = lambda pid: seen.append(sorted(self.index() or ()))
        with mock.patch.object(mapping, 'BATCH', 2), mock.patch.object(mapping, 'INDEX_FLUSH', 1):
            rep = self.run_map(api, fake)
        self.assertEqual([len(b) for b in fake.calls], [2, 1])
        self.assertEqual(seen, [[], [], ['11', '12']])
        self.assertEqual((rep['postings'], rep['bySource']['llm']), (3, 3))

    # CONTRACT.md의 lineKey 표
    def test_contract_line_key_table_matches_vectors(self):   # A2의 VECTORS 전부, 같은 차례, 이스케이프로만
        with open(CONTRACT, encoding='utf-8') as f:
            body = f.read()
        self.assertEqual(body.count('\n## 공고 줄 기록 (lines/)\n'), 1)
        section = body.split('\n## 공고 줄 기록 (lines/)\n', 1)[1].split('\n## ', 1)[0]
        row = re.compile(r'^\| (\d+) \| `(".*")`(의 NFD)? \| (?:`([0-9a-f]{64})`|키 없음) \|$')
        table = []
        for line in section.split('\n'):
            m = row.match(line)
            if m:
                text = ast.literal_eval(m.group(2))
                if m.group(3):
                    text = unicodedata.normalize('NFD', text)
                table.append((int(m.group(1)), text, m.group(4)))
        self.assertEqual([n for n, _, _ in table], list(range(1, len(VECTORS) + 1)))
        self.assertEqual([(t, k) for _, t, k in table], VECTORS)
        for _, text, key in table:
            self.assertEqual(line_key(text), key)

    def test_contract_report_example_matches_written_report(self):   # CONTRACT의 report.json 예의 칸·값 꼴이 쓰는 보고서와 같다
        with open(CONTRACT, encoding='utf-8') as f:
            section = f.read().split('\n## 공고 줄 기록 (lines/)\n', 1)[1]
        example = json.loads(re.search(r'```json\n(\{"schema": "lv-stat-report/1".*?)\n```', section, re.S).group(1))
        api = FakeApi({11: detail(11, [('필수', L1, R1)])})
        with mock.patch.object(mapping, 'open_llm', lambda data_dir, d: llm.open_llm(data_dir, d, env={})):
            rep = mapping.run(self.root, api=api, defs=self.d, sleep=self.sleeps.append)
        for part in (None, 'byStatus', 'bySource', 'byCategory', 'byCause', 'llm', 'run'):
            with self.subTest(part=part):
                ex, got = (example, rep) if part is None else (example[part], rep[part])
                self.assertEqual(set(ex), set(got))
        for k, v in rep['llm'].items():
            if k != 'byModel':
                with self.subTest(llm=k):
                    self.assertIs(type(example['llm'][k]), type(v))
        self.assertEqual(example['llm']['capUsd'], llm.CAP_USD)


if __name__ == '__main__':
    unittest.main()

"""llm.py(LLM으로 남은 줄 분류) 시험.

- 가짜 client(FakeClient)와 가짜 anthropic 모듈(fake_sdk)만 쓴다. 네트워크와 진짜 SDK는 쓰지 않는다. 진짜 SDK 시험은 A11의
  tests/test_llm_*.py에만 있으므로 이 파일 이름은 test_llm으로 시작하지 않는다.
- 진짜 정의(defs/techs.json)를 setUpClass에서 한 번 읽는다. 줄 글은 모두 지어낸 것이다. 공고 글은 쓰지 않는다.
- 키는 지어낸 FAKE_KEY뿐이다. 진짜 키 파일·.env는 읽지 않는다.
- reply(...)는 SDK 답 모양(model·usage·stop_reason·content = [thinking, text])이다. answer_all(model, **usage)는 user 메시지의
  id마다 결과 하나(result: categories ['B'])로 답하는 함수다. model이 None이면 요청한 모델로 답한다.
- FakeClient는 부를 때마다 kw와 그때의 누계를 적고 replies를 차례로 돌려준다(함수면 kw로 부르고, 예외면 낸다). replies가 다
  떨어지면 요청한 모델로 모든 id에 답한다. 부른 수는 시험마다 정확히 센다.
- 값(비용)의 기대값은 claude-api 스킬의 값표·캐시 배수로 손으로 셈한 것이다(Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50,
  100K 토큰을 넘는 Haiku 프롬프트 $0.50/$2.50, 캐시 쓰기 1.25배, 읽기 Sonnet 0.05배·Haiku 0.1배).
- 실패하는 호출은 로그 경고를 남기므로 그런 시험은 assertLogs('llm', 'WARNING')로 받는다(시험 출력을 깨끗하게).
"""
import contextlib
import io
import json
import logging
import os
import shutil
import stat
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import classify  # noqa: E402
import defs  # noqa: E402
import lines  # noqa: E402
import llm  # noqa: E402

HEAD = '다음 줄들을 분류해 results에 id마다 하나씩 넣어라.'
DAY = '2026-11-28'
FAKE_KEY = 'sk-test-fake'
ON = {'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': FAKE_KEY}
ENTRY_KEYS = {'calls', 'timeouts', 'inputTokens', 'outputTokens', 'cacheWriteTokens', 'cacheReadTokens', 'usd'}
TOTAL_KEYS = ENTRY_KEYS | {'byModel', 'capUsd', 'capReached'}   # A9가 report.json의 llm에 옮기는 칸(C2)


def key(i):
    return f'{i:064x}'


K1, K2, K3, K4 = key(1), key(2), key(3), key(4)


def result(i, **over):
    out = {'id': i, 'categories': ['B'], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False, 'exclude': 'no'}
    out.update(over)
    return out


def reply(results, model=llm.SONNET, it=1000, ot=200, cw=None, cr=None, stop='end_turn'):
    """SDK 답 모양. results가 글이면 그 글을 text 블록에 그대로 넣는다."""
    text = results if isinstance(results, str) else json.dumps({'results': results}, ensure_ascii=False)
    usage = SimpleNamespace(input_tokens=it, output_tokens=ot, cache_creation_input_tokens=cw, cache_read_input_tokens=cr)
    return SimpleNamespace(model=model, usage=usage, stop_reason=stop,
                           content=[SimpleNamespace(type='thinking', thinking='', signature='합성'),
                                    SimpleNamespace(type='text', text=text)])


def sent(kw):
    """요청의 user 메시지에 든 (id, 글) 목록."""
    body = kw['messages'][0]['content'].split('\n', 1)[1]
    return [(x['id'], x['text']) for x in json.loads(body)]


def answer_all(model=None, **usage):
    def answer(**kw):
        return reply([result(i) for i, _ in sent(kw)], model=kw['model'] if model is None else model, **usage)
    return answer


class FakeError(Exception):
    """HTTP 상태(status_code)가 있는 SDK 오류 흉내."""

    def __init__(self, status, text='합성 오류'):
        super().__init__(text)
        self.status_code = status


class FakeTimeout(Exception):
    """클라이언트 시간 초과 흉내(status_code 없음)."""


class FakeClient:
    def __init__(self, spend, replies=()):
        self.spend = spend
        self.replies = list(replies)
        self.calls, self.spent = [], []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        self.spent.append(self.spend.total_usd())
        r = self.replies.pop(0) if self.replies else answer_all()
        if isinstance(r, BaseException):
            raise r
        return r(**kw) if callable(r) else r


def fake_sdk(fail=None):
    """가짜 anthropic 모듈: Anthropic(**kw)는 kw를 made에 적고(fail이 있으면 그것을 낸다), APITimeoutError가 있다."""
    mod = types.ModuleType('anthropic')
    made = []

    class APITimeoutError(Exception):
        pass

    class Anthropic:
        def __init__(self, **kw):
            made.append(kw)
            if fail is not None:
                raise fail
            self.messages = None

    mod.Anthropic, mod.APITimeoutError, mod.made = Anthropic, APITimeoutError, made
    return mod


def preset_spend(path, total):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'schema': 'lv-stat-spend/1', 'totalUsd': total, 'byModel': {}, 'days': {}}, f)


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


@contextlib.contextmanager
def all_output():
    """root 로거(DEBUG부터)·stdout·stderr로 나간 글을 모두 모은다."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    root = logging.getLogger()
    old = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            yield buf
    finally:
        root.removeHandler(handler)
        root.setLevel(old)


class LlmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = defs.load()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lv-llm-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.spend_path = os.path.join(self.tmp, 'llm-spend.json')
        self.sleeps = []
        self.client, self.h = self.fresh(None)

    def fresh(self, preset, replies=()):
        """새 비용 기록(preset이 있으면 그 누계로 쓴 파일, None이면 있는 파일 그대로)·가짜 client·Llm. 기다림 기록은 비운다."""
        if preset is not None:
            preset_spend(self.spend_path, preset)
        spend = llm.SpendLog(self.spend_path)
        client = FakeClient(spend, replies)
        self.sleeps.clear()
        h = llm.Llm(client, self.d, spend, sleep=self.sleeps.append, today=lambda: DAY, timeout_errors=(FakeTimeout,))
        return client, h

    def logs(self):
        return self.assertLogs('llm', 'WARNING')

    def assertEntry(self, entry, want):
        self.assertEqual(set(entry), ENTRY_KEYS)
        self.assertEqual({k: v for k, v in entry.items() if k != 'usd'}, {k: v for k, v in want.items() if k != 'usd'})
        self.assertAlmostEqual(entry['usd'], want['usd'], places=9)

    # 요청 모양

    def test_request_shape(self):   # 누계 0 → Sonnet
        out = self.h.classify([(K1, '합성 줄 하나')]); kw = self.client.calls[0]
        self.assertEqual((kw['model'], kw['max_tokens']), ('claude-sonnet-5-5', 8000))
        self.assertEqual(kw['output_config'], {'effort': 'low', 'format': {'type': 'json_schema', 'schema': llm.schema(self.d)}})
        self.assertEqual(kw['system'], [{'type': 'text', 'text': llm.build_system(self.d), 'cache_control': {'type': 'ephemeral'}}])
        self.assertNotIn('합성 줄 하나', kw['system'][0]['text'])
        self.assertIsInstance(kw['messages'][0]['content'], str)                 # user 메시지에는 캐시 표시가 없다
        self.assertIn('"text": "합성 줄 하나"', kw['messages'][0]['content'])
        for k in ('temperature', 'top_p', 'top_k', 'thinking', 'tool_choice', 'tools', 'fallbacks', 'betas', 'cache_control'):
            self.assertNotIn(k, kw)
        self.assertEqual(out[K1][0], 'ok')
        self.assertEqual(set(kw), {'model', 'max_tokens', 'system', 'messages', 'output_config'})   # 그 밖의 칸(머리·extra_body 등) 없음
        self.assertEqual(kw['messages'], [{'role': 'user', 'content': llm.user_message([(0, '합성 줄 하나')])}])
        self.assertEqual(llm.user_message([(0, '합성 줄 하나'), (1, '둘째 "줄"')]),
                         HEAD + '\n[{"id": 0, "text": "합성 줄 하나"}, {"id": 1, "text": "둘째 \\"줄\\""}]')
        self.assertEqual(out, {K1: ('ok', result(0))})

    def test_batches_of_20(self):   # 45줄 → 부른 묶음 크기 [20, 20, 5], id는 묶음마다 0부터
        items = [(key(i), f'합성 줄 {i}') for i in range(45)]
        out = self.h.classify(items)
        self.assertEqual([len(sent(kw)) for kw in self.client.calls], [20, 20, 5])
        self.assertEqual([[i for i, _ in sent(kw)] for kw in self.client.calls], [list(range(20)), list(range(20)), list(range(5))])
        self.assertEqual([t for kw in self.client.calls for _, t in sent(kw)], [t for _, t in items])
        self.assertEqual(out, {k: ('ok', result(n % 20)) for n, (k, _) in enumerate(items)})

    def test_schema_shape(self):   # 칸 이름 results, 모든 칸 required, additionalProperties false, enum은 정의에서
        s = llm.schema(self.d)
        self.assertEqual((s['type'], s['required'], s['additionalProperties'], set(s['properties'])),
                         ('object', ['results'], False, {'results'}))
        self.assertEqual(s['properties']['results']['type'], 'array')
        item = s['properties']['results']['items']
        fields = ['id', 'categories', 'names', 'kinds', 'branches', 'aiTool', 'exclude']
        self.assertEqual((item['type'], item['required'], list(item['properties']), item['additionalProperties']),
                         ('object', fields, fields, False))
        p = item['properties']
        kinds = [k for k, row in self.d.kinds.items() if row['categories']]
        self.assertNotIn('other', kinds)
        self.assertEqual(p['id'], {'type': 'integer'})
        self.assertEqual(p['categories'], {'type': 'array', 'items': {'type': 'string', 'enum': list(defs.CODES)}})
        self.assertEqual(p['names'], {'type': 'array', 'items': {'type': 'string'}})
        self.assertEqual(p['kinds'], {'type': 'array', 'items': {'type': 'string', 'enum': kinds}})
        self.assertEqual(p['branches'], {'type': 'array', 'items': {
            'type': 'object', 'properties': {'branch': {'type': 'string', 'enum': list(defs.BRANCHES)},
                                             'category': {'type': 'string', 'enum': list(defs.CODES)}},
            'required': ['branch', 'category'], 'additionalProperties': False}})
        self.assertEqual(p['aiTool'], {'type': 'boolean'})
        self.assertEqual(p['exclude'], {'type': 'string', 'enum': ['no', 'none', 'qsh']})
        self.assertEqual(json.loads(json.dumps(s)), s)

    # 다시 부르기

    def test_retry_three_times_then_failed(self):   # 429·5xx·529·연결 끊김 → 4번 부름, 기다림 [2, 4, 8], 모두 api_error, 값 기록 0
        for err in (FakeError(529), FakeError(429), FakeError(500), ConnectionError('합성 연결 끊김')):
            with self.subTest(err=repr(err)):
                client, h = self.fresh(0.0, [err] * 10)
                with self.logs():
                    out = h.classify([(K1, '줄 가'), (K2, '줄 나')])
                self.assertEqual(len(client.calls), 4)
                self.assertEqual(self.sleeps, [2, 4, 8])
                self.assertEqual(out, {K1: ('cause', 'api_error'), K2: ('cause', 'api_error')})
                self.assertEqual((h.totals()['calls'], h.totals()['timeouts'], h.usable, h.cause), (0, 0, True, None))
                self.assertIn('api_error', lines.FAILED)

    def test_bad_json_retried_and_spent(self):   # 깨진 답도 값을 냈으니 기록하고, 기다리지 않고 다시
        client, h = self.fresh(0.0, [reply('not json'), answer_all(llm.SONNET)])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual(out, {K1: ('ok', result(0))})
        self.assertEqual((h.spend.totals()['calls'], len(client.calls), self.sleeps), (2, 2, []))
        client, h = self.fresh(0.0, [reply('not json')] * 10)
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual((len(client.calls), out, h.totals()['calls'], self.sleeps), (4, {K1: ('cause', 'bad_output')}, 4, []))

    def test_missing_ids_retried_only(self):   # 첫 답이 id 0만 → 둘째 요청의 줄은 id 1 하나
        client, h = self.fresh(0.0, [reply([result(0)]), answer_all(llm.SONNET)])
        with self.logs():
            out = h.classify([(K1, '줄 가'), (K2, '줄 나')])
        self.assertEqual([sent(kw) for kw in client.calls], [[(0, '줄 가'), (1, '줄 나')], [(1, '줄 나')]])
        self.assertEqual(out, {K1: ('ok', result(0)), K2: ('ok', result(1))})
        self.assertEqual(self.sleeps, [])

    def test_max_tokens_retried_as_bad_output(self):   # max_tokens인 답은 읽지 않고 bad_output으로 다시 한다
        cut = reply([result(0, categories=['L'])], stop='max_tokens')
        client, h = self.fresh(0.0, [cut, answer_all(llm.SONNET)])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual((len(client.calls), out, h.totals()['calls'], self.sleeps), (2, {K1: ('ok', result(0))}, 2, []))
        client, h = self.fresh(0.0, [cut] * 10)
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual((len(client.calls), out), (4, {K1: ('cause', 'bad_output')}))

    def test_sonnet_refusal_goes_once_to_haiku(self):
        client, h = self.fresh(0.0, [reply([], model=llm.SONNET, stop='refusal'), answer_all(llm.HAIKU)])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET, llm.HAIKU])
        self.assertEqual((out, self.sleeps), ({K1: ('ok', result(0))}, []))
        by = h.totals()['byModel']
        self.assertEqual((set(by), by[llm.SONNET]['calls'], by[llm.HAIKU]['calls']), ({llm.SONNET, llm.HAIKU}, 1, 1))
        # 그 묶음은 그 뒤 Haiku만 쓴다
        client, h = self.fresh(0.0, [reply([], stop='refusal'), reply('not json', model=llm.HAIKU), answer_all(llm.HAIKU)])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET, llm.HAIKU, llm.HAIKU])
        self.assertEqual(out, {K1: ('ok', result(0))})
        # Haiku로 한 번 더 보낸 것은 다시 하기 횟수에 넣지 않는다: 거절 1 + 1 + RETRIES번
        client, h = self.fresh(0.0, [reply([], stop='refusal')] + [FakeError(529)] * 10)
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET] + [llm.HAIKU] * 4)
        self.assertEqual((out, self.sleeps), ({K1: ('cause', 'api_error')}, [2, 4, 8]))

    def test_haiku_refusal_fails_at_once(self):   # 누계 5.0(Sonnet이 맞지 않음) → Haiku가 거절 → 1번 부름, refusal
        client, h = self.fresh(5.0, [reply([], model=llm.HAIKU, stop='refusal')])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.HAIKU])
        self.assertEqual((out, h.usable, self.sleeps), ({K1: ('cause', 'refusal')}, True, []))
        self.assertIn('refusal', lines.FAILED)

    def test_refusal_twice_fails(self):   # refusal(sonnet), refusal(haiku) → 반으로 나눠 줄마다 Haiku → 그래도 거절이면 refusal
        client, h = self.fresh(0.0, [reply([], model=llm.SONNET, stop='refusal')] + [reply([], model=llm.HAIKU, stop='refusal')] * 3)
        with self.logs():
            out = h.classify([(K1, '줄 가'), (K2, '줄 나')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET, llm.HAIKU, llm.HAIKU, llm.HAIKU])
        self.assertEqual([sent(kw) for kw in client.calls], [[(0, '줄 가'), (1, '줄 나')]] * 2 + [[(0, '줄 가')], [(0, '줄 나')]])
        self.assertEqual((out, self.sleeps), ({K1: ('cause', 'refusal'), K2: ('cause', 'refusal')}, []))
        self.assertEqual(h.totals()['calls'], 4)

    # 최종 검토 고침 4: 거절은 묶음이 아니라 그 줄만(설계). 거절된 묶음은 반으로 나눠(줄 하나까지) 다시 보낸다

    @staticmethod
    def refuse_if(bad):
        """bad 글이 든 요청은 거절하고(요청 모델로), 아니면 모든 id에 답한다."""
        def answer(**kw):
            if any(t == bad for _, t in sent(kw)):
                return reply([], model=kw['model'], stop='refusal')
            return answer_all()(**kw)
        return answer

    def test_refusal_split_down_to_the_line(self):   # 셋 중 한 줄만 거절 → 그 줄만 refusal, 나머지는 ok
        client, h = self.fresh(0.0, [self.refuse_if('나쁜 줄')] * 20)
        with self.logs():
            out = h.classify([(K1, '줄 가'), (K2, '나쁜 줄'), (K3, '줄 다')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET] + [llm.HAIKU] * 5)   # 반쪽은 Haiku만(그 묶음은 이미 Haiku만 쓴다)
        self.assertEqual([sent(kw) for kw in client.calls],
                         [[(0, '줄 가'), (1, '나쁜 줄'), (2, '줄 다')]] * 2 + [[(0, '줄 가'), (1, '나쁜 줄')], [(0, '줄 가')],
                                                                         [(0, '나쁜 줄')], [(0, '줄 다')]])
        self.assertEqual(out, {K1: ('ok', result(0)), K2: ('cause', 'refusal'), K3: ('ok', result(0))})
        self.assertEqual((h.totals()['calls'], h.usable, self.sleeps), (6, True, []))
        for kw, spent in zip(client.calls, client.spent):   # 나눈 호출도 부르기 전마다 '누계 + 이번 호출 상한'으로 모델을 골랐다
            bound = llm.call_bound_usd(kw['model'], h.prompt_bytes(sent(kw)))
            self.assertLessEqual(spent + bound, llm.SONNET_UNTIL_USD if kw['model'] == llm.SONNET else llm.CAP_USD)
        # 큰 묶음: 20줄 중 한 줄 → 그 줄만 refusal
        items = [(key(i), f'합성 줄 {i:02d}') for i in range(20)]
        client, h = self.fresh(0.0, [self.refuse_if('합성 줄 13')] * 40)
        with self.logs():
            out = h.classify(items)
        self.assertEqual((len(out), {k for k, v in out.items() if v[0] != 'ok'}), (20, {key(13)}))
        self.assertEqual(out[key(13)], ('cause', 'refusal'))
        self.assertEqual(len(client.calls), 2 + 2 * 4)                 # Sonnet·Haiku 한 번씩 + 거절된 반쪽마다 두 개씩 네 층(20→10→5→2→1)

    def test_refusal_split_stops_at_the_cap(self):   # 나눈 호출 전에도 비용 상한을 본다: 상한에 닿으면 남은 줄은 cap_reached
        items = [(K1, '줄 가'), (K2, '나쁜 줄'), (K3, '줄 다')]
        pb = self.h.prompt_bytes([(i, t) for i, (_, t) in enumerate(items)])
        b = llm.call_bound_usd(llm.HAIKU, pb)
        client, h = self.fresh(llm.CAP_USD - b - 1e-9, [self.refuse_if('나쁜 줄')] * 10)   # Sonnet은 맞지 않음, Haiku 한 번만 맞음
        with self.logs():
            out = h.classify(items)
        self.assertEqual([kw['model'] for kw in client.calls], [llm.HAIKU])   # 거절 답 값(0.0002)을 더하면 반쪽의 상한이 맞지 않는다
        self.assertEqual(out, {K1: ('cause', 'cap_reached'), K2: ('cause', 'cap_reached'), K3: ('cause', 'cap_reached')})
        self.assertEqual((h.usable, h.cause), (False, 'cap_reached'))
        self.assertLessEqual(client.spent[0] + b, llm.CAP_USD)

    def test_401_disables(self):   # 401·403 → key_rejected로 멈춤(다음 묶음·다음 classify도 부르지 않음)
        for status in (401, 403):
            with self.subTest(status=status), mock.patch.object(llm, 'BATCH', 2):
                client, h = self.fresh(0.0, [FakeError(status)] * 3)
                with self.logs():
                    out = h.classify([(K1, '줄 가'), (K2, '줄 나'), (K3, '줄 다')])
                self.assertEqual(len(client.calls), 1)
                self.assertEqual(out, {k: ('cause', 'key_rejected') for k in (K1, K2, K3)})
                self.assertEqual((h.usable, h.cause, self.sleeps), (False, 'key_rejected', []))
                self.assertEqual(h.classify([(K4, '줄 라')]), {K4: ('cause', 'key_rejected')})
                self.assertEqual(len(client.calls), 1)
                self.assertIn('key_rejected', lines.UNAVAILABLE)

    def test_400_no_retry(self):   # 400·404·413·422 → 다시 하지 않고 api_error. 쓸 수 있음은 그대로라 다음 묶음은 보낸다
        for status in (400, 404, 413, 422):
            with self.subTest(status=status), mock.patch.object(llm, 'BATCH', 2):
                client, h = self.fresh(0.0, [FakeError(status), answer_all(llm.SONNET)])
                with self.logs():
                    out = h.classify([(K1, '줄 가'), (K2, '줄 나'), (K3, '줄 다')])
                self.assertEqual((len(client.calls), self.sleeps), (2, []))
                self.assertEqual(out, {K1: ('cause', 'api_error'), K2: ('cause', 'api_error'), K3: ('ok', result(0))})
                self.assertEqual((h.usable, h.cause), (True, None))

    # 비용 기록

    def test_spend_log_by_model(self):
        self.h.classify([(K1, '줄 가')]); self.h.classify([(K2, '줄 나')])
        want = {'calls': 2, 'timeouts': 0, 'inputTokens': 2000, 'outputTokens': 400, 'cacheWriteTokens': 0,
                'cacheReadTokens': 0, 'usd': 0.008}
        data = read_json(self.spend_path)
        self.assertEqual((set(data), data['schema']), ({'schema', 'totalUsd', 'byModel', 'days'}, 'lv-stat-spend/1'))
        self.assertAlmostEqual(data['totalUsd'], 0.008, places=9)
        self.assertEqual(list(data['byModel']), ['claude-sonnet-5-5'])
        self.assertEntry(data['byModel']['claude-sonnet-5-5'], want)
        self.assertEqual(list(data['days']), [DAY])
        self.assertEntry(data['days'][DAY], want)
        self.assertEqual(stat.S_IMODE(os.stat(self.spend_path).st_mode), 0o600)
        t = self.h.totals()
        self.assertEqual({k: t[k] for k in ENTRY_KEYS - {'usd'}}, {k: want[k] for k in ENTRY_KEYS - {'usd'}})
        self.assertAlmostEqual(t['usd'], 0.008, places=9)
        self.assertAlmostEqual(llm.SpendLog(self.spend_path).total_usd(), 0.008, places=9)   # 파일에서 다시 읽어도 같은 누계

    def test_cache_tokens_booked(self):   # R32: usage의 캐시 칸을 배수로 값 매김
        client, h = self.fresh(0.0, [answer_all(llm.SONNET, cw=10_000), answer_all(llm.SONNET, cr=10_000)])
        h.classify([(K1, '줄 가')]); h.classify([(K2, '줄 나')])
        self.assertEntry(h.totals()['byModel'][llm.SONNET],
                         {'calls': 2, 'timeouts': 0, 'inputTokens': 2000, 'outputTokens': 400, 'cacheWriteTokens': 10000,
                          'cacheReadTokens': 10000, 'usd': 0.034})   # 0.029 + 0.005. 다른 쪽 캐시 칸(None)은 0
        self.assertEqual((h.totals()['cacheWriteTokens'], h.totals()['cacheReadTokens']), (10000, 10000))

        def bare(**kw):   # usage에 캐시 칸이 아예 없는 답
            r = answer_all(llm.SONNET)(**kw)
            r.usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
            return r
        client.replies.append(bare)
        h.classify([(K3, '줄 다')])
        self.assertEntry(h.totals()['byModel'][llm.SONNET],
                         {'calls': 3, 'timeouts': 0, 'inputTokens': 3000, 'outputTokens': 600, 'cacheWriteTokens': 10000,
                          'cacheReadTokens': 10000, 'usd': 0.038})

    def test_timeout_books_call_bound(self):   # R31
        pb = self.h.prompt_bytes([(0, '줄 가')]); bs, bh = llm.call_bound_usd(llm.SONNET, pb), llm.call_bound_usd(llm.HAIKU, pb)
        # 시간 초과 다음 답 → 2번 부름, 기다림 [2], ok, 상한 + 답 값
        client, h = self.fresh(0.0, [FakeTimeout('합성'), answer_all(llm.SONNET)])
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        t = h.totals()
        self.assertEqual((len(client.calls), self.sleeps, out, t['calls'], t['timeouts']), (2, [2], {K1: ('ok', result(0))}, 1, 1))
        self.assertAlmostEqual(t['usd'], bs + 0.004, places=9)
        self.assertEqual((t['byModel'][llm.SONNET]['timeouts'], read_json(self.spend_path)['days'][DAY]['timeouts']), (1, 1))
        # 시간 초과 계속 → 4번 부름, 모두 api_error, 상한 4번
        client, h = self.fresh(0.0, [FakeTimeout('합성')] * 10)
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        t = h.totals()
        self.assertEqual((len(client.calls), out, t['timeouts'], t['calls'], t['inputTokens']), (4, {K1: ('cause', 'api_error')}, 4, 0, 0))
        self.assertAlmostEqual(t['usd'], 4 * bs, places=9)
        # 상한을 더한 누계로 다시 고른다
        client, h = self.fresh(5 - bs - 1e-9, [FakeTimeout('합성'), answer_all(None)])
        with self.logs():
            h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET, llm.HAIKU])
        # Sonnet이 맞지 않는 누계에서 시간 초과 → 상한을 더하면 Haiku도 맞지 않아 멈춤
        client, h = self.fresh(10 - bh - 1e-9, [FakeTimeout('합성')] * 10)
        with self.logs():
            out = h.classify([(K1, '줄 가')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.HAIKU])
        self.assertEqual((out, h.usable, h.cause), ({K1: ('cause', 'cap_reached')}, False, 'cap_reached'))
        self.assertLessEqual(h.spend.total_usd(), 10)

    def test_cost_booked_from_response_model(self):
        client, h = self.fresh(0.0, [answer_all(llm.HAIKU), answer_all('claude-unknown')])
        h.classify([(K1, '줄 가')]); h.classify([(K2, '줄 나')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.SONNET, llm.SONNET])   # 고른 모델은 Sonnet
        by = h.totals()['byModel']
        self.assertEqual(set(by), {'claude-haiku-5-5', 'claude-unknown'})
        self.assertAlmostEqual(by['claude-haiku-5-5']['usd'], 0.0002, places=9)
        self.assertAlmostEqual(by['claude-unknown']['usd'], 0.004, places=9)   # 모르는 이름은 Sonnet 값

    def test_switches_to_haiku_at_5_usd(self):   # R1
        pb = self.h.prompt_bytes([(0, '줄 가')]); b = llm.call_bound_usd(llm.SONNET, pb)
        for preset, want in ((5.0 - b - 1e-9, llm.SONNET), (5.0 - b + 1e-9, llm.HAIKU)):
            with self.subTest(preset=preset):
                client, h = self.fresh(preset); h.classify([(K1, '줄 가')]); self.assertEqual(client.calls[0]['model'], want)

        def big(**kw):   # 상한에 가까운 답: 캐시 쓰기 = system 바이트, 입력 = user 바이트, 출력 = MAX_TOKENS, 모델 = 요청 모델
            return reply([result(i) for i, _ in sent(kw)], model=kw['model'], it=len(kw['messages'][0]['content'].encode()),
                         ot=llm.MAX_TOKENS, cw=len(kw['system'][0]['text'].encode()))
        client, h = self.fresh(4.5, [big] * 6)
        out = h.classify([(key(i), f'합성 줄 {i:03d}') for i in range(120)])
        self.assertEqual(len(client.calls), 6)
        self.assertTrue(all(v[0] == 'ok' for v in out.values()))
        models = [kw['model'] for kw in client.calls]
        for kw, spent in zip(client.calls, client.spent):
            bound = llm.call_bound_usd(kw['model'], h.prompt_bytes(sent(kw)))
            self.assertLessEqual(spent + bound, llm.SONNET_UNTIL_USD if kw['model'] == llm.SONNET else llm.CAP_USD)
        self.assertEqual(models, sorted(models, key=[llm.SONNET, llm.HAIKU].index))   # Sonnet…Haiku…(되돌아가지 않음)
        self.assertEqual(set(models), {llm.SONNET, llm.HAIKU})
        self.assertLessEqual(h.totals()['byModel'][llm.SONNET]['usd'], 5.0)

    def test_cap_never_exceeded(self):   # Review Focus 4
        pb = self.h.prompt_bytes([(0, '줄 가'), (1, '줄 나')]); b = llm.call_bound_usd(llm.HAIKU, pb)
        with mock.patch.object(llm, 'BATCH', 2):
            client, h = self.fresh(llm.CAP_USD - b - 1e-9, [answer_all(llm.HAIKU, it=90_000, ot=8000)] * 4)   # Sonnet은 맞지 않음
            with self.logs():
                out = h.classify([(K1, '줄 가'), (K2, '줄 나'), (K3, '줄 다'), (K4, '줄 라')])
        self.assertEqual([kw['model'] for kw in client.calls], [llm.HAIKU])   # 답 값 0.013은 상한보다 커서 다음 묶음은 맞지 않음
        self.assertEqual(out, {K1: ('ok', result(0)), K2: ('ok', result(1)), K3: ('cause', 'cap_reached'),
                               K4: ('cause', 'cap_reached')})
        self.assertEqual((h.usable, h.cause), (False, 'cap_reached'))
        for kw, spent in zip(client.calls, client.spent):
            self.assertLessEqual(spent + llm.call_bound_usd(kw['model'], h.prompt_bytes(sent(kw))), llm.CAP_USD)
        self.assertLessEqual(h.spend.total_usd(), llm.CAP_USD + 0.013)
        self.assertTrue(h.totals()['capReached'])
        self.assertEqual(h.classify([(K1, '줄 가')]), {K1: ('cause', 'cap_reached')})
        self.assertEqual(len(client.calls), 1)
        self.assertIn('cap_reached', lines.UNAVAILABLE)

    def test_totals_shape_for_report(self):   # A9가 report.json의 llm에 옮기는 칸(C2)
        self.h.classify([(K1, '줄 가')])
        t = self.h.totals()
        self.assertEqual(set(t), TOTAL_KEYS)
        self.assertEqual((t['calls'], t['capUsd'], t['capReached'], set(t['byModel'][llm.SONNET])), (1, 10, False, ENTRY_KEYS))
        off = llm.open_llm(self.tmp, self.d, env={})   # 같은 비용 기록 파일을 읽는다
        t = off.totals()
        self.assertEqual((set(t), t['calls'], t['capReached']), (TOTAL_KEYS, 1, False))
        with self.assertRaises(ValueError):
            llm.Unusable('api_error', llm.SpendLog(self.spend_path), 0)   # Unusable의 원인은 UNAVAILABLE 안만

    def test_line_text_not_in_logs_or_spend_file(self):   # 머리 설명 ③: 줄 글은 요청에만 담긴다
        text = '합성 비밀 줄 글'
        client, h = self.fresh(0.0, [FakeError(529, text), FakeTimeout(text), reply([], stop='refusal'),
                                     reply(text, model=llm.HAIKU), reply([], model=llm.HAIKU, stop='refusal')])
        with self.logs() as cm:
            out = h.classify([(K1, text)])
        self.assertEqual((len(client.calls), out), (5, {K1: ('cause', 'refusal')}))
        self.assertTrue(cm.records)
        for record in cm.records:
            self.assertNotIn(text, record.getMessage())
        with open(self.spend_path, encoding='utf-8') as f:
            self.assertNotIn(text, f.read())

    # LLM 쓸 수 있는지(open_llm)

    def test_switch_and_key_checked_before_import(self):   # Review Focus 4, LLM 스위치
        with mock.patch.dict(sys.modules, {'anthropic': None}):
            for env, cause in (({}, 'llm_off'), ({'LV_LLM_ENABLED': 'off', 'ANTHROPIC_API_KEY': 'sk-test-fake'}, 'llm_off'),
                               ({'LV_LLM_ENABLED': 'ON', 'ANTHROPIC_API_KEY': 'sk-test-fake'}, 'llm_off'),
                               ({'LV_LLM_ENABLED': 'on'}, 'no_key'), ({'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': '  '}, 'no_key')):
                h = llm.open_llm(self.tmp, self.d, env=env)
                self.assertEqual((h.usable, h.cause), (False, cause)); self.assertEqual(h.classify([(K1, 'x')]), {K1: ('cause', cause)})
                self.assertGreater(h.estimate_usd(1), 0)

    def test_no_sdk(self):   # env on + 키 + anthropic을 불러올 수 없음 → no_sdk(로그에는 예외 종류만)
        with mock.patch.dict(sys.modules, {'anthropic': None}), all_output() as buf:
            h = llm.open_llm(self.tmp, self.d, env=dict(ON))
        self.assertEqual((h.usable, h.cause), (False, 'no_sdk'))
        self.assertEqual(h.classify([(K1, 'x')]), {K1: ('cause', 'no_sdk')})
        self.assertIn('ModuleNotFoundError', buf.getvalue())
        self.assertNotIn(FAKE_KEY, buf.getvalue())

    def test_client_args_and_key_not_logged(self):
        sdk, transport = fake_sdk(), object()
        with mock.patch.dict(sys.modules, {'anthropic': sdk}), all_output() as buf:
            h = llm.open_llm(self.tmp, self.d, env=dict(ON))
            h2 = llm.open_llm(self.tmp, self.d, env={'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': f' {FAKE_KEY}\n'},
                              http_client=transport)
        self.assertEqual(sdk.made, [{'api_key': FAKE_KEY, 'max_retries': 0, 'timeout': 120},
                                    {'api_key': FAKE_KEY, 'max_retries': 0, 'timeout': 120, 'http_client': transport}])
        for handle in (h, h2):
            self.assertIsInstance(handle, llm.Llm)
            self.assertEqual((handle.usable, handle.cause, handle.timeout_errors), (True, None, (sdk.APITimeoutError,)))
            self.assertIsInstance(handle.client, sdk.Anthropic)
        # 클라이언트를 만들다 실패(글에 키가 든 예외) → no_sdk, 로그에는 예외 종류만
        bad = fake_sdk(fail=TypeError('합성 ' + FAKE_KEY))
        with mock.patch.dict(sys.modules, {'anthropic': bad}), all_output() as buf2:
            h3 = llm.open_llm(self.tmp, self.d, env=dict(ON))
        self.assertEqual((h3.usable, h3.cause), (False, 'no_sdk'))
        self.assertIn('TypeError', buf2.getvalue())
        for text in (buf.getvalue(), buf2.getvalue()):
            self.assertNotIn(FAKE_KEY, text)

    def test_open_cap_reached(self):   # 누계 9.999 → cap_reached(클라이언트를 만들지 않음)
        preset_spend(lines.LineStore(self.tmp).spend_path, 9.999)   # 매핑(A9)이 아는 비용 기록 파일과 같은 곳
        sdk = fake_sdk()
        with mock.patch.dict(sys.modules, {'anthropic': sdk}):
            h = llm.open_llm(self.tmp, self.d, env=dict(ON))
        self.assertEqual((h.usable, h.cause, sdk.made), (False, 'cap_reached', []))
        self.assertEqual(h.classify([(K1, 'x')]), {K1: ('cause', 'cap_reached')})
        t = h.totals()
        self.assertEqual((set(t), t['capReached']), (TOTAL_KEYS, True))
        self.assertAlmostEqual(t['usd'], 9.999, places=9)
        self.assertEqual(h.estimate_usd(5), llm.estimate_usd(5, llm.fixed_bytes(self.d), 9.999))   # 지금 누계에서 추정

    def test_unreadable_spend_log_is_cap_reached(self):   # 누계를 모르면 부르지 않는다(결제·한도가 모호하면 멈춤). 파일은 그대로
        path = lines.LineStore(self.tmp).spend_path
        good = {'schema': 'lv-stat-spend/1', 'totalUsd': 1.0, 'byModel': {}, 'days': {}}
        entry = {'calls': 1, 'timeouts': 0, 'inputTokens': 1, 'outputTokens': 1, 'cacheWriteTokens': 0, 'cacheReadTokens': 0, 'usd': 1.0}
        for body in ('{깨진 JSON', json.dumps({**good, 'schema': 'lv-stat-spend/0'}), json.dumps({**good, 'totalUsd': -1}),
                     json.dumps({**good, 'totalUsd': True}), '{"schema": "lv-stat-spend/1", "totalUsd": NaN, "byModel": {}, "days": {}}',
                     json.dumps({k: v for k, v in good.items() if k != 'days'}),
                     json.dumps({**good, 'byModel': {llm.SONNET: {'calls': 1}}}),
                     json.dumps({**good, 'days': {DAY: {**entry, 'calls': -1}}})):
            with self.subTest(body=body):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(body)
                sdk = fake_sdk()
                with mock.patch.dict(sys.modules, {'anthropic': sdk}), self.logs():
                    h = llm.open_llm(self.tmp, self.d, env=dict(ON))
                self.assertEqual((h.usable, h.cause, sdk.made), (False, 'cap_reached', []))
                with open(path, encoding='utf-8') as f:
                    self.assertEqual(f.read(), body)
        # 맞는 기록(칸이 다 있는 줄)은 읽는다
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({**good, 'byModel': {llm.SONNET: entry}, 'days': {DAY: entry}}, f)
        sdk = fake_sdk()
        with mock.patch.dict(sys.modules, {'anthropic': sdk}):
            h = llm.open_llm(self.tmp, self.d, env=dict(ON))
        self.assertEqual((h.usable, len(sdk.made), h.totals()['calls']), (True, 1, 1))

    # 값·상한·추정

    def test_cost_bound_and_estimate(self):   # 값표·캐시 배수는 claude-api 스킬에서 옮긴 값
        self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 100_000, 1000), 0.0105, places=9)
        self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 100_001, 1000), 0.0525005, places=9)
        self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 100_001, 1000), 0.210002, places=9)          # Sonnet은 긴 값 없음
        self.assertAlmostEqual(llm.cost_usd('claude-sonnet-5-5-20261101', 1000, 200), 0.004, places=9)  # 날짜 붙은 이름
        self.assertAlmostEqual(llm.cost_usd('claude-unknown', 1000, 200), 0.004, places=9)             # 모르면 비싼 값
        self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 1000, 200, cache_write_tokens=10_000), 0.029, places=9)   # 쓰기 1.25배
        self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 1000, 200, cache_read_tokens=10_000), 0.005, places=9)    # 읽기 0.05배
        self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_write_tokens=10_000), 0.00145, places=9)
        self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_read_tokens=10_000), 0.0003, places=9)    # 읽기 0.1배
        self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_read_tokens=100_000), 0.006, places=9)    # 캐시 토큰도 100K에 듦
        self.assertAlmostEqual(llm.cost_usd('claude-haiku-5-5-20261101', 100_001, 0), 0.0500005, places=9)        # 날짜 붙은 Haiku도 긴 값
        self.assertAlmostEqual(llm.call_bound_usd(llm.SONNET, 30_000), 0.155, places=9)
        self.assertAlmostEqual(llm.call_bound_usd(llm.HAIKU, 30_000), 0.00775, places=9)
        self.assertEqual(llm.pick_model(0.0, 30_000), llm.SONNET); self.assertEqual(llm.pick_model(4.87, 30_000), llm.HAIKU)
        self.assertIsNone(llm.pick_model(9.994, 30_000)); self.assertEqual(llm.pick_model(0.0, 30_000, haiku_only=True), llm.HAIKU)
        self.assertEqual(llm.estimate_usd(0, 20000), 0.0)
        self.assertAlmostEqual(llm.estimate_usd(20, 20000), 0.0578, places=9)                  # 고정 몫은 캐시 쓰기 값
        self.assertAlmostEqual(llm.estimate_usd(21, 20000), 0.08482, places=9)
        self.assertAlmostEqual(llm.estimate_usd(20, 20000, spent=4.99), 0.00289, places=9)   # Sonnet이 $5를 넘어 Haiku
        self.assertEqual(llm.estimate_usd(20, 20000, spent=9.999), 0.0)                        # $10을 넘는 묶음은 넣지 않음
        # 줄 바이트: 지시문 + 스키마 JSON(고정 몫) + user 메시지 + 틀
        s, sc = llm.build_system(self.d), llm.schema(self.d)
        fb = len(s.encode('utf-8')) + len(json.dumps(sc, ensure_ascii=False).encode('utf-8'))
        self.assertEqual(llm.fixed_bytes(self.d), fb)
        self.assertEqual(self.h.prompt_bytes([(0, '줄 가')]), fb + len(llm.user_message([(0, '줄 가')]).encode('utf-8')) + llm.FRAME_BYTES)
        self.assertEqual(self.h.estimate_usd(21), llm.estimate_usd(21, fb, 0.0))

    # 지시문·답 읽기

    def test_system_prompt_from_defs(self):
        s = llm.build_system(self.d)
        for line in ('- L 프로그래밍 활용', '- A AI 기술'): self.assertIn(line, s)
        for name in self.d.capabilities: self.assertIn(name, s)
        for n, t in self.d.techs.items():
            if t['categories']: self.assertIn(n, s)
        for b in defs.BRANCHES: self.assertIn(b, s)
        self.assertEqual(s, llm.build_system(self.d)); self.assertLess(len(s.encode('utf-8')), 50_000)
        self.assertEqual(s, llm.build_system(defs.load()))   # 같은 정의면 같은 글(캐시되는 앞부분)
        # 머리 글 다음에 네 구역이 이 차례로 온다
        self.assertTrue(s.startswith('너는 채용 공고의 자격요건·우대사항 줄을 우리 카테고리에 잇는다. 줄마다 결과 하나를 JSON으로만 낸다.\n'))
        self.assertIn('\naiTool은 Cursor·Copilot 같은 AI 코딩 도구를 쓰라는 줄이면 true다. results에는 입력의 모든 id를 한 번씩 넣는다.\n', s)
        # 고침 1회차(검토 Important 1): 표에 없는 이름도 줄의 철자 그대로 낸다. 그래야 from_llm이 예약 칸(모름)으로 바꾼다
        self.assertIn('\nnames에는 줄에 적힌 이름을 넣는다. 아래 이름 표에 있으면 표의 철자 그대로, 표에 없는 기술·프레임워크·도구 이름도 '
                      '줄에 적힌 철자 그대로 넣는다. 모델 이름(GPT-4·Claude·Gemini 등)은 넣지 않는다.\n', s)
        self.assertNotIn('표에 없는 이름과 모델 이름', s)
        titles =['\n능력 → 카테고리:\n', '\n이름 표:\n', '\n종류 말:\n', '\n갈래:\n']
        self.assertEqual([s.count(t) for t in titles], [1, 1, 1, 1])
        self.assertEqual([s.index(t) for t in titles], sorted(s.index(t) for t in titles))
        # 줄 꼴
        for row in ('- 프로그래밍 언어: L', '- 서버리스·호스팅: O, D, F', '- LLM 응용: A (갈래 llm)',
                    '- 이벤트 기반 아키텍처: 없음 (갈래 async)',                                  # 능력 → 카테고리
                    '- rdbms(D): Aurora, MariaDB, MS-SQL, MySQL, Oracle, PostgreSQL, RDS, SQLite, Tibero',   # 이름 표
                    '- other: FCM(F)',                                                       # 종류에 카테고리가 없는 이름
                    '- rdbms: RDB, RDBMS, 관계형, 관계형 DB, 관계형 데이터베이스'):              # 종류 말
            self.assertIn('\n' + row + '\n', s)
        for cell in ('Kafka(E)', 'Redis(B, D)', 'SQL(L, D)'):   # 종류와 카테고리가 다른 이름은 제 카테고리를 적는다(설계 3장의 엇갈림)
            self.assertIn(cell, s)
        self.assertRegex(s, r'\n- mq\(B, E\): [^\n]*Kafka\(E\)')
        self.assertNotIn('Git,', s); self.assertNotIn('Jest', s)   # 카테고리가 없는 이름은 표에 없다
        for r in self.d.branch_rows:                                # 갈래
            self.assertIn(f'\n- {r["name"]}/{r["category"]}: {r["evidence"]} — 말: {", ".join(r["words"])}\n', s)

    def test_unknown_name_reaches_reserved_cell(self):   # 고침 1회차(검토 Important 1): 규칙 → LLM → from_llm 전체 길
        # 정의에 없는 지어낸 프레임워크 이름이 적힌 줄. 규칙은 정하지 못해 LLM에 묻는다
        name, text = 'Zorblet', '합성 줄: Zorblet 경험'
        self.assertIsNone(self.d.canonical(name))
        rule = classify.Rules(self.d).decide(text, [])
        self.assertEqual((rule.ask, rule.fields['status']), (True, 'undecided'))
        # LLM은 표에 없는 이름도 줄의 철자 그대로 낸다(지시문의 names 문장). parse_results는 그 이름을 버리지 않는다
        client, h = self.fresh(None, [reply([result(0, categories=['B'], names=[name])])])
        out = h.classify([(K1, text)])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(out[K1], ('ok', result(0, categories=['B'], names=[name])))
        # from_llm은 그 이름을 예약 칸 '정의에 없는 이름'(other·all)으로 바꾼다. C4 규칙 2에서 그 칸은 「모름」이다
        f, unk = classify.from_llm(out[K1][1], self.d, rule.fields)
        cell = {'name': classify.UNKNOWN_NAME, 'kind': 'other', 'category': 'B', 'relation': 'all'}
        self.assertEqual((f['status'], f['categories'], f['names'], f['source'], unk), ('mapped', ['B'], [cell], 'llm', 1))
        self.assertEqual(classify.UNKNOWN_NAME, '정의에 없는 이름')
        self.assertNotIn(name, json.dumps(f, ensure_ascii=False))   # 줄 글(이름 철자)은 칸에 남지 않는다
        # 견줌: 이름을 빼고 낸 답(옛 지시문)은 이름 칸이 비어 C4 규칙 5(카테고리 LV 전체)로 가 점수가 부푼다
        f_old, unk_old = classify.from_llm(result(0, categories=['B']), self.d, rule.fields)
        self.assertEqual((f_old['names'], unk_old), ([], 0))

    def test_parse_results_filters(self):   # 모르는 id·칸 빠짐·exclude 'maybe'인 결과는 버림
        ids = {0, 1, 2, 3, 4}
        good = result(0, names=['Spring', '정의에 없는 이름도 그대로'], kinds=['rdbms', 'other'],   # 이름·종류의 뜻은 from_llm이 본다
                      branches=[{'branch': 'llm', 'category': 'A'}], aiTool=True, exclude='qsh', categories=['B', 'A'])
        rows = [good, result(9),                                                   # 모르는 id
                {k: v for k, v in result(1).items() if k != 'names'},               # 칸 빠짐
                result(2, exclude='maybe'), result(2, categories=['Q']), result(2, aiTool='true'), result(2, names=[1]),
                result(2, kinds='rdbms'), result(2, branches=[{'branch': 'llm'}]), result(2, branches=[{'branch': 'x', 'category': 'A'}]),
                result(True), result('3'), 7, None,
                result(3, extra='남는 칸', branches=[{'branch': 'batch', 'category': 'B', 'x': 1}]),   # 스키마 밖 칸은 떼고 둔다
                result(3, categories=['L']),                                        # 같은 id는 처음 것만
                result(4, categories=[], exclude='none')]
        got = llm.parse_results(json.dumps({'results': rows}, ensure_ascii=False), ids)
        self.assertEqual(got, {0: good, 3: result(3, branches=[{'branch': 'batch', 'category': 'B'}]),
                               4: result(4, categories=[], exclude='none')})
        for text in ('not json', None, '[]', '{"results": {}}', '{"results": [1, "x"]}', '{"other": []}'):
            self.assertEqual(llm.parse_results(text, ids), {}, text)
        self.assertEqual(llm.parse_results(json.dumps({'results': [result(0)]}), {1}), {})


if __name__ == '__main__':
    unittest.main()

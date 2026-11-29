"""llm.py를 진짜 anthropic SDK(requirements-llm.lock, 작업자 venv)로 보는 시험.

- 진짜 SDK의 client에 httpx2.MockTransport(handler)를 끼운다. 요청은 handler에서 끝나고 네트워크는 쓰지 않는다(transport를
  주면 httpx2는 환경의 프록시도 쓰지 않는다). 진짜 Anthropic API는 부르지 않는다.
- 키는 지어낸 FAKE_KEY뿐이다. 진짜 키 파일·.env는 읽지 않는다. 시험마다 환경의 ANTHROPIC_* 변수를 지운 채로 돈다(SDK가
  ANTHROPIC_BASE_URL·ANTHROPIC_CUSTOM_HEADERS를 읽어 요청 모양이 바뀌지 않게. 값은 읽지도 찍지도 않는다).
- SDK가 있어야 하는 시험은 tests/test_llm_*.py에만 있다(R6). SDK가 없으면 건너뛰고, LV_REQUIRE_LLM=1이면 건너뛰지 않고 실패한다.
  SDK가 있으면 건너뛰는 시험이 0개다(D7은 하나 이상 돌았고 건너뜀이 없는지 본다).
- 진짜 정의(defs/techs.json)를 쓴다. 줄 글은 지어낸 것이다. 공고 글은 쓰지 않는다.
- replies는 req → httpx2.Response 또는 예외인 함수의 목록이고, handler가 차례로 하나씩 쓴다(예외면 낸다). 다 떨어진 뒤의 요청은
  500으로 답한다(요청 수 확인이 잡는다).
"""
import importlib.util
import inspect
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import defs  # noqa: E402
import llm  # noqa: E402

HAVE_SDK = importlib.util.find_spec('anthropic') is not None
REQUIRE = os.environ.get('LV_REQUIRE_LLM') == '1'
SKIP_WHY = 'anthropic 없음(작업자 venv에만 있음)'
NEED_WHY = 'LV_REQUIRE_LLM=1인데 anthropic을 불러올 수 없음'

if HAVE_SDK:
    import anthropic  # noqa: E402
    import httpx2  # noqa: E402

FAKE_KEY = 'sk-test-fake'
ON = {'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': FAKE_KEY}
K1 = f'{1:064x}'
LINE = '합성 줄 하나'
RESULT = {'id': 0, 'categories': ['B'], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False, 'exclude': 'no'}


def message(model, usage=None, stop='end_turn', content=None):
    """Messages API 답 JSON. content가 None이면 id 0 결과 하나를 담은 text 블록이다."""
    if content is None:
        content = [{'type': 'text', 'text': json.dumps({'results': [RESULT]}, ensure_ascii=False)}]
    return {'id': 'msg_test', 'type': 'message', 'role': 'assistant', 'model': model, 'content': content,
            'stop_reason': stop, 'stop_sequence': None,
            'usage': usage if usage is not None else {'input_tokens': 1000, 'output_tokens': 200}}


def ok(model, usage=None, content=None):
    return lambda req: httpx2.Response(200, json=message(model, usage, content=content))


def refusal(model):
    return lambda req: httpx2.Response(200, json=message(model, stop='refusal', content=[]))


def status(code, kind):
    return lambda req: httpx2.Response(code, json={'type': 'error', 'error': {'type': kind, 'message': '합성'}})


def raises(exc_type):
    return lambda req: exc_type('합성', request=req)


class SdkPresentTest(unittest.TestCase):
    def test_sdk_importable_when_required(self):
        if not HAVE_SDK and not REQUIRE:
            self.skipTest(SKIP_WHY)
        self.assertTrue(HAVE_SDK, NEED_WHY)
        import anthropic  # noqa: F401
        import httpx2  # noqa: F401
        self.assertEqual(anthropic.__version__.split('.')[0], '1')


@unittest.skipUnless(HAVE_SDK or REQUIRE, SKIP_WHY)   # LV_REQUIRE_LLM=1이면 건너뛰지 않고 setUpClass에서 실패
class RealSdkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAVE_SDK:
            raise AssertionError(NEED_WHY)
        cls.d = defs.load()

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in [n for n in os.environ if n.startswith('ANTHROPIC_')]:
            del os.environ[name]
        self.tmp = tempfile.mkdtemp(prefix='lv-llm-sdk-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def open(self, replies):
        """새 비용 기록 폴더·진짜 SDK client(가짜 transport)·LLM 손잡이. 받은 요청은 self.seen, 기다림은 self.sleeps에 적는다."""
        self.seen, self.sleeps, queue = [], [], list(replies)

        def handler(req):
            self.seen.append(req)
            r = queue.pop(0)(req) if queue else httpx2.Response(500, json={'type': 'error', 'error': {
                'type': 'api_error', 'message': '합성: 답이 다 떨어짐'}})
            if isinstance(r, BaseException):
                raise r
            return r

        data_dir = tempfile.mkdtemp(dir=self.tmp)
        http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
        self.addCleanup(http_client.close)
        h = llm.open_llm(data_dir, self.d, env=dict(ON), http_client=http_client, sleep=self.sleeps.append)
        self.assertIsInstance(h, llm.Llm)
        return h

    def bodies(self):
        return [json.loads(req.content) for req in self.seen]

    def test_request_on_the_wire(self):
        h = self.open([ok(model=llm.SONNET)])
        out = h.classify([(K1, LINE)])
        (req,) = self.seen
        body = json.loads(req.content)
        self.assertEqual((req.method, req.url.path, req.headers['x-api-key']), ('POST', '/v1/messages', FAKE_KEY))
        self.assertEqual((body['model'], body['max_tokens']), (llm.SONNET, llm.MAX_TOKENS))
        self.assertEqual(body['system'], [{'type': 'text', 'text': llm.build_system(self.d), 'cache_control': {'type': 'ephemeral'}}])
        self.assertEqual(body['output_config'], {'effort': 'low', 'format': {'type': 'json_schema', 'schema': llm.schema(self.d)}})
        self.assertEqual(body['messages'], [{'role': 'user', 'content': llm.user_message([(0, LINE)])}])
        self.assertFalse({'temperature', 'top_p', 'top_k', 'thinking', 'tool_choice', 'tools', 'fallbacks', 'cache_control'} & set(body))
        self.assertEqual(set(body), {'model', 'max_tokens', 'system', 'messages', 'output_config'})
        self.assertNotIn('anthropic-beta', req.headers)
        self.assertEqual(req.headers.get('x-stainless-retry-count'), '0')
        self.assertEqual(out, {K1: ('ok', RESULT)})
        self.assertEqual(h.totals()['byModel'][llm.SONNET]['calls'], 1)

    def test_thinking_block_before_text(self):   # 답 앞에 thinking 블록이 와도 text 블록을 읽는다
        content = [{'type': 'thinking', 'thinking': '', 'signature': '합성'},
                   {'type': 'text', 'text': json.dumps({'results': [RESULT]}, ensure_ascii=False)}]
        h = self.open([ok(model=llm.SONNET, content=content)])
        self.assertEqual(h.classify([(K1, LINE)]), {K1: ('ok', RESULT)})
        self.assertEqual(len(self.seen), 1)

    def test_cache_usage_and_timeout_on_the_wire(self):   # R31·R32
        h = self.open([ok(model=llm.SONNET, usage={'input_tokens': 1000, 'output_tokens': 200,
                                                   'cache_creation_input_tokens': 10_000, 'cache_read_input_tokens': 0})])
        h.classify([(K1, LINE)])
        t = h.totals()['byModel'][llm.SONNET]
        self.assertEqual((t['cacheWriteTokens'], t['cacheReadTokens']), (10_000, 0))
        self.assertAlmostEqual(t['usd'], llm.cost_usd(llm.SONNET, 1000, 200, cache_write_tokens=10_000), places=9)
        # 첫 요청이 httpx2.ReadTimeout → SDK가 anthropic.APITimeoutError로 바꿈 → 상한을 누계에 더하고 2초 뒤 다시
        h = self.open([raises(httpx2.ReadTimeout), ok(model=llm.SONNET)])
        with self.assertLogs('llm', 'WARNING') as logs:
            out = h.classify([(K1, LINE)])
        self.assertIn('APITimeoutError', '\n'.join(logs.output))
        t = h.totals()
        self.assertEqual((len(self.seen), self.sleeps, out, t['timeouts'], t['calls']), (2, [2], {K1: ('ok', RESULT)}, 1, 1))
        self.assertAlmostEqual(t['usd'], llm.call_bound_usd(llm.SONNET, h.prompt_bytes([(0, LINE)])) + 0.004, places=9)

    def test_sdk_does_not_retry_on_its_own(self):   # 529 계속 → 요청 1 + RETRIES번(SDK max_retries 0), api_error
        h = self.open([status(529, 'overloaded_error')] * (1 + llm.RETRIES))
        with self.assertLogs('llm', 'WARNING'):
            out = h.classify([(K1, LINE)])
        self.assertEqual((len(self.seen), out, self.sleeps), (1 + llm.RETRIES, {K1: ('cause', 'api_error')}, [2, 4, 8]))
        self.assertEqual([req.headers.get('x-stainless-retry-count') for req in self.seen], ['0'] * (1 + llm.RETRIES))
        t = h.totals()
        self.assertEqual((t['calls'], t['timeouts'], t['usd']), (0, 0, 0.0))

    def test_status_and_connection_errors(self):
        for code, kind in ((401, 'authentication_error'), (403, 'permission_error')):   # 키 거절 → 1번, 멈춤
            with self.subTest(code=code):
                h = self.open([status(code, kind)])
                with self.assertLogs('llm', 'WARNING'):
                    out = h.classify([(K1, LINE)])
                self.assertEqual((len(self.seen), out, h.usable, h.cause, self.sleeps),
                                 (1, {K1: ('cause', 'key_rejected')}, False, 'key_rejected', []))
        h = self.open([status(400, 'invalid_request_error')])   # 다시 해도 같음 → 1번, api_error
        with self.assertLogs('llm', 'WARNING'):
            out = h.classify([(K1, LINE)])
        self.assertEqual((len(self.seen), out, h.usable, self.sleeps), (1, {K1: ('cause', 'api_error')}, True, []))
        h = self.open([raises(httpx2.ConnectError)] * (1 + llm.RETRIES))   # 연결 끊김 → 다시, 시간 초과는 아님
        with self.assertLogs('llm', 'WARNING') as logs:
            out = h.classify([(K1, LINE)])
        self.assertIn('APIConnectionError', '\n'.join(logs.output))
        t = h.totals()
        self.assertEqual((len(self.seen), out, self.sleeps, t['timeouts'], t['usd']),
                         (1 + llm.RETRIES, {K1: ('cause', 'api_error')}, [2, 4, 8], 0, 0.0))

    def test_refusal_then_haiku_on_the_wire(self):   # Sonnet 거절 → 둘째 요청은 Haiku → ok
        h = self.open([refusal(llm.SONNET), ok(model=llm.HAIKU)])
        with self.assertLogs('llm', 'WARNING'):
            out = h.classify([(K1, LINE)])
        self.assertEqual([b['model'] for b in self.bodies()], [llm.SONNET, llm.HAIKU])
        self.assertEqual((out, self.sleeps), ({K1: ('ok', RESULT)}, []))
        by = h.totals()['byModel']
        self.assertEqual((by[llm.SONNET]['calls'], by[llm.HAIKU]['calls']), (1, 1))

    def test_messages_create_has_output_config(self):
        client = anthropic.Anthropic(api_key=FAKE_KEY)
        self.addCleanup(client.close)
        params = inspect.signature(client.messages.create).parameters
        for name in ('model', 'max_tokens', 'system', 'messages', 'output_config'):
            self.assertIn(name, params)


if __name__ == '__main__':
    unittest.main()

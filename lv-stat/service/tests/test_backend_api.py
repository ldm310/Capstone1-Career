"""backend_api.py(스테이징 백엔드 공고 읽기) 시험.

- 가짜 백엔드를 127.0.0.1 빈 포트에 띄운다(test_ghapi.FakeGitHub와 같은 꼴에 경로별 늦게 답하기 delay[path]를 더함).
  실제 백엔드는 부르지 않는다.
- 줄 글·요건은 모두 지어낸 것이다. 공고 글은 쓰지 않는다.
- 특수 글자는 chr()·이스케이프로 쓴다(날 글자 금지).
- Review Focus 3(느린 백엔드·일부 상세 실패)의 백엔드 쪽 시험이 여기 있다.
"""
import http.server
import json
import os
import sys
import threading
import traceback
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
sys.path.insert(0, SERVICE)

import backend_api  # noqa: E402
import lines  # noqa: E402
from test_lines import K1, K2  # noqa: E402   'Java 기반 백엔드 개발 경험'·'자바 개발 경험'의 키(A2의 표)

LIST = '/api/postings?status=%EC%A7%84%ED%96%89&page={}&size=100'
HEADERS = {'Accept': 'application/json', 'User-Agent': 'lv-stat-worker'}
SURROGATE = chr(0xD800)                         # 짝 없는 surrogate(JSON의 이스케이프에서 생김)
KQ = 'aaa190db434ea29502b543ef30c14bcf2806447008da3f03cc594460de2ce1b7'   # sha256('합성 줄 ? 끝'): 백엔드 getBytes(UTF_8)는
                                                                           # 짝 없는 surrogate를 '?'로 바꾼다
MARK = '합성 본문 표시'                          # 오류 메시지·traceback에 나오면 안 되는 본문 글


def resp(status=200, body=None):
    """(상태, 본문 바이트). body가 bytes면 그대로, 아니면 JSON(ensure_ascii라 짝 없는 surrogate는 이스케이프로 나간다)."""
    return status, body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')


def page(ids, total_pages, number=0, total=None):
    """백엔드 PageResponse 한 쪽(응답 목록 하나). total은 목록 전체의 공고 수(totalElements, 쪽마다 같다). None이면 len(ids)."""
    return [resp(200, {'content': [{'postingId': i} for i in ids], 'page': number, 'size': 100,
                       'totalElements': len(ids) if total is None else total, 'totalPages': total_pages})]


def item(category, text, requirements=()):
    return {'itemId': 1, 'category': category, 'seq': 1, 'text': text, 'quote': text,
            'requirements': list(requirements)}


def detail(pid, items):
    """백엔드 PostingDetailResponse 모양(모집 단위 하나)."""
    return {'postingId': pid, 'title': '합성 제목', 'status': '진행',
            'analysis': {'extractionRunId': 1, 'model': 'synthetic', 'dictVersion': 'synthetic',
                         'recruitUnits': [{'unitId': 1, 'seq': 1, 'name': '합성 단위', 'items': items}]}}


def req(capability, relation, techs=()):
    return {'requirementId': 1, 'capabilityId': 1, 'capabilityName': capability, 'otherName': None,
            'relation': relation, 'techs': [{'techId': None, 'techName': t, 'writtenName': t} for t in techs]}


R1 = req('프로그래밍 언어', '모두', ['Java'])
R2 = req('백엔드 개발', '능력만')


class FakeBackend:
    """routes[path] = [응답, ...]: 두 개 이상이면 앞에서부터 하나씩 쓰고 마지막은 계속 쓴다. 없는 경로는 404.
    delay[path] = 초: 그만큼 늦게 답한다(close()가 기다림을 끊는다). seen = [(받은 경로, {Accept, User-Agent})]."""

    def __init__(self):
        self.routes, self.delay, self.seen = {}, {}, []
        self.stop = threading.Event()
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                target = self.requestline.split()[1]   # 받은 그대로(쿼리 포함)
                owner.seen.append((target, {k: self.headers.get(k) for k in HEADERS}))
                owner.stop.wait(owner.delay.get(target, 0))
                queue = owner.routes.get(target)
                if not queue:
                    status, body = resp(404, {'status': 404})
                else:
                    status, body = queue[0] if len(queue) == 1 else queue.pop(0)
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except ConnectionError:   # 늦게 답할 때는 클라이언트가 이미 끊었다
                    self.close_connection = True

            def log_message(self, *args):
                pass

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = False   # close()가 답하던 스레드가 끝나기를 기다린다

        self.server = Server(('127.0.0.1', 0), Handler)
        self.base = 'http://127.0.0.1:%d' % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()


class BackendApiTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeBackend()
        self.addCleanup(self.fake.close)
        env = mock.patch.dict(os.environ, {'LV_BACKEND_URL': self.fake.base})
        env.start()
        self.addCleanup(env.stop)
        self.sleeps = []
        sleep = mock.patch.object(backend_api, '_sleep', self.sleeps.append)
        sleep.start()
        self.addCleanup(sleep.stop)

    def paths(self):
        return [p for p, _ in self.fake.seen]

    def test_constants(self):
        self.assertEqual((backend_api.DEFAULT_BASE, backend_api.PAGE_SIZE, backend_api.MAX_PAGES, backend_api.TIMEOUT_S,
                          backend_api.RETRIES, backend_api.STATUS_OPEN),
                         ('http://127.0.0.1:18081', 100, 50, 15, 2, '진행'))
        self.assertTrue(issubclass(backend_api.Gone, backend_api.BackendError))
        self.assertTrue(issubclass(backend_api.BackendError, Exception))

    # 목록

    def test_list_reads_all_pages(self):
        self.fake.routes[LIST.format(0)] = page([3, 2], total_pages=2, total=3)
        self.fake.routes[LIST.format(1)] = page([1], total_pages=2, number=1, total=3)
        self.assertEqual(backend_api.list_postings(), ([3, 2, 1], True))
        self.assertEqual(self.paths(), [LIST.format(0), LIST.format(1)])
        self.assertEqual([h for _, h in self.fake.seen], [HEADERS, HEADERS])
        self.assertEqual(self.sleeps, [])

    def test_list_dedupes_and_skips_bad_ids(self):
        self.fake.routes[LIST.format(0)] = page([3, 3, 0, '4', None, -5, 2.0, True], total_pages=2, total=10)
        self.fake.routes[LIST.format(1)] = page([6, 3], total_pages=2, number=1, total=10)   # 쪽이 밀려 다시 나온 3
        self.assertEqual(backend_api.list_postings(), ([3, 6], True))

    def test_list_skips_rows_that_are_not_objects(self):
        self.fake.routes[LIST.format(0)] = [resp(200, {'content': [7, None, {'title': 'x'}, {'postingId': 8}],
                                                       'totalPages': 1})]
        self.assertEqual(backend_api.list_postings(), ([8], True))

    def test_list_stops_on_empty_content(self):
        self.fake.routes[LIST.format(0)] = page([3], total_pages=3, total=1)
        self.fake.routes[LIST.format(1)] = page([], total_pages=3, number=1, total=1)
        self.assertEqual(backend_api.list_postings(), ([3], True))
        self.assertEqual(self.paths(), [LIST.format(0), LIST.format(1)])

    def test_list_partial_when_later_page_fails(self):
        self.fake.routes[LIST.format(0)] = page([3, 2], total_pages=3)
        self.fake.routes[LIST.format(1)] = [resp(503, {})]
        self.assertEqual(backend_api.list_postings(), ([3, 2], False))
        self.assertEqual(self.paths(), [LIST.format(0)] + [LIST.format(1)] * 3)
        self.assertEqual(self.sleeps, [1, 2])

    def test_list_partial_when_later_page_is_slow(self):   # Review Focus 3 '느린 백엔드'
        self.fake.routes[LIST.format(0)] = page([3, 2], total_pages=2, total=3)
        self.fake.routes[LIST.format(1)] = page([1], total_pages=2, number=1, total=3)
        self.fake.delay[LIST.format(1)] = 1.0
        with mock.patch.object(backend_api, 'TIMEOUT_S', 0.2):
            self.assertEqual(backend_api.list_postings(), ([3, 2], False))
        self.assertEqual(self.paths(), [LIST.format(0)] + [LIST.format(1)] * 3)

    def test_list_partial_when_later_page_has_bad_shape(self):
        self.fake.routes[LIST.format(0)] = page([3], total_pages=2)
        self.fake.routes[LIST.format(1)] = [resp(200, {'content': None, 'totalPages': 2})]
        self.assertEqual(backend_api.list_postings(), ([3], False))

    def test_list_raises_when_first_page_fails(self):
        cases = {
            '500': [resp(500, {})],
            '404': [resp(404, {})],
            'content가 목록이 아님': [resp(200, {'content': {}, 'totalPages': 1})],
            'totalPages가 없음': [resp(200, {'content': [{'postingId': 1}]})],
            'totalPages가 참·거짓': [resp(200, {'content': [{'postingId': 1}], 'totalPages': True})],
            '답이 객체가 아님': [resp(200, [{'postingId': 1}])],
        }
        for name, route in cases.items():
            with self.subTest(name):
                self.fake.routes[LIST.format(0)] = route
                with self.assertRaises(backend_api.BackendError):
                    backend_api.list_postings()

    def test_list_stops_at_max_pages(self):
        for p in range(5):
            self.fake.routes[LIST.format(p)] = page([10 + p], total_pages=5, number=p, total=5)
        with mock.patch.object(backend_api, 'MAX_PAGES', 2):
            self.assertEqual(backend_api.list_postings(), ([10, 11], False))
        self.assertEqual(self.paths(), [LIST.format(0), LIST.format(1)])

    def test_list_complete_when_last_page_is_max_pages(self):
        self.fake.routes[LIST.format(0)] = page([10], total_pages=2, total=2)
        self.fake.routes[LIST.format(1)] = page([11], total_pages=2, number=1, total=2)
        with mock.patch.object(backend_api, 'MAX_PAGES', 2):
            self.assertEqual(backend_api.list_postings(), ([10, 11], True))

    # 최종 검토 고침 6: 쪽 사이에 공고가 닫히거나 열리면 쪽이 밀려 진행 중 공고를 건너뛸 수 있다. 그때 complete는 거짓이라
    # 매핑이 색인에서 공고를 지우지 않는다(mapping.py 머리 설명)

    def test_list_incomplete_when_total_changes_between_pages(self):   # 첫 쪽의 totalElements와 다른 쪽이 있으면 complete 거짓, 쪽은 끝까지 읽는다
        self.fake.routes[LIST.format(0)] = page([5, 4], total_pages=3, total=5)
        self.fake.routes[LIST.format(1)] = page([2, 1], total_pages=3, number=1, total=4)   # 공고 3이 닫혀 쪽이 밀림(3을 건너뜀)
        self.fake.routes[LIST.format(2)] = page([], total_pages=3, number=2, total=4)
        self.assertEqual(backend_api.list_postings(), ([5, 4, 2, 1], False))
        self.assertEqual(self.paths(), [LIST.format(0), LIST.format(1), LIST.format(2)])
        self.fake.seen.clear()
        self.fake.routes[LIST.format(1)] = page([3, 2], total_pages=3, number=1, total=6)   # 새 공고가 열려도 같다
        self.fake.routes[LIST.format(2)] = page([1], total_pages=3, number=2, total=5)      # 다시 같아져도 거짓
        self.assertEqual(backend_api.list_postings(), ([5, 4, 3, 2, 1], False))

    def test_list_incomplete_when_total_is_missing_on_a_long_list(self):   # 첫 쪽에 totalElements가 없으면(정수 아님) 쪽이 둘 이상인 목록은 맞춰 볼 수 없어 거짓
        for bad in (None, '3', True, -1, 2.0):
            with self.subTest(bad=bad):
                self.fake.routes[LIST.format(0)] = [resp(200, {'content': [{'postingId': 3}, {'postingId': 2}], 'totalPages': 2,
                                                               'totalElements': bad})]
                self.fake.routes[LIST.format(1)] = [resp(200, {'content': [{'postingId': 1}], 'totalPages': 2, 'totalElements': bad})]
                self.assertEqual(backend_api.list_postings(), ([3, 2, 1], False))
        self.fake.routes[LIST.format(0)] = [resp(200, {'content': [{'postingId': 3}], 'totalPages': 1})]   # 한 쪽뿐이면 맞춰 볼 것이 없다
        self.assertEqual(backend_api.list_postings(), ([3], True))

    # 상세

    def test_detail_ok_and_id_checked(self):
        body = detail(7, [item('필수', 'Java 기반 백엔드 개발 경험', [R1])])
        self.fake.routes['/api/postings/7'] = [resp(200, body)]
        self.assertEqual(backend_api.posting_detail(7), body)
        self.assertEqual(self.fake.seen, [('/api/postings/7', HEADERS)])
        self.fake.routes['/api/postings/8'] = [resp(200, {'postingId': 9, 'analysis': None})]
        with self.assertRaises(backend_api.BackendError):
            backend_api.posting_detail(8)
        for other in ('8', True, 8.0, None):
            with self.subTest(postingId=other):
                self.fake.routes['/api/postings/8'] = [resp(200, {'postingId': other, 'analysis': None})]
                with self.assertRaises(backend_api.BackendError):
                    backend_api.posting_detail(8)

    def test_detail_needs_positive_int_id(self):
        for bad in ('7', 0, -1, True, 7.0, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    backend_api.posting_detail(bad)
        self.assertEqual(self.fake.seen, [])

    def test_detail_404_is_gone(self):
        with self.assertRaises(backend_api.Gone) as cm:
            backend_api.posting_detail(7)
        self.assertEqual(str(cm.exception), 'HTTP 404')
        self.assertEqual(self.paths(), ['/api/postings/7'])
        self.assertEqual(self.sleeps, [])

    def test_detail_with_bad_shape_is_backend_error(self):
        # posting_lines가 돌 수 없는 답은 상세 실패다(매핑이 실패로 세고 다음 공고로 간다).
        ok = item('필수', '합성 줄')
        cases = {
            '답이 객체가 아님': [7],
            'analysis가 객체가 아님': {'postingId': 7, 'analysis': []},
            'recruitUnits가 없음': {'postingId': 7, 'analysis': {}},
            '모집 단위가 객체가 아님': {'postingId': 7, 'analysis': {'recruitUnits': [None]}},
            'items가 없음': {'postingId': 7, 'analysis': {'recruitUnits': [{}]}},
            '항목이 객체가 아님': detail(7, [ok, 'x']),
            '필수 줄 글이 글이 아님': detail(7, [item('필수', 5)]),
            '우대 줄 요건이 없음': detail(7, [{**item('우대', '합성 줄'), 'requirements': None}]),
            '우대 줄 요건이 객체 목록이 아님': detail(7, [item('우대', '합성 줄', ['x'])]),
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.fake.routes['/api/postings/7'] = [resp(200, body)]
                with self.assertRaises(backend_api.BackendError):
                    backend_api.posting_detail(7)

    def test_detail_tolerates_what_posting_lines_skips(self):
        # 필수·우대가 아닌 항목은 모양을 보지 않고, 줄 글이 null인 줄은 posting_lines가 뺀다.
        body = detail(7, [{'category': '업무', 'text': 5, 'requirements': None}, item('필수', None), item(None, '합성 줄')])
        self.fake.routes['/api/postings/7'] = [resp(200, body)]
        self.assertEqual(backend_api.posting_lines(backend_api.posting_detail(7)), [])

    # 다시 하기·실패

    def test_5xx_retried_then_ok(self):
        self.fake.routes['/api/postings/7'] = [resp(503, {}), resp(502, {}), resp(200, {'postingId': 7, 'analysis': None})]
        self.assertEqual(backend_api.posting_detail(7), {'postingId': 7, 'analysis': None})
        self.assertEqual(self.paths(), ['/api/postings/7'] * 3)
        self.assertEqual(self.sleeps, [1, 2])

    def test_5xx_gives_up(self):
        self.fake.routes['/api/postings/7'] = [resp(500, {'message': MARK})]
        with self.assertRaises(backend_api.BackendError) as cm:
            backend_api.posting_detail(7)
        self.assertEqual(str(cm.exception), 'HTTP 500')
        self.assertNotIsInstance(cm.exception, backend_api.Gone)
        self.assertEqual(self.paths(), ['/api/postings/7'] * 3)
        self.assertEqual(self.sleeps, [1, 2])

    def test_retries_follow_retries_constant(self):
        self.fake.routes['/api/postings/7'] = [resp(500, {})]
        with mock.patch.object(backend_api, 'RETRIES', 0), self.assertRaises(backend_api.BackendError):
            backend_api.posting_detail(7)
        self.assertEqual((self.paths(), self.sleeps), (['/api/postings/7'], []))

    def test_slow_backend_times_out_then_gives_up(self):   # Review Focus 3 '느린 백엔드'
        self.fake.routes['/api/postings/7'] = [resp(200, {'postingId': 7, 'analysis': None})]
        self.fake.delay['/api/postings/7'] = 1.0
        with mock.patch.object(backend_api, 'TIMEOUT_S', 0.2), self.assertRaises(backend_api.BackendError):
            backend_api.posting_detail(7)
        self.assertEqual([p for p, _ in self.fake.seen], ['/api/postings/7'] * 3)
        self.assertEqual(self.sleeps, [1, 2])

    def test_timeout_argument_wins(self):
        self.fake.routes['/api/postings/7'] = [resp(200, {'postingId': 7})]
        self.fake.delay['/api/postings/7'] = 1.0
        with self.assertRaises(backend_api.BackendError):
            backend_api.get_json('/api/postings/7', timeout=0.2)
        self.assertEqual(len(self.fake.seen), 3)

    def test_connection_error_gives_up(self):
        with mock.patch.dict(os.environ, {'LV_BACKEND_URL': 'http://127.0.0.1:1'}):   # 닫힌 포트
            with self.assertRaises(backend_api.BackendError) as cm:
                backend_api.get_json('/api/postings/7')
        self.assertNotIn('127.0.0.1', str(cm.exception))
        self.assertEqual(self.sleeps, [1, 2])

    def test_4xx_and_bad_json_fail_fast(self):
        for status in (400, 401, 403, 429):
            with self.subTest(status=status):
                self.fake.seen.clear()
                self.fake.routes['/api/postings/7'] = [resp(status, {'message': MARK})]
                with self.assertRaises(backend_api.BackendError) as cm:
                    backend_api.posting_detail(7)
                exc = cm.exception
                self.assertEqual(str(exc), f'HTTP {status}')
                self.assertTrue(exc.__suppress_context__)   # 원래 예외(HTTPError)는 잇지 않는다
                text = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
                self.assertNotIn(MARK, text)
                self.assertNotIn(self.fake.base, text)
                self.assertEqual(len(self.fake.seen), 1)
        for name, body in {'not json': b'not json', '빈 본문': b'', '깨진 UTF-8': b'"\xff"',
                           '너무 깊음': b'[' * 100000}.items():
            with self.subTest(name):
                self.fake.seen.clear()
                self.fake.routes['/api/postings/7'] = [resp(200, body)]
                with self.assertRaises(backend_api.BackendError):
                    backend_api.posting_detail(7)
                self.assertEqual(len(self.fake.seen), 1)
        self.assertEqual(self.sleeps, [])

    def test_bad_path_fails_fast(self):
        for path in ('/api/postings?q=a b', '/api/postings?q=한'):
            with self.subTest(path=path):
                with self.assertRaises(backend_api.BackendError):
                    backend_api.get_json(path)
        self.assertEqual((self.fake.seen, self.sleeps), ([], []))

    def test_base_url(self):
        self.assertEqual(backend_api.base_url({}), backend_api.DEFAULT_BASE)
        self.assertEqual(backend_api.base_url({'LV_BACKEND_URL': ''}), backend_api.DEFAULT_BASE)
        self.assertEqual(backend_api.base_url({'LV_BACKEND_URL': 'http://127.0.0.1:9/'}), 'http://127.0.0.1:9')
        self.assertEqual(backend_api.base_url({'LV_BACKEND_URL': 'https://h.example'}), 'https://h.example')
        self.assertEqual(backend_api.base_url(), self.fake.base)   # env가 None이면 os.environ
        for bad in ('ftp://x', 'http://u:p@h', 'http://u@h', 'http://h/?q=1', 'http://h?', 'http://h#f', 'http://',
                    'h:80', 'http://h:abc', 'http://h:99999', 'http://[::1', 'http://h/a b', 'http://h\n'):
            with self.subTest(bad=bad):
                with self.assertRaises(backend_api.BackendError) as cm:
                    backend_api.base_url({'LV_BACKEND_URL': bad})
                self.assertNotIn(bad, str(cm.exception))

    def test_bad_base_url_sends_nothing(self):
        with mock.patch.dict(os.environ, {'LV_BACKEND_URL': 'http://u:p@127.0.0.1:%d' % self.fake.server.server_address[1]}):
            with self.assertRaises(backend_api.BackendError):
                backend_api.list_postings()
        self.assertEqual((self.fake.seen, self.sleeps), ([], []))

    # 줄

    def test_posting_lines(self):
        detail_ = {'postingId': 7, 'analysis': {'recruitUnits': [
            {'items': [item('업무', '합성 업무 줄'), item('필수', 'Java 기반 백엔드 개발 경험', [R1]), item('우대', '  ')]},
            {'items': [item('우대', 'Java  기반 백엔드 개발 경험', [R2]), item('기타', '합성 기타 줄'), item('우대', '자바 개발 경험')]}]}}
        self.assertEqual(backend_api.posting_lines(detail_),
                         [(K1, 'Java 기반 백엔드 개발 경험', [R1]), (K2, '자바 개발 경험', [])])
        self.assertEqual(backend_api.posting_lines({'postingId': 7, 'analysis': None}), [])
        self.assertEqual(backend_api.posting_lines({'postingId': 7}), [])

    def assert_consistent(self, got):
        """돌려준 줄 글은 UTF-8로 바뀌고(짝 없는 surrogate 없음), lines.line_key(글)이 돌려준 키와 같다."""
        for key, text, _ in got:
            text.encode('utf-8')
            self.assertEqual(lines.line_key(text), key)

    def test_posting_lines_lone_surrogate_becomes_question_mark(self):
        # 판정(Task 13 고침 1): 짝 없는 surrogate는 하나마다 '?'로 바꾼 글을 돌려준다. 백엔드 fingerprint가 센 바이트와 같아서
        # 키·규칙·LLM이 같은 글을 본다. '?'가 든 같은 글은 백엔드에서도 같은 키라 처음 것만 남는다. 거꾸로 놓인 반쪽 둘은 '?' 둘이다.
        self.assertEqual(lines.line_key('합성 줄 ? 끝'), KQ)
        text = '합성 줄 ' + SURROGATE + ' 끝'
        reversed_ = '합성 ' + chr(0xDC00) + chr(0xD800) + ' 줄'
        detail_ = detail(7, [item('필수', text), item('우대', '합성 줄 ? 끝', [R2]), item('우대', reversed_),
                             item('우대', '  자바\t개발 경험 ')])
        got = backend_api.posting_lines(detail_)
        self.assertEqual(got, [(KQ, '합성 줄 ? 끝', []), (lines.line_key('합성 ?? 줄'), '합성 ?? 줄', []),
                               (K2, '  자바\t개발 경험 ', [])])   # surrogate 없는 글은 받은 그대로(정리하지 않음)
        self.assert_consistent(got)

    def test_detail_with_escaped_surrogates_does_not_crash(self):
        # 백엔드(Jackson)처럼 이스케이프로 보낸다. 짝이 맞는 이스케이프는 한 글자로 합쳐져 그대로 남고, 짝 없는 것만 '?'가 된다.
        text = '합성 줄 ' + SURROGATE + ' 끝'
        emoji = '합성 줄 ' + chr(0x1F600)
        status, body = resp(200, detail(7, [item('필수', text, [R1]), item('우대', emoji)]))
        self.assertIn(b'\x5c' + b'ud800', body)
        self.assertIn(b'\x5c' + b'ud83d' + b'\x5c' + b'ude00', body)
        self.fake.routes['/api/postings/7'] = [(status, body)]
        got = backend_api.posting_lines(backend_api.posting_detail(7))
        self.assertEqual(got, [(KQ, '합성 줄 ? 끝', [R1]), (lines.line_key(emoji), emoji, [])])
        self.assert_consistent(got)


if __name__ == '__main__':
    unittest.main()

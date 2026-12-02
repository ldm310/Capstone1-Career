"""ghapi.py 시험. 가짜 GitHub API를 127.0.0.1 빈 포트에 띄운다. 실제 GitHub는 부르지 않는다."""
import http.server
import os
import sys
import threading
import time
import traceback
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "s2"))

import ghapi  # noqa: E402

ENV_KEYS = ("LV_GITHUB_API", "LV_GITHUB_TOKEN", "LV_GITHUB_OFFLINE")


def resp(status=200, body=None, headers=None):
    import json

    raw = b"" if body is None else json.dumps(body).encode("utf-8")
    return status, dict(headers or {}), raw


def raw(data):
    """바이트를 그대로 보내고 연결을 닫는 응답(잘린 본문·깨진 상태 줄 시험용)."""
    return "raw", {}, data


# 본문을 100바이트라고 알리고 6바이트만 보낸 뒤 닫는다(본문을 받는 중 끊김 → IncompleteRead).
CUT_BODY = (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            b"Content-Length: 100\r\n\r\n" b'{"a":1')


class FakeGitHub:
    """routes[path] = [응답, ...]. 두 개 이상이면 앞에서부터 하나씩 쓰고, 마지막은 계속 쓴다."""

    def __init__(self):
        self.routes = {}
        self.seen = []  # (path, Authorization 헤더 또는 None)
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                # http.server는 앞의 '//'를 '/'로 줄인다. 클라이언트 실수를 숨기지 않도록 받은 그대로 쓴다.
                target = self.requestline.split()[1]
                owner.seen.append((target, self.headers.get("Authorization")))
                queue = owner.routes.get(target)
                if not queue:
                    status, headers, body = resp(404, {"message": "Not Found"})
                else:
                    status, headers, body = queue[0] if len(queue) == 1 else queue.pop(0)
                if status == "raw":
                    self.wfile.write(body)
                    self.close_connection = True
                    return
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class GhApiTest(unittest.TestCase):
    def setUp(self):
        self._saved_env = {k: os.environ.get(k) for k in ENV_KEYS}
        for k in ENV_KEYS:
            os.environ.pop(k, None)
        self.addCleanup(self._restore_env)

        self.fake = FakeGitHub()
        self.addCleanup(self.fake.close)
        os.environ["LV_GITHUB_API"] = self.fake.base
        # 다른 호스트 역할(다른 포트). 토큰이 여기로 가면 안 된다.
        self.other = FakeGitHub()
        self.addCleanup(self.other.close)

        self.sleeps = []
        saved_sleep = ghapi._sleep
        ghapi._sleep = self.sleeps.append
        self.addCleanup(setattr, ghapi, "_sleep", saved_sleep)

    def _restore_env(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_get_all_follows_next_link(self):
        base = self.fake.base
        self.fake.routes["/repos/a/b/commits?page=1"] = [
            resp(200, [{"n": 1}], {"Link": '<%s/repos/a/b/commits?page=2>; rel="next"' % base})
        ]
        self.fake.routes["/repos/a/b/commits?page=2"] = [resp(200, [{"n": 2}])]
        self.assertEqual(
            ghapi.get_all("/repos/a/b/commits?page=1"), [{"n": 1}, {"n": 2}]
        )

    def test_gh_style_path_without_leading_slash(self):
        # gh api처럼 경로 앞의 '/'는 있어도 없어도 되고, API 주소 끝의 '/'도 상관없다.
        os.environ["LV_GITHUB_TOKEN"] = "abc"
        self.fake.routes["/users/x"] = [resp(200, {"login": "x"})]
        self.fake.routes["/repos/a/b/commits?author=x"] = [resp(200, [{"sha": "s1"}])]
        self.assertEqual(ghapi.get_all("repos/a/b/commits?author=x"), [{"sha": "s1"}])
        self.assertEqual(self.fake.seen[-1], ("/repos/a/b/commits?author=x", "Bearer abc"))
        for base in (self.fake.base, self.fake.base + "/"):
            for path in ("users/x", "/users/x"):
                with self.subTest(base=base, path=path):
                    os.environ["LV_GITHUB_API"] = base
                    self.assertEqual(ghapi.get(path), {"login": "x"})
                    self.assertEqual(self.fake.seen[-1], ("/users/x", "Bearer abc"))

    def test_search_items_unwrapped(self):
        self.fake.routes["/search/commits?q=x"] = [
            resp(200, {"items": [{"sha": "a"}, {"sha": "b"}]})
        ]
        self.assertEqual(
            ghapi.get_all("/search/commits?q=x"), [{"sha": "a"}, {"sha": "b"}]
        )

    def test_not_found_returns_default(self):
        self.assertIsNone(ghapi.get("/missing"))
        self.assertEqual(ghapi.get_all("/missing"), [])

    def test_rate_limit_raises_with_wait(self):
        reset = int(time.time()) + 120
        self.fake.routes["/limited"] = [
            resp(403, {"message": "rate limit"},
                 {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)})
        ]
        with self.assertRaises(ghapi.RateLimited) as cm:
            ghapi.get_all("/limited")
        # 이 문구는 작업자가 화면에 그대로 보인다(review-focus 2). 문구 전체와 reset 값을 고정한다.
        self.assertRegex(
            str(cm.exception), r"^GitHub 호출 한도에 걸렸습니다\([23]분 뒤 다시 시도\)$"
        )
        self.assertEqual(cm.exception.reset_epoch, reset)
        self.assertEqual(self.sleeps, [])  # 한도 응답은 다시 부르지 않는다

    def test_429_is_rate_limited(self):
        self.fake.routes["/slow"] = [
            resp(429, {"message": "slow down"},
                 {"X-RateLimit-Reset": str(int(time.time()) + 60)})
        ]
        with self.assertRaises(ghapi.RateLimited):
            ghapi.get("/slow")

    def test_secondary_limit_uses_retry_after(self):
        now = int(time.time())
        self.fake.routes["/slow"] = [resp(403, {}, {"Retry-After": "15"})]
        with self.assertRaises(ghapi.RateLimited) as cm:
            ghapi.get("/slow")
        self.assertTrue(now + 15 <= cm.exception.reset_epoch <= now + 17)

    def test_secondary_limit_from_message_retries_without_retry_after(self):
        limited = resp(403, {"message": "You have exceeded a secondary rate limit."},
                       {"X-RateLimit-Remaining": "25", "X-RateLimit-Reset": "5000"})
        self.fake.routes["/slow"] = [limited, resp(200, {"ok": True})]
        with mock.patch.object(ghapi, "time", wraps=time) as clock:
            clock.time.return_value = 1000
            waited = []
            with ghapi.wait_for_rate_limit(waited.append):
                self.assertEqual(ghapi.get("/slow"), {"ok": True})
            self.assertEqual(waited, [1060])
        self.assertEqual([path for path, _ in self.fake.seen], ["/slow", "/slow"])

    def test_repeated_secondary_limit_stops_after_exponential_waits(self):
        self.fake.routes["/slow"] = [resp(403, {"message": "You have exceeded a secondary rate limit."})]
        waited = []

        def wait(reset):
            waited.append(reset)
            self.assertLessEqual(len(waited), 3)

        with mock.patch.object(ghapi, "time", wraps=time) as clock:
            clock.time.return_value = 1000
            with ghapi.wait_for_rate_limit(wait), self.assertRaises(ghapi.GitHubError):
                ghapi.get("/slow")
        self.assertEqual(waited, [1060, 1120, 1240])

    def test_permission_error_does_not_trigger_rate_wait(self):
        self.fake.routes["/forbidden"] = [resp(403, {"message": "Resource not accessible by integration",
                                                    "detail": "secondary rate limit"})]
        waited = []
        with ghapi.wait_for_rate_limit(waited.append), self.assertRaises(ghapi.GitHubError):
            ghapi.get("/forbidden")
        self.assertEqual(waited, [])

    def test_strict_list_rejects_missing_or_invalid_responses(self):
        with self.assertRaises(ghapi.NotFound):
            ghapi.get_all("/absent", max_pages=None, strict=True)
        for body in (None, {"message": "missing list"}, {"items": [], "incomplete_results": True}):
            with self.subTest(body=body):
                self.fake.routes["/list"] = [resp(200, body)]
                with self.assertRaises(ghapi.GitHubError):
                    ghapi.get_all("/list", max_pages=None, strict=True)

    def test_wait_for_rate_limit_retries_only_current_page(self):
        self.fake.routes["/first"] = [resp(200, [1], {"Link": '</second>; rel="next"'})]
        self.fake.routes["/second"] = [resp(429, {}, {"Retry-After": "8"}), resp(200, [2])]
        waited = []
        with ghapi.wait_for_rate_limit(waited.append):
            self.assertEqual(ghapi.get_all("/first", max_pages=None), [1, 2])
        self.assertEqual(len(waited), 1)
        self.assertEqual([p for p, _ in self.fake.seen], ["/first", "/second", "/second"])
        self.fake.routes["/second"] = [resp(429, {})]
        with self.assertRaises(ghapi.RateLimited):
            ghapi.get("/second")

    def test_truncated_index_list_cannot_return_partial_items(self):
        self.fake.routes["/first"] = [resp(200, [1], {"Link": '</missing>; rel="next"'})]
        with self.assertRaises(ghapi.GitHubError):
            ghapi.get_all("/first")
        for link in (self.other.base + "/foreign", "/first"):
            with self.subTest(link=link):
                self.fake.routes["/first"] = [resp(200, [1], {"Link": '<%s>; rel="next"' % link})]
                with self.assertRaises(ghapi.GitHubError):
                    ghapi.get_all("/first")
        self.assertEqual(self.other.seen, [])

    def test_token_header_only_when_set(self):
        self.fake.routes["/me"] = [resp(200, {})]
        os.environ["LV_GITHUB_TOKEN"] = "abc"
        ghapi.get("/me")
        self.assertEqual(self.fake.seen[-1][1], "Bearer abc")
        del os.environ["LV_GITHUB_TOKEN"]
        ghapi.get("/me")
        self.assertIsNone(self.fake.seen[-1][1])

    def test_absolute_foreign_url_gets_no_token(self):
        os.environ["LV_GITHUB_TOKEN"] = "abc"
        self.other.routes["/x"] = [resp(200, {"ok": True})]
        self.assertEqual(ghapi.get(self.other.base + "/x"), {"ok": True})
        self.assertIsNone(self.other.seen[-1][1])

    def test_cross_host_redirect_drops_token(self):
        os.environ["LV_GITHUB_TOKEN"] = "abc"
        self.fake.routes["/moved"] = [resp(302, None, {"Location": self.other.base + "/target"})]
        self.other.routes["/target"] = [resp(200, {"ok": True})]
        self.assertEqual(ghapi.get("/moved"), {"ok": True})
        self.assertEqual(self.fake.seen[-1][1], "Bearer abc")
        self.assertIsNone(self.other.seen[-1][1])

    def test_same_host_redirect_keeps_token(self):
        os.environ["LV_GITHUB_TOKEN"] = "abc"
        self.fake.routes["/old"] = [resp(301, None, {"Location": self.fake.base + "/new"})]
        self.fake.routes["/new"] = [resp(200, {"ok": True})]
        self.assertEqual(ghapi.get("/old"), {"ok": True})
        self.assertEqual(self.fake.seen[-1][1], "Bearer abc")

    def test_offline_switch(self):
        self.fake.routes["/x"] = [resp(200, [{"n": 1}])]
        os.environ["LV_GITHUB_OFFLINE"] = "1"
        self.assertEqual(ghapi.get_all("/x"), [])
        self.assertEqual(self.fake.seen, [])

    def test_5xx_retries_then_succeeds(self):
        self.fake.routes["/flaky"] = [
            resp(503, {}), resp(502, {}), resp(200, {"ok": True})
        ]
        self.assertEqual(ghapi.get("/flaky"), {"ok": True})
        self.assertEqual(len(self.fake.seen), 3)
        self.assertEqual(len(self.sleeps), 2)

    def test_5xx_gives_up_after_three_retries(self):
        self.fake.routes["/down"] = [resp(500, {})]
        with self.assertRaises(ghapi.GitHubError):
            ghapi.get("/down")
        self.assertEqual(len(self.fake.seen), 4)  # 첫 시도 + 재시도 3번
        self.assertEqual(len(self.sleeps), 3)

    def test_cut_body_retries_three_times_then_fails(self):
        # 본문을 받다 끊기면 연결 오류처럼 첫 시도 뒤 3번 다시 하고, 그래도 안 되면 GitHubError.
        self.fake.routes["/cut"] = [raw(CUT_BODY)]
        with self.assertRaises(ghapi.GitHubError):
            ghapi.get("/cut")
        self.assertEqual(len(self.fake.seen), 4)
        self.assertEqual(self.sleeps, [1, 2, 4])

    def test_cut_body_then_ok_succeeds(self):
        self.fake.routes["/cut"] = [raw(CUT_BODY), resp(200, {"ok": True})]
        self.assertEqual(ghapi.get("/cut"), {"ok": True})
        self.assertEqual(len(self.fake.seen), 2)
        self.assertEqual(self.sleeps, [1])

    def test_garbled_status_line_is_retried(self):
        # 상태 줄이 깨진 응답(BadStatusLine)도 연결 오류로 보고 다시 한다.
        self.fake.routes["/garbled"] = [raw(b"garbage\r\n\r\n"), resp(200, {"ok": True})]
        self.assertEqual(ghapi.get("/garbled"), {"ok": True})
        self.assertEqual(len(self.fake.seen), 2)
        self.assertEqual(self.sleeps, [1])

    def test_bad_request_fails_fast_as_github_error(self):
        # 다시 해도 같은 요청 오류는 날것의 예외 대신 바로 GitHubError(재시도 없음, 서버 호출 없음).
        cases = {
            "공백이 든 경로": (self.fake.base, "/search/commits?q=a b"),
            "ASCII가 아닌 경로": (self.fake.base, "/repos/a/b/commits?sha=메인"),
            "숫자가 아닌 포트": ("http://127.0.0.1:notaport", "/x"),
            "scheme 없는 API 주소": ("api.invalid", "/x"),
        }
        for name, (base, path) in cases.items():
            with self.subTest(name):
                os.environ["LV_GITHUB_API"] = base
                with self.assertRaises(ghapi.GitHubError):
                    ghapi.get(path)
        self.assertEqual(self.sleeps, [])
        self.assertEqual(self.fake.seen, [])

    def test_bad_token_header_fails_without_leaking_token(self):
        # 헤더에 못 넣는 글자가 든 토큰: 보내지 않고 GitHubError. 메시지·traceback에 토큰이 없어야 한다.
        os.environ["LV_GITHUB_TOKEN"] = "fake-token-1\nX"
        self.fake.routes["/me"] = [resp(200, {})]
        with self.assertRaises(ghapi.GitHubError) as cm:
            ghapi.get("/me")
        exc = cm.exception
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.assertNotIn("fake-token-1", text)
        self.assertEqual(self.sleeps, [])
        self.assertEqual(self.fake.seen, [])

    def test_connection_error_gives_up(self):
        os.environ["LV_GITHUB_API"] = "http://127.0.0.1:1"  # 닫힌 포트
        with self.assertRaises(ghapi.GitHubError):
            ghapi.get("/anything")
        self.assertEqual(len(self.sleeps), 3)

    def test_q_encodes_query(self):
        self.assertEqual(ghapi.q("a b&c"), "a%20b%26c")


if __name__ == "__main__":
    unittest.main()

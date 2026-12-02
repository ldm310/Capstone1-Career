"""GitHub REST 읽기 부품. gh CLI 대신 쓴다. 표준 라이브러리(urllib)만 쓴다.

- 경로는 gh api처럼 앞의 '/'가 있어도 없어도 된다. 쿼리 값은 q()로 인코딩해 넣는다.
- 실패는 NotFound·RateLimited·GitHubError로만 낸다.
- 응답 헤더 이름은 소문자 키로 돌려준다.
- 토큰은 환경 변수 LV_GITHUB_TOKEN에서만 읽고, 어디에도 찍지 않는다.
- 시험용 환경 변수: LV_GITHUB_API(기본 https://api.github.com), LV_GITHUB_OFFLINE=1(모든 호출을 NotFound로).
"""
import contextlib
import contextvars
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

# 5xx·연결 오류 뒤 다시 시도하는 횟수(첫 시도 뒤 3번). 시험에서는 이 함수를 바꿔 기다림을 없앤다.
_sleep = time.sleep
RETRY_LIMIT = 3
_rate_waiter = contextvars.ContextVar("github_rate_waiter", default=None)


class NotFound(Exception):
    """404·409·451: 없는 것으로 본다."""


class GitHubError(Exception):
    """그 밖의 실패. 5xx·연결 오류(본문을 받는 중 끊김 포함)는 3번 다시 한 뒤, 잘못된 주소·헤더는 바로 낸다."""


class RateLimited(Exception):
    """GitHub가 알린 기본·2차 호출 한도."""

    def __init__(self, reset_epoch, secondary=False):
        self.reset_epoch = reset_epoch
        self.secondary = secondary
        minutes = max(1, math.ceil((reset_epoch - time.time()) / 60))
        super().__init__(f"GitHub 호출 한도에 걸렸습니다({minutes}분 뒤 다시 시도)")


def _base():
    return (os.environ.get("LV_GITHUB_API") or "https://api.github.com").rstrip("/")


def _url(path):
    """전체 URL은 그대로 쓴다. 경로는 앞의 '/'가 있어도 없어도 API 주소 뒤에 붙인다(gh api와 같음)."""
    if path.startswith(("http://", "https://")):
        return path
    return _base() + "/" + path.lstrip("/")


def _origin(url):
    parts = urllib.parse.urlsplit(url)
    return (parts.scheme.lower(), parts.netloc.lower())


def _headers(url):
    """API 주소(LV_GITHUB_API 또는 기본값)와 같은 출처일 때만 토큰을 붙인다."""
    h = {"Accept": "application/vnd.github+json", "User-Agent": "lv-stat-worker"}
    token = os.environ.get("LV_GITHUB_TOKEN", "").strip()
    if token and _origin(url) == _origin(_base()):
        h["Authorization"] = f"Bearer {token}"
    return h


class _TokenSafeRedirect(urllib.request.HTTPRedirectHandler):
    """다른 출처로 넘어가는 3xx에서는 Authorization을 떼고 따라간다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and _origin(newurl) != _origin(_base()):
            new.remove_header("Authorization")
        return new


def _reset_epoch(headers):
    if "retry-after" in headers:
        try:
            return time.time() + max(1, int(headers["retry-after"]))
        except ValueError:
            pass
    if headers.get("x-ratelimit-remaining") == "0":
        try:
            return int(headers["x-ratelimit-reset"])
        except (KeyError, ValueError):
            pass
    return time.time() + 60


def _rate_limit(error, headers):
    if error.code not in (403, 429):
        return None
    exhausted = headers.get("x-ratelimit-remaining") == "0"
    secondary = not exhausted and (error.code == 429 or "retry-after" in headers)
    if not secondary:
        # 오류 본문을 메시지에 싣지 않는다. GitHub의 2차 한도 표지만 작은 JSON에서 확인한다.
        try:
            body = json.loads(error.read(8192))
        except (ValueError, RecursionError, OSError, http.client.HTTPException):
            body = None
        message = body.get("message") if isinstance(body, dict) else None
        secondary = isinstance(message, str) and "secondary rate limit" in message.lower()
    if exhausted or secondary:
        return RateLimited(_reset_epoch(headers), secondary=secondary)
    return None


@contextlib.contextmanager
def wait_for_rate_limit(callback):
    """한도에 도달하면 callback(reset_epoch)이 기다린 뒤, 진행 중인 요청부터 다시 받는다."""
    token = _rate_waiter.set(callback)
    try:
        yield
    finally:
        _rate_waiter.reset(token)


def request(path, timeout=30):
    """GET 응답 JSON과 소문자 헤더. 대기는 호출한 작업이 명시했을 때만 한다."""
    secondary_retries = 0
    previous_delay = 0
    while True:
        try:
            return _request(path, timeout)
        except RateLimited as e:
            wait = _rate_waiter.get()
            if wait is None:
                raise
            reset = e.reset_epoch
            if e.secondary:
                if secondary_retries >= RETRY_LIMIT:
                    raise GitHubError("GitHub 2차 호출 한도가 계속되어 요청을 중단했습니다") from None
                now = time.time()
                previous_delay = max(1, reset - now, previous_delay * 2)
                reset = now + previous_delay
                secondary_retries += 1
            wait(reset)


def _request(path, timeout):
    if os.environ.get("LV_GITHUB_OFFLINE") == "1":
        raise NotFound("오프라인 시험 모드")
    url = _url(path)
    for attempt in range(RETRY_LIMIT + 1):
        opener = urllib.request.build_opener(_TokenSafeRedirect)
        try:
            req = urllib.request.Request(url, headers=_headers(url))
            with opener.open(req, timeout=timeout) as resp:
                headers = {k.lower(): v for k, v in resp.headers.items()}
                raw = resp.read()
        except urllib.error.HTTPError as e:
            status = e.code
            headers = {k.lower(): v for k, v in e.headers.items()} if e.headers else {}
            try:
                limit = _rate_limit(e, headers)
            finally:
                e.close()
            if status in (404, 409, 451):
                raise NotFound(f"HTTP {status}") from None
            if limit is not None:
                raise limit from None
            if status >= 500:
                if attempt < RETRY_LIMIT:
                    _sleep(2 ** attempt)
                    continue
                raise GitHubError(f"HTTP {status}, {RETRY_LIMIT}번 다시 시도 뒤 실패") from None
            raise GitHubError(f"HTTP {status}") from None
        except http.client.InvalidURL:
            # 주소가 잘못됨(공백·제어 문자, 숫자가 아닌 포트). 다시 해도 같으므로 바로 실패.
            raise GitHubError("요청 주소가 잘못됐습니다") from None
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            # 연결 오류: 연결 실패·시간 초과, 본문을 받는 중 끊김(IncompleteRead), 깨진 응답(BadStatusLine 등).
            if attempt < RETRY_LIMIT:
                _sleep(2 ** attempt)
                continue
            raise GitHubError(f"연결 실패, {RETRY_LIMIT}번 다시 시도 뒤 실패") from None
        except ValueError as e:
            # 보내기 전 검사 실패(헤더 값, ASCII가 아닌 주소, scheme 없는 주소). 다시 해도 같다.
            # 원래 메시지에 토큰이 들어갈 수 있어 예외 종류만 남기고 원래 예외는 잇지 않는다.
            raise GitHubError(f"요청을 보내지 못했습니다({type(e).__name__})") from None
        try:
            body = json.loads(raw) if raw.strip() else None
        except ValueError:
            raise GitHubError("응답 JSON을 읽지 못했습니다") from None
        return body, headers
    raise GitHubError("요청 실패")  # 도달하지 않는다


def get(path, default=None):
    """단일 응답. 없으면(NotFound) default."""
    try:
        body, _ = request(path)
    except NotFound:
        return default
    return body


def _items(body):
    if body is None:
        return []
    if isinstance(body, dict) and "items" in body:
        return list(body["items"])
    if isinstance(body, list):
        return body
    return [body]


def _next_link(link_header):
    for m in re.finditer(r'<([^>]*)>([^<]*)', link_header or ""):
        if re.search(r'rel="?next"?\s*(;|,|$)', m.group(2)):
            return m.group(1)
    return None


def api_path(url):
    """설정한 API 출처·기본 경로 아래의 전체 URL만 상대 경로로 돌려준다."""
    prefix = _base() + "/"
    if not isinstance(url, str) or not url.startswith(prefix):
        raise GitHubError("GitHub 응답 주소가 올바르지 않습니다")
    return url[len(prefix):]


def pages(path, max_pages=None, *, fetch=None):
    """같은 출처의 다음 링크를 따른다. fetch는 한 페이지의 본문과 최종 헤더를 함께 돌려준다."""
    fetch = request if fetch is None else fetch
    url = _url(path)
    visited = set()
    while max_pages is None or len(visited) < max_pages:
        if url in visited or _origin(url) != _origin(_base()):
            raise GitHubError("GitHub의 다음 페이지 주소가 올바르지 않습니다")
        visited.add(url)
        body, headers = fetch(url)
        yield body
        link = _next_link(headers.get("link"))
        if link is None:
            return
        url = urllib.parse.urljoin(url, link)


def get_all(path, max_pages=10, *, strict=False):
    """목록 항목. strict인 목록 API는 JSON 배열을 요구하고 첫 페이지의 NotFound도 전달한다."""
    items = []
    first = True
    try:
        for body in pages(path, max_pages):
            first = False
            if strict and not isinstance(body, list):
                raise GitHubError("GitHub 목록의 응답 형식이 올바르지 않습니다")
            items.extend(_items(body))
    except NotFound:
        if strict:
            raise
        if not first:
            raise GitHubError("GitHub 목록의 다음 페이지를 받지 못했습니다") from None
    return items


def q(s):
    """검색어·쿼리 값을 URL 인코딩한다."""
    return urllib.parse.quote(str(s), safe="")


def sleep_until_reset(reset_epoch):
    """서버의 재시도 시각까지 짧게 나눠 잔다. OS에는 유한한 초만 넘긴다."""
    while True:
        remaining = reset_epoch - int(time.time()) + 1
        _sleep(min(60, max(1, remaining)))
        if time.time() >= reset_epoch:
            return

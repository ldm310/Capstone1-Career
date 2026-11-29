"""lv-stat 2판: 스테이징 백엔드에서 공고 목록·상세·줄을 읽는다(CONTRACT C6 '백엔드 주소'). 2026-11-28.

- 표준 라이브러리(urllib)만 쓴다. 1판 s2/ghapi.py와 같은 방식이다.
- 주소는 환경 변수 LV_BACKEND_URL(없으면 DEFAULT_BASE)이다. 백엔드는 작업자와 같은 서버에 있으므로 환경의 프록시 설정은
  쓰지 않는다.
- 실패는 BackendError(404는 그 하위 Gone)로만 낸다. 메시지에는 상태 코드만 넣고(주소·본문·공고 글 없음) 원래 예외는 잇지 않는다.
- 5xx·연결 오류·시간 초과는 RETRIES번 다시 한다(기다림 1초, 2초). 다른 4xx·깨진 JSON·모양이 다른 답은 바로 실패다.
- posting_detail은 posting_lines가 도는 칸의 모양까지 본다. 모양이 다른 답은 BackendError라 매핑이 실패로 세고 다음 공고로 간다.
- 줄 키는 lines.line_key다. 줄 글에 짝 없는 surrogate가 있으면(백엔드 JSON의 이스케이프에서 생김) line_key는
  UnicodeEncodeError를 내지만, 백엔드 fingerprint(getBytes(UTF_8))는 그 글자를 하나마다 '?'로 바꿔 센다. posting_lines는 그때
  백엔드와 같은 키를 내고, 글도 짝 없는 surrogate를 하나마다 '?'로 바꿔 돌려준다(백엔드가 센 바이트와 같은 글). 그래서 키·규칙·
  LLM이 같은 글을 보고, lines.line_key(돌려준 글)은 돌려준 키와 같다. surrogate가 없는 글은 받은 그대로다.
- 공고 글은 어디에도 찍지 않는다.
"""
import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from lines import line_key, normalize

DEFAULT_BASE = 'http://127.0.0.1:18081'
PAGE_SIZE = 100          # 백엔드 목록 size의 최대
MAX_PAGES = 50           # 「Claude 임시값」
TIMEOUT_S = 15           # 「Claude 임시값」 요청 한 번의 시간 상한(초)
RETRIES = 2              # 「Claude 임시값」 5xx·연결 오류·시간 초과 뒤 다시 하는 횟수
STATUS_OPEN = '진행'
_sleep = time.sleep      # 시험이 바꾼다

_LINE_CATEGORIES = ('필수', '우대')
_HEADERS = {'Accept': 'application/json', 'User-Agent': 'lv-stat-worker'}
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class BackendError(Exception):
    """백엔드 읽기 실패."""


class Gone(BackendError):
    """404: 없거나 닫힌 공고."""


def _is_id(value):
    """양의 정수인가(bool은 아님)."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def base_url(env=None) -> str:
    """LV_BACKEND_URL 또는 DEFAULT_BASE(끝 '/'는 지움). env가 None이면 os.environ을 읽는다. http·https만 받고 사용자·암호·쿼리·
    조각·공백·제어 글자가 있거나 호스트·포트가 잘못됐으면 BackendError다(메시지에 주소는 넣지 않는다)."""
    value = (os.environ if env is None else env).get('LV_BACKEND_URL') or DEFAULT_BASE
    try:
        parts = urllib.parse.urlsplit(value)
        parts.port   # 숫자가 아니거나 범위 밖이면 ValueError
    except ValueError:
        raise BackendError('LV_BACKEND_URL의 호스트나 포트가 잘못됐습니다') from None
    if (parts.scheme not in ('http', 'https') or not parts.hostname or '@' in parts.netloc
            or '?' in value or '#' in value or any(c <= ' ' or c == '\x7f' for c in value)):
        raise BackendError('LV_BACKEND_URL은 사용자·암호·쿼리·조각이 없는 http·https 주소여야 합니다')
    return value.rstrip('/')


def get_json(path, timeout=None) -> object:
    """base_url() + path를 GET해 JSON 값을 돌려준다. timeout이 None이면 부를 때의 TIMEOUT_S다. 404는 Gone, 5xx·연결 오류·시간
    초과는 RETRIES번 다시 한 뒤 BackendError, 다른 4xx·깨진 JSON·보낼 수 없는 경로는 바로 BackendError다."""
    url = base_url() + path
    timeout = TIMEOUT_S if timeout is None else timeout
    error = None
    for attempt in range(RETRIES + 1):
        if attempt:
            _sleep(2 ** (attempt - 1))
        try:
            with _OPENER.open(urllib.request.Request(url, headers=_HEADERS), timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            status = e.code
            e.close()
            if status == 404:
                raise Gone('HTTP 404') from None
            if status < 500:
                raise BackendError(f'HTTP {status}') from None
            error = f'HTTP {status}'
        except http.client.InvalidURL:
            # 경로에 공백·제어 글자. 다시 해도 같다.
            raise BackendError('요청 주소가 잘못됐습니다') from None
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            # 연결 실패·시간 초과·본문을 받는 중 끊김·깨진 응답
            error = '백엔드에 연결하지 못했습니다'
        except ValueError:
            # 보내기 전 검사 실패(ASCII가 아닌 경로 등). 다시 해도 같다.
            raise BackendError('요청을 보내지 못했습니다') from None
        else:
            try:
                return json.loads(raw.decode('utf-8'))
            except (ValueError, RecursionError):
                raise BackendError('응답 JSON을 읽지 못했습니다') from None
    raise BackendError(error)


def _list_page(page):
    """목록 한 쪽의 (content, totalPages, totalElements). 모양이 다르면 BackendError. totalElements는 0 이상 정수가 아니면
    None이다(목록 모양 검사에는 넣지 않는다)."""
    body = get_json(f'/api/postings?status={urllib.parse.quote(STATUS_OPEN)}&page={page}&size={PAGE_SIZE}')
    content = body.get('content') if isinstance(body, dict) else None
    total = body.get('totalPages') if isinstance(body, dict) else None
    if not (isinstance(content, list) and isinstance(total, int) and not isinstance(total, bool)):
        raise BackendError('목록 답의 모양이 다릅니다')
    elements = body.get('totalElements')
    if not (isinstance(elements, int) and not isinstance(elements, bool) and elements >= 0):
        elements = None
    return content, total, elements


def list_postings() -> tuple[list[int], bool]:
    """진행 중인 공고 번호(처음 나온 차례, 겹침 없음, 양의 정수만)와 목록을 끝까지 받았는지. 첫 쪽이 실패하면 BackendError,
    둘째 쪽부터 실패하면 (받은 만큼, False), MAX_PAGES에 닿고 쪽이 더 있으면 complete는 False다.
    쪽 사이에 공고가 닫히거나 열리면 쪽이 밀려 진행 중 공고를 건너뛸 수 있다. 그래서 둘째 쪽부터의 totalElements가 첫 쪽의 것과
    다르거나, 첫 쪽에 totalElements(0 이상 정수)가 없어 맞춰 볼 수 없으면 complete는 False다(쪽은 끝까지 읽는다). 매핑은
    complete가 거짓이면 색인에서 공고를 지우지 않는다."""
    ids, seen, stable, first = [], set(), True, None
    for page in range(MAX_PAGES):
        try:
            content, total, elements = _list_page(page)
        except BackendError:
            if page == 0:
                raise
            return ids, False
        if page == 0:
            first = elements
        elif first is None or elements != first:
            stable = False
        for row in content:
            pid = row.get('postingId') if isinstance(row, dict) else None
            if _is_id(pid) and pid not in seen:
                seen.add(pid)
                ids.append(pid)
        if not content or page + 1 >= total:
            return ids, stable
    return ids, False


def _shape_ok(analysis):
    """posting_lines가 도는 칸의 모양: analysis는 null이거나 {recruitUnits: [{items: [{…}]}]}이고, 필수·우대 항목의 text는 글이나
    null, requirements는 객체 목록이다."""
    if analysis is None:
        return True
    units = analysis.get('recruitUnits') if isinstance(analysis, dict) else None
    if not isinstance(units, list):
        return False
    for unit in units:
        items = unit.get('items') if isinstance(unit, dict) else None
        if not (isinstance(items, list) and all(isinstance(i, dict) for i in items)):
            return False
        for i in items:
            reqs = i.get('requirements')
            if i.get('category') in _LINE_CATEGORIES and not (
                    (i.get('text') is None or isinstance(i.get('text'), str))
                    and isinstance(reqs, list) and all(isinstance(r, dict) for r in reqs)):
                return False
    return True


def posting_detail(posting_id) -> dict:
    """GET /api/postings/{posting_id}. posting_id가 양의 정수가 아니면 ValueError(요청 없음). 답의 postingId가 다르거나 줄 칸의
    모양이 다르면 BackendError, 404는 Gone이다."""
    if not _is_id(posting_id):
        raise ValueError('공고 번호는 양의 정수여야 합니다')
    detail = get_json(f'/api/postings/{posting_id}')
    if not (isinstance(detail, dict) and _is_id(detail.get('postingId')) and detail['postingId'] == posting_id):
        raise BackendError('상세 답의 공고 번호가 다릅니다')
    if not _shape_ok(detail.get('analysis')):
        raise BackendError('상세 답의 모양이 다릅니다')
    return detail


def _key(text):
    """줄 키. 짝 없는 surrogate가 있으면 백엔드 fingerprint처럼 그 글자를 '?'로 바꾼 UTF-8의 sha256이다."""
    try:
        return line_key(text)
    except UnicodeEncodeError:
        return hashlib.sha256(normalize(text).encode('utf-8', 'replace')).hexdigest()


def _clean(text):
    """짝 없는 surrogate를 하나마다 '?'로 바꾼 글(백엔드가 fingerprint에 쓴 바이트와 같다). 없으면 받은 그대로(같은 글)."""
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:
        return text.encode('utf-8', 'replace').decode('utf-8')
    return text


def posting_lines(detail) -> list[tuple[str, str, list]]:
    """posting_detail의 답 → [(lineKey, 줄 글, requirements)]. 모집 단위·항목은 받은 차례로 돌고 필수·우대만 본다. 줄 글이 null이거나
    키가 None(정리하면 빈 글)인 줄은 빼고, 같은 키는 처음 것 하나만 남긴다(그 요건을 쓴다). analysis가 없거나 null이면 [].
    줄 글은 받은 그대로이되 짝 없는 surrogate만 하나마다 '?'로 바꾼다(_clean)."""
    analysis = detail.get('analysis')
    if analysis is None:
        return []
    out, seen = [], set()
    for unit in analysis['recruitUnits']:
        for i in unit['items']:
            text = i.get('text')
            if i.get('category') not in _LINE_CATEGORIES or text is None:
                continue
            key = _key(text)
            if key is None or key in seen:
                continue
            seen.add(key)
            out.append((key, _clean(text), i['requirements']))
    return out

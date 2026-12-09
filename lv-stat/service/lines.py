"""lv-stat 2판: 공고 줄의 키·줄 기록·공고 색인·보고서 파일(CONTRACT C2). 2026-11-28.

- 줄 키(lineKey)는 normalize한 줄 글의 UTF-8 SHA-256(소문자 16진수 64자)이다. normalize는 NFC → Unicode White_Space 25자(WS)
  묶음을 한 칸으로 → 앞뒤의 U+0000~U+0020(TRIM)을 지움이다. 백엔드 SkillCategoryService.fingerprint(NFC → 공백 묶음
  (UNICODE_CHARACTER_CLASS)을 한 칸으로 → trim())와 같은 글이 된다. 웹도 같은 표(tests/test_lines.py의 VECTORS)를 따른다.
- 파일은 <data_dir>/lines/ 아래다(폴더 0700, 파일 0600): <lineKey>.json(줄 기록)·postings.json(공고 색인)·report.json(보고서).
  어느 파일에도 줄 글·공고 글이 없다. 문제 글에도 값을 넣지 않는다(예외 글이 로그에 남을 수 있으므로).
- 줄 기록의 검사는 record_problems 하나에 모았다. LineStore.write는 문제가 있는 기록을 쓰지 않고, read는 그런 기록을 없는
  것으로 본다(그 줄은 다시 분류된다).
- attempts는 이 mapVersion에서 이 줄을 LLM에 보낸 실행 수다. 세는 규칙은 매핑(A9)이 정한다.
- 표준 라이브러리만 쓴다.
"""
import datetime
import hashlib
import json
import os
import re
import tempfile
import unicodedata

from defs import BRANCHES, CODES, RELATIONS

SCHEMA_LINE = 'lv-stat-line/1'
SCHEMA_INDEX = 'lv-stat-postings/1'
SCHEMA_REPORT = 'lv-stat-report/1'
STATUSES = ('mapped', 'excluded', 'undecided', 'failed')
SOURCES = ('team', 'rule', 'llm')
UNAVAILABLE = ('llm_off', 'no_key', 'no_sdk', 'cap_reached', 'key_rejected')   # LLM을 쓸 수 없어 보내지 못한 원인
FAILED = ('api_error', 'bad_output', 'refusal')                                 # LLM에 보냈는데 답을 쓰지 못한 원인
CAUSES = UNAVAILABLE + FAILED

WS = re.compile('[\t\n\x0b\x0c\r \x85\xa0\U00001680\U00002000-\U0000200a\U00002028\U00002029\U0000202f\U0000205f\U00003000]+')
TRIM = ''.join(chr(c) for c in range(0x21))

_FIELDS = ('status', 'reason', 'categories', 'names', 'kinds', 'branches', 'aiTool', 'source')   # make_record의 fields
_KEYS = ('schema', 'lineKey', 'mapVersion', *_FIELDS, 'cause', 'attempts', 'mappedAt')
_KEY = re.compile('[0-9a-f]{64}')
_PID = re.compile('[0-9]+')
_INDEX_ENTRY = ('jobId', 'lineKeys', 'mappedAt')
_INDEX = 'postings.json'
_REPORT = 'report.json'


def _is_key(value):
    """소문자 16진수 64자인가."""
    return isinstance(value, str) and _KEY.fullmatch(value) is not None


def _is_text(value):
    """빈 글이 아닌 글인가."""
    return isinstance(value, str) and value != ''


def _one_of(allowed):
    """allowed 안의 글인가를 보는 함수."""
    return lambda value: isinstance(value, str) and value in allowed


def _is_count(value):
    """0 이상의 정수인가(bool은 아님)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


# 줄 기록의 목록 칸: 줄마다 칸 이름 → 값 검사
_ENTRIES = {
    'names': {'name': _is_text, 'kind': _is_text, 'category': _one_of(CODES), 'relation': _one_of(RELATIONS)},
    'kinds': {'kind': _is_text, 'category': _one_of(CODES)},
    'branches': {'branch': _one_of(BRANCHES), 'category': _one_of(CODES)},
}


def normalize(text: str) -> str:
    """NFC → WS 묶음을 한 칸으로 → 앞뒤 TRIM 글자를 지움. 백엔드 fingerprint와 같은 글이다."""
    return WS.sub(' ', unicodedata.normalize('NFC', text)).strip(TRIM)


def line_key(text: str) -> str | None:
    """normalize한 글의 UTF-8 SHA-256(소문자 16진수 64자). 정리한 글이 비면 None."""
    norm = normalize(text)
    return hashlib.sha256(norm.encode('utf-8')).hexdigest() if norm else None


def now_iso() -> str:
    """지금(UTC)을 'YYYY-MM-DDTHH:MM:SSZ'로."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def make_record(key, fields, map_version, mapped_at, cause=None, attempts=0) -> dict:
    """줄 기록(C2). fields는 status reason categories names kinds branches aiTool source 칸이다.
    검사는 하지 않는다(record_problems·LineStore.write가 한다)."""
    return {'schema': SCHEMA_LINE, 'lineKey': key, 'mapVersion': map_version, **fields,
            'cause': cause, 'attempts': attempts, 'mappedAt': mapped_at}


def record_problems(rec, key=None) -> list[str]:
    """줄 기록의 문제 글 목록. 비어 있으면 맞는 기록이다. key가 있으면 lineKey가 그 키와 같아야 한다.
    칸 모음이 _KEYS와 다르면 그 문제 하나만 돌려준다. 아니면 값(정한 값 안, names·kinds·branches의 줄은 C2의 칸만)과
    일관성(상태·원인·출처·attempts)을 본다. 문제 글에는 칸 이름만 쓰고 기록의 값은 쓰지 않는다."""
    if not isinstance(rec, dict):
        return ['기록이 객체가 아닙니다']
    if set(rec) != set(_KEYS):
        missing = [k for k in _KEYS if k not in rec]
        extra = sorted(str(k) for k in rec if k not in _KEYS)
        return [f'칸이 {" ".join(_KEYS)}가 아닙니다(없음 {missing}, 남음 {extra})']
    out = []
    status, cause, source, attempts = rec['status'], rec['cause'], rec['source'], rec['attempts']
    # 값
    if rec['schema'] != SCHEMA_LINE:
        out.append(f'schema: {SCHEMA_LINE}이 아닙니다')
    if not _is_key(rec['lineKey']):
        out.append('lineKey: 소문자 16진수 64자가 아닙니다')
    elif key is not None and rec['lineKey'] != key:
        out.append('lineKey: 파일 키와 다릅니다')
    for name in ('mapVersion', 'mappedAt'):
        if not _is_text(rec[name]):
            out.append(f'{name}: 글이 아니거나 빈 글입니다')
    if not _one_of(STATUSES)(status):
        out.append(f'status: {"·".join(STATUSES)} 중 하나가 아닙니다')
    if status == 'excluded':
        if not _one_of(('qsh', 'none'))(rec['reason']):
            out.append('reason: excluded인데 qsh·none이 아닙니다')
    elif rec['reason'] is not None:
        out.append('reason: excluded가 아닌데 null이 아닙니다')
    if not (isinstance(rec['categories'], list) and all(map(_one_of(CODES), rec['categories']))):
        out.append('categories: CODES 안의 값 목록이 아닙니다')
    for field, checks in _ENTRIES.items():
        rows = rec[field]
        if not (isinstance(rows, list) and all(isinstance(r, dict) and set(r) == set(checks) for r in rows)):
            out.append(f'{field}: 칸이 {" ".join(checks)}인 줄의 목록이 아닙니다')
            continue
        for name, ok in checks.items():
            if not all(ok(r[name]) for r in rows):
                out.append(f'{field}[].{name}: 정한 값이 아닙니다')
    if not isinstance(rec['aiTool'], bool):
        out.append('aiTool: 참·거짓이 아닙니다')
    if not _one_of(SOURCES)(source):
        out.append(f'source: {"·".join(SOURCES)} 중 하나가 아닙니다')
    if not (cause is None or _one_of(CAUSES)(cause)):
        out.append('cause: null이나 CAUSES 안의 값이 아닙니다')
    if not _is_count(attempts):
        out.append('attempts: 0 이상의 정수가 아닙니다')
    # 일관성
    if status != 'mapped' and (any(rec[f] != [] for f in ('categories', 'names', 'kinds', 'branches'))
                               or rec['aiTool'] is not False):
        out.append('mapped가 아닌데 categories·names·kinds·branches가 []가 아니거나 aiTool이 거짓이 아닙니다')
    if status == 'failed' and not _one_of(FAILED)(cause):
        out.append('failed인데 cause가 FAILED 안이 아닙니다')
    if status == 'undecided' and not _one_of(UNAVAILABLE)(cause):
        out.append('undecided인데 cause가 UNAVAILABLE 안이 아닙니다')
    if source == 'llm' and cause is not None:
        out.append('source가 llm인데 cause가 null이 아닙니다')
    sent = status == 'failed' or _one_of(FAILED)(cause) or source == 'llm'   # LLM에 보낸 줄
    if sent and not (_is_count(attempts) and attempts >= 1):
        out.append('LLM에 보낸 줄(failed·FAILED 원인·source llm)인데 attempts가 1 이상이 아닙니다')
    return out


def write_json(path, data):
    """1판 worker.write_json과 같은 방식이다: 같은 폴더의 임시 파일(.<이름>.*.tmp, mkstemp라 0600)에 다 쓰고 fsync한 뒤
    os.replace로 바꾼다. 읽는 쪽은 옛 파일이나 새 파일만 본다. 쓰다 실패하면 임시 파일을 지우고 예외를 그대로 올린다(옛 파일은 그대로)."""
    folder, name = os.path.split(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=f'.{name}.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _read_json(path):
    """JSON 파일 → 값. 없거나 깨졌으면 None."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _index_problems(postings):
    """공고 색인 postings(공고 번호 → {jobId, lineKeys, mappedAt})의 문제 글 목록. 비어 있으면 맞다."""
    if not isinstance(postings, dict):
        return ['postings: 객체가 아닙니다']
    out = []
    for pid, entry in postings.items():
        if not (isinstance(pid, str) and _PID.fullmatch(pid)):
            out.append('postings: 공고 번호가 숫자 글이 아닙니다')
            continue
        at = f'postings[{pid}]'
        if not (isinstance(entry, dict) and set(entry) == set(_INDEX_ENTRY)):
            out.append(f'{at}: 칸이 {" ".join(_INDEX_ENTRY)}가 아닙니다')
            continue
        if entry['jobId'] != 'be:' + pid:
            out.append(f'{at}.jobId: be:{pid}가 아닙니다')
        if not (isinstance(entry['lineKeys'], list) and all(map(_is_key, entry['lineKeys']))):
            out.append(f'{at}.lineKeys: 소문자 16진수 64자의 목록이 아닙니다')
        if not _is_text(entry['mappedAt']):
            out.append(f'{at}.mappedAt: 글이 아니거나 빈 글입니다')
    return out


class LineStore:
    """<data_dir>/lines/의 줄 기록·공고 색인·보고서. 만들 때 lines/를 0700으로 만든다(있던 폴더도 0700으로 바꾼다)."""

    def __init__(self, data_dir):
        root = os.path.abspath(data_dir)
        self.dir = os.path.join(root, 'lines')
        self.spend_path = os.path.join(root, 'llm-spend.json')
        self.lock_path = os.path.join(root, '.mapping.lock')
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)

    def _path(self, key):
        if not _is_key(key):
            raise ValueError('줄 키가 소문자 16진수 64자가 아닙니다')
        return os.path.join(self.dir, key + '.json')

    def read(self, key) -> dict | None:
        """그 키의 줄 기록. 없거나, 깨졌거나, lineKey가 다르거나, record_problems가 있으면 None(그 줄은 다시 분류된다).
        key가 소문자 16진수 64자가 아니면 ValueError."""
        rec = _read_json(self._path(key))
        return None if record_problems(rec, key) else rec

    def write(self, record):
        """record_problems가 있으면 ValueError를 내고 아무것도 쓰지 않는다."""
        problems = record_problems(record)
        if problems:
            raise ValueError('줄 기록이 맞지 않습니다: ' + '; '.join(problems))
        write_json(self._path(record['lineKey']), record)

    def read_index(self) -> dict[str, dict]:
        """공고 색인의 postings(공고 번호 → {jobId, lineKeys, mappedAt}). 없거나 깨졌으면 {}."""
        data = _read_json(os.path.join(self.dir, _INDEX))
        if isinstance(data, dict) and data.get('schema') == SCHEMA_INDEX and not _index_problems(data.get('postings')):
            return data['postings']
        return {}

    def write_index(self, postings, updated_at):
        """공고 번호는 숫자 글, 공고마다 칸은 jobId lineKeys mappedAt뿐(공고 글 칸 없음), jobId == 'be:' + 번호, lineKeys는
        소문자 16진수 64자의 목록, mappedAt·updated_at은 빈 글이 아닌 글이어야 한다. 아니면 ValueError를 내고 쓰지 않는다."""
        problems = _index_problems(postings)
        if not _is_text(updated_at):
            problems.append('updatedAt: 글이 아니거나 빈 글입니다')
        if problems:
            raise ValueError('공고 색인이 맞지 않습니다: ' + '; '.join(problems))
        write_json(os.path.join(self.dir, _INDEX),
                   {'schema': SCHEMA_INDEX, 'updatedAt': updated_at, 'postings': postings})

    def write_report(self, report):
        """schema가 SCHEMA_REPORT가 아니면 ValueError."""
        if not (isinstance(report, dict) and report.get('schema') == SCHEMA_REPORT):
            raise ValueError(f'보고서의 schema가 {SCHEMA_REPORT}이 아닙니다')
        write_json(os.path.join(self.dir, _REPORT), report)

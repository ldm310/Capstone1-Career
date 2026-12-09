"""lv-stat 2판: 공고 줄 매핑 실행. 스테이징 백엔드의 진행 중 공고마다 필수·우대 줄을 분류해(규칙 먼저, 남은 줄은 LLM) 줄 기록·
공고 색인·점검 숫자(lines/, CONTRACT '공고 줄 기록 (lines/)')를 쓴다. 2026-11-28.

작업자가 시작할 때 자식 프로세스로 한 번, 서버에서 손으로 --map-postings로 돈다(worker.py). 호출 수·센 값은 tests/test_mapping.py가
정하고, 여기에는 시험이 정하지 못하는 판단만 적는다.

- 잠금은 <data_dir>/.mapping.lock이다. 작업자 잠금(.worker.lock)과 따로다(작업자가 도는 동안 그 자식이 매핑을 돌린다). LLM 손잡이
  (open_llm)는 잠금을 잡은 뒤에만 연다. 비용 기록(SpendLog)은 파일을 한 번 읽고 통째로 다시 쓰므로 한 프로세스만 써야 한다.
- 색인은 없는 기록을 가리키지 않는다. 공고는 그 공고의 모든 키에 기록이 생긴 뒤에만 색인에 들어간다. LLM 묶음을 기다리는 줄이
  있는 공고는 그 묶음을 보낸 뒤에 들어간다. 끊기면(예외·SIGTERM의 SystemExit) 묶음에 남은 줄은 기록하지 않고 그 공고도 색인에
  넣지 않는다(다음 실행이 다시 한다). 시간 상한·연속 실패로 멈춘 것은 끊김이 아니라 남은 묶음을 보낸다.
- postingsPending은 시간 상한·연속 실패·끊김으로 이번에 받지 않은 공고 수다. 끊기면 그때 처리하던 공고(색인에 넣지 못함)와 그 뒤
  공고를 센다. 받을 공고를 다 받은 뒤 마지막 묶음에서 끊기면 0이다.
- 공고 하나를 다루다 BackendError·Gone 밖의 예외(예: 상세 모양 검사를 지난 techs[]의 항목이 객체가 아님)가 나면 그 공고는 실패
  (postingsFailed)로 세고 다음 공고로 간다. 백엔드는 답했으므로 연속 실패에는 넣지 않는다. 공고의 줄은 먼저 모두 나누고 규칙으로
  분류만 한 뒤(부작용 없음) 기록을 쓰므로, 그 공고의 줄은 하나도 쓰지 않고 색인에도 넣지 않는다. 같은 줄이 뒤 공고에 있으면 그
  공고에서 정한다. 기록 쓰기·LLM 묶음의 예외는 공고 하나의 일이 아니라 실행을 끊는다.
- 목록에 없는 공고는 목록이 완전하고 남은 공고가 없고 끊기지 않았을 때만 색인에서 지운다. 목록 첫 쪽이 실패하면 색인 파일을
  다시 쓰지 않는다. 404(Gone)는 닫힌 공고라 색인에서 빼고, 백엔드가 답한 것이므로 연속 실패를 끊는다.
- 비용 기록을 쓰다 OSError가 나면(LLM 손잡이가 낸다) 이번 실행에서는 더 보내지 않는다. 그 묶음의 줄과 남은 ask 줄은 대체 답(없으면
  undecided)과 원인 cap_reached로 쓴다(UNAVAILABLE이라 다음 시작이 다시 보낸다. A7도 읽지 못한 비용 기록은 cap_reached다). 보고서의
  llm.capReached도 참이다. 로그에는 예외 종류만 남긴다(예외 글에 경로가 들 수 있다).
- unknownTeamNames는 이번 실행에서 분류한 줄의 Decision.unknown(정의에 없던 팀 기술·능력 이름 수)의 합이다. LLM이 낸 정의에 없는
  이름은 세지 않는다. topNames는 mapped 줄의 이름 칸을 줄마다 한 번 센다. 예약 이름(classify.UNKNOWN_NAME)은 기술 이름이 아니라
  세지 않는다.
- 줄 글은 분류(Rules.decide)와 LLM 요청에만 쓰고 파일·로그에 남기지 않는다. 로그에는 수·공고 번호·예외 종류만 남긴다.
- 「Claude 임시값」: DETAIL_GAP_S(상세 한 번이 RDS 질의 약 9번)·INDEX_FLUSH·RUN_LIMIT_S·STOP_AFTER_FAILS·TOP_NAMES.
  MAX_ATTEMPTS는 설계 5.2 '줄마다 최대 3번'이다(줄마다 LLM에 보낸 실행 수의 상한. 한 실행 안의 다시 부르기 llm.RETRIES와 다르다).
- 표준 라이브러리만 쓴다(anthropic은 open_llm 안에서만 불러온다).
"""
import collections
import fcntl
import logging
import os
import time

import backend_api
from backend_api import BackendError, Gone
from classify import UNKNOWN_NAME, Rules, from_llm, map_version
from defs import CODES, load
from lines import CAUSES, FAILED, SCHEMA_REPORT, SOURCES, UNAVAILABLE, LineStore, make_record, now_iso
from llm import BATCH, open_llm

DETAIL_GAP_S = 1.0       # 「Claude 임시값」 상세 사이 간격(초)
INDEX_FLUSH = 25         # 「Claude 임시값」 이만큼 공고를 색인에 넣을 때마다 색인을 쓴다
RUN_LIMIT_S = 3600       # 「Claude 임시값」 한 번 실행의 시간 상한(초)
STOP_AFTER_FAILS = 5     # 「Claude 임시값」 상세가 연속으로 이만큼 실패하면 멈춘다
TOP_NAMES = 20           # 「Claude 임시값」 보고서 topNames의 수
MAX_ATTEMPTS = 3         # 설계 5.2: 줄마다 LLM에 보내는 실행 수의 상한

STATUS_KEYS = ('mapped', 'excluded_qsh', 'excluded_none', 'undecided', 'failed')

log = logging.getLogger(__name__)


class Busy(RuntimeError):
    """다른 줄 매핑이 .mapping.lock을 잡고 있다."""


def needs_work(rec, map_version, llm_usable, retry_failed) -> bool:
    """이 줄을 이번 실행에서 다시 분류해야 하는가. 기록이 없거나 mapVersion이 다르면 참, cause가 UNAVAILABLE이면 LLM을 쓸 수
    있을 때, FAILED이면 LLM을 쓸 수 있고 (retry_failed이거나 attempts < MAX_ATTEMPTS)일 때 참이다. 그 밖에는 거짓이다."""
    if rec is None or rec['mapVersion'] != map_version:
        return True
    if rec['cause'] in UNAVAILABLE:
        return llm_usable
    if rec['cause'] in FAILED:
        return llm_usable and (retry_failed or rec['attempts'] < MAX_ATTEMPTS)
    return False


def _keys(index):
    """색인의 서로 다른 줄 키(정렬)."""
    return sorted({k for entry in index.values() for k in entry['lineKeys']})


def build_report(store, index, *, map_version, listed, list_complete, failed, pending, unknown, llm, started_at, finished_at,
                 complete) -> dict:
    """점검 숫자(C2 report.json + A9의 더한 칸). store는 read(key)를 가진 것(LineStore)이다. 색인의 서로 다른 키마다 기록을 읽어
    센다(없거나 맞지 않는 기록은 lines에만 들어간다). bySource·byCategory·topNames는 mapped 줄만 센다."""
    by_status = dict.fromkeys(STATUS_KEYS, 0)
    by_source = dict.fromkeys(SOURCES, 0)
    by_category = dict.fromkeys(CODES, 0)
    by_cause = dict.fromkeys(CAUSES, 0)
    names = collections.Counter()
    pending_lines = 0
    keys = _keys(index)
    for key in keys:
        rec = store.read(key)
        if rec is None:
            continue
        status = rec['status'] if rec['status'] != 'excluded' else 'excluded_' + rec['reason']
        by_status[status] += 1
        cause = rec['cause']
        if cause is not None:
            by_cause[cause] += 1
            if cause in UNAVAILABLE or rec['attempts'] < MAX_ATTEMPTS:   # 다음 실행이 LLM을 쓸 수 있을 때 보낼 줄
                pending_lines += 1
        if rec['status'] == 'mapped':
            by_source[rec['source']] += 1
            for c in rec['categories']:
                by_category[c] += 1
            names.update({n['name'] for n in rec['names']} - {UNKNOWN_NAME})
    top = sorted(names.items(), key=lambda x: (-x[1], x[0].casefold(), x[0]))[:TOP_NAMES]
    return {
        'schema': SCHEMA_REPORT, 'updatedAt': finished_at, 'mapVersion': map_version,
        'listed': listed, 'listComplete': list_complete, 'postings': len(index), 'postingsFailed': failed,
        'postingsPending': pending, 'lines': len(keys),
        'byStatus': by_status, 'bySource': by_source, 'byCategory': by_category, 'topNames': [[n, c] for n, c in top],
        'byCause': by_cause, 'unknownTeamNames': unknown,
        'llm': {**llm.totals(), 'pendingLines': pending_lines, 'estimateUsd': llm.estimate_usd(pending_lines)},
        'run': {'startedAt': started_at, 'finishedAt': finished_at, 'complete': complete},
    }


class _Records:
    """한 실행 안의 줄 기록 읽기·쓰기. 키마다 한 번만 읽고, 쓴 기록으로 바꾼다(매핑은 잠금 안의 한 프로세스다)."""

    def __init__(self, store):
        self.store, self.cache = store, {}

    def read(self, key):
        if key not in self.cache:
            self.cache[key] = self.store.read(key)
        return self.cache[key]

    def write(self, rec):
        self.store.write(rec)
        self.cache[rec['lineKey']] = rec


class _Run:
    """매핑 한 번. go()가 보고서를 돌려준다. 차례는 run과 머리 설명을 본다."""

    def __init__(self, store, defs, api, llm, retry_failed, clock, sleep):
        self.store, self.defs, self.api, self.llm = store, defs, api, llm
        self.retry_failed, self.clock, self.sleep = retry_failed, clock, sleep
        self.mv = map_version(defs)
        self.rules = Rules(defs)
        self.records = _Records(store)
        self.index = store.read_index()
        self.done = set()          # 이번 실행에서 다룬 줄 키
        self.batch = []            # LLM에 보낼 줄: (키, 글, 규칙의 칸, attempts 시작값)
        self.waiting = []          # 묶음을 기다리는 공고: (번호, 키 목록)
        self.spend_broken = False  # 비용 기록을 쓰지 못함: 이번 실행에서는 더 보내지 않는다
        self.ids, self.listed, self.list_ok, self.list_complete = [], 0, False, False
        self.todo, self.next = [], 0  # 받을 공고와 아직 받지 않은 첫 공고의 자리(postingsPending = len(todo) - next)
        self.failed = self.pending = self.unknown = self.added = 0
        self.report = None

    # LLM을 지금 쓸 수 있는가와 쓸 수 없는 원인
    def usable(self):
        return self.llm.usable and not self.spend_broken

    def cause(self):
        return 'cap_reached' if self.spend_broken else self.llm.cause

    def go(self):
        started_at, t0 = now_iso(), self.clock()
        cut = True
        try:
            self._postings(t0)
            self._flush()                       # 끝까지 돌았으면 남은 묶음을 보낸다
            cut = False
        finally:
            self._finish(started_at, cut)
        return self.report

    def _postings(self, t0):
        try:
            self.ids, self.list_complete = self.api.list_postings()
        except BackendError as e:
            log.warning('공고 목록 실패: %s', type(e).__name__)
            return
        self.list_ok, self.listed = True, len(self.ids)
        usable = self.usable()
        self.todo = [pid for pid in self.ids if self._wanted(pid, usable)]
        log.info('줄 매핑 시작: 목록 %d, 받을 공고 %d, LLM %s', self.listed, len(self.todo),
                 'yes' if usable else f'no({self.cause()})')
        fails = 0
        for i, pid in enumerate(self.todo):
            self.next = i                        # 끊기면 이 공고부터 남은 공고다
            if fails >= STOP_AFTER_FAILS or self.clock() - t0 > RUN_LIMIT_S:
                break
            if i:
                self.sleep(DETAIL_GAP_S)
            try:
                detail = self.api.posting_detail(pid)
            except Gone:                         # 닫힌 공고
                self.index.pop(str(pid), None)
                fails = 0
                continue
            except BackendError as e:
                self.failed += 1
                fails += 1
                log.warning('공고 상세 실패 %d: %s', pid, type(e).__name__)
                continue
            fails = 0
            self._posting(pid, detail)
        else:
            self.next = len(self.todo)

    def _wanted(self, pid, usable):
        """받을 공고인가: 색인에 없거나, 색인의 키 중 needs_work가 참인 것이 있다."""
        entry = self.index.get(str(pid))
        return entry is None or any(needs_work(self.records.read(k), self.mv, usable, self.retry_failed)
                                    for k in entry['lineKeys'])

    def _posting(self, pid, detail):
        """공고 하나: 줄을 나누고 분류한 뒤(_decide, 예외면 그 공고만 실패) 기록을 쓰거나 묶음에 넣고, 색인에 넣거나 묶음을 기다린다."""
        try:
            keys, work = self._decide(detail)
        except Exception as e:                   # 모양이 틀린 공고 하나가 뒤 공고를 막지 않게(머리 설명)
            self.failed += 1
            log.warning('공고 처리 실패 %d: %s', pid, type(e).__name__)
            return
        for key, text, rec, d in work:
            self.done.add(key)
            if rec is None or needs_work(rec, self.mv, self.usable(), self.retry_failed):   # 묶음을 보내며 LLM이 멈췄을 수 있다
                self._line(key, text, rec, d)
        if {k for k, _, _, _ in self.batch} & set(keys):
            self.waiting.append((pid, keys))
        else:
            self._add(pid, keys)

    def _decide(self, detail):
        """(정렬한 서로 다른 키, [(키, 글, 옛 기록, Decision)]). 부작용이 없다. 이번 실행에서 다룬 줄과 공고 안의 겹친 줄은 한 번만,
        기록이 있고 needs_work가 거짓인 줄은 빼고 규칙으로 분류한다."""
        keys, work, seen = [], [], set()
        for key, text, requirements in self.api.posting_lines(detail):
            keys.append(key)
            if key in self.done or key in seen:  # 같은 줄은 이번 실행에서 한 번만
                continue
            seen.add(key)
            rec = self.records.read(key)
            if rec is None or needs_work(rec, self.mv, self.usable(), self.retry_failed):
                work.append((key, text, rec, self.rules.decide(text, requirements)))
        return sorted(set(keys)), work

    def _line(self, key, text, rec, d):
        self.unknown += d.unknown
        base = rec['attempts'] if rec is not None and rec['mapVersion'] == self.mv else 0
        if not d.ask:
            self._write(key, d.fields, None, base)
        elif self.usable():
            self.batch.append((key, text, d.fields, base))
            if len(self.batch) >= BATCH:
                self._flush()
        else:
            self._write(key, d.fields, self.cause(), base)

    def _flush(self):
        """묶음을 보내 답을 쓰고, 묶음을 기다리던 공고를 색인에 넣는다."""
        if self.batch:
            batch, self.batch = self.batch, []
            try:
                out = self.llm.classify([(key, text) for key, text, _, _ in batch])
            except OSError as e:                 # 비용 기록을 쓰지 못함(머리 설명)
                log.warning('LLM 비용 기록을 쓰지 못해 이번 실행에서 더 보내지 않음: %s', type(e).__name__)
                self.spend_broken = True
                out = {key: ('cause', 'cap_reached') for key, _, _, _ in batch}
            for key, _, fields, base in batch:
                kind, value = out[key]
                if kind == 'ok':
                    self._write(key, from_llm(value, self.defs, fields)[0], None, base + 1)
                elif value in FAILED:
                    if fields['status'] == 'undecided':
                        fields = {**fields, 'status': 'failed'}
                    self._write(key, fields, value, base + 1)
                else:
                    self._write(key, fields, value, base)
        for pid, keys in self.waiting:
            self._add(pid, keys)
        self.waiting = []

    def _write(self, key, fields, cause, attempts):
        self.records.write(make_record(key, fields, self.mv, now_iso(), cause=cause, attempts=attempts))

    def _add(self, pid, keys):
        self.index[str(pid)] = {'jobId': f'be:{pid}', 'lineKeys': keys, 'mappedAt': now_iso()}
        self.added += 1
        if self.added % INDEX_FLUSH == 0:
            self.store.write_index(self.index, now_iso())

    def _finish(self, started_at, cut):
        self.pending = len(self.todo) - self.next
        if not cut and self.list_ok and self.list_complete and self.pending == 0:
            listed = {str(pid) for pid in self.ids}
            for pid in [p for p in self.index if p not in listed]:
                del self.index[pid]
        finished_at = now_iso()
        complete = not cut and self.list_complete and self.pending == 0 and self.failed == 0
        rep = build_report(self.records, self.index, map_version=self.mv, listed=self.listed,
                           list_complete=self.list_complete, failed=self.failed, pending=self.pending,
                           unknown=self.unknown, llm=self.llm, started_at=started_at, finished_at=finished_at,
                           complete=complete)
        if self.spend_broken:
            rep['llm']['capReached'] = True
        if self.list_ok:
            self.store.write_index(self.index, finished_at)
        self.store.write_report(rep)
        self.report = rep
        exhausted = 0
        for key in _keys(self.index):
            rec = self.records.read(key)
            if rec is not None and rec['status'] == 'failed' and rec['attempts'] >= MAX_ATTEMPTS:
                exhausted += 1
        s = rep['byStatus']
        log.info('줄 매핑 끝: 공고 %d/목록 %d, 줄 %d, 매핑 %d, 뺌 %d, 못 정함 %d, 실패 %d(시도를 다 쓴 줄 %d), 공고 실패 %d, 남은 공고 %d',
                 rep['postings'], rep['listed'], rep['lines'], s['mapped'], s['excluded_qsh'] + s['excluded_none'],
                 s['undecided'], s['failed'], exhausted, rep['postingsFailed'], rep['postingsPending'])


def _take_lock(path):
    """path를 flock(LOCK_EX | LOCK_NB)으로 잡은 파일 설명자(0600). 다른 매핑이 잡고 있으면 Busy."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:                         # 잠금 때문이 아니어도 설명자는 닫는다
        os.close(fd)
        if isinstance(e, BlockingIOError):
            raise Busy('다른 줄 매핑이 돌고 있습니다') from None
        raise
    return fd


def run(data_dir, *, retry_failed=False, defs=None, api=None, llm=None, clock=time.monotonic, sleep=time.sleep) -> dict:
    """매핑 한 번을 돌리고 보고서를 돌려준다. 다른 매핑이 돌고 있으면 Busy. defs의 기본은 defs.load(), api의 기본은 backend_api
    모듈, llm의 기본은 잠금을 잡은 뒤의 open_llm(data_dir, defs)다. retry_failed가 참이면(--retry-failed) 시도 MAX_ATTEMPTS번을 다
    쓴 failed 줄도 보낸다. 예외와 SystemExit는 색인·보고서를 쓰고 잠금을 푼 뒤 그대로 나간다."""
    store = LineStore(data_dir)
    fd = _take_lock(store.lock_path)
    try:
        defs = load() if defs is None else defs
        api = backend_api if api is None else api
        llm = open_llm(data_dir, defs) if llm is None else llm
        return _Run(store, defs, api, llm, retry_failed, clock, sleep).go()
    finally:
        os.close(fd)

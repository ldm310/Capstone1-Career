"""공고 하나씩 평가하는 독립 자식. 모든 오류는 고정 코드로만 보관한다."""
import argparse
from contextlib import closing, contextmanager
import http.client
import ipaddress
import logging
import os
from pathlib import Path
import signal
import sys
from threading import Thread
import time
from urllib.parse import urlencode, urlsplit

sys.dont_write_bytecode = True
HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import detail_llm as llm
import detail_queue as queue
from detail_context import current_context
from detail_protocol import DetailError, focus_rows, packet, strict_json, valid_job

DEFAULT_ORIGIN = 'http://127.0.0.1:3001'
MAX_RESPONSE = 512 * 1024


@contextmanager
def deadline(seconds):
    """자식의 메인 스레드에서 지속적으로 조금씩 응답하는 상대도 제한 시간 안에 끝낸다."""
    def expire(*unused):
        raise TimeoutError
    previous = signal.signal(signal.SIGALRM, expire)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def origin(url):
    if not isinstance(url, str) or not url.isascii() or not url.isprintable() or url.strip() != url:
        raise ValueError('invalid_config')
    parsed = urlsplit(url)
    if (parsed.scheme != 'http' or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ('', '/') or '?' in url or '#' in url):
        raise ValueError('invalid_config')
    host = '127.0.0.1' if parsed.hostname == 'localhost' else parsed.hostname
    if '%' in host or not ipaddress.ip_address(host).is_loopback or parsed.port == 0:
        raise ValueError('invalid_config')
    return host, parsed.port or 80


def fetch_focus(url, job):
    if not valid_job(job):
        raise DetailError('invalid_input')
    host, port = origin(url)
    # A direct HTTPConnection never consults proxy settings or follows redirects.
    try:
        with deadline(8), closing(http.client.HTTPConnection(host, port, timeout=5)) as connection:
            connection.request('GET', '/api/jobs/focus?' + urlencode({'jobId': job}),
                               headers={'Accept': 'application/json', 'Cache-Control': 'no-store'})
            with connection.getresponse() as response:
                if response.status != 200 or (response.length is not None and response.length > MAX_RESPONSE):
                    raise DetailError('focus_unavailable')
                raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise DetailError('focus_unavailable')
        return focus_rows(strict_json(raw)['items'])
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, RecursionError):
        raise DetailError('focus_unavailable') from None


def process_next(db, root, get_focus, client, budget):
    job = queue.claim(db)
    if job is None:
        return False
    try:
        inputs = packet(job)
        focus = current_context(root, job, inputs, get_focus)
        args, _, bound = llm.request(focus, inputs)
        if not queue.reserve(db, job, budget, bound):
            return True
        try:
            with deadline(60):
                reply = client.messages.create(**args)
        except Exception as error:
            timeout = isinstance(error, TimeoutError) or type(error).__name__ == 'APITimeoutError'
            raise DetailError('timeout' if timeout else 'provider_error') from None
        queue.settle(db, job, llm.actual_cost(reply))
        result = llm.decode(reply, focus, inputs['evidence'])
        current_context(root, job, inputs, get_focus)
        queue.finish(db, job, 'complete', result=result)
    except DetailError as error:
        queue.finish(db, job, 'failed', error=str(error))
    except Exception:
        # 원본 예외는 모델 답, 회원 정보, 네트워크 본문을 담을 수 있다.
        queue.finish(db, job, 'failed', error='worker_error')
    return True


def tick(db, root, get_focus, client, budget, reason):
    with queue.immediate(db):
        if reason is None and not queue.available(db, budget):
            reason = 'budget_exhausted'
        queue.heartbeat(db, reason)
        if reason == 'budget_exhausted':
            queue.block_queued(db, reason)
        if reason is not None:
            return False
    return process_next(db, root, get_focus, client, budget)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-dir', type=Path, required=True)
    ap.add_argument('--supervised', action='store_true')
    args = ap.parse_args()
    os.umask(0o077)
    logging.disable(logging.CRITICAL)

    def stop(*unused):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    if args.supervised:
        # 부모가 강제 종료되더라도 pipe의 쓰기 끝이 닫혀 이 자식도 종료된다.
        def watch_parent():
            os.read(sys.stdin.fileno(), 1)
            os.kill(os.getpid(), signal.SIGTERM)
        Thread(target=watch_parent, daemon=True).start()
    try:
        with queue.lock(args.data_dir), closing(queue.connect(args.data_dir)) as db:
            queue.recover(db)
            url = os.environ.get('LV_DETAIL_WEB_URL', DEFAULT_ORIGIN)
            try:
                origin(url)
                client, budget, reason = llm.open_client(os.environ)
            except ValueError:
                client, budget, reason = None, 0, 'invalid_config'
            try:
                while True:
                    processed = tick(db, args.data_dir, lambda job: fetch_focus(url, job), client, budget, reason)
                    if not processed:
                        time.sleep(5)
            finally:
                queue.heartbeat(db, 'offline')
                if client:
                    client.close()
    except BlockingIOError:
        return 1
    except Exception:
        return 1


if __name__ == '__main__':
    sys.exit(main())

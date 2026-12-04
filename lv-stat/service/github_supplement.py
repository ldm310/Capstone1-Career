"""현재 GitHub 작업의 미확정 S5 근거를 전용 자식에서만 Haiku로 보충한다."""
import importlib
import logging
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == '__main__':  # -I에서는 제품 디렉터리도 명시한다.
    sys.path[:0] = [str(HERE), str(HERE / 's2')]

import github_llm_client
import github_llm_store
from github_llm_packet import EXTENSIONS, build_packet
from github_llm_verdict import VERDICTS, anchors, bind_models, freeze, unique_items
from lines import write_json
import review_evidence as ev
import review_pipeline


def _summary(status):
    return dict(status=status, candidates=0, accepted=0, calls=0, reused=0, reasons={})


def trusted_environment(home, env):
    allowed = ('LANG', 'LC_ALL', 'ANTHROPIC_API_KEY', 'LV_GITHUB_LLM_ENABLED', 'LV_GITHUB_LLM_BUDGET_USD')
    return dict({k: env[k] for k in allowed if k in env}, LV_S2_HOME=str(Path(home).absolute()), PATH=os.defpath)


class Scan:
    """전체 계정 한 번의 탐색. 같은 대상의 재관측·재개는 영구 장부의 동일 요청과 결속한다."""

    def __init__(self, home, person, store_root, client, budget):
        self.home, self.person, self.store_root = home, person, store_root
        self.client, self.budget = client, budget
        self.records = {}
        self.summary = _summary('complete')
        self.seen = set()
        self.stop_reason = None

    def _ask(self, module, data, item, target, key):
        seen_bodies = set()
        for extension in EXTENSIONS:
            packet = build_packet(self.home, self.person, module, data, item, target, extension=extension)
            if packet.request.digest in seen_bodies:
                continue
            seen_bodies.add(packet.request.digest)
            # target_id와 factId는 추출 순번이다. 요청에는 실제 고정 소스·단위·측정 입력·정의·본문을 결속한다.
            semantic_target = {k: v for k, v in target.items() if k != 'target_id'}
            request_id = ev._digest([key, item['context'], sorted(anchors(item).values()), semantic_target,
                                     packet.request.digest])

            def decode(raw):
                answer = packet.decode(raw)
                if answer['choice'] is not None:
                    answer['choice'] = freeze(item, answer['choice'], request_id)
                return answer

            result = github_llm_store.execute(self.store_root, request_id, packet.request, self.budget,
                                              None if self.stop_reason else self.client, decode)
            if result['reused']:
                self.summary['reused'] += 1
            elif result['state'] in ('confirmed', 'uncertain') or result['reason'] == 'invalid_result':
                self.summary['calls'] += 1
            if result['state'] != 'confirmed':
                reason = result['reason']
                if reason in ('request_failed', 'invalid_usage', 'invalid_storage'):
                    self.stop_reason = reason
                return self.stop_reason if reason == 'no_client' and self.stop_reason else reason
            answer = result['answer']
            if answer.get('status') == 'accepted':
                self.records[key] = answer['choice']
                return None
            if not packet.needs_more(answer):
                break
        return 'insufficient_evidence'

    def resolve(self, module, data, items, admin):
        targets = {t['target_id']: t for t in data['s5_targets'] if t.get('trace') != 'no_trace'}
        reasons = self.summary['reasons']
        eligible = unique_items(items)
        ready = {i['targetId'] for i in eligible.values()}
        for item in items:
            tid = item['targetId']
            blocked = ('blocked', module, item['itemId'])
            if tid in targets and tid not in ready and tid not in admin and blocked not in self.seen:
                self.seen.add(blocked)
                self.summary['candidates'] += 1
                reason = item.get('reason')
                if reason not in ('source_missing', 'sensitive_source', 'unsupported_template', 'authorship_unverified',
                                  'candidate_omitted', 'context_incomplete'):
                    reason = 'context_incomplete'
                reasons[reason] = reasons.get(reason, 0) + 1
        for key, item in eligible.items():
            tid = item['targetId']
            if tid in admin or tid not in targets or key in self.seen:
                continue
            self.seen.add(key)
            self.summary['candidates'] += 1
            try:
                reason = self._ask(module, data, item, targets[tid], key)
            except github_llm_client.GithubLLMError as exc:
                reason = exc.code
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
        self.summary['accepted'] = len(self.records)
        return {tid: choice for tid, choice in bind_models(items, self.records).items() if tid not in admin}


def _write(home, snapshot, scan, done, total):
    write_json(home / VERDICTS, dict(snapshotDigest=ev._digest(snapshot), records=scan.records,
                                     summary=scan.summary, done=done, total=total))


def main():
    home, store_root = map(Path, sys.argv[1:])
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    # SDK 외의 모듈·git 자식은 키가 빠진 환경에서 실행한다.
    env = trusted_environment(home, os.environ)
    os.environ.pop('ANTHROPIC_API_KEY', None)
    client, budget, reason = github_llm_client.open_client(env)
    del env
    import s2_final
    snapshot = review_pipeline.load(home / review_pipeline.SNAPSHOT)
    person = None if reason else s2_final.L.load_person('P01')
    scan = Scan(home, person, store_root, client, budget)
    try:
        if reason:
            scan.summary['status'] = reason
            _write(home, snapshot, scan, 0, 0)
            return
        finalizer = review_pipeline.Finalizer(home, person, snapshot, resolve=scan.resolve)
        source = s2_final.load_vars('P01')
        _write(home, snapshot, scan, 0, len(source))
        for n, (key, data) in enumerate(source.items(), 1):
            data['s5_targets'] = [t for t in data.get('s5_targets', ()) if t.get('trace') != 'no_trace']
            module = importlib.import_module(s2_final.MODULE_OF[key])
            finalizer.finalize(key, module, data)
            _write(home, snapshot, scan, n, len(source))
        if scan.summary['reasons']:
            scan.summary['status'] = 'partial'
        _write(home, snapshot, scan, len(source), len(source))
    finally:
        if client is not None:
            client.close()


def _launch(argv, env, poll):
    from analyze import _spawn
    rc, _, _ = _spawn(argv, env, None, poll=poll, watch=env['LV_S2_HOME'])
    return rc


def run(home, env, progress=None, *, store_root):
    home = Path(home)
    path = home / VERDICTS
    # 이전 실행의 판정은 현재 추출과 다시 결속한 뒤에만 새로 게시한다.
    path.unlink(missing_ok=True)
    if env.get('LV_GITHUB_LLM_ENABLED') != 'on':
        return _summary('disabled')
    last = None

    def report():
        nonlocal last
        result = review_pipeline.load(path)
        if result and (result['done'], result['total']) != last:
            last = result['done'], result['total']
            if progress and last[1]:
                progress('계산', *last)
        return False

    if progress:
        progress('계산', None, None)
    argv = [sys.executable, '-I', '-B', str(HERE / 'github_supplement.py'), str(home.absolute()),
            str(Path(store_root).absolute())]
    try:
        rc = _launch(argv, trusted_environment(home, env), report)
        report()
        result = review_pipeline.load(path)
        if result:
            info = result['summary']
            if rc:
                info.update(status='interrupted')
            return info
    except (OSError, ValueError, KeyError):
        pass
    return _summary('interrupted')


if __name__ == '__main__':
    main()

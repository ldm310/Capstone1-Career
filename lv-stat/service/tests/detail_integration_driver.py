"""웹 계약 시험용 작업자 한 주기. 네트워크 모델 대신 요청에 담긴 근거 ID로 답한다."""
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import detail_worker as worker


class SyntheticMessages:
    def __init__(self, mode):
        self.mode = mode
        self.calls = 0

    def create(self, *, messages, **kwargs):
        self.calls += 1
        if self.mode == "crash":
            # 비용 예약 직후 프로세스가 죽어 정산할 수 없는 상황을 재현한다.
            os._exit(86)
        prompt = json.loads(messages[0]["content"])
        cases = {
            '합성 기준 "①"': ("code_metric", "배포 저장소 수", 72, "operation"),
            "합성 기준 ②": ("document_claim", "Apache Airflow", 24, "implementation"),
        }
        items = []
        for row in prompt["criteria"]:
            kind, label, score, gap = cases[row["criterion"]]
            fact, = [e for e in prompt["evidence"] if e["kind"] == kind and e["label"] == label]
            items.append(dict(seq=row["seq"], score=score, coverage="partial",
                              gaps=[gap], evidenceIds=[fact["id"]]))
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=json.dumps({"items": items}))],
                               usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def main():
    root, url, mode, budget = sys.argv[1:]
    root = Path(root)
    messages = SyntheticMessages(mode)
    client = SimpleNamespace(messages=messages)
    reason = "disabled" if mode == "disabled" else None
    os.umask(0o077)
    with worker.queue.lock(root), closing(worker.queue.connect(root)) as db:
        worker.queue.recover(db)
        worker.tick(db, root, lambda job: worker.fetch_focus(url, job), client, Decimal(budget), reason)
    print(messages.calls)


if __name__ == "__main__":
    main()

"""합성 게시 프로필과 웹 명령으로 재시작·입장 경합을 재현한다."""
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

SERVICE = Path(__file__).resolve().parents[1]
FRONTEND = SERVICE.parents[1] / "frontend"
sys.path.insert(0, str(SERVICE))
import worker
import review_store
import review_queue


def uuid4():
    return str(uuid.uuid4())


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    worker.write_json(path, obj)


class ReviewWorkerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "lv-stat"
        self.dirs = worker.Dirs(self.root)
        self.fixture = read(SERVICE / "tests/fixtures/lv-review-contract.json")
        self.namespace = "합성공간"
        self.subject = "synthetic-user"
        self.member = worker.profile_key(self.namespace, self.subject)
        self.ns = hashlib.sha256(self.namespace.encode()).hexdigest()
        self.store = self.root / "review" / self.ns
        self.original = self.job(status="done", profileKey=self.member)
        self.ob = dict(self.fixture["observations"][0], memberId=self.member, jobId=self.original["id"])
        self.profile(self.original, self.ob)
        self.req = dict(self.fixture["request"]["command"], requestId=uuid4(),
                        memberId=self.member, jobId=self.original["id"])

    def job(self, **fields):
        job = dict(id=uuid4(), namespace=self.namespace, subjectId=self.subject, login="fixture-user",
                   input="https://github.com/fixture-user", createdAt="2025-01-01T00:00:00.000Z",
                   status="queued")
        job.update(fields)
        save(self.root / "jobs" / (job["id"] + ".json"), job)
        return job

    def profile(self, job, observation, phase="done"):
        profile = dict(schema="lv-stat-profile/2", namespace=job["namespace"], subjectId=job["subjectId"],
                       login=job["login"], jobId=job["id"], analyzedAt=self.ob["analyzedAt"], phase2=phase,
                       categories={r["category"]: {"unknown": r["unknown"]} for r in self.ob["summary"]})
        if observation is not None:
            save(self.store / "members" / self.member / (job["id"] + ".json"), observation)
            profile["ruleRevision"] = observation["ruleRevision"]
        save(self.root / "profiles" / (self.member + ".json"), profile)
        return profile

    def send(self, cmd=None, actor="synthetic-admin"):
        cmd = self.req if cmd is None else cmd
        req = dict(self.fixture["request"], actor=actor, namespaceKey=self.ns, requestId=cmd["requestId"], command=cmd)
        save(self.store / "requests" / (req["requestId"] + ".json"), req)
        return req["requestId"]

    def drain(self):
        review_store.drain_requests(self.dirs)
        return read(self.store / "ledger.json")

    def receipt(self, rid=None):
        return self.drain()["receipts"][rid or self.req["requestId"]]

    def jobs(self):
        return [j for _, j in worker.list_jobs(self.dirs)]

    def publish(self, receipt, effect=None, revision=1, phase="done"):
        target = receipt["targetJobId"]
        job = next(j for j in self.jobs() if j["id"] == target)
        job.update(status="done", profileKey=self.member)
        save(self.root / "jobs" / (target + ".json"), job)
        ob = dict(self.ob, jobId=target, ruleRevision=revision, applications=[])
        if effect:
            ob["applications"] = [dict(itemId=self.ob["items"][0]["itemId"], decisionId=receipt["decisionId"],
                                       revision=receipt["revision"], source="admin", effect=effect)]
        self.profile(job, ob, phase=phase)
        return ob

    def test_rule_revision_competition_idempotency_and_queue_privacy(self):
        rid = self.send()
        other = self.send(dict(self.req, requestId=uuid4()), "second-reviewer")
        ledger = self.drain()
        self.assertEqual(ledger["revision"], 1)
        self.assertEqual(len(ledger["decisions"]), 1)
        saved, conflict = sorted(ledger["receipts"].values(), key=lambda r: r["state"], reverse=True)
        self.assertEqual((saved["state"], conflict["state"], conflict["code"]), ("queued", "conflict", "stale_rule_revision"))
        self.assertEqual({rid, other}, {saved["requestId"], conflict["requestId"]})
        self.send()
        self.assertEqual(self.drain(), ledger)
        self.send(dict(self.req, semantic={}), "different-actor")
        self.assertEqual(self.drain(), ledger)
        jobs = self.jobs()
        self.assertEqual(len(jobs), 2)
        self.assertEqual(set(next(j for j in jobs if j["status"] == "queued")),
                         {"id", "namespace", "subjectId", "login", "input", "createdAt", "status"})
        self.assertEqual((self.store / "ledger.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(read(self.store / "catalog.json"), self.fixture["catalog"])

    def test_queue_and_ledger_crash_replay_fixed_uuid(self):
        self.send()
        with mock.patch.object(review_queue, "admit", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.drain()
        saved = read(self.store / "ledger.json")["receipts"][self.req["requestId"]]
        self.assertEqual(saved["state"], "saved")
        original = review_queue.admit

        def crash_after_job(*args, **kw):
            original(*args, **kw)
            raise SystemExit()

        with mock.patch.object(review_queue, "admit", crash_after_job):
            with self.assertRaises(SystemExit):
                self.drain()
        queued = self.receipt()
        self.assertEqual(queued["targetJobId"], saved["targetJobId"])
        self.assertEqual(len(self.jobs()), 2)
        self.publish(queued, effect="applied")
        self.assertEqual(self.receipt()["state"], "applied")
        self.assertEqual(self.receipt()["observedJobId"], saved["targetJobId"])
        self.assertEqual(len(self.jobs()), 2)

    def test_deleted_registration_cannot_be_requeued_from_an_old_job(self):
        self.send()
        target = uuid4()
        with mock.patch.object(review_queue, "admit", return_value=dict(state="saved", code=None)):
            saved = self.receipt()
        self.assertEqual(saved["state"], "saved")
        latest = self.job(id=target, status="failed", createdAt="2025-02-01T00:00:00.000Z")
        through = int(review_queue.timestamp(latest["createdAt"]).timestamp() * 1000)
        save(self.root / "deleted" / (self.member + ".json"),
             dict(analysisId=target, through=through, jobId=target, profileId=self.original["id"]))
        (self.root / "jobs" / (target + ".json")).unlink()
        (self.root / "profiles" / (self.member + ".json")).unlink()
        self.assertEqual(review_queue.admit(self.dirs, self.ns, saved, self.original, 1),
                         dict(state="conflict", code="job_changed"))
        self.assertEqual((self.receipt()["state"], self.receipt()["code"]), ("conflict", "job_changed"))
        self.assertEqual(len(self.jobs()), 1)

    def test_current_account_rechecked_at_save_and_after_queue_full(self):
        self.send()
        for i in range(20):
            self.job(subjectId=f"other-{i}")
        saved = self.receipt()
        self.assertEqual((saved["state"], saved["code"]), ("saved", "queue_full"))
        self.job(login="changed", createdAt="2026-01-01T00:00:00Z", status="failed")
        self.assertEqual((self.receipt()["state"], self.receipt()["code"]), ("conflict", "account_changed"))
        another = self.send(dict(self.req, requestId=uuid4(), expectedRuleRevision=1))
        self.assertEqual(self.receipt(another)["code"], "account_changed")
        self.assertEqual(len(self.jobs()), 22)

    def test_old_running_job_waits_then_pending_rules_share_new_job(self):
        old = self.job(status="running", createdAt="2025-02-01T00:00:00Z")
        snap = review_store.snapshot(self.dirs, old)
        save(self.root / "work" / old["id"] / "review-snapshot.json", snap)
        self.send()
        self.assertEqual(self.receipt()["state"], "saved")
        extra = dict(self.req, action="reanalyse", requestId=uuid4())
        extra = {k: extra[k] for k in ("requestId", "memberId", "jobId", "action")}
        self.send(extra)
        self.assertEqual(self.receipt(extra["requestId"])["state"], "saved")
        save(self.root / "jobs" / (old["id"] + ".json"), dict(old, status="done", profileKey=self.member))
        self.profile(old, dict(self.ob, jobId=old["id"], ruleRevision=0))
        a, b = self.receipt(), self.receipt(extra["requestId"])
        self.assertEqual(a["targetJobId"], b["targetJobId"])
        self.assertNotEqual(a["targetJobId"], old["id"])
        self.assertEqual(len(self.jobs()), 3)

    def test_revoke_records_history_and_checks_new_snapshot(self):
        self.send()
        linked = self.receipt()
        self.publish(linked, effect="applied")
        self.assertEqual(self.receipt()["state"], "applied")
        cmd = dict(action="revoke", requestId=uuid4(), memberId=self.member, jobId=linked["targetJobId"],
                   decisionId=linked["decisionId"], expectedRuleRevision=1)
        self.send(cmd)
        revoke = self.receipt(cmd["requestId"])
        ledger = self.drain()
        self.assertEqual(ledger["revision"], 2)
        self.assertEqual(ledger["decisions"][-1]["supersedes"], linked["decisionId"])
        self.assertFalse(ledger["decisions"][-1]["active"])
        job = next(j for j in self.jobs() if j["id"] == revoke["targetJobId"])
        self.assertEqual(review_store.snapshot(self.dirs, job)["decisions"], [])
        self.publish(revoke, revision=2)
        self.assertEqual(self.receipt(cmd["requestId"])["state"], "applied")

    def test_changed_evidence_partial_and_failed_reanalysis(self):
        self.send()
        r = self.receipt()
        self.publish(r, phase="running")
        self.assertEqual(self.receipt()["state"], "queued")
        self.publish(r)
        self.assertEqual((self.receipt()["state"], self.receipt()["code"]), ("needsEvidence", "evidence_changed"))
        cmd = dict(action="reanalyse", memberId=self.member, jobId=r["targetJobId"], requestId=uuid4())
        self.send(cmd)
        second = self.receipt(cmd["requestId"])
        follow = next(j for j in self.jobs() if j["id"] == second["targetJobId"])
        before = read(self.root / "profiles" / (self.member + ".json"))

        def fail(*args):
            raise worker.UserError("합성 수집 실패")

        worker.process(self.dirs, follow["id"] + ".json", follow, 1, analyze_fn=fail)
        self.assertEqual(self.receipt(cmd["requestId"])["code"], "job_failed")
        self.assertEqual(read(self.root / "profiles" / (self.member + ".json")), before)

    def test_full_recovery_requires_completed_matching_observation(self):
        for phase, change, done in (("running", {}, False), ("done", None, False), ("done", {"phase2": "cut"}, False),
                                    ("done", {"ruleRevision": 2}, False), ("done", {"analyzedAt": "2000-01-01T00:00:00Z"}, False),
                                    ("done", {}, True)):
            with self.subTest(phase=phase, change=change):
                job = self.job(status="running", fullAccount=True)
                ob = dict(self.ob, jobId=job["id"], phase2="done")
                self.profile(job, ob, phase=phase)
                path = self.store / "members" / self.member / (job["id"] + ".json")
                if change is None:
                    path.unlink()
                else:
                    save(path, dict(ob, **change))
                worker.recover(self.dirs)
                status = read(self.root / "jobs" / (job["id"] + ".json"))["status"]
                self.assertEqual(status, "done" if done else "queued")

    def test_after_profile_publication_before_done_recovers(self):
        self.send()
        receipt = self.receipt()
        follow = next(j for j in self.jobs() if j["id"] == receipt["targetJobId"])
        persisted = worker.write_json

        def crash(path, obj):
            if obj.get("status") == "done":
                raise SystemExit()
            persisted(path, obj)

        def fake(request, *args):
            snap = request["reviewSnapshot"]
            self.assertEqual(snap["ruleRevision"], 1)
            self.assertEqual(snap["decisions"][0]["decisionId"], receipt["decisionId"])
            ob = dict(self.ob, jobId=follow["id"], ruleRevision=1, applications=[dict(
                itemId=self.ob["items"][0]["itemId"], decisionId=receipt["decisionId"], revision=1,
                source="admin", effect="applied")])
            p = read(self.root / "profiles" / (self.member + ".json"))
            return dict(p, jobId=follow["id"], ruleRevision=1, _reviewObservation=ob)

        with mock.patch.object(worker, "write_json", crash), self.assertRaises(SystemExit):
            worker.process(self.dirs, follow["id"] + ".json", follow, 1, analyze_fn=fake)
        worker.recover(self.dirs)
        self.assertEqual(self.receipt()["state"], "applied")
        profile = read(self.root / "profiles" / (self.member + ".json"))
        self.assertNotIn("_reviewObservation", profile)
        self.assertEqual(profile["jobId"], follow["id"])

    def test_account_change_during_rule_validation_cannot_commit_common_rule(self):
        self.send()
        validate = review_store.validate_link

        def switch_account(*args):
            result = validate(*args)
            self.job(login="other-person", createdAt="2026-06-01T00:00:00Z")
            return result

        with mock.patch.object(review_store, "validate_link", switch_account):
            ledger = self.drain()
        self.assertEqual(ledger["receipts"][self.req["requestId"]]["code"], "account_changed")
        self.assertEqual((ledger["revision"], ledger["decisions"]), (0, []))

    def test_saved_receipt_adopts_already_published_matching_analysis(self):
        self.send()
        with mock.patch.object(review_queue, "admit", return_value={"state": "saved", "code": None}):
            receipt = self.receipt()
        # 같은 계정의 일반 분석이 이 판으로 끝난 시점에 작업자가 다시 시작한다.
        completed = self.job(createdAt="2025-05-01T01:00:00Z", status="done", profileKey=self.member)
        self.publish(dict(receipt, targetJobId=completed["id"]), effect="applied")
        recovered = self.receipt()
        self.assertEqual((recovered["state"], recovered["observedJobId"]), ("applied", completed["id"]))
        self.assertEqual(len(self.jobs()), 2)

    def test_replaced_target_adopts_matching_new_profile_and_waits_for_phase2(self):
        self.send()
        first = self.receipt()
        self.publish(first, phase="running")
        self.assertEqual(self.receipt()["state"], "queued")
        newer = self.job(status="done", profileKey=self.member, createdAt="2090-01-01T00:00:00Z")
        replacement = dict(first, targetJobId=newer["id"])
        self.publish(replacement, phase="running")
        waiting = self.receipt()
        self.assertEqual((waiting["state"], waiting["targetJobId"], waiting["observedJobId"]),
                         ("queued", newer["id"], None))
        self.publish(replacement, effect="applied")
        applied = self.receipt()
        self.assertEqual((applied["state"], applied["targetJobId"], applied["observedJobId"]),
                         ("applied", newer["id"], newer["id"]))
        self.assertEqual(len(self.jobs()), 3)

    def test_saved_reanalysis_cannot_complete_with_different_published_account(self):
        rid = self.send(dict(action="reanalyse", requestId=uuid4(), memberId=self.member, jobId=self.original["id"]))
        with mock.patch.object(review_queue, "admit", return_value={"state": "saved", "code": None}):
            saved = self.receipt(rid)
        other = self.job(login="other-account", status="done", profileKey=self.member,
                         createdAt="2025-02-01T00:00:00Z")
        self.publish(dict(saved, targetJobId=other["id"]), revision=0)
        mine = self.job(createdAt="2025-03-01T00:00:00Z")
        waiting = self.receipt(rid)
        self.assertEqual((waiting["state"], waiting["targetJobId"], waiting["observedJobId"]),
                         ("queued", mine["id"], None))
        self.publish(waiting, revision=0)
        self.assertEqual(self.receipt(rid)["observedJobId"], mine["id"])
        self.assertEqual(len(self.jobs()), 3)

    def test_link_rejects_observation_with_different_published_revision_or_time(self):
        for drift in ({"ruleRevision": 1}, {"analyzedAt": "2025-09-19T00:00:00Z"}):
            with self.subTest(drift=drift):
                ob_file = self.store / "members" / self.member / (self.original["id"] + ".json")
                save(ob_file, dict(self.ob, **drift))
                rid = self.send(dict(self.req, requestId=uuid4()))
                ledger = self.drain()
                receipt = ledger["receipts"][rid]
                self.assertEqual((receipt["state"], receipt["code"], receipt["targetJobId"]),
                                 ("conflict", "stale_observation", None))
                self.assertEqual((ledger["revision"], ledger["decisions"]), (0, []))
                self.assertEqual(len(self.jobs()), 1)

        # 최초 관측을 확인한 뒤 프로필 판이 달라져도 저장 직전에 한 번 더 대조한다.
        save(ob_file, self.ob)
        profile_file = self.root / "profiles" / (self.member + ".json")
        validate = review_store.validate_link

        def replace_profile(*args):
            semantic = validate(*args)
            save(profile_file, dict(read(profile_file), ruleRevision=1))
            return semantic

        rid = self.send(dict(self.req, requestId=uuid4()))
        with mock.patch.object(review_store, "validate_link", replace_profile):
            ledger = self.drain()
        self.assertEqual(ledger["receipts"][rid]["code"], "stale_observation")
        self.assertEqual((ledger["revision"], ledger["decisions"], len(self.jobs())), (0, [], 1))

    def test_late_older_result_keeps_newer_published_profile(self):
        newer = self.job(createdAt="2025-03-01T01:00:00Z", status="done", profileKey=self.member)
        original_profile = self.profile(newer, dict(self.ob, jobId=newer["id"]))
        old = self.job(createdAt="2025-02-01T01:00:00Z")
        result = worker.process(self.dirs, old["id"] + ".json", old, 1,
                                analyze_fn=lambda *a: dict(original_profile, jobId=old["id"]))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(read(self.root / "profiles" / (self.member + ".json")), original_profile)

    def test_embedded_issuer_material_never_creates_a_decision(self):
        route = self.req["semantic"]["routes"][0]
        for prefix in ("ghp_", "github_pat_", "sk-ant-", "sk-proj-", "AKIA"):
            value = "prefix" + prefix + "X" * 16
            for semantic in ({"routes": [dict(route, path="/" + value)]},
                             {"baas": [dict(anchorFactId=route["anchorFactId"], sdk="firebase",
                                            collection=value, operation="getDoc")]}):
                rid = self.send(dict(self.req, requestId=uuid4(), semantic=semantic))
                self.assertEqual(self.receipt(rid)["code"], "invalid_semantic")
            item = self.ob["items"][0]
            ref = item["sourceRefs"][0]
            old = ref["path"]
            ref["path"] = "src/" + value + ".ts"
            self.profile(self.original, self.ob)
            rid = self.send(dict(self.req, requestId=uuid4()))
            self.assertEqual(self.receipt(rid)["code"], "invalid_evidence")
            ref["path"] = old
            self.profile(self.original, self.ob)
        self.assertEqual(self.drain()["decisions"], [])
        for value in ("task-list", "flask-app"):
            rid = self.send(dict(self.req, requestId=uuid4(), expectedRuleRevision=self.drain()["revision"],
                                 semantic={"routes": [dict(route, path="/" + value)]}))
            self.assertEqual(self.receipt(rid)["state"], "queued")

    def test_invalid_typed_selection_and_null_ledger_fail_closed(self):
        self.send(dict(self.req, semantic={"routes": [{"anchorFactId": "bad", "method": "GET", "path": "/items"}]}))
        self.assertEqual(self.receipt()["code"], "invalid_selection")
        self.assertEqual(self.drain()["revision"], 0)
        save(self.store / "ledger.json", None)
        self.send(dict(self.req, requestId=uuid4()))
        with self.assertLogs("worker.review", "ERROR"):
            review_store.drain_requests(self.dirs)
        self.assertIsNone(read(self.store / "ledger.json"))
        self.assertEqual(len(self.jobs()), 1)

    def test_foreign_observation_and_action_extras_do_not_create_rules(self):
        save(self.store / "members" / self.member / (self.original["id"] + ".json"),
             dict(self.ob, memberId="0" * 32))
        self.send()
        self.assertEqual(self.receipt()["code"], "stale_observation")
        rid = self.send(dict(action="reanalyse", requestId=uuid4(), memberId=self.member,
                             jobId=self.original["id"], actor="injected"))
        self.assertEqual(self.receipt(rid)["code"], "invalid_command")
        self.assertEqual(self.drain()["revision"], 0)
        self.assertEqual(len(self.jobs()), 1)

    @unittest.skipUnless(shutil.which("node") and (FRONTEND / "node_modules/typescript").is_dir(),
                         "웹 의존성이 설치된 환경에서 Node·Python 실경합을 실행한다")
    def test_real_node_and_python_share_admission(self):
        # CI Python 전용 환경에는 웹 의존성이 없으므로 로컬과 통합 게이트에서 이 시험을 실행한다.
        runner = """
const fs = require("node:fs"), Module = require("node:module"), ts = require("typescript");
const path = require("node:path");
const load = Module._load;
Module._load = function(id, ...args) {
  if (id === "server-only") return {};
  return load.call(this, id.startsWith("@/") ? path.resolve(id.slice(2)) : id, ...args);
};
require.extensions[".ts"] = (mod,p) => mod._compile(ts.transpileModule(fs.readFileSync(p,"utf8"),
    {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,esModuleInterop:true}}).outputText,p);
const {createJob} = require("./lib/server/lv-stat.ts");
const timer = setTimeout(() => console.log("tick"), 100);
createJob(JSON.parse(process.argv[1])).then(() => console.log("201"), e => console.log(e.status || "error"))
  .finally(() => clearTimeout(timer));
"""
        self.send()
        for i in range(19):
            self.job(subjectId=f"other-{i}")
        cmd = dict(namespace=self.namespace, subjectId=self.subject, login=self.original["login"],
                   input=self.original["input"])
        with review_queue.admission(self.dirs.root):
            env = {"PATH": os.defpath, "HOME": str(self.root.parent), "CAREER_DATA_DIR": str(self.root.parent)}
            child = subprocess.Popen([shutil.which("node"), "-e", runner, json.dumps(cmd)], cwd=FRONTEND, env=env,
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(child.kill)
            if not select.select([child.stdout], [], [], 12)[0]:
                child.kill()
                self.fail("Node 입장 대기 시간 초과: " + child.communicate()[1])
            tick = child.stdout.readline()
            if not tick:
                self.fail("Node가 입장 대기 전에 종료됨: " + child.communicate(timeout=3)[1])
            self.assertEqual(tick.strip(), "tick")
            self.assertEqual(len(self.jobs()), 20)
        review_store.drain_requests(self.dirs)
        stdout, stderr = child.communicate(timeout=12)
        self.assertEqual(child.returncode, 0, stderr)
        self.assertIn(stdout.strip(), ("201", "409"))
        receipt = self.receipt()
        queued = [j for j in self.jobs() if j["status"] == "queued"]
        self.assertEqual(len(queued), 20)
        member_jobs = [j for j in queued if j["subjectId"] == self.subject]
        self.assertEqual([j["id"] for j in member_jobs], [receipt["targetJobId"]])
        self.assertEqual((self.root / ".queue-admission.sqlite").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()

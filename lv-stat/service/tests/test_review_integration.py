"""합성 공개 수집 경계부터 실제 작업자·두 분석 단계까지 검증한다."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.parse
import uuid
from unittest.mock import patch

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
import analyze
import phase2
import review_queue
import review_pipeline
import review_store
import worker
from s2fixture import _make_remote, base_env, fastapi_api, git_run, react_web

NAMESPACE = "review-integration"
OPTIONS = {"B": "API4.response_shape", "F": "fe.api_url", "A": "ai.integration"}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def files():
    _, _, api, _ = fastapi_api()[0]
    prefix, rest = api["main.py"].split("@app.get(", 1)
    endpoint = ("@app.get('/extra')\ndef extra(db: Session = Depends(get_db)):\n"
                "    row = db.query(Item).first()\n    return dict(title=row.name)\n")
    api["main.py"] = prefix + endpoint + "\n" * 8 + "@app.get(" + rest
    _, _, frontend, _ = react_web()[0]
    frontend.update(api)
    frontend["src/selection.js"] = "const url = ['/items'][0];\nfetch(url);\n"
    frontend["model.py"] = ("from openai import OpenAI\nclient = OpenAI()\n"
                            "getattr(client.responses, 'create')(input='fixture')\n")
    frontend["dags/flows.py"] = ("from airflow import DAG\nNAMES = (\n    'daily',\n    'weekly',\n)\n"
                                "for name in NAMES:\n    globals()[name] = DAG(dag_id=name)\n")
    frontend["src/unresolved.js"] = "export function load(path) { return fetch(path); }\n"
    return frontend


class LocalWorker:
    """GitHub 메타데이터와 clone만 합성한다. 색인·추출·계산·게시·영수증은 실제 코드다."""
    def __init__(self, directory):
        self.base = Path(directory)
        self.root = self.base / "lv-stat"
        self.dirs = worker.Dirs(self.root)
        self.store = self.root / "review" / review_queue.digest(NAMESPACE)
        line_dir = self.root / "lines"
        line_dir.mkdir(exist_ok=True)
        worker.write_json(line_dir / ("d" * 64 + ".json"), dict(schema="lv-stat-line/1", status="mapped",
                          names=[dict(name="FastAPI", kind="framework", category="B")]))

    def job(self, subject="first", login="tester", **fields):
        job = dict(id=str(uuid.uuid4()), namespace=NAMESPACE, subjectId=subject, login=login,
                   input="https://github.com/" + login, createdAt=worker.now_iso(), status="queued")
        job.update(fields)
        worker.write_json(self.root / "jobs" / (job["id"] + ".json"), job)
        return job

    def profile(self, job):
        return read(self.root / "profiles" / (worker.profile_key(NAMESPACE, job["subjectId"]) + ".json"))

    def observation(self, job):
        member = worker.profile_key(NAMESPACE, job["subjectId"])
        return read(self.store / "members" / member / (job["id"] + ".json"))

    def process(self, job, *, finish=True, change=False, extra=None):
        login = job["login"]
        local = self.base / ("sources-" + job["id"])
        local.mkdir()
        env = base_env(HOME=str(local), XDG_CONFIG_HOME=str(local), GIT_CONFIG_NOSYSTEM="1",
                       GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                       GIT_COMMITTER_EMAIL="fixture@example.invalid")
        common = files()
        common.update(extra or {})
        if change:
            common["src/selection.js"] = "const url = ['/changed'][0];\nfetch(url);\n"
        repositories = {"mixed": common, "separate": {"hello.txt": "two local repositories\n"}}
        if job["subjectId"] == "second":
            repositories["separate"] = {"package.json": common["package.json"],
                                        "src/extra.js": "fetch('/unique-local-route');\n"}
        metadata = []
        for n, (name, sources) in enumerate(repositories.items(), 1):
            _make_remote(str(local / name), [(f"123+{login}@users.noreply.github.com",
                         "synthetic", sources, "2026-01-01")], env)
            repo_id = (910000 if job["subjectId"] == "second" else 900000) + n
            metadata.append(dict(id=repo_id, full_name=login + "/" + name, private=False,
                                 default_branch="main", size=1, fork=False, pushed_at=None))

        def api_request(url):
            path = urllib.parse.urlsplit(url).path.lstrip("/")
            if path == "users/" + login:
                return {"login": login, "type": "User"}, {}
            if path == "users/" + login + "/repos":
                return metadata, {}
            if path in ("search/commits", "search/issues"):
                return {"total_count": 0, "incomplete_results": False, "items": []}, {}
            raise AssertionError("unexpected synthetic API request")

        def clone(full, dest, big, timeout):
            git_run(["clone", "-q", "--no-checkout", str(local / full.split("/")[1]), dest], env)
            return True

        def run(request, root, deadline, progress):
            return analyze.analyze(request, root, deadline, progress, clone_fn=clone, phase2=True)

        with patch.dict(os.environ, {"LV_GITHUB_OFFLINE": "1", "LV_GITHUB_TOKEN": ""}), \
                patch.object(analyze.G, "request", api_request):
            result = worker.process(self.dirs, job["id"] + ".json", job, 20, analyze_fn=run)
            if result["status"] == "done" and finish:
                self.finish(job)
        return result

    def finish(self, job, cut=False):
        home = self.root / "work" / job["id"]
        state = read(home / analyze.PHASE2_STATE)
        if cut:
            return worker._cut(self.dirs, str(home), state)
        return worker._phase2_slice(self.dirs, str(home), state, lambda: False)

    def submit(self, job, action, **fields):
        member = worker.profile_key(NAMESPACE, job["subjectId"])
        rid = str(uuid.uuid4())
        cmd = dict(requestId=rid, memberId=member, jobId=job["id"], action=action, **fields)
        req = dict(schema="lv-review-request/1", requestId=rid, actor="synthetic-admin",
                   namespaceKey=review_queue.digest(NAMESPACE), command=cmd, submittedAt=worker.now_iso())
        folder = self.store / "requests"
        folder.mkdir(exist_ok=True)
        worker.write_json(folder / (rid + ".json"), req)
        self.drain()
        return self.receipt(rid)

    def receipt(self, rid):
        return read(self.store / "ledger.json")["receipts"][rid]

    def link(self, job, code, revision):
        ob = self.observation(job)
        item = next(i for i in ob["items"] if i.get("optionId") == OPTIONS[code] and i["scope"] == "common")
        anchor = item["localUnits"][0]["factId"]
        if code == "B":
            semantic = dict(shape="fields")
        elif code == "F":
            semantic = dict(routes=[dict(anchorFactId=anchor, method="GET", path="/items")])
        else:
            semantic = dict(integrations=[dict(anchorFactId=anchor, provider="OpenAI", kind="chat")])
        return self.submit(job, "link", itemId=item["itemId"], expectedItemRevision=item["itemRevision"],
                           expectedRuleRevision=revision, catalogRevision=ob["catalogRevision"], verdict="accept",
                           variableId=item["observedVariable"], optionId=item["optionId"],
                           selectedFactIds=[anchor], semantic=semantic)

    def drain(self):
        with patch.dict(os.environ, {"CAREER_PROFILE_NAMESPACE": NAMESPACE}):
            review_store.drain_requests(self.dirs)


class IntegrationTest(unittest.TestCase):
    def test_only_verified_numeric_public_repo_id_survives_discovery(self):
        for repo_id, private, expected in [(73, False, 73), (73, True, None), (73, None, None),
                                           (True, False, None), ("73", False, None), (-3, False, None)]:
            info = dict(full_name="synthetic/example", id=repo_id, private=private)
            self.assertEqual(analyze.repo_discovery.repo_info(info, owned=True).get("repoId"), expected)

    def test_exact_omissions_and_previously_capped_ai_use_local_waiting(self):
        import subset
        active = dict(repo="mine", var="events", template="fe.events_file", trace="has_trace")
        fe = dict(variables={"events": {"s5": {"waiting": 30}}},
                  stats={"reviewOmittedByRepo": {}}, s5_targets=[active] * 30)
        self.assertFalse(subset.held({"fe": fe}, "fe", "events", {"other"}))
        fe["stats"]["reviewOmittedByRepo"]["events"] = {"hidden": 1}
        self.assertTrue(subset.held({"fe": fe}, "fe", "events", {"hidden"}))
        self.assertFalse(subset.held({"fe": fe}, "fe", "events", {"other"}))
        self.assertTrue(subset.held({"fe": fe}, "fe", "events", {"mine"}))
        ai = dict(variables={"ai.integrations": {"s5": {"waiting": 1}}},
                  stats={"reviewCapBound": ["ai.integrations"]}, s5_targets=[])
        self.assertTrue(subset.cap_bound({"ai": ai}, "ai", "ai.integrations"))
        ai["stats"]["reviewCapBound"] = []
        ai["s5_targets"] = [{"var": "integrations", "repo": "mine"}] * subset.AI_CAP["ai.integrations"]
        self.assertFalse(subset.held({"ai": ai}, "ai", "ai.integrations", {"other"}))

    def test_worker_publishes_real_source_observation_and_matching_phase2(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            job = service.job()
            self.assertEqual(service.process(job, finish=False)["status"], "done")
            profile = service.profile(job)
            self.assertEqual(profile.get("ruleRevision"), 0)
            self.assertNotIn("_reviewObservation", profile)
            observation = service.observation(job)
            for code, option in OPTIONS.items():
                self.assertTrue(any(i["category"] == code and i.get("optionId") == option and i["scope"] == "common"
                                    for i in observation["items"]), option)
            self.assertEqual(service.finish(job), "done")
            final = service.observation(job)
            self.assertEqual((final["phase2"], final["analyzedAt"]), ("done", profile["analyzedAt"]))
            self.assertFalse((service.root / "work" / job["id"]).exists())
            self.assertEqual(final["applications"], [])


    def test_real_rules_change_local_units_and_virtual_backend_then_revoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            first = service.job()
            self.assertEqual(service.process(first, finish=False)["status"], "done")
            folder = service.root / "work" / first["id"] / "out" / "P01"
            baseline_ratio = read(folder / "final-backend_b.json")["variables"]["backend.api.API4"]["ratio"]
            commands = [service.link(first, code, index) for index, code in enumerate(OPTIONS)]
            self.assertEqual(service.finish(first), "done")
            self.assertEqual(service.observation(first)["applications"], [])
            self.assertEqual(service.profile(first)["ruleRevision"], 0)
            before = service.profile(first)["categories"]
            self.assertEqual([r["state"] for r in commands], ["queued"] * 3)
            self.assertEqual(len({r["targetJobId"] for r in commands}), 1)
            job = read(service.root / "jobs" / (commands[-1]["targetJobId"] + ".json"))
            self.assertEqual(service.process(job, finish=False)["status"], "done")
            running = service.observation(job)
            self.assertEqual(running["applications"], [])
            self.assertEqual(len(running["phase1Applications"]), 3)
            after = service.profile(job)["categories"]
            self.assertEqual(after["F"]["variables"]["api_calls"]["value"], before["F"]["variables"]["api_calls"]["value"] + 1)
            self.assertEqual(after["A"]["variables"]["ai.integrations"]["value"], (before["A"]["variables"]["ai.integrations"]["value"] or 0) + 1)
            updated = read(service.root / "work" / job["id"] / "out/P01/final-backend_b.json")
            ratio = updated["variables"]["backend.api.API4"]["ratio"]
            self.assertEqual((ratio["num"], ratio["waiting"]), (baseline_ratio["num"] + 1, baseline_ratio["waiting"] - 1))
            service.drain()
            self.assertTrue(all(service.receipt(r["requestId"])["state"] == "queued" for r in commands))
            self.assertEqual(service.finish(job), "done")
            service.drain()
            self.assertTrue(all(service.receipt(r["requestId"])["state"] == "applied" for r in commands))
            apps = service.observation(job)["applications"]
            self.assertEqual({(a["decisionId"], a["source"], a["effect"]) for a in apps},
                             {(r["decisionId"], "admin", "applied") for r in commands})
            scopes = service.observation(job)["scopeApplications"]
            self.assertIn(commands[0]["decisionId"], {a["decisionId"] for a in scopes if a["effect"] == "applied"})
            cell = service.profile(job)["categories"]["B"]["byTech"]["FastAPI"]
            self.assertEqual(cell["repos"], 1)
            self.assertIsNotNone(cell["lv"])
            self.assertNotEqual(cell, before["B"]["byTech"]["FastAPI"])
            for code, tech in (("F", "React"), ("A", "Python")):
                key = "byTech" if code == "F" else "byLanguage"
                measured = service.profile(job)["categories"][code][key][tech]
                self.assertIsNotNone(measured["lv"])
                self.assertNotEqual(measured, before[code][key][tech])
            second = service.job("second", login="tester-two")
            self.assertEqual(service.process(second)["status"], "done")
            self.assertEqual({(a["source"], a["effect"]) for a in service.observation(second)["applications"]},
                             {("auto", "applied")})
            self.assertEqual(len(service.observation(second)["applications"]), 3)
            self.assertGreater(service.profile(second)["categories"]["F"]["variables"]["api_calls"]["value"],
                               after["F"]["variables"]["api_calls"]["value"])
            failed_subset = service.job("third", login="tester-three")
            self.assertEqual(service.process(failed_subset, finish=False)["status"], "done")
            normal = analyze.run_step

            def fail_virtual(script, *args, **kwargs):
                if script == "cat_backend_b.py" and kwargs.get("pid", analyze.PID) != analyze.PID:
                    return False, "synthetic-subset-failure"
                return normal(script, *args, **kwargs)

            with patch.object(analyze, "run_step", fail_virtual):
                self.assertEqual(service.finish(failed_subset), "done")
            partial = service.observation(failed_subset)
            effects = {app["decisionId"]: app["effect"] for app in partial["applications"]}
            self.assertEqual([effects[r["decisionId"]] for r in commands], ["needsEvidence", "applied", "applied"])
            self.assertTrue(all(a["effect"] == "applied" for a in partial["phase1Applications"]))
            self.assertTrue(any(i["category"] == "B" and i["reason"] == "extract_failed" for i in partial["items"]))
            revoked = service.submit(job, "revoke", decisionId=commands[1]["decisionId"], expectedRuleRevision=3)
            self.assertEqual(revoked["state"], "queued")
            again = read(service.root / "jobs" / (revoked["targetJobId"] + ".json"))
            self.assertEqual(service.process(again)["status"], "done")
            service.drain()
            self.assertEqual(service.receipt(revoked["requestId"])["state"], "applied")
            self.assertEqual(service.profile(again)["categories"]["F"]["variables"], before["F"]["variables"])
            self.assertNotIn(commands[1]["decisionId"], [a["decisionId"] for a in service.observation(again)["applications"]])
            changed = service.job()
            self.assertEqual(service.process(changed, change=True)["status"], "done")
            self.assertEqual(service.observation(changed)["applications"], [])


    def test_foreign_matching_common_rule_conflicts_without_disabling_rebinding(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            first = service.job()
            service.process(first)
            original = service.link(first, "F", 0)
            first_again = read(service.root / "jobs" / (original["targetJobId"] + ".json"))
            service.process(first_again)
            second = service.job("second", "tester-two")
            service.process(second)
            conflict = service.link(second, "F", 1)
            self.assertEqual((conflict["state"], conflict["code"]), ("conflict", "common_rule_conflict"))
            self.assertIsNone(conflict["targetJobId"])
            for subject, login, source in (("first", "tester", "admin"), ("second", "tester-two", "auto")):
                job = service.job(subject, login)
                service.process(job)
                app, = service.observation(job)["applications"]
                self.assertEqual((app["decisionId"], app["source"], app["effect"]),
                                 (original["decisionId"], source, "applied"))
            ledger = read(service.store / "ledger.json")
            self.assertEqual([d["decisionId"] for d in ledger["decisions"]], [original["decisionId"]])
            revoke = service.submit(job, "revoke", decisionId=original["decisionId"], expectedRuleRevision=1)
            self.assertEqual(revoke["state"], "queued")
            self.assertEqual(read(service.store / "ledger.json")["decisions"][-1]["supersedes"], original["decisionId"])

    def test_partial_dag_observation_keeps_real_remaining_target_and_applied_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            job = service.job()
            service.process(job)
            for n in (1, 2):
                ob = service.observation(job)
                item, = [i for i in ob["items"] if i["optionId"] == "de.dag_count" and i["scope"] == "common"]
                ids = [u["factId"] for u in item["localUnits"]][:n]
                self.assertEqual(len(ids), n)
                req = service.submit(job, "link", itemId=item["itemId"], expectedItemRevision=item["itemRevision"],
                                     expectedRuleRevision=ob["ruleRevision"], catalogRevision=ob["catalogRevision"],
                                     verdict="accept", variableId=item["observedVariable"], optionId=item["optionId"],
                                     selectedFactIds=ids, semantic=dict(dags=[dict(anchorFactId=f) for f in ids]))
                job = read(service.root / "jobs" / (req["targetJobId"] + ".json"))
                service.process(job)
                service.drain()
                current = service.observation(job)
                app, = current["applications"]
                observed = next(i for i in current["items"] if i["itemId"] == app["itemId"])
                self.assertEqual(observed.get("hasRemainingCandidates", False), n == 1)
                self.assertEqual(service.profile(job)["categories"]["E"]["variables"]["dataeng.dags"]["value"], n)
                self.assertEqual((app["effect"], service.receipt(req["requestId"])["state"]), ("applied", "applied"))

    def test_real_source_omissions_extraction_failure_and_phase2_time_cut(self):
        import cat_ai
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            job = service.job()
            extra = {"model%d.py" % i: files()["model.py"] for i in range(cat_ai.CAP_INT)}
            original = analyze.run_step

            def fail_one(script, *args, **kwargs):
                return (False, "synthetic-failure") if script == "cat_de.py" else original(script, *args, **kwargs)

            with patch.object(analyze, "run_step", fail_one):
                self.assertEqual(service.process(job, finish=False, extra=extra)["status"], "done")
            home = service.root / "work" / job["id"]
            ai = read(home / "out/P01/final-ai.json")
            self.assertEqual(ai["stats"]["reviewOmitted"]["ai.integrations"], 1)
            items = service.observation(job)["items"]
            self.assertEqual(sum(i["reason"] == "candidate_omitted" and i["observedVariable"] == "ai.integrations"
                                 for i in items), 1)
            self.assertEqual(sum(i["category"] == "E" and i["reason"] == "extract_failed" for i in items), 1)
            observed_ids = {i.get("targetId") for i in items}
            raw = read(home / "out/P01/vars-ai.json")["s5_targets"]
            for t in raw:
                if t.get("trace") == "no_trace":
                    self.assertNotIn(t["target_id"], observed_ids)
            state = read(home / analyze.PHASE2_STATE)
            worker.write_json(home / analyze.PHASE2_STATE, dict(state, usedS=phase2.BUDGET_S + 1))
            self.assertEqual(service.finish(job), "cut")
            cut = service.observation(job)
            self.assertEqual(cut["phase2"], "cut")
            self.assertEqual(cut["applications"], [])
            self.assertTrue(any(i["reason"] == "phase2_cut" for i in cut["items"]))
            self.assertFalse(home.exists())

    def test_late_old_account_job_cannot_overwrite_new_profile_or_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            late = service.job(createdAt="2020-01-01T00:00:00Z")
            active = service.job(login="tester-new")
            self.assertEqual(service.process(active)["status"], "done")
            profile, observation = service.profile(active), service.observation(active)
            self.assertEqual(service.process(late, finish=False)["status"], "failed")
            self.assertEqual(service.profile(active), profile)
            self.assertEqual(service.observation(active), observation)
            with self.assertRaises(FileNotFoundError):
                service.observation(late)
            self.assertEqual(service.finish(late), "stale")

    def test_same_job_with_different_published_identity_is_stale_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            job = service.job()
            self.assertEqual(service.process(job, finish=False)["status"], "done")
            member = worker.profile_key(NAMESPACE, job["subjectId"])
            before = service.observation(job)
            replaced = dict(service.profile(job), analyzedAt="2000-01-01T00:00:00Z")
            worker.write_json(service.root / "profiles" / (member + ".json"), replaced)
            self.assertEqual(service.finish(job), "stale")
            self.assertEqual(service.profile(job), replaced)
            self.assertEqual(service.observation(job), before)

    def test_recovery_resumes_current_observation_with_interrupted_phase2(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = LocalWorker(tmp)
            job = service.job()
            self.assertEqual(service.process(job, finish=False)["status"], "done")
            worker.recover(service.dirs)
            self.assertEqual(service.profile(job)["phase2"], "running")
            self.assertEqual(service.finish(job), "done")
            self.assertEqual(service.observation(job)["phase2"], "done")

    def test_backend_gate_reextraction_error_keeps_its_diagnostic(self):
        record = {"variables": {"backend.was": {"reviewReasons": {"synthetic": "extraction_failed"}}}}
        rows = list(review_pipeline._omissions("synthetic-job", "backend_a", record))
        self.assertEqual([(r["category"], r["observedVariable"], r["reason"]) for r in rows],
                         [("B", "backend.was", "extract_failed")])

    def test_only_local_missing_data_holds_a_subset(self):
        import subset
        d = dict(deploy=dict(variables={"deploy.period": {"s5": {"waiting": 2}}},
                 stats={"reviewOmittedByRepo": {}, "reviewMissingByRepo": {"deploy.period": {"first": 1}},
                        "reviewDependentByRepo": {"deploy.period": {"second": 1}}}, s5_targets=[]))
        self.assertTrue(subset.held(d, "deploy", "deploy.period", {"first"}))
        self.assertTrue(subset.held(d, "deploy", "deploy.period", {"second"}))
        self.assertFalse(subset.held(d, "deploy", "deploy.period", {"third"}))
        rows = list(review_pipeline._omissions("synthetic", "deploy", d["deploy"]))
        self.assertEqual({r["reason"] for r in rows}, {"source_missing", "context_incomplete"})
        rows = list(review_pipeline._omissions("synthetic", "prog",
                         {"stats": {"reviewNeedsRecollection": ["prog.period:Python"]}}))
        self.assertEqual([(r["reason"], r["observedVariable"], r["optionId"]) for r in rows],
                         [("source_missing", "prog.period:Python", None)])


def fixture_cli(args):
    # Playwright의 실제 관리자 HTTP 핸들러와 이 합성 작업자가 한 임시 자료 폴더를 공유한다.
    directory, operation, *rest = args
    service = LocalWorker(directory)
    subject = rest[0] if rest else "first"
    if operation == "recover":
        worker.recover(service.dirs)
        service.drain()
        return
    if operation == "drain":
        service.drain()
        return
    if operation == "seed":
        job = service.job(subject, login="tester-two" if subject == "second" else "tester")
    elif operation == "process":
        job = next(j for _, j in worker.list_jobs(service.dirs) if j["status"] == "queued" and j["subjectId"] == subject)
    else:
        raise ValueError("unknown fixture operation")
    missing = "interrupt-missing-state" in rest[1:]
    interrupt = missing or "interrupt" in rest[1:]
    result = service.process(job, finish=not interrupt, change="changed" in rest[1:])
    if result["status"] != "done":
        raise AssertionError("synthetic worker failed")
    if interrupt:
        class WorkerStopped(BaseException):
            pass

        write = worker.write_json
        def stop_before_terminal_profile(path, value):
            if Path(path).parent == Path(service.dirs.profiles) and value.get("phase2") == "done":
                raise WorkerStopped
            write(path, value)

        with patch.object(worker, "write_json", stop_before_terminal_profile):
            try:
                service.finish(job)
            except WorkerStopped:
                pass
            else:
                raise AssertionError("final profile write was not reached")
        if service.profile(job)["phase2"] != "running" or not service.observation(job)["applications"]:
            raise AssertionError("expected interruption between observation and final profile")
        if missing:
            (service.root / "work" / job["id"] / analyze.PHASE2_STATE).unlink()
    service.drain()
    print(json.dumps(dict(jobId=job["id"], memberId=worker.profile_key(NAMESPACE, subject))))


if __name__ == "__main__":
    if sys.argv[1:2] == ["fixture"]:
        fixture_cli(sys.argv[2:])
    else:
        unittest.main()

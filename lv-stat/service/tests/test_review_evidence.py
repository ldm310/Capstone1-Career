"""회원·코드·git 원격 없이 합성 레포의 고정 줄로 보정 판정과 재결속을 확인한다."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
sys.path.insert(0, str(SERVICE / "s2"))

import review_evidence as evidence

def setUpModule():
    global s2_index, s2lib
    local_home = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(local_home.cleanup)
    with patch.dict(os.environ, LV_S2_HOME=local_home.name):
        import s2_index
        import s2lib


def git(directory, *args):
    env = dict(PATH=os.environ["PATH"], HOME=str(directory), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(directory), *args],
                          env=env, capture_output=True, check=True).stdout.decode().strip()


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        git(self.directory, "init", "-q")
        (self.directory / "screen.js").write_text("const url = '/items';\nfetch(url);\n")
        (self.directory / "model.py").write_text(
            "from openai import OpenAI\nclient = OpenAI()\nclient.responses.create(input='fixture')\n")
        (self.directory / "response.py").write_text(
            "@router.get('/items')\ndef listing():\n    row = records.first()\n    return {'title': row.title}\n")
        (self.directory / "choice.js").symlink_to("screen.js")
        git(self.directory, "add", ".")
        git(self.directory, "commit", "-qm", "synthetic")
        self.sha = git(self.directory, "rev-parse", "HEAD")

    def member(self, member="a", sha=None, key="local"):
        sha = sha or self.sha
        refs = [{"name":"main", "ref":"HEAD", "sha":sha}]
        files = s2_index.snapshot(str(self.directory), refs)
        for f in files:
            f["my_ranges"], f["lines"] = s2_index.blame(str(self.directory), f, {sha})
        repo = s2lib.Repo("P01", dict(key=key, full_name="synthetic/sample", dir=str(self.directory),
                                      refs=refs, commits=[], files=files))
        person = SimpleNamespace(repos=[repo], login=member)
        index = dict(memberId=member*32, jobId=str(uuid.uuid4()), analysisScope="full",
                     accountKey=hashlib.sha256(member.encode()).hexdigest(),
                     repos={key:dict(repoId=ord(member), public=True)})
        return person, index

    def observe(self, who=None, template="fe.api_url", key="local", annotate=True):
        person, index = who or self.member(key=key)
        options = {"fe.api_url":("fe","api_calls","screen.js",2,"request"),
                   "API4.response_shape":("backend_b","backend.api.API4","response.py",4,"response"),
                   "ai.integration":("ai","integrations","model.py",3,"ai_call")}
        module, var, path, line, kind = options[template]
        target = dict(target_id="P01.1", var=var, repo=key, template=template, trace="has_trace",
                      material=dict(files=[dict(path=path, start=1, end=300)], commits=[]))
        target["line"] = line
        if template == "API4.response_shape":
            target["rule_result"] = dict(api="GET /items")
        target["unit"] = key + "#1"
        if annotate:
            target["review"] = dict(anchors=[dict(kind=kind, path=path, start=line, end=line,
                                                  unitId=key + "#1")],
                                    references=[dict(kind="definition", path=path, start=1, end=1)],
                                    complete=True, individual=True)
        data = dict(s5_targets=[dict(target, trace="no_trace"), target],
                    variables={var:dict(_units=[dict(target="P01.1", unit=key+"#1",
                                                     repo=key, rule="unclear")])})
        return evidence.observe(person, module, data, index)[0]

    def decision(self, item):
        anchor = item["facts"][0]["id"]
        semantic = {"routes":[{"anchorFactId":anchor,"method":"GET","path":"/items"}]}
        return dict(memberId=item["memberId"], jobId=item["jobId"], itemId=item["itemId"],
                    scope=item["scope"], variableId=item["observedVariable"], optionId=item["optionId"],
                    selectedFactIds=[anchor], semantic=semantic, verdict="accept",
                    requestId=str(uuid.uuid4()), decisionId="rule-1", revision=1,
                    active=True, matcher=evidence.make_matcher(item, [anchor]))

    def test_three_templates_pin_exact_ranges_and_authorship(self):
        for template, kind in [("fe.api_url","request"),("API4.response_shape","response"),("ai.integration","ai_call")]:
            with self.subTest(template=template):
                item = self.observe(template=template)
                self.assertEqual(item["scope"], "common")
                self.assertEqual(item["facts"][0]["kind"], kind)
                self.assertEqual(item["sourceRefs"][0]["commit"], self.sha)
                self.assertEqual(item["context"]["authorship"], "verified_lines")
                self.assertNotIn("fetch(url)", json.dumps(item))

    def test_common_match_rebinds_only_new_fact_unit_and_project(self):
        a = self.observe()
        b = self.observe(self.member("b", key="another"), key="another")
        decision = self.decision(a)
        self.assertNotEqual(a["itemId"], b["itemId"])
        self.assertEqual(a["context"], b["context"])
        bound = evidence.bind([b], [decision])["P01.1"]
        self.assertEqual(bound["source"], "auto")
        self.assertEqual(bound["semantic"]["routes"][0]["anchorFactId"], b["facts"][0]["id"])
        self.assertEqual(bound["localUnits"][0]["unitId"], "another#1")
        self.assertNotIn(a["facts"][0]["id"], json.dumps(bound))

    def test_hash_hit_is_insufficient_and_ambiguous_or_changed_anchor_is_not_bound(self):
        a = self.observe()
        d = self.decision(a)
        for bucket, field in [("anchors","role"),("anchors","relation"),("references","digest")]:
            b = copy.deepcopy(a)
            b["context"][bucket][0][field] = "b"*64
            with patch.object(evidence, "context_key", return_value=evidence.context_key(a["context"])):
                self.assertEqual(evidence.bind([b], [d]), {})
        b = copy.deepcopy(a)
        b["facts"].append(dict(b["facts"][0], id="another-fact"))
        self.assertEqual(evidence.bind([b], [d]), {})

    def test_ref_moves_after_index_resolution_blame_remains_pinned(self):
        (self.directory / "screen.js").write_text("const url = '/moved';\nfetch(url);\n")
        git(self.directory, "commit", "-qam", "next")
        person, index = self.member(sha=self.sha)
        f = person.repos[0].file("screen.js")
        self.assertEqual(f["sha"], git(self.directory, "rev-parse", self.sha + ":screen.js"))
        self.assertEqual(f["my_ranges"], [[1,2]])
        self.assertEqual(self.observe((person,index))["sourceRefs"][0]["commit"], self.sha)

    def test_partial_blame_dynamic_and_unpinned_sources_cannot_become_common(self):
        for damage in ("unknown", "other", "wrong_blob", "wrong_commit", "private"):
            who = self.member()
            f = who[0].repos[0].file("screen.js")
            if damage == "unknown":
                f["my_ranges"] = None
            elif damage == "other":
                f["my_ranges"] = [[1,1]]
            elif damage == "wrong_blob":
                f["sha"] = "a"*40
            elif damage == "wrong_commit":
                f["commit"] = "b"*40
            else:
                who[1]["repos"]["local"]["public"] = False
            with self.subTest(damage=damage):
                self.assertEqual(self.observe(who)["scope"], "unavailable")

    def test_forbidden_and_symlink_paths_never_open_or_appear_in_output(self):
        person, index = self.member()
        paths = ["choice.js", "../screen.js", ".env.local", "secrets/config.py",
                 "keys/github.json", "config/api-token.js", "src/id_rsa", "/tmp/code.py"]
        for path in paths:
            t = dict(target_id="old", var="api_calls", repo="local", template="fe.api_url",
                     material=dict(files=[dict(path=path,start=1,end=1)]), trace="has_trace")
            with self.subTest(path=path):
                row, = evidence.observe(person, "fe", {"s5_targets":[t]}, index)
                self.assertEqual(row["scope"], "unavailable")
                self.assertEqual(row["sourceRefs"], [])
                self.assertNotIn(path, json.dumps(row))

    def test_individual_requires_pinned_source_same_owner_and_analysis_account(self):
        a = self.observe()
        a["scope"] = "individual"
        a["context"]["complete"] = False
        d = self.decision(a)
        b = self.observe()
        b["scope"] = "individual"
        b["context"]["complete"] = False
        self.assertEqual(evidence.bind([b], [d])["P01.1"]["source"], "admin")
        for key, value in [("accountKey","0"*64),("memberId","b"*32)]:
            self.assertEqual(evidence.bind([dict(b, **{key:value})], [d]), {})
        b["sourceRefs"][0]["commit"] = "c"*40
        self.assertEqual(evidence.bind([b], [d]), {})

    def test_pinned_full_observation_is_rechecked_against_each_subset(self):
        who = self.member()
        a = self.observe(who)
        dec = self.decision(a)
        who[1].update(analysisScope="subset", scopeKey="web")
        b = self.observe(who)
        self.assertEqual(evidence.bind([b], [dec]), {})
        result = evidence.bind_subset([b], [a], [dec])["P01.1"]
        self.assertEqual(result["semantic"]["routes"][0]["anchorFactId"], b["facts"][0]["id"])
        for field, value in [("jobId", str(uuid.uuid4())), ("accountKey","0"*64), ("scope", "unavailable")]:
            self.assertEqual(evidence.bind_subset([dict(b, **{field:value})], [a], [dec]), {})
        b["context"]["references"].clear()
        self.assertEqual(evidence.bind_subset([b], [a], [dec]), {})

    def test_real_legacy_s5_targets_require_fixed_related_sites_and_authorship(self):
        for template in ("fe.api_url", "API4.response_shape", "ai.integration"):
            with self.subTest(template=template):
                i = self.observe(template=template, annotate=False)
                self.assertEqual(i["scope"], "common")
                self.assertTrue(i["context"]["references"])
        (self.directory / "model.py").write_text("from openai import OpenAI\n")
        (self.directory / "screen.js").write_text("const url = getRoute();\nfetch(url);\n")
        git(self.directory, "commit", "-qam", "unresolved")
        unresolved = self.member(sha=git(self.directory, "rev-parse", "HEAD"))
        for template in ("fe.api_url","ai.integration"):
            i = self.observe(unresolved, template=template, annotate=False)
            self.assertEqual(i["scope"], "unavailable")
            self.assertEqual(i["localUnits"], [])

    def test_truncated_and_partial_material_stays_out_of_cross_member_matching(self):
        person, index = self.member()
        base = dict(target_id="test", repo="local", var="api_calls", template="fe.api_url",
                    trace="has_trace", material=dict(files=[dict(path="screen.js",start=1,end=2)]))
        proof = dict(anchors=[dict(kind="request",path="screen.js",start=2,end=2)],
                     references=[dict(kind="definition",path="screen.js",start=1,end=1)],
                     complete=True, individual=True)
        for condition in ("dynamic", "truncated"):
            item, = evidence.observe(person,"fe",{"s5_targets":[dict(base,review=dict(proof,**{condition:True}))]}, index)
            self.assertEqual(item["scope"], "unavailable")
            self.assertFalse(item["localUnits"])
        person.repos[0].meta["partial"] = {"fetched":False}
        item, = evidence.observe(person,"fe",{"s5_targets":[dict(base,review=proof)]}, index)
        self.assertEqual(item["scope"], "individual")

    def test_secret_like_material_is_not_saved_as_a_link_or_evidence(self):
        (self.directory / "screen.js").write_text("const password = 'synthetic-placeholder';\nfetch(url);\n")
        git(self.directory, "commit", "-qam", "unsafe synthetic source")
        item = self.observe(self.member(sha=git(self.directory, "rev-parse", "HEAD")))
        self.assertEqual(item["reason"], "sensitive_source")
        self.assertEqual(item["facts"], [])
        self.assertEqual(item["sourceRefs"], [])

    def test_shared_contract_fixture_rule_rebinds_to_second_member(self):
        fx = json.loads((SERVICE / "tests/fixtures/lv-review-contract.json").read_text())
        obs = fx["observations"][1]
        item = dict(obs["items"][0], memberId=obs["memberId"], jobId=obs["jobId"],
                    accountKey="0"*64, targetId="current")
        match = evidence.bind([item], fx["ledger"]["decisions"])["current"]
        self.assertEqual(match["source"], "auto")
        self.assertEqual(match["semantic"]["routes"][0]["anchorFactId"], "fact-2")

    def test_real_extractors_emit_reviewable_backend_frontend_and_ai_targets(self):
        from s2fixture import OWN, build_person, fastapi_api, out_json, react_web, run_s2
        with tempfile.TemporaryDirectory() as tmp:
            _, _, api, _ = fastapi_api()[0]
            # API4 원래 판독기가 모양을 정하지 못하는 필드 투영을 목록의 맨 앞에 둔다.
            prefix, rest = api["main.py"].split("@app.get(", 1)
            endpoint = ("@app.get('/extra')\ndef extra(db: Session = Depends(get_db)):\n"
                        "    row = db.query(Item).first()\n    return dict(title=row.name)\n")
            api["main.py"] = prefix + endpoint + "\n"*8 + "@app.get(" + rest
            _, _, files, _ = react_web()[0]
            files.update(api)
            files["src/selection.js"] = "const url = ['/items'][0];\nfetch(url);\n"
            files["model.py"] = ("from openai import OpenAI\nclient = OpenAI()\n"
                                 "getattr(client.responses, 'create')(input='fixture')\n")
            home = Path(build_person(tmp, [("sample", [(OWN, "synthetic", files, "2026-01-01")])]))
            repo = s2lib.Repo("P01", json.loads((home/"index/P01/01-sample.json").read_text()))
            person = SimpleNamespace(repos=[repo], login="tester")
            _, index = self.member(key=repo.key)
            for module, template in [("backend_b","API4.response_shape"),("fe","fe.api_url"),("ai","ai.integration")]:
                with self.subTest(module=module):
                    run_s2(str(home), "cat_" + module + ".py")
                    data = out_json(str(home), "vars-" + module + ".json")
                    rows = [i for i in evidence.observe(person, module, data, index) if i["optionId"] == template]
                    self.assertTrue(rows, "실제 추출기가 내보낸 S5 후보")
                    self.assertIn("common", [i["scope"] for i in rows])

    def test_different_active_configuration_and_bad_line_coverage_do_not_match(self):
        a = self.observe()
        d = self.decision(a)
        (self.directory / "choice.json").write_text('{"active":"other"}\n')
        git(self.directory, "add", "choice.json")
        git(self.directory, "commit", "-qm", "changed activation")
        who = self.member(sha=git(self.directory, "rev-parse", "HEAD"))
        # 원래 파일 줄들은 앞선 본인 커밋에서 유래했다.
        for f in who[0].repos[0].files:
            f["my_ranges"], f["lines"] = s2_index.blame(str(self.directory), f, {self.sha})
        self.assertEqual(evidence.bind([self.observe(who)], [d]), {})
        self.assertFalse(evidence.safe_path("src/ghp_syntheticexample/config.js"))

    def test_incomplete_commit_context_cannot_use_file_only_proof(self):
        p, index = self.member()
        target = dict(target_id="old", repo="local", var="api_calls", template="fe.api_url", trace="has_trace",
                      material=dict(files=[dict(path="screen.js",start=1,end=2)], commits=[self.sha]),
                      review=dict(anchors=[dict(kind="request",path="screen.js",start=2,end=2)],
                                  references=[], complete=True,individual=True))
        item, = evidence.observe(p,"fe",{"s5_targets":[target]},index)
        self.assertEqual(item["scope"], "unavailable")

    def test_anchor_outside_the_extractors_material_cannot_create_a_unit(self):
        person, index = self.member()
        target = dict(target_id="old", repo="local", var="api_calls", template="fe.api_url", trace="has_trace",
                      material=dict(files=[dict(path="screen.js",start=1,end=2)]),
                      review=dict(anchors=[dict(kind="request",path="response.py",start=4,end=4)],
                                  complete=True,individual=True))
        item, = evidence.observe(person,"fe",{"s5_targets":[target]},index)
        self.assertEqual(item["scope"], "unavailable")
        self.assertEqual(item["localUnits"], [])

    def test_same_pinned_flow_attached_to_two_different_targets_is_ambiguous(self):
        current = self.observe()
        decision = self.decision(current)
        other = copy.deepcopy(current)
        other["targetId"] = "another-target"
        other["localUnits"][0]["unitId"] = "another-unit"
        self.assertEqual(evidence.bind([current, other], [decision]), {})

    def test_normal_task_and_flask_paths_publish_only_their_pinned_lines(self):
        normal = ("src/task-list.ts", "flask-app/routes.py", "src/task-list-renderer-integration.ts")
        embedded = tuple("src/legacy" + prefix + "x" * 36 + ".ts" for prefix in ("sk-ant-api03-", "sk-proj-"))
        pinned = normal + embedded
        for path in pinned:
            source = self.directory / path
            source.parent.mkdir(exist_ok=True)
            source.write_text("request()\n")
        git(self.directory, "add", *pinned)
        git(self.directory, "commit", "-qm", "synthetic ordinary paths")
        commit = git(self.directory, "rev-parse", "HEAD")
        person, index = self.member(sha=commit)
        forbidden = ("sk-proj-" + "z" * 24, "sk-ant-" + "y" * 24, "sk-" + "x" * 24)
        for path in (*pinned, *("src/" + part + "/client.ts" for part in forbidden)):
            with self.subTest(path=path):
                position = dict(path=path, start=1, end=1)
                t = dict(target_id="t1", repo="local", var="api_calls", template="fe.api_url",
                         trace="has_trace", material={"files":[position]},
                         review={"anchors":[dict(position, kind="request")], "complete":True})
                row, = evidence.observe(person, "fe", {"s5_targets":[t]}, index)
                if path in normal:
                    self.assertEqual(row["scope"], "common")
                    ref, = row["sourceRefs"]
                    self.assertEqual((ref["path"], ref["commit"], ref["start"], ref["end"]), (path, commit, 1, 1))
                else:
                    self.assertEqual(row["reason"], "sensitive_source")
                    self.assertEqual(row["facts"], [])
                    self.assertEqual(row["sourceRefs"], [])

    def test_only_verified_full_rebinding_emits_original_item_and_current_local_unit(self):
        who = self.member()
        original = self.observe(who)
        who[1].update(analysisScope="subset", scopeKey="web")
        subset = self.observe(who)
        subset["localUnits"][0]["unitId"] = "subset-unit"
        full_rule = self.decision(original)
        bound = evidence.bind_subset([subset], [original], [full_rule])["P01.1"]
        self.assertEqual(bound.get("fullItemId"), original["itemId"])
        self.assertNotEqual(original["itemId"], subset["itemId"])
        self.assertEqual(bound["localUnits"][0]["unitId"], "subset-unit")
        direct_rule = self.decision(subset)
        direct = evidence.bind_subset([subset], [original], [direct_rule])["P01.1"]
        self.assertNotIn("fullItemId", direct)

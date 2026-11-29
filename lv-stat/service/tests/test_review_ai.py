"""합성 사람의 실제 AI S5 근거, 사람별 재결속, 집계와 남은 대기."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from s2fixture import OWN, OTHER, build_person, out_json, run_s2

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
sys.path.insert(0, str(SERVICE / "s2"))

import review_evidence as evidence


def setUpModule():
    global ai, calc, subset, s2lib
    home = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(home.cleanup)
    with patch.dict(os.environ, LV_S2_HOME=home.name, LV_GITHUB_OFFLINE="1"):
        import cat_ai as ai
        import calc
        import subset
        import s2lib


SDK = "from openai import OpenAI\nclient = OpenAI()\n"
CALL = SDK + "getattr(client.responses, 'create')(input='fixture')\n"
CHAIN = (SDK + "def answer(prompt):\n"
         "    first = client.responses.create(input=prompt)\n"
         "    return client.responses.create(input=first.output_text)\n")
FEATURE = ("from fastapi import FastAPI\n" + SDK + "app = FastAPI()\n"
           "def answer(prompt):\n    return client.responses.create(input=prompt)\n"
           "app.add_api_route('/summary', answer, methods=['POST'])\n")
TOOL = ".github/workflows/copilot-setup-steps.yml"
TEMPLATE = ("# nextjs-agent-rules\nname: Setup\non: workflow_dispatch\njobs:\n"
            "  copilot-setup-steps:\n    runs-on: ubuntu-latest\n    steps:\n")
SETUP = "      - run: python -m compileall src\n"


class AiReviewTests(unittest.TestCase):
    def collect(self, repos, member="a", login="tester"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(build_person(tmp.name, repos, login=login))
        run_s2(str(home), "cat_ai.py")
        data = out_json(str(home), "vars-ai.json")
        indexed = [s2lib.Repo("P01", json.loads(p.read_text())) for p in sorted((home / "index/P01").glob("[0-9][0-9]-*.json"))]
        person = SimpleNamespace(repos=indexed, login=login)
        index = dict(memberId=member * 32, jobId=str(uuid.uuid4()), analysisScope="full",
                     accountKey=hashlib.sha256(login.encode()).hexdigest(),
                     repos={r.key: dict(repoId=ord(member) * 100 + n, public=True) for n, r in enumerate(indexed)})
        return person, data, evidence.observe(person, "ai", data, index)

    def decision(self, item, kind, field=None, values=None, verdict="accept", extra=()):
        facts = [f for f in item["facts"] if f["kind"] in (kind, *extra)]
        anchor = next((f["id"] for f in facts if f["kind"] == kind), None)
        self.assertIsNotNone(anchor, (item["optionId"], item["reason"], kind))
        selected = [f["id"] for f in facts]
        semantic = {field: [dict(anchorFactId=anchor, **(values or {}))]} if field else {}
        return dict(memberId=item["memberId"], jobId=item["jobId"], itemId=item["itemId"],
                    scope=item["scope"], variableId=item["observedVariable"], optionId=item["optionId"],
                    selectedFactIds=selected, semantic=semantic, verdict=verdict,
                    requestId=str(uuid.uuid4()), decisionId="d-" + item["itemId"][:12], revision=1,
                    active=True, matcher=evidence.make_matcher(item, selected, semantic))

    def test_real_call_is_counted_against_each_members_own_repository(self):
        people = []
        for member, name, login in [("a", "first", "tester"), ("b", "second", "other")]:
            email = OWN if member == "a" else "other@users.noreply.github.com"
            people.append(self.collect([(name, [(email, member, {"model.py": CALL}, "2026-01-01")])], member, login))
        first, second = [next(i for i in items if i["optionId"] == "ai.integration") for _, _, items in people]
        rule = self.decision(first, "ai_call", "integrations", dict(provider="OpenAI", kind="chat"))
        self.assertNotEqual(first["localUnits"], second["localUnits"])
        for (person, data, items), source, repo in zip(people, ("admin", "auto"), ("01-first", "01-second")):
            accepted = evidence.bind(items, [rule])
            self.assertEqual(len(accepted), 1)
            final = ai.apply_reviews(person, data, accepted)
            v = final["variables"]["ai.integrations"]
            self.assertEqual((v["value"], v["by_repo"], v["pairs_by_repo"]), (1, {repo: 1}, {repo: ["OpenAI/chat"]}))
            self.assertEqual(v["parts"], dict(providers=["OpenAI"], pairs=["OpenAI/chat"], local_pairs=[]))
            self.assertEqual(v["s5_waiting"], 0)
            self.assertEqual(final["reviewApplications"], [dict(targetId=next(iter(accepted)), decisionId=rule["decisionId"],
                                                               revision=1, source=source, effect="applied")])
            self.assertEqual(data["variables"]["ai.integrations"]["parts"]["pairs"], [])

    def test_same_pair_counts_once_and_fail_only_resolves_selected_file(self):
        person, data, items = self.collect([
            ("first", [(OWN, "units", {"one.py": CALL, "two.py": CALL, "three.py": "import openai\n",
                                       "four.py": "import openai\nprint('fixture')\n"}, "2026-01-01")]),
            ("second", [(OWN, "known", {"model.py": SDK + "client.responses.create(input='x')\n"}, "2026-01-01")])])
        calls = [i for i in items if any(f["kind"] == "ai_call" for f in i["facts"])]
        self.assertEqual(len(calls), 2)
        rules = [self.decision(i, "ai_call", "integrations", dict(provider="OpenAI", kind="chat")) for i in calls]
        empty = next(i for i in items if any(r.get("path") == "three.py" for r in i["sourceRefs"]))
        rules.append(self.decision(empty, "counterexample", verdict="fail"))
        final = ai.apply_reviews(person, data, evidence.bind(items, rules))
        v = final["variables"]["ai.integrations"]
        self.assertEqual(v["value"], 1)
        self.assertEqual(v["by_repo"], {"01-first": 1, "02-second": 1})
        self.assertEqual(v["s5_waiting"], 1)
        self.assertEqual(len([t for t in final["s5_targets"] if t["var"] == "integrations"]), 1)
        self.assertEqual(len(final["reviewApplications"]), 3)
        self.assertTrue(all(a["effect"] == "applied" for a in final["reviewApplications"]))
        self.assertFalse(subset.held({"ai": final}, "ai", "ai.integrations", {"02-second"}))
        self.assertTrue(subset.held({"ai": final}, "ai", "ai.integrations", {"01-first"}))

    def test_invalid_or_incomplete_semantics_preserve_unknown(self):
        person, data, items = self.collect([("sample", [(OWN, "units", {"model.py": CALL}, "2026-01-01")])])
        positive = next(i for i in items if i["optionId"] == "ai.integration")
        rule = self.decision(positive, "ai_call", "integrations", dict(provider="OpenAI", kind="chat"))
        accepted = evidence.bind(items, [rule])
        tid = positive["targetId"]
        invalids = [{"semantic": {}}, {"semantic": {"integrations": [{"anchorFactId": "other", "provider": "OpenAI", "kind": "chat"}]}},
                    {"optionId": "ai.tool_trace"}, {"variableId": "ai.features"}, {"localUnits": []},
                    {"localUnits": [dict(accepted[tid]["localUnits"][0], repo="other")]},
                    {"semantic": {"integrations": [dict(accepted[tid]["semantic"]["integrations"][0], provider="invented")]}},
                    {"verdict": "exempt"}, {"verdict": "needs_evidence"}]
        for override in invalids:
            with self.subTest(override=override):
                final = ai.apply_reviews(person, data, {tid: dict(accepted[tid], **override)})
                self.assertEqual(final["reviewApplications"][0]["effect"], "needsEvidence")
                v = final["variables"]["ai.integrations"]
                self.assertEqual((v["parts"]["pairs"], v["value"], v["s5_waiting"]), ([], None, 1))

    def test_authored_chain_actual_endpoint_and_tool_workflow_update_existing_calculators(self):
        files = {"chain.py": CHAIN, "feature.py": FEATURE, TOOL: TEMPLATE + SETUP}
        person, data, items = self.collect([("sample", [(OTHER, "template", {TOOL: TEMPLATE}, "2026-01-01"),
                                                       (OWN, "units", files, "2026-01-02")])])
        rules = []
        for template, kind, field, values, extra, path in [
                ("ai.technique.prompt_chain", "technique", "techniques", {"technique": "prompt_chain"}, (), "chain.py"),
                ("ai.feature", "entrypoint", "features", {}, ("ai_call",), "feature.py"),
                ("ai.tool_trace", "ai_activity", "units", {}, (), TOOL)]:
            item = next(i for i in items if i["optionId"] == template and any(s.get("path") == path for s in i["sourceRefs"]))
            rules.append(self.decision(item, kind, field, values, extra=extra))
        final = ai.apply_reviews(person, data, evidence.bind(items, rules))
        self.assertEqual(len(final["reviewApplications"]), 3)
        v = final["variables"]
        self.assertEqual(v["ai.techniques"]["techs_by_repo"], {"01-sample": ["prompt_chain"]})
        self.assertEqual(calc.techniques({"ai": final}), (1, False))
        self.assertEqual(v["ai.features"]["value"], 1)
        repo = person.repos[0]
        key = ai.h8("|".join([ai.root_key(repo), "http", "POST /summary"]))
        self.assertEqual(v["ai.features"]["features_by_repo"], {repo.key: [key]})
        self.assertEqual(v["ai.features"]["s5_waiting"], 1)   # chain 함수의 사용자 진입점은 여전히 모른다.
        self.assertEqual(v["ai.tool_trace"]["by_repo"], {repo.key: True})
        self.assertEqual(subset.ai_tool({"ai": final}), {"prStage": 0, "trace": True})

    def test_call_outside_entrypoint_and_dynamic_unpinned_activity_stay_unknown(self):
        files = {"feature.py": FEATURE.replace("return client.responses.create(input=prompt)",
                                               "client.responses.create(input=prompt)\n    return 'fixed'")}
        person, data, items = self.collect([("sample", [(OWN, "inspect Copilot", files, "2026-01-01")])])
        for i in items:
            if i["optionId"] in ("ai.feature", "ai.tool_trace"):
                self.assertEqual(i["scope"], "unavailable")
                self.assertEqual(i["localUnits"], [])
        final = ai.apply_reviews(person, data, {})
        self.assertIsNone(final["variables"]["ai.features"]["value"])
        self.assertIsNone(final["variables"]["ai.tool_trace"]["value"])

    def test_actual_omitted_calls_still_hold_after_every_visible_call_is_reviewed(self):
        files = {"model%d.py" % i: CALL for i in range(ai.CAP_INT + 1)}
        person, data, items = self.collect([("sample", [(OWN, "cap", files, "2026-01-01")])])
        calls = [i for i in items if i["optionId"] == "ai.integration"]
        self.assertEqual(len(calls), ai.CAP_INT)
        rules = [self.decision(i, "ai_call", "integrations", dict(provider="OpenAI", kind="chat")) for i in calls]
        final = ai.apply_reviews(person, data, evidence.bind(items, rules))
        v = final["variables"]["ai.integrations"]
        self.assertEqual(final["stats"]["reviewOmitted"]["ai.integrations"], 1)
        self.assertIn("ai.integrations", final["stats"]["reviewCapBound"])
        self.assertEqual(calc.read({"ai": final}, "ai", "ai.integrations"), (1, True))
        self.assertEqual((v["s5_waiting"], final["finalized"]["complete"], final["s5_targets"]), (1, False, []))
        legacy = copy.deepcopy(data)
        del legacy["stats"]["reviewOmitted"]
        old = ai.apply_reviews(person, legacy, evidence.bind(items, rules))
        self.assertEqual(old["variables"]["ai.integrations"]["s5_waiting"], 0)
        self.assertTrue(old["variables"]["ai.integrations"]["s5"]["coverageUnknown"])
        self.assertEqual(calc.read({"ai": old}, "ai", "ai.integrations"), (1, True))

    def test_merged_pr_keeps_rule_count_and_commit_only_weak_mention_pending(self):
        person, _, _ = self.collect([("sample", [(OWN, "unit", {"sample.py": "print(1)\n"}, "2026-01-01")])])
        person.pid = "P01"
        repo = person.repos[0]
        sha = repo.commits[0]["sha"]
        repo.commits[0]["pr"] = 7
        metadata = dict(user=person.login, merged_at="2026-01-02", merge_commit_sha=sha)
        repo.prs = [dict(metadata, number=7, body="Copilot"), dict(metadata, number=8, body="Generated by Copilot")]
        data = ai.extract(person)
        invalid = next(t for t in data["s5_targets"] if t["template"] == "ai.pr")
        self.assertEqual(invalid["material"]["commits"], [sha])
        bound = dict(decisionId="d1", revision=1, source="admin", variableId="ai.verified_prs",
                     optionId="ai.pr", verdict="accept", semantic={"prs": [{"anchorFactId": "a"}]},
                     localFactIds=["a"], localUnits=[dict(factId="a", unitId="pr:7", project="p", repo=repo.key)])
        final = ai.apply_reviews(person, data, {invalid["target_id"]: bound})
        prs = final["variables"]["ai.verified_prs"]
        self.assertEqual((prs["value"], prs["s5_waiting"], prs["by_repo"]), (1, 1, {repo.key: 1}))
        self.assertEqual(subset.ai_tool({"ai": final})["prStage"], 1)
        self.assertEqual(final["reviewApplications"][0]["effect"], "needsEvidence")

    def test_fail_closes_only_matching_candidate_and_never_adds_an_empty_provider(self):
        person, data, items = self.collect([("sample", [(OWN, "imports", {"only.py": "from openai import OpenAI\n"},
                                                       "2026-01-01")])])
        item = next(i for i in items if i["optionId"] == "ai.integration")
        rule = self.decision(item, "counterexample", verdict="fail")
        final = ai.apply_reviews(person, data, evidence.bind(items, [rule]))
        v = final["variables"]["ai.integrations"]
        self.assertEqual((v["value"], v["s5_waiting"], v["parts"]["pairs"]), (0, 0, []))
        self.assertEqual(final["reviewApplications"][0]["effect"], "applied")

    def test_fixed_local_sdk_calls_allow_only_the_observed_pair_and_keep_unselected_call_pending(self):
        source = "import ollama\ngetattr(ollama, 'chat')(model='demo')\ngetattr(ollama, 'embed')(model='demo')\n"
        person, data, items = self.collect([("sample", [(OWN, "local", {"model.py": source}, "2026-01-01")])])
        item = next(i for i in items if i["optionId"] == "ai.integration")
        rule = self.decision(item, "ai_call", "integrations", dict(provider="Ollama", kind="chat"))
        self.assertEqual(len(item["localUnits"]), 2)
        final = ai.apply_reviews(person, data, evidence.bind(items, [rule]))
        v = final["variables"]["ai.integrations"]
        self.assertEqual((v["value"], v["parts"]["local_pairs"], v["s5_waiting"]), (1, ["Ollama/chat"], 1))
        self.assertEqual(final["reviewApplications"][0]["effect"], "applied")
        self.assertEqual(len(final["s5_targets"]), 1)
        for key, wrong in (("provider", "OpenAI"), ("kind", "vision")):
            invalid = self.decision(item, "ai_call", "integrations", dict(provider="Ollama", kind="chat"))
            invalid["semantic"]["integrations"][0][key] = wrong
            invalid["matcher"] = evidence.make_matcher(item, invalid["selectedFactIds"], invalid["semantic"])
            result = ai.apply_reviews(person, data, evidence.bind(items, [invalid]))
            self.assertEqual(result["reviewApplications"][0]["effect"], "needsEvidence")
            self.assertIsNone(result["variables"]["ai.integrations"]["value"])

    def test_reviewed_ml_save_and_rule_training_use_existing_ml_stage(self):
        source = ("from sklearn.ensemble import RandomForestClassifier\nimport joblib\n"
                  "est = RandomForestClassifier()\nest.fit([[1]], [2])\njoblib.dump(est, 'example.bin')\n")
        person, data, items = self.collect([("sample", [(OWN, "training", {"train.py": source}, "2026-01-01")])])
        item = next(i for i in items if i["optionId"] == "ai.technique.model_save")
        rule = self.decision(item, "technique", "techniques", {"technique": "model_save"})
        final = ai.apply_reviews(person, data, evidence.bind(items, [rule]))
        v = final["variables"]["ai.techniques"]
        self.assertEqual(v["techs_by_repo"]["01-sample"], ["model_save", "model_training"])
        self.assertEqual(v["parts"], dict(llm=0, ml=2, llm_list=[], ml_list=["model_save", "model_training"]))
        self.assertEqual(calc.techniques({"ai": final}), (2, False))

    def test_reviewed_entrypoint_deduplicates_rule_key_and_ignores_rebound_handler(self):
        known = (SDK + "from fastapi import FastAPI\napp = FastAPI()\n@app.post('/summary')\n"
                 "def explicit(prompt):\n    return client.responses.create(input=prompt)\n")
        changed = FEATURE.replace("app.add_api_route", "answer = replacement\napp.add_api_route")
        person, data, items = self.collect([("sample", [(OWN, "handlers", {"known.py": known, "feature.py": FEATURE,
                                                                         "rebound.py": changed}, "2026-01-01")])])
        target = lambda path: next(i for i in items if i["optionId"] == "ai.feature" and
                                   any(s.get("path") == path for s in i["sourceRefs"]))
        self.assertEqual(target("rebound.py")["scope"], "unavailable")
        rule = self.decision(target("feature.py"), "entrypoint", "features", extra=("ai_call",))
        self.assertEqual(data["variables"]["ai.features"]["value"], 1)
        final = ai.apply_reviews(person, data, evidence.bind(items, [rule]))
        v = final["variables"]["ai.features"]
        self.assertEqual((v["value"], v["by_repo"]), (1, {"01-sample": 1}))
        self.assertEqual(v["s5_waiting"], 1)

    def test_example_calls_never_become_review_candidates(self):
        files = {p: CALL for p in ("examples/model.py", "samples/use.py", "app.sample.py", "com/example/model.py")}
        person, data, items = self.collect([("demo", [(OWN, "paths", files, "2026-01-01")])])
        candidates = [i for i in items if i["optionId"] == "ai.integration"]
        self.assertEqual([{s["path"] for s in i["sourceRefs"]} for i in candidates], [{"com/example/model.py"}])
        rule = self.decision(candidates[0], "ai_call", "integrations", {"provider": "OpenAI", "kind": "chat"})
        result = ai.apply_reviews(person, data, evidence.bind(items, [rule]))
        self.assertEqual(result["variables"]["ai.integrations"]["value"], 1)
        self.assertEqual(result["variables"]["ai.integrations"]["s5_waiting"], 0)

    def test_adapter_rejects_old_example_candidate_with_a_bound_call(self):
        person, data, _ = self.collect([("demo", [(OWN, "paths", {"examples/model.py": CALL}, "2026-01-01")])])
        # 구판 자료는 호출 단위를 판독할 수 있어도 예제 경로를 S5 대상으로 남겼다.
        target = dict(target_id="P01.ai.integrations.1", var="integrations", repo="01-demo",
                      template="ai.integration", trace="has_trace",
                      material=dict(files=[dict(path="examples/model.py", start=1, end=120)], commits=[]))
        data["s5_targets"] = [target]
        index = dict(memberId="a" * 32, jobId=str(uuid.uuid4()), analysisScope="full", accountKey="a" * 64,
                     repos={"01-demo": dict(repoId=123, public=True)})
        items = evidence.observe(person, "ai", data, index)
        rule = self.decision(items[0], "ai_call", "integrations", {"provider": "OpenAI", "kind": "chat"})
        bound = evidence.bind(items, [rule])
        self.assertEqual(len(bound), 1)
        result = ai.apply_reviews(person, data, bound)
        self.assertEqual(result["reviewApplications"][0]["effect"], "needsEvidence")
        self.assertFalse(result["variables"]["ai.integrations"]["parts"]["pairs"])

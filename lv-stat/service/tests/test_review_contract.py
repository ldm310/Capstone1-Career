"""관리자 계약. 사람·근거·프로필 자료는 모두 합성이다."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
from review_contract import ReviewError, catalog, context_key, validate_link


def synthetic_item(variable, option, kinds, category="F"):
    return {
        "itemId": "item-a", "itemRevision": 1, "category": category,
        "observedVariable": variable, "optionId": option, "scope": "individual",
        "facts": [{"id": f"f{i}", "kind": kind, "role": kind, "relation": "one_flow",
                   "sourceRefIds": ["ref1"]} for i, kind in enumerate(kinds)],
        "sourceRefs": [{"id": "ref1", "repoId": 1, "public": True, "commit": "a"*40,
                        "path": "src/example.ts", "start": 1, "end": 9}],
        "localUnits": [{"factId": f"f{i}", "unitId": f"u{i}", "repo": "r", "project": "p"}
                       for i in range(len(kinds))],
    }


def link(item, **changes):
    return dict({"requestId": "10000000-0000-4000-8000-000000000001", "action": "link",
                 "memberId": "a"*32, "jobId": "20000000-0000-4000-8000-000000000001",
                 "itemId": item["itemId"], "expectedItemRevision": 1, "expectedRuleRevision": 0,
                 "catalogRevision": catalog()["catalogRevision"], "variableId": item["observedVariable"],
                 "optionId": item["optionId"], "verdict": "accept", "semantic": {},
                 "selectedFactIds": [f["id"] for f in item["facts"]]}, **changes)


class ReviewContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = catalog()
        cls.fx = json.loads((SERVICE / "tests/fixtures/lv-review-contract.json").read_text())
        cls.variables = {c["code"]: {v["id"]: v for v in c["variables"]} for c in cls.cat["categories"]}

    def reject(self, item, **changes):
        with self.assertRaises(ReviewError):
            validate_link(item, link(item, **changes), self.cat)

    def test_catalog_mirrors_staging_variables(self):
        self.assertEqual(set(self.variables), set("LOBEDFA"))
        for code, ids in {
            "L": ["prog.commits", "prog.lines", "prog.period"],
            "O": ["deploy.repos", "deploy.period"],
            "B": ["backend.gate", "backend.login", "backend.was", "backend.api", "backend.log"],
            "E": ["dataeng.dags", "dataeng.period"], "D": ["database.depth", "database.tables", "database.period"],
            "F": ["api_calls", "data_io", "events"], "A": ["ai.integrations", "ai.techniques", "ai.features"],
        }.items():
            self.assertTrue(set(ids) <= set(self.variables[code]))
        self.assertEqual(self.variables["L"]["prog.lines"]["parameter"], "language")
        self.assertEqual(self.variables["B"]["backend.api.API4"]["parentId"], "backend.api")
        self.assertEqual(self.variables["A"]["ai.tool_trace"]["usage"], "posting")
        self.assertEqual(self.variables["D"]["database.extras"]["usage"], "supplemental")
        self.assertEqual(self.cat["catalogRevision"], self.fx["catalog"]["catalogRevision"])
        content = json.dumps(self.cat["categories"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(self.cat["catalogRevision"], hashlib.sha256(content.encode()).hexdigest())

    def test_accept_fail_exempt_and_pending_are_distinct(self):
        item = synthetic_item("backend.api.API4", "API4.response_shape", ["response"], "B")
        for verdict, shape in [("accept", "fields"), ("fail", "model"), ("exempt", "no_db")]:
            self.assertEqual(validate_link(item, link(item, verdict=verdict, semantic={"shape": shape}), self.cat),
                             {"shape": shape})
        self.reject(item, semantic={"shape": "model"})
        self.reject(item, verdict="exempt", semantic={"shape": "fields"})
        self.reject(item)
        item["scope"] = "unavailable"
        self.reject(item, semantic={"shape": "fields"})
        self.assertEqual(validate_link(item, link(item, verdict="needs_evidence", selectedFactIds=[]), self.cat), {})

    def test_fe_route_is_local_typed_and_canonical(self):
        item = synthetic_item("api_calls", "fe.api_url", ["request"])
        route = {"anchorFactId": "f0", "method": "GET", "path": "/items/{x}"}
        def sem(**kw):
            return {"routes": [dict(route, **kw)]}
        self.assertEqual(validate_link(item, link(item, semantic=sem()), self.cat), sem())
        for patch in [{"method": "?"}, {"path": "https://example.invalid/"},
                      {"path": "/a?b=c"}, {"path": "//example"}, {"path": "/../a"}, {"path": "/x/%2F"},
                      {"anchorFactId": "another"}, {"count": 2}]:
            self.reject(item, semantic=sem(**patch))
        self.reject(item, semantic=sem(), variableId="data_io")
        self.reject(item, semantic=dict(sem(), lv=5))
        self.reject(item, semantic=sem(), lv=5)
        self.reject(item, semantic=sem(), selectedFactIds=[])
        item["localUnits"] = []
        self.reject(item, semantic=sem())

    def test_multi_unit_cannot_mix_kind_or_repeat_an_anchor(self):
        item = synthetic_item("api_calls", "fe.api_file", ["request", "entrypoint"])
        routes = [{"anchorFactId": f"f{i}", "method": "POST", "path": p} for i, p in enumerate(["/one", "/two"])]
        self.reject(item, semantic={"routes": routes})
        item["facts"][1]["kind"] = "request"
        self.assertEqual(len(validate_link(item, link(item, semantic={"routes": routes}), self.cat)["routes"]), 2)
        routes[1]["anchorFactId"] = "f0"
        self.reject(item, semantic={"routes": routes})

    def test_real_dag_table_route_and_ai_unit_required(self):
        for category, variable, option, kind in [
            ("E","dataeng.dags","de.dag_count","dag"), ("D","database.tables","db.tables.unruled","table"),
            ("A","ai.integrations","ai.integration","ai_call"), ("F","events","fe.events_file","event")]:
            item = synthetic_item(variable, option, [kind], category)
            self.reject(item)
            self.reject(item, semantic={"count": 1})
            self.reject(item, semantic={"value": True})
        item = synthetic_item("ai.integrations","ai.integration",["ai_call"],"A")
        unit = {"anchorFactId":"f0", "provider":"OpenAI", "kind":"chat"}
        self.assertEqual(validate_link(item, link(item, semantic={"integrations":[unit]}), self.cat), {"integrations":[unit]})
        self.reject(item, semantic={"integrations":[dict(unit, kind="bogus")]})
        self.reject(item, semantic={"integrations":[dict(unit, provider="any")]})

    def test_accept_needs_verified_sources_and_one_local_project(self):
        item = synthetic_item("api_calls", "fe.api_file", ["request", "request"])
        units = {"routes": [{"anchorFactId": f"f{i}", "method": "GET", "path": "/items"} for i in range(2)]}
        for patch in [{"public": False}, {"commit": "main"}, {"path": "config/.env.test"},
                      {"path": "config/tokens.json"}, {"path": "private/settings.key"}]:
            changed = copy.deepcopy(item)
            changed["sourceRefs"][0].update(patch)
            self.reject(changed, semantic=units)
        item["localUnits"][1]["project"] = "another"
        self.reject(item, semantic=units)

    def test_active_verdict_needs_evidence_of_this_candidate(self):
        item = synthetic_item("data_io", "fe.data_io", ["request", "loading", "error_ui"])
        semantics = {"requests": [{"anchorFactId": "f0"}]}
        self.assertEqual(validate_link(item, link(item, semantic=semantics), self.cat), semantics)
        self.reject(item, verdict="fail")
        item["facts"][2]["relation"] = "other_request"
        self.reject(item, semantic=semantics)
        negative = synthetic_item("data_io", "fe.data_io", ["counterexample"])
        self.assertEqual(validate_link(negative, link(negative, verdict="fail"), self.cat), {})
        self.reject(negative, semantic=semantics)

    def test_actual_calculator_criteria(self):
        option = self.variables["D"]["database.depth"]["options"][0]
        criteria = option["semanticFields"][0]["allowed"]["enums"]["criterion"]
        self.assertEqual(criteria, ["connection", "table_design", "index", "transaction", "tuning"])
        self.assertIn("리뷰 승인 여부는 미검증", self.variables["A"]["ai.verified_prs"]["description"])
        self.assertNotIn("independent_review", self.variables["A"]["ai.verified_prs"]["options"][0]["requiredFactKinds"])
        self.assertEqual(self.fx["catalog"], self.cat)

    def test_unknown_is_not_a_synthetic_unit_or_confirmed_zero(self):
        sys.path.insert(0, str(SERVICE / "s2"))
        import calc
        for value, waiting, expected in [(0, 2, (None, True)), (0, 0, (0, False)), (3, 1, (3, True))]:
            d = {"fe":{"variables":{"events":{"value":value,"s5":{"waiting":waiting}}}}}
            self.assertEqual(calc.read(d, "fe", "events"), expected)

    def test_context_requires_complete_versioned_attributed_evidence(self):
        first, second = [o["items"][0] for o in self.fx["observations"]]
        key = context_key(first["context"])
        self.assertRegex(key, "^[a-f0-9]{64}$")
        self.assertEqual(key, context_key(second["context"]))
        self.assertNotEqual(first["localUnits"], second["localUnits"])
        self.assertNotEqual(first["sourceRefs"], second["sourceRefs"])
        for field in ["meterRevision","definitionRevision","evidenceRevision","template","scopeDigest"]:
            c = dict(first["context"])
            c[field] = "1"*64 if field=="scopeDigest" else "other"
            self.assertNotEqual(key, context_key(c))
        for f in ["digest", "role", "relation", "pathDigest", "sourceDigest", "end"]:
            c = copy.deepcopy(first["context"])
            c["anchors"][0][f] = 100 if f=="end" else "e"*64
            self.assertNotEqual(key, context_key(c))
        for patch in [{"complete":False},{"authorship":"unknown"},{"references":None},{"anchors":[]},{"scopeDigest":""}]:
            self.assertIsNone(context_key(dict(first["context"], **patch)))
        self.assertIsNone(context_key({"digest":"f"*64}))

    def test_fixture_anchors_and_references_map_to_pinned_source(self):
        for observation in self.fx["observations"]:
            item = observation["items"][0]
            for anchor in item["context"]["anchors"] + item["context"]["references"]:
                sources = []
                for ref in item["sourceRefs"]:
                    encoded = json.dumps(ref["path"], ensure_ascii=False, separators=(",", ":")).encode()
                    if (hashlib.sha256(encoded).hexdigest() == anchor["pathDigest"]
                            and ref["start"] <= anchor["start"] <= anchor["end"] <= ref["end"]):
                        sources.append(ref)
                self.assertEqual(len(sources), 1)

    def test_shared_fixture_consumable_and_receipts_complete(self):
        self.assertEqual(self.fx["catalog"]["schema"], "lv-review-catalog/1")
        item = self.fx["observations"][0]["items"][0]
        cmd = self.fx["request"]["command"]
        self.assertEqual(validate_link(item, cmd, self.cat), cmd["semantic"])
        for command in self.fx["invalidCommands"]:
            with self.subTest(command=command["case"]), self.assertRaises(ReviewError):
                validate_link(item, command["command"], self.cat)
        for template in self.fx["commands"]:
            self.assertIn(template["command"]["action"], {"link","revoke","reanalyse"})
            r = template["receipt"]
            for k in ["code","decisionId","revision","targetJobId","observedJobId"]:
                self.assertIn(k,r)
                self.assertIsNone(r[k])
        self.assertIsNone(self.fx["http"]["legacyItemPage"]["catalogRevision"])

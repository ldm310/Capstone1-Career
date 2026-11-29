"""합성 S5 입력과 오프라인 색인으로 백엔드 관리자 보정의 단위와 점수를 확인한다."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
sys.path.insert(0, str(SERVICE / "s2"))


def setUpModule():
    global A, B, L
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    with patch.dict(os.environ, LV_S2_HOME=tmp.name, LV_GITHUB_OFFLINE="1"):
        import cat_backend_a as A
        import cat_backend_b as B
        import s2lib as L


def target(var, template, repo, unit):
    return dict(target_id=repo + "-" + unit, var=var, template=template, repo=repo,
                trace="has_trace", unit=unit, material=dict(files=[], commits=[]), rule_result={})


def bound(t, semantic, verdict="accept", source="admin", units=None):
    units = [t.get("unit") or "local-handler"] if units is None else units
    local = [dict(factId="fact-" + str(i), repo=t["repo"], project=t["repo"], unitId=u)
             for i, u in enumerate(units)]
    return dict(variableId=t["var"], optionId=t["template"], source=source, decisionId="decision",
                revision=4, verdict=verdict, semantic=semantic, localUnits=local,
                localFactIds=[u["factId"] for u in local])


def b_data(repos=("one", "two")):
    v = {"backend.api." + k: dict(value=1, state="value_rule", by_repo={}) for k in B.API_POINTS}
    v.update({"backend.log." + k: dict(value=0, state="value_rule", by_repo={}) for k in B.LOG_POINTS})
    v.update({"backend.extras." + k: dict(value=False, state="zero_unused", by_repo={}) for k in B.EXT_NAME})
    v["backend.extras"] = dict(value=0, state="zero_unused", by_repo={})
    v["backend.api.API-C1"] = dict(value=None, state="value_rule", by_repo={})
    v["backend.log.LOG-C1"] = dict(value=None, state="value_rule", by_repo={})
    return dict(variables=v, gate=dict(passed=list(repos)), stats={}, s5_targets=[])


def api4_data(repos=("one", "two")):
    d = b_data(repos)
    units = []
    for rk in repos:
        for i in range(3):
            t = target("backend.api.API4", "API4.response_shape", rk, rk + str(i))
            units.append(dict(unit=t["unit"], rule="unclear", target=t["target_id"], repo=rk))
            d["s5_targets"].append(t)
    d["variables"]["backend.api.API4"].update(value=None, state=None, ratio={}, _units=units)
    return d


def a_info(passed=True, fw="express"):
    return dict({"pass": passed}, framework=fw if passed else None, evidence=[], my_backend_lines=60,
                state="value_rule" if passed else "unknown_no_rule", fail_reason=None,
                other_fw=[] if fw else ["Flask"],
                frameworks={fw: dict({"pass": passed}, pass_my_api=passed, routes=4, my_routes=4,
                                     my_backend_lines=60, my_lines_with_test_config=60,
                                     pass_with_test_config=passed, fail_reason=None)} if fw else {})


def sec4_api(line, cls="s5"):
    return dict(file="routes.py", line=line, verb="PATCH", path="/items/" + str(line), target_in="path",
                admin=False, entity="yes", hits=[], mine_hits=[], followed=[("routes.py", line, line + 4)],
                cls=cls)


def apply(module, person, data, decisions):
    return module.apply_reviews(person, copy.deepcopy(data), decisions)


class BackendReviewTests(unittest.TestCase):
    def test_response_shapes_update_only_personal_units_repo_ratios_and_waiting(self):
        for repos in (("one", "two"), ("one",)):
            with self.subTest(repos=repos):
                data = api4_data(repos)
                answers = {}
                for t, shape, verdict in zip(data["s5_targets"], ("fields", "model", "no_db"),
                                             ("accept", "fail", "exempt")):
                    answers[t["target_id"]] = bound(t, dict(shape=shape), verdict, "auto")
                out = apply(B, None, data, answers)
                v = out["variables"]["backend.api.API4"]
                self.assertEqual((v["ratio"]["num"], v["ratio"]["den"], v["ratio"]["waiting"]),
                                 (1, 2, 3 * (len(repos) - 1)))
                self.assertEqual(v["value"], 0)  # 분모 2 이하면 모두 통과해야 한다.
                self.assertEqual(v["by_repo"]["one"], "1/2")
                self.assertEqual(v["ratio"]["from_llm"], 0)
                self.assertEqual({a["source"] for a in out["reviewApplications"]}, {"auto"})
                self.assertEqual({t["repo"] for t in out["s5_targets"]}, set(repos) - {"one"})

    def test_wrong_units_or_inconsistent_semantics_keep_target_pending(self):
        for changes in (dict(units=[]), dict(units=["other-unit"]), dict(verdict="fail")):
            d = api4_data(("one",))
            t = d["s5_targets"][0]
            out = apply(B, None, d, {t["target_id"]: bound(t, {"shape": "fields"}, **changes)})
            self.assertEqual(out["variables"][t["var"]]["ratio"]["waiting"], 3)
            self.assertIsNone(out["variables"][t["var"]]["value"])
            self.assertEqual(out["reviewApplications"][0]["effect"], "needsEvidence")

    def test_cap_applies_only_when_all_passing_repositories_have_confirmed_evidence(self):
        d = b_data()
        ts = [target("backend.api.API-C1", "API-C1.password_response", r, r + "resp") for r in ("one", "two")]
        d["s5_targets"] = ts
        answers = {t["target_id"]: bound(t, dict(units=[dict(anchorFactId="fact-0")])) for t in ts}
        for count in (1, 2):
            out = apply(B, None, d, dict(list(answers.items())[:count]))
            v = out["variables"]["backend.api"]
            self.assertEqual(set(v["caps_by_repo"]), {"one"} if count == 1 else {"one", "two"})
            self.assertEqual(v["alt"]["B안(LLM 처음부터)"]["cap"], None if count == 1 else 2)
            self.assertEqual(out["variables"][ts[0]["var"]]["value"], None if count == 1 else 2)

    def test_sec4_owner_failure_exclusion_and_pending_share_the_current_denominator(self):
        p = SimpleNamespace(pid="P01", repos=[SimpleNamespace(key=r) for r in ("one", "two")])
        raw = {"one":dict(SEC4=dict(apis=[sec4_api(n) for n in (4, 12, 22)])),
               "two":dict(SEC4=dict(apis=[sec4_api(35), sec4_api(48, "num")]))}
        d = A.build(p, raw, {r.key:a_info() for r in p.repos}, [], {})
        answers = {}
        for t, kind, place, checked, shape, verdict in zip(d["s5_targets"], ("owned","owned","self"),
                ("path","body","none"), ("yes","no","no"), ("compare","password_only","none"),
                ("accept","fail","exempt")):
            answers[t["target_id"]] = bound(t, dict(kind=kind, target_in=place, owner_check=checked, shape=shape),
                                            verdict)
        out = apply(A, p, d, answers)
        v = out["variables"]["backend.login.SEC4"]
        self.assertEqual((v["sec4"]["keep"]["num"], v["sec4"]["keep"]["den"], v["sec4"]["keep"]["pending"]),
                         (2, 3, 1))
        self.assertEqual(v["by_repo"]["one"]["den"], 2)
        self.assertEqual(v["sec4"]["drop"]["den"], 2)
        self.assertEqual(v["value"], 2)
        self.assertEqual(len(out["reviewApplications"]), 3)
        self.assertNotIn("llm", v["state"])

    def test_supported_review_gate_remeasures_api_and_log_before_binding_their_units(self):
        from s2fixture import build_person, express_api
        with tempfile.TemporaryDirectory() as temp:
            commits = express_api(schedule=False, queue=False)
            files = commits[0][2]
            files["server.js"] = files["server.js"].replace("Item.find()", "Item.distinct('name')")
            home = Path(build_person(temp, [("api", commits)]))
            meta = json.loads((home / "index/P01/01-api.json").read_text())
            repo = L.Repo("P01", meta)
            p = SimpleNamespace(pid="P01", repos=[repo], login="tester")
            a, b = A.extract(p), B.extract(p)
            t, = [t for t in a["s5_targets"] if t["var"] == "backend.gate"]
            self.assertEqual(b["gate"]["passed"], [])
            out = apply(A, p, a, {t["target_id"]:bound(t, dict(units=[dict(anchorFactId="fact-0")]))})
            self.assertEqual(out["variables"]["backend.gate"]["value"], 1)
            self.assertEqual(out["variables"]["backend.was.WAS1"]["value"], 1)
            new_b = B.prepare_review_gate(p, b, out)
            self.assertEqual(new_b["gate"]["passed"], [repo.key])
            self.assertEqual(new_b["variables"]["backend.api.API1"]["by_repo"][repo.key], 60)
            self.assertEqual(b["gate"]["passed"], [])

    def test_unruled_pass_keeps_subordinate_variables_unknown(self):
        r = SimpleNamespace(key="one")
        p = SimpleNamespace(pid="P01", repos=[r])
        g = dict(template="gate_other_stack", files=[("app.py", 1, 60)],
                 rule_result=dict(other_fw=["Flask"], my_code_lines=60))
        d = A.build(p, {}, {"one":a_info(False, None)}, [(r, g)], {})
        t, = d["s5_targets"]
        out = apply(A, p, d, {t["target_id"]:bound(t, dict(units=[dict(anchorFactId="fact-0")]))})
        self.assertEqual(out["variables"]["backend.gate"]["value"], 1)
        self.assertTrue(out["variables"]["backend.gate"]["by_repo"]["one"]["pass_"])
        for v in ("backend.login", "backend.was"):
            self.assertIsNone(out["variables"][v]["value"])
            self.assertEqual(out["variables"][v]["reviewReasons"]["one"], "unsupported_stack")
        b = dict(variables={v:dict(value=0) for v in ("backend.api", "backend.log")},
                 gate=dict(passed=[]), stats={}, s5_targets=[])
        new_b = B.prepare_review_gate(p, b, out)
        for v in ("backend.api", "backend.log"):
            self.assertIsNone(new_b["variables"][v]["value"])
            self.assertEqual(new_b["variables"][v]["reviewReasons"]["one"], "unsupported_stack")

    def test_gate_candidate_with_direct_model_call_binds_fixed_function_and_authored_scope(self):
        from s2fixture import build_person, express_api
        import review_evidence
        import uuid
        with tempfile.TemporaryDirectory() as temp:
            commits = express_api(schedule=False, queue=False)
            files = commits[0][2]
            files["server.js"] = files["server.js"].replace("Item.find()", "Item.distinct('name')")
            home = Path(build_person(temp, [("gate", commits)]))
            repo = L.Repo("P01", json.loads((home / "index/P01/01-gate.json").read_text()))
            p = SimpleNamespace(pid="P01", repos=[repo], login="tester")
            d = A.extract(p)
            index = dict(jobId=str(uuid.uuid4()), memberId="a"*32, accountKey="b"*64,
                         analysisScope="full", repos={repo.key:dict(repoId=7, public=True)})
            item, = [i for i in review_evidence.observe(p, "backend_a", d, index)
                     if i["observedVariable"] == "backend.gate"]
            self.assertEqual(item["scope"], "common")
            kinds = {f["kind"]:f["id"] for f in item["facts"]}
            self.assertEqual(kinds.keys(), {"handler", "authored_backend", "db_access", "stack"})
            ids = list(kinds.values())
            semantic = dict(units=[dict(anchorFactId=kinds["handler"])])
            decision = dict(memberId=item["memberId"], jobId=item["jobId"], itemId=item["itemId"],
                            decisionId="decision", requestId=str(uuid.uuid4()), scope=item["scope"],
                            variableId=item["observedVariable"], optionId=item["optionId"], revision=1,
                            verdict="accept", semantic=semantic, selectedFactIds=ids, active=True,
                            matcher=review_evidence.make_matcher(item, ids, semantic))
            matched = review_evidence.bind([item], [decision])
            self.assertEqual(A.apply_reviews(p, d, matched)["variables"]["backend.gate"]["value"], 1)

    def test_direct_owner_route_has_an_authored_anchor_and_referenced_resource(self):
        from s2fixture import build_person, express_api
        import review_evidence
        import uuid
        with tempfile.TemporaryDirectory() as temp:
            commits = express_api(schedule=False, queue=False)
            files = commits[0][2]
            files["server.js"] = files["server.js"].replace("name: String", "name: String, ownerId: String")
            files["server.js"] += (
                "const jwt = require('jsonwebtoken');\n"
                "app.delete('/owned/:id', async (req, res) => {\n"
                "  req.user = jwt.verify(req.headers.authorization, process.env.AUTH_KEY);\n"
                "  const row = await Item.findById(req.params.id);\n"
                "  if (![row.ownerId].includes(req.user.id)) return res.sendStatus(403);\n"
                "  await row.deleteOne();\n"
                "  return res.sendStatus(204);\n});\n")
            home = Path(build_person(temp, [("ownership", commits)]))
            repo = L.Repo("P01", json.loads((home / "index/P01/01-ownership.json").read_text()))
            p = SimpleNamespace(pid="P01", repos=[repo], login="tester")
            d = A.extract(p)
            index = dict(jobId=str(uuid.uuid4()), memberId="a"*32, accountKey="b"*64,
                         analysisScope="full", repos={repo.key:dict(repoId=7, public=True)})
            items = [i for i in review_evidence.observe(p, "backend_a", d, index) if i["optionId"] == "sec4_api"]
            self.assertTrue(items, "실제 작성자 검사 후보가 있어야 한다")
            self.assertIn(items[0]["scope"], ("individual", "common"))
            self.assertEqual([f["kind"] for f in items[0]["facts"] if f["kind"] == "owner_api"], ["owner_api"])
            self.assertTrue(items[0]["context"]["references"])

    def test_log6_capped_candidates_do_not_become_a_confirmed_zero(self):
        d = b_data(("one",))
        t = target("backend.log.LOG6", "LOG6.cause_record", "one", "fix-unit")
        d["s5_targets"] = [t]
        d["variables"][t["var"]].update(value=None, state=None, omitted=1)
        a = bound(t, {}, "fail")
        out = apply(B, None, d, {t["target_id"]: a})
        self.assertIsNone(out["variables"][t["var"]]["value"])
        self.assertEqual(out["variables"][t["var"]]["s5"]["waiting"], 1)

    def test_review_cap_keeps_each_repositorys_source_and_clears_closed_candidates(self):
        d = b_data()
        cap = "backend.api.API-C1"
        ts = [target(cap, "API-C1.password_response", r, r + "-response") for r in ("one", "two")]
        d["variables"][cap]["by_repo"] = {r:"unclear" for r in ("one", "two")}
        d["s5_targets"] = ts
        accepted = {ts[0]["target_id"]:bound(ts[0], {"units":[{"anchorFactId":"fact-0"}]}),
                    ts[1]["target_id"]:bound(ts[1], {}, "fail", "auto")}
        out = apply(B, None, d, accepted)
        self.assertEqual(out["variables"][cap]["by_repo"], {"one":"admin", "two":"clear"})
        self.assertEqual(out["variables"][cap]["reviewSources"], {"one":["admin"], "two":["auto"]})
        self.assertIsNone(out["variables"][cap]["value"])

    def test_reviewed_exemption_does_not_score_the_other_pending_sec4_api_as_zero(self):
        p = SimpleNamespace(pid="P01", repos=[SimpleNamespace(key="one")])
        raw = {"one":dict(SEC4=dict(apis=[sec4_api(n) for n in (4, 12)]))}
        d = A.build(p, raw, {"one":a_info()}, [], {})
        t = d["s5_targets"][0]
        decision = bound(t, dict(kind="self", target_in="none", owner_check="no", shape="none"), "exempt")
        out = apply(A, p, d, {t["target_id"]:decision})
        sec = out["variables"]["backend.login.SEC4"]
        self.assertIsNone(sec["value"])
        self.assertEqual((sec["sec4"]["keep"]["den"], sec["sec4"]["keep"]["pending"]), (0, 1))
        self.assertEqual(out["variables"]["backend.login"]["max"], 7)

    def test_commented_model_definition_cannot_certify_a_real_database(self):
        import review_backend
        lines = ["const express = require('express')",
                 "/*", "const mongoose = require('mongoose')",
                 "const Item = mongoose.model('Item', new mongoose.Schema({ name: String }))", "*/",
                 "const app = express()", "const Item = { distinct: () => [] }"]
        lines += ["app.get('/items%d', async (req, res) => { const rows = await Item.distinct('name'); res.json(rows); });" % i
                  for i in range(55)]
        repo = SimpleNamespace(own_line_set=lambda p: set(range(1, len(lines) + 1)))
        ctx = dict(texts={"app.js":"\n".join(lines)}, file_fw={"app.js":["express"]},
                   routes=[dict(file="app.js", line=8, verb="GET", fw="express")])
        self.assertIsNone(review_backend.express_gate_proof(repo, ctx, [("app.js", 8, 9)]))

    def test_failing_the_last_visible_cap_keeps_unpublished_sites_pending_by_repo(self):
        d = b_data(("one",))
        for vid, oid, by_repo in (("backend.api.API-C1", "API-C1.password_response", "unclear"),
                                  ("backend.log.LOG-C1", "LOG-C1.secret_log", {"certain":0, "unclear":3})):
            with self.subTest(vid=vid):
                data = copy.deepcopy(d)
                t = target(vid, oid, "one", "visible")
                data["variables"][vid].update(by_repo={"one":by_repo}, omittedByRepo={"one":2})
                data["s5_targets"] = [t]
                out = apply(B, None, data, {t["target_id"]:bound(t, {}, "fail")})
                cap = out["variables"][vid]
                self.assertEqual(cap.get("s5", {}).get("waiting", 0), 2)
                self.assertFalse(out["stats"]["complete"])
                self.assertEqual(out["stats"]["s5_waiting"], 2)
                self.assertEqual(cap["by_repo"]["one"], "unclear" if vid.startswith("backend.api") else
                                 {"certain":0, "unclear":2})
                self.assertEqual(out["s5_targets"], [])

    def test_ratio_keeps_an_unpublished_unit_pending_after_last_review(self):
        data = api4_data(("one",))
        t = data["s5_targets"].pop()
        unit = data["variables"][t["var"]]["_units"][-1]
        unit["target"] = None
        answers = {v["target_id"]:bound(v, {"shape":"model"}, "fail") for v in data["s5_targets"]}
        out = apply(B, None, data, answers)
        self.assertEqual(out["variables"][t["var"]]["ratio"]["waiting"], 1)
        self.assertEqual(out["stats"]["s5_waiting"], 1)
        self.assertFalse(out["stats"]["complete"])

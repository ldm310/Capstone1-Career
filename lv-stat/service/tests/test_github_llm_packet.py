"""합성 관측을 사용해 실제 카탈로그와 선택한 로컬 단위를 검사한다."""
import json
import unittest

from test_github_llm_material import PacketFixture, digest


def answer(verdict, selected, semantic, need=()):
    return json.dumps(dict(verdict=verdict, selectedFactIds=selected, semantic=semantic, need=list(need)))


def units(key, **rest):
    return {key:[dict(anchorFactId="E1", **rest)]}


class PacketTests(PacketFixture):
    def test_each_category_uses_its_catalog_fields_and_local_unit(self):
        cases = [
            ("backend_a","backend.gate","gate_db",("handler","db_access","authored_backend","stack"),units("units")),
            ("backend_a","backend.login.SEC4","sec4_api",("owner_api",),
                dict(kind="self",target_in="none",owner_check="no",shape="none")),
            ("backend_b","backend.api.API4","API4.response_shape",("response",),dict(shape="fields")),
            ("backend_b","backend.api.API7","API7.external_call",("external_call","timeout","failure_handler"),
                dict(callType="external",timeout="yes",failureHandling="yes")),
            ("deploy","deploy.repos","deploy.step@1",("deployment","activation"),dict(**units("deployments"),kind="server")),
            ("de","dataeng.dags","de.dag_count",("dag",),units("dags")),
            ("de","dataeng.extras","de.extra_use",("active_use",),dict(technology="Kafka")),
            ("de","dataeng.py_sql","de.sql_use",("sql_use",),units("units")),
            ("db","database.tables","db.tables.unruled",("table",),units("tables")),
            ("db","database.depth","db.depth.unruled",("db_operation",),units("operations",criterion="index")),
            ("fe","api_calls","fe.api_url",("request",),units("routes",method="GET",path="/items")),
            ("fe","data_io","fe.data_io",("request","loading","error_ui"),units("requests")),
            ("fe","events","fe.events_file",("event",),units("events")),
            ("ai","integrations","ai.integration",("ai_call",),units("integrations",provider="OpenAI",kind="chat")),
            ("ai","techniques","ai.technique.prompt_chain",("technique",),units("techniques",technique="prompt_chain")),
            ("ai","features","ai.feature",("entrypoint","ai_call"),units("features")),
        ]
        for mod, var, option, kinds, semantic in cases:
            with self.subTest(option=option):
                role = {"deploy.step@1":"server","de.extra_use":"Kafka","db.depth.unruled":"index"}.get(option)
                data, target = self.candidate(mod, var, option, kinds, role=role)
                if option == "deploy.step@1":
                    target["review"]["references"] = [target["review"]["anchors"].pop()]
                if option == "de.extra_use":
                    target["rule_result"] = {"tech":"Kafka"}
                if option == "ai.integration":
                    target["review"]["pairs"] = {"unit1":["OpenAI","chat"]}
                if option == "ai.feature":
                    target["review"]["anchors"][0]["unitId"] = "ab12cd34"
                if option in ("fe.data_io", "fe.events_file"):
                    target["key"] = "local-group"
                    target["reviewUnits"] = {"unit"+str(i):dict(kind=k, key="local-group")
                                             for i,k in enumerate(kinds,1)}
                item = self.item(data, mod)
                packet = self.build(data, target, mod, item)
                selected = ["E"+str(i) for i in range(1,len(kinds)+1)]
                verdict = "exempt" if option == "sec4_api" else "accept"
                actual = packet.decode(answer(verdict, selected, semantic))
                self.assertEqual(actual["status"], "accepted")
                choice = actual["choice"]
                self.assertEqual((choice["verdict"],choice["source"],choice["optionId"]),(verdict,"llm",option))
                self.assertEqual(choice["localFactIds"], [f["id"] for f in item["facts"]])
                self.assertEqual(choice["localUnits"], item["localUnits"])
                for value in choice["semantic"].values():
                    if isinstance(value, list):
                        self.assertEqual(value[0]["anchorFactId"],item["facts"][0]["id"])
                self.assertFalse(packet.needs_more(actual))
                self.assertFalse(set(choice) & {"memberId","active","matcher","requestId"})

    def test_unknown_alias_duplicate_json_key_and_wrong_semantic_never_make_a_unit(self):
        from github_llm_client import GithubLLMError
        data, target = self.candidate()
        packet = self.build(data, target)
        for raw in [
            "raw private echo", "{}", '{"verdict":"accept","verdict":"needs_evidence","selectedFactIds":[],"semantic":{},"need":[]}',
            answer("accept", ["E99"], units("routes", method="GET", path="/items")),
            answer("accept", [], units("routes", method="GET", path="/items")),
            answer("accept", ["E1"], units("routes", method="POST", path="/items")),
            answer("accept", ["E1"], units("routes", method="GET", path="/invented")),
            answer("accept", ["E1"], {"routes":[]}), answer("accept", ["E1"], {}),
            answer("needs_evidence", [], {}, ["F99"]), answer("needs_evidence", [], {}, ["F1","F1"]),
            answer("accept", ["E1"], units("routes",method="GET",path="/items"),["F1"]),
        ]:
            with self.subTest(raw=raw), self.assertRaises(GithubLLMError) as caught:
                packet.decode(raw)
            self.assertNotIn("private echo", str(caught.exception))

    def test_need_is_limited_to_existing_alias_and_empty_unknown_terminates(self):
        data, target = self.candidate()
        packet = self.build(data, target)
        for need in ([], ["F1"]):
            result = packet.decode(answer("needs_evidence", [], {}, need))
            self.assertEqual((result["status"], result["choice"], result["need"]), ("needs_evidence", None, need))
            self.assertEqual(packet.needs_more(result), bool(need))

    def test_typed_semantics_must_agree_with_actual_per_unit_values(self):
        from github_llm_client import GithubLLMError
        for module, var, option, kind, role, semantic in [
            ("deploy","deploy.repos","deploy.step@1","deployment","server",dict(**units("deployments"),kind="cloud")),
            ("de","dataeng.extras","de.extra_use","active_use","Kafka",dict(technology="Spark")),
            ("db","database.depth","db.depth.unruled","db_operation","index",units("operations",criterion="table_design")),
            ("ai","integrations","ai.integration","ai_call","ai_call",units("integrations",provider="Gemini",kind="chat")),
            ("backend_b","backend.api.API4","API4.response_shape","response","response",dict(shape="no_db")),
        ]:
            with self.subTest(option=option):
                kinds = (kind,"activation") if module == "deploy" else (kind,)
                data, target = self.candidate(module,var,option,kinds,role=role)
                if module == "deploy":
                    target["review"]["references"] = [target["review"]["anchors"].pop()]
                target["review"]["pairs"] = {"unit1":["OpenAI","chat"]}
                target["rule_result"] = {"tech":"Kafka"}
                packet = self.build(data, target, module)
                with self.assertRaises(GithubLLMError):
                    packet.decode(answer("accept",["E"+str(i+1) for i in range(len(kinds))],semantic))

    def test_baas_operation_and_collection_must_match_observed_request(self):
        from github_llm_client import GithubLLMError
        data, target = self.candidate()
        values = ["supabase","items","select"]
        import hashlib
        target["reviewUnits"]["unit1"].update(form="baas",semanticDigest=digest(values),
                    key=hashlib.sha256("|".join(["local",*values]).encode()).hexdigest()[:12])
        target["review"]["anchors"][0]["baasOperation"] = "select"
        packet = self.build(data,target)
        for name, op in [("items","select"),("invented","select"),("items","insert")]:
            raw = answer("accept",["E1"],units("baas",sdk="supabase",collection=name,operation=op))
            if (name, op) == ("items","select"):
                self.assertEqual(packet.decode(raw)["choice"]["semantic"]["baas"][0]["operation"], "select")
            else:
                with self.assertRaises(GithubLLMError):
                    packet.decode(raw)

    def test_unpinned_pr_and_commits_cannot_be_converted_to_one(self):
        from github_llm_client import GithubLLMError
        data,target = self.candidate("ai","verified_prs","ai.pr",("pull_request","ai_activity","merged_commit"))
        target["rule_result"] = dict(pr=1, merged=True)
        target["material"]["commits"] = [self.file["commit"]]
        with self.assertRaises(GithubLLMError):
            self.build(data, target, "ai")

    def test_context_binds_source_prompt_identity_and_template_for_same_number(self):
        data,target = self.candidate()
        a = self.build(data,target)
        other, t = self.candidate("db","database.tables","db.tables.unruled",("table",))
        b = self.build(other,t,"db")
        self.assertNotEqual(a.context_key,b.context_key)
        self.assertRegex(a.context_key,r"^[a-f0-9]{64}$")
        schema = a.request.kwargs["output_config"]["format"]["schema"]
        self.assertIn("E1",json.dumps(schema))
        self.assertNotIn("technique",json.dumps(schema))
        self.assertEqual(schema["additionalProperties"],False)

    def test_request_does_not_publish_dynamic_method_names_from_metadata(self):
        data, target = self.candidate()
        target["review"]["anchors"][0]["baasOperation"] = "SyntheticPrivateMarker"
        packet = self.build(data,target)
        self.assertNotIn("SyntheticPrivateMarker", str(packet.request.kwargs))

    def test_later_mutation_cannot_rebind_an_already_built_question(self):
        import hashlib
        from github_llm_client import GithubLLMError
        data, target = self.candidate()
        packet = self.build(data,target)
        values = ["POST","/changed"]
        target["reviewUnits"]["unit1"].update(semanticDigest=digest(values),
                        key=hashlib.sha256("|".join(["local",*values]).encode()).hexdigest()[:12])
        with self.assertRaises(GithubLLMError):
            packet.decode(answer("accept",["E1"],units("routes", method="POST", path="/changed")))

    def test_criteria_for_backend_shape_include_the_measured_difference(self):
        data,target = self.candidate("backend_b","backend.api.API4","API4.response_shape",("response",))
        packet = self.build(data,target,"backend_b")
        prompt = packet.request.kwargs["messages"][0]["content"]
        self.assertIn("DB 모델", prompt)
        self.assertIn("응답", prompt)

    def test_frontend_question_includes_baas_under_current_api_definition(self):
        data,target = self.candidate()
        prompt = self.build(data,target).request.kwargs["messages"][0]["content"]
        self.assertIn("BaaS",prompt)
        self.assertIn("외부 REST",prompt)

    def test_real_extractor_routes_and_baas_stay_bound_after_file_and_fact_aliasing(self):
        import hashlib
        from pathlib import Path
        from types import SimpleNamespace
        from github_llm_packet import build_packet
        import review_evidence
        from s2fixture import OWN, build_person, out_json, run_s2
        from s2lib import Repo
        from test_review_frontend import BAAS, ROUTE

        home = Path(build_person(str(self.home), [("sample", [(OWN, "synthetic", {
            "package.json":'{"dependencies":{"react":"18"}}', "web/Select.js":ROUTE, "web/Service.astro":BAAS,
            "web/Remote.js":"const address = ['https://example.invalid/synthetic-route?view=synthetic-query'][0];\nfetch(address);\n",
            "web/Remote.astro":"<script>\nfetch('https://example.invalid/synthetic-route?hide=synthetic-query');\n"
                               "fetch('https://example.invalid/anonymized-route');\n</script>\n"
        }, "2026-01-01")])]))
        people = json.loads((home/"people.json").read_text())
        meta, = people[0]["repos"]
        meta["repoId"] = 12
        (home/"people.json").write_text(json.dumps(people))
        repo = Repo("P01", json.loads((home/"index/P01/01-sample.json").read_text()))
        person = SimpleNamespace(pid="P01",login="tester",repos=[repo])
        index = dict(self.index,accountKey=hashlib.sha256(b"tester").hexdigest(),repos={repo.key:dict(repoId=12,public=True)})
        (home/"review-snapshot.json").write_text(json.dumps(index))
        run_s2(str(home),"cat_fe.py")
        data = out_json(str(home),"vars-fe.json")
        items = review_evidence.observe(person,"fe",data,index)
        for path, option, value in [("web/Select.js","fe.api_url",units("routes",method="GET",path="/api/items")),
                          ("web/Service.astro","fe.api_file",units("baas",sdk="supabase",collection="notes",operation="select"))]:
            with self.subTest(option=option):
                item, = [it for it in items if it["optionId"] == option and any(r["path"] == path for r in it["sourceRefs"])]
                target, = [t for t in data["s5_targets"] if t["target_id"] == item["targetId"]]
                packet = build_packet(home,person,"fe",data,item,target)
                choice = packet.decode(answer("accept",["E1"],value))["choice"]
                self.assertEqual(choice["localUnits"],item["localUnits"])

        # URL 전체가 가려져도 고정한 실제 요청 단위의 경로를 해당 사실의 별칭으로 고를 수 있다.
        from github_llm_client import GithubLLMError
        for path, expected in [("web/Remote.js", ["/synthetic-route"]),
                               ("web/Remote.astro", ["/synthetic-route","/anonymized-route"])]:
            with self.subTest(path=path):
                item, = [it for it in items if it["optionId"] in ("fe.api_url","fe.api_file")
                         and any(r["path"] == path for r in it["sourceRefs"])]
                target, = [t for t in data["s5_targets"] if t["target_id"] == item["targetId"]]
                packet = build_packet(home,person,"fe",data,item,target)
                wire = json.dumps(packet.request.kwargs)
                for hidden in ["example.invalid","synthetic-query",*expected]:
                    self.assertNotIn(hidden,wire)
                sent = json.loads(packet.request.kwargs["messages"][0]["content"])
                aliases = {a:f.get("pathAlias") for a,f in sent["facts"].items() if f["kind"] == "request"}
                self.assertEqual(len(set(aliases.values())),len(expected))
                self.assertTrue(all(aliases.values()), "실제로 보낸 사실마다 경로 별칭 필요")
                routes = [dict(anchorFactId=a, path=p, method="GET") for a,p in aliases.items()]
                choice = packet.decode(answer("accept",list(aliases),{"routes":routes}))["choice"]
                self.assertCountEqual([r["path"] for r in choice["semantic"]["routes"]],expected)
                routes[0]["path"] = routes[-1]["path"] if len(routes)>1 else "invented"
                with self.assertRaises(GithubLLMError):
                    packet.decode(answer("accept",list(aliases),{"routes":routes}))

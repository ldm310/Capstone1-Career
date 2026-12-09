"""합성 레포에서 수집한 배포·DAG·테이블 단위와 관리자 판정을 같은 집계까지 연결한다."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from s2fixture import COPY, OWN, OTHER, build_person

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
sys.path.insert(0, str(SERVICE / "s2"))
import review_evidence

WORKFLOW = """on: push
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: bash release.sh
"""
SCRIPT = "rsync -a dist/ fixture:/srv/app/\n"
DAGS = """from airflow import DAG
NAMES = (
    'fixture_daily',
    'fixture_weekly',
)
for name in NAMES:
    globals()[name] = DAG(dag_id=name)
"""
TABLE = """from peewee import Model, IntegerField
class Record(Model):
    value = IntegerField()
    class Meta:
        table_name = 'fixture_records'
"""


class OtherReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        with patch.dict(os.environ, LV_S2_HOME=tmp.name, LV_GITHUB_OFFLINE="1"):
            import cat_db
            import cat_de
            import cat_prog_deploy
            import s2lib
        cls.modules = dict(de=cat_de, db=cat_db, deploy=cat_prog_deploy, prog=cat_prog_deploy)
        files = {".github/workflows/publish.yml":WORKFLOW, "release.sh":SCRIPT,
                 "dags/flows.py":DAGS, "models.py":TABLE}
        home = Path(build_person(tmp.name, [
            ("units", [(OWN, "synthetic", files, "2026-01-01"),
                       (OWN, "synthetic change", {"more.py":"value = 1\n"}, "2026-01-05")]),
            ("copy", (COPY, "units")),
            ("pending", [(OTHER, "synthetic source", {"release.sh":SCRIPT}, "2026-02-01"),
                         (OWN, "synthetic context", {".github/workflows/publish.yml":WORKFLOW,
                              "models.py":"from peewee import Model\n",
                              "dags/flows.py":DAGS.replace("for name in NAMES:", "for name in discover():")},
                          "2026-02-05")]),
        ]))
        repos = [s2lib.Repo("P01", json.loads(p.read_text())) for p in sorted((home/"index/P01").glob("0*.json"))]
        cls.person = SimpleNamespace(pid="P01", login="tester", repos=repos)
        cls.index = dict(memberId="a"*32, accountKey="b"*64, jobId=str(uuid.uuid4()), analysisScope="full",
                         repos={r.key:dict(repoId=n, public=True) for n,r in enumerate(repos, 1)})
        cls.data = cls.modules["deploy"].extract(cls.person)
        for key in ("de", "db"):
            cls.data[key] = cls.modules[key].extract(cls.person)
        for data in cls.data.values():
            data["s5_targets"] = [t for t in data["s5_targets"] if t["trace"] != "no_trace"]

    def bind(self, key, option, anchor_kind, field, extra=None, unit_extra=None, repos=None):
        data = self.data[key]
        rows = review_evidence.observe(self.person, key, data, self.index)
        found = [it for it in rows if it["optionId"] == option and it["scope"] != "unavailable"]
        self.assertTrue(found, "실제 추출기의 선택 가능한 S5 근거")
        decisions = []
        for it in found:
            local = it["localUnits"]
            self.assertTrue(local)
            if repos and local[0]["repo"] not in repos:
                continue
            anchors = [f["id"] for f in it["facts"] if f["kind"] == anchor_kind]
            selected = anchors + [f["id"] for f in it["facts"] if f["kind"] in ("activation", "db_write")]
            semantic = dict(extra or {})
            if field is not None:
                semantic[field] = [dict(anchorFactId=a, **(unit_extra or {})) for a in anchors]
            decisions.append(dict(scope=it["scope"], optionId=option, variableId=it["observedVariable"],
                 memberId=it["memberId"], requestId=str(uuid.uuid4()), decisionId="rule-"+str(len(decisions)),
                 revision=1, active=True, verdict="accept", selectedFactIds=selected, semantic=semantic,
                 matcher=review_evidence.make_matcher(it, selected, semantic)))
        accepted = review_evidence.bind(rows, decisions)
        self.assertTrue(accepted, "현재 개인 단위로 재결속")
        return accepted

    def apply(self, key, accepted, data=None):
        self.assertTrue(hasattr(self.modules[key], "apply_reviews"), "관리자 판정 전용 집계기")
        return self.modules[key].apply_reviews(self.person, data or self.data[key], accepted)

    def test_deployment_needs_an_authored_transfer_and_active_workflow(self):
        accepted = self.bind("deploy","deploy.step@1","deployment","deployments",{"kind":"server"},
                             repos={"01-units"})
        result = self.apply("deploy", accepted)
        self.assertEqual(result["variables"]["deploy.repos"]["value"], 1)
        self.assertEqual(result["variables"]["deploy.period"]["by_repo"], {"01-units":5})
        self.assertEqual(result["variables"]["deploy.period"]["value"], 5)
        self.assertTrue(all(a["effect"] == "applied" for a in result["reviewApplications"]))
        self.assertEqual({t["repo"] for t in result["s5_targets"]}, {"03-pending"})
        self.assertFalse(result["complete"])

    def test_missing_workflow_date_does_not_generate_a_measured_period(self):
        accepted = self.bind("deploy","deploy.step@1","deployment","deployments",{"kind":"server"},
                             repos={"01-units"})
        data = copy.deepcopy(self.data["deploy"])
        for rec in data["stats"]["repos"].values():
            rec["wf_first"] = None
        result = self.apply("deploy", accepted, data)
        self.assertEqual(result["variables"]["deploy.repos"]["value"], 1)
        self.assertIsNone(result["variables"]["deploy.period"]["value"])
        self.assertEqual(result["variables"]["deploy.period"]["by_repo"], {})

    def test_real_dag_ids_deduplicate_and_update_airflow_record(self):
        accepted = self.bind("de", "de.dag_count", "dag", "dags", repos={"01-units"})
        result = self.apply("de", accepted)
        dags = result["variables"]["dataeng.dags"]
        self.assertEqual(dags["value"], 2)
        self.assertEqual(sum(dags["by_repo"].values()), 2)
        self.assertEqual(result["stats"]["tech_records"]["Airflow"]["T"], True)
        self.assertTrue(any(t["repo"]=="03-pending" for t in result["s5_targets"]))
        self.assertEqual(result["variables"]["dataeng.period"], self.data["de"]["variables"]["dataeng.period"])

    def test_project_table_identity_and_criterion_must_come_from_the_selected_site(self):
        tables = self.bind("db", "db.tables.unruled", "table", "tables", repos={"01-units"})
        stages = self.bind("db", "db.depth.unruled", "db_operation", "operations",
                           unit_extra={"criterion":"table_design"}, repos={"01-units"})
        result = self.apply("db", {**tables, **stages})
        v = result["variables"]
        self.assertEqual(v["database.tables"]["value"], 1)
        self.assertEqual(sum(v["database.tables"]["by_repo"].values()), 1)
        self.assertEqual(v["database.depth"]["value"], 2)
        self.assertEqual(v["database.depth"]["by_repo"]["01-units"], 2)
        self.assertFalse(result["complete"])
        for rule in stages.values():
            rule["semantic"]["operations"][0]["criterion"] = "transaction"
        wrong = self.apply("db", stages)
        self.assertIsNone(wrong["variables"]["database.depth"]["value"])
        self.assertTrue(all(a["effect"] == "needsEvidence" for a in wrong["reviewApplications"]))

    def test_empty_or_cross_repository_units_never_create_dags_or_tables(self):
        for key, option, kind, field, var in [("de","de.dag_count","dag","dags","dataeng.dags"),
                ("db","db.tables.unruled","table","tables","database.tables")]:
            good = self.bind(key, option, kind, field, repos={"01-units"})
            for damage in ("empty", "other"):
                accepted = copy.deepcopy(good)
                for decision in accepted.values():
                    if damage == "empty":
                        decision["semantic"][field] = []
                    else:
                        decision["localUnits"][0]["repo"] = "03-pending"
                with self.subTest(key=key, damage=damage):
                    result = self.apply(key, accepted)
                    self.assertIsNone(result["variables"][var]["value"])
                    self.assertTrue(all(a["effect"] == "needsEvidence" for a in result["reviewApplications"]))

    def test_language_missing_record_remains_unknown_and_requires_recollection(self):
        data = {"category":"prog","s5_targets":[],"variables":{
            "prog.period:Python":{"value":None,"dates_by_repo":{}},
            "prog.commits:Python":{"value":3,"by_repo":{"01-units":3}}},"stats":{}}
        result = self.apply("prog", {}, data)
        self.assertEqual(result["variables"], data["variables"])
        self.assertIn("prog.period:Python", result["stats"]["reviewNeedsRecollection"])
        self.assertEqual(result["reviewApplications"], [])


    def isolated(self, key, files, extra=(), later=()):
        import s2lib
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(build_person(tmp.name, [("case", [(OWN, "synthetic tests", files, "2026-01-01"), *later]), *extra]))
        repos = [s2lib.Repo("P01", json.loads(p.read_text())) for p in sorted((home/"index/P01").glob("0*.json"))]
        self.person = SimpleNamespace(pid="P01", login="tester", repos=repos)
        self.index = dict(self.index, jobId=str(uuid.uuid4()), repos={r.key:dict(repoId=n, public=True) for n, r in enumerate(repos, 1)})
        data = self.modules[key].extract(self.person)
        if key == "deploy":
            data = data[key]
        data["s5_targets"] = [t for t in data["s5_targets"] if t["trace"] != "no_trace"]
        self.data = {key:data}

    def test_script_and_activation_on_disjoint_commits_cannot_prove_deployment(self):
        import s2_index
        import s2lib
        wf = ".github/workflows/publish.yml"
        self.isolated("deploy", {wf:WORKFLOW}, later=[(OWN, "replace workflow", {wf:None, "release.sh":SCRIPT}, "2026-01-02")])
        repo, = self.person.repos
        old = min(repo.commits, key=lambda c:c["date"])["sha"]
        refs = repo.refs + [dict(ref="refs/remotes/origin/develop", name="develop", sha=old)]
        files = s2_index.snapshot(repo.dir, refs)
        for f in files:
            f["my_ranges"], f["lines"] = s2_index.blame(repo.dir, f, {c["sha"] for c in repo.commits})
            f["my_lines"] = sum(b-a+1 for a,b in f["my_ranges"])
        self.person.repos = [s2lib.Repo("P01", dict(repo.meta, refs=refs, files=files))]
        data = self.modules["deploy"].extract(self.person)["deploy"]
        items = review_evidence.observe(self.person, "deploy", data, self.index)
        self.assertEqual([(i["optionId"], i["scope"]) for i in items], [("deploy.step@1", "unavailable")])

    def test_an_authored_diagnostic_command_confirms_zero_without_closing_other_pending_candidates(self):
        self.isolated("deploy", {".github/workflows/publish.yml":WORKFLOW, "release.sh":"ssh fixture uptime\n"})
        data = self.data["deploy"]
        item, = review_evidence.observe(self.person, "deploy", data, self.index)
        f, = [f["id"] for f in item["facts"] if f["kind"] == "counterexample"]
        decision = dict(memberId=item["memberId"], scope=item["scope"], revision=2, decisionId="failed",
                        requestId=str(uuid.uuid4()), active=True, variableId="deploy.repos", optionId=item["optionId"],
                        verdict="fail", semantic={}, selectedFactIds=[f], matcher=review_evidence.make_matcher(item,[f],{}))
        accepted = review_evidence.bind([item],[decision])
        self.assertTrue(accepted)
        result = self.apply("deploy", accepted)
        self.assertEqual(result["variables"]["deploy.repos"]["value"], 0)
        self.assertTrue(result["complete"])
        self.assertEqual(result["reviewApplications"][0]["effect"], "applied")
        data = copy.deepcopy(data)
        data["stats"]["reviewOmittedByRepo"]["deploy.repos"] = {"01-case": 1}
        result = self.apply("deploy", accepted, data)
        self.assertIsNone(result["variables"]["deploy.repos"]["value"])
        self.assertFalse(result["complete"])

    def test_partial_selection_only_counts_the_selected_dag_and_keeps_the_candidate(self):
        self.isolated("de", {"dags/flows.py":DAGS})
        accepted = self.bind("de","de.dag_count","dag","dags")
        for d in accepted.values():
            row = d["semantic"]["dags"][0]
            d["semantic"]["dags"] = [row]
            d["localFactIds"] = [row["anchorFactId"]]
            d["localUnits"] = [u for u in d["localUnits"] if u["factId"] == row["anchorFactId"]]
        result = self.apply("de", accepted)
        self.assertEqual(result["variables"]["dataeng.dags"]["value"], 1)
        self.assertEqual(result["variables"]["dataeng.dags"]["waiting_n"], 1)

    def test_extra_tech_use_and_sql_call_update_their_own_variables(self):
        self.isolated("de", {"dags/stream.py":
             "from kafka import KafkaProducer\np = KafkaProducer()\ngetattr(p, 'send')('events', b'x')\n",
             "dags/query.py":"import sqlite3\nconn = sqlite3.connect(':memory:')\n"
                             "stmt = 'SELECT name FROM records'\ngetattr(conn, 'execute')(stmt)\n"})
        kafka = self.bind("de", "de.extra_use", "active_use", None, {"technology":"Kafka"})
        sql = self.bind("de", "de.sql_use", "sql_use", "units")
        result = self.apply("de", {**kafka, **sql})
        self.assertEqual(result["variables"]["dataeng.extras"]["by_repo"]["01-case"], ["Kafka"])
        self.assertTrue(result["stats"]["tech_records"]["Kafka"]["T"])
        self.assertEqual(result["variables"]["dataeng.py_sql"]["by_repo"]["01-case"], {"python":True, "sql":True})
        self.assertTrue(result["variables"]["dataeng.py_sql"]["value"])

    def test_db_transaction_requires_its_own_manager_write_and_tuning_requires_scope(self):
        self.isolated("db", {"write.ts":"""import { DataSource } from 'typeorm';
const source = new DataSource({type: 'sqlite', database: 'records.sqlite'});
await source.initialize();
await source.transaction(async (manager) => {
  const tx = manager;
  await tx.query('DELETE FROM records');
});
""", "lookup.ts":"import { PrismaClient } from '@prisma/client';\nconst db = new PrismaClient();\nawait db.record.findMany();\n"})
        accepted = self.bind("db", "db.tx.ambiguous", "transaction", "units")
        result = self.apply("db", accepted)
        self.assertEqual(result["variables"]["database.depth"]["value"], 4)
        self.assertIn("db.tuning.prisma_list", [t["template"] for t in result["s5_targets"]])
        items = review_evidence.observe(self.person, "db", self.data["db"], self.index)
        self.assertEqual([i["scope"] for i in items if i["optionId"]=="db.tuning.prisma_list"], ["unavailable"])

    def test_db_extra_needs_an_active_use_and_updates_posting_technology(self):
        self.isolated("db", {"requirements.txt":"redis\n", "use.py":
            "import redis\ncache = getattr(redis, 'Redis')()\ncache.get('record')\n"})
        accepted = self.bind("db", "db.extras.trace", "active_use", "units")
        result = self.apply("db", accepted)
        self.assertEqual(result["variables"]["database.extras"]["value"], 1)
        self.assertEqual(result["variables"]["database.extras"]["by_repo"]["01-case"], ["Redis"])
        self.assertIn("Redis", result["variables"]["database.posting_db"]["by_repo"]["01-case"])

    def test_legacy_language_with_only_person_totals_needs_recollection_for_subset(self):
        data = {"category":"prog", "s5_targets":[], "variables":{
            "prog.period:Python":{"value":5}, "prog.commits:Python":{"value":2}}, "stats":{}}
        result = self.apply("prog", {}, data)
        self.assertEqual(result["variables"]["prog.period:Python"]["value"], 5)
        self.assertEqual(set(result["stats"]["reviewNeedsRecollection"]),
                         {"prog.period:Python","prog.commits:Python","prog.lines:Python"})


class LanguageRecollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        with patch.dict(os.environ, LV_S2_HOME=tmp.name, LV_GITHUB_OFFLINE="1"):
            import cat_prog_deploy
        cls.module = cat_prog_deploy

    def result(self, variables, stats):
        original = dict(category="prog", s5_targets=[], complete=True, variables=variables, stats=stats)
        result = self.module.apply_reviews(None, original, {})
        self.assertEqual(result["variables"], variables)
        return result["stats"]["reviewNeedsRecollection"]

    def test_remaining_language_records_identify_missing_measurements(self):
        expected = {f"prog.{measure}:{lang}" for measure in ("commits", "lines", "period")
                    for lang in ("Python", "Kotlin", "Rust")}
        stats = {"languages":{"Python":{"commits":2}}, "scope_table":{"C":{"Rust":{"commits":1}}, "A":{"Shell":{}}}}
        actual = self.result({"prog.related_code:Kotlin":{"value":True}}, stats)
        self.assertEqual(set(actual), expected)

    def test_positive_totals_require_usable_per_repository_values(self):
        variables = {
            "prog.commits:Python":{"value":2,"by_repo":{"alpha":0}},
            "prog.lines:Python":{"value":7,"by_repo":{"alpha":3}},
            "prog.period:Python":{"value":5,"dates_by_repo":{"alpha":[]}},
        }
        self.assertEqual(set(self.result(variables, {})), set(variables))
        variables["prog.commits:Python"]["by_repo"] = {"alpha":1, "beta":1}
        variables["prog.lines:Python"]["by_repo"] = {"alpha":3, "beta":4}
        variables["prog.period:Python"]["dates_by_repo"] = {"alpha":["2026-01-01"], "beta":["invalid"]}
        self.assertEqual(self.result(variables, {}), ["prog.period:Python"])
        variables["prog.period:Python"]["dates_by_repo"]["beta"] = ["2026-01-05"]
        self.assertEqual(self.result(variables, {}), [])


if __name__ == "__main__":
    unittest.main()

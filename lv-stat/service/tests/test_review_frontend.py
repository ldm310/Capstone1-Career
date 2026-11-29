"""합성 공개 소스의 실제 F 추출 → 고정 관측 → 선택 재결속 → 전체/레포별 계산."""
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

from s2fixture import OTHER, OWN, build_person, out_json, run_s2

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE / "s2")]
import review_evidence as evidence


def setUpModule():
    global fe, s2lib, subset
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    with patch.dict(os.environ, LV_S2_HOME=tmp.name, LV_GITHUB_OFFLINE="1"):
        import cat_fe as fe
        import s2lib
        import subset


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


ASTRO = """<script>
function choose() { document.title = 'chosen'; }
document.addEventListener('click', choose);
document.addEventListener('keydown', choose);
document.addEventListener('input', () => { document.title = 'typed'; });
fetch('/api/items');
fetch('/api/tasks', { method: 'POST' });
</script>
"""
FLOW = """export async function Reload() {
    const loading = document.getElementById('busy');
    loading.hidden = false;
    try {
        await fetch('/api/items');
    } catch (error) {
        window.alert('Try again');
    }
}
document.addEventListener('click', Reload);
"""
BAAS = """<script>
import { createClient } from '@supabase/supabase-js';
const client = createClient(location.origin, publicCredential);
client.from('notes').select();
</script>
"""
ROUTE = "const url = ['/api/items'][0];\nfetch(url);\n"


class FrontendReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        files = {"package.json": '{"dependencies":{"react":"18"}}\n',
                 "web/Select.js": ROUTE, "web/Screen.astro": ASTRO, "web/Service.astro": BAAS,
                 "web/Flow.js": FLOW,
                 "app/package.json": '{"dependencies":{"react-native":"1"}}\n',
                 "app/Main.jsx": "import React from 'react-native';\nfetch('/api/tasks', {method:'POST'});\n"}
        files.update({
            "web/Public.astro": "<script>\nfetch('https://weather.example.invalid/forecast?days=7');\n</script>\n",
            "web/Static.astro": "<script>\nfetch('/data.json');\n</script>\n",
            "web/Case.astro": "<script>\nfetch('/case', { Method: 'POST' });\n</script>\n",
            "web/Mixed.astro": "<script>\nfetch('/mine');\nfetch('/theirs');\n</script>\n",
            "web/Store.astro": """<script>
import { getFirestore, collection, getDocs } from 'firebase/firestore';
const db = getFirestore();
getDocs(collection(db, 'books'));
</script>
""",
            "web/Unrelated.js": FLOW.replace("await fetch('/api/items');", "await fetch('/first');\n        await fetch('/second');"),
        })
        commits = [(OWN, "synthetic", files, "2026-01-01"),
                   (OTHER, "synthetic author", {"web/Mixed.astro":files["web/Mixed.astro"].replace("theirs", "changed")}, "2026-01-02")]
        home = Path(build_person(temporary.name, [("sample", commits)]))
        run_s2(str(home), "cat_fe.py")
        cls.original = out_json(str(home), "vars-fe.json")
        cls.person = SimpleNamespace(pid="P01", login="tester", repos=[s2lib.Repo("P01", json.loads((home / "index/P01/01-sample.json").read_text()))])
        cls.repo = cls.person.repos[0].key
        cls.index = dict(memberId="a"*32, jobId=str(uuid.uuid4()), analysisScope="full",
                         accountKey="b"*64, repos={cls.repo:dict(repoId=71, public=True)})
        cls.items = evidence.observe(cls.person, "fe", cls.original, cls.index)

    def item(self, option, path):
        candidates = [row for row in self.items if row["optionId"] == option
                      and any(s["path"] == path for s in row["sourceRefs"])]
        self.assertEqual(len(candidates), 1, f"{option}에서 {path}의 실제 고정 줄 필요")
        self.assertIn(candidates[0]["scope"], ("individual", "common"))
        return candidates[0]

    def facts(self, item, kind, lines=None):
        starts = {s["id"]:s["start"] for s in item["sourceRefs"]}
        return [f["id"] for f in item["facts"] if f["kind"] == kind and
                (lines is None or starts[f["sourceRefIds"][0]] in lines)]

    def decision(self, item, ids, semantic, verdict="accept", member=None):
        self.assertTrue(ids)
        return dict(memberId=member or item["memberId"], jobId=item["jobId"], itemId=item["itemId"],
                    scope=item["scope"], variableId=item["observedVariable"], optionId=item["optionId"],
                    selectedFactIds=ids, semantic=semantic, verdict=verdict,
                    requestId=str(uuid.uuid4()), decisionId="decision-synthetic", revision=2, active=True,
                    matcher=evidence.make_matcher(item, ids, semantic))

    def apply(self, item, ids, semantic, member=None):
        dec = self.decision(item, ids, semantic, member=member)
        accepted = evidence.bind(self.items, [dec])
        self.assertIn(item["targetId"], accepted)
        self.assertTrue(hasattr(fe, "apply_reviews"), "F의 검토 판정 집계 진입점 필요")
        return fe.apply_reviews(self.person, self.original, accepted)

    def test_static_request_reuses_existing_project_key_and_rejects_a_different_route(self):
        item = self.item("fe.api_url", "web/Select.js")
        ids = self.facts(item, "request")
        route = dict(anchorFactId=ids[0], method="GET", path="/api/items")
        fin = self.apply(item, ids, {"routes":[route]}, member="c"*32)
        base = self.original["variables"]["api_calls"]["value"]
        self.assertEqual(fin["variables"]["api_calls"]["value"], base)
        self.assertEqual(fin["reviewApplications"], [dict(targetId=item["targetId"], decisionId="decision-synthetic",
                             revision=2, source="auto", effect="applied")])
        self.assertNotIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])
        for bad in (dict(route, method="POST"), dict(route, path="/invented")):
            with self.subTest(bad=bad):
                wrong = self.apply(item, ids, {"routes":[bad]})
                self.assertEqual(wrong["reviewApplications"][0]["effect"], "needsEvidence")
                self.assertEqual(wrong["variables"]["api_calls"]["value"], base)

    def test_partial_file_and_mobile_union(self):
        item = self.item("fe.api_file", "web/Screen.astro")
        ids = self.facts(item, "request", {7})
        fin = self.apply(item, ids, {"routes":[dict(anchorFactId=ids[0], method="POST", path="/api/tasks")]})
        api = fin["variables"]["api_calls"]
        key = digest(self.repo + "|POST|/api/tasks")
        self.assertIn(key, api["keys_by_repo"][self.repo])
        self.assertIn(key, api["mobile_keys_by_repo"][self.repo])
        self.assertEqual(api["value"], self.original["variables"]["api_calls"]["value"])
        self.assertEqual(api["by_repo"][self.repo], len(api["keys_by_repo"][self.repo]))
        self.assertIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])
        self.assertTrue(subset.held({"fe":fin}, "fe", "api_calls", {self.repo}))
        self.assertEqual(fin["stats"]["mobile"]["api_keys_app_only"], 0)
        self.assertEqual(fin["reviewApplications"][0]["effect"], "applied")

    def test_events_named_dedup_and_inline_sites(self):
        item = self.item("fe.events_file", "web/Screen.astro")
        ids = self.facts(item, "event")
        self.assertGreaterEqual(len(ids), 2)
        fin = self.apply(item, ids, {"events":[dict(anchorFactId=i) for i in ids]})
        events = fin["variables"]["events"]
        raw = self.original["variables"]["events"]
        self.assertEqual(events["value"], raw["value"] + 2)
        self.assertEqual(events["by_repo"][self.repo], raw["by_repo"][self.repo] + 2)
        self.assertNotIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])

    def test_data_io_requires_loading_and_visible_error_for_its_own_request(self):
        item = self.item("fe.data_io", "web/Flow.js")
        request, = self.facts(item, "request")
        loading, = self.facts(item, "loading")
        error, = self.facts(item, "error_ui")
        semantic = {"requests":[dict(anchorFactId=request)]}
        self.assertEqual(evidence.bind(self.items, [self.decision(item, [request, error], semantic)]), {})
        fin = self.apply(item, [request, loading, error], semantic)
        dio = fin["variables"]["data_io"]
        self.assertEqual(dio["value"], 1)
        self.assertEqual(dio["keys_by_repo"], {self.repo:[digest(self.repo + "|GET|/api/items")]})
        self.assertEqual(dio["by_repo"], {self.repo:1})

    def test_baas_uses_observed_sdk_target_operation_key(self):
        item = self.item("fe.api_file", "web/Service.astro")
        ids = self.facts(item, "request")
        unit = dict(anchorFactId=ids[0], sdk="supabase", collection="notes", operation="select")
        fin = self.apply(item, ids, {"baas":[unit]})
        api = fin["variables"]["api_calls"]
        self.assertIn(digest(self.repo + "|supabase|notes|select"), api["keys_by_repo"][self.repo])
        self.assertEqual(api["value"], self.original["variables"]["api_calls"]["value"] + 1)
        for bad in ({"baas":[dict(unit, collection="invented")]},
                    {"routes":[dict(anchorFactId=ids[0], method="GET", path="/notes")]}):
            self.assertEqual(self.apply(item, ids, bad)["reviewApplications"][0]["effect"], "needsEvidence")

    def test_absent_counterexample_wrong_repo_and_disallowed_exempt_stay_pending(self):
        item = self.item("fe.api_url", "web/Select.js")
        ids = self.facts(item, "request")
        semantic = {"routes":[dict(anchorFactId=ids[0], method="GET", path="/api/items")]}
        valid = evidence.bind(self.items, [self.decision(item, ids, semantic)])
        for verdict in ("fail", "exempt", "wrong_repo", "missing"):
            broken = copy.deepcopy(valid)
            link = broken[item["targetId"]]
            if verdict == "wrong_repo":
                link["localUnits"][0]["repo"] = "other"
            elif verdict == "missing":
                link["localUnits"] = []
            else:
                link.update(verdict=verdict, semantic={})
            self.assertTrue(hasattr(fe, "apply_reviews"), "F의 검토 판정 집계 진입점 필요")
            fin = fe.apply_reviews(self.person, self.original, broken)
            self.assertEqual(fin["reviewApplications"][0]["effect"], "needsEvidence")
            self.assertIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])

    def test_external_route_follows_new_person_and_subset(self):
        item = self.item("fe.api_file", "web/Public.astro")
        ids = self.facts(item, "request")
        decision = self.decision(item, ids, {"routes":[dict(anchorFactId=ids[0], method="GET", path="/forecast")]})
        other = s2lib.Repo("P02", dict(self.person.repos[0].meta, key="other"))
        person = SimpleNamespace(pid="P02", login="other", repos=[other])
        raw = fe.extract(person)
        index = dict(self.index, memberId="c"*32, accountKey="d"*64, jobId=str(uuid.uuid4()),
                     repos={"other":dict(repoId=82, public=True)})
        full = evidence.observe(person, "fe", raw, index)
        part = evidence.observe(person, "fe", raw, dict(index, analysisScope="subset", scopeKey="web"))
        for accepted in (evidence.bind(full, [decision]), evidence.bind_subset(part, full, [decision])):
            key = digest("other|GET|/forecast")
            fin = fe.apply_reviews(person, raw, accepted)
            self.assertEqual([a["source"] for a in fin["reviewApplications"]], ["auto"])
            api = fin["variables"]["api_calls"]
            self.assertEqual(api["external_keys_by_repo"], {"other":[key]})
            self.assertIn(key, api["keys_by_repo"]["other"])
            self.assertNotIn(self.repo, api["keys_by_repo"])

    def test_real_counterexample_closes_only_its_target(self):
        item = self.item("fe.api_file", "web/Static.astro")
        ids = self.facts(item, "counterexample")
        accepted = evidence.bind(self.items, [self.decision(item, ids, {}, verdict="fail")])
        self.assertIn(item["targetId"], accepted)
        fin = fe.apply_reviews(self.person, self.original, accepted)
        self.assertNotIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])
        self.assertEqual(fin["variables"]["api_calls"]["value"], self.original["variables"]["api_calls"]["value"])
        self.assertEqual(fin["reviewApplications"][0]["effect"], "applied")

    def test_rejects_different_request_context_and_misspelled_fetch_method_option(self):
        for option, path in [("fe.data_io", "web/Unrelated.js"), ("fe.api_file", "web/Case.astro")]:
            rows = [item for item in self.items if item["optionId"] == option and
                    any(s["path"] == path for s in item["sourceRefs"])]
            self.assertTrue(rows)
            self.assertTrue(all(row["scope"] == "unavailable" for row in rows))

    def test_file_keeps_only_authored_units(self):
        item = self.item("fe.api_file", "web/Mixed.astro")
        ids = self.facts(item, "request", {2})
        self.assertEqual(self.facts(item, "request"), ids)
        fin = self.apply(item, ids, {"routes":[dict(anchorFactId=ids[0], method="GET", path="/mine")]})
        self.assertNotIn(item["targetId"], [t["target_id"] for t in fin["s5_targets"]])
        self.assertIn(digest(self.repo + "|GET|/mine"), fin["variables"]["api_calls"]["key_hashes"])

    def test_firestore_import_and_operation(self):
        item = self.item("fe.api_file", "web/Store.astro")
        ids = self.facts(item, "request")
        semantic = {"baas":[dict(anchorFactId=ids[0], sdk="firebase", collection="books", operation="getDocs")]}
        fin = self.apply(item, ids, semantic)
        self.assertIn(digest(self.repo + "|firebase|books|getDocs"), fin["variables"]["api_calls"]["key_hashes"])

    def test_capped_targets_remain_pending_by_repo(self):
        with patch.dict(fe.S5_CAP, events=1, api_calls=0, data_io=0):
            raw = fe.extract(self.person)
        fin = fe.apply_reviews(self.person, raw, {})
        for var in ("api_calls", "events", "data_io"):
            before = sum(t["var"] == var and t["trace"] != "no_trace" for t in self.original["s5_targets"])
            after = sum(t["var"] == var for t in fin["s5_targets"])
            self.assertGreater(before, after)
            self.assertEqual(raw["stats"]["reviewOmittedByRepo"][var], {self.repo: before-after})
            self.assertEqual(fin["variables"][var]["s5"]["waiting"], before)

    def test_index_verifies_astro_source_lines(self):

        source = self.person.repos[0].file("web/Screen.astro")
        self.assertEqual(source["kind"], "other")
        self.assertEqual(source["my_ranges"], [[1, len(ASTRO.splitlines())]])

    def test_only_safe_template_paths_are_reviewable(self):

        for ext in ("astro", "pug", "jade", "marko", "elm"):
            self.assertTrue(evidence.safe_path("src/view." + ext))
            self.assertFalse(evidence.safe_path(".env/view." + ext))
            self.assertFalse(evidence.safe_path("credentials." + ext))

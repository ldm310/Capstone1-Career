"""B11 기술별 계산 2단계(phase2.py, 고침 4) 시험. 2026-11-29.

- 준비(prepare): 합성 사람(s2fixture.build_person) → 추출기·마무리(run_rules) → 1단계 계산(analyze._finish) → 1단계 프로필
  (analyze.profile_v2(..., "running"))을 data/profiles/<key>.json에 쓰고, 작업 폴더에 phase2.json(analyze._write_phase2)을 쓰고,
  줄 기록을 A2(lines.make_record·LineStore)로 data/lines/에 쓴다. 그 뒤 phase2.run을 이 프로세스에서 부른다(s2 단계는 analyze.run_step이
  새 하위 프로세스로 돌린다).
- analyze.run_step은 시험마다 기록기로 감싼다(self.calls = [(스크립트, pid)]). 가짜 clock·should_yield·make_virtual 기록은 인자·
  mock으로 넣는다. s2 코드 폴더에 아무것도 생기지 않았는지 시험마다 본다.
- 정의는 합성 정의(s2fixture.MINI_DEFS)다. 줄 기록은 지어낸 줄의 키뿐이고 레포·글은 모두 지어낸 것이다. 네트워크는 쓰지 않는다.
- s2lib는 test_analyze처럼 임시 작업 폴더로 먼저 불러 둔다(setUpModule).
"""
import collections
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.realpath(os.path.join(HERE, "..")))

import test_analyze as TA  # noqa: E402
from test_analyze import setUpModule  # noqa: E402,F401  s2lib를 임시 작업 폴더로 먼저 불러 둔다

import analyze  # noqa: E402
import defs  # noqa: E402
import lines  # noqa: E402
import phase2  # noqa: E402
import worker  # noqa: E402
from s2fixture import (MINI_DEFS, OWN, _mini_tech, build_person, express_api, fastapi_api, out_json, probe,  # noqa: E402
                       react_web, run_rules, run_s2, write_mini_defs)
from test_s2_port import code_tree  # noqa: E402

CONTRACT = os.path.join(HERE, "..", "CONTRACT.md")
MAP_V, T0 = "2000-01-01.1/2000-01-01.1", "2026-11-28T00:00:00Z"
NULL1 = {"lv": None, "unknown": 0, "repos": 1}


def nm(name, kind, c, rel="all"):
    return {"name": name, "kind": kind, "category": c, "relation": rel}


def mapped(names=(), kinds=(), branches=()):
    """줄 기록의 fields(status mapped, 규칙 출처). categories는 이름·종류·갈래의 카테고리(L O B E D F A 차례)."""
    cats = sorted({x["category"] for x in (*names, *kinds, *branches)}, key="LOBEDFA".index)
    return {"status": "mapped", "reason": None, "categories": cats, "names": list(names), "kinds": list(kinds),
            "branches": list(branches), "aiTool": False, "source": "rule"}


PEOPLE = [("api", express_api()), ("py", fastapi_api()), ("web", react_web())]
LINES = [mapped([nm("Express", "backend_framework", "B")]),
         mapped([nm("FastAPI", "backend_framework", "B"), nm("JavaScript", "language", "B")])]
MONO = express_api(prefix="m api", folder="svc") + fastapi_api(prefix="m py", folder="py")
# TypeScript·JavaScript 파일만 있는 레포(백엔드 게이트 통과 근거 없음)
TS_LIB = [(OWN, "ts init", {"src/a.ts": "export const x: number = 1;\n", "src/b.js": "module.exports = 1;\n"}, "2026-02-06")]
# SQL 파일만 있는 레포(내 줄의 테이블·인덱스 정의)
SQL_LIB = [(OWN, "sql init", {"db/schema.sql": "CREATE TABLE items (\n  id INT PRIMARY KEY,\n  name TEXT NOT NULL\n);\n\n"
                                                "CREATE INDEX items_name ON items (name);\n"}, "2026-02-07")]


def write_sql_defs(folder):
    """합성 정의 + SQL(kind language, categories L·D: L 밖에도 카테고리가 있는 유일한 언어, 약속 C1). -> 경로"""
    data = copy.deepcopy(MINI_DEFS)
    data["techs"].append(_mini_tech("SQL", "language", ["L", "D"], aliases=["PLSQL"]))
    for k in data["kinds"]:
        if k["name"] == "language":
            k["members"] = sorted(k["members"] + ["SQL"], key=lambda s: (s.casefold(), s))
    path = os.path.join(folder, "mini-sql-techs.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return path


# B에서만 S3 SDK를 쓰는 레포(O 0 칸 시험용)
S3_LIB = [(OWN, "s3 init", {"package.json": '{"dependencies": {"@aws-sdk/client-s3": "3.0.0"}}\n',
                            "up.js": "const { S3Client } = require('@aws-sdk/client-s3');\nmodule.exports = new S3Client({});\n"},
           "2026-02-08")]
FIELDS = ("byTech", "byKind", "byBranch", "byLanguage")
O_NAMES = {"AWS", "S3", "Docker", "GitHub Actions", "Vercel"}


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def zeros(p, c):
    """프로필 카테고리 c에서 lv가 0.0인 칸 [(field, key)]."""
    box = p["categories"][c]
    return [(f, k) for f in FIELDS for k, e in sorted((box.get(f) or {}).items()) if e["lv"] == 0.0]


class Case:
    """준비한 사람 하나: home(작업 폴더)·profile(프로필 경로)·lines(줄 기록 폴더)·job·p1(1단계 프로필)."""

    def __init__(self, home, profile, lines_dir, job, p1):
        self.home, self.profile, self.lines, self.job, self.p1 = home, profile, lines_dir, job, p1


class Phase2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-phase2-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.mini = write_mini_defs(self.tmp)
        self.tree = code_tree()
        self.calls, self.after, self.fake = [], {}, {}
        real = analyze.run_step

        def spy(script, home, timeout, poll=None, pid=analyze.PID, args=()):
            self.calls.append((script, pid))
            fakes = self.fake.get(script)
            res = fakes.pop(0) if fakes else None        # self.fake[스크립트] = [None(진짜로 돎) | 돌려줄 값, …](차례대로)
            if res is None:
                res = real(script, home, timeout, poll=poll, pid=pid, args=args)
            hook = self.after.pop(script, None)
            if hook:
                hook()
            return res

        patcher = mock.patch.object(analyze, "run_step", spy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.assertEqual(code_tree(), self.tree, "s2 코드 폴더에 파일이 생기면 안 된다")

    # ---------------- 준비
    def prepare(self, people, line_fields, sub="case", drop=(), invalid_prog=False):
        """머리 설명의 준비. line_fields가 None이면 줄 기록 폴더를 만들지 않는다. drop의 마무리 키(backend_a 등)는 그 추출기가 돌지
        않은 것처럼(1단계 시간 상한 등) 1단계 계산 전에 규칙 결과(vars-*)와 마무리 파일(final-*)을 지운다. -> Case"""
        root = os.path.join(self.tmp, sub)
        os.makedirs(root)
        home = build_person(root, people)
        run_rules(home)
        for key in drop:
            for name in ("vars-%s.json" % key, "final-%s.json" % key):
                os.remove(os.path.join(home, "out", "P01", name))
        if invalid_prog:
            path = os.path.join(home, "out", "P01", "vars-prog.json")
            record = read_json(path)
            del record["category"]  # 변수는 보존하고 실제 s2_final의 마무리 오류를 일으킨다.
            worker.write_json(path, record)
        job = TA.new_job()
        cats, variables, ai_tool = analyze._finish(home, time.time() + 600, [])
        n = len(people)
        p1 = analyze.profile_v2(job, "tester", {"found": n, "analyzed": n, "failed": 0, "notes": []}, cats, variables, ai_tool,
                                analyze._defs(self.mini), "running")
        data = os.path.join(root, "data")
        os.makedirs(os.path.join(data, "profiles"))
        profile = os.path.join(data, "profiles", worker.profile_key(job["namespace"], job["subjectId"]) + ".json")
        worker.write_json(profile, p1)
        analyze._write_phase2(home, job)
        if line_fields is not None:
            store = lines.LineStore(data)
            for i, fields in enumerate(line_fields):
                store.write(lines.make_record(lines.line_key("지어낸 줄 %d" % i), fields, MAP_V, T0))
        self.home = home
        return Case(home, profile, os.path.join(data, "lines"), job, p1)

    def go(self, case, should_yield=lambda: False, clock=time.monotonic, spy_virtual=None, defs_path=None):
        """phase2.run 한 번(정의는 defs_path, 없으면 합성 정의). spy_virtual(dict)를 주면 make_virtual 부름을 {vpid: units}로 남긴다.
        -> (상태, 프로필)"""
        def run():
            return phase2.run(case.home, case.profile, case.lines, should_yield, worker.write_json,
                              defs_path=defs_path or self.mini, clock=clock)
        if spy_virtual is None:
            state = run()
        else:
            real = phase2.make_virtual

            def spy(home, vpid, units, tags):
                spy_virtual[vpid] = list(units)
                return real(home, vpid, units, tags)

            with mock.patch.object(phase2, "make_virtual", spy):
                state = run()
        return state, read_json(case.profile)

    def run_phase2(self, people, line_fields, **kw):
        return self.go(self.prepare(people, line_fields), **kw)

    def phase1_categories(self, people, sub):
        """그 레포만 가진 사람의 1단계 카테고리 값(analyze._finish)."""
        root = os.path.join(self.tmp, sub)
        os.makedirs(root)
        home = build_person(root, people)
        run_rules(home)
        return analyze._finish(home, time.time() + 600, [])[0]

    def after_subset(self, t):
        """가짜 clock: run_step 기록에 첫 subset.py가 생기기 전에는 0, 생긴 뒤부터 t."""
        return lambda: float(t) if any(s == "subset.py" for s, _ in self.calls) else 0.0

    def virtual_pids(self):
        return [pid for s, pid in self.calls if s == "cat_backend_a.py"]

    # ---------------- 시험
    def test_done_values_equal_single_repo_people(self):
        made = {}
        state, p = self.run_phase2(PEOPLE, LINES, spy_virtual=made)
        api_only = self.phase1_categories([("api", express_api())], "api-only")
        py_only = self.phase1_categories([("py", fastapi_api())], "py-only")
        self.assertEqual((state, p["phase2"]), ("done", "done"))
        B = p["categories"]["B"]
        self.assertEqual(B["byTech"]["Express"], {"lv": api_only["B"]["lv"], "unknown": api_only["B"]["unknown"], "repos": 1})
        self.assertEqual(B["byTech"]["FastAPI"], {"lv": py_only["B"]["lv"], "unknown": py_only["B"]["unknown"], "repos": 1})
        self.assertIsNotNone(B["byTech"]["Express"]["lv"])
        self.assertEqual(B["byLanguage"]["JavaScript"]["repos"], 2)                     # api·web
        self.assertIsNotNone(B["byLanguage"]["JavaScript"]["lv"])
        self.assertEqual(p["categories"]["D"]["byTech"]["MongoDB"],
                         {"lv": api_only["D"]["lv"], "unknown": api_only["D"]["unknown"], "repos": 1})
        self.assertEqual(p["categories"]["F"]["byTech"]["React"]["repos"], 1)
        self.assertLessEqual({"Express", "FastAPI", "JavaScript"}, set(p["detectable"]["B"]))
        self.assertLessEqual({"Express", "FastAPI", "MongoDB", "React", "JavaScript", "Python"}, set(p["usedTechs"]))
        # 단위 묶음 셋(모두 1줄): 같으면 첫 id가 나온 차례(byTech Express·FastAPI, byLanguage JavaScript)
        self.assertEqual(made, {"P02": ["01-api"], "P03": ["02-py"], "P04": ["01-api", "03-web"]})
        self.assertFalse(os.path.exists(self.home))                                     # 끝나면 작업 폴더를 지움

    def test_uncomputed_names_are_null_and_never_detectable(self):   # Review Focus 2(작업자 쪽): 거짓 0 금지
        state, p = self.run_phase2(PEOPLE, LINES[:1])                                   # 줄에 Python·FastAPI 없음 → 그 B 가상 사람 안 돎
        self.assertEqual(state, "done")
        B = p["categories"]["B"]
        self.assertEqual(B["byLanguage"]["Python"], NULL1)
        self.assertEqual(B["byTech"]["FastAPI"], NULL1)
        self.assertNotIn("Python", p["detectable"]["B"])
        self.assertNotIn("FastAPI", p["detectable"]["B"])
        self.assertIn("Spring Boot", p["detectable"]["B"])                              # 안 쓴 이름: 칸 없음 + detectable → 웹이 0
        self.assertNotIn("Spring Boot", B["byTech"])
        self.assertEqual(self.virtual_pids(), ["P02"])

    def test_full_account_computes_all_batches_after_ten_minutes(self):
        case = self.prepare(PEOPLE, LINES)
        analyze._write_phase2(case.home, case.job, case.p1, full=True)
        state_path = os.path.join(case.home, analyze.PHASE2_STATE)
        worker.write_json(state_path, dict(read_json(state_path), usedS=700))
        draft = os.path.join(case.home, "draft-profile.json")
        worker.write_json(draft, case.p1)
        case.profile = draft
        with mock.patch.object(phase2, "VPID_MAX", 1):
            state, profile = self.go(case)
        self.assertEqual((state, profile["phase2"]), ("done", "done"))
        self.assertIsNotNone(profile["categories"]["B"]["byTech"]["FastAPI"]["lv"])
        self.assertIsNotNone(profile["categories"]["B"]["byTech"]["Express"]["lv"])

    def test_full_phase2_rejects_missing_or_corrupt_phase1_inputs(self):
        for n, (relative, corrupt) in enumerate((("out/P01/final-db.json", False),
                                                 ("index/P01/01-api.json", False),
                                                 ("index/P01/01-api.json", True))):
            with self.subTest(path=relative, corrupt=corrupt):
                case = self.prepare(PEOPLE[:2], LINES, sub="lost-" + str(n))
                analyze._write_phase2(case.home, case.job, case.p1, full=True)
                path = os.path.join(case.home, relative)
                if corrupt:
                    worker.write_json(path, {})
                else:
                    os.remove(path)
                with self.assertRaises(analyze.UserError):
                    self.go(case)
                self.assertEqual(read_json(case.profile)["phase2"], "running")

    def test_budget_cut_leaves_null_entries(self):
        with self.assertLogs("phase2", "WARNING"):                                     # 시간 상한도 작업자 로그에 남긴다
            state, p = self.run_phase2(PEOPLE, LINES, clock=self.after_subset(601))
        self.assertEqual((state, p["phase2"]), ("cut", "cut"))
        B = p["categories"]["B"]
        self.assertEqual(B["byTech"]["Express"], NULL1)
        self.assertEqual(B["byLanguage"]["JavaScript"], {"lv": None, "unknown": 0, "repos": 2})
        self.assertNotIn("Express", p["detectable"]["B"])
        self.assertIsNotNone(p["categories"]["D"]["byTech"]["MongoDB"]["lv"])           # 값싼 계산은 끝남
        self.assertEqual(self.virtual_pids(), [])
        self.assertEqual(phase2.BUDGET_S, 600)
        self.assertFalse(os.path.exists(self.home))
        # 묶음 수 상한: 넘는 묶음은 재지 않고 null, 상태는 cut(상한을 1로 줄여 셋 중 첫 묶음만 돈다)
        self.assertEqual(phase2.VPID_MAX, 98)
        with mock.patch.object(phase2, "VPID_MAX", 1), self.assertLogs("phase2", "WARNING"):
            state, p = self.go(self.prepare(PEOPLE, LINES, sub="vpid-max"))
        self.assertEqual((state, p["phase2"]), ("cut", "cut"))
        self.assertEqual(self.virtual_pids(), ["P02"])
        B = p["categories"]["B"]
        self.assertIsNotNone(B["byTech"]["Express"]["lv"])                               # 첫 묶음(01-api)
        self.assertEqual((B["byTech"]["FastAPI"], B["byLanguage"]["JavaScript"]), (NULL1, {"lv": None, "unknown": 0, "repos": 2}))
        self.assertIn("Express", p["detectable"]["B"])
        self.assertNotIn("FastAPI", p["detectable"]["B"])

    def test_yield_pauses_and_resumes_same_result(self):
        # should_yield: 첫 B 묶음 앞 참 → paused, 다시 부르면 첫 묶음 뒤 참 → paused, 그다음 done. 값은 한 번에 돈 것과 같다
        c = self.prepare(PEOPLE[:2], LINES, sub="slices")
        answers = iter([True, False, True])

        def ask():
            return next(answers, False)

        state, p = self.go(c, should_yield=ask)
        self.assertEqual((state, p["phase2"]), ("paused", "running"))
        st = read_json(os.path.join(c.home, analyze.PHASE2_STATE))
        self.assertEqual((st["step"], st["next"]), ("backend", 0))
        self.assertEqual([g["units"] for g in st["queue"]], [["01-api"], ["02-py"]])   # 줄 수가 많은 묶음부터(2줄·1줄)
        self.assertEqual(st["queue"][0]["ids"], [["byTech", "B", "Express"], ["byLanguage", "B", "JavaScript"]])
        self.assertEqual([h for h, _ in phase2.pending(os.path.dirname(c.home))], [c.home])
        self.assertEqual(self.virtual_pids(), [])
        self.assertEqual(self.go(c, should_yield=ask)[0], "paused")
        self.assertEqual(read_json(os.path.join(c.home, analyze.PHASE2_STATE))["next"], 1)
        self.assertEqual(self.virtual_pids(), ["P02"])
        state, p = self.go(c, should_yield=ask)
        self.assertEqual((state, p["phase2"]), ("done", "done"))
        self.assertEqual(self.virtual_pids(), ["P02", "P03"])
        self.assertEqual([s for s, _ in self.calls].count("techtags.py"), 1)            # 꼬리표·값싼 계산은 한 번만
        self.assertEqual([s for s, _ in self.calls].count("subset.py"), 3)              # 값싼 1 + 묶음 2
        once = self.prepare(PEOPLE[:2], LINES, sub="once")
        state1, p1 = self.go(once)
        self.assertEqual(state1, "done")
        self.assertEqual({k: p[k] for k in ("categories", "detectable", "usedTechs")},
                         {k: p1[k] for k in ("categories", "detectable", "usedTechs")})

    def test_newer_profile_is_not_overwritten(self):
        # 같은 사람의 새 분석이 프로필을 바꿈: 꼬리표 뒤, 값싼 계산 뒤(반영 직전), 첫 가상 사람 묶음 안. apply는 쓸 때마다 다시 읽는다
        for script in ("techtags.py", "subset.py", "cat_backend_a.py"):
            c = self.prepare(PEOPLE[:2], LINES, sub="newer-" + script)
            newer = {}

            def replace(c=c, newer=newer):
                p = read_json(c.profile)
                p.update(jobId=TA.new_job()["id"], analyzedAt="2026-11-29T00:00:00Z")
                worker.write_json(c.profile, p)
                newer.update(p)

            self.after[script] = replace
            state, p = self.go(c)
            self.assertEqual(state, "stale", script)
            self.assertEqual(p, newer, script)                                         # 프로필 그대로
            self.assertFalse(os.path.exists(c.home), script)                           # 작업 폴더만 지움
        self.assertEqual(self.virtual_pids(), ["P02"])                                  # 셋째 경우의 첫 묶음뿐

    def test_no_line_records_backend_null_others_filled(self):
        state, p = self.run_phase2(PEOPLE, None)                                        # lines 폴더 없음
        self.assertEqual((state, p["phase2"]), ("done", "done"))
        self.assertEqual(self.virtual_pids(), [])
        self.assertIsNotNone(p["categories"]["D"]["byTech"]["MongoDB"]["lv"])
        self.assertEqual(p["categories"]["D"]["byTech"]["MongoDB"]["repos"], 1)
        self.assertEqual(p["categories"]["B"]["byTech"]["Express"], NULL1)
        self.assertEqual(p["categories"]["B"]["byLanguage"]["JavaScript"], {"lv": None, "unknown": 0, "repos": 2})
        self.assertEqual(p["categories"]["F"]["byKind"]["mobile_framework"], phase2.ZERO_ENTRY)   # 쓴 단위가 없는 종류는 0
        self.assertEqual(phase2.ZERO_ENTRY, {"lv": 0.0, "unknown": 0, "repos": 0})

    def test_same_subset_runs_virtual_person_once(self):
        lines_ = [mapped([nm("Express", "backend_framework", "B"), nm("JavaScript", "language", "B")])]
        state, p = self.run_phase2(PEOPLE[:2], lines_)                                  # Express·JavaScript 둘 다 단위 ["01-api"]
        self.assertEqual(state, "done")
        self.assertEqual(self.virtual_pids(), ["P02"])
        self.assertEqual([pid for s, pid in self.calls if s in ("cat_backend_b.py", "s2_final.py") and pid != "P01"], ["P02", "P02"])
        B = p["categories"]["B"]
        self.assertEqual(B["byTech"]["Express"], B["byLanguage"]["JavaScript"])
        self.assertIsNotNone(B["byTech"]["Express"]["lv"])

    def test_shortcuts_need_no_virtual_person(self):
        # JavaScript는 모든 단위(api·ts) → 1단계 B 값, TypeScript는 ts만(게이트 통과·대기 레포 없음) → 0.0
        lines_ = [mapped([nm("JavaScript", "language", "B"), nm("TypeScript", "language", "B")])]
        c = self.prepare([("api", express_api()), ("ts", TS_LIB)], lines_)
        state, p = self.go(c)
        self.assertEqual(state, "done")
        self.assertEqual(self.virtual_pids(), [])
        B1 = c.p1["categories"]["B"]
        self.assertIsNotNone(B1["lv"])
        B = p["categories"]["B"]["byLanguage"]
        self.assertEqual(B["JavaScript"], {"lv": B1["lv"], "unknown": B1["unknown"], "repos": 2})
        self.assertEqual(B["TypeScript"], {"lv": 0.0, "unknown": 0, "repos": 1})
        self.assertIn("TypeScript", p["detectable"]["B"])

    def test_sql_files_fill_d_by_language(self):
        # SQL은 L 밖(D)에도 카테고리가 있는 유일한 언어다. 웹은 D 줄의 SQL을 D.byLanguage["SQL"]로 읽는다. cat_prog_deploy가 SQL 계열을
        # 언어로 세므로(prog.commits:SQL, 생성 마이그레이션은 뺌) 꼬리표 languages에 SQL이 있고, 다른 언어 칸과 같은 규칙으로 칸이 생긴다
        sql_defs = write_sql_defs(self.tmp)
        c = self.prepare([("api", express_api()), ("sql", SQL_LIB)], [], sub="sql")
        self.assertIn("SQL", c.p1["categories"]["L"]["languages"])
        state, p = self.go(c, defs_path=sql_defs)
        sql_only = self.phase1_categories([("sql", SQL_LIB)], "sql-only")
        self.assertEqual(state, "done")
        self.assertGreater(sql_only["D"]["lv"], 0)
        self.assertEqual(p["categories"]["D"]["byLanguage"]["SQL"],
                         {"lv": sql_only["D"]["lv"], "unknown": sql_only["D"]["unknown"], "repos": 1})
        self.assertIn("SQL", p["detectable"]["D"])
        self.assertIn("SQL", p["usedTechs"])
        # SQL 파일이 없는 사람: 칸 없음 + detectable(웹이 안 쓴 언어로 0), usedTechs에 없음
        c = self.prepare([("api", express_api())], [], sub="no-sql")
        state, p = self.go(c, defs_path=sql_defs)
        self.assertEqual(state, "done")
        self.assertNotIn("SQL", p["categories"]["D"]["byLanguage"])
        self.assertIn("SQL", p["detectable"]["D"])
        self.assertNotIn("SQL", p["usedTechs"])

    def test_language_scores_need_valid_programming_source(self):
        sql_defs = write_sql_defs(self.tmp)
        people = [("api", express_api()), ("sql", SQL_LIB)]
        for source in ("missing", "failed", "lost_after_tags"):
            with self.subTest(source=source):
                c = self.prepare(people, LINES, sub=source, drop=("prog",) if source == "missing" else (),
                                 invalid_prog=source == "failed")
                if source == "failed":
                    record = out_json(c.home, "final-prog.json")
                    self.assertTrue(record["finalize_error"])
                    self.assertIn("prog.commits:SQL", record["variables"])
                if source == "lost_after_tags":
                    def remove_source():
                        self.assertIn("SQL", out_json(c.home, "tags.json")["languages"])
                        os.remove(os.path.join(c.home, "out", "P01", "final-prog.json"))

                    self.after["techtags.py"] = remove_source
                state, p = self.go(c, defs_path=sql_defs)
                self.assertEqual(state, "done")
                if source != "lost_after_tags":
                    with self.subTest(phase="1단계"):
                        self.assertIsNone(c.p1["categories"]["L"]["lv"])
                        self.assertIsNone(p["categories"]["L"]["byKind"]["language"]["lv"])
                for code in ("D", "B", "O", "E", "F", "A"):
                    self.assertEqual(p["categories"][code]["byLanguage"], {}, code)
                    self.assertFalse({"SQL", "JavaScript"} & set(p["detectable"][code]), code)
                self.assertFalse({"SQL", "JavaScript"} & set(p["usedTechs"]))
                self.assertIn("Express", p["usedTechs"])
                self.assertGreater(p["categories"]["D"]["byTech"]["MongoDB"]["lv"], 0)

    def test_line_targets_reads_only_line_records(self):   # R13
        data = os.path.join(self.tmp, "data")
        store = lines.LineStore(data)
        K = [lines.line_key("지어낸 줄 %d" % i) for i in range(3)]
        first = mapped([nm("Express", "backend_framework", "B"), nm("JavaScript", "language", "B"), nm("JavaScript", "language", "L")])
        store.write(lines.make_record(K[0], first, MAP_V, T0))
        store.write(lines.make_record(K[1], mapped([nm("MongoDB", "nosql", "D", "example")], [{"kind": "rdbms", "category": "D"}],
                                                   [{"branch": "async", "category": "B"}]), MAP_V, T0))
        store.write(lines.make_record(K[2], mapped([nm("Express", "backend_framework", "B")]), MAP_V, T0, cause="no_key"))  # 대체 답도 센다
        store.write_index({}, T0)
        store.write_report({"schema": "lv-stat-report/1"})
        raw = {"a" * 64 + ".json": dict(lines.make_record("a" * 64, first, MAP_V, T0), schema="other/1"),
               "c" * 64 + ".json": dict(lines.make_record("c" * 64, first, MAP_V, T0), status="undecided"),
               "notes.json": lines.make_record(K[0], first, MAP_V, T0)}
        for name, rec in raw.items():
            with open(os.path.join(store.dir, name), "w", encoding="utf-8") as f:
                json.dump(rec, f)
        with open(os.path.join(store.dir, "b" * 64 + ".json"), "w", encoding="utf-8") as f:
            f.write("{")
        self.assertEqual(phase2.line_targets(store.dir), collections.Counter({
            ("byTech", "B", "Express"): 2, ("byLanguage", "B", "JavaScript"): 1, ("byTech", "D", "MongoDB"): 1,
            ("byKind", "D", "nosql"): 1, ("byKind", "D", "rdbms"): 1, ("byBranch", "B", "async"): 1}))
        self.assertEqual(phase2.line_targets(os.path.join(self.tmp, "none")), collections.Counter())

    def _tags2(self, **extra):
        """합성 꼬리표: 단위 둘(r1·r2), 게이트 통과·대기 없음, S3를 B에서만 씀(같은 프로세스 시험용)."""
        tags = {"schema": "lv-stat-tags/1", "repos": ["r1", "r2"], "units": {"r1": ["r1"], "r2": ["r2"]},
                "folders": {"r1": "", "r2": ""}, "gate": {"passed": [], "pending": []}, "used": {"B": {"S3": ["r1"]}},
                "languages": {}, "kinds": {}, "branches": {}, "usedTechs": ["S3"], "detectable": {"O": ["S3"], "B": ["S3"]}}
        tags.update(extra)
        return tags

    def test_plan_o_zero_for_name_used_elsewhere(self):
        D = defs.load(self.mini)
        cheap, fixed, queue = phase2.plan(self._tags2(), {"categories": {"L": {"languages": {}}, "B": {"lv": 0.0, "unknown": 0}}},
                                          collections.Counter(), D)
        self.assertEqual(fixed[("byTech", "O", "S3")], {"lv": 0.0, "unknown": 0, "repos": 0})   # 배포 근거 없음 → 0(W1의 '모름'이 아님)
        self.assertEqual(fixed[("byTech", "B", "S3")], {"lv": 0.0, "unknown": 0, "repos": 1})   # 단위 r1에 게이트 레포 없음(모든 단위 아님)
        self.assertEqual(queue, [])
        self.assertEqual(cheap, [])                                                            # O·E·D·F·A에 쓴 단위가 있는 칸 없음
        self.assertEqual(fixed[("byKind", "D", "nosql")], phase2.ZERO_ENTRY)

    def test_missing_source_gives_no_zero_cells(self):
        # 판정(고침 1): 돌지 않은 근거(마무리 파일이 없거나 finalize_error)는 확인된 0을 내지 않는다. 그 근거에 기대는 0 칸(빈 단위의
        # 종류·갈래, O 0 칸, 게이트 지름길)은 null이고, null 칸의 이름은 detectable에 없다. 근거: B async·batch → backend_a,
        # B realtime·external → backend_b, F → fe, E → de, A → ai, O → deploy, D 종류 → db(같은 대접으로 더함)
        probe_home = os.path.join(self.tmp, "probe")
        os.makedirs(probe_home)
        self.assertEqual(probe(probe_home, "import json, sys; sys.path.insert(0, sys.argv[1]); import calc; print(json.dumps(list(calc.FILES)))"),
                         list(phase2.FINAL_KEYS))                                           # 하위 프로세스: calc의 마무리 파일 키와 같다
        out = os.path.join(probe_home, "out", "P01")
        os.makedirs(out)
        for key, text in (("de", "{}"), ("fe", '{"finalize_error": "x"}'), ("ai", "{"), ("deploy", "[]")):
            with open(os.path.join(out, "final-%s.json" % key), "w", encoding="utf-8") as f:
                f.write(text)
        self.assertEqual(phase2._finals(probe_home), {"de"})                              # 마무리 오류·깨진 파일·객체 아님은 없는 것
        people = PEOPLE + [("s3", S3_LIB)]
        cases = {"backend_a": "B", "backend_b": "B", "fe": "F", "de": "E", "ai": "A", "deploy": "O", "db": "D"}
        got = {}
        for key, c in cases.items():
            case = self.prepare(people, [], sub="drop-" + key, drop=(key,))
            state, p = self.go(case)
            self.assertEqual(state, "done", key)
            got[key] = (case, p)
            if key != "backend_b":
                self.assertEqual(zeros(p, c), [], key)
        case, p = got["backend_a"]
        self.assertIsNone(case.p1["categories"]["B"]["lv"])
        B = p["categories"]["B"]
        self.assertEqual((B["byBranch"]["async"], B["byBranch"]["batch"]), (analyze.NULL_ENTRY, analyze.NULL_ENTRY))
        self.assertEqual(B["byTech"]["S3"], NULL1)                                          # 게이트 지름길: B lv null이면 null
        self.assertFalse({"S3", "Express", "FastAPI"} & set(p["detectable"]["B"]))
        case, p = got["backend_b"]
        B = p["categories"]["B"]
        self.assertEqual((B["byBranch"]["realtime"], B["byBranch"]["external"]), (analyze.NULL_ENTRY, analyze.NULL_ENTRY))
        self.assertIsNotNone(case.p1["categories"]["B"]["lv"])
        self.assertEqual(B["byTech"]["S3"], {"lv": 0.0, "unknown": 0, "repos": 1})           # 게이트를 아는 지름길은 그대로 0
        p = got["fe"][1]
        self.assertEqual((p["categories"]["F"]["byBranch"]["mobile"], p["categories"]["F"]["byKind"]["mobile_framework"]),
                         (analyze.NULL_ENTRY, analyze.NULL_ENTRY))
        self.assertNotIn("React", p["detectable"]["F"])
        self.assertEqual(got["de"][1]["categories"]["E"]["byBranch"]["dataplatform"], analyze.NULL_ENTRY)
        p = got["ai"][1]
        self.assertEqual((p["categories"]["A"]["byKind"]["llm_api"], p["categories"]["A"]["byBranch"]["llm"]),
                         (analyze.NULL_ENTRY, analyze.NULL_ENTRY))
        p = got["deploy"][1]
        self.assertEqual(p["categories"]["O"]["byTech"]["S3"], analyze.NULL_ENTRY)          # O 0 칸 → null
        self.assertEqual(p["categories"]["O"]["byKind"]["cloud"], analyze.NULL_ENTRY)
        self.assertFalse(O_NAMES & set(p["detectable"]["O"]))                               # O 이름은 배포 근거로만 잰다
        p = got["db"][1]
        self.assertEqual(p["categories"]["D"]["byKind"]["rdbms"], analyze.NULL_ENTRY)
        self.assertNotIn("MongoDB", p["detectable"]["D"])
        # 다른 근거가 없는 카테고리의 0 칸은 그대로다(fe가 없어도 O·E·A 칸은 0)
        p = got["fe"][1]
        self.assertEqual(p["categories"]["O"]["byKind"]["cloud"], phase2.ZERO_ENTRY)
        self.assertEqual(p["categories"]["O"]["byTech"]["S3"], phase2.ZERO_ENTRY)
        self.assertIn("AWS", p["detectable"]["O"])

    def test_finalize_error_ignores_remaining_frontend_and_branch_material(self):
        c = self.prepare(PEOPLE, [mapped(branches=[{"branch": "realtime", "category": "B"}])])
        out = os.path.join(c.home, "out", "P01")
        fe = out_json(c.home, "vars-fe.json")
        backend = out_json(c.home, "vars-backend_b.json")
        backend["variables"]["backend.extras.EXT2"] = {"by_repo": {"01-api": 1}}
        for key, record in (("fe", fe), ("backend_b", backend)):
            worker.write_json(os.path.join(out, "final-%s.json" % key), dict(record, finalize_error="ValueError('synthetic')"))

        state, p = self.go(c)
        self.assertEqual(state, "done")
        with self.subTest(source="fe"):
            F = p["categories"]["F"]
            self.assertEqual(F["byTech"]["React"], NULL1)
            self.assertEqual(F["byKind"]["frontend_framework"], NULL1)
            self.assertNotIn("React", p["detectable"]["F"])
        with self.subTest(source="backend_b"):
            self.assertEqual(p["categories"]["B"]["byBranch"]["realtime"], NULL1)
            self.assertEqual(self.virtual_pids(), [])

    def test_finalize_error_makes_backend_gate_shortcut_unknown(self):
        c = self.prepare(PEOPLE + [("s3", S3_LIB)], LINES)
        self.assertIsNotNone(c.p1["categories"]["B"]["lv"])
        path = os.path.join(c.home, "out", "P01", "final-backend_a.json")
        record = out_json(c.home, "vars-backend_a.json")
        worker.write_json(path, dict(record, finalize_error="ValueError('synthetic')"))

        state, p = self.go(c)
        self.assertEqual(state, "done")
        self.assertEqual(p["categories"]["B"]["byTech"]["S3"], NULL1)
        self.assertEqual(p["categories"]["B"]["byTech"]["Express"], NULL1)
        self.assertNotIn("S3", p["detectable"]["B"])
        self.assertEqual(self.virtual_pids(), [])

    def test_timeouts_cut_and_keep_unknown(self):   # 판정(고침 1): TIMED_OUT 갈래
        # 꼬리표 시간 상한 → cut, 1단계 값 그대로
        c = self.prepare(PEOPLE[:2], LINES, sub="t-tags")
        self.fake["techtags.py"] = [(False, analyze.TIMED_OUT)]
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual((state, p["phase2"], p["usedTechs"], p["detectable"]), ("cut", "cut", [], {}))
        self.assertEqual(p["categories"], c.p1["categories"])
        # 값싼 계산 시간 상한 → fixed 칸과 null 칸을 쓰고 cut(usedTechs·detectable도 씀)
        c = self.prepare(PEOPLE[:2], LINES, sub="t-cheap")
        self.fake["subset.py"] = [(False, analyze.TIMED_OUT)]
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual((state, p["phase2"]), ("cut", "cut"))
        D_ = p["categories"]["D"]
        self.assertEqual((D_["byTech"]["MongoDB"], D_["byKind"]["rdbms"]), (NULL1, phase2.ZERO_ENTRY))
        self.assertEqual(p["categories"]["B"]["byTech"]["Express"], NULL1)
        self.assertIn("Express", p["usedTechs"])
        self.assertNotIn("MongoDB", p["detectable"]["D"])
        self.assertIn("MySQL", p["detectable"]["D"])
        # 꼬리표 뒤 남은 시간이 없음(left() ≤ 0): subset을 부르지 않고 같은 cut
        c = self.prepare(PEOPLE[:2], LINES, sub="t-left")
        n = len(self.calls)

        def clock():
            return 601.0 if any(s == "techtags.py" for s, _ in self.calls[n:]) else 0.0

        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c, clock=clock)
        self.assertEqual((state, p["phase2"]), ("cut", "cut"))
        self.assertNotIn("subset.py", [s for s, _ in self.calls[n:]])
        self.assertEqual(p["categories"]["D"]["byTech"]["MongoDB"], NULL1)
        self.assertIn("MySQL", p["detectable"]["D"])
        # 묶음 단계 시간 상한: 그 묶음만 null, 시간이 남았으면 다음 묶음
        c = self.prepare(PEOPLE[:2], LINES, sub="t-batch")
        self.fake["cat_backend_a.py"] = [(False, analyze.TIMED_OUT)]
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual(state, "done")
        B = p["categories"]["B"]
        self.assertEqual((B["byTech"]["Express"], B["byLanguage"]["JavaScript"]), (NULL1, NULL1))
        self.assertIsNotNone(B["byTech"]["FastAPI"]["lv"])

    def test_plan_names_without_units_have_no_cell(self):   # 판정: 단위가 없는 이름은 쓰지 않은 이름(칸 없음), 종류·갈래는 0
        D = defs.load(self.mini)
        tags = self._tags2(used={"B": {"S3": []}, "D": {"MongoDB": []}}, languages={"Go": []}, usedTechs=[],
                           kinds={"D": {"nosql": []}}, branches={"B": {"async": []}})
        cheap, fixed, queue = phase2.plan(tags, {"categories": {"L": {"languages": {}}, "B": {"lv": 1.0, "unknown": 0}}},
                                          collections.Counter({("byTech", "B", "S3"): 1}), D)
        self.assertEqual([k for k in fixed if k[2] in ("S3", "MongoDB", "Go")], [])
        self.assertTrue(all(e["units"] for e in cheap))                                    # 빈 단위는 subset에 보내지 않는다
        self.assertEqual((queue, cheap), ([], []))
        self.assertEqual(fixed[("byKind", "D", "nosql")], phase2.ZERO_ENTRY)
        self.assertEqual(fixed[("byBranch", "B", "async")], phase2.ZERO_ENTRY)            # B 갈래도 빈 단위는 0(repos 0)

    def test_subset_failure_leaves_batch_unknown(self):   # 판정: subset CLI가 rc ≠ 0이면 그 부름의 칸은 모두 모름
        c = self.prepare(PEOPLE[:2], LINES, sub="batch-fail")
        self.fake["subset.py"] = [None, (False, "Traceback ... rc 1")]                     # 값싼 계산은 진짜, 첫 묶음(01-api)의 subset만 실패
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual(state, "done")                                                   # 다음 묶음으로 간다
        B = p["categories"]["B"]
        self.assertEqual((B["byTech"]["Express"], B["byLanguage"]["JavaScript"]), (NULL1, NULL1))
        self.assertIsNotNone(B["byTech"]["FastAPI"]["lv"])
        self.assertNotIn("Express", p["detectable"]["B"])
        self.assertIn("FastAPI", p["detectable"]["B"])
        # 값싼 계산의 subset이 rc ≠ 0: skipped(1단계 값 그대로, 이름 칸·usedTechs·detectable 없음 → 이름 줄은 모름)
        c = self.prepare(PEOPLE[:2], LINES, sub="cheap-fail")
        self.fake["subset.py"] = [(False, "Traceback ... rc 1")]
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual((state, p["phase2"], p["usedTechs"], p["detectable"]), ("skipped", "skipped", [], {}))
        self.assertEqual(p["categories"], c.p1["categories"])

    def test_unknown_deploy_target_makes_cloud_names_unknown(self):
        # 판정: 꼬리표 unknownTarget.O(배포 대상을 모르는 배포 항목의 단위, ssh·scp·self-hosted)가 비지 않으면 O에서 쓰지 않은 cloud 종류
        # 이름(정의 members)은 detectable.O에서 빼고 O 0 칸도 두지 않는다(그 AWS 줄은 0이 아니라 모름). 쓴 cloud 이름이 O에 없으면
        # byKind.O.cloud는 모름(repos = 그 단위 수). 키가 없거나 빈 목록이면 그대로다
        D = defs.load(self.mini)
        self.assertEqual(D.kinds["cloud"]["members"], ["AWS", "S3"])
        prof = {"categories": {"L": {"languages": {}}, "B": {"lv": 0.0, "unknown": 0}}}
        empty = {"categories": {"O": {"byTech": {}, "byLanguage": {}}}}
        base = self._tags2(detectable={"O": ["AWS", "Docker", "S3"], "B": ["S3"]})
        for tags in (base, dict(base, unknownTarget={"O": []})):
            fixed = phase2.plan(tags, prof, collections.Counter(), D)[1]
            self.assertEqual((fixed[("byTech", "O", "S3")], fixed[("byKind", "O", "cloud")]), (phase2.ZERO_ENTRY, phase2.ZERO_ENTRY))
            self.assertEqual(phase2.detectable(tags, empty, D)["O"], ["AWS", "Docker", "S3"])
        tags = dict(base, unknownTarget={"O": ["r1", "r2"]})
        fixed = phase2.plan(tags, prof, collections.Counter(), D)[1]
        self.assertNotIn(("byTech", "O", "S3"), fixed)                                    # 칸 없음 + usedTechs → 웹 W1 모름
        self.assertEqual(fixed[("byKind", "O", "cloud")], {"lv": None, "unknown": 0, "repos": 2})
        self.assertEqual(fixed[("byKind", "O", "container")], phase2.ZERO_ENTRY)          # cloud 밖 종류는 그대로
        self.assertEqual(phase2.detectable(tags, empty, D)["O"], ["Docker"])
        used_aws = dict(tags, used={"B": {"S3": ["r1"]}, "O": {"AWS": ["r1"]}},          # O에서 쓴 cloud 이름은 그 근거로 센다
                        kinds={"O": {"cloud": ["r1"]}})                                   # (꼬리표 kinds = 쓴 단위의 합집합)
        cheap, fixed, _ = phase2.plan(used_aws, prof, collections.Counter(), D)
        self.assertIn(["byKind", "O", "cloud"], [e["id"] for e in cheap])
        self.assertNotIn(("byKind", "O", "cloud"), fixed)
        box = {"categories": {"O": {"byTech": {"AWS": {"lv": 1.5, "unknown": 0, "repos": 1}}, "byLanguage": {}}}}
        self.assertEqual(phase2.detectable(used_aws, box, D)["O"], ["AWS", "Docker"])

    def test_ssh_deploy_tags_reach_final_profile(self):
        # S3 SDK는 B에서만 사용. SSH로 배포한 호스트가 어느 클라우드인지는 알 수 없다.
        workflow = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
                    "      - run: ssh ship@target systemctl restart app\n")
        commits = S3_LIB + [(OWN, "ship", {".github/workflows/ship.yml": workflow}, "2026-02-09")]
        c = self.prepare([("ship", commits)], [])

        def check_tags():
            tags = out_json(c.home, "tags.json")
            self.assertEqual(tags["unknownTarget"]["O"], ["01-ship"])
            self.assertEqual(tags["used"]["O"], {"GitHub Actions": ["01-ship"]})
            self.assertIn("S3", tags["used"]["B"])

        self.after["techtags.py"] = check_tags
        state, p = self.go(c)
        self.assertEqual((state, p["phase2"]), ("done", "done"))
        o = p["categories"]["O"]
        self.assertEqual(o["byKind"]["cloud"], NULL1)
        self.assertFalse({"AWS", "S3", "Vercel"} & set(o["byTech"]))
        self.assertGreater(o["byTech"]["GitHub Actions"]["lv"], 0)
        self.assertFalse({"AWS", "S3"} & set(p["detectable"]["O"]))
        self.assertIn("S3", p["usedTechs"])
        self.assertNotIn("Vercel", p["usedTechs"])
        self.assertIn("Vercel", p["detectable"]["O"])

    def test_plan_l_kind_follows_l_lv(self):   # 판정(B10 검토): 언어가 없으면 L lv null → null(모름), 수일 때만 0.0
        D = defs.load(self.mini)
        tags = self._tags2(kinds={"L": {"language": ["r1", "r2"]}})

        def l_kind(L):
            fixed = phase2.plan(tags, {"categories": {"L": L, "B": {"lv": 0.0, "unknown": 0}}}, collections.Counter(), D)[1]
            return fixed[("byKind", "L", "language")]

        self.assertEqual(l_kind({"lv": None, "unknown": 0, "languages": {}}), {"lv": None, "unknown": 0, "repos": 2})
        self.assertEqual(l_kind({"lv": 0.0, "unknown": 0, "languages": {}}), {"lv": 0.0, "unknown": 0, "repos": 2})
        self.assertEqual(l_kind({"lv": 3.3, "unknown": 0, "languages": {"Go": 2.0, "Java": 3.3}}), {"lv": 3.3, "unknown": 0, "repos": 2})

    def test_make_virtual_filters_monorepo_folders(self):   # R20
        root = os.path.join(self.tmp, "mono")
        os.makedirs(root)
        home = build_person(root, [("mono", MONO)])
        run_rules(home)
        run_s2(home, "techtags.py", self.mini)
        tags = out_json(home, "tags.json")
        self.assertEqual(tags["units"], {"01-mono": ["01-mono/py", "01-mono/svc"]})
        phase2.make_virtual(home, "P02", ["01-mono/svc"], tags)
        rec = read_json(os.path.join(home, "index", "P02", "01-mono.json"))
        self.assertTrue(rec["files"] and all(f["path"].startswith("svc/") for f in rec["files"]))
        self.assertTrue(rec["commits"] and all(x["path"].startswith("svc/") for c in rec["commits"] for x in c["files"]))
        person = read_json(os.path.join(home, "index", "P02", "person.json"))
        self.assertEqual((person["pid"], person["repo_keys"]), ("P02", ["01-mono"]))
        phase2.make_virtual(home, "P03", ["01-mono/py", "01-mono/svc"], tags)
        self.assertEqual(read_json(os.path.join(home, "index", "P03", "01-mono.json")),
                         read_json(os.path.join(home, "index", "P01", "01-mono.json")))   # 모든 단위 = 그대로
        self.assertTrue(os.path.samefile(os.path.join(home, "index", "P03", "01-mono.json"),
                                         os.path.join(home, "index", "P01", "01-mono.json")))   # hard link
        # 합성 색인: 공유 파일(01-x의 README.md: 어느 빌드 폴더에도 없음)은 남는다. git이 따옴표로 감싼 경로("…")는 어느 단위인지
        # 몰라 그 항목과 커밋을 남긴다(02-z는 루트도 빌드 폴더라 따옴표 경로가 루트 단위로 읽힐 수 있다). 파일 항목이 없는 커밋은 뺀다
        syn = os.path.join(self.tmp, "syn")
        idx = os.path.join(syn, "index", "P01")
        os.makedirs(idx)
        worker.write_json(os.path.join(idx, "person.json"),
                          {"pid": "P01", "login": "tester", "role": None, "level": None, "repo_keys": ["01-x", "02-y", "03-z"]})
        worker.write_json(os.path.join(idx, "01-x.json"), {
            "key": "01-x", "files": [{"path": "api/a.js"}, {"path": "web/b.js"}, {"path": "README.md"}],
            "commits": [{"sha": "1", "files": [{"path": "api/a.js"}]}, {"sha": "2", "files": [{"path": "web/b.js"}]},
                        {"sha": "3", "files": []}]})
        worker.write_json(os.path.join(idx, "02-y.json"), {"key": "02-y", "files": [], "commits": []})
        worker.write_json(os.path.join(idx, "03-z.json"), {
            "key": "03-z", "files": [{"path": "main.py"}, {"path": "web/b.js"}],
            "commits": [{"sha": "5", "files": [{"path": "main.py"}]}, {"sha": "6", "files": [{"path": '"main\\"x.py"'}, {"path": "main.py"}]},
                        {"sha": "7", "files": [{"path": "web/b.js"}]}]})
        syn_tags = {"units": {"01-x": ["01-x/api", "01-x/web"], "02-y": ["02-y"], "03-z": ["03-z", "03-z/web"]},
                    "folders": {"01-x/api": "api", "01-x/web": "web", "02-y": "", "03-z": "", "03-z/web": "web"}}
        phase2.make_virtual(syn, "P02", ["01-x/api", "03-z/web"], syn_tags)
        x, z = (read_json(os.path.join(syn, "index", "P02", k + ".json")) for k in ("01-x", "03-z"))
        self.assertEqual([f["path"] for f in x["files"]], ["api/a.js", "README.md"])
        self.assertEqual([(c["sha"], [p["path"] for p in c["files"]]) for c in x["commits"]], [("1", ["api/a.js"])])
        self.assertEqual([f["path"] for f in z["files"]], ["web/b.js"])
        self.assertEqual([(c["sha"], [p["path"] for p in c["files"]]) for c in z["commits"]],
                         [("6", ['"main\\"x.py"']), ("7", ["web/b.js"])])
        self.assertEqual(read_json(os.path.join(syn, "index", "P02", "person.json"))["repo_keys"], ["01-x", "03-z"])

    def test_monorepo_backend_by_folder(self):   # R20: B는 빌드 폴더마다 따로 잰다
        made = {}
        state, p = self.run_phase2([("mono", MONO)], LINES, spy_virtual=made)
        self.assertEqual(state, "done")
        self.assertEqual(sorted(made.values()), [["01-mono/py"], ["01-mono/svc"]])
        B = p["categories"]["B"]["byTech"]
        self.assertEqual((B["Express"]["repos"], B["FastAPI"]["repos"]), (1, 1))
        self.assertIsNotNone(B["Express"]["lv"])
        self.assertIsNotNone(B["FastAPI"]["lv"])

    def test_cut_and_skip_keep_unfinished_names_unknown(self):
        # 꼬리표 전(step start)에 잘림(작업자 cut, 쓴 시간이 이미 상한): phase2만 cut, 칸·usedTechs·detectable은 1단계 그대로
        c = self.prepare(PEOPLE[:2], LINES, sub="start")
        phase2.cut(c.home, c.profile, worker.write_json)
        p = read_json(c.profile)
        self.assertEqual((p["phase2"], p["usedTechs"], p["detectable"]), ("cut", [], {}))
        self.assertEqual(p["categories"], c.p1["categories"])
        self.assertFalse(os.path.exists(c.home))
        c = self.prepare(PEOPLE[:2], LINES, sub="spent")
        st = read_json(os.path.join(c.home, analyze.PHASE2_STATE))
        worker.write_json(os.path.join(c.home, analyze.PHASE2_STATE), dict(st, usedS=phase2.BUDGET_S))
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual((state, p["phase2"], p["usedTechs"], p["detectable"]), ("cut", "cut", [], {}))
        self.assertEqual(p["categories"], c.p1["categories"])
        self.assertNotIn("techtags.py", [s for s, _ in self.calls])
        # 꼬리표가 시간 상한 말고 실패(정의 파일 없음): skipped, 1단계 값 그대로
        c = self.prepare(PEOPLE[:2], LINES, sub="skip")
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c, defs_path=os.path.join(self.tmp, "no-such-defs.json"))
        self.assertEqual((state, p["phase2"], p["usedTechs"], p["detectable"]), ("skipped", "skipped", [], {}))
        self.assertEqual(p["categories"], c.p1["categories"])
        self.assertFalse(os.path.exists(c.home))
        # 첫 B 묶음 앞에서 멈춘 뒤(step backend) 잘림: 값싼 칸은 값, 줄의 B 칸은 null이고 detectable에 없음
        c = self.prepare(PEOPLE[:2], LINES, sub="backend")
        self.assertEqual(self.go(c, should_yield=lambda: True)[0], "paused")
        phase2.cut(c.home, c.profile, worker.write_json)
        p = read_json(c.profile)
        self.assertEqual(p["phase2"], "cut")
        self.assertEqual(p["categories"]["B"]["byTech"]["Express"], NULL1)
        self.assertNotIn("Express", p["detectable"]["B"])
        self.assertIn("Spring Boot", p["detectable"]["B"])
        self.assertIsNotNone(p["categories"]["D"]["byTech"]["MongoDB"]["lv"])
        self.assertIn("Express", p["usedTechs"])
        self.assertFalse(os.path.exists(c.home))
        self.assertEqual(self.virtual_pids(), [])

    def test_missing_tags_on_backend_resume_preserves_applied_cells(self):
        c = self.prepare(PEOPLE[:2], LINES)
        state, partial = self.go(c, should_yield=lambda: True)
        self.assertEqual(state, "paused")
        os.remove(os.path.join(c.home, "out", "P01", "tags.json"))
        with self.assertLogs("phase2", "WARNING"):
            state, p = self.go(c)
        self.assertEqual((state, p["phase2"], p["usedTechs"], p["detectable"]), ("cut", "cut", [], {}))
        self.assertEqual(p["categories"], partial["categories"])
        self.assertIsNotNone(p["categories"]["D"]["byTech"]["MongoDB"]["lv"])
        self.assertFalse(os.path.exists(c.home))

    def test_pending_oldest_first(self):
        work = os.path.join(self.tmp, "work")
        for name, at in (("a", "2026-11-29T00:00:02Z"), ("b", "2026-11-29T00:00:01Z")):
            os.makedirs(os.path.join(work, name))
            worker.write_json(os.path.join(work, name, analyze.PHASE2_STATE),
                              {"schema": analyze.PHASE2_SCHEMA, "jobId": str(uuid.uuid4()), "namespace": "staging",
                               "subjectId": "user-" + name, "queuedAt": at, "usedS": 0, "step": "start", "queue": [], "next": 0})
        os.makedirs(os.path.join(work, "c"))                                             # 상태 파일 없음
        os.makedirs(os.path.join(work, "d"))
        with open(os.path.join(work, "d", analyze.PHASE2_STATE), "w", encoding="utf-8") as f:
            f.write("{")
        got = phase2.pending(work)
        self.assertEqual([os.path.basename(h) for h, _ in got], ["b", "a"])
        self.assertEqual(got[0][1]["subjectId"], "user-b")
        self.assertEqual(phase2.pending(os.path.join(self.tmp, "none")), [])

    def test_contract_documents_phase2(self):
        with open(CONTRACT, encoding="utf-8") as f:
            text = f.read()
        head = "## 기술별 계산 (2단계)"
        self.assertIn(head, text)
        section = text.split(head, 1)[1].split("\n## ", 1)[0]
        for word in ("10분", "cut", "skipped", "빌드 폴더", "「Claude 임시값」", "null"):
            self.assertIn(word, section)


if __name__ == "__main__":
    unittest.main()

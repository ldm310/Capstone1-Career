"""프로필 2판 1단계(analyze, B10) 시험. 2026-11-29.

- 준비는 test_analyze와 같다(127.0.0.1 가짜 GitHub API, 이 시험이 git으로 만든 합성 레포, 넉넉한 디스크 여유). AnalyzeTest의 준비
  함수를 빌려 쓴다(그 클래스를 물려받지 않으므로 그 시험들은 여기서 다시 돌지 않는다). s2lib도 test_analyze처럼 먼저 불러 둔다.
- 정의는 합성 정의(s2fixture.MINI_DEFS, 판 MINI_VERSION)다. 진짜 defs/techs.json이 아니다.
- 받은 레포의 코드는 실행하지 않는다(s2 단계는 git으로 읽기만 한다).
"""
import json
import os
import re
import sys
import time
import unittest
from unittest import mock

import test_analyze as TA
from s2fixture import MINI_VERSION, write_mini_defs
from test_analyze import setUpModule  # noqa: F401  s2lib를 임시 작업 폴더로 먼저 불러 둔다(test_analyze 머리 설명)

analyze = TA.analyze
NULL = {"lv": None, "unknown": 0, "repos": 0}
CONTRACT = os.path.join(TA.HERE, "..", "CONTRACT.md")
ISO_Z = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"
# argv를 LV_S2_HOME/argv.json에 남기는 단계 흉내(run_step의 argv를 본다)
PROBE_ARGV = r"""
import json, os, sys
with open(os.path.join(os.environ["LV_S2_HOME"], "argv.json"), "w", encoding="utf-8") as f:
    json.dump(sys.argv[1:], f)
"""


def cell(value, stage, unknown=False):
    return {"value": value, "stage": stage, "unknown": unknown}


class ProfileV2Test(unittest.TestCase):
    # AnalyzeTest의 준비 함수만 빌린다(모듈 이름으로 그 클래스를 두면 unittest가 그 시험들을 여기서도 돌린다)
    setUp = TA.AnalyzeTest.setUp
    _restore_env = staticmethod(TA.AnalyzeTest._restore_env)
    make_src, user, owned, account = TA.AnalyzeTest.make_src, TA.AnalyzeTest.user, TA.AnalyzeTest.owned, TA.AnalyzeTest.account
    home, check_profile = TA.AnalyzeTest.home, TA.AnalyzeTest.check_profile

    def analyze_demo(self, **kw):
        """test_analyze_end_to_end_synthetic와 같은 계정·레포(tester/demo, PY_COMMITS)를 분석한다. -> (job, profile)"""
        self.account(["tester/demo"])
        clone = TA.LocalClone({"tester/demo": self.make_src("demo", TA.PY_COMMITS)}, self.genv)
        job = TA.new_job()
        return job, analyze.analyze(job, self.work, time.time() + 1200, TA.Progress(), clone_fn=clone, **kw)

    def test_phase1_profile_v2_shape(self):
        job, p = self.analyze_demo(defs_path=write_mini_defs(self.tmp))
        self.check_profile(p, job)
        self.assertEqual((p["schema"], p["phase2"], p["usedTechs"], p["detectable"]), ("lv-stat-profile/2", "skipped", [], {}))
        self.assertEqual(p["dictVersion"], MINI_VERSION)
        self.assertEqual(p["aiTool"], {"prStage": 0, "trace": False})
        cats = p["categories"]
        L = cats["L"]
        self.assertEqual(L["variables"]["prog.commits:Python"], {"value": 3, "stage": 1, "unknown": False})
        # L byKind.language는 1단계에도 값이다: 구성 언어의 L LV 중 최고(2단계가 쓰는 칸과 같은 값, 판정 Task 30 F2)
        self.assertEqual(L["languages"], {"Python": 1.3})
        self.assertEqual(L["byKind"], {"language": {"lv": 1.3, "unknown": 0, "repos": 0}})
        self.assertEqual((L["byTech"], L["byBranch"]), ({}, {}))
        self.assertEqual(cats["D"]["byKind"], {k: NULL for k in ("baas", "nosql", "rdbms")})
        self.assertEqual(cats["A"]["byKind"], {"llm_api": NULL})        # ai_tool은 줄 규칙 7이 맡아 칸이 없다
        self.assertEqual(cats["O"]["byKind"], {k: NULL for k in ("cloud", "serverless", "container", "ci")})
        self.assertEqual(cats["F"]["byKind"], {k: NULL for k in ("frontend_framework", "mobile_framework", "baas")})
        self.assertEqual(cats["E"]["byKind"], {})                        # 합성 정의에 E 종류가 없다
        self.assertEqual(cats["B"]["byBranch"], {b: NULL for b in ("async", "batch", "realtime", "external")})
        self.assertEqual(cats["F"]["byBranch"].keys(), {"external", "mobile"})
        self.assertEqual(cats["E"]["byBranch"], {"dataplatform": NULL})
        self.assertEqual(cats["A"]["byBranch"].keys(), {"llm", "ml", "finetune_serving", "mlops", "vision"})
        self.assertEqual(cats["O"]["byBranch"], {})
        self.assertNotIn("byLanguage", L)
        self.assertEqual(cats["B"]["byLanguage"], {})
        for code, c in cats.items():
            self.assertEqual(c["byTech"], {}, code)                       # 기술별 값은 2단계가 쓴다
            if code != "L":
                self.assertEqual(c["byLanguage"], {}, code)
        self.assertEqual(cats["O"]["variables"].keys(), {"deploy.repos", "deploy.period"})
        self.assertEqual(cats["B"]["variables"]["backend.gate"]["stage"], None)   # 백엔드 성분은 단계가 없다
        json.dumps(p, allow_nan=False)
        self.assertFalse(os.path.exists(self.home(job)))                # phase2가 거짓이면 작업 폴더를 지운다

    def test_l_kind_without_languages_follows_l_lv(self):
        # 언어가 하나도 없으면 L byKind.language는 L lv를 따른다(판정 Task 25 고침 1): L lv가 null(final-prog가 없거나 깨짐)이면
        # null(모름), 확인된 0.0이면 0.0이다. 거짓 0을 내지 않는다(줄 규칙 4번이 그 줄을 0으로 읽지 않게).
        D = analyze._defs(write_mini_defs(self.tmp))
        cats = {c: {"name": TA.NAMES[c], "lv": None, "unknown": 0} for c in analyze.CODES}
        cats["L"].update(languages={}, best=None)
        cats["B"]["note"] = "백엔드 게이트를 판정하지 못함"
        p = analyze.profile_v2(TA.new_job(), "tester", {"found": 1, "analyzed": 1, "failed": 0, "notes": []}, cats,
                               {c: {} for c in analyze.CODES}, {"prStage": 0, "trace": None}, D, "skipped")
        self.assertEqual(p["categories"]["L"]["byKind"], {"language": {"lv": None, "unknown": 0, "repos": 0}})
        self.assertEqual(p["aiTool"], {"prStage": 0, "trace": None})    # 확인하지 못한 흔적은 null 그대로
        cats["L"]["lv"] = 0.0                                             # prog 파일은 있는데 언어가 하나도 없음(calc 0.0)
        p = analyze.profile_v2(TA.new_job(), "tester", {"found": 1, "analyzed": 1, "failed": 0, "notes": []}, cats,
                               {c: {} for c in analyze.CODES}, {"prStage": 0, "trace": None}, D, "skipped")
        self.assertEqual(p["categories"]["L"]["byKind"], {"language": {"lv": 0.0, "unknown": 0, "repos": 0}})
        cats["L"].update(languages={"Go": 2.0, "Java": 3.3}, best="Java", lv=3.3)
        p = analyze.profile_v2(TA.new_job(), "tester", {"found": 1, "analyzed": 1, "failed": 0, "notes": []}, cats,
                               {c: {} for c in analyze.CODES}, {"prStage": 0, "trace": None}, D, "running")
        self.assertEqual((p["phase2"], p["categories"]["L"]["byKind"]["language"]["lv"]), ("running", 3.3))

    def test_phase2_keeps_work_folder_and_state(self):
        job, p = self.analyze_demo(phase2=True, defs_path=write_mini_defs(self.tmp))
        self.check_profile(p, job)
        self.assertEqual(p["phase2"], "running")
        self.assertEqual(analyze.PHASE2_STATE, "phase2.json")
        st = TA.read_json(os.path.join(self.home(job), analyze.PHASE2_STATE))
        self.assertEqual({k: st[k] for k in ("schema", "jobId", "usedS", "step", "queue", "next")},
                         {"schema": "lv-stat-phase2/1", "jobId": job["id"], "usedS": 0, "step": "start", "queue": [], "next": 0})
        self.assertEqual(set(st), {"schema", "jobId", "namespace", "subjectId", "queuedAt", "usedS", "step", "queue", "next"})
        self.assertEqual((st["namespace"], st["subjectId"]), (job["namespace"], job["subjectId"]))
        self.assertRegex(st["queuedAt"], ISO_Z)
        self.assertEqual(os.stat(os.path.join(self.home(job), analyze.PHASE2_STATE)).st_mode & 0o777, 0o600)
        self.assertTrue(os.path.isfile(os.path.join(self.home(job), "out", "P01", "final-prog.json")))   # 2단계 재료가 남음
        self.assertEqual([n for n in os.listdir(self.home(job)) if "phase2" in n], ["phase2.json"])   # 임시 파일이 남지 않음

    def test_phase2_state_uses_the_atomic_writer(self):
        # phase2.json은 lines.write_json(같은 폴더 mkstemp 임시 파일 → fsync → os.replace, 실패하면 임시 파일을 지움)으로 쓴다.
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        job = TA.new_job()
        with mock.patch.object(analyze.lines, "write_json", wraps=analyze.lines.write_json) as w:
            analyze._write_phase2(home, job)
        self.assertEqual(w.call_count, 1)
        self.assertEqual(w.call_args.args[0], os.path.join(home, analyze.PHASE2_STATE))
        self.assertEqual(TA.read_json(os.path.join(home, analyze.PHASE2_STATE))["jobId"], job["id"])
        self.assertEqual(os.listdir(home), [analyze.PHASE2_STATE])        # 임시 파일이 남지 않음

    def test_phase2_failure_still_removes_folder(self):
        self.user()
        self.owned([])
        self.api.routes[TA.PR_SEARCH] = (200, dict(total_count=1, incomplete_results=True, items=[]), {})
        job = TA.new_job()
        with self.assertRaisesRegex(analyze.UserError, "끝까지 확인하지 못했습니다"):
            analyze.analyze(job, self.work, time.time() + 1200, TA.Progress(), clone_fn=TA.LocalClone({}, self.genv),
                            phase2=True, defs_path=write_mini_defs(self.tmp))
        self.assertIn(TA.PR_SEARCH, self.api.seen)
        self.assertFalse(os.path.exists(self.home(job)))

    def test_unreadable_defs_fail_before_any_work(self):
        # 정의 파일을 읽지 못하면 분석 오류다(DefsError). GitHub를 부르거나 작업 폴더를 만들기 전에 멈춘다.
        bad = os.path.join(self.tmp, "broken-techs.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{")
        job = TA.new_job()
        clone = TA.LocalClone({}, self.genv)
        for path in (bad, os.path.join(self.tmp, "missing-techs.json")):
            with self.subTest(path=os.path.basename(path)):
                with self.assertRaises(analyze.defs.DefsError):
                    analyze.analyze(job, self.work, time.time() + 1200, TA.Progress(), clone_fn=clone, defs_path=path)
        self.assertFalse(os.path.exists(self.home(job)))
        self.assertEqual((clone.calls, self.api.seen), ([], []))

    def test_defs_read_once_per_path(self):
        first, second = write_mini_defs(os.path.join(self.tmp, "githome")), write_mini_defs(self.tmp)
        real = analyze.defs.load
        with mock.patch.object(analyze.defs, "load", side_effect=real) as load:
            a1, a2, b = analyze._defs(first), analyze._defs(first), analyze._defs(second)
        self.assertIs(a1, a2)
        self.assertEqual([c.args for c in load.call_args_list], [(first,), (second,)])
        self.assertEqual(b.dict_version, MINI_VERSION)

    def test_v2_shape_rejected(self):
        good = {c: {} for c in analyze.CODES}
        good["L"] = {"prog.commits:Python": cell(3, 1)}
        good["B"] = {"backend.gate": cell(None, None, True)}
        ai = {"prStage": 0, "trace": None}
        analyze._v2_check(good, ai)                                       # 맞는 모양은 지난다
        for name, bad in (("stage 7", cell(3, 7)), ('value "x"', cell("x", 1)), ("unknown 1", cell(3, 1, 1)),
                          ("value true", cell(True, 1)), ("stage 1.0", cell(3, 1.0)), ("value nan", cell(float("nan"), 1)),
                          ("extra key", dict(cell(3, 1), note="x")), ("not a dict", [3, 1, False])):
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    analyze._v2_check(dict(good, L={"prog.commits:Python": bad}), ai)
        for name, bad_ai in (("prStage 6", {"prStage": 6, "trace": False}), ("prStage 1.0", {"prStage": 1.0, "trace": False}),
                             ('trace "yes"', {"prStage": 0, "trace": "yes"}), ("no trace", {"prStage": 0}),
                             ("prStage true", {"prStage": True, "trace": False})):
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    analyze._v2_check(good, bad_ai)
        missing = dict(good)
        del missing["A"]
        with self.assertRaises(ValueError):
            analyze._v2_check(missing, ai)                                # 카테고리 일곱이 모두 있어야 한다

    def test_run_step_passes_pid_and_args(self):
        script = os.path.join(self.tmp, "probe_argv.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(PROBE_ARGV)
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        self.assertEqual(analyze.run_step(script, home, 30), (True, ""))
        self.assertEqual(TA.read_json(os.path.join(home, "argv.json")), ["P01"])
        self.assertEqual(analyze.run_step(script, home, 30, pid="P02", args=("req.json", "res.json"))[0], True)
        self.assertEqual(TA.read_json(os.path.join(home, "argv.json")), ["P02", "req.json", "res.json"])

    def test_contract_lists_profile_v2_fields(self):
        with open(CONTRACT, encoding="utf-8") as f:
            text = f.read()
        m = re.search(r"^## profiles/<profileKey>\.json\n(.*?)(?=^## )", text, re.S | re.M)
        self.assertIsNotNone(m, "CONTRACT.md에 '## profiles/<profileKey>.json' 절이 있다")
        section = m.group(1)
        self.assertIn('"schema": "lv-stat-profile/2"', section)
        self.assertIn('"method": "lv-stat-s2-20261128"', section)
        for name in ("dictVersion", "phase2", "usedTechs", "detectable", "aiTool", "variables", "byTech", "byKind", "byBranch",
                     "byLanguage"):
            self.assertIn(name, section, name)
        for state in ("running", "done", "cut", "skipped"):
            self.assertIn("`%s`" % state, section, state)
        # 1단계 byKind 칸이 lv null이라고 적은 웹 보충 W2·W6도 L byKind.language 예외를 적는다(Task 25 고침 1)
        for rule in ("W2", "W6"):
            line = re.search(r"^- %s: .*$" % rule, text, re.M)
            self.assertIsNotNone(line, rule)
            self.assertIn("`byKind.language`", line.group(0), rule)


if __name__ == "__main__":
    sys.exit(unittest.main())

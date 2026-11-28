"""백그라운드 작업 갈래(WAS4 branches, 2판 고침 1 · 부록 A 49번 '나눠야 함') 시험.

- 합성 사람(s2fixture.build_person)의 레포 api(s2fixture.express_api): Express·Mongoose API(GET 라우트 60개가 Item.find로 DB까지
  이어짐)에 node-cron 정해진 시간 작업(cron.schedule)과 bull 큐 작업(new Queue + q.process)을 둔다. 작업 몸통은 Item.deleteMany이고,
  fail이면 try/catch로 감싼다.
- cat_backend_a.py와 LLM 보충을 끈 마무리(s2_final.py)를 돌린 뒤 final-backend_a.json의 backend.was.WAS4를 본다.
  WAS4 점수가 1일 때만 detail_by_repo[레포].branches가 있다: 실패 처리까지 한 작업 등록의 갈래('async'·'schedule')를 정렬한 목록이다.
  점수가 0이면 그 칸이 없다. 실패 처리가 없는 등록의 갈래는 점수가 1이어도 넣지 않는다. 점수·만점·상태는 그대로다.
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import shutil
import tempfile
import unittest

from s2fixture import build_person, express_api, out_json, run_s2


class Was4BranchesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-was4-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_a(self, **kw):
        home = build_person(self.tmp, [("api", express_api(**kw))]); run_s2(home, "cat_backend_a.py"); run_s2(home, "s2_final.py")
        return out_json(home, "final-backend_a.json")["variables"]

    def test_schedule_and_async(self):
        V = self.run_a()
        self.assertTrue(V["backend.gate"]["by_repo"]["01-api"]["pass_"])
        self.assertEqual(V["backend.was.WAS4"]["by_repo"]["01-api"]["score"], 1)
        self.assertEqual(V["backend.was.WAS4"]["detail_by_repo"]["01-api"]["branches"], ["async", "schedule"])

    def test_schedule_only(self):
        self.assertEqual(self.run_a(queue=False)["backend.was.WAS4"]["detail_by_repo"]["01-api"]["branches"], ["schedule"])

    def test_no_failure_handling_no_branch(self):
        w = self.run_a(fail=False)["backend.was.WAS4"]
        self.assertEqual(w["by_repo"]["01-api"]["score"], 0)
        self.assertNotIn("branches", w.get("detail_by_repo", {}).get("01-api", {}))

    def test_job_without_failure_handling_gives_no_branch(self):
        # 정해진 시간 작업만 try/catch로 감싸고, 그 뒤의 큐 작업은 감싸지 않는다(큐 작업 등록 뒤 40줄 안에 실패 처리가 없음).
        # 점수는 1이고 등록은 2개지만, 갈래는 실패 처리까지 한 등록(정해진 시간 작업)의 것뿐이다.
        sched = express_api(queue=False)[0][2]["server.js"]                  # 라우트 + 정해진 시간 작업(try/catch) + app.listen
        plain = express_api(schedule=False, fail=False)[0][2]["server.js"]   # 라우트 + 큐 작업(실패 처리 없음) + app.listen
        js = sched[:sched.index("app.listen(")] + plain[plain.index("const q = new Queue("):]
        email, subject, files, day = express_api()[0]
        home = build_person(self.tmp, [("api", [(email, subject, dict(files, **{"server.js": js}), day)])])
        run_s2(home, "cat_backend_a.py"); run_s2(home, "s2_final.py")
        w = out_json(home, "final-backend_a.json")["variables"]["backend.was.WAS4"]
        self.assertEqual(w["by_repo"]["01-api"]["score"], 1)
        self.assertEqual(w["detail_by_repo"]["01-api"]["jobs"], 2)
        self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["schedule"])


if __name__ == "__main__":
    unittest.main()

"""백그라운드 작업 갈래(WAS4 branches, 2판 고침 1 · 부록 A 49번 '나눠야 함') 시험.

- 합성 사람(s2fixture.build_person)의 레포 api(s2fixture.express_api): Express·Mongoose API(GET 라우트 60개가 Item.find로 DB까지
  이어짐)에 node-cron 정해진 시간 작업(cron.schedule)과 bull 큐 작업(new Queue + q.process)을 둔다. 작업 몸통은 Item.deleteMany이고,
  fail이면 try/catch로 감싼다. Celery beat는 s2fixture.celery_api(Django·Celery), Spring 작업은 s2fixture.spring_api로 만든다.
- cat_backend_a.py와 LLM 보충을 끈 마무리(s2_final.py)를 돌린 뒤 final-backend_a.json의 backend.was.WAS4를 본다.
  WAS4 점수가 1일 때만 detail_by_repo[레포].branches가 있다: 작업 등록의 갈래('async'·'schedule')를 정렬한 목록이다. 점수가 0이거나
  갈래가 없으면 그 칸이 없다.
  점수·만점·상태·작업 수·instances는 그대로다. 갈래 규칙(컨트롤러 판정 2026-11-29):
  - 'schedule': 내 줄의 정해진 시간 실행 등록(등록 글이 BG_SCHEDULE에 맞음)은 실패 처리가 없어도 넣는다. Django·Celery 설정 파일
    (settings.py·celery.py·settings 패키지)의 내 줄 beat 일정(CELERY_BEAT_SCHEDULE·beat_schedule)도 같다.
  - 'async': 그 밖의 등록은 자기 창에 내 실패 처리가 있을 때만 넣는다. 창은 등록 줄부터 같은 파일의 다음 등록 줄 앞까지(최대 40줄 뒤까지)다.
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import shutil
import tempfile
import unittest

from s2fixture import OTHER, build_person, celery_api, express_api, out_json, run_s2, spring_api


def server_js(**kw):
    """express_api(**kw)의 server.js 글"""
    return express_api(**kw)[0][2]["server.js"]


def with_server_js(js):
    """express_api()의 커밋에서 server.js만 js로 바꾼 커밋 목록"""
    email, subject, files, day = express_api()[0]
    return [(email, subject, dict(files, **{"server.js": js}), day)]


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

    # ---- 컨트롤러 판정(2026-11-29). 아래 시험은 부를 때마다 새 폴더를 쓴다(한 시험에서 여러 번·subTest)
    def final(self, commits):
        """레포 하나(01-api)인 합성 사람으로 cat_backend_a·s2_final을 돌린다. 게이트를 통과해야 한다. -> final-backend_a.json"""
        home = build_person(tempfile.mkdtemp(dir=self.tmp), [("api", commits)]); run_s2(home, "cat_backend_a.py"); run_s2(home, "s2_final.py")
        F = out_json(home, "final-backend_a.json")
        self.assertTrue(F["variables"]["backend.gate"]["by_repo"]["01-api"]["pass_"])
        return F

    def was4(self, commits):
        """-> final-backend_a.json의 backend.was.WAS4(self.final)"""
        return self.final(commits)["variables"]["backend.was.WAS4"]

    def score_jobs(self, w):
        return w["by_repo"]["01-api"]["score"], w["detail_by_repo"]["01-api"]["jobs"]

    def test_celery_beat_in_celery_py_gives_schedule(self):
        # F1 시험 1: proj/celery.py의 app.conf.beat_schedule이 작업 app.tasks.cleanup을 정해진 시간에 돌린다. 실패 처리
        # (autoretry_for·max_retries)는 작업(app/tasks.py의 @shared_task)에 있고 beat 일정의 창에는 없다.
        # 점수 1이고 beat 일정은 내 줄의 정해진 시간 실행 등록이라 'schedule', 작업은 'async'다.
        w = self.was4(celery_api(beat="celery"))
        self.assertEqual(self.score_jobs(w), (1, 2))
        self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["async", "schedule"])
        # beat 일정이 없으면 'schedule'도 없다('schedule'은 beat 일정에서 온다)
        self.assertEqual(self.was4(celery_api(beat=None))["detail_by_repo"]["01-api"]["branches"], ["async"])

    def test_celery_beat_in_settings_gives_schedule(self):
        # F1 시험 2: 같은 beat 일정이 Django 설정의 CELERY_BEAT_SCHEDULE에 있다. settings.py는 설정 파일이라 작업 등록으로 세지 않고
        # (작업 1개) 갈래에만 쓴다. settings 패키지의 base.py는 코드 파일이라 작업 등록이다(작업 2개).
        for beat, jobs in (("settings", 1), ("package", 2)):
            with self.subTest(beat=beat):
                w = self.was4(celery_api(beat=beat))
                self.assertEqual(self.score_jobs(w), (1, jobs))
                self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["async", "schedule"])

    def test_celery_beat_in_someone_elses_lines_gives_no_schedule(self):
        # beat 일정은 내 줄일 때만 센다: 남의 커밋이 beat 일정을 더하면 'schedule'이 없다(작업 등록으로도 세지 않는다).
        mine = celery_api(beat=None)[0]
        for beat, path in (("celery", "proj/celery.py"), ("settings", "proj/settings.py")):
            with self.subTest(beat=beat):
                w = self.was4([mine, (OTHER, "beat", {path: celery_api(beat=beat)[0][2][path]}, "2026-02-05")])
                self.assertEqual(self.score_jobs(w), (1, 1))
                self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["async"])

    def test_celery_beat_at_score_0_gives_no_branch(self):
        # F1 시험 3: 작업에 실패 처리가 없어 점수가 0이면 beat 일정이 있어도 갈래 칸이 없다.
        for beat in ("celery", "settings", "package"):
            with self.subTest(beat=beat):
                w = self.was4(celery_api(beat=beat, retry=False))
                self.assertEqual(w["by_repo"]["01-api"]["score"], 0)
                self.assertNotIn("branches", w.get("detail_by_repo", {}).get("01-api", {}))

    def test_schedule_job_without_failure_handling_then_handled_queue_job(self):
        # F2 탐침 1(실패 처리한 작업이 뒤): 실패 처리 없는 cron.schedule 뒤에 try/catch한 q.process. 큐 작업은 자기 실패 처리로 'async'다.
        # cron.schedule의 창은 q.process 줄 앞에서 끝나 실패 처리가 없지만, 점수 1이고 정해진 시간 실행 등록이라 'schedule'이다(F1 판정).
        cron, queue = server_js(queue=False, fail=False), server_js(schedule=False)
        w = self.was4(with_server_js(cron[:cron.index("app.listen(")] + queue[queue.index("const q = new Queue("):]))
        self.assertEqual(self.score_jobs(w), (1, 2))
        self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["async", "schedule"])

    def test_spring_async_without_failure_handling_then_handled_scheduled(self):
        # F2 탐침 2(실패 처리한 작업이 뒤): 실패 처리 없는 @Async 뒤에 try/catch한 @Scheduled. @Async의 창은 @Scheduled 줄 앞에서
        # 끝나므로 이웃의 catch를 빌리지 않는다. 갈래는 'schedule'뿐이다.
        w = self.was4(spring_api(jobs=(("async", False), ("schedule", True))))
        self.assertEqual(self.score_jobs(w), (1, 2))
        self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["schedule"])

    def test_async_window_ends_before_next_registration_line(self):
        # 실패 처리 없는 q.process 뒤에 실패 처리(.catch)가 등록 줄 자체에 있는 한 줄 cron.schedule. 창은 다음 등록 줄 '앞'에서 끝나므로
        # 그 줄의 .catch는 큐 작업의 것이 아니다. 갈래는 'schedule'뿐이다.
        queue = server_js(schedule=False, fail=False)
        js = queue[:queue.index("app.listen(")] + "cron.schedule('0 * * * *', () => Item.deleteMany({ old: true }).catch(console.error));\napp.listen(3000);\n"
        w = self.was4(with_server_js(js))
        self.assertEqual(self.score_jobs(w), (1, 2))
        self.assertEqual(w["detail_by_repo"]["01-api"]["branches"], ["schedule"])

    def test_async_window_ends_at_registration_line_of_someone_else(self):
        # 내 q.process(실패 처리 없음) 뒤에 남이 cron.schedule 등록 줄을 두고, 내가 그 몸통에 try/catch를 넣는다. 다음 등록 줄은 남의 줄이어도
        # 창을 끝내므로 그 catch는 큐 작업의 것이 아니다. 내 작업 등록은 큐 작업 하나이고(남의 cron은 세지 않음), 점수는 그대로 1이며
        # 갈래가 없어 칸이 없다(레포별 결과 stats.raw에도).
        queue = server_js(schedule=False, fail=False)
        head, tail = queue[:queue.index("app.listen(")], "app.listen(3000);\n"
        cron = "cron.schedule('0 * * * *', async () => {\n%s});\n"
        body = "  try {\n    await Item.deleteMany({ old: true });\n  } catch (e) {\n    console.error(e);\n  }\n"
        first = with_server_js(head + tail)[0]
        F = self.final([first, (OTHER, "cron", {"server.js": head + cron % "" + tail}, "2026-02-04"),
                        (first[0], "cron body", {"server.js": head + cron % body + tail}, "2026-02-05")])
        w = F["variables"]["backend.was.WAS4"]
        self.assertEqual(self.score_jobs(w), (1, 1))
        self.assertNotIn("branches", w["detail_by_repo"]["01-api"])
        self.assertNotIn("branches", F["stats"]["raw"]["01-api"]["WAS4"])


if __name__ == "__main__":
    unittest.main()

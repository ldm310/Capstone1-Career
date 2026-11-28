"""기간 변수의 레포별 날짜(dates_by_repo, 2판 고침 2) 시험.

- 합성 사람(s2fixture.build_person)의 레포 둘: api(내 커밋 1/3·1/10, 그 사이 남의 커밋 1/5)와 web(내 커밋 3/1·3/5).
  내 커밋은 모두 Python 파일·스키마(.sql)·dags/ 아래 파일을 바꾼다. 그래서 세 기간 변수(prog.period:Python·database.period·
  dataeng.period)의 레포별 날짜와 값이 같다.
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import shutil
import tempfile
import unittest

from s2fixture import OTHER, OWN, build_person, out_json, run_rules, run_s2

API = [(OWN, "api init", {"app.py": "A = 1\n", "schema.sql": "CREATE TABLE item (id INT);\n", "dags/etl.py": "X = 1\n"}, "2026-01-03"),
       (OTHER, "api theirs", {"other.py": "O = 1\n", "schema.sql": "CREATE TABLE item (id INT, o INT);\n"}, "2026-01-05"),
       (OWN, "api more", {"app.py": "A = 2\n", "schema.sql": "CREATE TABLE item (id INT, o INT, n INT);\n", "dags/etl.py": "X = 2\n"}, "2026-01-10")]
WEB = [(OWN, "web init", {"web.py": "B = 1\n", "db/schema.sql": "CREATE TABLE t (id INT);\n", "dags/load.py": "Y = 1\n"}, "2026-03-01"),
       (OWN, "web more", {"web.py": "B = 2\n", "db/schema.sql": "CREATE TABLE t (id INT, n INT);\n", "dags/load.py": "Y = 2\n"}, "2026-03-05")]
WANT = {"01-api": ["2026-01-03", "2026-01-10"], "02-web": ["2026-03-01", "2026-03-05"]}
VARS = (("vars-prog.json", "prog.period:Python"), ("vars-db.json", "database.period"), ("vars-de.json", "dataeng.period"))
SCRIPTS = ("cat_prog_deploy.py", "cat_db.py", "cat_de.py")   # 세 기간 변수를 내는 추출기


class RepoDatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-dates-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def person(self):
        return build_person(self.tmp, [("api", API), ("web", WEB)])

    def extracted(self):
        """사람을 만들고 기간 변수를 내는 추출기 셋을 돌린다. -> home"""
        home = self.person()
        for script in SCRIPTS:
            run_s2(home, script)
        return home

    def test_dates_by_repo_union_is_period_value(self):
        home = self.extracted()
        for name, vid in VARS:
            rec = out_json(home, name)["variables"][vid]
            self.assertEqual(rec["dates_by_repo"], WANT, vid)     # 남의 커밋(1/5)은 없다
            self.assertEqual(rec["value"], 13, vid)               # 1/3~1/10 8일 + 3/1~3/5 5일(31일 넘게 비어 끊음)

    def test_other_values_unchanged(self):
        home = self.extracted()
        self.assertEqual(out_json(home, "vars-db.json")["variables"]["database.period"]["by_repo"], {"01-api": 8, "02-web": 5})
        self.assertEqual(out_json(home, "vars-de.json")["variables"]["dataeng.period"]["by_repo"], {"01-api": 8, "02-web": 5})
        prog = out_json(home, "vars-prog.json")["variables"]
        self.assertIsNone(prog["prog.period:Python"]["by_repo"])
        self.assertEqual(prog["prog.commits:Python"]["by_repo"], {"01-api": 2, "02-web": 2})

    def test_dates_kept_after_final(self):
        home = self.person()
        run_rules(home)
        for name, vid in VARS:
            self.assertEqual(out_json(home, name.replace("vars-", "final-"))["variables"][vid]["dates_by_repo"], WANT)


if __name__ == "__main__":
    unittest.main()

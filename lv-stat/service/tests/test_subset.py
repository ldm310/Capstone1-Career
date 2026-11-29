"""레포 부분집합으로 카테고리 LV를 다시 계산(s2/subset.py, 2판 고침 2·3·4) 시험.

- 합성 마무리 파일(final-*.json)을 LV_S2_HOME/out/<pid>/에 쓰고, 새 하위 프로세스(s2fixture.probe)에서 subset·calc를 불러
  결과를 JSON으로 받는다(test_calc 방식). 레포 키(r1·r2·…)와 변수 기록은 지어낸 것이고, 기대값은 손으로 셈한 값이다.
  단계 시작값은 calc.FIXED(2026-11-26 확정 사다리)·calc.SPEC(「문서」 AI 기술)이다.
- 부분집합 S = 단위를 레포로 바꾼 것(u.split('/', 1)[0], 같은 레포는 한 번). 재료는 레포 단위다(B1~B4 칸):
  L 커밋·줄 Σby_repo, 기간 duration_days(∪dates_by_repo) · O 레포 Σby_repo, 기간 S 안 by_repo 평균 ·
  E DAG Σby_repo, 기간 ∪dates · D 깊이 max(by_repo), 테이블 Σ, 기간 ∪dates ·
  F API |∪keys_by_repo ∪ ∪mobile_keys_by_repo|, 송수신 Σ len(data_io.keys_by_repo[r]), 이벤트 Σby_repo
  (S 안 모바일 API 호출 곳 stats.mobile.api_sites_by_repo가 1 이상이고 그 값이 0이면 모름) ·
  A 연동 |∪pairs_by_repo|, 기법 |∪techs_by_repo|(단계는 LLM·ML 따로 높은 쪽), 기능 |∪features_by_repo|.
- 대기(LLM 보충 끔): 그 변수의 사람 단위 대기 수(calc.waiting)가 있고, 남은 LLM 대상 중 레포가 S에 있는 것이 있으면 S의 대기다.
- 진짜 규칙 결과 시험은 s2fixture로 합성 레포를 만들어 규칙(추출기 7개 + 마무리)을 돌린다. 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import json
import os
import shutil
import tempfile
import unittest

from s2fixture import PID, build_person, probe, react_web, rn_app, run_rules, run_s2
from test_calc import rec
from test_s2_dates import API

CODES = ("L", "O", "E", "D", "F", "A")

# argv[1] = 코드 폴더, argv[2] = 부를 것 목록. 차례대로 부르고 결과 목록을 JSON 한 줄로 찍는다.
#   ["sub", C, pid, 단위]            → subset.recompute(C, calc.load(pid), 단위)
#   ["backend", 가상 pid, pid, 단위] → subset.backend_of(calc.load(가상 pid), calc.load(pid), 단위)
#   ["variables", pid] · ["ai_tool", pid] · ["person", pid](calc.calc_person)
PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import calc, subset
out = []
for call in json.loads(sys.argv[2]):
    op, args = call[0], call[1:]
    if op == 'sub':
        out.append(subset.recompute(args[0], calc.load(args[1]), args[2]))
    elif op == 'backend':
        out.append(subset.backend_of(calc.load(args[0]), calc.load(args[1]), args[2]))
    elif op == 'variables':
        out.append(subset.variables(calc.load(args[0])))
    elif op == 'ai_tool':
        out.append(subset.ai_tool(calc.load(args[0])))
    elif op == 'person':
        out.append(calc.calc_person(args[0]))
print(json.dumps(out, ensure_ascii=False))
"""


def tgt(var, repo, n=1):
    """남은 LLM 대상 한 개(마무리 파일에 남은 흔적 있는 대상)"""
    return {"target_id": "%s.%s.%s.%d" % (PID, var, repo, n), "var": var, "repo": repo, "template": "합성",
            "material": {"files": [], "commits": []}, "rule_result": {"rule": "합성"}, "trace": "has_trace", "priority": 1}


def s5(waiting=0):
    """cat_db·cat_fe 마무리 기록의 대기 표시"""
    return {"status": "대기" if waiting else None, "waiting": waiting, "yes": 0, "no": 0, "unknown": 0}


# ---------------- 합성 사람(카테고리 파일 키 → 파일 칸). 파일마다 category·pid·s5_targets([])를 더해 쓴다.
# 프로그래밍: Python은 r1·r2, JavaScript는 r2에만. 날짜 r1 1/1~1/10(10일), r2 3/1(1일) → 합집합 11일(31일 넘게 비어 끊음)
FIX_L = {"prog": {"variables": {
    "prog.commits:Python": rec(30, by_repo={"r1": 20, "r2": 10}),
    "prog.lines:Python": rec(1200, by_repo={"r1": 900, "r2": 300}),
    "prog.period:Python": rec(11, by_repo=None, dates_by_repo={"r1": ["2026-01-01", "2026-01-10"], "r2": ["2026-03-01"]}),
    "prog.commits:JavaScript": rec(1, by_repo={"r2": 1}),
    "prog.lines:JavaScript": rec(50, by_repo={"r2": 50}),
    "prog.period:JavaScript": rec(1, by_repo=None, dates_by_repo={"r2": ["2026-03-01"]}),
    "prog.related_code:Python": rec(True, role="tf")}, "stats": {}}}
FIX_O = {"deploy": {"variables": {
    "deploy.repos": rec(3, by_repo={"r1": 1, "r2": 1, "r3": 0, "r4": 1}, s5={"status": "완료", "pending": 0}),
    "deploy.period": rec(86.7, by_repo={"r1": 40, "r2": 100, "r4": 120})}, "stats": {}}}
# 데이터 엔지니어: 기간 r1 1/1~1/25(25일), r2 1/1~3/31(90일, 날짜 사이가 30일 안) → 합집합 90일
# (두 레포 일수의 합 115도, 한 레포만의 25일도 아님)
FIX_E = {"de": {"variables": {
    "dataeng.dags": rec(6, by_repo={"r1": 5, "r2": 1}, waiting_n=0, unknown_n=0),
    "dataeng.period": rec(90, by_repo={"r1": 25, "r2": 90},
                          dates_by_repo={"r1": ["2026-01-01", "2026-01-25"],
                                         "r2": ["2026-01-01", "2026-01-25", "2026-02-20", "2026-03-15", "2026-03-31"]})}, "stats": {}}}
# 데이터베이스: 기간 r1 1/1~1/30(30일), r2 4/1(1일) → 합집합 31일
DB_D = {"variables": {
    "database.depth": rec(4, by_repo={"r1": 4, "r2": 1}, s5=s5(), rule_value=4),
    "database.tables": rec(10, by_repo={"r1": 8, "r2": 2}, s5=s5(), rule_value=10),
    "database.period": rec(31, by_repo={"r1": 30, "r2": 1}, dates_by_repo={"r1": ["2026-01-01", "2026-01-30"], "r2": ["2026-04-01"]})},
    "stats": {}}
FIX_D = {"db": DB_D}
# 프론트엔드: r3은 모바일 키 c만, r4는 주소를 못 푼 모바일 API 호출 1곳뿐(키 없음)
FIX_F = {"fe": {"variables": {
    "api_calls": rec(3, keys_by_repo={"r1": ["a", "b"], "r2": ["b"]}, external_keys_by_repo={}, mobile_keys_by_repo={"r3": ["c"]},
                     key_hashes=["a", "b"], s5=s5()),
    "data_io": rec(1, keys_by_repo={"r1": ["a"]}, s5=s5()),
    "events": rec(11, by_repo={"r1": 10, "r3": 1}, s5=s5())},
    "stats": {"mobile": {"api_sites_by_repo": {"r3": 1, "r4": 1}}}}}
# 같은 프로젝트 사본(r1copy = r1의 사본): 송수신 ok 키 a가 두 사본에 다 있다. 1판 값은 (레포, 키)마다 한 줄이라 3이다
# (서로 다른 키 수 2가 아님). 추출기는 커밋·테이블을 처음 레포에만 세고, 프로그래밍 날짜도 처음 레포에만 있다(DB 날짜는 사본에도).
FIX_COPY = {
    "fe": {"variables": {
        "api_calls": rec(2, keys_by_repo={"r1": ["a"], "r2": ["b"], "r1copy": ["a"]}, external_keys_by_repo={}, mobile_keys_by_repo={},
                         key_hashes=["a", "b"], s5=s5()),
        "data_io": rec(3, keys_by_repo={"r1": ["a"], "r2": ["b"], "r1copy": ["a"]}, s5=s5()),
        "events": rec(5, by_repo={"r1": 2, "r2": 1, "r1copy": 2}, s5=s5())},
        "stats": {"mobile": {"api_sites_by_repo": {}}}},
    "prog": {"variables": {
        "prog.commits:Python": rec(8, by_repo={"r1": 8}),
        "prog.lines:Python": rec(250, by_repo={"r1": 250}),
        "prog.period:Python": rec(5, by_repo=None, dates_by_repo={"r1": ["2026-05-01", "2026-05-05"]})}, "stats": {}},
    "db": {"variables": {
        "database.depth": rec(2, by_repo={"r1": 2, "r1copy": 2}, s5=s5(), rule_value=2),
        "database.tables": rec(3, by_repo={"r1": 3}, s5=s5(), rule_value=3),
        "database.period": rec(5, by_repo={"r1": 5, "r1copy": 5},
                               dates_by_repo={"r1": ["2026-05-01", "2026-05-05"], "r1copy": ["2026-05-01", "2026-05-05"]})},
        "stats": {}}}
FIX_A = {"ai": {"variables": {
    "ai.integrations": rec(2, pairs_by_repo={"r1": ["OpenAI/chat"], "r2": ["OpenAI/chat", "OpenAI/embedding"]},
                           parts={"providers": ["OpenAI"], "pairs": ["OpenAI/chat", "OpenAI/embedding"], "local_pairs": []}, s5_waiting=0),
    "ai.techniques": rec(3, parts={"llm": 1, "ml": 2, "llm_list": ["rag"], "ml_list": ["data_split", "model_training"]},
                         techs_by_repo={"r1": ["rag"], "r2": ["data_split", "model_training"]}, s5_waiting=0),
    "ai.features": rec(1, features_by_repo={"r2": ["f1"]}, s5_waiting=0),
    "ai.verified_prs": rec(5, role="bonus_count", s5_waiting=0),
    "ai.tool_trace": rec(True, role="tf", unit="T/F", s5_waiting=0)}, "stats": {}}}
# 대기: DB 깊이는 r2에 답 없는 대상(값 없음, 대기 수 없음 → 목록으로 셈). AI 연동 대상의 var는 'integrations'(cat_ai 모양).
# 테이블은 대상이 목록에 남았지만 답을 반영한 모양(대기 수 0)이라 대기가 아니다. 이벤트는 대기 수만 있고 대상이 목록에 없다
# (어느 레포의 대기인지 모름 → 모든 S의 대기. calc는 사람 단위로 대기라 모든 레포의 값과 같아야 한다).
FIX_PENDING = {
    "db": {"variables": {
        "database.depth": rec(None, None, by_repo={"r1": 0, "r2": 0}),
        "database.tables": rec(0, "value_llm", by_repo={}, s5={"status": "끝남", "waiting": 0, "yes": 0, "no": 1, "unknown": 0}),
        "database.period": rec(0, "zero_unused", by_repo={}, dates_by_repo={})},
        "s5_targets": [tgt("database.depth", "r2"), tgt("database.tables", "r1")], "stats": {}},
    "ai": {"variables": {
        "ai.integrations": rec(None, None, pairs_by_repo={}, parts={"providers": [], "pairs": [], "local_pairs": []}, s5_waiting=1),
        "ai.techniques": rec(0, "zero_unused", parts={"llm": 0, "ml": 0, "llm_list": [], "ml_list": []}, techs_by_repo={}, s5_waiting=0),
        "ai.features": rec(0, "zero_unused", features_by_repo={}, s5_waiting=0)},
        "s5_targets": [tgt("integrations", "r2")], "stats": {}},
    "fe": {"variables": {"events": rec(0, None, by_repo={}, s5=s5(1))}, "stats": {}}}
# 백엔드: P01은 DB(FIX_D와 같음)·운영 배포(레포 r1 1개, 기간 r1 50일), P02는 가상 사람(폴더로 거른 백엔드 두 파일)
DEPLOY_B = {"variables": {
    "deploy.repos": rec(1, by_repo={"r1": 1, "r2": 0}, s5={"status": "완료", "pending": 0}),
    "deploy.period": rec(50.0, by_repo={"r1": 50})}, "stats": {}}
FIX_B_P01 = {"db": DB_D, "deploy": DEPLOY_B}


def lv_rec(x):
    return rec(x, unit="LV(0~5)")


FIX_B_P02 = {
    "backend_a": {"variables": {"backend.gate": rec(1, unit="레포"), "backend.login": lv_rec(3.0), "backend.was": lv_rec(2.0)},
                  "stats": {"s5_waiting": 0}},
    "backend_b": {"variables": {"backend.api": lv_rec(4.0), "backend.log": lv_rec(1.0)}, "stats": {}}}
# 변수 값 시험: 송수신은 답 없는 대상이 r1에 있는 0(대기), AI 도구는 PR 0·흔적 미확정(값 없음, 대상 대기)
FIX_VARS = {
    "db": DB_D,
    "fe": {"variables": {"data_io": rec(0, None, keys_by_repo={}, s5=s5(1))}, "s5_targets": [tgt("data_io", "r1")], "stats": {}},
    "ai": {"variables": {"ai.verified_prs": rec(0, "zero_unused", role="bonus_count", s5_waiting=0),
                         "ai.tool_trace": rec(None, None, role="tf", unit="T/F", s5_waiting=1)},
           "s5_targets": [tgt("tool_trace", "r1")], "stats": {}}}
FIX_TRACE_FALSE = {"ai": {"variables": {"ai.tool_trace": rec(False, "zero_unused", role="tf", unit="T/F", s5_waiting=0)}, "stats": {}}}


def repos_in(person):
    """합성 사람의 모든 레포 키: *by_repo 칸의 키와 남은 대상의 레포"""
    keys = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if (k == "by_repo" or k.endswith("_by_repo")) and isinstance(v, dict):
                    keys.update(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(person)
    for data in person.values():
        keys.update(t["repo"] for t in data.get("s5_targets") or [])
    return sorted(keys)


class SubsetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-subset-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")

    def write(self, person, pid=PID):
        """합성 사람의 마무리 파일(out/<pid>/final-<key>.json)을 쓴다."""
        out = os.path.join(self.home, "out", pid)
        os.makedirs(out, exist_ok=True)
        for key, data in person.items():
            doc = dict({"category": key, "pid": pid, "s5_targets": []}, **data)
            with open(os.path.join(out, "final-%s.json" % key), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)

    def calls(self, *calls):
        return probe(self.home, PROBE, json.dumps(calls))

    def sub(self, c, *unit_lists, pid=PID):
        """recompute(c, d, 단위)를 단위 목록마다 -> 결과 목록"""
        return self.calls(*[("sub", c, pid, u) for u in unit_lists])

    def test_L_uses_union_of_repo_dates(self):
        self.write(FIX_L)
        r1, r2, both, none = self.sub("L", ["r1"], ["r2"], ["r1", "r2"], ["r3"])
        self.assertEqual(r1, {"lv": 2.0, "unknown": 0, "repos": 1})      # Python 20→2, 900→2, 10일→2 (JavaScript 0→0)
        self.assertEqual(r2, {"lv": 1.7, "unknown": 0, "repos": 1})      # Python 10→2, 300→2, 1일→1 (JavaScript 1·50·1일 → 1.0)
        self.assertEqual(both, {"lv": 2.7, "unknown": 0, "repos": 2})    # 30→3, 1200→3, 11일→2
        self.assertEqual(none, {"lv": 0.0, "unknown": 0, "repos": 1})    # S에 언어가 없고 prog 파일은 있음

    def test_O_repo_count_and_period_mean(self):
        self.write(FIX_O)
        r1, both, r3, r24, no_prog = self.calls(("sub", "O", PID, ["r1"]), ("sub", "O", PID, ["r1", "r2"]), ("sub", "O", PID, ["r3"]),
                                                ("sub", "O", PID, ["r2", "r4"]), ("sub", "L", PID, ["r1"]))
        self.assertEqual(r1["lv"], 1.5)       # 레포 1→1, 기간 40→2
        self.assertEqual(both["lv"], 2.5)     # 레포 2→2, 기간 (40+100)/2 = 70→3
        self.assertEqual(r3, {"lv": 0.0, "unknown": 0, "repos": 1})   # 레포 0, 기간 없음 → 0
        self.assertEqual(r24["lv"], 2.5)      # 레포 2→2, 기간 (100+120)/2 = 110→3(합 220이면 4)
        self.assertEqual(no_prog, {"lv": None, "unknown": 0, "repos": 1})   # prog 파일이 없으면 판정 불가(calc와 같음)

    def test_E_dags_sum_and_period_union(self):
        self.write(FIX_E)
        r1, r2, both = self.sub("E", ["r1"], ["r2"], ["r1", "r2"])
        self.assertEqual(r1, {"lv": 2.5, "unknown": 0, "repos": 1})      # DAG 5→3, 25일→2
        self.assertEqual(r2, {"lv": 2.0, "unknown": 0, "repos": 1})      # DAG 1→1, 90일→3
        self.assertEqual(both, {"lv": 3.0, "unknown": 0, "repos": 2})    # DAG 6→3, 합집합 90일→3(합 115일이면 4)

    def test_D_depth_max_tables_sum(self):
        self.write(FIX_D)
        r1, r2 = self.sub("D", ["r1"], ["r2"])
        self.assertEqual(r1["lv"], 3.3)       # (4 + 테이블 8→3 + 30일→3) / 3
        self.assertEqual(r2["lv"], 1.0)       # (1 + 테이블 2→1 + 1일→1) / 3

    def test_F_union_of_keys_and_mobile_only_unknown(self):
        self.write(FIX_F)
        web, mobile, unresolved, mixed = self.sub("F", ["r1", "r2"], ["r3"], ["r4"], ["r1", "r4"])
        self.assertEqual(web, {"lv": 1.3, "unknown": 0, "repos": 2})       # API 2→1, 송수신 1→1, 이벤트 10→2, 4/3
        self.assertEqual(mobile, {"lv": 1.0, "unknown": 1, "repos": 1})    # 모바일만: API 1→1, 송수신 모름, 이벤트 1→1
        self.assertEqual(unresolved, {"lv": 0.0, "unknown": 2, "repos": 1})  # 키 0개·모바일 API 호출 1곳: API·송수신 모름, 이벤트 0
        self.assertEqual(mixed, {"lv": 1.3, "unknown": 0, "repos": 2})     # 웹 키·송수신이 있으면 모바일 호출이 있어도 모름 아님

    def test_A_union_and_llm_ml_max(self):
        self.write(FIX_A)
        r1, both = self.sub("A", ["r1"], ["r1", "r2"])
        self.assertEqual(r1["lv"], 0.7)       # 연동 1→1, 기법 LLM 1→1, 기능 0→0
        self.assertEqual(both["lv"], 1.7)     # 연동 2→2, 기법 max(LLM 1→1, ML 2→2)=2, 기능 1→1

    def test_pending_target_in_subset_is_unknown(self):
        self.write(FIX_PENDING)
        d1, d2, a1, a2, f1 = self.calls(("sub", "D", PID, ["r1"]), ("sub", "D", PID, ["r2"]), ("sub", "A", PID, ["r1"]), ("sub", "A", PID, ["r2"]),
                                        ("sub", "F", PID, ["r1"]))
        self.assertEqual(d1, {"lv": 0.0, "unknown": 0, "repos": 1})   # r1의 깊이 0은 확인된 0(대상 없음). 테이블 대상은 답을 반영해 대기 아님
        self.assertEqual(d2, {"lv": 0.0, "unknown": 1, "repos": 1})   # r2의 깊이는 대기(모름), 테이블·기간 0
        self.assertEqual(a1["unknown"], 0)
        self.assertEqual(a2, {"lv": 0.0, "unknown": 1, "repos": 1})   # 연동 대상(var 'integrations')이 r2에 있음
        self.assertEqual(f1, {"lv": None, "unknown": 3, "repos": 1})  # API·송수신 기록 없음, 이벤트는 대상 없는 대기

    def test_units_map_to_their_repo(self):               # R20·R35: 폴더 단위는 그 레포의 재료로 센다
        self.write(FIX_B_P01)
        self.write(FIX_B_P02, pid="P02")
        got = self.calls(("sub", "D", PID, ["r1/api", "r1/web"]), ("backend", "P02", PID, ["r1/api", "r1/web"]),
                         ("backend", "P02", PID, ["r1/api"]), ("sub", "D", PID, ["r1", "r1"]))
        self.assertEqual(got[0], {"lv": 3.3, "unknown": 0, "repos": 1})
        self.assertEqual(got[1], {"lv": 2.7, "unknown": 0, "repos": 2})   # B의 repos는 단위 수
        self.assertEqual(got[2], {"lv": 2.7, "unknown": 0, "repos": 1})   # 알려진 섞임: 폴더 하나도 r1의 D 깊이 4·O 2.0을 쓴다
        self.assertEqual(got[3], {"lv": 3.3, "unknown": 0, "repos": 1})   # 같은 레포는 한 번

    def test_full_set_matches_calc_person(self):
        # 위 합성 사람 전부: 모든 레포로 다시 센 값(lv·unknown)이 calc_person과 같다. 백엔드는 가상 사람 = 그 사람 자신.
        fixtures = {"L": FIX_L, "O": FIX_O, "E": FIX_E, "D": FIX_D, "F": FIX_F, "copy": FIX_COPY, "A": FIX_A, "pending": FIX_PENDING,
                    "B": dict(FIX_B_P01, **FIX_B_P02), "vars": FIX_VARS}
        calls, want = [], []
        for i, (name, person) in enumerate(fixtures.items()):
            pid = "P%02d" % (i + 11)
            self.write(person, pid=pid)
            repos = repos_in(person)
            calls += [("person", pid)] + [("sub", c, pid, repos) for c in CODES] + [("backend", pid, pid, repos)]
            want.append((name, len(repos)))
        got = self.calls(*calls)
        for i, (name, n) in enumerate(want):
            person, subs = got[i * 8], got[i * 8 + 1:i * 8 + 8]
            for c, entry in zip(CODES + ("B",), subs):
                with self.subTest(fixture=name, c=c):
                    self.assertEqual((entry["lv"], entry["unknown"]), (person[c]["lv"], person[c]["unknown"]))
                    self.assertEqual(entry["repos"], n)
        copy = got[[n for n, _ in want].index("copy") * 8]
        self.assertEqual(copy["F"]["lv"], 1.3)    # 송수신 3→2(서로 다른 키 2개로 세면 1단계라 1.0)

    def test_full_set_matches_calc_on_real_rules(self):
        # 진짜 규칙 결과: api(test_s2_dates.API: Python·스키마·dags 파일), web(React 웹), web2(web의 사본: 송수신 ok 키가 두 사본에 다 있음),
        # app(Expo·RN 앱: 모바일 키 1개). 추출기 7개 + 마무리(LLM 보충 끔) 뒤 모든 레포로 다시 센 값이 calc_person과 같다.
        home = build_person(self.tmp, [("api", API), ("web", react_web()), ("web2", ("copy", "web")), ("app", rn_app())])
        run_rules(home)
        repos = ["01-api", "02-web", "03-web2", "04-app"]
        got = probe(home, PROBE, json.dumps([("person", PID)] + [("sub", c, PID, repos) for c in CODES] + [("backend", PID, PID, repos),
                                                                                                          ("sub", "F", PID, ["04-app"])]))
        person = got[0]
        for c, entry in zip(CODES + ("B",), got[1:8]):
            with self.subTest(c=c):
                self.assertEqual((entry["lv"], entry["unknown"]), (person[c]["lv"], person[c]["unknown"]))
                self.assertEqual(entry["repos"], 4)
        for c in ("L", "D", "F"):            # 비교가 빈 값끼리가 아니다
            self.assertGreater(person[c]["lv"], 0, c)
        self.assertEqual(got[8], {"lv": 1.0, "unknown": 1, "repos": 1})   # 앱만: API 1(모바일 키)→1, 송수신 모름, 이벤트 1→1

    def test_backend_of_uses_subset_depth_and_deploy(self):
        self.write(FIX_B_P01)
        self.write(FIX_B_P02, pid="P02")
        r1, r2 = self.calls(("backend", "P02", PID, ["r1"]), ("backend", "P02", PID, ["r2"]))
        self.assertEqual(r1, {"lv": 2.7, "unknown": 0, "repos": 1})   # (3+2+4+1+4+2.0)/6, O = (1+3)/2
        self.assertEqual(r2, {"lv": 1.8, "unknown": 0, "repos": 1})   # (3+2+4+1+1+0.0)/6

    def test_variables_and_ai_tool(self):
        self.write(dict(FIX_L, **FIX_A, **FIX_O))
        self.write(FIX_VARS, pid="P02")
        self.write(FIX_TRACE_FALSE, pid="P03")
        v1, t1, v2, t2, t3 = self.calls(("variables", PID), ("ai_tool", PID), ("variables", "P02"), ("ai_tool", "P02"), ("ai_tool", "P03"))
        self.assertEqual(t1, {"prStage": 3, "trace": True})     # PR 5 → [1, 2, 5, 12, 30]의 3단계
        self.assertEqual(t2, {"prStage": 0, "trace": None})     # PR 0, 흔적 미확정(값 없음)은 null
        self.assertEqual(t3, {"prStage": 0, "trace": False})    # PR 기록 없음 → 0, 확인된 거짓
        self.assertEqual(sorted(v1), ["A", "B", "D", "E", "F", "L", "O"])
        self.assertEqual(v1["L"]["prog.commits:Python"], {"value": 30, "stage": 3, "unknown": False})
        self.assertEqual(v1["L"]["prog.period:JavaScript"], {"value": 1, "stage": 1, "unknown": False})
        self.assertNotIn("prog.related_code:Python", v1["L"])
        self.assertEqual(v1["O"], {"deploy.repos": {"value": 3, "stage": 3, "unknown": False},
                                   "deploy.period": {"value": 86.7, "stage": 3, "unknown": False}})
        self.assertEqual(v1["A"], {"ai.integrations": {"value": 2, "stage": 2, "unknown": False},
                                   "ai.techniques": {"value": 3, "stage": 2, "unknown": False},     # max(LLM 1→1, ML 2→2)
                                   "ai.features": {"value": 1, "stage": 1, "unknown": False}})
        self.assertEqual(v1["B"]["backend.gate"], {"value": None, "stage": None, "unknown": True})   # 백엔드 파일 없음
        self.assertEqual(sorted(v1["B"]), ["backend.api", "backend.gate", "backend.log", "backend.login", "backend.was"])
        self.assertEqual(v1["E"]["dataeng.dags"], {"value": None, "stage": None, "unknown": True})   # 파일 없음
        self.assertEqual(v2["D"]["database.depth"], {"value": 4, "stage": 4, "unknown": False})
        self.assertEqual(v2["D"]["database.tables"], {"value": 10, "stage": 3, "unknown": False})
        self.assertEqual(v2["F"]["data_io"], {"value": None, "stage": None, "unknown": True})       # 대기인 0
        self.assertEqual(v2["L"], {})
        self.write(FIX_B_P02, pid="P04")
        (v4,) = self.calls(("variables", "P04"))
        self.assertEqual(v4["B"], {"backend.gate": {"value": 1, "stage": None, "unknown": False},
                                   "backend.login": {"value": 3.0, "stage": None, "unknown": False},
                                   "backend.was": {"value": 2.0, "stage": None, "unknown": False},
                                   "backend.api": {"value": 4.0, "stage": None, "unknown": False},
                                   "backend.log": {"value": 1.0, "stage": None, "unknown": False}})

    def test_cli_writes_results(self):
        self.write(FIX_B_P01)
        self.write(FIX_B_P02, pid="P02")
        req = {"entries": [{"id": ["byTech", "D", "PostgreSQL"], "c": "D", "units": ["r1"]},
                           {"id": ["byKind", "O", "cloud"], "c": "O", "units": ["r1/api", "r2"]}],
               "backend": [{"id": ["byTech", "B", "Spring"], "vpid": "P02", "units": ["r2"]}]}
        req_path, res_path = os.path.join(self.tmp, "req.json"), os.path.join(self.tmp, "res.json")
        with open(req_path, "w", encoding="utf-8") as f:
            json.dump(req, f)
        run_s2(self.home, "subset.py", req_path, res_path)
        with open(res_path, encoding="utf-8") as f:
            res = json.load(f)
        self.assertEqual(res, {"results": [
            {"id": ["byTech", "D", "PostgreSQL"], "entry": {"lv": 3.3, "unknown": 0, "repos": 1}},
            {"id": ["byKind", "O", "cloud"], "entry": {"lv": 2.0, "unknown": 0, "repos": 2}},      # 레포 1→1, 기간 50→3
            {"id": ["byTech", "B", "Spring"], "entry": {"lv": 1.8, "unknown": 0, "repos": 1}}]})
        self.assertEqual(sorted(os.listdir(self.tmp)), ["home", "req.json", "res.json"])    # 임시 파일이 남지 않음


if __name__ == "__main__":
    unittest.main()

"""레포 부분집합으로 카테고리 LV를 다시 계산(s2/subset.py, 2판 고침 2·3·4) 시험.

- 합성 마무리 파일(final-*.json)을 LV_S2_HOME/out/<pid>/에 쓰고, 새 하위 프로세스(s2fixture.probe)에서 subset·calc를 불러
  결과를 JSON으로 받는다(test_calc 방식). 레포 키(r1·r2·…)와 변수 기록은 지어낸 것이고, 기대값은 손으로 셈한 값이다.
  단계 시작값은 calc.FIXED(2026-11-26 확정 사다리)·calc.SPEC(「문서」 AI 기술)이다.
- 부분집합 S = 단위를 레포로 바꾼 것(u.split('/', 1)[0], 같은 레포는 한 번). 재료는 레포 단위다(B1~B4 칸):
  L 커밋·줄 Σby_repo, 기간 duration_days(∪dates_by_repo) · O 레포 Σby_repo, 기간 S 안 by_repo 평균 ·
  E DAG Σby_repo, 기간 ∪dates · D 깊이 max(by_repo), 테이블 Σ, 기간 ∪dates ·
  F API |∪keys_by_repo ∪ ∪mobile_keys_by_repo|, 송수신 Σ len(data_io.keys_by_repo[r]), 이벤트 Σby_repo
  (S 안에 모바일 앱 레포 stats.mobile.repos ∩ S가 있고 그 값이 0이면 모름. 모바일 API 호출 곳이 0곳이어도) ·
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
#   ["variables", pid] · ["ai_tool", pid] · ["person", pid](calc.calc_person) · ["caps"](추출기의 LLM 대상 상한)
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
    elif op == 'caps':
        import cat_ai, cat_fe
        out.append({'fe': cat_fe.S5_CAP, 'ai': {k: getattr(cat_ai, k) for k in ('CAP_INT', 'CAP_TECH_PER', 'CAP_FEAT')}})
print(json.dumps(out, ensure_ascii=False))
"""


def tgt(var, repo, n=1, template="합성", group=None):
    """남은 LLM 대상 한 개(마무리 파일에 남은 흔적 있는 대상)"""
    t = {"target_id": "%s.%s.%s.%d" % (PID, var, repo, n), "var": var, "repo": repo, "template": template,
         "material": {"files": [], "commits": []}, "rule_result": {"rule": "합성"}, "trace": "has_trace", "priority": 1}
    if group:
        t["group"] = group
    return t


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
    "stats": {"mobile": {"repos": ["r3", "r4"], "api_sites_by_repo": {"r3": 1, "r4": 1}}}}}
# 프론트엔드(최종 검토 고침): r5는 모바일 앱 코드가 있으나 모바일 API 호출 곳이 없는 레포(흔한 Android·Flutter 배치: API 파일에
# android·flutter import가 없어 cat_fe가 모바일 코드로 읽지 않음), r6은 웹 키 1개·송수신 0인 웹 레포. 사람 단위 송수신은 웹 값이 0이고
# 모바일 앱 코드가 있어 모름(cat_fe가 쓰는 모양: None, unknown_mobile)이다.
FIX_F_NOSITE = {"fe": {"variables": {
    "api_calls": rec(1, keys_by_repo={"r6": ["w"]}, external_keys_by_repo={}, mobile_keys_by_repo={}, key_hashes=["w"], s5=s5()),
    "data_io": rec(None, "unknown_mobile", by_repo={"r6": 0}, keys_by_repo={}, s5=s5()),
    "events": rec(2, by_repo={"r5": 1, "r6": 1}, s5=s5())},
    "stats": {"mobile": {"repos": ["r5"], "api_sites_by_repo": {}}}}}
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

# ---- 사람마다 LLM 대상 상한(추출기 상수. test_caps_match_extractors가 추출기 값과 같은지 본다)
FE_CAP = {"api_calls": 60, "data_io": 40, "events": 25}          # cat_fe.S5_CAP
AI_CAP_INT, AI_CAP_TECH_PER, AI_CAP_FEAT = 15, 6, 12              # cat_ai.CAP_INT·CAP_TECH_PER·CAP_FEAT
# 프론트 송수신 상한에 걸림: 흔적 있는 송수신 행은 레포 차례라 r1의 대상 40개만 남고 r2의 것은 잘렸다(stats.data_io_partial_over_cap 3).
# 송수신 값은 대기인 0이다. r2만 보면 대상이 없지만 잘렸을 뿐이라 0이 아니라 모름이다.
FIX_FE_CAP = {"fe": {
    "variables": {
        "api_calls": rec(2, keys_by_repo={"r1": ["a"], "r2": ["b"]}, external_keys_by_repo={}, mobile_keys_by_repo={},
                         key_hashes=["a", "b"], s5=s5()),
        "data_io": rec(0, None, keys_by_repo={}, s5=s5(FE_CAP["data_io"])),
        "events": rec(3, by_repo={"r1": 2, "r2": 1}, s5=s5())},
    "s5_targets": [tgt("data_io", "r1", n, template="fe.data_io") for n in range(1, FE_CAP["data_io"] + 1)],
    "stats": {"mobile": {"api_sites_by_repo": {}}, "api_unresolved_over_cap": 0, "data_io_partial_over_cap": 3}}}
# 프론트 (3) 규칙 없는 스택·못 읽은 파일 대상: 이벤트와 API 대상을 합쳐 상한 25개까지(cat_fe). r1의 25개(이벤트 13·API 12)만 남고
# r3의 것은 잘렸다. 이 칸에는 상한 넘은 수 기록이 없다.
FIX_FE_SEC3 = {"fe": {
    "variables": {
        "api_calls": rec(1, keys_by_repo={"r1": ["a"]}, external_keys_by_repo={}, mobile_keys_by_repo={}, key_hashes=["a"], s5=s5(12)),
        "data_io": rec(1, keys_by_repo={"r1": ["a"]}, s5=s5()),
        "events": rec(2, by_repo={"r1": 2}, s5=s5(13))},
    "s5_targets": [tgt("events" if n % 2 else "api_calls", "r1", n, template="fe.events_file" if n % 2 else "fe.api_file")
                   for n in range(1, FE_CAP["events"] + 1)],
    "stats": {"mobile": {"api_sites_by_repo": {}}, "api_unresolved_over_cap": 0, "data_io_partial_over_cap": 0}}}
# AI 상한: 연동 대상 15개(CAP_INT)·RAG 기법 대상 6개(기법마다 CAP_TECH_PER)는 상한에 걸림, 기능 대상 11개는 상한(12) 아래.
# 모두 r1에 있다.
FIX_AI_CAP = {"ai": {
    "variables": {
        "ai.integrations": rec(None, None, pairs_by_repo={}, parts={"providers": [], "pairs": [], "local_pairs": []}, s5_waiting=AI_CAP_INT),
        "ai.techniques": rec(None, None, parts={"llm": 0, "ml": 0, "llm_list": [], "ml_list": []}, techs_by_repo={}, s5_waiting=AI_CAP_TECH_PER),
        "ai.features": rec(None, None, features_by_repo={}, s5_waiting=AI_CAP_FEAT - 1)},
    "s5_targets": ([tgt("integrations", "r1", n, template="ai.integration") for n in range(1, AI_CAP_INT + 1)]
                   + [tgt("techniques", "r1", n, template="ai.technique.rag", group="TECH_rag") for n in range(1, AI_CAP_TECH_PER + 1)]
                   + [tgt("features", "r1", n, template="ai.feature") for n in range(1, AI_CAP_FEAT)]),
    "stats": {}}}
# 'ai.technique.any'(ML 낱말만 있고 신호 없음) 대상은 cat_ai가 4곳까지만 낸다(ml_trace[:4], 이름 있는 상수 없음).
FIX_AI_ANY = {"ai": {
    "variables": {
        "ai.integrations": rec(0, "zero_unused", pairs_by_repo={}, parts={"providers": [], "pairs": [], "local_pairs": []}, s5_waiting=0),
        "ai.techniques": rec(None, None, parts={"llm": 0, "ml": 0, "llm_list": [], "ml_list": []}, techs_by_repo={}, s5_waiting=4),
        "ai.features": rec(0, "zero_unused", features_by_repo={}, s5_waiting=0)},
    "s5_targets": [tgt("techniques", "r1", n, template="ai.technique.any") for n in range(1, 5)],
    "stats": {}}}
# LLM 답이 '모름'(3번 실패)인 변수(cat_db settle의 unknown_failed: 값 없음, 대기 0). 레포 재료가 없어도 0이 아니라 모름이다.
FIX_FAILED = {"db": {"variables": {
    "database.depth": rec(2, by_repo={"r1": 2, "r2": 1}, s5=s5(), rule_value=2),
    "database.tables": rec(None, "unknown_failed", by_repo={}, s5={"status": "끝남", "waiting": 0, "yes": 0, "no": 0, "unknown": 1}),
    "database.period": rec(31, by_repo={"r1": 30, "r2": 1}, dates_by_repo={"r1": ["2026-01-01", "2026-01-30"], "r2": ["2026-04-01"]})},
    "s5_targets": [tgt("database.tables", "r1", template="db.tables.unruled")], "stats": {}}}
# 같은 규칙을 DB 깊이(최댓값)·AI 기법(LLM·ML 높은 쪽)·프로그래밍 줄 수(합성 기록, prog에는 S5가 없다)에도 쓴다.
FIX_FAILED2 = {
    "db": {"variables": {
        "database.depth": rec(None, "unknown_failed", by_repo={"r1": 0}, s5={"status": "끝남", "waiting": 0, "yes": 0, "no": 0, "unknown": 1}),
        "database.tables": rec(3, by_repo={"r1": 3}, s5=s5(), rule_value=3),
        "database.period": rec(1, by_repo={"r1": 1}, dates_by_repo={"r1": ["2026-01-01"]})}, "stats": {}},
    "ai": {"variables": {
        "ai.integrations": rec(1, pairs_by_repo={"r1": ["OpenAI/chat"]}, parts={"providers": ["OpenAI"], "pairs": ["OpenAI/chat"], "local_pairs": []},
                               s5_waiting=0),
        "ai.techniques": rec(None, "unknown_failed", parts={"llm": 0, "ml": 0, "llm_list": [], "ml_list": []}, techs_by_repo={}, s5_waiting=0),
        "ai.features": rec(0, "zero_unused", features_by_repo={}, s5_waiting=0)}, "stats": {}},
    "prog": {"variables": {
        "prog.commits:Python": rec(10, by_repo={"r1": 10}),
        "prog.lines:Python": rec(None, "unknown_failed", by_repo={"r1": 500}),
        "prog.period:Python": rec(3, by_repo=None, dates_by_repo={"r1": ["2026-01-01", "2026-01-03"]})}, "stats": {}}}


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

    def test_F_mobile_app_repo_without_sites_is_unknown(self):
        # 모바일 모름 규칙은 S 안의 모바일 앱 레포(stats.mobile.repos ∩ S)로 본다(모바일 API 호출 곳이 0곳이어도).
        self.write(FIX_F_NOSITE)
        app, web, both = self.sub("F", ["r5"], ["r6"], ["r5", "r6"])
        self.assertEqual(app, {"lv": 1.0, "unknown": 2, "repos": 1})       # 키 0개·모바일 앱 코드: API·송수신 모름, 이벤트 1→1
        self.assertEqual(web, {"lv": 0.7, "unknown": 0, "repos": 1})       # 모바일 앱 코드 없음: API 1→1, 송수신 0(확인된 0), 이벤트 1→1
        self.assertEqual(both, {"lv": 1.0, "unknown": 1, "repos": 2})      # API 1→1, 송수신 0은 모름, 이벤트 2→1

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
        fixtures = {"L": FIX_L, "O": FIX_O, "E": FIX_E, "D": FIX_D, "F": FIX_F, "F_nosite": FIX_F_NOSITE, "copy": FIX_COPY, "A": FIX_A,
                    "pending": FIX_PENDING,
                    "B": dict(FIX_B_P01, **FIX_B_P02), "vars": FIX_VARS, "fe_cap": FIX_FE_CAP, "fe_sec3": FIX_FE_SEC3,
                    "ai_cap": FIX_AI_CAP, "ai_any": FIX_AI_ANY, "failed": FIX_FAILED, "failed2": FIX_FAILED2}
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

    def test_caps_match_extractors(self):
        # 아래 상한 시험의 대상 수는 추출기 상수에 맞춘 것이다(상수가 바뀌면 이 시험이 먼저 실패한다).
        (caps,) = self.calls(("caps",))
        self.assertEqual(caps, {"fe": FE_CAP, "ai": {"CAP_INT": AI_CAP_INT, "CAP_TECH_PER": AI_CAP_TECH_PER, "CAP_FEAT": AI_CAP_FEAT}})

    def test_cap_reached_is_unknown_for_every_subset(self):
        # 추출기가 사람마다 LLM 대상 수를 끊었으면(상한에 걸림) 목록에 없는 레포도 대기일 수 있다. 그 변수는 모든 S의 대기다.
        self.write(FIX_FE_CAP)
        self.write(FIX_FE_SEC3, pid="P02")
        self.write(FIX_AI_CAP, pid="P03")
        self.write(FIX_AI_ANY, pid="P04")
        fe_cut, fe_listed, sec3_cut, ai_cut, any_cut = self.calls(
            ("sub", "F", PID, ["r2"]), ("sub", "F", PID, ["r1"]), ("sub", "F", "P02", ["r3"]), ("sub", "A", "P03", ["r2"]),
            ("sub", "A", "P04", ["r2"]))
        self.assertEqual(fe_cut, {"lv": 1.0, "unknown": 1, "repos": 1})      # 잘린 r2만: API 1→1, 송수신 모름(대기 수 상한 넘음), 이벤트 1→1
        self.assertEqual(fe_listed, {"lv": 1.0, "unknown": 1, "repos": 1})   # 대상이 있는 r1: API 1→1, 송수신 모름, 이벤트 2→1
        self.assertEqual(sec3_cut, {"lv": 0.0, "unknown": 2, "repos": 1})    # (3) 대상 25개(이벤트 13·API 12): API·이벤트 모름, 송수신 0
        self.assertEqual(ai_cut, {"lv": 0.0, "unknown": 2, "repos": 1})      # 연동·기법(RAG 6개) 모름, 기능은 상한 아래라 r2는 확인된 0
        self.assertEqual(any_cut, {"lv": 0.0, "unknown": 1, "repos": 1})     # 'ai.technique.any' 4곳: 기법 모름

    def test_unknown_failed_record_is_unknown_for_every_subset(self):
        self.write(FIX_FAILED)
        r1, r2, both = self.sub("D", ["r1"], ["r2"], ["r1", "r2"])
        self.assertEqual(r1, {"lv": 2.5, "unknown": 1, "repos": 1})      # 깊이 2, 테이블 모름, 30일→3
        self.assertEqual(r2, {"lv": 1.0, "unknown": 1, "repos": 1})      # 깊이 1, 테이블 모름, 1일→1
        self.assertEqual(both, {"lv": 2.5, "unknown": 1, "repos": 2})
        self.write(FIX_FAILED2, pid="P02")
        d, a, lang = self.calls(("sub", "D", "P02", ["r1"]), ("sub", "A", "P02", ["r1"]), ("sub", "L", "P02", ["r1"]))
        self.assertEqual(d, {"lv": 1.5, "unknown": 1, "repos": 1})       # 깊이 모름(by_repo 0이어도), 테이블 3→2, 1일→1
        self.assertEqual(a, {"lv": 0.5, "unknown": 1, "repos": 1})       # 연동 1→1, 기법 모름, 기능 0
        self.assertEqual(lang, {"lv": 1.5, "unknown": 1, "repos": 1})    # 커밋 10→2, 줄 모름(by_repo 500이어도), 3일→1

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

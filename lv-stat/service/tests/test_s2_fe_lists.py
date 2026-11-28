"""프론트 API 키의 레포별 목록(api_calls.keys_by_repo·external_keys_by_repo, data_io.keys_by_repo, 2판 고침 3) 시험.

- 합성 사람(s2fixture.build_person)의 레포: web(s2fixture.react_web: 화면 Home이 /api/items를 로딩 표시·보이는 실패 처리와 함께 부르고,
  외부 주소 api.open-meteo.com/v1/forecast를 처리 없이 부른다). 사본(web2)은 web의 원격을 한 번 더 받은 것(첫 커밋이 같은 사본 =
  같은 프로젝트)이다. plain은 처리 없이 내 API 하나를 부르는 다른 프로젝트다.
- 해시는 key_hashes와 같은 sha256('<프로젝트>|<메서드>|<경로 틀>')의 앞 12자다. 기대값은 시험에서 따로 계산한다(key_hash).
  프로젝트는 그 프로젝트를 처음 본 레포 키다(사본 web2의 키도 01-web).
- 목록이 key_hashes·변수 값과 맞는지 LLM 보충을 끈 마무리(s2_final) 뒤의 기록으로 본다(규칙 값).
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import hashlib
import shutil
import tempfile
import unittest

from s2fixture import OWN, build_person, out_json, react_web, run_s2


def key_hash(text):
    """API 키 해시를 시험 쪽에서 따로 낸다: sha256(text)의 앞 12자(text = '<프로젝트>|<메서드>|<경로 틀>')"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


ITEMS = key_hash("01-web|GET|/api/items")       # 로딩 표시·보이는 실패 처리가 있는 내 API
WEATHER = key_hash("01-web|GET|/v1/forecast")   # 외부 주소(api.open-meteo.com), 처리 없음
USERS = key_hash("02-plain|GET|/api/users")     # 처리 없는 내 API(다른 프로젝트)
PLAIN = [(OWN, "plain init", {"package.json": '{"dependencies": {"react": "18.2.0"}}\n',
          "src/pages/List.jsx": "export default function List() {\n  const load = () => fetch('/api/users');\n"
                                "  return <button onClick={load}>c</button>;\n}\n"}, "2026-02-02")]


class FeListsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-fe-lists-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_key_lists_match_values(self):
        home = build_person(self.tmp, [("web", react_web())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        V = out_json(home, "final-fe.json")["variables"]
        api, dio = V["api_calls"], V["data_io"]
        self.assertEqual(api["value"], 2)
        self.assertEqual(sorted(api["keys_by_repo"]["01-web"]), sorted(api["key_hashes"]))
        self.assertEqual(len(api["external_keys_by_repo"]["01-web"]), 1)
        self.assertLessEqual(set(api["external_keys_by_repo"]["01-web"]), set(api["key_hashes"]))
        self.assertEqual(len({h for hs in dio["keys_by_repo"].values() for h in hs}), dio["value"])

    def test_same_project_keys_listed_in_both_repos(self):
        home = build_person(self.tmp, [("web", react_web()), ("web2", ("copy", "web"))]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        V = out_json(home, "final-fe.json")["variables"]
        api = V["api_calls"]
        self.assertEqual(api["keys_by_repo"]["01-web"], api["keys_by_repo"]["02-web2"])
        self.assertEqual(api["value"], 2)

    def test_copy_lists_data_io_key_in_both_repos(self):
        # 송수신 키는 그 키의 송수신 줄이 ok인 레포마다 든다(처음 센 레포만이 아님). 값은 1판대로 ok 줄(레포·키마다 한 줄) 수라서
        # 사본이 같은 ok 키를 되풀이하면 두 번 센다: |∪keys_by_repo| = 서로 다른 ok 키 1개, 값 2. 사본이 없으면 둘이 같다(위 첫 시험).
        home = build_person(self.tmp, [("web", react_web()), ("web2", ("copy", "web"))]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        dio = out_json(home, "final-fe.json")["variables"]["data_io"]
        self.assertEqual(dio["keys_by_repo"], {"01-web": [ITEMS], "02-web2": [ITEMS]})
        self.assertEqual(dio["value"], 2)

    def test_empty_repo_lists_left_out(self):
        # 목록이 빈 레포는 넣지 않는다(F external 갈래는 external_keys_by_repo의 레포 이름을 본다). 레포마다 그 레포에서 센 키만 든다.
        home = build_person(self.tmp, [("web", react_web()), ("plain", PLAIN)]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        V = out_json(home, "final-fe.json")["variables"]
        api, dio = V["api_calls"], V["data_io"]
        self.assertEqual(api["keys_by_repo"], {"01-web": sorted([ITEMS, WEATHER]), "02-plain": [USERS]})
        self.assertEqual(api["external_keys_by_repo"], {"01-web": [WEATHER]})
        self.assertEqual(dio["keys_by_repo"], {"01-web": [ITEMS]})


if __name__ == "__main__":
    unittest.main()

"""모바일 앱 코드를 프론트엔드 앱 값에 넣음(api_calls·events·data_io·stats.mobile, 2판 고침 5) 시험.

- 합성 사람(s2fixture.build_person)의 레포: web(s2fixture.react_web: 화면 Home이 내 API /api/items와 외부 주소를 부르고
  버튼 onClick 2개), app(s2fixture.rn_app: Expo·React Native 앱 App.js가 /v1/items를 부르는 처리 함수 go를 버튼 onPress에 붙임).
  app·kit·droid는 모바일 키를 넣는 네 곳(RN HTTP 경로·RN HTTP base만·RN BaaS SDK·Android mobile_scan)을 모두 지난다.
  droid는 Android(Kotlin) 파일만 있는 레포다(ff.kind == 'mobile', Expo·RN 표시 ff.mobile은 없음).
  mono는 한 레포(같은 프로젝트)에 웹 화면 web/(react_web)과 Expo·RN 앱 app/(rn_app의 package.json·app.json)을 두고, 앱 App.js가
  웹과 같은 API(GET /api/items)를 부른다: 합집합(웹 키 ∪ 모바일 키)과 합(웹 키 수 + 모바일 키 수)이 갈리는 경우다.
- 해시는 cat_fe의 키 해시와 같은 sha256('<프로젝트>|<메서드 또는 SDK>|<경로 틀 또는 테이블>[|<동작>]')의 앞 12자다.
  기대값은 시험에서 따로 계산한다(key_hash). 프로젝트는 그 프로젝트를 처음 본 레포 키다.
- 마무리(s2_final, LLM 보충 끔) 뒤의 기록과 계산(calc.calc_person, PROBE_CALC)으로 본다(규칙 값).
  마무리의 LLM 답 반영은 탐침으로 cat_fe.finalize를 바로 부른다(합성 기록·합성 답).
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import hashlib
import json
import shutil
import tempfile
import unittest

from s2fixture import OWN, PROBE_CALC, RN_APP, RN_APP_JSON, RN_PKG, build_person, out_json, probe, react_web, rn_app, run_s2


def key_hash(text):
    """API 키 해시를 시험 쪽에서 따로 낸다: sha256(text)의 앞 12자"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def union(by_repo):
    return {h for hs in by_repo.values() for h in hs}


KIT_PKG = '{"dependencies": {"react-native": "0.74.0", "expo": "51.0.0", "@supabase/supabase-js": "2.43.0"}}\n'
KIT_APP = """import { createClient } from '@supabase/supabase-js';
import { Button } from 'react-native';

const supabase = createClient(process.env.EXPO_PUBLIC_SUPABASE_URL, process.env.EXPO_PUBLIC_SUPABASE_KEY);

export default function Kit() {
  const ping = () => fetch(process.env.EXPO_PUBLIC_API_URL);
  const notes = () => supabase.from('notes').select('*');
  return <Button onPress={ping} title="ping" />;
}
"""
KIT = [(OWN, "kit init", {"package.json": KIT_PKG, "App.js": KIT_APP}, "2026-02-03")]
DROID_API = """import android.widget.Button
import retrofit2.http.GET

interface Api {
    @GET("/v1/users")
    fun users(): List<String>
}

fun bind(button: Button, load: () -> Unit) {
    button.setOnClickListener { load() }
}
"""
DROID = [(OWN, "droid init", {"app/src/main/java/com/example/Api.kt": DROID_API}, "2026-02-04")]
APP_ITEMS = key_hash("02-app|GET|/v1/items")             # RN HTTP 호출(경로)
KIT_BASE = key_hash("03-kit|GET|/")                      # RN HTTP 호출(주소가 base뿐: 환경 변수)
KIT_NOTES = key_hash("03-kit|supabase|notes|select")     # RN BaaS SDK 동작
DROID_USERS = key_hash("04-droid|GET|/v1/users")         # Android Retrofit @GET(mobile_scan)
MONO_APP = RN_APP.replace("fetch('/v1/items')", "fetch('/api/items')")   # rn_app의 App.js에서 주소만 웹 화면과 같은 API로
MONO = react_web(folder="web") + [(OWN, "app init", {"app/package.json": RN_PKG, "app/app.json": RN_APP_JSON, "app/App.js": MONO_APP}, "2026-02-02")]
MONO_ITEMS = key_hash("01-mono|GET|/api/items")          # 웹 화면과 앱이 같이 부르는 키(같은 프로젝트·메서드·경로 틀)
MONO_WEATHER = key_hash("01-mono|GET|/v1/forecast")      # 웹 화면만 부르는 외부 주소(api.open-meteo.com) 키

# argv[2] = {"data": 추출기 기록, "answers": LLM 답} → cat_fe.finalize(None, data, answers)의 변수 기록
PROBE_FINALIZE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import cat_fe
x = json.loads(sys.argv[2])
print(json.dumps(cat_fe.finalize(None, x['data'], x['answers'])['variables'], ensure_ascii=False))
"""


def fe_record(api_value, mobile_keys_by_repo, dio_value, dio_state, targets):
    """마무리 탐침에 넘기는 합성 추출기 기록(cat_fe.extract 기록 중 finalize가 읽는 칸만)."""
    return dict(variables=dict(api_calls=dict(value=api_value, state="value_rule", key_hashes=[], mobile_keys_by_repo=mobile_keys_by_repo),
                               data_io=dict(value=dio_value, state=dio_state), events=dict(value=1, state="value_rule")),
                s5_targets=targets, stats=dict(projects={}))


def target(tid, var, template):
    return dict(target_id=tid, var=var, repo="01-mono", template=template, trace="has_trace")


class FeMobileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-fe-mobile-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_mobile_keys_and_events_counted(self):
        home = build_person(self.tmp, [("web", react_web()), ("app", rn_app())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); V = fe["variables"]
        self.assertEqual(V["api_calls"]["value"], 3)                                   # 웹 2 + 앱 1
        self.assertEqual(list(V["api_calls"]["mobile_keys_by_repo"]), ["02-app"])
        self.assertEqual(V["events"]["value"], 3)                                      # onClick 2 + onPress 1
        self.assertEqual(V["events"]["by_repo"], {"01-web": 2, "02-app": 1})
        self.assertEqual(fe["stats"]["mobile"]["repos"], ["02-app"])
        # 웹 키가 있으면 송수신은 지금 그대로(웹 /api/items의 로딩 표시·보이는 실패 처리 1). 모바일 키가 있어도 unknown_mobile이 아니다
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (1, "value_rule"))

    def test_mobile_only_data_io_is_unknown(self):
        home = build_person(self.tmp, [("app", rn_app())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        dio = out_json(home, "final-fe.json")["variables"]["data_io"]
        self.assertIsNone(dio["value"]); self.assertEqual(dio["state"], "unknown_mobile")
        F = probe(home, PROBE_CALC, "P01")["F"]
        self.assertEqual((F["lv"], F["unknown"]), (1.0, 1))                           # API 1(→1)·이벤트 1(→1), 송수신 모름

    def test_web_only_unchanged(self):
        home = build_person(self.tmp, [("web", react_web())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); V = fe["variables"]
        self.assertEqual((V["api_calls"]["value"], V["events"]["value"]), (2, 2))
        self.assertIsInstance(V["data_io"]["value"], int)
        self.assertEqual(fe["stats"]["mobile"]["repos"], [])

    def test_key_lists_cover_every_mobile_key_site(self):
        # 모바일 키를 넣는 네 곳(RN HTTP 경로·base만, RN BaaS, mobile_scan)이 모두 레포별 목록에 든다.
        # 성질: |∪keys_by_repo ∪ ∪mobile_keys_by_repo| == api_calls.value, Σevents.by_repo == events.value(레포별 다시 세기 재료).
        home = build_person(self.tmp, [("web", react_web()), ("app", rn_app()), ("kit", KIT), ("droid", DROID)])
        run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); api, ev = fe["variables"]["api_calls"], fe["variables"]["events"]
        self.assertEqual(api["mobile_keys_by_repo"], {"02-app": [APP_ITEMS], "03-kit": sorted([KIT_BASE, KIT_NOTES]), "04-droid": [DROID_USERS]})
        self.assertEqual(api["value"], 6)                                              # 웹 2 + app 1 + kit 2 + droid 1
        self.assertEqual(len(union(api["keys_by_repo"]) | union(api["mobile_keys_by_repo"])), api["value"])
        self.assertEqual(ev["by_repo"], {"01-web": 2, "02-app": 1, "03-kit": 1, "04-droid": 1})   # droid: setOnClickListener(mobile_scan)
        self.assertEqual(sum(ev["by_repo"].values()), ev["value"])
        self.assertEqual(fe["stats"]["mobile"]["repos"], ["02-app", "03-kit", "04-droid"])

    def test_monorepo_web_and_app_same_api_counted_once(self):
        # 한 레포(같은 프로젝트)의 웹 화면 web/과 Expo·RN 앱 app/이 같은 API(GET /api/items)를 부르면 값에 한 번만 든다.
        # 웹 키 2(/api/items·외부 /v1/forecast) ∪ 모바일 키 1(/api/items, 웹 키와 같음) = 2(합 3이 아님). 웹 키가 있으니 송수신은 지금 그대로.
        home = build_person(self.tmp, [("mono", MONO)]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); V = fe["variables"]; api = V["api_calls"]
        self.assertEqual(api["keys_by_repo"], {"01-mono": sorted([MONO_ITEMS, MONO_WEATHER])})
        self.assertEqual(api["mobile_keys_by_repo"], {"01-mono": [MONO_ITEMS]})
        self.assertEqual(api["value"], 2)
        self.assertEqual(len(union(api["keys_by_repo"]) | union(api["mobile_keys_by_repo"])), api["value"])
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (1, "value_rule"))
        self.assertEqual(V["events"]["by_repo"], {"01-mono": 3})                      # onClick 2 + onPress 1
        self.assertEqual(fe["stats"]["mobile"]["repos"], ["01-mono"])

    def test_finalize_keeps_union_and_unknown_mobile(self):
        # LLM 답 반영(지금 스테이징은 답 없음): 답 없는 unknown_mobile 송수신은 None 그대로, LLM이 더하면 그 값.
        # LLM이 찾은 API가 모바일 키와 같으면(같은 프로젝트·메서드·경로) 더하지 않는다(값은 웹 키 ∪ 모바일 키 ∪ LLM 키).
        mono = {"01-mono": [key_hash("01-mono|GET|/v1/items")]}
        cases = [
            ("답 없음", fe_record(1, mono, None, "unknown_mobile", []), {}, (1, None, "unknown_mobile")),
            ("API 답이 모바일 키와 같음", fe_record(1, mono, None, "unknown_mobile", [target("t1", "api_calls", "fe.api_url")]),
             {"t1": {"decision": "yes", "value": {"method": "GET", "path": "/v1/items"}}}, (1, None, "unknown_mobile")),
            ("API 답이 새 키", fe_record(1, mono, None, "unknown_mobile", [target("t1", "api_calls", "fe.api_url")]),
             {"t1": {"decision": "yes", "value": {"method": "GET", "path": "/v1/other"}}}, (2, None, "unknown_mobile")),
            ("송수신 답", fe_record(1, mono, None, "unknown_mobile", [target("t1", "data_io", "fe.data_io")]),
             {"t1": {"decision": "yes"}}, (1, 1, "value_llm")),
            ("웹 송수신 0은 0", fe_record(1, {}, 0, "zero_unused", []), {}, (1, 0, "zero_unused")),
        ]
        home = tempfile.mkdtemp(prefix="home-", dir=self.tmp)          # 탐침의 작업 폴더(s2lib가 불러올 때 정함). 읽을 파일은 없다
        for label, data, answers, want in cases:
            with self.subTest(label):
                V = probe(home, PROBE_FINALIZE, json.dumps({"data": data, "answers": answers}))
                self.assertEqual((V["api_calls"]["value"], V["data_io"]["value"], V["data_io"]["state"]), want)


if __name__ == "__main__":
    unittest.main()

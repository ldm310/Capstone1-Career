"""모바일 앱 코드를 프론트엔드 앱 값에 넣음(api_calls·events·data_io·stats.mobile, 2판 고침 5) 시험.

- 합성 사람(s2fixture.build_person)의 레포: web(s2fixture.react_web: 화면 Home이 내 API /api/items와 외부 주소를 부르고
  버튼 onClick 2개), app(s2fixture.rn_app: Expo·React Native 앱 App.js가 /v1/items를 부르는 처리 함수 go를 버튼 onPress에 붙임).
  app·kit·droid는 모바일 키를 넣는 네 곳(RN HTTP 경로·RN HTTP base만·RN BaaS SDK·Android mobile_scan)을 모두 지난다.
  droid는 Android(Kotlin) 파일만 있는 레포다(ff.kind == 'mobile', Expo·RN 표시 ff.mobile은 없음).
  mono는 한 레포(같은 프로젝트)에 웹 화면 web/(react_web)과 Expo·RN 앱 app/(rn_app의 package.json·app.json)을 두고, 앱 App.js가
  웹과 같은 API(GET /api/items)를 부른다: 합집합(웹 키 ∪ 모바일 키)과 합(웹 키 수 + 모바일 키 수)이 갈리는 경우다.
- 주소를 못 푸는 모바일 API 호출: ios(iOS URLSession, mobile_scan은 주소를 늘 못 풂)·flutter(Flutter http.get, .dart는 cat_fe_lex가
  글자를 읽지 않아 주소를 못 풂)·rn_unres(RN fetch(받은 값)). 키가 0개라 API·송수신은 0이 아니라 모름(unknown_mobile)이다.
  rn_static(RN fetch('/data/menu.json'))은 주소는 풀리지만 정적 파일 요청이라 API 호출이 아니다(웹과 같은 규칙, 확인된 0).
  plain은 처리 없이 내 API 하나를 부르는 웹 화면이다(웹 키는 있으나 송수신 0). droid_cmt·flutter_cmt는 주석 처리한 호출·처리 함수를
  산 것 옆에 둔다. server는 android import가 없는 Java(Spring)·Kotlin(Ktor) 파일이라 모바일 코드가 아니다. noapi는 API 없이 버튼만,
  unres는 주소를 못 푸는 웹 fetch(받은 값) 하나다.
- 해시는 cat_fe의 키 해시와 같은 sha256('<프로젝트>|<메서드 또는 SDK>|<경로 틀 또는 테이블>[|<동작>]')의 앞 12자다.
  기대값은 시험에서 따로 계산한다(key_hash). 프로젝트는 그 프로젝트를 처음 본 레포 키다.
- 마무리(s2_final, LLM 보충 끔) 뒤의 기록과 계산(calc.calc_person, PROBE_CALC)으로 본다(규칙 값).
  마무리의 LLM 답 반영은 탐침으로 cat_fe.finalize를 바로 부른다(합성 기록·합성 답). 주석을 가린 사본은 탐침으로 cat_fe._native_code를 부른다.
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

# ---- 주소를 못 푸는 모바일 API 호출(키 0개)
IOS_VC = """import UIKit

class ViewController: UIViewController {
    @IBAction func load(_ sender: Any) {
        let url = URL(string: "https://example.com/v1/items")!
        URLSession.shared.dataTask(with: url) { _, _, _ in }.resume()
    }
}
"""
IOS = [(OWN, "ios init", {"App/ViewController.swift": IOS_VC}, "2026-02-05")]
FLUTTER_HOME = """import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

class Home extends StatelessWidget {
  void load() {
    http.get(Uri.parse('/v1/items'));
  }

  @override
  Widget build(BuildContext context) {
    return ElevatedButton(onPressed: load, child: const Text('go'));
  }
}
"""
FLUTTER = [(OWN, "flutter init", {"lib/home.dart": FLUTTER_HOME}, "2026-02-05")]
RN_UNRES_APP = """import React from 'react';
import { Button } from 'react-native';

export default function App({ url }) {
  const go = () => fetch(url);
  return <Button onPress={go} title="go" />;
}
"""
RN_UNRES = [(OWN, "app init", {"package.json": RN_PKG, "app.json": RN_APP_JSON, "App.js": RN_UNRES_APP}, "2026-02-02")]
RN_STATIC = [(OWN, "app init", {"package.json": RN_PKG, "app.json": RN_APP_JSON,
                                "App.js": RN_APP.replace("fetch('/v1/items')", "fetch('/data/menu.json')")}, "2026-02-02")]   # 정적 파일 요청뿐
# ---- 웹 화면(모바일 아님)
REACT_ONLY_PKG = '{"dependencies": {"react": "18.2.0"}}\n'
PLAIN = [(OWN, "plain init", {"package.json": REACT_ONLY_PKG,
                              "src/pages/List.jsx": "export default function List() {\n  const load = () => fetch('/api/users');\n"
                                                    "  return <button onClick={load}>c</button>;\n}\n"}, "2026-02-02")]
NOAPI = [(OWN, "noapi init", {"package.json": REACT_ONLY_PKG,
                              "src/pages/Btn.jsx": "export default function Btn() {\n  const go = () => console.log('x');\n"
                                                   "  return <button onClick={go}>x</button>;\n}\n"}, "2026-02-03")]
UNRES = [(OWN, "unres init", {"package.json": REACT_ONLY_PKG,
                              "src/pages/U.jsx": "export default function U({ url }) {\n  const go = () => fetch(url);\n"
                                                 "  return <button onClick={go}>u</button>;\n}\n"}, "2026-02-04")]
SPRING = """package com.example;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ItemController {
    // @GET("/v1/old")
    @GetMapping("/api/items")
    public String items() { return "ok"; /* setOnClickListener { } */ }
}
"""
KTOR = """package com.example

import io.ktor.server.routing.get

// @GET("/v1/old")
fun route() {
    val x = "https://example.com/v1/items"
}
"""
SERVER = [(OWN, "server init", {"src/main/java/com/example/ItemController.java": SPRING, "src/main/kotlin/com/example/Route.kt": KTOR}, "2026-02-05")]
# ---- 주석 처리한 네이티브 모바일 코드(산 것 옆에)
DROID_CMT = """import android.widget.Button
import retrofit2.http.GET
import retrofit2.http.POST

interface Api {
    @GET("/v1/users")
    fun users(): List<String>

    @POST("https://api.example.com/v1/items")   // 주소 안의 //는 주석이 아니다
    fun add(): String

    // @GET("/v1/old")
    // fun old(): List<String>

    /* @DELETE("/v1/legacy")
       fun legacy(): String */
}

fun bind(button: Button, load: () -> Unit) {
    val pattern = "/*"
    button.setOnClickListener { load() }
    // button.setOnLongClickListener { load(); true }
    /* button.setOnTouchListener { _, _ -> false } */
}
"""
FLUTTER_CMT = """import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

class Home extends StatelessWidget {
  void load() {}

  @override
  Widget build(BuildContext context) {
    // http.get(Uri.parse('/v1/old'));
    return ElevatedButton(
      onPressed: load,
      // onLongPress: () => load(),
      /* onLongPress: () { load(); }, */
      child: const Text('go'),
    );
  }
}
"""
CMT = [("droid", [(OWN, "droid init", {"app/src/main/java/com/example/Api.kt": DROID_CMT}, "2026-02-04")]),
       ("flutter", [(OWN, "flutter init", {"lib/home.dart": FLUTTER_CMT}, "2026-02-05")])]
CMT_USERS = key_hash("01-droid|GET|/v1/users")           # 산 @GET
CMT_ITEMS = key_hash("01-droid|POST|/v1/items")          # 산 @POST(주소에 //가 든 절대 주소, 경로 틀은 /v1/items)
MOBILE_NUMS = ("my_files", "my_lines", "api_keys", "api_keys_app_only", "api_sites", "api_unresolved", "baas_sites", "events")
# ---- 흔한 Android·Flutter 배치(최종 검토 고침): API 파일에 android·flutter import가 없어 cat_fe가 모바일 코드로 읽지 않는다
# (Retrofit 인터페이스는 retrofit2.http만, Flutter 서비스 클래스는 package:http만 부름). 모바일 API 호출 곳은 0곳이고, 화면 파일
# (android·flutter import)의 처리 함수만 센다. 모바일 앱 코드가 있으니 API·송수신 0은 '안 씀'이 아니라 모름이다.
SPLIT_KT_API = """package com.example.app

import retrofit2.http.GET

interface ApiService {
    @GET("/v1/items")
    suspend fun items(): List<String>
}
"""
SPLIT_KT_MAIN = """package com.example.app

import android.os.Bundle
import android.widget.Button
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val button = Button(this)
        button.setOnClickListener { load() }
    }

    private fun load() {}
}
"""
SPLIT_DART_API = """import 'package:http/http.dart' as http;

class ItemsApi {
  Future<http.Response> fetch() {
    return http.get(Uri.parse('https://example.com/v1/items'));
  }
}
"""
SPLIT_DART_HOME = """import 'package:flutter/material.dart';

import 'services/api.dart';

class Home extends StatelessWidget {
  Home({super.key});

  final ItemsApi items = ItemsApi();

  @override
  Widget build(BuildContext context) {
    return ElevatedButton(onPressed: () => items.fetch(), child: const Text('go'));
  }
}
"""
SPLIT = [("Android", "droid", [(OWN, "droid init", {"app/src/main/java/com/example/app/ApiService.kt": SPLIT_KT_API,
                                                    "app/src/main/java/com/example/app/MainActivity.kt": SPLIT_KT_MAIN}, "2026-02-04")]),
         ("Flutter", "flutter", [(OWN, "flutter init", {"lib/services/api.dart": SPLIT_DART_API, "lib/home.dart": SPLIT_DART_HOME},
                                  "2026-02-05")])]
# argv[2] = 단위 목록 → [calc.calc_person('P01')의 F, subset.recompute('F', calc.load('P01'), 단위)]
PROBE_SUB_F = """
import json, sys
sys.path.insert(0, sys.argv[1])
import calc, subset
print(json.dumps([calc.calc_person('P01')['F'], subset.recompute('F', calc.load('P01'), json.loads(sys.argv[2]))], ensure_ascii=False))
"""

# argv[2] = {"data": 추출기 기록, "answers": LLM 답} → cat_fe.finalize(None, data, answers)의 변수 기록
PROBE_FINALIZE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import cat_fe
x = json.loads(sys.argv[2])
print(json.dumps(cat_fe.finalize(None, x['data'], x['answers'])['variables'], ensure_ascii=False))
"""
# argv[2] = [[경로, 글], ...] → 글마다 cat_fe._native_code(글, 경로)(주석을 빈칸으로 바꾼 사본)
PROBE_NATIVE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import cat_fe
print(json.dumps([cat_fe._native_code(t, p) for p, t in json.loads(sys.argv[2])]))
"""
# (경로, 글, 같은 자리에 그대로 남을 조각, 사라질 조각): 언어마다 글자(문자열)·문자 상수·주석 규칙을 하나씩 본다
NATIVE_CASES = [
    ("Api.kt", 'val u = "https://a.example/v1" // tail\nlive()\n', ['"https://a.example/v1"', "live()"], ["tail"]),
    ("Api.kt", 'val p = "/*"\nlive()\n/* old() */\n', ['"/*"', "live()"], ["old()"]),
    ("Api.kt", "/* a /* b */ old() */\nlive()\n", ["live()"], ["old()"]),                       # Kotlin 구역 주석은 겹친다
    ("Api.java", "/* a /* b */ live();\n", ["live();"], ["b"]),                                 # Java는 안 겹친다
    ("Api.kt", "val q = '\"'; live() // x\n", ["'\"'", "live()"], ["x"]),                       # 문자 상수 안의 "
    ("Api.kt", 'val s = """a // b /* c"""\nlive() // gone\n', ['"""a // b /* c"""', "live()"], ["gone"]),
    ("Api.kt", 'val s = "${f("//")}"; live() /* old() */\n', ['"${f("//")}"', "live()"], ["old()"]),   # ${} 안의 글자
    ("Api.kt", 'val s = "a\\"// b"; live() // old()\n', ['"a\\"// b"', "live()"], ["old()"]),           # \" 다음도 글자
    ("Api.kt", "fun `it's ok`() { live() } // old()\n", ["live()"], ["old()"]),                 # 역따옴표 이름 안의 '
    ("Api.kt", "live()\n/* old()\nmore()\n", ["live()"], ["old()", "more()"]),                   # 닫히지 않은 구역 주석은 글 끝까지
    ("Api.java", 'String s = """\n  // x\n  """;\nlive(); // old()\n', ["// x", "live();"], ["old()"]),
    ("home.dart", "var r = r'\\'; live(); // old()\n", ["r'\\'", "live();"], ["old()"]),         # raw 글자에는 \ 풀이가 없다
    ("home.dart", "var s = '''a // b''';\nlive(); // old()\n", ["'''a // b'''", "live();"], ["old()"]),
    ("home.dart", "/* a /* b */ old() */ live();\n", ["live();"], ["old()"]),
    ("Home.swift", 'let s = #"a\\"#; live() // old()\n', ['#"a\\"#', "live()"], ["old()"]),     # raw 글자 #"…"#
    ("Home.swift", 'let s = "\\(f("//"))"; live() // old()\n', ["live()"], ["old()"]),         # \(…) 안의 글자
    ("Home.swift", 'let s = """\n// not a comment\n"""\nlive() // old()\n', ["// not a comment", "live()"], ["old()"]),
    ("Home.swift", "/* a /* b */ old() */ live()\n", ["live()"], ["old()"]),
]


def fe_record(api_value, mobile_keys_by_repo, dio_value, dio_state, targets, api_state="value_rule"):
    """마무리 탐침에 넘기는 합성 추출기 기록(cat_fe.extract 기록 중 finalize가 읽는 칸만)."""
    return dict(variables=dict(api_calls=dict(value=api_value, state=api_state, key_hashes=[], mobile_keys_by_repo=mobile_keys_by_repo),
                               data_io=dict(value=dio_value, state=dio_state), events=dict(value=1, state="value_rule")),
                s5_targets=targets, stats=dict(projects={}))


def target(tid, var, template):
    return dict(target_id=tid, var=var, repo="01-mono", template=template, trace="has_trace")


class FeMobileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-fe-mobile-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_person(self, repos):
        """새 하위 폴더에 합성 사람을 만들고 cat_fe·마무리를 돌린다. -> (home, final-fe 기록)"""
        home = build_person(tempfile.mkdtemp(prefix="p-", dir=self.tmp), repos); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        return home, out_json(home, "final-fe.json")

    def lv_f(self, home):
        F = probe(home, PROBE_CALC, "P01")["F"]
        return F["lv"], F["unknown"]

    def test_mobile_keys_and_events_counted(self):
        home = build_person(self.tmp, [("web", react_web()), ("app", rn_app())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); V = fe["variables"]
        self.assertEqual(V["api_calls"]["value"], 3)                                   # 웹 2 + 앱 1
        self.assertEqual(list(V["api_calls"]["mobile_keys_by_repo"]), ["02-app"])
        self.assertEqual(V["events"]["value"], 3)                                      # onClick 2 + onPress 1
        self.assertEqual(V["events"]["by_repo"], {"01-web": 2, "02-app": 1})
        self.assertEqual(fe["stats"]["mobile"]["repos"], ["02-app"])
        # 웹 송수신 값이 1 이상이면 지금 그대로(웹 /api/items의 로딩 표시·보이는 실패 처리 1). 모바일 호출이 있어도 unknown_mobile이 아니다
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
        # 모바일 API 호출 곳(stats.mobile.api_sites_by_repo)은 네 곳 모두를 레포별로 센다. 정적 파일 요청이 없으니 합 = api_sites(RN HTTP·mobile_scan) + baas_sites.
        home = build_person(self.tmp, [("web", react_web()), ("app", rn_app()), ("kit", KIT), ("droid", DROID)])
        run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); api, ev = fe["variables"]["api_calls"], fe["variables"]["events"]
        self.assertEqual(api["mobile_keys_by_repo"], {"02-app": [APP_ITEMS], "03-kit": sorted([KIT_BASE, KIT_NOTES]), "04-droid": [DROID_USERS]})
        self.assertEqual(api["value"], 6)                                              # 웹 2 + app 1 + kit 2 + droid 1
        self.assertEqual(len(union(api["keys_by_repo"]) | union(api["mobile_keys_by_repo"])), api["value"])
        self.assertEqual(ev["by_repo"], {"01-web": 2, "02-app": 1, "03-kit": 1, "04-droid": 1})   # droid: setOnClickListener(mobile_scan)
        self.assertEqual(sum(ev["by_repo"].values()), ev["value"])
        sm = fe["stats"]["mobile"]
        self.assertEqual(sm["repos"], ["02-app", "03-kit", "04-droid"])
        self.assertEqual(sm["api_sites_by_repo"], {"02-app": 1, "03-kit": 2, "04-droid": 1})   # kit: fetch(base만) + supabase.from().select
        self.assertEqual(sum(sm["api_sites_by_repo"].values()), sm["api_sites"] + sm["baas_sites"])

    def test_monorepo_web_and_app_same_api_counted_once(self):
        # 한 레포(같은 프로젝트)의 웹 화면 web/과 Expo·RN 앱 app/이 같은 API(GET /api/items)를 부르면 값에 한 번만 든다.
        # 웹 키 2(/api/items·외부 /v1/forecast) ∪ 모바일 키 1(/api/items, 웹 키와 같음) = 2(합 3이 아님). 웹 송수신이 1이니 지금 그대로.
        home = build_person(self.tmp, [("mono", MONO)]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
        fe = out_json(home, "final-fe.json"); V = fe["variables"]; api = V["api_calls"]
        self.assertEqual(api["keys_by_repo"], {"01-mono": sorted([MONO_ITEMS, MONO_WEATHER])})
        self.assertEqual(api["mobile_keys_by_repo"], {"01-mono": [MONO_ITEMS]})
        self.assertEqual(api["value"], 2)
        self.assertEqual(len(union(api["keys_by_repo"]) | union(api["mobile_keys_by_repo"])), api["value"])
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (1, "value_rule"))
        self.assertEqual(V["events"]["by_repo"], {"01-mono": 3})                      # onClick 2 + onPress 1
        self.assertEqual(fe["stats"]["mobile"]["repos"], ["01-mono"])

    def test_ios_only_unresolved_api_is_unknown(self):
        # (a) iOS URLSession은 주소를 못 풀어(mobile_scan path 없음) 키가 없다. 웹·모바일 키가 0개인데 내 줄에 모바일 API 호출이
        # 1곳 있으니 API·송수신은 0('안 씀')이 아니라 모름이다. 이벤트(@IBAction)는 센다.
        home, fe = self.run_person([("ios", IOS)])
        V = fe["variables"]
        self.assertEqual((V["api_calls"]["value"], V["api_calls"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["events"]["value"], V["events"]["state"], V["events"]["by_repo"]), (1, "value_rule", {"01-ios": 1}))
        self.assertEqual(V["api_calls"]["mobile_keys_by_repo"], {})
        self.assertEqual(fe["stats"]["mobile"]["api_sites_by_repo"], {"01-ios": 1})
        self.assertEqual(self.lv_f(home), (1.0, 2))                                    # 이벤트 1(→1), API·송수신 모름

    def test_flutter_only_unresolved_api_is_unknown(self):
        # (b) Flutter http.get(Uri.parse(…))도 주소를 못 푼다(.dart는 cat_fe_lex가 글자를 읽지 않음). (a)와 같다(onPressed는 센다).
        home, fe = self.run_person([("flutter", FLUTTER)])
        V = fe["variables"]
        self.assertEqual((V["api_calls"]["value"], V["api_calls"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["events"]["value"], V["events"]["state"], V["events"]["by_repo"]), (1, "value_rule", {"01-flutter": 1}))
        self.assertEqual(V["api_calls"]["mobile_keys_by_repo"], {})
        self.assertEqual(fe["stats"]["mobile"]["api_sites_by_repo"], {"01-flutter": 1})
        self.assertEqual(self.lv_f(home), (1.0, 2))

    def test_rn_only_unresolved_api_is_unknown(self):
        # RN fetch(받은 값)은 주소를 못 풀어 stats.mobile.api_unresolved에만 들던 곳이다. 그 곳도 모바일 API 호출로 세어 API·송수신은 모름.
        home, fe = self.run_person([("app", RN_UNRES)])
        V, sm = fe["variables"], fe["stats"]["mobile"]
        self.assertEqual((V["api_calls"]["value"], V["api_calls"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"]), (None, "unknown_mobile"))
        self.assertEqual((V["events"]["value"], sm["api_unresolved"], sm["api_sites_by_repo"]), (1, 1, {"01-app": 1}))
        self.assertEqual(self.lv_f(home), (1.0, 2))

    def test_native_api_file_without_mobile_import_is_unknown(self):
        # 흔한 배치(SPLIT): Android(ApiService.kt Retrofit + MainActivity.kt setOnClickListener), Flutter(lib/services/api.dart http.get +
        # 그것을 부르는 화면). API 파일은 모바일 코드로 읽지 않아 키·곳이 0이지만, 모바일 앱 코드(stats.mobile.repos)가 있으니
        # API·송수신은 0('안 씀')이 아니라 모름(None, unknown_mobile)이다. 이벤트(화면의 처리 함수 1)는 센다.
        # 부분집합(subset)도 S 안의 모바일 앱 레포(stats.mobile.repos ∩ S)로 같은 규칙을 쓰고, 모든 레포면 calc_person과 같다.
        for label, name, commits in SPLIT:
            with self.subTest(label):
                home, fe = self.run_person([(name, commits)])
                V, sm, key = fe["variables"], fe["stats"]["mobile"], "01-" + name
                self.assertEqual([(V[k]["value"], V[k]["state"]) for k in ("api_calls", "data_io")], [(None, "unknown_mobile")] * 2)
                self.assertEqual((V["events"]["value"], V["events"]["by_repo"]), (1, {key: 1}))
                self.assertEqual((sm["repos"], sm["api_sites_by_repo"], V["api_calls"]["mobile_keys_by_repo"]), ([key], {}, {}))
                person_f, sub = probe(home, PROBE_SUB_F, json.dumps([key]))
                self.assertEqual((person_f["lv"], person_f["unknown"]), (1.0, 2))           # 이벤트 1(→1), API·송수신 모름
                self.assertEqual(sub, {"lv": 1.0, "unknown": 2, "repos": 1})

    def test_rn_static_file_fetch_is_not_an_api_site(self):
        # 정적 파일(.json 등) 요청은 웹과 같은 규칙으로 API 호출이 아니다(주소는 풀림). 모바일 API 호출 곳으로 세지 않는다
        # (stats.mobile.api_sites·api_unresolved에는 지금처럼 든다). 최종 검토 고침: 모바일 앱 코드(stats.mobile.repos)가 있으니 키 0개인
        # API와 송수신 0은 곳이 0곳이어도 확인된 0이 아니라 모름이다(앞판은 곳이 1곳 이상일 때만 모름이라 이 앱은 0이었다).
        home, fe = self.run_person([("app", RN_STATIC)])
        V, sm = fe["variables"], fe["stats"]["mobile"]
        self.assertEqual([(V[k]["value"], V[k]["state"]) for k in ("api_calls", "data_io")], [(None, "unknown_mobile")] * 2)
        self.assertEqual((sm["api_sites"], sm["api_unresolved"], sm["api_sites_by_repo"], sm["repos"]), (1, 1, {}, ["01-app"]))
        self.assertEqual(self.lv_f(home), (1.0, 2))                                    # 이벤트 1(→1), API·송수신 모름

    def test_web_key_without_data_io_and_rn_app_is_unknown(self):
        # (c) 웹 키 1개(로딩·실패 처리 없음 → 송수신 0) + RN 앱: 송수신 0은 모바일 몫을 재지 않은 0이라 모름. API는 웹 1 ∪ 앱 1 = 2.
        home, fe = self.run_person([("web", PLAIN), ("app", rn_app())])
        V = fe["variables"]
        self.assertEqual((V["api_calls"]["value"], V["api_calls"]["state"]), (2, "value_rule"))
        self.assertEqual((V["data_io"]["value"], V["data_io"]["state"], V["data_io"]["keys_by_repo"]), (None, "unknown_mobile", {}))
        self.assertEqual(fe["stats"]["mobile"]["api_sites_by_repo"], {"02-app": 1})
        self.assertEqual(self.lv_f(home), (1.0, 1))                                    # API 2(→1)·이벤트 2(→1), 송수신 모름

    def test_commented_native_code_not_counted(self):
        # (d) Kotlin·Dart 파일의 주석(// 줄·/* */ 구역) 속 @GET·@DELETE·setOn…Listener·onLongPress·http.get은 세지 않고 산 것만 센다.
        # 글자 안의 //(절대 주소)·/*("/*")는 주석이 아니다: 산 @POST 키와 산 setOnClickListener가 남는다.
        home, fe = self.run_person(CMT)
        V, sm = fe["variables"], fe["stats"]["mobile"]
        api, ev = V["api_calls"], V["events"]
        self.assertEqual(api["mobile_keys_by_repo"], {"01-droid": sorted([CMT_USERS, CMT_ITEMS])})
        self.assertEqual((api["value"], api["state"]), (2, "value_rule"))
        self.assertEqual((ev["value"], ev["by_repo"]), (2, {"01-droid": 1, "02-flutter": 1}))   # setOnClickListener 1 · onPressed 1
        self.assertEqual(sm["api_sites_by_repo"], {"01-droid": 2})                    # Dart의 http.get은 주석 속에만 있다
        self.assertEqual((sm["api_sites"], sm["api_keys"], sm["events"]), (2, 2, 2))

    def test_native_code_blanks_only_comments(self):
        # _native_code: 길이·줄바꿈이 그대로이고, 바뀐 글자는 주석 자리의 빈칸뿐이다. 글자(문자열)·문자 상수 안의 //·/*는 주석이 아니다.
        home = tempfile.mkdtemp(prefix="home-", dir=self.tmp)          # 탐침의 작업 폴더(s2lib가 불러올 때 정함). 읽을 파일은 없다
        plain = '@GET("/v1/users")\nfun users(): List<String>\n'
        outs = probe(home, PROBE_NATIVE, json.dumps([[p, t] for p, t, _, _ in NATIVE_CASES] + [["Api.kt", plain]]))
        self.assertEqual(outs[-1], plain)                                              # 주석이 없으면 그대로
        for (path, text, kept, gone), out in zip(NATIVE_CASES, outs):
            with self.subTest(path=path, text=text):
                self.assertEqual(len(out), len(text))
                self.assertTrue(all(o == t or (o == " " and t != "\n") for o, t in zip(out, text)), out)
                for k in kept:
                    i = text.index(k)
                    self.assertEqual(out[i:i + len(k)], k)
                for g in gone:
                    self.assertNotIn(g, out)

    def test_without_mobile_code_unchanged(self):
        # (e) 모바일 코드가 없는 사람은 값·상태·목록이 이번 고침 전(625f2aa)과 같다(그 코드로 낸 값을 적음). api_sites_by_repo는 빈 칸이다.
        # server(android import가 없는 Java·Kotlin)는 모바일 코드가 아니어서 주석 처리한 @GET·setOn…Listener가 있어도 아무것도 세지 않는다.
        items, weather, users = key_hash("01-web|GET|/api/items"), key_hash("01-web|GET|/v1/forecast"), key_hash("03-plain|GET|/api/users")
        with self.subTest("웹·사본·plain·server"):
            home, fe = self.run_person([("web", react_web()), ("web2", ("copy", "web")), ("plain", PLAIN), ("server", SERVER)])
            V, sm = fe["variables"], fe["stats"]["mobile"]
            api, dio, ev = V["api_calls"], V["data_io"], V["events"]
            self.assertEqual((api["value"], api["state"], api["by_repo"]), (3, "value_rule", {"01-web": 2, "02-web2": 2, "03-plain": 1}))
            self.assertEqual(api["key_hashes"], sorted([items, weather, users]))
            self.assertEqual(api["keys_by_repo"], {"01-web": sorted([items, weather]), "02-web2": sorted([items, weather]), "03-plain": [users]})
            self.assertEqual((api["external_keys_by_repo"], api["mobile_keys_by_repo"]), ({"01-web": [weather], "02-web2": [weather]}, {}))
            self.assertEqual((dio["value"], dio["state"], dio["by_repo"], dio["keys_by_repo"]),
                             (2, "value_rule", {"01-web": 1, "02-web2": 1, "03-plain": 0}, {"01-web": [items], "02-web2": [items]}))
            self.assertEqual((ev["value"], ev["state"], ev["by_repo"]), (5, "value_rule", {"01-web": 2, "02-web2": 2, "03-plain": 1}))
            self.assertEqual([(t["target_id"], t["var"], t["template"]) for t in fe["s5_targets"]],
                             [("P01.fe.data_io.1", "data_io", "fe.data_io"), ("P01.fe.data_io.2", "data_io", "fe.data_io")])
            self.assertEqual(({k: sm[k] for k in MOBILE_NUMS}, sm["repos"], sm["files"]), (dict.fromkeys(MOBILE_NUMS, 0), [], {}))
            self.assertEqual(self.lv_f(home), (1.3, 1))
            self.assertEqual(sm["api_sites_by_repo"], {})
        with self.subTest("API 없음·주소 못 푼 웹 호출·server"):
            home, fe = self.run_person([("noapi", NOAPI), ("unres", UNRES), ("server", SERVER)])
            V = fe["variables"]
            self.assertEqual([(V[k]["value"], V[k]["state"]) for k in ("api_calls", "data_io", "events")], [(0, None), (0, "zero_unused"), (2, "value_rule")])
            self.assertEqual([(t["target_id"], t["var"], t["template"]) for t in fe["s5_targets"]], [("P01.fe.api_calls.1", "api_calls", "fe.api_url")])
            self.assertEqual(self.lv_f(home), (0.5, 1))                                # API 대기(모름)·송수신 0·이벤트 2(→1)
            self.assertEqual(fe["stats"]["mobile"]["api_sites_by_repo"], {})
        with self.subTest("API 없음·server"):
            home, fe = self.run_person([("noapi", NOAPI), ("server", SERVER)])
            V = fe["variables"]
            self.assertEqual([(V[k]["value"], V[k]["state"]) for k in ("api_calls", "data_io", "events")], [(0, "zero_unused"), (0, "zero_unused"), (1, "value_rule")])
            self.assertEqual((fe["s5_targets"], self.lv_f(home)), ([], (0.3, 0)))
            self.assertEqual(fe["stats"]["mobile"]["api_sites_by_repo"], {})

    def test_finalize_keeps_union_and_unknown_mobile(self):
        # LLM 답 반영(지금 스테이징은 답 없음): 답 없는 unknown_mobile(송수신·API)은 None 그대로, LLM이 더하면 그 값.
        # LLM이 찾은 API가 모바일 키와 같으면(같은 프로젝트·메서드·경로) 더하지 않는다(값은 웹 키 ∪ 모바일 키 ∪ LLM 키).
        mono = {"01-mono": [key_hash("01-mono|GET|/v1/items")]}
        api_t = [target("t1", "api_calls", "fe.api_url")]
        cases = [   # (이름, 기록, 답, (API 값, API 상태, 송수신 값, 송수신 상태))
            ("답 없음", fe_record(1, mono, None, "unknown_mobile", []), {}, (1, "value_rule", None, "unknown_mobile")),
            ("API 답이 모바일 키와 같음", fe_record(1, mono, None, "unknown_mobile", api_t),
             {"t1": {"decision": "yes", "value": {"method": "GET", "path": "/v1/items"}}}, (1, "value_llm", None, "unknown_mobile")),
            ("API 답이 새 키", fe_record(1, mono, None, "unknown_mobile", api_t),
             {"t1": {"decision": "yes", "value": {"method": "GET", "path": "/v1/other"}}}, (2, "value_llm", None, "unknown_mobile")),
            ("송수신 답", fe_record(1, mono, None, "unknown_mobile", [target("t1", "data_io", "fe.data_io")]),
             {"t1": {"decision": "yes"}}, (1, "value_rule", 1, "value_llm")),
            ("웹 송수신 0은 0", fe_record(1, {}, 0, "zero_unused", []), {}, (1, "value_rule", 0, "zero_unused")),
            ("API 모름·답 없음", fe_record(None, {}, None, "unknown_mobile", [], api_state="unknown_mobile"), {},
             (None, "unknown_mobile", None, "unknown_mobile")),
            ("API 모름·웹 호출 답이 새 키", fe_record(None, {}, None, "unknown_mobile", api_t, api_state="unknown_mobile"),
             {"t1": {"decision": "yes", "value": {"method": "GET", "path": "/v1/other"}}}, (1, "value_llm", None, "unknown_mobile")),
            ("API 모름·웹 호출 답이 아니오", fe_record(None, {}, None, "unknown_mobile", api_t, api_state="unknown_mobile"),
             {"t1": {"decision": "no"}}, (None, "unknown_mobile", None, "unknown_mobile")),
        ]
        home = tempfile.mkdtemp(prefix="home-", dir=self.tmp)          # 탐침의 작업 폴더(s2lib가 불러올 때 정함). 읽을 파일은 없다
        for label, data, answers, want in cases:
            with self.subTest(label):
                V = probe(home, PROBE_FINALIZE, json.dumps({"data": data, "answers": answers}))
                self.assertEqual((V["api_calls"]["value"], V["api_calls"]["state"], V["data_io"]["value"], V["data_io"]["state"]), want)


if __name__ == "__main__":
    unittest.main()

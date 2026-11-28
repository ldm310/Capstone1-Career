"""AI 연동·기법·기능의 레포별 목록(pairs_by_repo·parts.local_pairs·techs_by_repo·features_by_repo, 2판 고침 3) 시험.

- 합성 사람(s2fixture.build_person)의 레포: bot(FastAPI 경로 /ask가 OpenAI 대화 호출을 씀), ml(sklearn으로 데이터 나누기·학습),
  emb(sentence_transformers 로컬 임베딩). 사본(bot2·ml2)은 앞 레포의 원격을 한 번 더 받은 것(첫 커밋이 같은 사본 = 같은 프로젝트)이다.
  other는 bot과 같은 파일을 제목이 다른 첫 커밋으로 올린 새 레포(첫 커밋이 달라 다른 프로젝트)다.
  ollama는 JS 파일 하나(ollama 패키지를 import하고 ollama.chat을 부름)다.
- 레포별 목록의 합집합이 변수 값과 맞는지 LLM 보충을 끈 마무리(s2_final) 뒤의 기록으로 본다(규칙 값).
- s2 단계는 새 하위 프로세스로 돌린다(s2fixture). 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1).
"""
import shutil
import tempfile
import unittest

from s2fixture import OWN, build_person, out_json, run_s2

BOT = [(OWN, "bot init", {"bot.py": "import openai\nfrom fastapi import FastAPI\n\nclient = openai.OpenAI()\napp = FastAPI()\n\n\n"
        "def ask(q):\n    return client.chat.completions.create(model='m', messages=[{'role': 'user', 'content': q}])\n\n\n"
        "@app.get('/ask')\ndef route(q: str):\n    return ask(q)\n"}, "2026-01-03")]
ML = [(OWN, "ml init", {"train.py": "from sklearn.model_selection import train_test_split\nfrom sklearn.ensemble import RandomForestClassifier\n\n\n"
       "def fit(X, y):\n    X_train, X_test, y_train, y_test = train_test_split(X, y)\n    return RandomForestClassifier().fit(X_train, y_train)\n"}, "2026-01-04")]
EMB = [(OWN, "emb init", {"emb.py": "from sentence_transformers import SentenceTransformer\n\nmodel = SentenceTransformer('m')\n\n\n"
        "def embed(texts):\n    return model.encode(texts)\n"}, "2026-01-05")]
BOT_OTHER_PROJECT = [(OWN, "bot other", BOT[0][2], "2026-01-03")]
OLLAMA_JS = [(OWN, "ollama init", {"chat.js": "import ollama from 'ollama'\n\n\n"
              "export async function ask(q) {\n  return ollama.chat({ model: 'm', messages: [{ role: 'user', content: q }] })\n}\n"}, "2026-01-06")]
union = lambda by_repo: {x for xs in by_repo.values() for x in xs}


class AiListsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-ai-lists-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def final_doc(self, repos):
        """사람을 만들고 cat_ai와 마무리(s2_final)를 돌린다. -> 마무리 기록(final-ai.json) 전체"""
        home = build_person(self.tmp, repos)
        run_s2(home, "cat_ai.py")
        run_s2(home, "s2_final.py")
        return out_json(home, "final-ai.json")

    def finals(self, repos):
        """-> 마무리 기록의 (ai.integrations, ai.techniques, ai.features)"""
        V = self.final_doc(repos)["variables"]
        return V["ai.integrations"], V["ai.techniques"], V["ai.features"]

    def test_lists_match_values(self):
        ints, tech, feat = self.finals([("bot", BOT), ("ml", ML)])
        self.assertEqual(ints["pairs_by_repo"], {"01-bot": ["OpenAI/chat"]})
        self.assertEqual(ints["parts"]["local_pairs"], [])
        self.assertEqual(len(union(ints["pairs_by_repo"])), ints["value"])
        self.assertEqual(union(tech["techs_by_repo"]), set(tech["parts"]["llm_list"]) | set(tech["parts"]["ml_list"]))
        self.assertIn("model_training", tech["techs_by_repo"]["02-ml"])
        self.assertEqual(list(feat["features_by_repo"]), ["01-bot"])
        self.assertEqual(len(union(feat["features_by_repo"])), feat["value"])

    def test_same_project_listed_in_both_repos_counted_once(self):
        ints, tech, feat = self.finals([("bot", BOT), ("bot2", ("copy", "bot"))])
        self.assertEqual(ints["pairs_by_repo"], {"01-bot": ["OpenAI/chat"], "02-bot2": ["OpenAI/chat"]})
        self.assertEqual(ints["value"], 1)
        self.assertEqual(feat["features_by_repo"]["01-bot"], feat["features_by_repo"]["02-bot2"])
        self.assertEqual(feat["value"], 1)

    def test_local_model_pair_listed(self):
        # 로컬 모델(s['local']) 호출의 쌍이 local_pairs에 든다(위 두 시험은 local_pairs가 빈 경우만 본다).
        ints, tech, feat = self.finals([("emb", EMB)])
        self.assertEqual(ints["pairs_by_repo"], {"01-emb": ["Hugging Face(로컬)/embedding"]})
        self.assertEqual(ints["parts"]["local_pairs"], ["Hugging Face(로컬)/embedding"])
        self.assertEqual(ints["value"], 1)

    def test_js_ollama_pair_listed_as_local(self):
        # JS 줄 규칙은 local 표시를 제공자 이름의 '로컬'로 정해 Ollama 호출이 local=False다. local_pairs는 규칙 모듈이 로컬 모델로 보는
        # 제공자(이름에 '로컬', 또는 Ollama)의 쌍도 모은다. local 표시로 센 값(값·상태·parts.pairs·B_pairs_no_local)은 고치기 전과 같다:
        # 그 넷을 local_pairs보다 먼저 본다(고치기 전 코드에서는 마지막 줄에서만 실패한다).
        doc = self.final_doc([("ollama", OLLAMA_JS)])
        ints = doc["variables"]["ai.integrations"]
        alt = next(c for c in doc["definition_choices"] if c["item"].startswith("B-37"))["alternatives"]
        self.assertEqual(ints["pairs_by_repo"], {"01-ollama": ["Ollama/chat"]})
        self.assertEqual(ints["value"], 1)
        self.assertEqual(ints["state"], "value_rule")
        self.assertEqual(ints["parts"]["pairs"], ["Ollama/chat"])
        self.assertEqual(alt["B_pairs_no_local"], 1)
        self.assertEqual(ints["parts"]["local_pairs"], ["Ollama/chat"])

    def test_copy_lists_techniques_in_both_repos(self):
        # 규칙이 확정한 기법은 사본 레포의 목록에도 든다(처음 확정한 레포만이 아님). bot 사본 시험에는 기법이 없다.
        ints, tech, feat = self.finals([("ml", ML), ("ml2", ("copy", "ml"))])
        self.assertIn("model_training", tech["techs_by_repo"]["02-ml2"])
        self.assertEqual(tech["techs_by_repo"]["01-ml"], tech["techs_by_repo"]["02-ml2"])
        self.assertEqual(union(tech["techs_by_repo"]), set(tech["parts"]["llm_list"]) | set(tech["parts"]["ml_list"]))

    def test_same_route_in_other_project_counted_apart(self):
        # 기능 키에 프로젝트가 든다: 진입점(GET /ask)이 같아도 다른 프로젝트면 따로 센다. 연동 쌍은 사람 단위로 한 번이다.
        ints, tech, feat = self.finals([("bot", BOT), ("other", BOT_OTHER_PROJECT)])
        self.assertEqual(ints["value"], 1)
        self.assertNotEqual(feat["features_by_repo"]["01-bot"], feat["features_by_repo"]["02-other"])
        self.assertEqual(feat["value"], 2)
        self.assertEqual(len(union(feat["features_by_repo"])), feat["value"])


if __name__ == "__main__":
    unittest.main()

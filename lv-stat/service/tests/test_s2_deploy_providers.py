"""배포 근거의 대상 이름(providers, 2판 고침 1: 클라우드 나누기) 시험.

- deploy_providers(규칙, 줄 글) -> 원어 이름(정렬·고유): 규칙이 PaaS·클라우드 설정 파일 규칙(RULE_PROVIDERS)이면 그 이름,
  아니면 줄 글에 맞는 PROVIDERS 이름 모두(합집합, 대소문자 무시). 대상이 적히지 않은 근거(ssh·scp·rsync 등)는 []다.
  줄 글의 주석(따옴표 밖 맨 앞 # 또는 공백 뒤 #부터)은 근거가 아니라서 보지 않는다. 분류기(YAML 읽개·classify_cmd)도 주석을 떼고 본다.
  탐침은 새 하위 프로세스에서 cat_prog_deploy를 불러 부른다(s2fixture.probe).
- 배포 항목(stats.repos[k].items)의 providers: 합성 사람(s2fixture.build_person)으로 cat_prog_deploy.py를 돌려 본다.
  내보내는 근거(cls deploy·disabled·other-ci·pages)만 그 근거 줄 글로 이름을 받는다. 그 밖의 항목(레지스트리 push·README 흔적 등)과
  근거 줄을 글에서 찾지 못한 항목은 []다. 근거 분류·센 값은 그대로다.
- 네트워크는 쓰지 않는다(LV_GITHUB_OFFLINE=1). 레포는 이 시험이 만든 합성 레포뿐이다.
"""
import json
import shutil
import tempfile
import unittest

from s2fixture import OWN, build_person, out_json, probe, run_s2

CASES = [("deploy.wf.uses.cloud-deploy-action@spike1", "      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1", ["AWS", "ECS"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws lambda update-function-code --function-name f", ["AWS", "Lambda"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws s3 sync dist s3://bucket", ["AWS", "S3"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: npx cdk deploy --all", ["AWS", "AWS CDK"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: gcloud run deploy api --source .", ["GCP"]),
         ("deploy.wf.uses.cloud-deploy-action@spike1", "      - uses: azure/webapps-deploy@v2", ["Azure"]),
         ("deploy.paas.vercel@spike1", "{", ["Vercel"]),
         ("deploy.paas.firebase@spike1", '  "hosting": {', ["Firebase Hosting"]),
         ("deploy.wf.cmd.paas-cli@spike1", "        run: npx firebase deploy --only hosting", ["Firebase Hosting"]),
         ("deploy.wf.cmd.paas-cli@spike1", "        run: npx wrangler deploy", ["Cloudflare"]),
         ("deploy.wf.cmd.k8s-apply@spike1", "        run: kubectl apply -f k8s/", ["Kubernetes"]),
         ("deploy.wf.cmd.k8s-apply@spike1", "        run: helm upgrade api ./chart", ["Helm", "Kubernetes"]),
         ("deploy.wf.cmd.iac-apply@spike1", "        run: terraform apply -auto-approve", ["Terraform"]),
         ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: rsync -avz dist/ u@h:/srv", [])]
PROBE = "import json, sys; sys.path.insert(0, sys.argv[1]); import cat_prog_deploy as C; print(json.dumps([C.deploy_providers(r, t) for r, t in json.loads(sys.argv[2])]))"
# 근거 줄의 주석에 적힌 다른 대상 이름은 내지 않는다: ssh 액션 줄 끝 주석, run 블록 안 rsync 줄의 셸 주석, S3 정적 배포 줄 끝 주석.
# 따옴표 안의 #는 주석이 아니라서, 분류기가 본 그 뒤의 배포 명령(netlify deploy)의 이름은 그대로 낸다.
COMMENT_CASES = [("deploy.wf.uses.ssh-deploy-action@spike1", "      - uses: appleboy/ssh-action@v1  # moved off heroku", []),
                 ("deploy.wf.cmd.ssh-scp-rsync@spike1", "          rsync -avz dist/ u@h:/srv  # was: netlify deploy", []),
                 ("deploy.wf.cmd.cloud-deploy@spike1", "      - run: aws s3 sync dist s3://b  # replaces netlify", ["AWS", "S3"]),
                 ("deploy.wf.cmd.paas-cli@spike1", "        run: echo 'build #2' && npx netlify deploy --prod", ["Netlify"])]

# 한 레포에 내보내는 근거와 아닌 것을 섞는다. 워크플로: 꺼진 배포 단계(if: false, 7번 줄)와 레지스트리 push만 하는 단계(9번 줄).
# GitLab CI: 한 줄에 Terraform 적용과 kubectl 배포(4번 줄). README: 배포 주소(3번 줄, 흔적).
OFF_WF = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
          "      - uses: Azure/webapps-deploy@v2\n        if: false\n"
          "      - run: docker push registry.heroku.com/app/web\n")
GITLAB = "ship:\n  stage: deploy\n  script:\n    - terraform apply -auto-approve && kubectl apply -f k8s/\n"
README = "# app\n\nLive demo: https://app-demo.vercel.app\n"
# 줄을 CR로만 나눈 워크플로. ECS 배포 액션은 YAML 읽개의 줄 번호로 7번 줄이다.
CR_WF = ("name: d\ron: push\rjobs:\r  d:\r    runs-on: ubuntu-latest\r    steps:\r"
         "      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1\r")
# 주석에 옛 배포 대상이 적힌 워크플로: ssh 액션(7번 줄), run 블록 안의 rsync(9번 줄), S3 정적 배포(10번 줄). 셋 다 내가 쓴 배포 근거다.
COMMENT_WF = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
              "      - uses: appleboy/ssh-action@v1  # moved off heroku\n"
              "      - run: |\n          rsync -avz dist/ u@h:/srv  # was: netlify deploy\n"
              "      - run: aws s3 sync dist s3://b  # replaces netlify\n")


class DeployProvidersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lv-s2-deploy-providers-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = tempfile.mkdtemp(prefix="home-", dir=self.tmp)     # 탐침의 작업 폴더(s2lib가 불러올 때 정함). 읽을 파일은 없다

    def test_provider_table(self):
        self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in CASES])), [w for _, _, w in CASES])

    def test_rule_names_win_over_line_text(self):
        # PaaS·클라우드 설정 파일 규칙(RULE_PROVIDERS)이면 그 규칙의 이름만 낸다. 근거 줄(한 줄짜리 vercel.json이 옛 Netlify 사이트로
        # 보내는 주소)에 다른 이름이 있어도 더하지 않는다.
        line = '{"redirects": [{"source": "/old", "destination": "https://old-site.netlify.app"}]}'
        self.assertEqual(probe(self.home, PROBE, json.dumps([("deploy.paas.vercel@spike1", line)])), [["Vercel"]])

    def test_comment_text_is_not_evidence(self):
        # 주석은 근거가 아니다(부록 A 23번: O 이름은 배포 근거에서만 붙인다). 이름도 분류기가 본 글(주석을 뗀 글)에서만 찾는다.
        self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in COMMENT_CASES])), [w for _, _, w in COMMENT_CASES])

    def test_items_ignore_comment_text(self):
        # 배포 항목도 같다: 주석에 적힌 Heroku·Netlify는 어느 항목의 이름에도 들지 않는다. 근거 분류·센 값은 그대로다.
        home = build_person(self.tmp, [("ship", [(OWN, "ship wf", {".github/workflows/ship.yml": COMMENT_WF}, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        dep = out_json(home, "vars-deploy.json")
        items = dep["stats"]["repos"]["01-ship"]["items"]
        self.assertEqual(sorted((i["line"], i["cls"], i["rule"], i["providers"]) for i in items),
                         [(7, "deploy", "deploy.wf.uses.ssh-deploy-action@spike1", []),
                          (9, "deploy", "deploy.wf.cmd.ssh-scp-rsync@spike1", []),
                          (10, "deploy", "deploy.wf.cmd.cloud-deploy@spike1", ["AWS", "S3"])])
        self.assertEqual(dep["variables"]["deploy.repos"]["value"], 1)

    def test_items_carry_providers_and_counts_unchanged(self):
        WF = "name: deploy\non: push\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1\n        with:\n          cluster: c\n"
        home = build_person(self.tmp, [("ops", [(OWN, "ops wf", {".github/workflows/deploy.yml": WF}, "2026-01-03")]),
                                       ("site", [(OWN, "site cfg", {"vercel.json": '{"version": 2}\n'}, "2026-01-04")])])
        run_s2(home, "cat_prog_deploy.py")
        dep = out_json(home, "vars-deploy.json")
        items = {k: [i for i in v.get("items", []) if i["cls"] == "deploy"] for k, v in dep["stats"]["repos"].items()}
        self.assertEqual([i["providers"] for i in items["01-ops"]], [["AWS", "ECS"]])
        self.assertEqual([i["providers"] for i in items["02-site"]], [["Vercel"]])
        self.assertEqual(dep["variables"]["deploy.repos"]["value"], 2)

    def test_only_deploy_like_items_carry_names(self):
        # 꺼진 배포 단계(disabled)와 다른 CI(other-ci)는 근거 줄 글로 이름을 받는다. 'Azure/'는 대소문자를 무시하고 맞고,
        # 한 줄에 맞는 이름은 모두 합친다. 레지스트리 push(registry)와 README의 배포 주소(readme)는 줄 글에 heroku·vercel이 있어도
        # 배포 근거가 아니라서 []다(부록 A 23번: O 이름은 배포 근거에서만 붙인다).
        home = build_person(self.tmp, [("mix", [(OWN, "mix init", {".github/workflows/ship.yml": OFF_WF, ".gitlab-ci.yml": GITLAB,
                                                                   "README.md": README}, "2026-01-05")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-mix"]["items"]
        self.assertEqual(sorted((i["path"], i["line"], i["cls"], i["providers"]) for i in items),
                         [(".github/workflows/ship.yml", 7, "disabled", ["Azure"]), (".github/workflows/ship.yml", 9, "registry", []),
                          (".gitlab-ci.yml", 4, "other-ci", ["Kubernetes", "Terraform"]), ("README.md", 3, "readme", [])])

    def test_item_line_not_in_text_has_no_names(self):
        # YAML 읽개는 CR도 줄바꿈으로 보고 줄 번호를 매긴다. 이름을 찾는 글은 LF로 나눈 줄이라 CR로만 나눈 파일에는 그 근거 줄(7번)이 없다.
        # 그 배포 항목의 이름은 []이고, 추출은 멈추지 않는다.
        home = build_person(self.tmp, [("ops", [(OWN, "ops cr", {".github/workflows/deploy.yml": CR_WF}, "2026-01-06")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ops"]["items"]
        self.assertEqual([(i["cls"], i["line"], i["providers"]) for i in items], [("deploy", 7, [])])


if __name__ == "__main__":
    unittest.main()

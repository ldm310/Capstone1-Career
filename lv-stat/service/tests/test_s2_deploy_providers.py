"""배포 근거의 대상 이름(providers, 2판 고침 1: 클라우드 나누기) 시험.

- deploy_providers(규칙, 줄 글) -> 원어 이름(정렬·고유): 규칙이 PaaS·클라우드 설정 파일 규칙(RULE_PROVIDERS)이면 그 이름,
  아니면 줄 글에 맞는 PROVIDERS 이름 모두(합집합, 대소문자 무시). 다만 ssh·scp·rsync·셀프 호스트·배포 스크립트 이름만인 근거는
  대상을 모르므로 줄 글(호스트·경로·스크립트 이름)에 이름 낱말이 있어도 []다(부록 A 23번). '만'이라서, 그 줄에 대상이 적힌 배포 명령
  (classify_cmd가 보는 k8s·클라우드·PaaS·IaC)이 함께 있으면 그 명령과 같은 이름을 낸다(npm 스크립트·다른 CI는 그 명령의 항목이 따로 없다).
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
# argv[2] = [[규칙, 줄 번호, 파일 글], ...] → 배포 항목(cls deploy)마다 cat_prog_deploy.item_providers
PROBE_LINES = ("import json, sys; sys.path.insert(0, sys.argv[1]); import cat_prog_deploy as C; "
               "print(json.dumps([C.item_providers({'cls': 'deploy', 'rule': r, 'line': n}, t) for r, n, t in json.loads(sys.argv[2])]))")
# 근거 줄의 주석에 적힌 다른 대상 이름은 내지 않는다: ssh 액션 줄 끝 주석, run 블록 안 rsync 줄의 셸 주석, S3 정적 배포 줄 끝 주석.
# 따옴표 안의 #는 주석이 아니라서, 분류기가 본 그 뒤의 배포 명령(netlify deploy)의 이름은 그대로 낸다.
COMMENT_CASES = [("deploy.wf.uses.ssh-deploy-action@spike1", "      - uses: appleboy/ssh-action@v1  # moved off heroku", []),
                 ("deploy.wf.cmd.ssh-scp-rsync@spike1", "          rsync -avz dist/ u@h:/srv  # was: netlify deploy", []),
                 ("deploy.wf.cmd.cloud-deploy@spike1", "      - run: aws s3 sync dist s3://b  # replaces netlify", ["AWS", "S3"]),
                 ("deploy.wf.cmd.paas-cli@spike1", "        run: echo 'build #2' && npx netlify deploy --prod", ["Netlify"])]
# 대상을 모르는 근거: ssh·scp·rsync(명령·액션), 셀프 호스트 실행, 배포 스크립트 부름, 이름만 deploy인 스크립트의 실행 줄(부록 A 23번).
# 줄 글의 호스트·경로·스크립트 이름에 PaaS 낱말이 있어도(주석이 아님) 이름을 내지 않는다. ssh dokku@…도 ssh 근거라서 []다(git push dokku는 Dokku).
# 대상이 적힌 근거는 ssh 줄에 함께 있어도 제 항목으로 이름을 받는다(gcloud compute ssh의 클라우드 항목, ssh 안 kubectl의 k8s 항목).
# 그런 줄의 ssh 항목이 받는 이름은 TARGET_LINE_CASES가 본다.
UNKNOWN_TARGET_CASES = [("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: rsync -avz dist/ deploy@host:/srv/vercel-clone", []),
                        ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: ssh dokku@host ps:rebuild app", []),
                        ("deploy.wf.uses.ssh-deploy-action@spike1", "      - {name: deploy to heroku box, uses: appleboy/ssh-action@v1}", []),
                        ("deploy.wf.cmd.deploy-script-call@spike1", "        run: ./deploy-heroku.sh", []),
                        ("deploy.wf.wf.selfhosted-run@spike1", "        run: pm2 restart heroku-clone", []),
                        ("deploy.script.deploy-name+run@spike1", "cd /srv/railway-mirror && docker compose up -d", []),
                        ("deploy.script.name+cmd.ssh-scp-rsync@spike1", "scp -r dist u@netlify-box:/srv", []),
                        ("deploy.npm-script.cmd.ssh-scp-rsync@spike1", '    "deploy": "rsync -avz dist/ u@koyeb-box:/srv"', []),
                        ("deploy.other-ci.cmd.deploy-script-call@spike1", "    - ./deploy-netlify.sh", []),
                        ("deploy.wf.cmd.cloud-deploy@spike1", "        run: gcloud compute ssh vm --zone z", ["GCP"]),
                        ("deploy.script.name+cmd.k8s-apply@spike1", "ssh deploy@host 'kubectl apply -f k8s/'", ["Kubernetes"]),
                        ("deploy.script.name+cmd.cloud-deploy@spike1", "aws s3 sync dist s3://b", ["AWS", "S3"]),
                        ("deploy.wf.cmd.paas-cli@spike1", "        run: git push dokku main", ["Dokku"]),
                        ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: akhileshns/heroku-deploy@v3.13.15", ["Heroku"])]
# ssh·scp·rsync·셀프 호스트·배포 스크립트 '만'이 아닌 줄: 대상이 적힌 배포 명령(classify_cmd가 보는 k8s·클라우드·PaaS·IaC)이 함께 있으면
# 대상을 모르는 근거도 그 줄의 이름을 낸다. npm 스크립트(값마다)·다른 CI(파일마다)는 항목을 하나만 내고 classify_cmd는 ssh·scp·rsync를
# 먼저 보므로, 그 하나가 ssh 항목이면 같은 줄의 gcloud·kubectl·firebase deploy·terraform apply에는 제 항목이 없다. 이름이 deploy인
# 스크립트도 항목을 5개까지만 낸다. 대상이 적힌 명령이 없는 줄은 그대로 []다: 서버 실행(docker compose up)이나 배포 스크립트 부름만 더 있음,
# 배포가 아닌 kubectl get, 주석 속 명령, localhost라 분류기가 원격 배포로 보지 않는 kubectl.
TARGET_LINE_CASES = [("deploy.npm-script.cmd.ssh-scp-rsync@spike1", '    "deploy": "gcloud compute scp -r dist vm:/srv --zone z",', ["GCP"]),
                     ("deploy.npm-script.cmd.ssh-scp-rsync@spike1", '    "deploy:k8s": "ssh deploy@host \'kubectl apply -f k8s/\'",', ["Kubernetes"]),
                     ("deploy.npm-script.cmd.ssh-scp-rsync@spike1", '    "deploy:web": "rsync -avz dist/ u@h:/srv && firebase deploy --only hosting",',
                      ["Firebase Hosting"]),
                     ("deploy.other-ci.cmd.ssh-scp-rsync@spike1", "    - gcloud compute ssh vm --zone z --command 'sudo systemctl restart app'", ["GCP"]),
                     ("deploy.other-ci.cmd.ssh-scp-rsync@spike1", '    - ssh u@h "kubectl apply -f k8s/"', ["Kubernetes"]),
                     ("deploy.other-ci.cmd.ssh-scp-rsync@spike1", "    - ssh u@h 'cd infra && terraform apply -auto-approve'", ["Terraform"]),
                     ("deploy.script.name+cmd.ssh-scp-rsync@spike1", "ssh u@h 'kubectl apply -f k8s/'", ["Kubernetes"]),
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: gcloud compute ssh vm --zone z", ["GCP"]),
                     ("deploy.wf.wf.selfhosted-run@spike1", "        run: docker compose up -d && kubectl apply -f k8s/", ["Kubernetes"]),
                     ("deploy.npm-script.cmd.ssh-scp-rsync@spike1", '    "deploy:box": "rsync -avz dist/ u@koyeb-box:/srv && docker compose up -d"', []),
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: scp app.jar u@railway-box:/srv && ./deploy.sh", []),
                     ("deploy.other-ci.cmd.ssh-scp-rsync@spike1", "    - ssh u@netlify-box 'kubectl get pods'", []),
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "          rsync -avz dist/ u@h:/srv  # then: kubectl apply -f k8s/", []),
                     ("deploy.wf.cmd.deploy-script-call@spike1", "        run: ./deploy.sh && ssh u@localhost 'kubectl apply -f k8s/'", [])]

# 낱말 하나로 맞던 PaaS 이름(Vercel·Netlify·Heroku·Railway·Firebase Hosting·Dokku·CapRover·Koyeb)은 명령 꼴에서만 낸다(최종 검토 고침):
# 명령의 시작(줄 맨 앞·YAML '- '·'키:' 뒤, ; & | ( ` 따옴표 뒤, sudo·env·환경 변수·npx 등 패키지 실행기·경로 다음)에 쓴 그 CLI,
# 'git push heroku|dokku', 'uses:' 액션 이름. PaaS 설정 파일은 규칙 이름(RULE_PROVIDERS)으로 낸다. 대상이 적힌 근거(S3·Lambda·k8s·
# Cloud Run·Terraform)의 버킷·함수·파일·서비스·변수 이름에 든 낱말은 이름이 아니다.
ANCHOR_FALSE_CASES = [("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws s3 sync dist s3://my-netlify-mirror", ["AWS", "S3"]),
                      ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws s3 cp build s3://koyeb-assets/ --recursive", ["AWS", "S3"]),
                      ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws lambda update-function-code --function-name heroku-sync", ["AWS", "Lambda"]),
                      ("deploy.wf.cmd.k8s-apply@spike1", "        run: kubectl apply -f k8s/vercel-proxy.yml", ["Kubernetes"]),
                      ("deploy.wf.cmd.cloud-deploy@spike1", "        run: gcloud run deploy firebase-bridge --source .", ["GCP"]),
                      ("deploy.wf.cmd.iac-apply@spike1", "        run: terraform apply -var app=dokku-box -var host=caprover.example.com", ["Terraform"]),
                      ("deploy.npm-script.cmd.cloud-deploy@spike1", '    "deploy": "aws s3 sync dist s3://railway-static",', ["AWS", "S3"]),
                      ("deploy.other-ci.cmd.cloud-deploy@spike1", "    - aws s3 sync dist s3://vercel-old --delete", ["AWS", "S3"]),
                      ("deploy.wf.cmd.cloud-deploy@spike1", "aws s3 sync dist s3://bucket --exclude 'x; ssh host netlify'", ["AWS", "S3"])]
ANCHOR_KEEP_CASES = [("deploy.wf.cmd.paas-cli@spike1", "        run: npx vercel --prod --token=X", ["Vercel"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: VERCEL_ORG_ID=x vercel deploy --prod", ["Vercel"]),
                     ("deploy.npm-script.cmd.paas-cli@spike1", '    "deploy": "vercel --prod",', ["Vercel"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: npx netlify-cli@17 deploy --prod --dir=dist", ["Netlify"]),
                     ("deploy.other-ci.cmd.paas-cli@spike1", "    sh 'npx netlify deploy --prod'", ["Netlify"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: npx firebase-tools deploy --only hosting", ["Firebase Hosting"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: heroku container:release web -a app", ["Heroku"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: git push -f heroku HEAD:main", ["Heroku"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "          railway up --service api", ["Railway"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: npx @railway/cli up", ["Railway"]),
                     ("deploy.script.name+cmd.paas-cli@spike1", "caprover deploy -h https://captain.example.com -a app", ["CapRover"]),
                     ("deploy.script.name+cmd.paas-cli@spike1", "sudo koyeb service redeploy app/api", ["Koyeb"]),
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: ssh u@h 'cd app && git pull' && dokku ps:rebuild app", ["Dokku"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: amondnet/vercel-action@v25", ["Vercel"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: nwtgck/actions-netlify@v3.0", ["Netlify"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: netlify/actions/cli@master", ["Netlify"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: FirebaseExtended/action-hosting-deploy@v0", ["Firebase Hosting"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: w9jds/firebase-action@master", ["Firebase Hosting"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: bervProject/railway-deploy@main", ["Railway"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: dokku/github-action@master", ["Dokku"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - uses: caprover/deploy-from-github@v1.1.2", ["CapRover"]),
                     ("deploy.wf.uses.paas-deploy-action@spike1", "      - {name: ship, uses: koyeb/action-git-deploy@v1}", ["Koyeb"]),
                     # 다시 검토 고침(N1): 환경 변수 값이 빈칸 든 ${{ … }}여도 명령 시작을 찾는다(분류기처럼 ${{ … }}를 X로 바꾸고 봄)
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: HEROKU_API_KEY=${{ secrets.HEROKU_API_KEY }} heroku container:release web -a app",
                      ["Heroku"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: VERCEL_ORG_ID=${{ secrets.O }} VERCEL_PROJECT_ID=${{ secrets.P }} npx vercel --prod",
                      ["Vercel"]),
                     # 다시 검토 고침(N2): ssh 대상 뒤 따옴표 없는 원격 명령, exec·nohup·time 앞머리, $(npm bin)/ 경로
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: ssh u@h dokku ps:rebuild app", ["Dokku"]),
                     ("deploy.script.name+cmd.ssh-scp-rsync@spike1", "ssh -i ~/.ssh/key.pem -o StrictHostKeyChecking=no u@h dokku ps:rebuild app",
                      ["Dokku"]),
                     ("deploy.script.name+cmd.paas-cli@spike1", "exec railway up --detach", ["Railway"]),
                     ("deploy.script.name+cmd.paas-cli@spike1", "nohup caprover deploy -a app &", ["CapRover"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: time npx netlify deploy --prod", ["Netlify"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: $(npm bin)/vercel deploy --prod", ["Vercel"]),
                     ("deploy.wf.cmd.paas-cli@spike1", "        run: $(yarn bin)/firebase deploy --only hosting", ["Firebase Hosting"]),
                     ("deploy.wf.cmd.ssh-scp-rsync@spike1", "run: echo 'ready' && ssh -T -p22 u@h dokku ps:rebuild app", ["Dokku"])]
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
# 대상을 모르는 근거의 줄 글에 호스트·경로·스크립트 이름으로 PaaS 낱말이 있는 레포. 워크플로: rsync(7번 줄), 배포 스크립트 부름(8),
# gcloud compute ssh(9: 서버 항목과 클라우드 항목, 둘 다 GCP), 꺼진 rsync 단계(10), 셀프 호스트 잡의 pm2 재시작(15)과 git push dokku(16).
# 이름이 deploy인 스크립트 둘(서버에서 띄우는 줄, ssh 안의 kubectl: ssh 항목과 k8s 항목, 둘 다 Kubernetes), npm 배포 스크립트의 rsync,
# GitLab CI의 배포 스크립트 부름.
SERVER_WF = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
             "      - run: rsync -avz dist/ deploy@host:/srv/vercel-clone\n"
             "      - run: ./scripts/deploy-heroku.sh\n"
             "      - run: gcloud compute ssh vm --zone z\n"
             "      - run: rsync -avz dist/ u@h:/srv/heroku-old\n        if: false\n"
             "  box:\n    runs-on: self-hosted\n    steps:\n"
             "      - run: pm2 restart heroku-clone\n"
             "      - run: git push dokku main\n")
SERVER_FILES = {".github/workflows/ship.yml": SERVER_WF,
                "scripts/deploy-railway.sh": "#!/bin/sh\ncd /srv/railway-mirror && docker compose up -d\n",
                "scripts/deploy.sh": "#!/bin/sh\nssh deploy@host 'kubectl apply -f k8s/'\n",
                "package.json": '{\n  "name": "box",\n  "scripts": {\n    "deploy": "rsync -avz dist/ u@koyeb-box:/srv"\n  }\n}\n',
                ".gitlab-ci.yml": "ship:\n  stage: deploy\n  script:\n    - ./deploy-netlify.sh\n"}
# 항목을 하나만 내는 근거(npm 스크립트는 값마다, 다른 CI는 파일마다)와 5개까지만 내는 배포 스크립트. 그 항목은 ssh·scp·rsync 항목이다.
# package.json: gcloud compute scp(4번 줄), ssh 안의 kubectl(5), rsync 뒤 firebase deploy(6), rsync 뒤 docker compose up(7, 대상 명령 없음).
# GitLab CI: gcloud compute ssh(4). Travis: ssh 안의 kubectl(3). 배포 스크립트: rsync 넷(2~5)과 ssh 안의 kubectl(6, k8s 근거는 6번째라 잘림).
MIXED_PKG = ('{\n  "name": "box",\n  "scripts": {\n'
             '    "deploy": "gcloud compute scp -r dist vm:/srv --zone z",\n'
             '    "deploy:k8s": "ssh deploy@host \'kubectl apply -f k8s/\'",\n'
             '    "deploy:web": "rsync -avz dist/ u@h:/srv && firebase deploy --only hosting",\n'
             '    "deploy:box": "rsync -avz dist/ u@koyeb-box:/srv && docker compose up -d"\n'
             '  }\n}\n')
MIXED_FILES = {"package.json": MIXED_PKG,
               ".gitlab-ci.yml": "ship:\n  stage: deploy\n  script:\n    - gcloud compute ssh vm --zone z --command 'sudo systemctl restart app'\n",
               ".travis.yml": 'deploy:\n  provider: script\n  script: ssh u@h "kubectl apply -f k8s/"\n',
               "scripts/deploy-all.sh": ("#!/bin/sh\nrsync -avz a/ u@h:/srv/a\nrsync -avz b/ u@h:/srv/b\nrsync -avz c/ u@h:/srv/c\n"
                                         "rsync -avz d/ u@h:/srv/d\nssh u@h 'kubectl apply -f k8s/'\n")}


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

    def test_paas_word_names_need_a_command_form(self):
        # 낱말 하나로 맞던 PaaS 이름은 명령 꼴(명령 시작의 CLI·git push 원격·uses: 액션 이름)에서만 낸다. 버킷·함수·파일·변수 이름의
        # 낱말은 대상이 아니다(최종 검토 고침). 명령 꼴의 이름은 그대로 받는다.
        self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in ANCHOR_FALSE_CASES + ANCHOR_KEEP_CASES])),
                         [w for _, _, w in ANCHOR_FALSE_CASES + ANCHOR_KEEP_CASES])

    def test_ssh_host_and_quoted_aws_argument_are_not_paas_commands(self):
        wf = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
              "      - run: ssh -p 22 vercel uptime && aws s3 sync dist s3://bucket\n"
              "      - run: aws s3 sync dist s3://bucket --exclude 'ssh host netlify'\n")
        home = build_person(self.tmp, [("ship", [(OWN, "ship wf", {".github/workflows/ship.yml": wf}, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        by_line = {line: sorted((i["rule"], i["providers"]) for i in items if i["line"] == line)
                   for line in (7, 8)}
        with self.subTest(line=7):
            self.assertEqual(by_line[7], [("deploy.wf.cmd.cloud-deploy@spike1", ["AWS", "S3"]),
                                          ("deploy.wf.cmd.ssh-scp-rsync@spike1", ["AWS", "S3"])])
        with self.subTest(line=8):
            self.assertEqual(by_line[8], [("deploy.wf.cmd.cloud-deploy@spike1", ["AWS", "S3"])])

    def test_unknown_target_evidence_has_no_names(self):
        # ssh·scp·rsync·셀프 호스트·배포 스크립트 이름만인 근거는 대상을 모른다 → [](부록 A 23번 「꼬리표」 EC2·NCP).
        # 대상이 적힌 근거(클라우드·k8s·PaaS 명령과 액션)는 이름이 비슷한 규칙이나 ssh 줄 위에서도 이름을 그대로 낸다.
        self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in UNKNOWN_TARGET_CASES])),
                         [w for _, _, w in UNKNOWN_TARGET_CASES])

    def test_ssh_commands_and_quoted_arguments_inside_config_values(self):
        command = "ssh u@h dokku ps:rebuild app"
        sync = 'aws s3 sync dist s3://bucket --exclude "x; ssh host netlify"'
        package = json.dumps({"scripts": {"deploy": f"npm run build && {command}", "deploy:assets": sync}}, indent=2)
        workflow = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
                    f"      - {{run: {command}}}\n"
                    f"      - {{run: '{sync}'}}\n")
        wf_path = ".github/workflows/ship.yml"
        files = {"package.json": package, wf_path: workflow}
        home = build_person(self.tmp, [("ship", [(OWN, "ship config", files, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        with self.subTest(path="package.json"):
            self.assertEqual(sorted((i["line"], i["rule"], i["providers"]) for i in items if i["path"] == "package.json"),
                             [(3, "deploy.npm-script.cmd.ssh-scp-rsync@spike1", ["Dokku"]),
                              (4, "deploy.npm-script.cmd.ssh-scp-rsync@spike1", ["AWS", "S3"])])
        with self.subTest(path=wf_path):
            self.assertEqual(sorted((i["line"], i["rule"], i["providers"]) for i in items if i["path"] == wf_path),
                             [(7, "deploy.wf.cmd.paas-cli@spike1", ["Dokku"]),
                              (7, "deploy.wf.cmd.ssh-scp-rsync@spike1", ["Dokku"]),
                              (8, "deploy.wf.cmd.cloud-deploy@spike1", ["AWS", "S3"]),
                              (8, "deploy.wf.cmd.ssh-scp-rsync@spike1", ["AWS", "S3"])])

    def test_target_command_on_the_line_gives_its_names(self):
        # '이름만은 대상을 모름'의 '만': 대상을 모르는 근거라도 그 줄에 대상이 적힌 배포 명령이 함께 있으면 그 명령의 이름을 낸다.
        # 항목을 하나만 내는 npm 스크립트·다른 CI의 ssh 항목이 같은 줄의 GCP·Kubernetes·Firebase Hosting·Terraform을 잃지 않게 한다.
        # 대상이 적힌 명령은 분류기(classify_cmd)가 배포로 보는 것만이다. 그 밖의 줄은 호스트 이름 낱말이 있어도 []다.
        self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in TARGET_LINE_CASES])),
                         [w for _, _, w in TARGET_LINE_CASES])

    def test_npm_ssh_only_names_commands_in_the_script(self):
        sync = "aws s3 sync dist s3://bucket"
        scripts = {"ship": f'ssh u@h uptime && {sync} --exclude "netlify"',
                   "ship:remote": f"ssh u@h uptime && ssh -p 22 u@h dokku ps:rebuild app && {sync} --exclude 'vercel'",
                   "ship:local": """ssh u@h uptime && sh -c 'netlify deploy' && "vercel" --prod"""}
        package = json.dumps({"scripts": scripts}, indent=2)
        home = build_person(self.tmp, [("ship", [(OWN, "ship", {"package.json": package}, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        rule = "deploy.npm-script.cmd.ssh-scp-rsync@spike1"
        self.assertEqual([(i["line"], i["rule"], i["providers"]) for i in items],
                         [(3, rule, ["AWS", "S3"]), (4, rule, ["AWS", "Dokku", "S3"]),
                          (5, rule, ["Netlify", "Vercel"])])

    def test_npm_scripts_on_one_line_own_their_providers(self):
        scripts = {"ship-a": "npm run build && ssh u@h dokku ps:rebuild app", "ship-b": "ssh u@elsewhere uptime"}
        package = json.dumps({"scripts": scripts})
        home = build_person(self.tmp, [("ship", [(OWN, "ship", {"package.json": package}, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        rule = "deploy.npm-script.cmd.ssh-scp-rsync@spike1"
        self.assertEqual([(i["line"], i["rule"], i["providers"]) for i in items],
                         [(1, rule, ["Dokku"]), (1, rule, [])])

    def test_command_substitution_in_npm_and_workflow_run_block(self):
        cases = [
            ('url="$(vercel deploy --prod)"', ["Vercel"]),
            ("url='$(vercel deploy --prod)'", []),
            (r'url="\$(vercel deploy --prod)"', []),
            (r'url="\\$(vercel deploy --prod)"', ["Vercel"]),
            ('''url="$(printf '%s' "$(vercel deploy --prod)") ; netlify deploy"''', ["Vercel"]),
            ('''url="$(printf '%s' '; netlify deploy' && vercel deploy --prod)"''', ["Vercel"]),
            ("""count="$((vercel + 1))"; printf '%s' 'netlify deploy'""", []),
        ]
        scripts = {f"deploy:{index}": command for index, (command, _) in enumerate(cases)}
        workflow = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
                    "      - run: |\n" + "".join(f"          {command}\n" for command, _ in cases))
        wf_path = ".github/workflows/ship.yml"
        files = {"package.json": json.dumps({"scripts": scripts}, indent=2), wf_path: workflow}
        home = build_person(self.tmp, [("ship", [(OWN, "ship config", files, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        for path, first, rule in (("package.json", 3, "deploy.npm-script.cmd.paas-cli@spike1"),
                                  (wf_path, 8, "deploy.wf.cmd.paas-cli@spike1")):
            for line, (command, expected) in enumerate(cases, first):
                with self.subTest(path=path, command=command):
                    self.assertEqual([(i["rule"], i["providers"]) for i in items if i["path"] == path and i["line"] == line],
                                     [(rule, expected)])

    def test_shell_comment_after_escaped_quote_in_npm_and_workflow(self):
        sync = "aws s3 sync dist s3://bucket --exclude "
        substitution = 'url="$(vercel deploy --prod)"'
        cases = [
            (sync + r"team\'s.tmp # old: " + substitution, ["AWS", "S3"]),
            (sync + r'''"team\"s.tmp" # old: ''' + substitution, ["AWS", "S3"]),
            (sync + r"'team\' # old: " + substitution, ["AWS", "S3"]),
            (sync + r"team\'s.tmp && " + substitution, ["AWS", "S3", "Vercel"]),
            (sync + r"team\ #suffix && " + substitution, ["AWS", "S3", "Vercel"]),
        ]
        scripts = {f"deploy:{i}": command for i, (command, _) in enumerate(cases)}
        workflow = ("name: ship\non: push\njobs:\n  ship:\n    runs-on: ubuntu-latest\n    steps:\n"
                    "      - run: |\n" + "".join(f"          {command}\n" for command, _ in cases))
        wf_path = ".github/workflows/ship.yml"
        files = {"package.json": json.dumps({"scripts": scripts}, indent=2), wf_path: workflow}
        home = build_person(self.tmp, [("ship", [(OWN, "ship config", files, "2026-01-07")])])
        run_s2(home, "cat_prog_deploy.py")
        items = out_json(home, "vars-deploy.json")["stats"]["repos"]["01-ship"]["items"]
        for path, first, rule in (("package.json", 3, "deploy.npm-script.cmd.cloud-deploy@spike1"),
                                  (wf_path, 8, "deploy.wf.cmd.cloud-deploy@spike1")):
            for line, (command, expected) in enumerate(cases, first):
                with self.subTest(path=path, command=command):
                    self.assertEqual([i["providers"] for i in items
                                      if i["path"] == path and i["line"] == line and i["rule"] == rule], [expected])

    def test_items_of_unknown_target_kinds_have_no_names_of_their_own(self):
        # 배포 항목도 같다: 대상을 모르는 근거(배포·꺼진 배포·다른 CI)는 줄 글의 PaaS 낱말과 관계없이 []이고,
        # 같은 줄·같은 잡의 클라우드·k8s·PaaS 근거는 제 이름을 받는다. 그런 근거와 같은 줄의 ssh 항목(9번 줄 gcloud compute ssh,
        # scripts/deploy.sh의 ssh 안 kubectl)도 그 이름을 받는다('만'이 아님). 근거 분류·센 값은 그대로다.
        home = build_person(self.tmp, [("box", [(OWN, "box all", SERVER_FILES, "2026-01-08")])])
        run_s2(home, "cat_prog_deploy.py")
        dep = out_json(home, "vars-deploy.json")
        items = dep["stats"]["repos"]["01-box"]["items"]
        wf = ".github/workflows/ship.yml"
        self.assertEqual(sorted((i["path"], i["line"], i["cls"], i["rule"], i["providers"]) for i in items),
                         [(wf, 7, "deploy", "deploy.wf.cmd.ssh-scp-rsync@spike1", []),
                          (wf, 8, "deploy", "deploy.wf.cmd.deploy-script-call@spike1", []),
                          (wf, 9, "deploy", "deploy.wf.cmd.cloud-deploy@spike1", ["GCP"]),
                          (wf, 9, "deploy", "deploy.wf.cmd.ssh-scp-rsync@spike1", ["GCP"]),
                          (wf, 10, "disabled", "deploy.wf.cmd.ssh-scp-rsync@spike1", []),
                          (wf, 15, "deploy", "deploy.wf.wf.selfhosted-run@spike1", []),
                          (wf, 16, "deploy", "deploy.wf.cmd.paas-cli@spike1", ["Dokku"]),
                          (".gitlab-ci.yml", 4, "other-ci", "deploy.other-ci.cmd.deploy-script-call@spike1", []),
                          ("package.json", 4, "deploy", "deploy.npm-script.cmd.ssh-scp-rsync@spike1", []),
                          ("scripts/deploy-railway.sh", 2, "deploy", "deploy.script.deploy-name+run@spike1", []),
                          ("scripts/deploy.sh", 2, "deploy", "deploy.script.name+cmd.k8s-apply@spike1", ["Kubernetes"]),
                          ("scripts/deploy.sh", 2, "deploy", "deploy.script.name+cmd.ssh-scp-rsync@spike1", ["Kubernetes"])])
        self.assertEqual(dep["variables"]["deploy.repos"]["value"], 1)

    def test_single_item_emitters_keep_names_of_target_commands(self):
        # npm 스크립트(값마다)·다른 CI(파일마다)는 항목을 하나만 내고, 이 레포에서는 그 하나가 ssh·scp·rsync 항목이다(classify_cmd가 먼저 봄).
        # 같은 값·줄의 gcloud compute scp·ssh·kubectl apply·firebase deploy의 이름은 그 항목이 받는다. 배포 스크립트의 5개 상한으로 잘린
        # kubectl 근거의 이름은 같은 줄의 ssh 항목(6번 줄)이 받는다. 서버 실행만 더 있는 값(7번 줄)과 ssh만인 줄(2~5번)은 []다.
        # npm 항목은 cls deploy·예시 아님·내 줄이라 B8이 O 이름으로 넣는 항목이다. 근거 분류·센 값은 그대로다.
        home = build_person(self.tmp, [("mix", [(OWN, "mix all", MIXED_FILES, "2026-01-11")])])
        run_s2(home, "cat_prog_deploy.py")
        dep = out_json(home, "vars-deploy.json")
        items = dep["stats"]["repos"]["01-mix"]["items"]
        rsync = "deploy.script.name+cmd.ssh-scp-rsync@spike1"
        npm = "deploy.npm-script.cmd.ssh-scp-rsync@spike1"
        self.assertEqual(sorted((i["path"], i["line"], i["cls"], i["rule"], i["providers"]) for i in items),
                         [(".gitlab-ci.yml", 4, "other-ci", "deploy.other-ci.cmd.ssh-scp-rsync@spike1", ["GCP"]),
                          (".travis.yml", 3, "other-ci", "deploy.other-ci.cmd.ssh-scp-rsync@spike1", ["Kubernetes"]),
                          ("package.json", 4, "deploy", npm, ["GCP"]),
                          ("package.json", 5, "deploy", npm, ["Kubernetes"]),
                          ("package.json", 6, "deploy", npm, ["Firebase Hosting"]),
                          ("package.json", 7, "deploy", npm, []),
                          ("scripts/deploy-all.sh", 2, "deploy", rsync, []),
                          ("scripts/deploy-all.sh", 3, "deploy", rsync, []),
                          ("scripts/deploy-all.sh", 4, "deploy", rsync, []),
                          ("scripts/deploy-all.sh", 5, "deploy", rsync, []),
                          ("scripts/deploy-all.sh", 6, "deploy", rsync, ["Kubernetes"])])
        self.assertEqual([(i["example"], i["mine"][0]) for i in items if i["rule"] == npm], [(False, True)] * 4)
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

    def test_cr_line_breaks_in_workflow_match_the_yaml_reader(self):
        # YAML 읽개는 CR(홀로 쓴 CR 포함)도 줄바꿈으로 보고 줄 번호를 매긴다. 이름을 찾는 글도 워크플로 근거는 같은 방식(CRLF·CR → LF)으로
        # 나눈다: CR로만 나눈 파일에서도 근거 줄(7번, ECS 배포 액션)을 찾아 이름을 받는다(최종 검토 고침. 앞판은 그 줄이 없어 []).
        # CRLF와 CR이 섞인 파일도 같다. 근거 분류·센 값은 이 고침과 관계없다(이름만 단다).
        mixed = CR_WF.replace("\rjobs:\r", "\r\njobs:\r\n", 1)
        home = build_person(self.tmp, [("ops", [(OWN, "ops cr", {".github/workflows/deploy.yml": CR_WF}, "2026-01-06")]),
                                       ("mix", [(OWN, "mix cr", {".github/workflows/deploy.yml": mixed}, "2026-01-06")])])
        run_s2(home, "cat_prog_deploy.py")
        dep = out_json(home, "vars-deploy.json")
        for key in ("01-ops", "02-mix"):
            items = dep["stats"]["repos"][key]["items"]
            self.assertEqual([(i["cls"], i["line"], i["providers"]) for i in items], [("deploy", 7, ["AWS", "ECS"])], key)

    def test_item_line_not_in_text_has_no_names(self):
        # 근거 줄 번호가 글의 줄 수 밖이면 그 항목의 이름은 []이고 추출은 멈추지 않는다(지킴 줄). 줄 번호를 매기는 쪽과 이름을 찾는 쪽이
        # 같은 방식으로 줄을 나누므로(위 시험) 보통은 생기지 않는다. 탐침으로 scan_deploy_repo의 이름 달기만 본다.
        self.assertEqual(probe(self.home, PROBE_LINES, json.dumps([["deploy.wf.uses.cloud-deploy-action@spike1", 9, "a\nb\n"],
                                                                   ["deploy.wf.uses.cloud-deploy-action@spike1", 0, "a\n"]])),
                         [[], []])


if __name__ == "__main__":
    unittest.main()

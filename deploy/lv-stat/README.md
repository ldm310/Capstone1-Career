# LV 분석 작업자 배포 (스테이징 전용)

스테이징 웹(3001번)에서 받은 분석 요청을 처리하는 Python 작업자(`lv-stat/service/worker.py`)를 EC2에 띄운다. 웹과 작업자는 파일로 주고받는다(형식: [lv-stat/service/CONTRACT.md](../../lv-stat/service/CONTRACT.md)). 운영(main·3000번·`~/career-data`)에는 배포하지 않는다. 웹의 분석 칸·분석 API·공고 화면의 분석 결과 읽기도 스테이징 웹에서만 켠다: `deploy/web/deploy.sh`가 스테이징 웹 서비스에 `CAREER_LV_STAT=on`, 운영 웹에 `off`를 준다(꺼진 웹은 분석 API가 404, CONTRACT.md '스테이징 스위치').

## 무엇이 어디서 도나

- 언제: develop에 합쳐진 커밋이 `lv-stat/service/`·`deploy/lv-stat/`·`.github/workflows/cd.yml`을 바꾸면 CD의 `staging-lv-worker` 잡이 EC2 러너(`career-ec2`)에서 `deploy_worker.sh`를 부른다. 문서(`lv-stat/docs/`·`CLAUDE.md` 등)만 바뀌면 작업자를 다시 켜지 않는다(하던 분석이 끊기지 않게). main에서는 잡이 돌지 않고, 스크립트도 `GITHUB_REF_NAME`이 develop이 아니면 멈춘다.
- 서비스: systemd `career-lv-worker-staging`(러너와 같은 ubuntu 계정, 실패하면 다시 켬)
- 코드: `~/lv-stat/staging/releases/<커밋>/service`, 지금 판은 `~/lv-stat/staging/current`. 최근 5개 판만 남긴다. 지금 판과 바로 전 판은 그보다 오래돼도 남긴다. 실패한 판(자체 점검 실패·되돌림)은 표시를 지워 5판 자리를 차지하지 않고 다음 성공한 배포가 지운다. 같은 커밋을 다시 배포하면 새로 복사한다.
- LLM venv: 판마다 `~/lv-stat/staging/releases/<커밋>/venv`를 만든다. 작업자의 LLM 기능이 함께 쓰는 `anthropic`과 그 의존 꾸러미만 판의 `service/requirements-llm.lock`(해시 고정)으로 설치한다(`pip --require-hashes --only-binary=:all: --no-deps`: 해시가 맞는 wheel만 받고, 설치 중에 꾸러미 코드가 돌지 않는다). 설치한 뒤 `import anthropic`까지 되면 다 만든 표시 `venv/.lv-ready`를 둔다. 작업자(systemd `ExecStart`)와 자체 점검은 그 venv의 python3로 돈다. venv가 없으면(lock이 없거나 만들지 못함) 시스템 python3로 돌고, `anthropic`을 불러오지 못하므로 줄 분류는 LLM 없이 규칙만 쓴다(원인 `no_sdk`). pip 출력은 CI 로그에 남기지 않고 EC2의 `~/lv-stat/staging/venv-build.log`(소유자만 읽음, 만들 때마다 새로 씀)에만 둔다. CI 로그에는 `LLM venv: anthropic <판>` 또는 경고(`LLM venv 를 만들지 못해 …`·`requirements-llm.lock 이 없어 …`) 한 줄만 남는다.
  - EC2 조건: venv를 만들려면 서버 python3에 `python3-venv`(ensurepip)가 있어야 한다. 2026-11-28 CD 로그가 `서버: Python 3.12.3`이므로 꾸러미는 `python3.12-venv`다. SDK가 없으면 GitHub 보충이나 유료 세부 평가를 켜는 배포는 멈춘다. 두 기능이 꺼져 있으면 규칙 작업자를 배포한다. 설치는 사용자가 EC2에서 `sudo apt-get install -y python3.12-venv`로 한다(Claude는 EC2에 들어가지 않는다). 설치한 뒤의 작업자 배포는 같은 커밋이어도 venv를 다시 만들어 본다.
- 데이터: `~/career-data-staging/lv-stat/`(jobs·profiles·work와 GitHub 보충 누계 장부, 0700)
- 작업자 환경 파일(토큰·키·LLM 스위치, 소유자만 읽음): `~/career-data-staging/lv-worker.env`. 배포가 `LV_GITHUB_TOKEN=`(있을 때)·`ANTHROPIC_API_KEY=`(있을 때)·`LV_LLM_ENABLED=on|off`(늘)·그 밖의 줄(그대로) 차례로 쓰고, systemd가 작업자 환경에 넣는다. 백엔드 주소 `LV_BACKEND_URL=http://127.0.0.1:18081`은 서비스 파일(`Environment=`)이 준다.
- 자원 한도(「Claude 임시값」, 실제 분석으로 맞출 값): `Nice=10`, `IOSchedulingClass=idle`, `CPUQuota=100%`, `MemoryHigh=400M`, `MemoryMax=512M`. 같은 EC2의 운영 웹과 스테이징 웹·백엔드보다 우선순위를 낮췄다.
- 메모리 한도의 까닭: 첫 배포 로그(`메모리(MB)` 줄)에서 서버 메모리 1905MB 중 사용 가능이 751MB였다. 운영 웹·스테이징 웹·백엔드가 같은 서버를 쓰므로 작업자가 그 남은 메모리를 다 쓰지 않게 묶는다. `MemoryHigh`를 넘으면 커널이 메모리를 거둬 느려지고, `MemoryMax`를 넘으면 그 프로세스가 죽는다. `OOMPolicy=continue`라 메모리 한도로 자식(색인·git) 하나가 죽어도 작업자는 계속 돌고 전체 계정의 필수 단계가 실패하면 그 요청을 실패로 닫는다. 다만 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수도 있다. 그러면 systemd가 10초 뒤 다시 켜고(`Restart=on-failure`. `OOMPolicy=continue`라 상태는 `Result=signal`·`ExecMainStatus=9`(SIGKILL)이고, journal에 `A process of this unit has been killed by the OOM killer.` 줄이 남는다), 전체 계정 요청은 검증한 중간 자료에서 재개한다. 같은 지점에서 세 번 연속 비정상 종료된 요청은 실패로 닫고 다음 회원 요청으로 진행한다.
- 디스크: 작업자는 받기 전마다, 받기·색인 중에도 남은 공간을 본다. 2GiB(「Claude 임시값」) 밑이면 전체 계정 요청을 실패로 닫는다(CONTRACT.md '작업자 실행'). 받기 전 점검이 받기를 멈추면 작업자 로그(journal)에 경고 한 줄(레포 수(전체·받음·받기 실패·받지 않음), 남은 공간 MiB. 경로·레포 이름은 없음)도 남긴다. 첫 배포 로그의 `디스크(HOME)` 줄은 `전체 19G, 남음 8.2G`여서 2GiB는 그대로 둔다. 배포 로그의 이 줄과 작업자 로그의 경고를 보고 다시 정한다.
- 배포 순서: 판 복사 → LLM venv(같은 커밋이면 다 만든 venv를 다시 쓰고, 못 만들었던 것은 다시 만들어 본다. SDK가 필요한 유료 기능을 켰으면 venv가 필수다) → `worker.py --self-check`(새 판의 venv python3로, venv가 없으면 시스템 python3로. Python 3.10 이상·git·데이터 폴더 쓰기·Linguist 자료 세 파일·서비스 폴더 모든 `.py`의 문법(메모리에서 compile)) → 작업자 환경 파일 → `current` 교체 → 서비스 다시 켜기 → 10초 동안 active인지, 그 사이 systemd가 다시 켠 적(`NRestarts` 증가)이 없는지 확인한다. 자체 점검에 실패하면 도는 작업자를 건드리지 않는다. 다시 켠 뒤 멈추면 이전 판, 서비스 설정, 작업자 환경 파일로 자동으로 되돌리고 잡은 실패로 끝난다. 같은 커밋으로 다시 돌리면 판과 다 만든 venv는 그대로 두고 서비스만 다시 켠다.
- CI 로그: 팀 레포가 공개라 Actions 로그도 공개된다. 그래서 스크립트는 작업자 로그(분석한 계정·레포 이름이 들어 있음)와 git 판을 CI 로그에 남기지 않는다. 되돌릴 때는 systemd 상태 값(`ActiveState`·`Result`·`ExecMainStatus` 등)만 남긴다. 원인은 EC2에서 `journalctl -u career-lv-worker-staging -n 50`으로 본다. 자체 점검은 결과(`OK` 또는 `자체 점검 실패: …` 줄)만 CI 로그에 남기고, 작업자 로그(stderr)는 EC2의 `~/lv-stat/staging/self-check.log`(소유자만 읽음, 배포마다 새로 씀)에 둔다. git 판은 자체 점검이 찍지 않고 작업자 시작 로그(journal)에만 남는다.

## GitHub 토큰 (Secret `STAGING_LV_GITHUB_TOKEN`)

공개 레포를 읽기만 하는 토큰을 넣는다(fine-grained, Public repositories 읽기 전용, 추가 권한 없음). 토큰이 없어도 작업자는 돈다. 다만 GitHub API를 시간당 60번만 부를 수 있다.

```
gh secret set STAGING_LV_GITHUB_TOKEN --repo ldm310/Capstone1-Career
```

명령을 실행하면 값을 묻는다. 그때 붙여 넣는다. 값은 명령줄, 채팅, 파일에 적지 않는다. 다음 작업자 배포 때 서버 파일에 들어간다. 바로 넣으려면 아래 '작업자 다시 배포'를 한다.

- Secret이 비어 있으면 서버 파일의 토큰 줄을 그대로 둔다. 토큰을 그만 쓰려면 먼저 Secret `STAGING_LV_GITHUB_TOKEN`을 지운다(지우지 않으면 다음 작업자 배포가 토큰 줄을 다시 쓴다). 그다음 EC2에서 `sed -i '/^LV_GITHUB_TOKEN=/d' ~/career-data-staging/lv-worker.env && sudo systemctl restart career-lv-worker-staging`를 실행한다(파일을 통째로 지우면 Anthropic 키 줄도 없어진다).
- 스크립트는 토큰 값을 출력하지 않고 자식 프로세스에도 넘기지 않는다. 형식이 영문·숫자·밑줄이 아니면 아무것도 바꾸지 않고 멈춘다.

## Anthropic 키 (Secret `STAGING_LV_ANTHROPIC_API_KEY`)

공고 줄 분류, 공고 세부 평가, GitHub 분석 보충이 같은 키와 해시 고정 SDK를 사용한다. 각 기능의 스위치와 누계 상한은 독립적이다. 다음은 공고 줄 분류를 처음 설정하는 절차다([설계 5.2](../../lv-stat/docs/superpowers/specs/2026-11-28-lv-posting-mapping-design.md)).

1. Anthropic Console에 이 일 전용 워크스페이스를 만들고, 지출 한도 $10과 자동 충전 꺼짐을 확인한다.
2. 그 키를 Secret으로 넣는다. 명령을 실행하면 값을 묻는다. 그때 붙여 넣는다(값은 명령줄, 채팅, 파일에 적지 않는다).

```
gh secret set STAGING_LV_ANTHROPIC_API_KEY --repo ldm310/Capstone1-Career
```

- 다음 작업자 배포 때 서버 파일에 `ANTHROPIC_API_KEY=` 줄로 들어간다. 바로 넣으려면 아래 '작업자 다시 배포'를 한다. 공고 줄 분류는 줄 분류 스위치가 `on`일 때만 이 키를 쓴다.
- Secret이 비어 있으면 서버 파일의 키 줄을 그대로 둔다. 스크립트는 키 값을 출력하지 않고 자식 프로세스에도 넘기지 않는다. 형식이 `sk-ant-`로 시작하고 영문·숫자·`-`·`_`로만 된 값이 아니면 아무것도 바꾸지 않고 멈춘다.
- 공고 줄 분류만 중단할 때는 아래 줄 분류 스위치를 끈다. 공유 키를 폐기하려면 먼저 세 기능의 스위치를 모두 끄고 작업자를 다시 배포한다. 이후 Secret을 지우고, EC2에서 `sed -i '/^ANTHROPIC_API_KEY=/d' ~/career-data-staging/lv-worker.env && sudo systemctl restart career-lv-worker-staging`를 실행한 뒤 Console에서 키를 폐기한다.
- 워크스페이스 지출 한도는 키를 공유하는 기능 전체에 적용된다. 서버의 공고 줄 분류 누계 상한은 $10이다.

## LLM 스위치 (변수 `STAGING_LV_LLM`)

Actions 변수(비밀 아님)다. 기본(없음)은 꺼짐이다. 값은 `on`·`off`만 쓴다(비우면 `off`). 그 밖의 값이면 배포가 아무것도 바꾸지 않고 멈춘다. 사용자가 예상 비용을 승인한 뒤에만 켠다.

```
gh variable set STAGING_LV_LLM --body on --repo ldm310/Capstone1-Career      # 켜기
gh variable set STAGING_LV_LLM --body off --repo ldm310/Capstone1-Career     # 끄기
```

- 바꾼 뒤 아래 '작업자 다시 배포'를 한다. 배포가 환경 파일의 `LV_LLM_ENABLED`를 그 값으로 바꾸고 작업자를 다시 켠다. 배포 로그의 `LLM 스위치: on` 또는 `LLM 스위치: off` 줄로 확인한다. 이 줄은 성공한 배포만 맨 끝 결과 줄 바로 앞에 한 번 찍는다.
- 작업자는 스위치가 `on`이고 키가 있을 때만 LLM을 부르고(LLM venv와 누계 상한도 맞아야 함), 아니면 규칙만 쓴다. 스위치가 `on`인데 키가 없으면 배포 로그에 `::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다 — 줄 분류는 규칙만(no_key)`이 남는다.
- 스위치는 서비스 파일에 넣지 않고 환경 파일에만 둔다. 서버 파일에서 손으로 바꾼 값은 다음 배포가 변수 값으로 덮는다.

## GitHub 분석 보충

Actions 변수 `STAGING_LV_GITHUB_LLM`은 `on` 또는 `off`이며 기본값은 `off`다. `STAGING_LV_GITHUB_LLM_BUDGET_USD`에는 전체 계정에 승인한 누계 금액을 USD 십진수로 넣는다. 기본값은 0이며 `on`에는 양수가 필요하다. 승인 후 예산을 먼저 설정하고 스위치를 켠 뒤 develop의 작업자를 배포한다.

배포는 `LV_GITHUB_LLM_ENABLED`와 `LV_GITHUB_LLM_BUDGET_USD`를 작업자 유닛에 설정한다. 켤 때 공유 키와 SDK, 배포할 클라이언트의 고정 모델을 확인한다. 재시작이 성공하면 CD 로그에 `GitHub 보충 on (claude-haiku-5-5)` 또는 `GitHub 보충 off`가 표시된다. 키는 존재 여부만 기록한다.

작업자는 `~/career-data-staging/lv-stat/github-llm/`의 영구 SQLite 장부에서 확정 비용과 응답 미확인 예약금을 함께 계산한다. 재배포와 재시작 뒤에도 누계는 이어진다. 보충을 끌 때는 `STAGING_LV_GITHUB_LLM`을 `off`로 바꾸고 다시 배포한다.

## 작업자 다시 배포(배포 잡 다시 돌리기)

- 쓰는 때: Secret·변수를 바꾼 뒤 서버에 바로 넣을 때, 공고 줄 매핑을 다시 돌릴 때. 매핑은 작업자가 시작할 때만 돈다. 시작마다 새 공고, LLM을 쓸 수 있게 된 줄(`cause`가 LLM을 쓸 수 없던 원인 중 하나인 줄: `llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected`), 시도가 3번 안 된 `failed` 줄을 다시 한다(CONTRACT.md '작업자 실행').
- 명령(레포 쓰기 권한이 있는 사람): develop의 최신 CD 실행에서 `staging-lv-worker` 잡만 다시 돌린다. 끝난 실행이어야 하고, 그 잡이 건너뜀(skipped)이 아니어야 한다.

```
run=$(gh run list --repo ldm310/Capstone1-Career --workflow CD --branch develop --limit 1 --json databaseId --jq '.[0].databaseId')
job=$(gh run view "$run" --repo ldm310/Capstone1-Career --json jobs --jq '.jobs[] | select(.name == "staging-lv-worker") | .databaseId')
gh run rerun "$run" --repo ldm310/Capstone1-Career --job "$job"
gh run watch "$run" --repo ldm310/Capstone1-Career --exit-status
```

- 다시 돈 잡의 로그에서 `LLM 스위치: on|off` 줄을 본다(키는 로그에 없다). 같은 커밋을 다시 배포하므로 판은 그대로 두고 서비스만 다시 켠다. 하던 분석은 `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`로 닫힌다.
- 다시 돈 잡이 변수의 옛 값을 보이거나 최신 실행의 `staging-lv-worker`가 건너뜀이면: `lv-stat/service/` 아래 문서만 바꾼 커밋(예: `CONTRACT.md` 한 줄)을 develop에 합친다. 작업자 경로 필터가 새 작업자 배포를 부른다.
- 손으로 CD 돌리기(`workflow_dispatch`)는 쓰지 않는다: 기본 브랜치(main)에 있는 워크플로만 그렇게 돌릴 수 있고, main(운영)은 손대지 않는다.

## 서버에서 매핑만 손으로 돌리기

서버(EC2)에 들어갈 수 있는 사람용이다. 보통은 `sudo systemctl restart career-lv-worker-staging`이면 된다(시작 매핑이 작업자 유닛의 한도 안에서 돈다). CLI `--map-postings [--retry-failed]`(뜻은 CONTRACT.md '작업자 실행')를 직접 돌릴 때는 작업자를 먼저 멈춘다. 까닭은 메모리다: 작업자(512MB 묶음)와 매핑을 같이 돌리면 서버의 사용 가능 메모리 751MB를 넘을 수 있다. 러너와 같은 계정으로 들어와 작업자 유닛과 같은 한도·환경 파일로 돌리고, 끝나면 다시 켠다.

```
sudo systemctl stop career-lv-worker-staging
sudo systemd-run --unit=career-lv-map-staging --uid="$(id -un)" --wait --collect \
  -p WorkingDirectory="$HOME/lv-stat/staging/current" -p EnvironmentFile=-"$HOME/career-data-staging/lv-worker.env" \
  -p UnsetEnvironment=LV_GITHUB_TOKEN -p Environment=LANG=C.UTF-8 -p Environment=LV_BACKEND_URL=http://127.0.0.1:18081 \
  -p Nice=10 -p IOSchedulingClass=idle -p CPUQuota=100% -p MemoryHigh=400M -p MemoryMax=512M -p UMask=0077 \
  -p NoNewPrivileges=true -p PrivateTmp=true -p ProtectSystem=full \
  "$HOME/lv-stat/staging/current/venv/bin/python3" -I -u "$HOME/lv-stat/staging/current/service/worker.py" \
  --data-dir "$HOME/career-data-staging/lv-stat" --map-postings
sudo systemctl start career-lv-worker-staging
```

venv가 없는 판(`current/venv/.lv-ready` 없음)이면 python3 자리에 시스템 `python3`(`$(command -v python3)`)를 쓴다(그때는 LLM 없이 규칙만). 매핑 로그는 `journalctl -u career-lv-map-staging -n 50 --no-pager`로 본다. 한도·보호 값(`Nice`·`IOSchedulingClass`·`CPUQuota`·`MemoryHigh`·`MemoryMax`·`UMask`·`NoNewPrivileges`·`PrivateTmp`·`ProtectSystem`)은 작업자 유닛(`deploy_worker.sh`의 유닛 글)과 같게 둔다(`test_workflow_wiring.py`가 본다).

## 로그·상태

```
journalctl -u career-lv-worker-staging -f        # 실시간 로그
systemctl status career-lv-worker-staging        # 상태
readlink -f ~/lv-stat/staging/current            # 지금 판(커밋)
```

## 되돌리기

배포가 실패하면 자동으로 되돌린다. 성공한 판을 손으로 되돌리려면 EC2에서 아래 차례로 실행한다. 먼저 `current`를 그 판으로 바꾼다.

```
ls -1t ~/lv-stat/staging/releases                # 남아 있는 판(최근 순)
cd ~/lv-stat/staging && ln -sfn "$PWD/releases/<되돌릴 커밋 40자>" current.new && mv -Tf current.new current
```

venv가 없는 판(1판, 또는 venv를 만들지 못한 판: `releases/<커밋>/venv/.lv-ready`가 없음)으로 되돌릴 때는 다시 켜기 전에 서비스 파일의 `ExecStart`를 시스템 `python3`으로 바꾸고 `sudo systemctl daemon-reload`를 한다. 마지막 배포가 venv를 만들었으면 서비스 파일이 `current/venv/bin/python3`로 작업자를 돌리는데, 그 판에는 venv가 없어 작업자가 켜지지 않기 때문이다(이미 시스템 `python3`이면 아래 명령은 아무것도 바꾸지 않는다). 다음 배포가 서비스 파일을 다시 쓴다.

```
sudo sed -i "s#^ExecStart=$HOME/lv-stat/staging/current/venv/bin/python3 #ExecStart=$(command -v python3) #" /etc/systemd/system/career-lv-worker-staging.service
sudo systemctl daemon-reload
```

마지막으로 작업자를 다시 켠다.

```
sudo systemctl restart career-lv-worker-staging
```

잠깐 멈추려면 `sudo systemctl stop career-lv-worker-staging`를 실행한다. 작업자는 SIGTERM을 받으면 하던 분석의 자식 프로세스(git·색인)를 끝내고 전체 계정의 중간 자료(`work/<요청 id>`)를 보존한 뒤 종료 코드 143으로 끝난다. 서비스 설정의 `SuccessExitStatus=143`이 이 코드를 성공으로 보므로, 멈춘 서비스는 `failed`가 아니라 `inactive`로 남는다. 전체 계정 요청은 다음에 켤 때 재개한다. 정상 종료와 새로운 진행 지점 도달은 연속 비정상 종료 횟수를 초기화한다. 다음 배포 때 다시 켜진다.

## 시험

```
bash -n deploy/lv-stat/deploy_worker.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v
```

시험은 가짜 HOME, sudo, systemctl, journalctl만 쓰고 실제 서비스·EC2·GitHub에는 닿지 않는다. 스크립트가 PATH로 부르는 명령은 기록용 껍데기를 거친다. 그래서 돌릴 때마다 비밀값(토큰·키)이 출력, 명령 인자, 자식 환경에 없는지 본다(절대 경로로 부르는 명령은 못 봄). `test_web_lv_switch.py`는 팀 웹 배포 스크립트 `deploy/web/deploy.sh`를 돌리지 않고 글로 읽는다(팀이 다른 단계를 고쳐도 깨지지 않게). `staging` 갈래는 `on`, `production` 갈래는 `off`를 주고, 웹 서비스 파일 글의 `Environment=CAREER_LV_STAT=` 줄이 그 갈래가 정한 변수를 쓰는지 본다. 확인하는 것은 운영 거부, 서비스 파일(메모리 한도 줄, `SuccessExitStatus=143`, `LV_BACKEND_URL`), 작업자 환경 파일(권한 600, 줄 차례, 빈 Secret이면 그 줄의 서버 값을 둠, 키는 이 파일에만 들어감, 형식이 틀린 키는 아무것도 바꾸지 않고 멈춤), LLM 스위치(기본 `off`, `on`·`off`가 아니면 아무것도 바꾸지 않고 멈춤, 서비스 파일에는 넣지 않음, 성공한 배포만 `LLM 스위치:` 줄을 한 번 찍음, 키 없이 `on`이면 경고), 부르는 쪽이 비밀을 담는 셸 이름(`token`·`key`·`t`·`k`·`old_t`·`old_k`·`rest`·`line`)을 export하거나 allexport를 물려줘도(`SHELLOPTS`, 스크립트가 첫머리에서 `set +a`) 비밀값이 자식 환경에 없는 것, 스크립트가 PATH의 `python3`를 부르는 곳이 모두 `-I`인 것, 데이터 폴더 권한(700), 토큰을 바꾼 뒤 옛 사본이 남지 않는 것, 같은 커밋 재실행(판을 다시 복사하지 않음), 되돌리기(판·서비스 설정·작업자 환경 파일. 옛 키와 스위치 포함), 확인하는 사이 다시 켜진 판의 되돌리기(`NRestarts` 증가), CI 로그에 작업자 로그와 git 판이 없는 것(자체 점검의 로그는 서버 파일, 권한 600), 판 5개 유지(지금 판·바로 전 판은 오래돼도 남김), 실패한 판(자체 점검 실패·되돌림)이 판 자리를 차지하지 않고 같은 커밋이면 새로 복사하는 것(도는 판은 표시를 지우지 않음), LLM venv(lock으로 만든 venv의 python3로 작업자와 자체 점검이 도는 것, pip 출력은 서버 파일(권한 600)에만 남는 것, 해시가 틀리거나 빠진 lock·sdist만 있는 꾸러미·`import anthropic`이 안 되는 venv·ensurepip이 없는 서버·lock 없음이면 venv 없이 경고 한 줄을 남기고 시스템 python3로 도는 것, 같은 커밋이면 다 만든 venv를 다시 쓰고 못 만든 것은 다시 만드는 것)이다. venv 시험은 진짜 SDK가 아닌 합성 꾸러미(`anthropic 0.0.1`의 wheel·sdist)와 `LV_PIP_FIND_LINKS`(pip이 `--no-index --find-links <폴더>`로 그 폴더만 봄)를 쓰고 네트워크를 쓰지 않는다. 그래서 시험을 돌리는 PATH의 `python3`에 `python3 -m venv`(ensurepip)가 있어야 한다. CI의 `lv-stat` 잡이 Python 3.10으로 같은 시험을 돌린다. `PYTHONDONTWRITEBYTECODE=1`을 붙이면 `__pycache__`가 생기지 않는다(`deploy/lv-stat/.gitignore`에도 넣었다).

`test_workflow_wiring.py`는 CD·CI 워크플로(`.github/workflows/cd.yml`·`ci.yml`)와 이 README를 돌리지 않고 글로 읽는다. README는 '서버에서 매핑만 손으로 돌리기'의 `systemd-run`이 작업자 유닛의 한도·보호 값을 모두 `-p`로 받는지, '되돌리기'가 서비스 파일을 고치고 `daemon-reload`한 뒤에 다시 켜는지 본다. 작업자 배포가 어느 경로에서 도는지(develop만), 배포 잡이 Secret·변수를 이름으로 받는지, CI `lv-stat` 잡이 두 워크플로가 바뀔 때도 도는지, 그 잡이 LLM venv를 이 스크립트와 같은 pip 플래그(`--isolated`·`--no-input`·`--disable-pip-version-check`·`--require-hashes`·`--only-binary=:all:`·`--no-deps`)로 만들고 LLM 모듈 시험을 엄격하게 돌리는지 본다. lock에는 sdist 해시도 있으므로 wheel만 받는 것은 `--only-binary=:all:`에 달렸다. 엄격하게 돌린다는 것은 이렇다: 하나도 안 돌았거나(`Ran 0`) 건너뛴 시험이 있으면(`skipped=`) 단계가 실패한다. 시험은 그 단계의 두 검사 줄을 합성 로그 세 개(0개·모두 건너뜀·정상)에 돌려 본다.

LLM 모듈 시험(`lv-stat/service/tests/test_llm_*.py`)은 진짜 `anthropic` SDK가 있어야 돈다. 표준 라이브러리만 있는 python3로 `discover -s lv-stat/service/tests`를 돌리면 건너뛰고, `LV_REQUIRE_LLM=1`이면 건너뛰지 않고 실패한다. 로컬에서는 lock으로 venv를 만들어(배포·CI와 같은 pip 플래그, 네트워크로 PyPI에서 받음) 돌린다. lock에 wheel이 있는 Python 3.10·3.12 × Linux x86_64·macOS arm64에서만 된다. CI는 잡의 Python 3.10으로 `$RUNNER_TEMP/lv-llm`에 같은 venv를 만든다(pip은 도는 판으로 표식을 풀므로 3.11 미만 전용 `exceptiongroup`은 3.10 venv에만 들어간다).

```
d=$(mktemp -d)
for v in 3.10 3.12; do py=$(uv python find $v) && "$py" -m venv "$d/lv-llm$v" && "$d/lv-llm$v/bin/python" -I -m pip --isolated install --no-input --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r lv-stat/service/requirements-llm.lock && LV_REQUIRE_LLM=1 "$d/lv-llm$v/bin/python" -m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v 2>&1 | tail -3; done
rm -rf "$d"
```

둘 다 `Ran N tests`(N ≥ 1)와 건너뜀 없는 `OK`여야 한다(`uv`가 없으면 `py=python$v`).

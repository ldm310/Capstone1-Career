#!/usr/bin/env bash
# CD(LV 분석 작업자): develop 커밋의 lv-stat/service 를 스테이징 EC2 에서 도는 작업자로 바꾼다.
#   부르는 곳: .github/workflows/cd.yml 의 staging-lv-worker 잡(EC2 러너 career-ec2, develop 만).
#   스테이징 전용 — 운영(main·3000번·~/career-data)·웹·백엔드 서비스는 건드리지 않는다.
#   판     ~/lv-stat/staging/releases/<커밋>/service   (current → 지금 판)
#   venv   ~/lv-stat/staging/releases/<커밋>/venv      (LLM 기능이 공유하는 anthropic SDK, service/requirements-llm.lock 으로 해시 고정,
#          다 만든 표시 venv/.lv-ready. 작업자·자체 점검은 이 python3 로 돈다. 없으면 시스템 python3 로 LLM 없이 규칙만.
#          pip 기록은 ~/lv-stat/staging/venv-build.log 에만(소유자만 읽음))
#   데이터 ~/career-data-staging/lv-stat               (웹 CAREER_DATA_DIR 아래, lv-stat/service/CONTRACT.md)
#   비밀   ~/career-data-staging/lv-worker.env          (LV_GITHUB_TOKEN·ANTHROPIC_API_KEY·LV_LLM_ENABLED, 소유자만 읽음, 비밀값은 어디에도 찍지 않음)
#   서비스 career-lv-worker-staging (systemd)
# 몇 번 돌려도 같은 결과(멱등): 같은 커밋이면 판·다 만든 venv·설정을 그대로 두고 서비스만 다시 켠다(못 만든 venv 는 다시 만들어 본다).
#   새 판이 몇 초 안에 멈추면 이전 판·서비스 설정·작업자 환경 파일로 되돌리고 실패로 끝난다.
# 사용: GITHUB_REF_NAME=develop [LV_GITHUB_TOKEN=…] [LV_ANTHROPIC_API_KEY=…] [LV_LLM_ENABLED=on|off] bash deploy_worker.sh <커밋 40자> <lv-stat/service 폴더>
# 시험용(평소에는 두지 않음): LV_UNIT_DIR(서비스 파일 폴더, 기본 /etc/systemd/system), LV_CHECK_ROUNDS(살아 있는지 2초 간격 확인 횟수),
#   LV_PIP_FIND_LINKS(pip 이 네트워크 없이 이 폴더의 꾸러미만 봄: --no-index --find-links)
{ set +x; } 2>/dev/null   # bash -x 로 불러도 토큰·키가 찍히지 않게
set +a                    # 물려받은 allexport(부르는 쪽이 set -a 뒤 SHELLOPTS 를 export)로 비밀을 담는 셸 변수가 자식 환경에 가지 않게
set -euo pipefail

# 0) 운영처럼 보이면 아무것도 하지 않고 멈춘다
[[ "${GITHUB_REF_NAME:-}" == develop ]] || { echo "LV 작업자는 develop(스테이징)만 배포합니다: GITHUB_REF_NAME=${GITHUB_REF_NAME:-없음}" >&2; exit 2; }
for v in "${TARGET:-}" "${DEPLOY_ENV:-}" "${CAREER_ENV:-}"; do
  [[ "$v" != production ]] || { echo "운영(production) 배포는 거부합니다 — LV 작업자는 스테이징 전용" >&2; exit 2; }
done
sha=${1:?커밋(40자)}
src=${2:?lv-stat/service 폴더}
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "커밋은 40자 16진수여야 합니다" >&2; exit 2; }
[ -f "$src/worker.py" ] || { echo "$src 에 worker.py 가 없습니다 — 서비스는 그대로" >&2; exit 2; }

# 비밀을 담는 셸 이름은 처음 쓰기 전에 지운다: 부르는 쪽이 같은 이름을 export 했어도 자식 환경에 가지 않게
#   (대입은 export 표시를 그대로 두므로 먼저 지움)
unset token key t k old_t old_k rest line
# 비밀은 셸 변수로만 들고 자식 프로세스(cp·git·sudo·python)에는 넘기지 않는다. LLM 스위치(비밀 아님)도 같이 걷는다
token=${LV_GITHUB_TOKEN:-}; key=${LV_ANTHROPIC_API_KEY:-}; llm=${LV_LLM_ENABLED:-off}
unset LV_GITHUB_TOKEN LV_ANTHROPIC_API_KEY ANTHROPIC_API_KEY LV_LLM_ENABLED
token=${token#"${token%%[![:space:]]*}"}   # 앞뒤 공백·줄바꿈만 걷어 냄(붙여 넣기 실수)
token=${token%"${token##*[![:space:]]}"}
if [ -n "$token" ] && ! [[ "$token" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "STAGING_LV_GITHUB_TOKEN 형식이 GitHub 토큰(영문·숫자·밑줄)이 아닙니다(값은 찍지 않음) — 서비스는 그대로" >&2; exit 2
fi
key=${key#"${key%%[![:space:]]*}"}
key=${key%"${key##*[![:space:]]}"}
if [ -n "$key" ] && ! [[ "$key" =~ ^sk-ant-[A-Za-z0-9_-]+$ ]]; then
  echo "STAGING_LV_ANTHROPIC_API_KEY 형식이 Anthropic 키(sk-ant-…, 영문·숫자·-·_)가 아닙니다(값은 찍지 않음) — 서비스는 그대로" >&2; exit 2
fi
# 스위치는 정확히 on·off(비면 off)만 받는다. 작업자는 on 일 때만 LLM 을 부른다(그 밖은 규칙만)
case "$llm" in on|off) ;; *) echo "STAGING_LV_LLM 은 on 또는 off 여야 합니다(비우면 off) — 서비스는 그대로" >&2; exit 2 ;; esac
detail=${LV_DETAIL_ENABLED:-off}
detail_budget=${LV_DETAIL_BUDGET_USD:-0}
case "$detail" in on|off) ;; *) echo "세부 평가 스위치 형식 오류 — 서비스는 그대로" >&2; exit 2 ;; esac
if ! [[ "$detail_budget" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
  echo "세부 평가 승인 예산 형식 오류 — 서비스는 그대로" >&2; exit 2
fi
paid_detail=false
if [[ "$detail" == on && "$detail_budget" =~ [1-9] ]]; then paid_detail=true; fi
github_llm=${LV_GITHUB_LLM_ENABLED:-off}
github_budget=${LV_GITHUB_LLM_BUDGET_USD:-0}
unset LV_GITHUB_LLM_ENABLED LV_GITHUB_LLM_BUDGET_USD
case "$github_llm" in on|off) ;; *) echo "GitHub 보충 스위치는 on 또는 off여야 합니다" >&2; exit 2 ;; esac
if ! [[ "$github_budget" =~ ^[0-9]+([.][0-9]+)?$ ]] || [[ "$github_llm" == on && ! "$github_budget" =~ [1-9] ]]; then
  echo "GitHub 보충 예산은 음이 아닌 10진수이고 on일 때는 양수여야 합니다" >&2; exit 2
fi
backend_url=http://127.0.0.1:18081   # 작업자가 공고를 읽는 스테이징 백엔드(deploy/backend/staging_config.py 의 BACKEND_URL 과 같은 값)

svc=career-lv-worker-staging
base=$HOME/lv-stat/staging
data=$HOME/career-data-staging
lvdata=$data/lv-stat
envfile=$data/lv-worker.env
rel=$base/releases/$sha
unit_dir=${LV_UNIT_DIR:-/etc/systemd/system}
unit=$unit_dir/$svc.service
keep=5                                   # 남길 판 수
rounds=${LV_CHECK_ROUNDS:-5}             # 2초 × 5 = 10초 동안 계속 active 여야 성공
# systemd 설정 줄에 그대로 넣으므로 경로에 공백·특수문자가 있으면 멈춘다
for p in "$base" "$data" "$unit_dir"; do
  [[ "$p" =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "경로에 쓸 수 없는 글자가 있습니다: $p" >&2; exit 2; }
done
py=$(command -v python3) || { echo "python3 가 없습니다" >&2; exit 1; }
[[ "$py" =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "python3 경로가 절대 경로가 아닙니다: $py" >&2; exit 1; }
command -v git >/dev/null || { echo "git 이 없습니다" >&2; exit 1; }
sudo -n true || { echo "비밀번호 없는 sudo 가 필요합니다(러너 계정)" >&2; exit 1; }
# 서버 상태를 로그에 남긴다(Python 판, 남은 디스크·메모리) — 상한값을 맞출 때 쓴다.
#   git 판은 남기지 않는다: CI 로그는 공개되고, git 은 남이 고른 레포를 받으므로 그 판에 맞는 약점을 고르기 쉽다
echo "서버: $("$py" -I -c 'import sys; print("Python", sys.version.split()[0])' 2>/dev/null)"
df -h "$HOME" 2>/dev/null | tail -1 | awk '{print "디스크(HOME): 전체 " $2 ", 남음 " $4}' || true
command -v free >/dev/null && free -m | awk '/^Mem:/ {print "메모리(MB): 전체 " $2 ", 사용 가능 " $7}' || true

tmp_rel=''; tmp_env=''
cleanup() { [ -z "$tmp_rel" ] || rm -rf "$tmp_rel"; [ -z "$tmp_env" ] || rm -f "$tmp_env"; }
trap cleanup EXIT
swap_current() {   # current 를 한 번에 바꿈(rename 은 링크 자체를 바꾸므로 GNU·BSD 모두 원자적)
  ln -sfn "$1" "$base/current.new" && "$py" -I -c 'import os, sys; os.replace(sys.argv[1], sys.argv[2])' "$base/current.new" "$base/current"
}
with_timeout() { if command -v timeout >/dev/null; then timeout "$@"; else shift; "$@"; fi; }

# 1) 새 판(표시 .ready 가 있으면 그대로) — 임시 폴더에 복사한 뒤 이름만 바꿔, 반쯤 복사된 판을 쓰지 않는다
#   .ready = 다 복사했고 배포에 실패하지 않은 판. 실패한 판은 표시를 지우므로 같은 커밋을 다시 배포하면 새로 복사한다
mkdir -p "$base/releases" "$lvdata"
chmod 700 "$lvdata"   # 데이터 폴더는 소유자만: 배포마다 맞춘다(1판 배포는 러너의 umask 로 만들어 0755 일 수 있음)
if [ ! -f "$rel/.ready" ]; then
  tmp_rel=$(mktemp -d "$base/releases/.new-${sha:0:12}.XXXXXX")
  cp -RL "$src" "$tmp_rel/service"
  find "$tmp_rel" -name __pycache__ -type d -prune -exec rm -rf {} +
  rm -rf "$rel"
  mv "$tmp_rel" "$rel"
  tmp_rel=''
  touch "$rel/.ready"
fi
rel=$(cd "$rel" && pwd -P)

# 1b) LLM venv(줄 분류 LLM 모듈의 anthropic 만, 해시 고정). 못 만들면 venv 없이(규칙만) 계속한다. pip 출력은 서버 파일에만
lock=$rel/service/requirements-llm.lock; venv=$rel/venv; venv_log=$base/venv-build.log; vpy=''
if [ -f "$venv/.lv-ready" ]; then
  vpy=$venv/bin/python3
elif [ -f "$lock" ]; then
  rm -rf "$venv"; (umask 077 && : > "$venv_log") && chmod 600 "$venv_log"
  if with_timeout 120 "$py" -I -m venv "$venv" >>"$venv_log" 2>&1 &&
     with_timeout 300 "$venv/bin/python3" -I -m pip --isolated install --no-input --disable-pip-version-check \
       --require-hashes --only-binary=:all: --no-deps \
       ${LV_PIP_FIND_LINKS:+--no-index --find-links "$LV_PIP_FIND_LINKS"} -r "$lock" >>"$venv_log" 2>&1 &&
     "$venv/bin/python3" -I -c 'import anthropic' >>"$venv_log" 2>&1; then
    touch "$venv/.lv-ready"; vpy=$venv/bin/python3
  else
    rm -rf "$venv"
    echo "::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만). 까닭은 EC2 의 $venv_log 에 있습니다(Ubuntu 는 python3-venv 꾸러미가 있어야 venv 를 만듭니다)"
  fi
else
  echo "::warning::requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)"
fi
[ -z "$vpy" ] || echo "LLM venv: anthropic $("$vpy" -I -c 'import importlib.metadata as m; print(m.version("anthropic"))' 2>/dev/null)"

if $paid_detail && [ -z "$vpy" ]; then
  echo "세부 평가를 켤 해시 고정 SDK가 없습니다 — 서비스는 그대로" >&2; exit 2
fi
if [ "$github_llm" = on ]; then
  [ -n "$vpy" ] || { echo "GitHub 보충을 켤 해시 고정 SDK가 없습니다" >&2; exit 2; }
  github_model=claude-haiku-5-5
  if ! "$vpy" -I - "$rel/service" "$github_model" >/dev/null 2>&1 <<'PY'
import sys
import anthropic
sys.path.insert(0, sys.argv[1])
from github_llm_client import MODEL
sys.exit(MODEL != sys.argv[2])
PY
  then
    echo "GitHub 보충 모델 또는 SDK를 확인하지 못했습니다" >&2; exit 2
  fi
  ledger_dir=$lvdata/github-llm
  [ ! -L "$ledger_dir" ] || { echo "GitHub 보충 장부 폴더가 심볼릭 링크입니다" >&2; exit 2; }
  (umask 077 && mkdir -p "$ledger_dir") && chmod 700 "$ledger_dir" || exit 2
fi

# 2) 자체 점검(Python ≥3.10·git·데이터 폴더 쓰기) — 실패하면 여기서 멈추고 도는 작업자는 그대로
#   작업자가 돌 python3(새 판의 venv, 없으면 시스템 python3)로 돈다.
#   CI 로그에는 stdout(OK 또는 '자체 점검 실패: …' 줄)만 남긴다. stderr(작업자 로그)는 공개되지 않게 서버 파일에만
#   (소유자만 읽음, 배포마다 새로 씀)
check_log=$base/self-check.log
(umask 077 && : > "$check_log") && chmod 600 "$check_log"
if ! check=$(cd "$rel" && with_timeout 60 "${vpy:-$py}" -I "$rel/service/worker.py" --self-check --data-dir "$lvdata" 2>>"$check_log"); then
  printf '%s\n' "$check" >&2
  # 실패한 판은 표시를 지워 판 자리를 차지하지 않게 한다(다음 성공한 배포가 지움). 지금 도는 판(같은 커밋을 다시 배포)이면 그대로
  [ "$(readlink -f "$base/current" 2>/dev/null || true)" = "$rel" ] || rm -f "$rel/.ready"
  echo "새 판(${sha:0:7}) 자체 점검 실패 — $svc 는 그대로(작업자 로그는 EC2 의 $check_log)" >&2; exit 1
fi
printf '%s\n' "$check"

# 3) 지금 상태를 적어 둔다(되돌릴 때 씀)
prev_rel=''
if [ -L "$base/current" ]; then prev_rel=$(readlink -f "$base/current" 2>/dev/null || true); fi
[ -z "$prev_rel" ] || [ -d "$prev_rel" ] || prev_rel=''
had_unit=false
if [ -f "$unit" ]; then cp "$unit" "$base/$svc.service.prev"; had_unit=true; fi
env_state=kept   # kept | same | created | replaced

# 작업자는 지금 판의 venv python3 로 돈다(매핑 자식도 sys.executable 로 같은 venv). venv 가 없으면 시스템 python3(LLM 없이 규칙만)
exec_py=${vpy:+$base/current/venv/bin/python3}; exec_py=${exec_py:-$py}
want="[Unit]
Description=Career LV analysis worker (staging, lv-stat) — deploy/lv-stat/deploy_worker.sh 가 관리
After=network-online.target
Wants=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$base/current
Environment=LANG=C.UTF-8
Environment=GIT_TERMINAL_PROMPT=0
EnvironmentFile=-$envfile
Environment=LV_BACKEND_URL=$backend_url
Environment=LV_DETAIL_ENABLED=$detail
Environment=LV_DETAIL_BUDGET_USD=$detail_budget
Environment=LV_DETAIL_WEB_URL=http://127.0.0.1:3001
Environment=LV_GITHUB_LLM_ENABLED=$github_llm
Environment=LV_GITHUB_LLM_BUDGET_USD=$github_budget
ExecStart=$exec_py -I -u $base/current/service/worker.py --data-dir $lvdata
Restart=on-failure
RestartSec=10
# systemctl stop 의 SIGTERM 에 작업자는 정리한 뒤(자식 종료·전체 계정의 중간 작업 보존) 143(128 + 15)으로 끝난다. 이 값을 성공으로 봐
#   유닛이 failed 가 아니라 inactive 로 남는다(systemd 가 SIGTERM 신호로 끝난 프로세스를 대하는 것과 같게, 다시 켜지도 않음)
SuccessExitStatus=143
# 「Claude 임시값」: 같은 EC2 의 운영 웹(3000)·스테이징 웹(3001)·스테이징 백엔드보다 뒤로 미루는 값.
#   Nice·CPUQuota 숫자는 실제 분석 시간을 재 보고 맞춘다.
Nice=10
IOSchedulingClass=idle
CPUQuota=100%
# 「Claude 임시값」 메모리: 첫 배포 로그에서 서버 메모리 1905MB 중 사용 가능 751MB였다(운영 웹·스테이징 웹·백엔드와 같은 서버).
#   MemoryHigh 를 넘으면 커널이 메모리를 거둬 느려지고, MemoryMax 를 넘으면 그 프로세스가 죽는다. 실제 분석의 메모리를 재 보고 맞춘다.
MemoryHigh=400M
MemoryMax=512M
# 메모리 한도로 자식(색인·git) 하나가 죽어도 작업자는 계속 돈다: 전체 계정의 필수 단계가 실패하면 그 요청을 실패로 닫는다(기본 stop 이면 유닛 전체가 멈춤)
#   다만 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수 있다.
#   Restart=on-failure 로 다시 켜고 전체 계정은 재개한다. 같은 지점에서 비정상 종료가 3회 연속이면 요청을 실패로 닫는다
OOMPolicy=continue
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
UMask=0077

[Install]
WantedBy=multi-user.target"

write_env() {   # 작업자 환경 파일: 토큰·키(값이 있을 때만), LLM 스위치(늘), 그 밖의 줄(그대로) 차례로 쓴다.
  #   빈 Secret 은 그 줄의 서버 값을 둔다. 스위치는 늘 변수 값으로 다시 쓴다(서버에서 손으로 바꾼 값은 덮음).
  #   옛 파일은 셸 내장 read 로만 읽고 새 글은 printf(셸 내장)로만 쓴다 — 값이 명령줄·자식 환경·로그에 안 나옴.
  #   local 도 같은 이름이 export 돼 있으면 자식 환경에 가므로, 이 이름들은 첫머리에서 unset 했다
  local old_t='' old_k='' rest='' line t k have_t=없음 have_k=없음
  if [ -f "$envfile" ]; then
    chmod 600 "$envfile" || return 1     # 손으로 만든 파일도 소유자만(되돌리기 사본 .prev 도 이 권한을 받음)
    while IFS= read -r line || [ -n "$line" ]; do
      # EnvironmentFile이 유닛 설정보다 우선하므로 예전 GitHub 보충 설정은 지운다.
      if [[ "$line" =~ ^[[:blank:]]*LV_GITHUB_LLM_(ENABLED|BUDGET_USD)[[:blank:]]*= ]]; then continue; fi
      case "$line" in
        LV_GITHUB_TOKEN=*)   old_t=${line#LV_GITHUB_TOKEN=} ;;
        ANTHROPIC_API_KEY=*) old_k=${line#ANTHROPIC_API_KEY=} ;;
        LV_DETAIL_ENABLED=*|LV_DETAIL_BUDGET_USD=*|LV_DETAIL_WEB_URL=*) ;;  # 배포가 유닛에서 관리
        LV_LLM_ENABLED=*)    ;;          # 스위치는 아래에서 변수 값으로
        *)                   rest+="$line"$'\n' ;;
      esac
    done < "$envfile" || return 1
  fi
  t=${token:-$old_t}; k=${key:-$old_k}
  if $paid_detail && [ -z "$k" ]; then
    echo "세부 평가를 켤 키가 없습니다 — 서비스는 그대로" >&2; exit 2
  fi
  if [[ "$github_llm" == on && -z "$k" ]]; then
    echo "GitHub 보충을 켤 Anthropic 키가 없습니다" >&2; exit 2
  fi
  [ -z "$t" ] || have_t=있음
  [ -z "$k" ] || have_k=있음
  tmp_env=$(umask 077 && mktemp "$data/.lv-worker.env.XXXXXX") || return 1
  (umask 077 && {   # 한 줄이라도 못 쓰면(디스크 가득 등) 실패: 반쯤 쓴 파일로 바꾸지 않는다
    { [ -z "$t" ] || printf 'LV_GITHUB_TOKEN=%s\n' "$t"; } &&
    { [ -z "$k" ] || printf 'ANTHROPIC_API_KEY=%s\n' "$k"; } &&
    printf 'LV_LLM_ENABLED=%s\n%s' "$llm" "$rest"
  } > "$tmp_env") || return 1
  chmod 600 "$tmp_env" || return 1
  if [ -f "$envfile" ] && cmp -s "$tmp_env" "$envfile"; then
    rm -f "$tmp_env"; tmp_env=''
    env_state=same
    echo "작업자 환경 파일 그대로(같은 내용; GitHub 토큰 $have_t, Anthropic 키 $have_k): $envfile"
  else
    if [ -f "$envfile" ]; then
      (umask 077 && cp -p "$envfile" "$base/lv-worker.env.prev") || return 1
      env_state=replaced
    else
      env_state=created
    fi
    mv -f "$tmp_env" "$envfile" || return 1
    tmp_env=''
    echo "작업자 환경 파일을 썼습니다(소유자만 읽음, 비밀값은 찍지 않음; GitHub 토큰 $have_t, Anthropic 키 $have_k): $envfile"
  fi
  [ "$llm" != on ] || [ -n "$k" ] || echo "::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다 — 줄 분류는 규칙만(no_key)"
}

healthy() {   # 몇 초 동안 계속 active 이고, 그 사이 다시 켜진 적(NRestarts 증가)이 없어야 성공
  local before after
  before=$(systemctl show -p NRestarts --value "$svc" 2>/dev/null || echo 0)
  for _ in $(seq 1 "$rounds"); do
    sleep 2
    systemctl is-active --quiet "$svc" || return 1
  done
  after=$(systemctl show -p NRestarts --value "$svc" 2>/dev/null || echo 0)
  [ "$before" = "$after" ]
}

activate() {   # if 안에서 불리므로 set -e 가 안 먹음 — 줄마다 || return 1
  write_env || return 1
  swap_current "$rel" || return 1
  if ! [ -f "$unit" ] || [ "$(cat "$unit")" != "$want" ]; then
    printf '%s\n' "$want" | sudo tee "$unit" >/dev/null || return 1
  fi
  sudo systemctl daemon-reload || return 1
  sudo systemctl enable --quiet "$svc" || return 1
  sudo systemctl restart "$svc" || return 1
  healthy
}

rollback() {
  # 되돌린 판은 표시를 지워 판 자리를 차지하지 않게 한다(다음 성공한 배포가 지움). 같은 커밋을 다시 배포했으면(바로 전 판) 그대로
  [ "$rel" = "$prev_rel" ] || rm -f "$rel/.ready" || true
  echo "새 판(${sha:0:7})이 돌지 않아 이전 상태로 되돌립니다" >&2
  # CI 로그는 공개된다(공개 레포). 작업자 로그(분석한 계정·레포 이름)는 옮기지 않고 systemd 상태 값만 남긴다
  systemctl show -p ActiveState,SubState,Result,ExecMainStatus,NRestarts "$svc" >&2 2>/dev/null || true
  echo "작업자 로그는 EC2 에서 보세요: journalctl -u $svc -n 50 --no-pager" >&2
  case "$env_state" in
    replaced) mv -f "$base/lv-worker.env.prev" "$envfile" || true ;;
    created)  rm -f "$envfile" || true ;;
  esac
  if [ -n "$prev_rel" ]; then swap_current "$prev_rel" || true; else rm -f "$base/current"; fi
  if $had_unit; then
    sudo tee "$unit" >/dev/null < "$base/$svc.service.prev" || true
    sudo systemctl daemon-reload || true
    if [ -n "$prev_rel" ] && sudo systemctl restart "$svc" && healthy; then
      echo "이전 판(${prev_rel##*/})으로 되돌렸습니다(정상)" >&2
    else
      echo "되돌린 판도 돌지 않습니다 — journalctl -u $svc 로 확인하세요" >&2
    fi
  else   # 처음 배포라 되돌릴 판이 없음 — 서비스를 없앤다
    sudo systemctl stop "$svc" 2>/dev/null || true
    sudo systemctl disable --quiet "$svc" 2>/dev/null || true
    sudo rm -f "$unit"
    sudo systemctl daemon-reload || true
  fi
  exit 1
}

# 4) 작업자 환경 파일·current·서비스 설정을 바꾸고 다시 켠다. 안 돌면 모두 되돌린다
if ! activate; then rollback; fi
rm -f "$base/lv-worker.env.prev"   # 옛 환경 파일의 사본(옛 비밀값)은 성공하면 남기지 않는다
touch "$rel/.ready"   # 판 정리 순서: 마지막으로 배포한 때

# 5) 판 정리: 최근에 배포한 5개만 남기고 실패한 판(표시 없음)은 지운다(지금 판·바로 전 판은 늘 남김)
n=0
for marker in $(ls -1t "$base"/releases/*/.ready 2>/dev/null); do
  d=${marker%/.ready}
  n=$((n + 1))
  [ "$n" -gt "$keep" ] || continue
  case "$(readlink -f "$d")" in "$rel"|"$prev_rel") continue ;; esac
  rm -rf "$d"
done
for d in "$base"/releases/*; do   # 표시가 없는 판(자체 점검 실패·되돌린 판)은 수와 관계없이 지운다
  [ -d "$d" ] && [ ! -f "$d/.ready" ] || continue
  case "$(readlink -f "$d")" in "$rel"|"$prev_rel") continue ;; esac
  rm -rf "$d"
done
for d in "$base"/releases/.new-*; do [ ! -d "$d" ] || rm -rf "$d"; done   # 끊긴 배포가 남긴 복사 중 폴더

# 이제 도는 작업자의 환경 파일 스위치 값(검사를 지난 on·off). 다시 돌린 배포 잡이 변수 값을 받았는지 이 줄로 본다.
#   키는 어느 줄에도 찍지 않고, 실패한 배포(2·1로 끝남)는 여기까지 오지 않는다
if [ "$github_llm" = on ]; then echo "GitHub 보충 on ($github_model)"; else echo "GitHub 보충 off"; fi
echo "LLM 스위치: $llm"
if [ "$prev_rel" = "$rel" ]; then
  echo "$svc 같은 판(${sha:0:7})으로 다시 켰습니다"
else
  echo "$svc → ${sha:0:7} (데이터 $lvdata)"
fi

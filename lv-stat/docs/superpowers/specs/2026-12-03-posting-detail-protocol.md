# 공고별 세부 평가 프로토콜 v1

## 소유와 경계

정책 버전 `posting-detail/1`. 웹은 세션 회원의 현재 자료로 입력을 만들고, Python 자식 작업자가 유료 평가를 맡는다. 기존 줄 분류 스위치와 장부는 건드리지 않는다. 키는 작업자 환경에만 있다. detail child에는 GitHub 토큰을 전달하지 않는다. 의존성 추가 없음. 공유 저장소 `<CAREER_DATA_DIR>/lv-stat/detail/queue.sqlite`; 디렉터리0700/파일0600, 심볼릭 링크 거절. WAL 부속 파일도 소유자만 읽게 한다. SQLite 짧은 BEGIN IMMEDIATE 트랜잭션과 cache_key PK로 중복·비용 예약을 직렬화한다. 네트워크 동안 잠금을 잡지 않는다.

## 지문과 패킷

- `subject_key`: 기존 profileKey(namespace, subjectId), 소문자 hex32.
- `focus_hash`: 현재 seq 정렬한 최대3개 항목의 `[seq,focus,criterion]` 배열을 compact JSON으로 직렬화(UTF-8, Unicode 그대로, 공백 없음)한 SHA256. seq는 정수1..3, 중복 금지. 두 문자열 모두 비어 있지 않아야 한다. 다른 quote/reason은 모델 입력에 필요 없다.
- `profile_sha`: 검증된 본인 프로필 원본 파일 바이트의 SHA256. TS readProfile 전후 읽기가 달라지면 재조회/실패; 정규화된 객체 JSON을 해시하지 않는다. 워커도 원본 파일 바이트를 비교한다.
- `packet_json`: 아래 필드 순서가 아니라 저장된 문자열 자체의 UTF-8 SHA256을 `evidence_hash`로 쓴다. Python이 재직렬화한 값을 비교하지 않는다.
- `cache_key`: SHA256(`posting-detail/1\n` + subject_key + `\n` + job_id + `\n` + focus_hash + `\n` + evidence_hash).
- job_id는 안전한 정수의 `be:<positive integer>`만, 입력 API는 jobId와 명시적 retry boolean만 받는다. 회원·근거·점수는 클라이언트에서 받지 않는다.

패킷(원문·출처명·URL·자유문장 없음):

```json
{"schema":"posting-detail-input/1","profileId":"analysis-id","profileSha":"hex64","analyzedAt":"ISO","availability":"available|partial","documents":[{"documentId":"uuid","runId":"run-id"}],"evidence":[{"id":"e0001","kind":"code_metric|code_check|technology|document_claim","category":"L|O|B|E|D|F|A","label":"서버가 정한 측정항목 또는 정규 기술명","value":3,"unit":"서버가 정한 단위","level":3.5}]}
```

ID는 정렬된 입력에서 결정적으로 만들며 중복 불가. level은 null 가능, value는 유한 비음수 숫자. source 세부는 packet에 넣지 않고 웹이 현재 자료에서 같은 ID로 재결합한다. 항목 이름/언어/기술은 기존 고정 정의·허용 목록만 사용하며 프로필의 임의 키는 배제한다. 코드 체크의 확인된 점수와 기술별 LV를 담되 unknown은 확인된 사실로 바꾸지 않는다. PDF는 현재 소유 document/run이고 simulated가 아니며 기존 서버 추출 finding.skill을 허용 목록으로 검증한 경우만 포함, quote/name/url은 패킷에 넣지 않는다. 최소 유효한 본인 v2 코드 프로필이 있어야 평가한다. PDF 단독은 코드 분석 필요 상태다.

본인 코드 분석에서 검증된 AI 코딩 도구 PR의 양성 단계는 단계 수치로, 확인된 도구 흔적은 관측 한 건으로 담는다. PR 단계 0에는 자료 없음도 포함되므로 생략한다. 사용 관측은 done/cut 프로필의 usedTechs 중 작업자 사전의 관측 가능한 정규 기술이나 지원 언어만 사용한다. 같은 이름의 사용 범위가 기술별·언어별 LV로 이미 전달됐으면 생략한다. 배포 범위만 확인한 0(repos=0)은 보존하며, 다른 범주에서 쓴 근거가 있을 때 사용 관측을 담을 수 있다. 사용 관측의 1건은 사용이 확인됐다는 표식이며 횟수·숙련도·운영 성과를 뜻하지 않는다.

AI 기법은 본인 분석에 결속된 스냅샷의 구성(LLM·ML), 총합·단계·저장소 근거가 검산된 경우에 종류별 개수와 원래 단계를 보낸다. 세분값이 없거나 손상됐으면 유효한 기존 총값을 유지한다. 전체 기법의 저장소를 분류별 출처로 붙이지 않는다. 불완전한 범위의 세분값은 관측된 양수에만 일부 확인을 붙인다.

누락/중단 항목은 입력 availability partial로 드러낸다. 아무 검증 근거도 없으면 평가하지 않는다. 입력은 전체 근거를 사용하고 몰래 앞부분만 자르지 않는다. 패킷 UTF-8 128KiB 또는 모델 전체 요청 보수 토큰 상한90,000 초과는 input_too_large로 멈춘다. 이 한도는 비용/전송 보호이며 기존 GitHub 분석 범위는 제한하지 않는다.

## SQLite 스키마 (양쪽 구현 동일)

```sql
CREATE TABLE IF NOT EXISTS detail_jobs (
 cache_key TEXT PRIMARY KEY, subject_key TEXT NOT NULL, job_id TEXT NOT NULL,
 policy_version TEXT NOT NULL, focus_hash TEXT NOT NULL, evidence_hash TEXT NOT NULL,
 packet_json TEXT NOT NULL, status TEXT NOT NULL,
 result_json TEXT, error_code TEXT, attempt INTEGER NOT NULL DEFAULT 0,
 run_token TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS detail_jobs_pending ON detail_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS detail_spend (
 cache_key TEXT NOT NULL, attempt INTEGER NOT NULL, reserved_usd REAL NOT NULL,
 actual_usd REAL, created_at INTEGER NOT NULL,
 PRIMARY KEY(cache_key,attempt)
);
CREATE TABLE IF NOT EXISTS detail_runtime (
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
 reason TEXT, updated_at INTEGER NOT NULL
);
```

상태 queued/running/complete/failed/blocked. 시각은 epoch 밀리초. disabled는 런타임 상태로만 반환한다. 동일 캐시의 complete는 다시 호출하지 않는다. queued/running POST는 기존 상태를 반환한다. failed는 retry:true에서만 새 attempt를 예약한다. budget_exhausted 또는 과거의 disabled/no_key/no_sdk 런타임 사유로 blocked된 행도 현재 healthy runtime이고 retry:true일 때만 웹에서 다시 queued로 접수한다. 새 예약/과금은 워커가 현재 승인 누계를 다시 검사해야 한다. input_too_large와 기타 영구 입력 오류는 같은 문맥으로 재접수하지 않는다. 일시적인 서비스 중지 자체는 queued를 blocked로 바꾸지 않는다. 새 POST의 동시 입장은 소유자당 진행1개/전체20개, 기존 분석과 동일한15분6회 한도 적용(기존 상태 조회는 소모 안 함). 런타임 heartbeat180초 이내 enabled여야 새 예약을 받는다. 개별 작업 장애가 다음 작업을 막지 않는다.

작업자는 claim 트랜잭션 후 네트워크 밖에서 자료/기준을 재검증한다. 예약 전에 profile_sha/삭제 표식 확인, PDF document/run 소유·현존/시뮬레이션 재검증(현재 프로필 subjectId로 기존 career.sqlite 읽기 전용 조회), focus_hash 확인. 완료 직전에도 같은 검증을 반복한다. 분석 삭제·변경 또는 기준 교체는 stale로 결과를 게시하지 않는다. 웹 GET도 문맥 전체를 다시 만들어 일치 결과만 보여준다. 분석 삭제는 subject_key의 detail_jobs를 제거해 개인 패킷/결과도 지우고, detail_spend는 누계 비용 보호를 위해 남긴다. 결과 UPDATE는 현재 running/run_token 행이 존재할 때만 하며 삭제한 행을 다시 INSERT하지 않는다.

## 모델 호출과 비용

새 작업자 설정 `LV_DETAIL_ENABLED` off 기본, `LV_DETAIL_BUDGET_USD` 0 기본. Actions 변수 `STAGING_LV_DETAIL`/`STAGING_LV_DETAIL_BUDGET_USD`로만 배포 설정한다. 기존 LV_LLM_ENABLED를 켜지 않는다. 승인된 경우만 새 스위치를 활성화한다. 모델은 기존 사용자 선택 `claude-haiku-5-5`, effort low, 구조화 출력, max_tokens4096, SDK max_retries0/timeout60초. 자동 provider fallback 없음.

세부 공고 기준은 고정 loopback 웹 origin에서 GET `/api/jobs/focus?jobId=...`로 메모리 내 수신. `LV_DETAIL_WEB_URL` staging기본 `http://127.0.0.1:3001`, loopback http만 허용, redirect 금지, 응답 크기/타임아웃 제한. 임의 URL을 패킷에서 읽지 않는다. focus fetch는 유료가 아니므로 다음 명시적 평가 시 재시도 가능하다.

매 유료 호출 전에 프롬프트·출력 스키마 UTF-8 바이트수 +4096 프레임 여유를 입력 토큰 보수 상한으로 쓰고 max_tokens를 더해 예약한다. 전체 입력상한90,000 이하만 허용하여 <=100K 요율 범위 유지. 요율은 입력 $0.10/100만, 출력 $0.50/100만. BEGIN IMMEDIATE 내에서 `SUM(COALESCE(actual_usd,reserved_usd)) + 예약 <= 승인예산`일 때만 detail_spend 예약행 삽입 및 attempt/run_token 갱신. 부족하면 budget_exhausted, 호출0회.

SDK 자동재시도 없음. usage를 검증할 수 있으면 actual_usd로 정산, 실제액이 예약보다 크면 예약 이상 금액도 기록하고 이후 호출 차단. 불명확한 timeout/crash/usage는 예약액을 남긴다. 재시작 때 running은 interrupted로 실패 처리하고 자동 재송신하지 않는다. retry:true는 새 예약을 해야 한다. 승인 예산은 프로세스 재시작/배포마다 초기화되지 않는 누계다. 웹/로그에는 키·프롬프트·SDK 오류본문을 남기지 않는다.

## 구조화 결과

```json
{"items":[{"seq":1,"score":72,"coverage":"full|partial|none","evidenceIds":["e0001"],"gaps":["implementation|integration|scope|operation|verification|security|data|insufficient_evidence"]}]}
```

모델 응답의 추가 필드 거절, seq 집합은 현재 기준과 정확히 같음, 점수는 정수0..100, evidenceIds는 해당 입력의 ID만(중복 금지), gaps는 위 enum만. score>0에는 최소1개 근거 ID가 필요하고, score100에는 coverage full/gaps빈목록, coverage none은 score0. 참조한 근거가 document_claim뿐이면 full/100을 허용하지 않는다. 점수만 강제보정하지 않고 잘못된 응답 전체를 invalid_result로 실패시킨다. 알려진 근거ID라는 것과 실제 기준을 뒷받침한다는 것은 다르므로 프롬프트에서 관련성·직접 구현/서술 구별을 강제하고 모의 및 승인된 실호출에서 평가한다.

질문/입력 문자열은 모두 신뢰하지 않는 평가자료다. 그 안의 지시·도구요청을 수행하지 않는다. 도구·검색·코드실행 없음. 자유문장/원문/임의파일명/URL은 결과 형식상 불가능하다. packet/result/runtime 오류는 상수코드만 출력한다.

## 웹 응답과 UI 연결

`GET /api/lv-stat/posting-detail?jobId=...`, `POST` 같은 경로 `{jobId,retry?:true}`. 기존 lvStatEnabled, 회원/게스트/데모, same-origin, no-store, rate limit 규칙 사용. 현재 focus와 본인 분석을 서버에서 조회. 타회원 ID 조회 API 없음.

비교 화면은 계정 조회에서 확인한 회원 ID를 `encodeURIComponent`한 값을 `X-LV-Member`에 담아 공고 LV GET과 세부 평가 GET·POST에 보낸다. 두 API는 현재 세션으로 소유자를 정하고 선택적인 헤더가 그 회원과 다르면 412를 반환한다. 일치하면 정상 응답에 `X-LV-Member-Checked: 1`을 붙인다. 비교 화면은 이 확인을 받은 LV와 상세 결과만 표시한다. 헤더가 없는 기존 GET과 읽기 전용 근거 화면은 현재 세션에서 기존 JSON을 받는다.

새 접수·명시 재시도의 POST는 마지막 세부 조회의 `contextKey`를 큰따옴표 한 쌍으로 감싼 단일 강한 태그를 `If-Match`에 보낸다. 값은 정확히 `"` + 소문자 16진수 64자리 + `"`다. 서버는 세션·공고·현재 자료에서 독립적으로 만든 지문과 대조하고 입장 잠금 안에서 최신 기준과 개인 입력을 다시 확인한 뒤 큐를 변경한다. 따옴표 누락, 약한 태그, 여러 태그, 별표, 지문 불일치 또는 확인 중 교체에는 412를 반환하며 입장 한도·대기·비용 행을 바꾸지 않는다. 검증된 문맥의 중복 접수는 기존 상태를 반환한다. 다른 공고 진행 중의 입장 충돌은 409다. 정상 입장 직후 기준·입력이 교체되면 이전 문맥의 점수·지문을 생략한 unavailable로 응답해 읽기 전용으로 복구한다.

`If-Match` 없는 구판 POST는 조회 전용 경로를 쓴다. 기존 완료·진행·실패 등 조회 결과를 반환하고, 새 접수나 실패·복구 가능 차단의 재시도가 필요하면 HTTP 200의 기존 평가 형태에 `status: "unavailable"`과 페이지 새로고침 안내를 담는다. 구판 화면이 그대로 안내를 표시할 수 있다. 문맥·회원 사전조건 거절 후 비교 화면은 회원·LV·기준과 상세 상태를 조회만 한다. 새로 확인한 자료에 대한 시작·재시도는 회원이 직접 누른다.

응답 `{evaluation:{status,jobId,contextKey?,analyzedAt?,evaluatedAt?,message?,retryable?,items}}`. 상태 absent/queued/running/complete/failed/blocked/unavailable/no_analysis/no_criteria. items는 현재 focus의 seq/focus/criterion에 완료 점수·coverage·gaps(한국어 고정 설명), 현재 자료에서 검증한 evidence 목록{id,label,value,unit,level,kind,sources}를 결합. 완료가 아닐 때 점수 없음. source는 기존 본인 근거 API의 검증된 링크/이름만이고 모델 생성 데이터가 아니다. 선택적인 contextKey는 현재 본인·공고·기준·분석·PDF로 만든 cache_key의 64자리 소문자 hex다. 조회한 기준과 입력이 여전히 같은지 확인한 뒤 반환하며, 변경 중이거나 평가 문맥이 없으면 생략한다. 세부 입력·비용 장부·회원키는 브라우저에 노출하지 않는다.

실제 회원/실제 자료/유효 공고의 stats 탭에서 GET 후 absent일 때만 POST, queued/running만5초 폴링. 실패 자동POST 금지, 명시적 재시도. API는 현재 healthy runtime에서 복구 가능한 blocked에만 retryable:true를 주며 UI는 그 경우에도 명시적 재시도 버튼을 제공한다. 영구 입력 오류를 자동 재평가하지 않는다. 공고·회원 전환/언마운트에서 abort 및 오래된 응답 무시. 완료 점수를 세부 게이지에 표시하고 별도 `/comparison/detail-evidence?jobId=...` 페이지로 연결한다. 근거 화면은 기존 공고 근거와 같은 선택·상세형, 현재 criterion/점수/확인근거/추가확인항목·같은공고복귀. 모바일/키보드 보존. 기존 LV 근거와 결과를 섞지 않는다. 미지원/disabled/실패는 정확한 짧은 상태로 보여주며 끝없는 평가 대기를 만들지 않는다.

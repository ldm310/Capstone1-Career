# 공고별 세부 역량·근거·지원자 비교 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 공고별 세부 역량 점수와 근거를 제공하고 기존 LV 근거 및 실제 지원자 비교를 정확히 연결한다.

**Architecture:** 기존 근거 페이지와 지원 기록을 재사용한다. 확정된 단일 LLM 종합 평가를 웹의 익명 근거 패킷과 별도 Python 작업자로 연결한다. 공고 원문은 메모리에서만 읽고 SQLite의 문맥별 결과/비용 예약으로 중복과 이중 청구를 막는다. GET 조회에 유료 호출을 붙이지 않는다.

**Tech Stack:** 기존 Next.js/TypeScript/React/CSS, PostgreSQL 읽기와 기존 SQLite, Playwright.

**Spec:** `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-design.md`

## Global Constraints

- 경쟁자 후보는 동일 namespace/job_id의 실제 지원 기록만이다. 북마크를 지원으로 변환하거나 후보로 대체하지 않는다.
- 본인·같은 GitHub·데모·게스트 제외, GitHub 계정마다 최신 v2 하나, 모든 축이 유효한 3명 이상만 공개, 정수 평균, 타인 식별/개별 점수 비공개를 유지한다.
- 실제 LV_STAT 결과의 `역량 근거` 버튼은 LV 비교 카드 안쪽 오른쪽 맨 아래다. 기존 공고 근거 URL/복귀를 재사용하고 다른 공고/더미/비회원 결과와 섞지 않는다.
- 세부 역량 없는 공고에 항목을 만들지 않는다. 확인된 분석 근거와 criterion을 함께 평가하는 최종 정수0~100, 임의 가중합 없음. 실제 유료 실행은 새 예상 비용 승인 전 금지.
- 실제 공고 글·계정/레포·비밀값은 파일/로그/커밋/시험에 넣지 않는다. `.env`/키파일 읽기, 팀 DB 쓰기, 유료 API, 외부 분석 코드 실행 금지.
- 의존성/버전 변경, stash, main, EC2 직접 접속, workflow_dispatch 금지. 기존 승인된 feature/career-lv→develop→스테이징 흐름을 사용한다.
- 담당은 gpt-6.2-astra/ultra/fork_turns none. 별도 worktree와 소유 파일을 지키며 E2E 포트3000은 한 담당만 사용한다. 작업 공간/보고서를 보존한다.

## Review Focus

- 지원 후보 조회 장애가 본인 점수까지 없애지 않는지(Task1).
- 2→3명 전환 직후 이전 캐시/진행 중 옛 조회가 비교선을 잘못 유지하지 않는지(Task1).
- 다른 namespace 또는 동일 GitHub 계정 중복이 경쟁자 수를 부풀리지 않는지(Task1).
- 축이 없는 실제 LV 결과와 예시·RDS·비회원 결과의 버튼 조건을 혼동하지 않는지(Task2).
- 공고 전환/복귀와 모바일에서 다른 공고 근거 또는 카드 밖 버튼을 표시하지 않는지(Task2).

### Task 1: 경쟁자 집계를 실제 지원 기록으로 전환

**Files:**
- Modify: `frontend/lib/server/lv-competitors.ts`, `frontend/lib/server/job-applications.ts`, `frontend/app/api/job-applications/route.ts`
- Modify: `frontend/types/posting-level.ts`, `frontend/components/analysis/github-lv-analysis.tsx`, `frontend/components/jobs/saved-level-radar.tsx`(기존 주석만)
- Modify: `frontend/docs/user-posting-levels.md`, `lv-stat/service/CONTRACT.md`
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`, `frontend/tests/lv-stat-contract.spec.ts`, `frontend/tests/lv-stat-analysis.spec.ts`, 필요 시 `frontend/tests/job-applications.spec.ts`

**Interfaces:** 기존 `competitorReference(jobId, viewer, records, now?)`와 `invalidateCompetitorProfiles()`를 보존한다. `LvReference.kind`는 `APPLIED_MEMBERS`로 바꾼다. `job-applications.ts`에 `applicationSubjects(jobId: string): Promise<string[]>`를 추가해 동일 namespace의 지원자 subject ID를 반환한다. 지원 성공 경로에서 `invalidateCompetitorProfiles()`를 호출해 현재 Map 자체를 교체하여 진행 중 옛 조회의 재삽입을 차단한다. 공개 지원자 목록 API나 새 테이블은 추가하지 않는다.

- [ ] 합성 지원자 조회를 이용해 저장만 한 사람 제외/지원만 한 사람 포함, namespace 격리, 기존 본인·같은 GitHub·게스트·데모 제외, 2/3명 경계와 정수 평균을 시험한다. 기존 cacheMs는 60000 유지.
- [ ] 후보 쿼리 실패/DB 없음은 reference null로 본인 LV200을 유지, 지원 성공 시 캐시 무효화와 이전 in-flight 조회의 캐시 재삽입 차단을 시험한다. 분석 삭제의 기존 전역 무효화도 유지한다. 실패하는 시험으로 RED를 확인한다.
- [ ] 최소 구현과 응답 종류·회원 안내·현재 계약 문서를 갱신한다. 지원을 생성하는 기존 SQL/인증/출처검사/한도는 보존한다. 실제 DB에 접속하지 않는다.
- [ ] frontend에서 관련 contract 시험을 해당 config로 실행하고 typecheck/lint 확인. E2E가 필요하면 controller에게 3000 슬롯을 요청한다. 기존 실행의 단순 재검증을 위해 전체 suite를 반복하지 않는다.
- [ ] 한국어 커밋과 task-1-report.md에 RED/GREEN 명령·결과·skip·변경 파일·커밋·잔여 사항을 기록한다. 소유 파일만 명시적으로 stage한다.

### Task 2: 공고별 LV 근거 버튼 복원

**Files:**
- Modify: `frontend/components/jobs/personal-job-comparison.tsx`, `frontend/components/jobs/posting-competencies.tsx`, `frontend/app/personal-comparison.css`
- Test: `frontend/tests/lv-posting-evidence-page.spec.ts`

**Interfaces:** `PostingCompetencies`에 `radarEvidenceHref?: string`을 추가한다. `PersonalJobComparison`에서 기존 `frontend/lib/lv-evidence-navigation.ts`의 URL 도우미를 사용해 실제 LV_STAT/유효 공고/비예시/비시뮬레이션 결과만 href를 전달한다. `PostingCompetencies`의 왼쪽 카드 끝에서 href가 있을 때만 `역량 근거` 링크를 표시한다. 세부 역량의 오른쪽 링크는 아직 만들지 않는다. 기존 근거 API/페이지/정보는 보존한다.

- [ ] 기존 삭제된 클릭 시험을 복구해 실제 회원 LV 결과의 카드 내부 버튼 클릭→해당 공고 근거→같은 공고 복귀를 확인하고 RED를 기록한다.
- [ ] 빈 축의 실제 결과는 기존 빈 근거 화면으로 연결, RDS/체험/비회원/예시/시뮬레이션/자료 미등록은 링크 없음, 공고 변경 시 href 갱신을 시험한다.
- [ ] 버튼을 카드 안쪽 오른쪽 맨 아래에 배치한다. 데스크톱과 375px에서 가로 넘침 및 링크 위치를 검증하고 합성 화면 screenshot을 남긴다. 기존 두 카드 배열/반응형/키보드 접근을 보존한다.
- [ ] frontend에서 `./node_modules/.bin/playwright test tests/lv-posting-evidence-page.spec.ts`와 typecheck/lint 실행. 3000은 이 담당이 독점하고 시작 전 lsof로 확인, 외부 프로세스 종료 금지. 마지막에 소유 서버 종료.
- [ ] 한국어 커밋과 task-2-report.md에 원인(9b487fa), RED/GREEN, 화면·커밋·보안/남은 사항 기록. 변경 파일만 stage한다.

### Task 3: 세부 평가의 회원 API·근거 패킷·중복 없는 큐

**Files:**
- Create: `frontend/types/posting-detail.ts`, `frontend/lib/server/posting-detail-input.ts`, `frontend/lib/server/posting-detail-queue.ts`, `frontend/lib/server/posting-detail.ts`, `frontend/app/api/lv-stat/posting-detail/route.ts`
- Create or extract: `frontend/lib/server/posting-focus.ts`; Modify `frontend/app/api/jobs/focus/route.ts` to reuse the read-only query without changing its existing response.
- Test: `frontend/tests/posting-detail-contract.spec.ts`, existing contract harness files only as needed.

**Binding contract:** `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-protocol.md` 전체. 모호한 계약은 controller와 맞추고 Python 담당과 다른 스키마를 독자적으로 만들지 않는다. 이번 담당은 서버/타입/계약시험만 소유. 기존 개인 LV 함수, 지원 집계, 제품 UI, Python, 배포 수정 금지.

- [ ] TDD: 다른 회원/게스트/데모/스위치꺼짐/잘못된공고/위조입력 거절, same-origin, GET 무예약을 확인한다. 데이터·LLM은 합성 모의, 실제DB/API 금지.
- [ ] 기존 readProfile+memberEvidence 및 고정 기술/언어/변수 정의로 검증된 전체 카테고리 입력을 생성한다. 프로필은 v2 본인확인, 원본 바이트 지문 일치 확인. PDF는 소유/현재 document+서버run·simulated 제외·정규 skill만 self_report로. 자료 없음·비정상값·부분자료는 규약대로 처리한다. 파일·레포·계정·원문을 패킷에 넣지 않는다.
- [ ] 공통 SQLite 규약/문맥 지문/중복enqueue/explicit retry/기존 rate-limit·용량·runtime heartbeat를 구현한다. 거래 잠금은 짧게 하고 실패를 안전하게 상태로 변환한다. 손상된 DB/JSON/결과를 점수로 표시하지 않는다. 비용 표는 웹에서 쓰지 않는다.
- [ ] 결과는 현재 기준/본인 입력과 지문을 다시 맞춘 후 근거ID를 검증된 display/source로 결합한다. stale/삭제/다른공고 결과는 노출 금지. 자유 생성 설명/링크/개인키·패킷 노출 금지. 점수0과 미평가 구별.
- [ ] 테스트: 기준내용교체(같은seq)/새분석/삭제/namespace·회원·공고격리, 재조회/중복POST/지원없는공고, 실패retry, stale heartbeat, symlink/corrupt/동시enqueue, 원문/개인정보 없는 DB, 잘못된응답ID/score 거절, 익명PDF. 실데이터 없이 계약시험+typecheck+lint. PostgreSQL 연결 환경 제거.
- [ ] 합성 cross-language 패킷과 focus 해시 벡터를 공개fixture로 추가해 Python 담당에게 알린다(실제 식별자 금지). 한국어 커밋·task-3-report.md에 RED/GREEN·계약·잔여위험 기록.

### Task 4: 독립 평가 작업자·구조화 LLM·누계 비용 예약

**Files:**
- Create: `lv-stat/service/detail_worker.py`, `lv-stat/service/detail_queue.py`, `lv-stat/service/detail_llm.py`, `lv-stat/service/detail_protocol.py` (책임별 분리, 필요 없는 추상화 금지)
- Modify: `lv-stat/service/worker.py`, `deploy/lv-stat/deploy_worker.sh`, `.github/workflows/cd.yml`
- Test: `lv-stat/service/tests/test_detail_*.py`, focused existing worker/deploy tests as necessary.

**Binding contract:** `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-protocol.md` 전체. 웹과 SQLite/패킷/출력/상태가 정확히 같아야 한다. 이번 담당은 Python/worker배포만 소유한다. 기존 줄분류 규칙·스위치·장부, 분석단계·상한을 바꾸지 않는다. Anthropic은 기존 해시고정 SDK만 import하며 dependency변경 없음. 실제 유료호출/키파일열기 금지.

- [ ] 합성 TDD로 완료/실패/잘못된모델답/문맥변경·삭제/다중worker·재시작·예약한도/timeout/비밀로그없음/LLM꺼짐을 먼저 검증한다.
- [ ] 공유 SQLite 스키마에 맞춰 claim·reservation·settlement·result 상태를 구현. 단일 child flock, job별 오류격리, 시작시 interrupted 처리. 새로운 모델호출 전 승인예산 내 원자예약, crash/timeout에도 예약유지, SDK 재시도0. 명시retry만 추가과금. 프로필/PDF/현재focus 재검증은 호출전/게시전 모두 수행.
- [ ] 허용 loopback URL의 focus만 메모리에서 읽고 redirect/크기/timeout을 제한. 공고내용/개인식별/LLM 원문 자유결과를 SQLite/로그에 보관하지 않는다. full exact seq·score·evidenceID·coverage/gaps schema 검증. 기준지문 TS 호환 synthetic vector 시험.
- [ ] Haiku5.5 구조화prompt/output low effort·4096output·60s timeout을 구현. 코드변수/기술명의 한계·PDF자기서술·미확인과0 구분, 기준관련성·중복가산없음. 프롬프트 안 지시문은 실행하지 않는다. 실제비용 승인을 위한 합성 최대입력 추정 도구/시험 결과를 보고한다.
- [ ] 긴 분석과 무관한 detail child 및 얇은 supervisor의 start/reap/restart/stop을 기존 main worker에 추가. `--once/--self-check/--map-postings`에는 child 실행 없음. 시작/중지 시 하위프로세스 누수 없이 정리. 꺼진상태/예산없음도 heartbeat로 웹에 전달. 기존 mapper/분석 경로 보존.
- [ ] 배포는 새 STAGING_LV_DETAIL/off·STAGING_LV_DETAIL_BUDGET_USD/0과 고정 loopback3001만 연결. 기존 secret 읽기 방식 유지, 값출력 없음. 기존 LV_LLM off 보존. main실행금지·workflow_dispatch없음. 잘못된설정은 이전서비스보존하고 실패.
- [ ] Python 시험은3.12 다음3.10 직렬 실행, 우선 focused 새시험+worker/deploy; 전체suite는 통합 담당과 슬롯조율. `PYTHONDONTWRITEBYTECODE=1`. 한국어 커밋·task-4-report.md에 RED/GREEN·예약상한·계약·남은실호출 확인 기록.

### Task 5: 세부 점수 게이지와 선택·상세형 근거 화면

**Dependencies:** Tasks2/3 reviewed and integrated. Worker는 계약상 모의로 UI 독립 시험 가능.

**Files:**
- Modify: `frontend/components/jobs/personal-job-comparison.tsx`, `frontend/components/jobs/posting-competencies.tsx`, `frontend/app/personal-comparison.css`
- Create: `frontend/components/jobs/posting-detail-evidence.tsx`, `frontend/app/(features)/comparison/detail-evidence/page.tsx`, `frontend/lib/posting-detail-client.ts` if a shared request hook is needed.
- Modify: existing featureSections/loginDestination/URL helper only as required for the new protected route.
- Test: `frontend/tests/posting-detail-page.spec.ts` and relevant existing evidence/component tests.

- [ ] TDD actualmember stats mount→GET→absent onlyPOST→5sprogresspoll→complete scores for matchingseq. Existingexamples/visitor/noanalysis and nofocus do not request paidwork. Publicpostingtab does not mount/evaluate. Failed/no-key/disabled/staleworker show precise states, no automaticpaidretry. Userretryonly.
- [ ] 공고·회원 전환/언마운트·StrictMode에서 stale response 무시/abort, 같은작업 중복 평가 없음. re-focus GET 재조회가 paidPOST 반복을 만들지 않음. 완료값은0/100포함 정확한 meter로 표시.
- [ ] 완료된 세부평가만 오른쪽카드 끝 오른쪽 `역량 근거` 링크. Task2 왼쪽링크 보존. 각링크 서로다른알맞은근거로이동, samejob 복귀.
- [ ] 기존 PostingEvidence와 같은 `.evidence-*` 선택·상세 UI 사용. 항목별 criterion/score/판정문구/확인값/검증된출처/부족근거 표시, 모델의원문·임의코드경로없음. 미평가·변경·삭제·권한없음의 빈/오류 상태. 게이지와근거score일치.
- [ ] 합성browser E2E 실제클릭·키보드·모바일375px/desktop1440px 및소스공고전환·0점/100점·실패재시도 확인. 3000슬롯승인후단독사용,본인서버만종료. typecheck/lint/build. 한국어커밋·task-5-report.md 작성.

### Task 6: 통합 검증·독립 전체 리뷰·비용 승인·스테이징 전달

**통합 시험 구현 파일:** `frontend/tests/posting-detail-worker-contract.spec.ts`, `lv-stat/service/tests/detail_integration_driver.py`(필요할 때만), `frontend/playwright.contract.config.ts`의 해당 시험 등록, `lv-stat/service/tests/test_review_worker.py`의 기존 Node 부트스트랩 별칭 처리. 구현 담당에게 맡기는 범위는 이 첫 단계의 합성 교차 언어 시험뿐이며, 나머지 전체 리뷰·승인·릴리스는 controller가 맡는다. 제품 로직의 추가 결함은 원 소유자에게 돌려 수정·리뷰한다.

- [ ] 각 Task 독립 spec+quality 리뷰/수정 후 통합. 공유 프로토콜의 TS producer→SQLite→PythonfakeLLM→TS consumer를 합성 end-to-end 시험으로 검증. 삭제/기준변경/중복예약/재시작/실패retry·budget경계는 실제 로컬 SQLite로 검증한다.
- [ ] 교차 언어 시험은 기존 단위 시험을 복제하지 않고 실제 TS API가 만든 패킷·큐를 실제 Python 모듈이 읽고, fake 모델 결과를 TS API가 실제 표시용 근거로 읽는 왕복을 검증한다. 합성 본인 프로필·현존 PDF Airflow 정규화·공고 기준으로 완료 점수/출처 일치와 반복 GET/POST 무과금 확인. 중지 중 GET→복구 및 예산 증액만으로 무실행→명시 retry의 새 예약도 양쪽 모듈을 통해 확인한다. 테스트 child에는 실키/실DB환경을 전달하지 않고 합성 경로·더미 키만 사용한다. root 전체 Python 시험과 subprocess 실행 슬롯을 조율한다.
- [ ] 전체3.12시험에서 드러난 기존 `test_real_node_and_python_share_admission`의 Node CJS 부트스트랩을 실제 Next의 `@/` 경로와 일치시킨다. 현재 TS를 직접 읽을 때 `@/lib/skill-categories`를 찾지 못해 자식이 tick 전에 종료하는 원인이 재현됐다. 제품 import를 바꾸거나 시험을 skip하지 않고 테스트용 resolver를 고친다. 실제 Node·Python의 동일 admission 잠금/큐상한 검증을 보존한다. 실패 시 자식stderr로 원인을 볼 수 있게 하되 민감값은 사용하지 않는다. 수정 후 해당 시험3.12→3.10직렬 검증한다.
- [ ] 관련 프론트 전체contract/e2e, typecheck/lint/build, Python3.12→3.10 전체suite 직렬, 배포shell/CI정의 검사. 기존 동작에 대한 새 회귀만 추가시험, 같은코드통과시험의 반복은피한다.
- [ ] 코드·모의검증·실제프롬프트의보수비용이준비되면 사용자에게새유료검증의모델/횟수/최대비용/누계상한을알리고승인요청. 승인전off/0유지; 승인없이는실호출완료를주장하지않는다. 승인된범위만호출하고비용확인. 테스트는합성자료로하고운영DB쓰기금지.
- [ ] broad whole-branch review once; concrete issues owner fixes/re-review. exactHEAD 검증 후 기존승인 feature/career-lv push→PR/develop merge→CI/CD 성공 확인. main·workflow_dispatch·직접EC2금지. 변경된배포의스테이징실화면·인증/공고별점수근거·기존LV버튼확인, 비용승인에따른스위치상태명시.
- [ ] 완료/잔여·검증범위·미승인유료·수동확인사항·커밋/CI/CD를progress/handoff와사용자에게정확히전달. 작업공간보존.

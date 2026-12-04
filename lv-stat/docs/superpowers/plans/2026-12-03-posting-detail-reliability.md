# 공고별 세부 평가 누락·복구 수정 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 검증된 분석 근거의 전달 누락과 평가 조회·접수 복구 결함을 수정하고 완료된 0점과 미평가를 분명히 구분한다.

**Architecture:** 기존 점수 산식·단일 LLM 평가·비용 예약은 유지한다. 검증된 기존 근거를 익명 패킷으로 전달하고, 현재 평가 문맥의 불투명 지문을 UI에 제공한다. 조회 복구와 성공한 접수를 구분해 같은 문맥의 중복 과금을 막는다.

**Tech Stack:** 기존 Next.js/React/TypeScript, SQLite, Python, Playwright.

**Spec:** `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-design.md`, `2026-12-03-posting-detail-protocol.md`. 이번 요청은 기존 계약의 결함 수정이다. 새로운 채점 정책이나 임의의 가중치·최소 점수를 추가하지 않는다.

## Global Constraints

- 최종 정수 0~100과 현재 공고 criterion의 단일 종합 평가를 유지한다. 0/none은 제공 근거에서 직접 뒷받침하지 못한 평가 결과다. 누락·실패를 숫자 0으로 바꾸지 않는다.
- 세부 기준이 없는 공고에는 항목을 만들지 않는다. 팀 DB는 읽기 전용이다. 기존 범주·변수 임계치·지원자 비교·분석 범위를 바꾸지 않는다.
- 실제 공고 글·회사·제목·링크, 개인 계정·레포·키·환경파일을 파일/로그/커밋에 넣지 않는다. 원문은 메모리에서만 읽는다. 시험은 합성 자료다.
- 모델에 새 원문 코드나 PDF 원문을 보내지 않는다. 기존 검증된 정규 측정값·사용 관측만 추가하며 기술 사용을 구현 깊이나 기술별 LV로 대체하지 않는다.
- GET은 유료 작업을 만들지 않는다. 완료/실패/예산 차단의 자동 유료 재호출은 금지한다. 기존 누계 $1·검증 최대 5회/$0.06 승인과 예약 상한을 유지한다. 이번 전수 검사는 공개 GET과 합성 시험이며 전 공고 유료 평가가 아니다.
- 의존성·버전 변경, main, stash, EC2 직접 접속, workflow_dispatch 금지. 승인된 feature/career-lv→develop→스테이징 흐름을 따른다.
- 담당은 gpt-6.2-astra/ultra/fork_turns none. 분리된 작업 공간으로 병렬 실행하고 보고서를 보존한다. Python 3.12→3.10 순차, E2E 3000 독점·기존 프로세스 보존.

## Review Focus

- 모름·null·미확인 AI PR 0이 확인된 부정 근거로 변하는지(Task 1).
- 기술 사용과 기존 기술별 수준이 같은 사실을 중복 가산하거나 출처를 지어내는지(Task 1).
- PDF만 변경되거나 정책/근거가 변경돼도 새 문맥을 이전 방문으로 처리하는지(Task 1, 2).
- 접수 409/일시 장애 복구가 중복 유료 요청이나 영구 미평가로 이어지는지(Task 2).
- 다른 회원/공고/체험 전환 및 완료 0점에서 잘못된 점수·근거·POST가 생기는지(Task 2).

### Task 1: 검증된 근거 전달과 문맥 식별 보완

**Files:** `frontend/lib/server/posting-detail-input.ts`, `frontend/lib/server/posting-detail.ts`, `frontend/types/posting-detail.ts`, `frontend/tests/posting-detail-contract.spec.ts`, `frontend/lib/server/lv-evidence.ts`의 기존 기법 검산기, `frontend/lib/lv-stat/posting-evidence-labels.ts`의 공식 사전 범주 매핑, 필요 시 기존 계약 fixture 및 `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-protocol.md`.

**Interfaces:** `PostingDetailEvaluation.contextKey?: string`은 현재 `detailContext.cacheKey`의 64자리 소문자 hex이다. 현재 입력과 기준을 검증한 응답에서만 제공하고 변경 중 응답에는 오래된 지문을 달지 않는다. Python 저장 스키마와 정책판은 유지한다. 입력 변화는 기존 packet hash로 캐시를 무효화한다.

- [ ] 합성 프로필로 RED: AI 도구의 검증된 양성 PR 단계/흔적, 정규 usedTechs의 사용 관측, 검산된 LLM/ML 기법별 수치가 모델 evidence에 반영된다. 미확인/손상/허용 목록 밖 자료는 제외한다. 기존 총값과 의미가 중복되지 않으며 0/null 구분·일부 확인·개인정보 제거를 검증한다.
- [ ] 기존 memberEvidence와 생산자 계약을 재사용해 최소한으로 전달한다. 고정 라벨·원래 단위·검증된 출처만 사용하고 새 원문·추정 LV·규칙을 만들지 않는다. 단순 기술 사용은 사용 관측이라고 명시한다.
- [ ] RED 후 contextKey를 정상 문맥 응답에 추가한다. 같은 문맥은 동일, 개인/PDF/기준 변화는 다름, 기준/입력 읽기 경합에는 오래된 지문을 노출하지 않는 시험을 추가한다. GET에는 예약·유료 부작용이 없어야 한다.
- [ ] 관련 contract 시험과 typecheck/lint를 실행하고 기존 개인정보·중복예약·예산·부분자료 회귀를 검증한다. Python 변경이 필요하면 먼저 controller에게 알린다.
- [ ] 한국어 커밋, task-1-report.md에 RED/GREEN·정확한 명령·파일·커밋·남은 사항을 기록한다.

### Task 2: 세부 평가 상태·접수 복구와 0점 설명

**Files:** `frontend/lib/posting-detail-client.ts`, `frontend/components/jobs/personal-job-comparison.tsx`, `frontend/components/jobs/posting-competencies.tsx`, `frontend/components/jobs/posting-detail-evidence.tsx`, 관련 CSS와 `frontend/tests/posting-detail-page.spec.ts`, 필요 시 기존 관련 UI 시험.

**Interfaces:** Task 1의 선택적 `contextKey`로 문맥을 구분한다. 이전 서버/fixture가 필드를 생략하면 기존 공고/회원/분석시각/기준 키를 사용한다. 현재 자료·신원 검증과 근거 화면 GET-only를 유지한다.

- [ ] RED: 기준 API 503 또는 형식 오류에 카드의 재조회 경로가 있고 복구 후 실제 기준/결과를 표시한다. LV 조회 장애에는 세부 카드에서 원인·복구 경로를 보여주되 실제 분석 자격 확인을 건너뛰지 않는다.
- [ ] RED: absent→POST409/용량503의 접수 거절은 성공 방문으로 기록하지 않는다. 명시적 다시 확인 뒤 GET이 absent면 정상 접수까지 한 번에 이어진다. 이미 접수된 queued/running/complete/failed는 자동 재접수하지 않고, failed·budget은 기존 명시적 retry만 따른다. 불확실한 POST 실패의 성공 여부는 GET으로 먼저 확인한다.
- [ ] RED: 동일 분석시각에 다른 contextKey가 오면 새 문맥의 최초 접수를 허용한다. 동일 문맥 재렌더/창 복귀에는 중복 접수하지 않는다. 기준·회원 변경은 이전 응답/타이머/점수를 폐기한다.
- [ ] RED: unavailable/자료변경/진행 중 조회 오류에서 카드의 비과금 재조회가 가능하고 정상 상태로 복구된다. 근거 페이지의 terminal 조회 오류도 해당 페이지를 나가지 않고 다시 확인할 수 있다. 무한 자동 유료 재시도를 추가하지 않는다.
- [ ] 숫자 0과 함께 짧은 `분석 자료에서 해당 기준의 근거를 확인하지 못했어요.` 설명을 표시한다. 점수는 바꾸지 않는다. 양수·미평가·기준 없음에는 이 설명을 붙이지 않는다. 기존 오른쪽 아래 근거 링크와 모바일 배치를 유지한다.
- [ ] 관련 UI 시험·typecheck/lint, 375/1440px·접근성·게스트/체험·회원전환·GET-only 근거 화면 회귀를 검증한다. 기존 패키지와 mock 경계 사용, 실제 유료 요청 없음.
- [ ] 한국어 커밋, task-2-report.md에 RED/GREEN·화면·명령·커밋·남은 사항을 기록한다.

### Task 3: 전수 기준 검사·통합 검증·CI와 스테이징

**Files:** 필요 시 실제 실패에 대한 최소 회귀시험, 로컬 SDD 보고서. 제품 변경은 재현된 결함에 한정한다.

- [ ] 공개 목록을 끝까지 조회하고 모든 현재 노출 공고의 focus 구조·순번·길이·해시·빈 기준을 검증한다. 원문은 저장하지 않으며 ID/집계/오류코드만 기록한다. 공고 변동/조회 실패는 별도로 보고한다.
- [ ] 두 작업의 독립 리뷰와 통합 후 회원 API 계약·UI·빌드·타입·린트, Python 3.12/3.10 직렬·교차언어 시험을 실행한다. 확인된 실패는 수정 후 다시 검증한다.
- [ ] 전체 변경 독립 리뷰와 보안 diff 검사. 통과 후 feature/career-lv에 push, PR CI 성공 후 develop 병합, 자동 CI/CD 확인. main/workflow_dispatch/EC2 직접 조작 없음.
- [ ] 실제 공개 전수 기준 재조회와 배포 자산의 합성 시나리오 smoke를 구분해서 기록한다. 실회원 점수/유료 모델/비용 확인이 불가능하면 그 범위를 완료라고 주장하지 않는다. 사진 공고의 0점 이유는 확인 가능한 실제 근거 수준까지만 설명한다.

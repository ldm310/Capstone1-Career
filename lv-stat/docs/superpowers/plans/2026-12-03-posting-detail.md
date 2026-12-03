# 공고별 세부 역량·근거·지원자 비교 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 공고별 세부 역량 점수와 근거를 제공하고 기존 LV 근거 및 실제 지원자 비교를 정확히 연결한다.

**Architecture:** 기존 근거 페이지와 지원 기록을 재사용한다. 먼저 점수 정책과 무관한 지원자 집계·LV 근거 복원을 병렬 구현한다. 세부 점수의 산정 방식은 사용자 답을 반영해 이 계획에 독립 단계로 추가한다. GET 조회에 유료 호출을 직접 붙이지 않는다.

**Tech Stack:** 기존 Next.js/TypeScript/React/CSS, PostgreSQL 읽기와 기존 SQLite, Playwright.

**Spec:** `lv-stat/docs/superpowers/specs/2026-12-03-posting-detail-design.md`

## Global Constraints

- 경쟁자 후보는 동일 namespace/job_id의 실제 지원 기록만이다. 북마크를 지원으로 변환하거나 후보로 대체하지 않는다.
- 본인·같은 GitHub·데모·게스트 제외, GitHub 계정마다 최신 v2 하나, 모든 축이 유효한 3명 이상만 공개, 정수 평균, 타인 식별/개별 점수 비공개를 유지한다.
- 실제 LV_STAT 결과의 `역량 근거` 버튼은 LV 비교 카드 안쪽 오른쪽 맨 아래다. 기존 공고 근거 URL/복귀를 재사용하고 다른 공고/더미/비회원 결과와 섞지 않는다.
- 세부 역량 없는 공고에 항목을 만들지 않는다. 세부 점수 정책 및 유료 실행은 확정·승인 전 임의 적용하지 않는다.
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

# 개인 분석과 공고별 역량 근거 분리 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 분석 완료의 전체 개인 근거와 선택 공고의 점수 근거를 각각 정확한 위치에서 제공한다.
**Architecture:** 개인 근거 컴포넌트/API를 재사용하고 별도 분석 경로에 연결한다. 기존 공고 경로에는 공유 점수 선택 로직으로 설명을 만든 회원 전용 API와 선택·상세형 화면을 연결한다.
**Tech Stack:** 기존 Next.js/React/TypeScript/Playwright, 추가 의존성 없음.
**Spec:** `lv-stat/docs/superpowers/specs/2026-11-30-evidence-context-design.md`

## Global Constraints

- 점수 규칙·임계치·매핑 정책을 변경하지 않는다. Python 작업자 변경 없음.
- 공고 원문/회사/제목/링크, 실제 계정·저장소 이름, 비밀값은 파일·로그·커밋·시험에 저장하지 않는다. 시험은 합성 자료만 사용한다.
- .env/키/금지 보관 폴더를 읽거나 복사하지 않는다. 팀 DB는 읽기 전용, EC2 접속 금지.
- 새 유료 API 호출 없음. STAGING_LV_LLM=off 유지. 받은 분석 대상 코드는 실행하지 않는다.
- 의존성 설치/변경 없음. 프런트 명령은 해당 frontend에서 실행하고 Playwright는 3000번 포트 소유권을 확인한다.
- 새 담당은 gpt-6.2-astra/ultra/fork_turns:none. 독립 파일 소유권과 worktree로 병렬화한다.
- commit/push/develop PR·병합/스테이징 배포는 기존 사용자 승인 범위. main/workflow_dispatch 금지.
- 기존 완료 작업은 다시 하지 않고 새 변경에 필요한 검증만 수행한다. 로컬 장부/보고서/worktree를 보존한다.

## Review Focus

- 다중 카테고리 문장에서 전체 행 점수를 축 점수로 잘못 설명하는 경우: Task1 실제 scoring/API 동치 시험.
- 중복/변경 원문·여러 모집 단위가 다른 요구사항으로 조인되는 경우: Task1 공개 원문 해시/접근 시험.
- 이전 회원/공고 응답이 화면에 늦게 덮어쓰는 경우: Task3 지연 응답·focus/세션 전환 시험.
- 기능 off 빌드가 새 페이지를 영구404로 만드는 경우: Task4 production OFF build→ON/OFF runtime 시험.
- LV0·분석 없음·새 분석 진행 중이 기존 완료 결과의 개인 근거를 숨기거나 공고 근거로 섞는 경우: Task2 완료 카드/전체7탭, Task3 공고 빈 상태 시험.

### Task 1: 공고별 점수 설명 API와 공유 선택 근거

**Files:**
- Create `frontend/types/lv-posting-evidence.ts`, `frontend/lib/server/lv-posting-evidence.ts`, `frontend/app/api/lv-stat/posting-evidence/route.ts`.
- Modify `frontend/lib/lv-stat/lines.ts`, `frontend/lib/server/backend-jobs.ts` (공개 상세 로더 최소 추출), 필요시 `frontend/lib/lv-stat/posting-evidence-labels.ts` 신규.
- Tests `frontend/tests/lv-posting-evidence-contract.spec.ts`, 기존 `lv-stat-lines-contract.spec.ts`, `backend-jobs.spec.ts`, `playwright.contract.config.ts` 등록.

**Interfaces:**
- Consumes `readProfile(profileNamespace(), authenticatedSubject)`, `postingLines(jobId)`, existing `lineRow`, `postingAxes`.
- Produces spec의 `LvPostingEvidence*` DTO와 GET `/api/lv-stat/posting-evidence?jobId=be:N`.
- 첫 커밋은 DTO만 만들어 부모에게 보내 Task3가 공유하도록 한다. 실제 계산·endpoint 구현은 이어 수행한다.
- shared trace의 내부 이름은 구현 담당이 정하되 기존 `categoryValue`의 모든 공개 계산이 같은 선택 결과를 사용하도록 한다.
- `backendJob` 공개 여부 검사와 한 번의 raw fetch를 재사용하는 helper를 추출한다. 기존 호출의 반환/메타데이터 처리와 숨김/종료 기준 보존. raw 응답 ID와 요청 ID도 일치해야 한다.

- [ ] spec의 DTO와 상태코드/비공개 데이터 제외를 확정하고 type-only 커밋.
- [ ] RED: 모든 C4 우선순위와 W1–W6, v1, 0/null, 동점, 하위 최고, 다중축, 중복/소수 반올림이 실제 lineRow/postingAxes와 같음을 시험. endpoint는 두 회원/두 공고, off/401/403/400/404/502, 공개 원문 필수·우대 중복/NFC/변경·다중단위/타 공고 거부를 시험.
- [ ] 최소 구현. numeric unknown 제외는 UI만이 아니라 DTO에서 적용. raw profile/unknown 진단/계정/임의 profile 키를 노출하지 않는다. 원문/오류 메시지 로그 금지.
- [ ] GREEN: `npm run test:api-contract -- lv-posting-evidence-contract.spec.ts lv-stat-lines-contract.spec.ts backend-jobs.spec.ts` 및 `npm run typecheck`, 변경 파일 ESLint/Prettier 확인. Python/브라우저 서버 시험을 임의로 시작하지 않는다.
- [ ] 자체 리뷰·한국어 커밋·task-1-report.md에 RED/GREEN/변경/위험을 기록.

### Task 2: 개인 근거를 자료 분석 완료 결과에 연결

**Files:**
- Create `frontend/app/(features)/analysis/evidence/page.tsx`.
- Modify `frontend/components/analysis/github-lv-analysis.tsx`, `frontend/app/analysis.css`, `frontend/lib/feature-sections.ts`, `frontend/components/layout/feature-shell.tsx`, `frontend/lib/login-destination.ts`, `frontend/lib/lv-evidence-navigation.ts`.
- Tests `frontend/tests/lv-stat-analysis.spec.ts`, `frontend/tests/lv-evidence-page.spec.ts`, `frontend/tests/helpers/member-evidence-harness.ts`, 기존 로그인 복귀 시험의 필요 부분.

**Interfaces:**
- `/analysis/evidence`는 기존 `MemberEvidence`와 `/api/lv-stat/evidence` 사용, force-dynamic, flag→auth 순서 보존.
- 기존 `evidenceHref(job)`·`comparisonHref(job)`는 공고용으로 유지. 개인 주소 상수/함수 필요하면 `analysisEvidenceHref`를 export한다.
- featureSections에 개인 경로 추가, 기존 evidence 항목은 공고 제목 `공고별 역량 근거`/설명으로 변경. Shell은 개인은 `분석 결과로`→`/analysis`, 공고는 같은 공고 비교로 복귀. posting page 본문은 Task3 소유.
- 기존 개인 전용 테스트는 새 경로로 옮긴다. 레이더 버튼의 기존 URL은 그대로이며 Task3가 새 화면의 연결을 검증한다.

- [ ] RED: 완료 카드 하단 링크, 미분석/진행만/401/off 숨김, 기존 완료본 유지, 클릭 개인 경로/분석 복귀, 전체7탭/0/언어/키보드/focus 회귀.
- [ ] 최소 구현. 회원/공고의 불필요한 쿼리를 개인 API에 넘기지 않는다. 로그인 복귀 허용 목록에 안전한 개인 경로를 추가한다.
- [ ] GREEN: `npx playwright test tests/lv-evidence-page.spec.ts tests/lv-stat-analysis.spec.ts` (브라우저 슬롯 소유권 부모와 조율), 타입/변경 ESLint·Prettier. 1440/390/320px 합성 화면 캡처로 오른쪽 버튼/넘침 검증.
- [ ] 자체 리뷰·커밋·task-2-report.md.

### Task 3: 공고 근거 선택·상세형 화면

**Files:**
- Modify `frontend/app/(features)/comparison/evidence/page.tsx`.
- Create `frontend/components/jobs/posting-evidence.tsx`, `frontend/app/posting-evidence.css`, `frontend/tests/lv-posting-evidence-page.spec.ts`, 필요시 `frontend/tests/helpers/posting-evidence-harness.ts`.
- 기존 개인 근거 CSS는 읽기/재사용, 변경 필요는 부모에게 알린다. 공유 shell/navigation은 Task2 소유.

**Interfaces:**
- Task1 type-only DTO를 공유한다. GET `/api/lv-stat/posting-evidence?jobId=<id>`.
- 서버 페이지는 force-dynamic/flag→auth, job 없는 주소만 개인 페이지로 redirect. malformed/중복 job은 안내로 처리하고 임의 다른 공고를 고르지 않는다. 로그인 복귀에는 기존 evidenceHref 정규화를 쓴다.
- 실제 레이더 버튼 URL과 표시 조건은 유지한다. shell의 두 경로/복귀 처리는 Task2 계약을 따른다.

- [ ] RED: 두 공고의 다른 축/원문/점수, 다중축 lineScore 구분, 0, unknown 진단 비노출, no_profile/not_mapped/no_scores/원문부재/401·403·404·502/재시도, 늦은 이전 응답·focus/세션변경, 키보드·모바일 시험.
- [ ] 기존 개인 화면과 같은 단순 탭·목록/상세 배치로 구현. 원문은 React text로 렌더, 공고별 반영값과 평균 계산 명시, 입력 후보/선택값을 실제 DTO대로 설명. 내 전체 역량 근거 링크 제공.
- [ ] GREEN: 새 browser suite와 관련 레이더 시험, 타입/변경 ESLint·Prettier. 부모에게 슬롯을 받은 후 3000번 사용. 1440/390/320px 캡처 및 axe.
- [ ] 자체 리뷰·커밋·task-3-report.md. 실제 API와의 연결 검증은 Task4에서 별도로 보완.

### Task 4: 통합 검증·검토·스테이징 반영

**Files:** 필요시 `frontend/tests/lv-posting-evidence-integration.spec.ts`, `frontend/tests/lv-evidence-runtime.smoke.mjs` 확장, 합성 통합 harness. 로컬 보고서는 SDD workspace.

**Interfaces:** 승인된 Task1–3 커밋을 integration worktree에 합친다. 제품 수정이 필요하면 원 담당에게 돌려 리뷰한다.

- [ ] 각 Task 독립 리뷰를 통과시키고 ledger complete 기록. 합성 실제 profile+records+public detail→API→UI와 /my-levels 점수 동치 확인.
- [ ] 두 경로 모두 실제 production OFF build→ON/OFF runtime 접근/로그인 회귀. 전체 프런트 계약, 변경 UI·분석·레이더 회귀, 타입·lint/format 수행. Python 변경 없으면 기존 완료 Python 전체 시험을 다시 돌리지 않는다.
- [ ] 전체 diff 최종 리뷰와 필요한 한 번의 수정 wave/집중 재리뷰. 사용자 데이터/비밀값 공개 diff 검사.
- [ ] feature push→develop PR→정확한HEAD CI→병합→스테이징 웹 CD. main/workflow_dispatch/EC2/유료 작업 없음. LLMoff 확인.
- [ ] 배포 경로/익명 접근 확인 및 가능한 실제 화면 확인. 도구 제한은 미확인으로 명시하고 통과했다고 꾸미지 않는다. 장부·인계·release-validation 최종 기록과 사용자 결과 안내.

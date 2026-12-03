# 분석 진행 세로 단계형 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 승인된 세로 단계형 UI에서 실제 GitHub 분석 단계와 처리량·호출 한도 대기를 명확하게 보여 준다.

**Architecture:** 기존 분석 훅이 이미 판정한 작업/접수/결과 상태를 표시용 입력으로 전달한다. 순수 표시 모델과 전용 컴포넌트가 여섯 단계를 그리며, 기존 진행 페이지에 통합한다. 작업자/API/점수 로직은 변경하지 않는다.

**Tech Stack:** 기존 Next.js, React, TypeScript, CSS, Playwright.

**Spec:** `lv-stat/docs/superpowers/specs/2026-12-03-analysis-progress-design.md`

## Global Constraints

- 여섯 표시 라벨은 `레포 찾기`, `코드 받기`, `기여 코드 확인`, `역량 규칙 적용`, `기본 LV 계산`, `기술별 LV 계산` 순서다.
- 호출 한도 대기는 해당 단계의 하위 한 줄이며 고정 단계가 아니다. 분모가 없으면 무정량 표시하고 수치·전체 퍼센트·예상 시간을 만들지 않는다.
- 현재 단계 이전만 완료다. 접수 확인·queued·재개 대기·누락/잘못된 상태는 과거 건수로 완료를 추측하지 않는다.
- GitHub 진행 화면은 시안처럼 단계/게이지/상태만 보인다. 시안 제목·큰 스피너·큰 진행 제목·부가 설명을 제외하고 접근성 제목과 오류 안내는 유지한다.
- PDF와 결과·인증·등록/삭제/수정·조회 정책은 보존한다. API 필드와 Python 실행 코드를 추가/변경하지 않는다.
- 비밀값·실제 공고 글·계정/레포 이름 금지, 합성 시험만 사용한다. `.env`/키파일 읽기 금지, 유료 API/팀 DB 쓰기/외부 코드 실행 금지.
- 새 의존성과 버전 변경 금지. 프론트 명령은 해당 작업 공간의 frontend에서 실행한다. E2E는 3000번 포트이며 다른 프로세스를 종료하지 않는다.
- 모든 담당은 gpt-6.2-astra, ultra, fork_turns none. 보고/작업 공간은 인계용으로 보존한다.

## Review Focus

- 한도 대기 상태로 첫 GET/새로고침: null과 건수 쌍으로 올바른 단계와 막대 복원, 누락 값은 추측 금지(Task1).
- queued 재개에 남은 옛 stage/progress 및 새 요청 접수: 이전 완료/대기를 새 작업에 표시하지 않음(Task1).
- 구판 done+phase2 running, 결과 불일치 확인: 전부 완료로 오표시하지 않고 기존 조회/오류 동작 유지(Task1).
- 0/0·음수·소수·분모 초과·unsafe integer: 잘못된 CSS/ARIA 수치 없이 무정량, 정상 0/N은 정량0(Task1).
- 좁은 화면·모션 감소·PDF 병행: 글 잘림/가로 넘침/접근성 회귀 없이 GitHub 진행과 PDF 상태 구별(Task1).

---

### Task 1: 세로 단계형 진행 표시 구현 및 회귀 검증

**Files:**
- Create: `frontend/lib/lv-stat/analysis-progress.ts` (순수 표시 상태/비율 계산)
- Create: `frontend/components/analysis/github-analysis-progress.tsx` (6개 단계 목록과 게이지)
- Modify: `frontend/components/analysis/github-lv-analysis.tsx` (표시 입력 노출만)
- Modify: `frontend/components/analysis/analysis-flow.tsx` (GitHub 진행 영역 교체)
- Modify: `frontend/app/analysis.css` (승인 시안과 반응형/모션 감소)
- Modify: `lv-stat/service/CONTRACT.md` (기존 한도 대기 null/건수 의미를 문서화)
- Test: `frontend/tests/analysis-progress.spec.ts`, `frontend/tests/analysis-progress-model.spec.ts`; 필요한 기존 `analysis-flow.spec.ts`, `lv-stat-analysis.spec.ts` 시각적 기대와 기반 재현으로 검증된 최신 등록 계약 기대를 갱신
- Modify: `frontend/playwright.contract.config.ts` (새 순수 모델 시험을 기존 CI 계약 시험에 포함)

**Interfaces:**
- Consumes: 기존 `LvJob`의 status/stage/progress, `useGithubLvAnalysis`의 sending/awaitingJob/computing/settling/result 판정. 공개 API와 기존 외부 훅 기능을 유지한다.
- Produces: `GithubAnalysisProgress` 컴포넌트에 표시용 입력을 전달한다. TypeScript `AnalysisProgressInput`에는 `job: LvJob | null`, `mode: "pending" | "job" | "computing" | "settling"`를 둔다. 훅은 `progressInput`으로 이를 반환한다. sending/awaitingJob 때 job은 null이며 mode pending, 이후 computing→settling→job 우선순위다. 원래 polling state를 새로 구현하지 않는다.
- Pure model: `analysisProgress(input: AnalysisProgressInput)`을 export하고 컴포넌트에서 사용한다. 결과의 내부 타입은 구현자가 명명하되 완료/현재/중단/대기를 명시하고 분모가 없을 때 percent는 null이다.

- [ ] **Step 1: 실패하는 의미 있는 회귀 시험 작성**
  - 합성 API job에서 현재 색인 3/5를 받아 앞의 두 단계 완료, 기여 코드 확인 60, 뒤 세 단계 대기를 확인한다. 각 알려진 단계 전환과 완료 직전 5/5도 확인한다.
  - 호출 한도 대기 최초 응답 progress null이면 레포 찾기 하위 대기, 0/5와3/5이면 기여 코드 확인 하위 대기와 비율을 확인한다. reload와 정상 색인 복귀 시 하위 대기 줄 제거를 확인한다.
  - 누락/잘못된 progress는 중립 한도 대기, queued 재개의 옛 건수는 전부 대기, null·0/0·음수·소수·초과/unsafe 건수는 유효하지 않은 aria-valuenow/width가 없음을 확인한다.
  - 새 요청 접수 중 옛 완료 작업이 보이지 않고, 구판 computing/settling은 마지막 단계의 진행/확인 상태임을 확인한다. 실패/재시도·PDF-only/혼합 상태는 기존 동작을 확인한다.
  - desktop/mobile375px에서 게이지와 글이 잘리지 않고 목록·progressbar 이름 및 상태가 접근 가능함을 확인한다. axe 검사 및 reducedMotion 적용, 합성 화면 screenshot을 testInfo.outputPath로 남긴다.
- 표시 모델의 상태/잘못된 건수 시험은 `analysis-progress-model.spec.ts`에서 브라우저 없이 실행하고 기존 contract config에 추가해 CI도 직접 검증한다. E2E는 실제 단계 렌더·조회/대기 복귀·접근성/반응형을 확인하며 같은 순수 조합 전체를 중복하지 않는다.
- [ ] **Step 2: RED 실행**
  - `./node_modules/.bin/playwright test tests/analysis-progress.spec.ts` (frontend에서). 신규 단계 컴포넌트/표시가 없어 실패함을 기록한다. 시험 환경 오류를 RED로 세지 않는다.
- [ ] **Step 3: 최소 구현**
  - 스펙의 상태 매핑과 null/건수 대기 규약을 순수 모델에 적용하고 화면은 모델만 소비한다. 현재 작업 외 다른 사용자/과거 요청 정보가 들어가지 않는다.
  - 기존 진행 제목은 GitHub 단계형 표시 때만 시각적으로 숨기며 aria-labelledby와 초점 이동을 유지한다. 큰 스피너/설명 블록은 이 경우 제거한다. PDF-only는 그대로 유지한다.
  - 들여쓴 한도 대기와 막대는 별도 단계로 세지 않는다. 유효한 처리량 외에는 무정량이며 장식 아이콘은 aria-hidden이다.
- [ ] **Step 4: GREEN 및 회귀 실행**
  - `./node_modules/.bin/playwright test tests/analysis-progress.spec.ts tests/analysis-flow.spec.ts tests/lv-stat-analysis.spec.ts`
  - `./node_modules/.bin/playwright test --config=playwright.contract.config.ts tests/analysis-progress-model.spec.ts`
  - `npm run typecheck`, `npm run lint`, `npm run build`를 차례로 실행한다. 패키지 파일 변경 금지. 기존 실패를 숨기는 광범위한 시험 삭제/건너뛰기 금지.
  - 구현 후 실제 desktop/mobile 합성 화면을 확인하고 스크린샷 경로를 보고한다. 테스트 목적으로 실제 회원 분석이나 유료 API를 호출하지 않는다.
- [ ] **Step 5: 커밋 및 보고**
  - 한국어 커밋 `feat(frontend): 분석 진행을 세로 단계와 게이지로 표시` 형태. 변경 파일만 명시적으로 stage한다.
  - task-1-report.md에 RED/GREEN 명령·결과·skips/기반실패·commit·스크린샷·소유 시험 프로세스 종료 여부를 적는다. 제품 코드는 독립 리뷰 전 추가 수정하지 않는다.

### Task 2: 최종 검토와 승인된 스테이징 반영

**Files:** 제품 변경 없음. 이 계획의 로컬 장부/인계/검증 보고만 갱신한다.

**Interfaces:** Task1의 검토된 커밋/스크린샷/검증 보고를 받고 정확 HEAD CI 및 배포 결과를 남긴다.

- [ ] Task1 작업 리뷰(spec + quality)를 별도 담당으로 수행하고 필요한 수정은 원 담당에게 돌린다. 구현자가 자신의 리뷰 담당을 만들지 않는다.
- [ ] 전체 변경 최종 리뷰를 새 담당으로 한 번 수행한다. 리뷰와 독립적인 공개 diff 검사, desktop/mobile 이미지 확인을 병렬 진행한다.
- [ ] feature/career-lv에 fast-forward push, develop PR 생성, 정확 HEAD의 CI 확인. 변경된 develop에 다른 사람이 추가한 작업을 덮어쓰지 않는다.
- [ ] 기존 승인에 따라 CI/리뷰 통과 후 병합한다. STAGING_LV_LLM off 확인, main/EC2/workflow_dispatch 미사용. 정확 merge SHA의 CI/CD와 스테이징 분석 경로를 확인한다.
- [ ] Task1/2 complete, 최종 커밋/시험/조건부skip/배포/남은 사항을 progress와HANDOFF에 기록한다. 기존 완료 작업은 다시 수행하지 않는다.

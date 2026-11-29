# 관리자 추출 검토 설명 개선 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 검토 사유에서 비교한 값, 실제 추출 결과와 원문 근거, 관리자 판단 기준을 보여주고 제목 간격을 정리한다.
**Architecture:** 현재 관리자 API와 기존 판정 동작을 유지한다. 작은 설명 모듈과 재사용 가능한 근거 표시를 만들고 상세는 필요할 때만 조회한다.
**Tech Stack:** 기존 Next.js/React/TypeScript/CSS, Playwright. 패키지 추가 없음.
**Spec:** docs/superpowers/specs/2026-11-29-extraction-review-clarity-design.md

## Global Constraints

- 모든 실제 공고 글·회사·제목·링크·지인 계정은 파일·커밋에 넣지 않는다. 합성 자료만 사용한다.
- .env·토큰·키와 금지 archive는 열지 않는다. 팀 DB 읽기 전용, 유료 API 호출 없음, EC2/main/workflow_dispatch/stash 금지.
- 새 담당은 gpt-6.2-astra, ultra, fork_turns:none. 기존 완료 계획은 반복하지 않는다.
- 프론트 명령은 해당 frontend에서, 설치/의존성 변경 없음. Playwright 3000 소유권 확인 및 단일 실행. 실 RDS 쓰기형 admin-extraction-review.spec.ts는 실행하지 않는다.
- 독립 구현은 파일 소유권을 나눠 병렬, 각 작업과 전체 검토를 거친 뒤 사전 승인된 develop 배포까지 진행한다.
- 과거 원문 위치/매핑 시도 이력을 추측하지 않는다. 모집 머리말 수 차이는 누락 직무 수가 아니다. 현재 원문은 추출 당시 스냅샷이 아니다.

## Review Focus

- 숫자·직무명·경력 원래 사유 보존 및 미지 형식 처리 → Task 2.
- 불일치 인용/이미지 전용/현재 본문 변경/원문 미존재 → Task 2.
- 다수 사유·개별 조회 실패/재시도·늦은 응답·다른 목록 이동 → Task 2.
- 관리자 전용, 판정 API/만료·잠금/기존 행위 의미 유지 → Task 2.
- 1440/390/320 화면 제목·링크·요약 카드와 긴 문장 넘침 → Tasks 1, 2.

### Task 1: 추출 검토 제목과 바로가기 간격

**Files:** Modify `frontend/app/(features)/admin/page.tsx`, `frontend/app/admin-review.css`; Create `frontend/tests/extraction-review-layout.spec.ts`, `frontend/tests/helpers/extraction-review-harness.ts`.
**Interfaces:** 공용 합성 브라우저 harness는 Task 1이 소유하고 Task 2가 재사용한다. Task 2는 안정된 helper를 복사해 시험만 하며 커밋하지 않는다. 루트는 Task 1부터 통합한다. 기존 ExtractionReviewBoard의 `.extraction-review > h2`와 관리자 ‘회원별 미확인 근거’ 바로가기만 대상으로 명시적 CSS 사용. Task 2는 이 두 파일을 수정하지 않는다.

- [ ] 합성 인증/HTTP 경계로 실제 관리자 페이지·보드를 그리는 오프라인 Chrome 시험을 준비한다. 기존 lv-review-admin.spec.ts의 실제 컴포넌트 번들 방식 참고. root frontend node_modules만 symlink, no install.
- [ ] 1440/390/320에서 바로가기와 제목의 경계가 최소 16px 떨어지고 제목이 20px 이상/적절한 행간이며 첫 요약 카드와 겹치지 않는 요구를 검사한다. 오래된 화면에서 실패를 확인한다.
- [ ] 페이지 링크 wrapper의 명시적 여백과 extraction h2 스타일을 적용한다. 기존 archive/detail 레이아웃을 깨지 않으며 간격 값은 재사용 CSS로 제한한다.
- [ ] 동일 Chrome 시험, typecheck/대상lint/diffcheck를 통과시키고 1440/390 화면을 비공개 합성 스크린샷으로 확인한다.
- [ ] 한국어 커밋과 보고서에 실제 명령/결과, port 정리, SHA를 남긴다.

### Task 2: 검토 사유와 실제 근거의 대조

**Files:** Modify `frontend/components/admin/review-reason.tsx`, `frontend/components/admin/extraction-review-board.tsx`, `frontend/components/admin/extraction-review-detail.tsx`, `frontend/playwright.contract.config.ts`; Create `frontend/lib/extraction-review-explanation.ts`, `frontend/components/admin/review-evidence.tsx`, `frontend/components/admin/review-evidence.css`, `frontend/tests/extraction-review-explanation.spec.ts`, `frontend/tests/extraction-review-evidence.spec.ts` (필요시 합성 시험 fixture 전용 파일). Task 1의 page/CSS/test는 수정하지 않는다.
**Interfaces:** Consumes existing ReviewItem.reviewReasons and ExtractionReviewDetail (same API/DB). Produces a pure explanation helper and shared ReviewReason/evidence display. 기존 `ReviewReason({reason})` 호출은 호환 유지하며 상세 context는 optional prop으로 확장할 수 있다. API route/쓰기/DB 스키마 변경 없음.

- [ ] 순수 설명 회귀를 먼저 작성한다: 검사2 원래 N/M 값·중복 가능성/‘누락 N개’ 금지, 검사1 조건·추출 경력, 검사3 IT/백엔드/데이터 엔지니어 자리명·빈 세 항목, 숫자/미지·잘못된 형식 사유 보존. 수정 전 RED 확인.
- [ ] 출처를 지어내지 않는 설명 모듈과 항상 보이는 비교값·확인 사항·결정 안내를 구현한다. 저장된 문구는 React text로 출력한다.
- [ ] 목록에서 개별 근거 펼치기 시 기존 상세 endpoint만 GET한다. 로딩/실패 재시도/취소/잘못된 실행 ID/늦은 응답을 처리한다. 기존 상세 화면에도 동일 근거를 제공한다. 실제 저장 직무 이름·분류·경력을 구분해 표시하고 선택적인 원문 인용은 현재 본문의 정확한 텍스트 일치가 확인된 경우만 ‘현재 원문’으로 표시한다. 불일치/구판/이미지뿐이면 자료 한계와 원문 비교 경로를 제공한다. raw HTML 직접 삽입 금지, iframe 보안 유지.
- [ ] 판정 안내는 기존 행동의 의미를 정확히 기술한다. 읽기 전용 근거 버튼이 저장을 호출하지 않으며 재추출 시 기존 피드백/리비전/행위 형식은 유지한다.
- [ ] 합성 인증/HTTP 실제 컴포넌트 Chrome 시험: 목록에서 값과 판단 안내, 상세를 한 번 요청해 실제 직무·현재 검증 인용 확인, 불일치 인용의 단정 금지, 여러 사유/다른 목록/오류 재시도/지연 응답, 기존 상세 비교·잠금·판정요청 보존. 1440/390/320 넘침 없음과 긴 원문을 확인한다. 기존 live RDS opt-in 시험은 실행하지 않는다.
- [ ] 순수 계약 시험을 test:api-contract에 포함, 전체 API 계약·typecheck·대상lint, 소유 Chrome 시험을 통과. 루트는 통합 후 production build·CI·배포를 인수한다.
- [ ] 한국어 커밋과 실제 명령/RED/GREEN 결과·자료 한계를 보고한다.

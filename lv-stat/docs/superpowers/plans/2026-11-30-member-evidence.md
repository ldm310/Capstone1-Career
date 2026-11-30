# 회원 역량 근거 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 선택·상세형 화면에서 본인의 일곱 카테고리 실제 LV와 측정값·계산·저장소 근거를 설명한다.

**Architecture:** 기존 프로필에 선택적 안전 근거 스냅샷을 추가한다. 별도 본인 전용 API가 기존 변수와 스냅샷을 검증해 회원용 타입으로 투영하며, Next.js 페이지가 탭/항목 선택으로 이를 표시한다. 세 작업은 고정된 설계 계약을 사용하며 서로 다른 파일과 worktree에서 병렬 진행한다.

**Tech Stack:** Python 표준 라이브러리, Next.js/React/TypeScript, 기존 Playwright.

**Spec:** `lv-stat/docs/superpowers/specs/2026-11-30-member-evidence-design.md`

## Global Constraints

- 실제 저장된 본인 프로필만 표시한다. 점수·계산 정책·공고별 점수는 변경하지 않는다.
- 회원에게 모름 개수, 관리자 진단, 원시 코드/로그/파일 경로/비밀값을 노출하지 않는다.
- `.env`·키 파일 금지, 팀 DB 읽기 전용, 받은 코드 실행 금지, 유료 API 호출 금지, EC2 접속 금지, main/workflow_dispatch/stash 금지.
- 실제 공고·지인 계정·레포 자료를 공개 파일/커밋에 넣지 않는다. 시험은 합성 자료만 사용한다.
- 패키지를 추가/변경하지 않는다. Python 3.12→3.10 직렬, 브라우저 3000 포트 소유 확인, 다른 프로세스 종료 금지.
- 모든 담당은 gpt-6.2-astra / ultra / fork_turns:none. 작업별 독립 리뷰 후 최종 전체 리뷰, 스테이징 배포까지 기존 승인 범위에서 진행한다.

## Review Focus

1. 기존 프로필의 변수 누락/null/잘못된 stage와 숫자 0을 구별한다(Task 2).
2. L 언어 선택, B 게이트·여섯 성분·본인점수0/상한, AI 기법의 두 사다리를 실제 계산과 일치시킨다(Task 1,2).
3. 새 분석·관리자 보정 후 스냅샷과 프로필이 어긋나면 상세만 숨기고 원래 LV를 보존한다(Task 1,2).
4. 타인 subject/job 쿼리·공유 demo·비로그인·불량 repo URL로 정보가 새지 않는다(Task 2,3).
5. 빈 축/이전결과/긴언어명/작은화면/키보드에서도 진입·선택·복귀가 된다(Task 3).

---

### Task 1: 분석 근거 스냅샷 생산

**Files:**
- Create: `lv-stat/service/member_evidence.py`, `lv-stat/service/tests/test_member_evidence.py`.
- Modify: `lv-stat/service/analyze.py`, `lv-stat/service/CONTRACT.md`.
- Modify only if needed: `lv-stat/service/s2/cat_backend_b.py`의 기존 계산 결과에 본인 점수 0 여부 메타데이터만 추가(계산 동작 불변).
- Modify only as needed: `lv-stat/service/tests/test_analyze.py`, `test_profile_v2.py`, `test_worker.py` for real producer preservation tests.

**Interfaces:**
- Consumes: 기존 phase1 final 파일, people.json의 공개 저장소 메타데이터, 완성된 profile.
- Produces: 설계의 `Snapshot`과 정확히 일치하는 선택적 `profile.memberEvidence`. 권장 함수 `build_member_evidence(home, profile) -> dict | None`; 새 모듈은 표준 라이브러리만 사용한다.
- Task 2가 jobId/analyzedAt으로 결속을 검사한다. 저장소 이름은 검증한 public metadata이며 key에서 복원하지 않는다.

**Scope:**
phase1 마무리와 관리자 보정 적용 후 같은 원자료에서 숫자/허용 ID만 수집한다. 기존 `_finish` 반환/계산 자식 계약을 불필요하게 변경하지 말고 profile 생성 직후 작은 호출로 붙인다. 실패 시 기존 분석·LV는 유지하되 안전한 오류 종류만 기록한다. 잘못된 final 자료는 근거로 쓰지 않는다. phase2가 추가 필드를 보존하는지 검사한다.

L/O/E/D/F/A의 by_repo·keys/dates/pairs/techs/features 자료를 각각 생산자 집계 규칙에 맞춰 숫자로 요약한다. source `availability`는 실제로 완전한 재구성이 확인될 때만 available이다. 기간/union/평균은 내역 숫자의 합과 전역 값이 다를 수 있다. B 성분의 빈 최상위 by_repo로 허위 배분을 만들지 않고 실제 하위 SEC/WAS/API/LOG 항목과 공개 저장소만 연결한다. score는 현재 적용된 B안의 득점/만점/상한/본인 점수 규칙만 담는다. 해당 자료 없으면 score를 생략한다.

- [ ] 합성 final/metadata/profile로 failing tests를 작성한다: L 120/8000/90; 기간 중복일; O 평균; F/A 집합 중복; B score/상한/본인점수0/check 출처; AI llm/ml parts; 누락/불량 final; 공개아닌 metadata 제외; raw 경로/자유문/토큰 marker 비노출; job/date 결속; phase2 보존.
- [ ] `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3.12 -m unittest discover -s lv-stat/service/tests -p 'test_member_evidence.py' -v` RED를 확인한다.
- [ ] 최소 snapshot 생산과 analyze 연결·계약 문서를 구현한다. 기존 수치 계산 코드 변경 금지.
- [ ] 집중 시험을 3.12 다음 `/Users/idongmin/.local/bin/python3.10`으로 직렬 실행한다. 전체 서비스 시험은 root 통합 시 한 번 실행하므로 임의 중복 실행하지 않는다.
- [ ] 자체 diff 검토 후 한국어 `feat(lv-stat): 회원 역량 계산 근거 보관` 커밋. 보고서에 RED/GREEN, 파일, SHA, 위험/누락을 기록한다.

### Task 2: 본인 전용 근거 API와 안전 투영

**Files:**
- Create: `frontend/types/lv-evidence.ts`, `frontend/lib/server/lv-evidence.ts`, `frontend/app/api/lv-stat/evidence/route.ts`, `frontend/tests/lv-evidence-contract.spec.ts`.
- Create if needed for readability: `frontend/lib/lv-stat/evidence-rules.ts` (고정 이름/단계/설명만).
- Modify: `frontend/types/lv-stat.ts` (선택적 unknown memberEvidence), `frontend/playwright.contract.config.ts` (새 계약 시험 등록).

**Interfaces:**
- Consumes: `LvAnyProfile`, 설계의 선택적 `Snapshot` (실제 worker commit 없이 합성으로 개발 가능).
- Produces: 설계의 정확한 타입 이름/필드(`LvEvidenceItem`, `LvEvidenceCategory`, `LvMemberEvidence`, `LvEvidenceResponse`)와 `memberEvidence(profile: LvAnyProfile): LvMemberEvidence` 안전 투영, `GET /api/lv-stat/evidence`.
- Task 3은 이 타입만 import하며 API `{ evidence }`를 사용한다. 타입 파일을 먼저 확정하고 root에 알려 공유한다.

**Scope:**
기존 `analysis/route.ts`의 feature switch, user/isGuest/demo, server namespace/id, error/reply no-store 패턴을 따른다. 관리자 raw 진단 분기 없이 모두 동일 투영한다. 외부네트워크/DB쓰기/새 분석 생성 없음.

카테고리는 저장된 LV 그대로. L 언어별 실제 variables, O/E/D/F/A 단계와 B gate/4성분+D깊이+O.lv를 연결한다. 기법 stage와 backend value를 혼동하지 않는다. 평균·반올림 설명은 실제 프로필과 검산한 경우만 제공한다. 불일치에는 저장된 LV를 유지하고 확인 가능한 항목만 보여준다. 정상 partial 변수의 알려진 양수/단계도 기존 계산에 반영되었으면 표시하되 모름 진단을 전달하지 않는다. v1/변수누락은 안전한 상세 미보관 상태. 저장소 내역은 snapshot binding과 유한한 수/허용ID/주소/개수 검사 후만 제공한다. 상위 snapshot에 자유문을 섞어도 output allowlist 밖이면 버린다. backend checks는 허용 ID→고정 한국어 설명으로 details에 표시하고 출처를 연결한다.

- [ ] 기존 서버 계약 harness 패턴으로 실제 투영·route failing tests를 작성한다: 모든7계산, L최고/다른언어, 120/8000/90→3/4/3→3.3, Bgate0/null/6성분/상한/본인점수0, AI기법, 부분/0/null, v1, 불량 snapshot/날짜/타job, 부정수·NaN·wrongstage, safe URL, 원시민감marker 미반환.
- [ ] route off404/anon guest401/demo null, 정상본인만, 악성 subject/job 쿼리 무시/거절, admin도safe, 응답 no-store를 시험한다.
- [ ] profile null + 본인 latestJob done은 조회 실패로, 실제 요청/결과 없음은 빈 응답으로 구별한다. 정상 옛 profile + 새 failed job은 정상 옛 결과를 유지한다. 허용 언어(C#/C++ 포함)·best/변수 suffix와 고정 카테고리 이름을 검증한다.
- [ ] `npx playwright test --config playwright.contract.config.ts lv-evidence-contract.spec.ts` RED 확인 후 구현, GREEN 확인한다.
- [ ] TypeScript와 해당 파일 lint/format 검사, 기존 lv-stat 계약 중 영향을 받은 범위를 검사한다. 전체 계약은 통합 시 root가 실행한다.
- [ ] 자체 검토 후 한국어 `feat(frontend): 본인 역량 근거 API 제공` 커밋, RED/GREEN/형식/실제검사/한계를 보고한다.

### Task 3: 선택·상세형 회원 화면과 비교 진입

**Files:**
- Create: `frontend/app/(features)/comparison/evidence/page.tsx`, `frontend/components/analysis/member-evidence.tsx`, `frontend/app/member-evidence.css`, `frontend/tests/lv-evidence-page.spec.ts`.
- Create if needed: `frontend/tests/helpers/member-evidence-harness.ts`, `frontend/lib/lv-evidence-navigation.ts`.
- Modify: `frontend/components/jobs/saved-level-radar.tsx`, `frontend/components/jobs/personal-job-comparison.tsx`, `frontend/lib/feature-sections.ts`, `frontend/components/layout/feature-shell.tsx`.
- Modify if required: `frontend/lib/login-destination.ts`/existing login destination tests to preserve safe new route; existing radar browser fixtures/tests for new entry.

**Interfaces:**
- Consumes: Task 2의 정확한 공개 타입과 `GET /api/lv-stat/evidence` → `{evidence:null|LvMemberEvidence}`.
- Produces: `/comparison/evidence?job=<id>`; `SavedLevelRadar` 선택적 `evidenceHref?: string` (실제 LV_STAT 회원 비교만 제공).
- Task 2 type 파일은 root가 전달한 확정본을 가져와 쓰며 임의로 다른shape를 만들지 않는다. 코드 역할/스타일은 설계 그대로.

**Scope:**
공통 shell 제목/breadcrumb를 새route에 맞춰 등록한다. 로그인은 서버 페이지에서 기존 signInUrl 패턴으로 처리하고 API에서도 보호한다. 실제 category/language/items를 표시하며 숫자는 소수 한자리 LV/현지화 측정값. 왼쪽 항목을 선택하면 오른쪽 설명/단계사다리/내역/상한을 보여준다. 클릭·키보드·screenreader 선택/연결 상태가 분명하고 탭과 지표 선택이 다른카테고리에 새지 않는다. 모바일은 읽기 쉬운 세로배치, 가로넘침 없음.

진입 버튼은 카드 오른쪽 위, 빈 축 분기와 일반 분기 모두. 가상체험·비회원·RDS에서는 숨긴다. 복귀는 검증된 공고 id와 고정 경로를 조합한다. API오류에 재시도, 분석없음에는 기존 분석화면 링크, 상세미보관에는 현재 보관된 계산 근거와 안내. 실제근거 없으면 가짜프로젝트·더미값·빈 커밋링크를 넣지 않는다. source href는 안전한 GitHub 주소만 렌더한다.

- [ ] 실제 컴포넌트를 렌더하는 합성 harness로 failing browser tests: 모든7탭, 실제LV, L언어, 지표선택/키보드, source/계산/미보관, 0/null, 로딩/오류재시도, back동일공고, 빈축진입, 체험버튼없음, 모바일/긴내용 overflow 없음.
- [ ] 포트3000 상태를 확인하고 root와 소유권 조율 후 `npx playwright test tests/lv-evidence-page.spec.ts --project=chromium` RED를 확인한다. 기존 테스트 구성에 맞춰 필요없는 실서버/DB는 사용하지 않는다.
- [ ] 실제 shell/style/components로 구현하여 GREEN을 확인한다. 합성 desktop/mobile screenshot를 ignored workspace에 보관하여 root가 시각 확인할 수 있게 한다.
- [ ] 해당 TypeScript/lint/format 검사와 관련 기존radar 회귀검사. 실제 앱 production build는 root가 통합 후 실행한다.
- [ ] 자체검토 후 한국어 `feat(frontend): 카테고리별 역량 근거 화면 추가` 커밋. 테스트/스크린샷/한계 보고한다.

### Task 4: 통합 검증과 배포

**Files:** 필요한 통합 수정만 원래 담당에게 되돌리고, 계획의 진행 기록과 로컬 장부/인계 파일을 갱신한다.

**Interfaces:** Tasks 1–3 승인 커밋 → 동일 통합 HEAD, 기존 staging PR/CI/CD.

- [ ] 작업별 독립 spec+quality 검토와 필요한 수정·재검토 후 통합 worktree에 승인 커밋을 합친다. 완료 작업 반복 금지.
- [ ] 새 Python 실제 snapshot 출력→TypeScript 투영 계약 검증을 연결해 계산/주소/형식이 서로 맞는지 검사한다. 기존합성fixture만 사용.
- [ ] Python3.12 전체서비스 후3.10 전체서비스를 직렬로 수행, TS/lint/format/전체API계약과 관련브라우저 시험·production build를 수행한다. 성공한 동일코드 검사를 이유없이 반복하지 않는다.
- [ ] 승인된 선택상세형과 desktop/mobile screenshot를 비교하고 의미상 오차를 고친다. 새페이지 직접접근/본인 API/복귀를 검증한다.
- [ ] 전체 브랜치 독립 리뷰와 최대 한 차례 최종 수정/집중 재검토를 거친다.
- [ ] 기존 사전승인대로 feature branch push→develop PR→정확한HEAD CI 통과→develop merge→staging CD를 관찰한다. main/workflow_dispatch/EC2/유료LLM은 사용하지 않는다.
- [ ] 배포 버전·staging 헬스·비로그인 접근제어·정적번들 노출을 확인하고, 로그인 실화면을 볼 수 없으면 미확인을 명시한다. 장부/인계/완료보고를 남기며 worktree는 보존한다.

# LV 회원 응답 분리 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일반 회원 API에서 모름 진단을 제외하고 ADMIN 조회에만 유지한다.
**Architecture:** 서버의 명시적 허용 목록 projection과 공개 DTO를 도입한다. 계산 함수·원본 계약과 관리자 진단 응답을 보존한다.
**Tech Stack:** 기존 Next.js, TypeScript, Playwright.
**Spec:** `lv-stat/docs/superpowers/specs/2026-11-29-lv-member-responses.md`

## Global Constraints
- AGENTS.md 보안 규칙. 비밀/실제 공고/개인 계정/레포 이름 기록 금지, 모든 .env 열기 금지. 팀 DB 읽기 전용, 유료 호출 금지.
- 내부 프로필/계산 타입은 유지한다. 명시적 허용 목록으로 새 미래 진단 필드도 기본 숨김. unknown을 0으로 바꾸지 않는다.
- 역할 확인은 서버의 memberRole(current.id), 권한 없는 요청에서는 진단 파일 읽지 않는다. private, no-store 유지.
- 기존 scoring/reference/queue/polling 및 RDS/DEMO 기능 유지. 패키지 변경 금지.

## Review Focus
- v1/v2 및 nullable LV에서도 공개 응답/자동 갱신이 정상인지.
- 중첩 unknown과 임의 추가 원본 필드가 JSON에 새지 않는지.
- MEMBER/DEMO/게스트/off 요청과 ADMIN 허용 경로 구분.
- 알고 있는 0과 알 수 없는 null 구분, 경쟁자 수치·표시 유지.
- 모양이 잘못된 원본/역할 조회 실패 시 내부 정보가 오류로 새지 않는지.

### Task 1: 공개 DTO, 응답 projection, 관리자 권한 검사

**Files:**
- Create: `frontend/lib/server/lv-public.ts` (허용 목록 projection)
- Create: `frontend/types/lv-public.ts` (공개 프로필/공고 응답 타입)
- Modify: `frontend/app/api/lv-stat/analysis/route.ts`, `frontend/app/api/jobs/my-levels/route.ts`, `frontend/app/api/lv-stat/mapping/route.ts`
- Modify consumers: `frontend/components/analysis/github-lv-analysis.tsx`, `frontend/components/jobs/personal-job-comparison.tsx`, `frontend/components/jobs/saved-level-radar.tsx` (타입·필수 필드 접근만)
- Tests: 기존 `frontend/tests/lv-stat-contract.spec.ts`, `frontend/tests/lv-stat-lines-contract.spec.ts`, `frontend/tests/lv-stat-analysis.spec.ts`, fixtures 필요한 부분.
- Docs: `lv-stat/service/CONTRACT.md`, `lv-stat/CLAUDE.md` 응답/권한 변경 부분.

**Interfaces:** publicProfile(profile: LvAnyProfile) 및 publicPostingLevels(levels: PostingLevels) 함수가 spec의 허용 목록 공개 DTO 반환. ADMIN은 원래 객체, 일반 회원은 공개 DTO. client는 공개 shape를 최소 계약으로 사용하며 추가 ADMIN 필드도 허용. 기존 raw reader/scoring 함수는 변경하지 않는다.

- [ ] 실제 route/fixture 계약 시험에서 비관리자 원본/중첩 진단 비노출, ADMIN 원본 유지, 403 role-before-read를 먼저 단언해 RED 확인. 기존 raw reader/score 시험은 유지한다.
- [ ] projection 및 role gate를 구현한다. UI 정리 작업 완료 커밋 위에서 타입을 맞추며 단지 assertion cast로 내부 타입을 속이지 않는다.
- [ ] 집중 계약 시험 GREEN 및 전체 API 계약, 관련 분석/레이더 E2E, typecheck/lint/build. UI 태스크와 port3000 소유를 조율한다. Python·유료/live 이전 시험 반복 없음.
- [ ] 자기검토·한국어 커밋·task-1-report.md에 RED/GREEN 및 미완료인 관리자 보정 범위를 기록한다.

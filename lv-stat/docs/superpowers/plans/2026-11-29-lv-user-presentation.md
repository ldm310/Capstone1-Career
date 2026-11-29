# LV 사용자 표시 정리 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사용자 LV 화면에서 모름 수와 내부 계산 안내를 숨기고 LV 및 경쟁자 비교를 유지한다.
**Architecture:** 표시 컴포넌트에서 내부 정보를 렌더링하지 않는다. 점수/파일/API 계약은 보존하고 관리자 보정 설계는 독립적으로 진행한다.
**Tech Stack:** 기존 Next.js, TypeScript, Playwright.
**Spec:** `lv-stat/docs/superpowers/specs/2026-11-29-lv-user-presentation.md`

## Global Constraints
- AGENTS.md 및 CLAUDE.md 보안 규칙을 따른다. 실제 공고/계정/비밀값을 기록하지 않는다. 팀 DB 읽기 전용, 분석대상 레포 실행 금지, 유료 호출 금지.
- 패키지 변경 금지. 프론트 명령은 frontend에서. Playwright는 port 3000 확인 후 자신이 시작한 서버만 사용/종료한다.
- 기존 점수와 null의 구분, phase2 polling, 경쟁자 3명 기준을 보존한다. API/원본 모름 값을 바꾸지 않는다.
- 모든 담당은 gpt-6.2-astra / ultra / fork_turns:none, 추가 담당은 컨트롤러만 생성한다.

## Review Focus
- phase2 running/cut/skipped/구판 결과에서도 내부 안내가 사용자 화면에 남지 않는지.
- 사용자 화면의 접근성 이름에 모름 수가 남지 않는지.
- 비교선 없는 결과에서 3명 안내가 유지되는지.
- 경쟁자 3명 이상 및 기존 RDS/체험 결과의 비교선이 유지되는지.
- 요청 진행/실패 및 phase2 polling이 표시 정리 때문에 중단되지 않는지.

### Task 1: 분석 카드와 공고 레이더 표시 정리

**Files:**
- Modify: `frontend/components/analysis/github-lv-analysis.tsx`
- Modify: `frontend/components/jobs/saved-level-radar.tsx`
- Modify if needed: `frontend/components/jobs/personal-job-comparison.tsx`
- Test: `frontend/tests/lv-stat-analysis.spec.ts`, `frontend/tests/saved-posting-levels.spec.ts`
- Document: `lv-stat/CLAUDE.md`, `lv-stat/service/CONTRACT.md`의 사용자 표시 규정만 최신 요청에 맞춤.

**Interfaces:** 기존 SavedLevelRadar props와 LvAnyProfile/PostingLevels 데이터 계약은 유지. 내부 라벨을 비교선 조건으로 쓰던 의미를 렌더링 제거와 혼동하지 않는다. hints 중 결과 없음/공고 매핑 대기처럼 사용자에게 필요한 중립 상태는 기존 빈 상태와 함께 보존한다.

- [ ] 기존 관련 E2E 기대를 새 요청에 맞게 먼저 수정하고, 기존 구현에서 실패하는 것을 확인한다. 실제 LV 값/차트 비교/phase2 자동 갱신 단언은 보존한다.
- [ ] spec에 명시된 표시만 최소 수정한다. 보이지 않는 모름 수를 aria-label/desc에도 남기지 않는다. null을 숫자로 만들지 않는다.
- [ ] 관련 E2E 파일과 typecheck/lint를 실행한다. 합성 데이터만 사용한다. 이미 완료한 Python 및 유료/live 테스트는 반복하지 않는다.
- [ ] 한국어 commit 및 자기검토 후 결과를 task-1-report.md에 기록한다. 사용자 요청 범위 중 관리자 보정/API 분리는 아직 미완료임을 기록한다.

# 공개 계정 전체 분석 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 계정 URL로 기여한 공개 프로젝트 전체를 제한 없이 분석하고 실제 완료 결과와 근거를 표시한다.
**Architecture:** 기존 계정 분석 작업자 재사용, 전체 페이지 및 분할 검색, 무제한 작업·복구, 단일 계정 입력 화면 연결.
**Tech Stack:** Python 3.10/3.12 stdlib, Next.js/TypeScript, 기존 Playwright.
**Spec:** ../specs/2026-12-02-all-public-account-design.md

## Global Constraints

- 기존 보안·DB 읽기 전용·유료 LLM 사전 승인 유지. 외부 레포 실행 금지.
- 의존성 변경 없음. 메모리 400/512MB와 디스크 하한 2GiB 유지.
- 합성 입력만 시험. Python 두 버전과 작업 공간 간 Python 시험을 직렬 실행.
- 기존 완료 작업 재실행 금지. 최신 develop b7d6883 기반, main 수정 금지.

## Review Focus

- 40개/3페이지/검색 1,000건을 넘는 계정에서 누락 없이 조회하거나 불완전 상태 명시.
- 소유·팀·포크 중복 및 develop에만 본인 기여가 있는 레포.
- API 한도/잘린 검색/프로세스 중단/디스크 부족 후 거짓 완료와 중복 집계 방지.
- 계정 URL·쿼리·외부 URL 및 기존 단일 저장소 API로 잘못 보내는 흐름.
- 장시간 폴링/재접속/이전 분석 결과 혼동과 PDF 기능 회귀.

### Task 1: 전체 공개 레포 검색
**Files:** service/analyze.py 검색 부분, 새 service/repo_discovery.py 필요시, service/s2/ghapi.py, service/tests/test_analyze.py 검색 시험 및 새 검색 시험.
**Interfaces:** discover(login, notes) -> (canonical login, repo list) 유지. 페이지 무제한 옵션은 명시적 None; 기존 호출의 유한 기본값은 유지 가능. 불완전 검색은 명시 예외로 전체 완료 방지. runtime 담당과 analyze.py 검색 구간 소유권 분리.
- [ ] 41개 이상/4페이지 이상, 1,000건 초과 구간 분할, 포크/중복/미완료 검색/타 호스트 링크/순환 페이지 실패 시험 RED.
- [ ] 전체 검색 구현, 네트워크 한도 시 잘린 성공 반환 금지.
- [ ] 관련 시험 3.12 → 3.10 GREEN, self-review, 한국어 커밋과 보고.
- [ ] 독립 spec+quality 리뷰 및 수정.

### Task 2: 전체 분석 실행과 중단 복구
**Files:** service/worker.py, analyze.py 실행 부분, phase2.py 및 관련 tests, deploy/lv-stat 명령/시험 필요시.
**Interfaces:** worker 기본 시간 상한 없음, 유한 테스트/운영 옵션 호환. discover 인터페이스 유지. 기존 profile/job schema 호환; 누락/진행 상태는 기존 error/progress/repo notes 우선 활용하고 새 필드 필요시 UI 담당에게 공유.
- [ ] 20분 이상 실행, 모든 선택 레포 순회, 무한 timeout 오류 방지, 중단/재개/자원 부족/후속 계산 중단 시험 RED.
- [ ] 전체 작업 제한 제거와 복구 구현. 기존 결과를 새 완료로 오인하지 않도록 게시 순서 유지.
- [ ] 관련 시험 3.12 → 3.10 GREEN, self-review, 한국어 커밋과 보고.
- [ ] 독립 spec+quality 리뷰 및 수정.

### Task 3: 계정 URL 자료 분석 화면 연결
**Files:** frontend/components/analysis/*, app/(features)/analysis/page.tsx, app/api/lv-stat/analysis/route.ts, lib/server/lv-stat.ts 및 관련 API/browser tests.
**Interfaces:** POST /api/lv-stat/analysis {url: accountURL}; GET job/profile의 id를 대조. 기존 실제 PublicProfile 7개 카테고리와 근거 라우트 재사용. PDF 등록은 보존.
- [ ] 계정 입력→단일 계정 API→진행→일치하는 결과→근거, tab 정규화, 잘못된 URL, 재접속 및 PDF 시험 RED.
- [ ] 자료 분석 화면 통합. 단일 레포 API/예시를 전체 분석 경로에서 제외.
- [ ] API/e2e/typecheck/build GREEN, self-review, 한국어 커밋과 보고.
- [ ] 독립 spec+quality 리뷰 및 수정.

### Task 4: 통합 검증·문서·배포
- [ ] 세 작업 통합, 전체 Python 3.12 → 3.10 직렬·프런트/배포 관련 검증.
- [ ] 실제 합성 대량 레포 경로와 재시작 흐름 검증, 공개 diff 보안 점검, 독립 전체 리뷰.
- [ ] CONTRACT와 사용자 결정·인계 기록 갱신. 발견된 API 한계와 실제 검증 범위 명시.
- [ ] 사전 승인 범위의 commit/push/PR/develop 병합, 정확한 커밋 CI/CD 확인. 실제 유료 호출 없음.

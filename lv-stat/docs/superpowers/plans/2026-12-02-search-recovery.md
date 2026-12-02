# GitHub 검색 복구 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일시적 불완전 검색을 자동 복구하여 공개 프로젝트 목록 확인을 끝내고, 불완전한 목록으로 완료 처리하지 않는다.
**Architecture:** 기존 repo_discovery에서 불완전한 페이지 재조회·날짜 분할을 처리한다. 정상 응답으로 확인한 총계·범위와 기존 중복·누락 검사를 유지한다.
**Tech Stack:** Python 3.10/3.12 표준 라이브러리, 기존 GitHub REST·HTTP 모형 시험.
**Spec:** ../specs/2026-12-02-search-recovery-design.md

## Global Constraints

- 최신 develop 54e6a00 기반. 비밀 파일·실제 계정/레포/공고 자료 기록·DB 쓰기·유료 API·EC2 직접 접근·외부 레포 실행·main·workflow_dispatch 금지.
- 추가 재시도 3회, 대기 1/2/4초. 기존 무제한 전체 분석·API·점수 계약과 자원 보호 유지. 의존성 변경 없음.
- Python 3.12=/opt/homebrew/bin/python3.12, Python 3.10=/Users/idongmin/.local/bin/python3.10. PYTHONDONTWRITEBYTECODE=1, 공용 잠금으로 한 번에 한 판만 실행.
- 담당은 gpt-6.2-astra/ultra/fork none, 새 담당 생성 금지. 제품 소유권은 Task1 담당 하나뿐.

## Review Focus

- HTTP200의 명시적 불완전 응답과 잘못된 응답 구분, 기존 한도 대기 보존.
- 다음 페이지 실패 뒤 재시도/분할에서 누락·중복 방문 방지.
- 최초 불완전 검색의 부정확한 총계·극단 날짜를 신뢰하지 않기.
- 지속 장애·초 하나의 구간에서 유한 종료, 합계 불일치 실패 유지.
- 실제 API와 시험 모형의 차이, 완전 검색 이후에만 결과 반영.

### Task 1: 검색 복구 구현과 회귀 검증

**Files:** lv-stat/service/repo_discovery.py, lv-stat/service/tests/test_analyze.py (필요 시 같은 폴더의 집중 시험 파일), lv-stat/service/CONTRACT.md. ghapi.py는 기존 request/pages의 재사용만으로 충분하면 변경하지 않는다.
**Interfaces:** repositories(login, owned_count) -> list, analyze.discover(login, notes) -> (login, list), GitHubError 계약 유지. 사용자 및 작업 API 변경 없음.

- [ ] 첫 페이지 true→false, 다음 페이지 true→false에서 발견 목록이 완전하고 방문이 중복되지 않는 실패 시험 작성·RED 확인.
- [ ] 제한 재조회 뒤에도 불완전한 구간이 더 작은 구간에서는 성공하는 시험, 최초 전체 불완전 응답의 거짓 총계/날짜를 사용하지 않는 시험, PR 대응 시험 작성·RED 확인.
- [ ] 최소 복구 구현, 항상 불완전·분할 불가·잘못된 응답·합계 불일치·페이지 중복·한도 대기 회귀 시험 통과.
- [ ] 관련 시험은 로컬 3.12→3.10 직렬, 전체 서비스는 로컬 3.12와 동일 최종 커밋의 GitHub CI 3.10으로 검증한다. 별도 머신의 CI는 로컬 시험과 병렬로 진행한다. 결과의 skips/실패와 정확 SHA·명령을 보고한다. root와 전체 시험 중복 실행 금지.
- [ ] CONTRACT의 검색 복구·미완료 처리 설명 갱신, 자가 검토, 한국어 커밋, task-1-report.md 보고.
- [ ] 독립 요구사항·품질 검토와 발견 문제 수정, 최종 통합 검토.

### Task 2: 실제 조회·CI·배포 확인

**Files:** local progress/HANDOFF, PR 본문만. 제품 변경은 Task1 담당으로 돌린다.

- [ ] root가 실제 공개 GitHub 목록 조회를 끝까지 읽기 전용 검증. 토큰 출력·자료 파일 저장·분석 대상 코드 실행·유료 호출 없음.
- [ ] 공개 diff 보안 검사, 최종 커밋 push feature/career-lv, PR develop 대상, 정확 HEAD CI 통과 확인.
- [ ] 기존 승인 범위 develop 병합 및 정확 SHA CD 확인, 인계·검증 한계 기록.

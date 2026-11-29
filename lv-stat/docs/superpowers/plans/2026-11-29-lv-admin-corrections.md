# LV 관리자 근거 보정 구현 계획

> 실행 담당은 superpowers:subagent-driven-development로 작업별 TDD와 독립 검토를 진행한다. 아래 체크박스는 구현자가 실제 검증 후 표시한다.

**Goal:** 관리자가 회원별 근거를 변수 규칙에 연결하고 같은 근거의 후속 분석에 적용하여 확인한 LV를 갱신한다.

**Architecture:** worker가 고정 출처에서 S5 후보를 발행하고 웹이 관리자 명령을 접수한다. 워커는 판정/영수증을 원자 저장하고, 개인 단위를 재분석해 기존 계산 경로로 프로필을 갱신한다.

**Tech Stack:** Python 3.10/3.12 표준 라이브러리, 기존 S2 모듈, Next.js/TypeScript, node:sqlite, Playwright.

**Spec:** [설계 및 저장·HTTP 계약](../specs/2026-11-29-lv-admin-corrections.md)

## Global Constraints

- Python은 `PYTHONDONTWRITEBYTECODE=1`, 3.12 `/opt/homebrew/bin/python3.12` → 3.10 `~/.local/bin/python3.10` 순서로 돌린다. 담당 간 Python 실행 시간도 겹치지 않게 조율한다. TDD 명령은 저장소 루트 기준이다. FE 명령은 각 작업 공간의 `frontend/`에서 실행하고 새 패키지를 설치하지 않는다.
- 합성 데이터만 사용한다. 공고 원문·실제 계정·레포명·비밀은 테스트·git·로그에 쓰지 않는다. 팀 DB는 읽기 전용, 유료 LLM은 off. 받은 코드를 실행하지 않는다. 스테이징만 대상이고 main·workflow_dispatch·EC2 직접 접속은 제외한다. 브라우저 시험 전에 `lsof -nP -iTCP:3000 -sTCP:LISTEN`로 포트 소유자를 확인한다.
- 각 구현 담당은 깨끗한 맥락의 GPT-6.2-Astra ultra, 해당 brief/보고서와 고정 계약을 받는다. 구현·독립 검토 후 한국어 커밋을 만든다. 이전 배포와 완료한 회원 화면·회원 API 작업을 다시 하지 않는다.

## Review Focus

- **다른 문맥의 오판**은 Task 1·2에서 내용이 같은 파일 하나, 다른 호출/설정이나 저자, 빠진 출처를 각각 거절하는지 확인한다.
- **개인값 복사와 거짓 0**은 Task 3–6에서 서로 다른 사람의 중복 키·수치, 빈 yes, 불완전한 범위, 남은 대기로 검증한다.
- **새 분석·동시 저장·중단**은 Task 7에서 기존 회원 요청과의 입장 경합, 낡은 계정과 처리 중단 뒤 중복 발행/프로필 덮어쓰기로 확인한다.
- **권한과 데이터 유출**은 Task 8에서 회원·데모·다른 namespace, 항목 섞기, 원시 오류·중첩 값·금지 근거 링크로 검증한다.
- **사용자가 실제로 본 결과**는 Task 9·10에서 관리자 선택부터 다음 회원 자동 적용·취소·이전 프로필 재수집까지 이어서 본다.

## 의존 관계와 시험 명령

Task 1의 합성 계약이 첫 병렬 작업의 입력이다. 이후 Task 2(근거), 3(B), 4(F), 5(A), 6(O/E/D/L), 7(저장·작업자), 8(API), 9(UI)는 전담 파일에서 진행한다. 하나의 파일이 필요한 작업은 아래 담당만 고치고 인접 담당에게 계약으로 요청한다. Task 10이 최종 연결과 통합 검증을 맡는다. 전체 슬롯이 적으면 시작 순서를 조정한다. 작업자가 기대하는 모듈이 아직 없을 때는 각 담당의 단위 시험에만 대역을 쓰고 완성 전 전체 기능으로 간주하지 않는다.

Python 작업의 RED와 GREEN은 아래 명령의 PATTERN 자리에 해당 Task의 지정 파일을 넣는다. 같은 패턴으로 Python 3.12·3.10을 차례로 실행한다. 공통 작업마다 새 브랜치/작업 공간을 확보하고 다른 담당의 미완료 파일을 함께 커밋하지 않는다.

```sh
PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3.12 -m unittest discover -s lv-stat/service/tests -p 'PATTERN' -v
PYTHONDONTWRITEBYTECODE=1 ~/.local/bin/python3.10 -m unittest discover -s lv-stat/service/tests -p 'PATTERN' -v
```

### Task 1: 계약·7개 카테고리의 변수 목록

**전담 파일**은 새 `lv-stat/service/review_contract.py`, `lv-stat/service/defs/review-catalog.json`, `lv-stat/service/tests/fixtures/lv-review-contract.json`, `lv-stat/service/tests/test_review_contract.py`, `frontend/types/lv-review.ts`다. 합성 자료를 웹 시험도 같은 경로에서 읽는다. 릴리스 소스의 카탈로그와 private runtime용 `catalog.json`을 구분한다.

**인계 인터페이스**

- Python `catalog() -> dict`, `validate_link(item, command, catalog) -> dict`(검증·정규화된 의미 입력, 예외 `ReviewError(code)`), `context_key(context) -> str | None`(불완전 공통 문맥은 None). 직렬화 구조와 상태 이름은 설계 ‘파일과 JSON 계약’, ‘관리자 HTTP 계약’ 그대로 쓴다.
- 각 카테고리 어댑터는 `apply_reviews(person, data, accepted) -> dict`로 마무리된 새 카테고리 데이터를 반환한다. data는 그 모듈 원래 vars 입력, accepted는 해당 새 실행에 결속된 `{targetId:{decisionId,revision,source,variableId,optionId,verdict,semantic,localFactIds}}`다. 해당 모듈의 기존 finalize를 계승하되 로컬 값·부분집합·출처를 맞춘다. 혐의/문맥 부족은 accepted에 들어가지 않는다. 원래 finalize의 동작은 accepted가 비었을 때 기준이다.
- TypeScript는 `ReviewMemberPage, ReviewItemPage, ReviewItemDetail, ReviewCatalog, ReviewCommand, ReviewReceipt, ReviewHistoryPage`를 제공한다. 카탈로그 옵션에 붙은 semanticFields는 클라이언트 입력 표현용이고 워커의 검증이 최종 판정이다.
- 모든 회원별 GET 응답은 `memberId,jobId`를 항상 돌려준다. 목록·상세의 `catalogRevision`은 옛 프로필 자료가 없으면 null, 현재 `ruleRevision`은 항상 0 이상의 정수다. 영수증의 판은 `revision:number|null`, `targetJobId,observedJobId`는 각각 UUID|null이다. 소비자는 완전한 합성 JSON을 키·null·상태의 기준으로 읽는다.
- 합성 JSON은 catalog/observation/request/ledger의 최소 유효 예, 회원 2명의 동형 문맥·서로 다른 로컬 단위, 다른 판/귀속의 음성 예, link/revoke/reanalyse 명령·기대 응답을 포함한다. 비호환 변수·균질하지 않은 복수 단위·범위 밖 값·박힌 최종 LV를 거절하는 예도 둔다.

- [ ] **RED** `test_review_contract.py`에서 7개 카테고리와 실제 변수·기술기록의 용도, B/F/A 명령의 필수 의미 입력, 없는 값의 yes 거절, 양수/확정 0/모름 구분, 동일 문맥 키와 변경 시 불일치를 단정한다. 위 명령을 실행해 구현 부재 또는 계약 위반으로 실패하는지 확인한다.
- [ ] **GREEN** 카탈로그·검사 함수·타입과 합성 파일을 작성하고 같은 시험이 양쪽에서 통과하는지 확인한다. 프로그래밍 언어는 매개변수, B 하위 규칙은 부모 변수와 연결한다.
- [ ] 원래 계산기와 새 계약을 독립 검토하고 다섯 전담 파일만 커밋한다. 이 커밋의 스키마/fixture 경로를 모든 구현 담당에게 배포한다.

### Task 2: 고정 출처와 회원별 근거 수집·일치

**전담 파일**은 새 `lv-stat/service/review_evidence.py`, `lv-stat/service/tests/test_review_evidence.py`, 필요할 때 기존 `lv-stat/service/s2/s2_index.py`다. `observe(person, module_key, data, source_index) -> list[dict]`가 원래 S5 대상에서 관측을 만들고 `bind(observations, active_decisions) -> dict`가 현재 실행에 결속한 accepted를 제공한다. 원본 레포의 숫자 ID 전달과 호출은 Task 10이 맡는다. 진단은 별도로 내보낸다.

- [ ] **RED** `test_review_evidence.py`에서 동일한 전체 문맥은 서로 다른 회원의 로컬 단위에 각각 결속되고, 한 역할·설정 내용·활성 경로·저자 조건이 다르거나 같은 역할을 유일하게 대응할 수 없으면 불일치하는지 시험한다. 구식 target_id 재사용·부분 파일·누락된 blame·동적 참조·잘린 관측·민감 경로·심볼릭 링크·다른 판의 줄을 포함한다.
- [ ] **GREEN** 기존 템플릿이 관측한 출처를 고정 판과 대조하고 역할·관계·범위·완전성을 변환한다. API·AI·백엔드 각 종류에 개인 출처·권한 확인·완전한 공통 문맥 사례를 만든다. 고정할 수 없는 출처는 이유를 반환한다. 공통 비교 자료와 개인별 로컬 ID의 결속 및 `context_key` 충돌 시 원문맥 비교를 검토한다. 해당 시험을 두 버전에서 통과시킨다.

### Task 3: 백엔드 S5와 개인별 분자·분모

**전담 파일**은 `lv-stat/service/s2/cat_backend_{a,b}.py`, 필요하면 같은 폴더의 `backend_gate.py`와 새 `review_backend.py`, `lv-stat/service/tests/test_review_backend.py`다. 두 cat 모듈 모두 Task 1의 `apply_reviews`를 제공한다.

- [ ] **RED** `test_review_backend.py`에 API4의 필드 투영/직접 반환/DB 응답 없음/미확인과 SEC4의 소유 검사·제외를 넣고 실제 분자·분모·상한·출처를 검증한다. 남은 다른 API와 다른 가상 사용자의 분모가 바뀌지 않아야 한다. 게이트 이전에 하위 추출이 생략된 레포와 게이트 미지원 스택도 넣는다.
- [ ] **GREEN** Task 1 catalog의 B 옵션별로 실제 응답 형태를 검증해 `combine/item_final/var_score` 또는 `_units/compute`에 전달한다. gate의 판정이 바뀌면 같은 로컬 자료 범위에서 지원된 B 추출을 다시 수행한다. 미지원·부족 자료는 변수별 사유를 남긴다. `test_review_backend.py`와 `test_s2_was4_branches.py`를 두 버전에서 확인한다.

### Task 4: 프론트엔드 앱의 API·송수신·이벤트

**전담 파일**은 `lv-stat/service/s2/cat_fe.py`, 필요하면 새 `lv-stat/service/s2/review_frontend.py`, `lv-stat/service/tests/test_review_frontend.py`다. cat 모듈에 `apply_reviews`를 제공한다.

- [ ] **RED** `test_review_frontend.py`에 실제 호출에 묶은 method/path, 같은 API의 로딩과 실패 처리, 인라인/이름 있는 핸들러를 둔다. 한 파일의 일부만 선택하거나 웹·모바일 단위가 다를 때, 동일 경로 이미 계산됨, 자료가 모자란 미충족/제외도 검사한다.
- [ ] **GREEN** 기존 키 정규화와 프로젝트별 중복 기준으로 전체값, `keys_by_repo/mobile_keys_by_repo`, 미결 단위, 출처를 함께 갱신한다. 기존 BaaS·외부 SDK 키 구성도 유지한다. 신규 시험, `test_s2_fe_lists.py`, `test_s2_fe_mobile.py`를 두 버전에서 확인한다.

### Task 5: AI 연동·기법·기능·도구

**전담 파일**은 `lv-stat/service/s2/cat_ai.py`, 필요하면 새 `lv-stat/service/s2/review_ai.py`, `lv-stat/service/tests/test_review_ai.py`다. cat 모듈에 `apply_reviews`를 제공한다.

- [ ] **RED** `test_review_ai.py`에 호출별 제공자·종류, 같은 쌍의 중복, 정의된 기법과 실제 기능 진입점, PR/도구 흔적을 둔다. 같은 기술 import뿐인 자료에서 가상의 제공자가 생기지 않는지 확인한다. 회원과 레포를 나누어 기존/새 값과 미결 자료가 다른 입력을 사용한다.
- [ ] **GREEN** `pairs_by_repo/techs_by_repo/features_by_repo`, 개인 집합, 기존 LLM/ML 단계 및 도구 부가 자료를 지원된 근거에서만 갱신한다. 중복·잘린 자료·인정/미충족 후 남은 대기를 확인한다. 신규 시험과 `test_s2_ai_lists.py`를 두 버전에서 실행한다.

### Task 6: 운영·데이터 엔지니어링·데이터베이스·언어

**전담 파일**은 `lv-stat/service/s2/cat_{prog_deploy,de,db}.py`, 필요하면 새 `lv-stat/service/s2/review_data.py`, `lv-stat/service/tests/test_review_other.py`다. 기존 cat 모듈에 담당 범위의 `apply_reviews`를 제공한다.

- [ ] **RED** `test_review_other.py`에서 개인별 배포·DAG·정규 테이블·DB 깊이를 각각 연결한다. 누락된 DAG 목록·테이블·날짜와 일부만 판정한 레포·미지원/언어 기록을 넣고, 측정 가능한 값·확인한 0·자료 부족·기술 기록을 구별하는지 시험한다.
- [ ] **GREEN** 기존 S5에 관측된 의미 단위와 선택 근거만 적용하고 개인/레포별 값을 모두 갱신한다. L의 날짜·커밋처럼 누락된 원래 기록은 재수집 진단을 낸다. 신규 시험, `test_s2_dates.py`, `test_s2_partial.py`를 두 버전에서 확인한다.

### Task 7: 요청 원장·작업자·재분석 큐

**전담 파일**은 `lv-stat/service/worker.py`, 새 `lv-stat/service/{review_store,review_queue}.py`, `lv-stat/service/tests/test_review_worker.py`, 기존 `frontend/lib/server/lv-stat.ts`, 새 `frontend/lib/server/lv-queue-lock.ts`다. `drain_requests(dirs)`가 요청·작업 큐를 조정하고 `snapshot(dirs, job)`가 분석 시작 판을 고정한다. Task 10과 입출력을 맞추고 Task 8에는 카탈로그·관측·원장·요청의 파일 계약만 제공한다.

- [ ] **RED** `test_review_worker.py`에서 같은 요청 재전송/다른 본문, 두 관리자의 같은 판 경쟁, 저장 후 중단·큐 발행 후 중단·게시 후 중단, 계정 교체·20건 만원·구판 작업 진행·취소를 재현한다. Node 일반 회원 요청과 Python 보정 요청을 같은 임시 데이터 폴더에서 경합시킨다. 한 회원당 활성 작업 하나, 규칙 판·영수증·프로필의 일관성을 확인한다.
- [ ] **GREEN** namespace별 private 원장, fsync·교체, 사용자·본문까지 확인하는 요청 ID, 고정 후속 job ID, 기존 작업 복구 및 짧은 SQLite 큐 입장 잠금을 연결한다. 아직 자리가 없으면 saved 상태를 유지하고, 구판 작업이 끝난 후 필요한 최신 판을 한 번만 예약한다. 재시작해도 무한 재분석하지 않게 job·application·원장 상태를 대조한다. 처리 실패에서 원래 프로필을 보존한다. 신규 시험 및 `test_worker.py`를 두 버전에서 확인한다.

### Task 8: 관리자 전용 API

**전담 파일**은 새 `frontend/lib/server/lv-review.ts`, `frontend/app/api/lv-stat/admin/review/{members,items,variables,decisions}/route.ts`, `frontend/tests/lv-review-contract.spec.ts`, 기존 `frontend/playwright.contract.config.ts`다. Task 1 타입·fixture와 설계의 HTTP 계약을 구현한다.

- [ ] **RED** `npm run test:api-contract -- lv-review-contract.spec.ts`에 스위치 off·게스트·회원·데모·관리자, POST 출처·키·권한, 다른 회원/job/item/namespace, 링크·손상·잘못된 판, 중첩된 비공개 정보 누출, 옛 프로필을 넣는다. 중복 접수, 다른 본문, 요청 처리 뒤 재전송, 오프셋, 세 종류 명령의 영수증을 확인한다.
- [ ] **GREEN** 기존 인증·namespace·응답 도구와 파일 권한을 이용하고 읽기 DTO를 허용 필드로 직접 조립한다. memberId·jobId와 nullable 필드를 fixture에 대조한다. 요청만 같은 디렉터리의 임시 파일→배타적 발행으로 접수한다. 새 계약 시험·기존 `lv-stat-contract.spec.ts`·`npm run typecheck`를 실행한다.

### Task 9: 관리자 회원·근거·판정 화면

**전담 파일**은 `frontend/app/(features)/admin/page.tsx`, 새 `frontend/components/admin/lv-review-board.tsx`, `frontend/tests/lv-review-admin.spec.ts`다. HTTP와 타입은 Task 1 계약을 가져온다.

- [ ] **RED** `npm run test:e2e -- lv-review-admin.spec.ts`에서 두 회원을 바꾸고 B/F/A 근거를 열어 7개 카테고리 탐색, 필요 입력·관측 선택, 접수/대기/반영/취소를 조작한다. 자료 부족·구판·진행 중·이력·빈 목록·중복 클릭·느린 이전 회원 응답·다시 시도를 포함한다.
- [ ] **GREEN** 관리자 홈 링크·페이지네이션·선택/폼 상태·근거 링크·판정 결과 재조회·취소를 연결한다. 포커스와 로딩/오류 안내를 확인한다. 상호작용 시험은 합성 응답을 쓸 수 있다. 브라우저/서버가 필요한 시험은 포트와 소유권을 조율하고 위 시험·`npm run typecheck`를 확인한다.

### Task 10: 실제 분석 경로 연결·종단 검증

**전담 파일**은 `lv-stat/service/analyze.py`, `lv-stat/service/phase2.py`, `lv-stat/service/s2/{s2_final,calc,subset}.py`, `lv-stat/service/tests/test_review_integration.py`, 필요 시 새 `frontend/tests/lv-review-integration.spec.ts`다. 별도 웹 계약 파일 등록이 필요하면 Task 8 수렴 후에만 계약시험 설정을 편집한다. 먼저 각 담당 구현을 통합하고 기존 완료된 기능을 재작성하지 않는다.

- [ ] **RED** `test_review_integration.py`에 닫힌 합성 저장소와 S5 입력을 사용한다. 기존 사용자 경로 `worker.process → analyze → s2_final → phase2`를 따라 고정된 로컬 소스·실제 계산 단계로 B/F/A 각각의 판단 효과를 제어한다. 외부 수집만 대역 처리한다. 이전 판으로 이미 실행 중인 분석, no_trace, 2단계 시간 종료와 소스 생략은 개인 항목에 맞는 진단으로 남아야 한다.
- [ ] **GREEN** `analyze._repo`가 기존 공개 메타데이터에서 숫자 ID를 전달하고 원래 근거가 삭제되기 전 관측을 만든다. 고정 규칙을 최초 및 모든 가상 사용자에 전달해 로컬 단위에 다시 결속하고 실제 모듈의 `apply_reviews`로 집계한다. `calc.waiting/subset.held`는 해결된 단위와 해당 범위의 남은 대기를 가른다. 입력이 없는 옛 작업·프로필도 읽고, 규칙·프로필·관측별 application을 같은 job/판으로 게시한다. 영수증은 실제 결과를 확인한 뒤 전이한다.
- [ ] **종단** 합성 관리자 세션에서 실제 네 HTTP 경로와 작업자를 잇는다. ① B/F/A 연결→현재 회원 재분석→전체/기술별 값·출처 ② 동일 근거의 다른 회원 자동 적용→서로 다른 실제 집계 ③ 일부 문맥 변경→보류, 취소→다음 분석에서 제거 ④ 옛 프로필 요약→재수집과 계정 교체·늦은 작업의 덮어쓰기 방지를 확인한다. 정상 응답에서도 회원 DTO에 판정 자료가 새지 않는지 확인한다.
- [ ] **회귀** 신규 시험과 전체 서비스 시험(`PATTERN=test_*.py`)을 Python 3.12→3.10으로 실행한다. 프론트에서 `npm run typecheck`, `npm run test:api-contract -- lv-review`, `npm run test:e2e -- lv-review-admin.spec.ts`를 실행한다. 결과 및 실제 확인할 수 없는 사유를 보고서에 남긴 뒤 통합 검토한다. 단계별 테스트가 재현하는 것과 실제 회원의 구판 자료에서 아직 확인할 수 없는 항목을 구분한다.

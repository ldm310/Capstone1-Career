# LV 회원 응답과 관리자 진단 분리

2026-11-29 요청: 모름 정보는 일반 사용자에게 노출하지 않고 관리자만 볼 수 있게 한다. 화면 정리와 별개로 API 응답도 허용 목록으로 분리한다. 수동 보정의 공통 규칙/개인 근거 범위는 사용자 답변을 기다리며 이 작업에 포함하지 않는다.

## 범위
- 원본 프로필과 점수 계산 함수는 유지한다. raw profile 및 상세 점수는 내부 진단 자료다. 회원에게는 점수 표시·분석 자동 갱신에 필요한 공개 DTO만 준다.
- `GET /api/lv-stat/analysis`: 일반 회원은 공개 프로필을 받는다. ADMIN은 기존 원본을 받을 수 있다. 기존 인증된 본인 범위는 유지하며 다른 회원 id 조회를 새로 허용하지 않는다. 공개 프로필은 schema, login, jobId, analyzedAt, repos의 found/analyzed/failed, categories별 name/lv, v2 phase2만 포함한다. 내부 labels/method/namespace/subjectId, repos.notes, variables, 기술별 자료, unknown, usedTechs/detectable/aiTool을 보내지 않는다. schema/phase2는 기존 갱신을 위한 상태이며 화면에 설명 문구를 표시하지 않는다. null과 0을 구분한다. job 응답은 현재 요청 진행/재시도 계약을 유지한다.
- `GET /api/jobs/my-levels`: LV_STAT 회원 응답은 공고 식별·분류버전·source, 점수를 낸 행, sources, axes의 score/lines, reference, mapping의 status만 허용한다. 행은 keywordId/text/확인된 categoryCodes/usedCodes/score/referenceScore/referenceKind/evaluationKind/evaluatedAt 및 숫자인 categoryValues만 포함한다. unknownCodes/unknownAxes/unknownLines, labels/identityVerified/methodVersion/profileVersion/phase2, mapping.lines는 보내지 않는다. ADMIN에는 기존 내부 답을 줄 수 있다. RDS/DEMO 경로는 유지한다. 경쟁자 최소 3명·자신 제외·수치 계산은 바꾸지 않는다.
- `GET /api/lv-stat/mapping`: 기존 스위치/세션 검사 다음 ADMIN 검사. 로그인한 일반 회원과 데모는 403 `관리자만 접근할 수 있습니다.`. ADMIN 응답은 종전과 동일하다. file/report는 권한 확인 뒤 읽는다.
- 공개 DTO를 별도 타입으로 정의하여 내부 타입의 필수 unknown 등을 선택 필드로 약화하지 않는다. UI는 필요한 공개 필드만 의존한다. ADMIN의 더 넓은 답도 같은 UI에서 렌더링 가능하다.
- 모든 세션 응답은 private, no-store. 역할은 memberRole(current.id)로 서버에서 확인한다. 쿼리/본문/클라이언트 역할 값은 신뢰하지 않는다.
- 새 데이터 쓰기, 유료 호출, 패키지 변경, DB 쓰기 없음. 원본 진단을 삭제하거나 임의 점수를 만들지 않는다.

## 제한
이 작업은 기존 관리자 권한자가 기존 진단 API를 읽을 수 있게 유지하는 범위다. 모든 회원을 보는 새 관리자 목록·근거 보정 UI/처리는 별도 설계에서 다룬다. 이 변경만으로 수동 보정 기능 완료라고 보고하지 않는다.

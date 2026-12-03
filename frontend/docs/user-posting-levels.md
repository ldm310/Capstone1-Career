# 사용자·공고별 LV 저장 및 화면 검증

2026-11-22 로컬 검수 완료. BE·FE 브랜치 반영 대상이며 스테이징 배포 전이다.

기존 RDS public 스키마에 `career_lv_member`, `career_lv_analysis_source`,
`career_lv_posting_keyword_level`을 추가했다. 기존 채용공고와 profile 테이블은 수정하지 않는다.
스키마 생성 권한이 없는 기존 계정의 public CREATE 권한을 확인해 충돌 없는 접두어를 사용했다.
마이그레이션: `db/migrations/06-user-posting-levels.sql`.

회원 키는 현재 로그인 시스템(Next 서버 SQLite)의 세션 subject다. 기존 Spring profile.app_user의
숫자 ID와 임의로 연결하지 않는다. namespace로 로컬 검수·스테이징·운영의 ID 공간을 구분한다.
현재 RDS 데이터 namespace는 `local-review`, 더미 회원 subject는 `demo-user`다.

LV 기본 저장 단위는 카테고리가 아니라 **사용자 + 공고 + 역량 문장 ID + 분류 버전**이다.
문장 원문·카테고리·0~100 점수·근거 자료 ID·평가 방식·평가 시각을 같이 저장한다.
현재 더미 점수는 화면 확인용 0~100 스케일이며 실제 LV 산정 규칙을 변경하거나 확정한 것이 아니다.
기타·미분류·제외·검토 필요 문장은 더미 LV 대상에서 제외한다.

`GET /api/jobs/my-levels?jobId=...&version=...`는 세션으로 사용자 ID를 결정한다.
query의 userId는 사용하지 않는다. 비로그인·게스트는 401, 다른 회원은 자기 행만 받는다.
응답은 private/no-store. 분류 버전과 원문·카테고리가 현재 공고와 일치할 때만 표시한다.
DB가 연결되지 않거나 실패해도 공개 공고 내용은 계속 볼 수 있다.
브라우저에서 점수를 쓰는 공개 API는 제공하지 않으며 쓰기는 관리자 CLI에서만 수행한다.

더미 계정은 기존 `demo@career.dev` 로그인 계정을 사용한다.
GitHub와 PDF는 실제 다운로드·업로드 없이 `is_simulated=true`로 등록을 가정한다.
DEMO 평가와 CONFIRMED 평가를 구분하고, 더미 점수는 해당 더미 회원에게만 표시한다.
파란 비교 점수 역시 생성한 화면 검증값으로, 실제 지원자·합격자 평균이 아니다.

차트는 공고 요건이 있고 저장 LV가 있는 카테고리만 사용한다. 카테고리 내 문장의 단순 평균을
0~100 공통 축에 표시하며, 점 좌표의 반지름은 `평균 / 100 * 최대 반지름`이다.
중심 0, 바깥선 100, 20 단위 눈금을 사용한다. 파랑=비교 값, 초록=내 LV.
닫힌 다각형·반투명 채움·꼭짓점을 표시하며, 점에서 카테고리 평균을 확인할 수 있다.
카테고리 3개 미만은 다각형을 생략하고 간단한 수치로 표시한다. 미측정 카테고리를 0으로 바꾸지 않는다.
하단 카테고리 표와 막대바는 추가하지 않았다.

서버 환경설정(커밋 금지):

- CAREER_PROFILE_DATABASE_URL: RDS PostgreSQL 연결 문자열
- CAREER_PROFILE_CA_FILE: AWS 공식 RDS CA 번들 경로 (TLS 인증서 검증)
- CAREER_PROFILE_NAMESPACE: 배포 환경별 고유 namespace

관리자가 명시적으로 실행하는 초기화 도구:
`node scripts/setup-user-levels.mjs --env <기존 DB 설정 파일> --apply --seed-demo --configure-local`.
도구는 현재 세션을 생성하거나 실사용자 점수를 수정하지 않는다. 기존 CONFIRMED 행도 덮어쓰지 않는다.
프로덕션 자동 실행 작업에 포함하지 않는다.

검증: 실제 RDS 저장 조회, 재조회 일관성, 공고 간 차이, 구버전 미노출, 익명 401,
다른 회원의 userId 위조 격리, 실제 SVG 반지름 비율, 모바일 너비, 공개 공고 회귀 및 접근성.
실제 RDS 통합 검증은 RUN_RDS_LV_TESTS=1로 명시적으로 켠다.

## 2026-11-23 화면 간소화

- 공고 내용·역량 분석은 URL의 view로 전환하는 실제 탭이다. 해시·스크롤 이동을 제거했다.
- 선택된 탭의 내용만 마운트한다. 공고 내용 탭에서는 개인 분석 API를 호출하지 않는다.
- 역량 분석의 문장별 LV 목록·반복 설명·원문 조회 버튼과 안내를 제거했다. 저장 데이터와 API는 유지한다.
- 차트 점은 즉시 나타나는 LV 툴팁을 제공한다. 키보드 포커스·Enter·Escape·터치도 지원한다.
- 공고 본문의 줄간격, 항목 간격, 여백을 줄였다. 근무지, 접수, 기업 정보는 펼쳐서 표시한다.
- 이번 화면 조정은 로컬 검수 중이며 원격 브랜치에는 아직 반영하지 않았다.

## 2026-11-28 스테이징 LV 서비스(분석 결과로 계산한 LV)

- 서버 설정 `CAREER_LV_STAT=on`(스테이징 웹만, `deploy/web/deploy.sh`)이면 `GET /api/jobs/my-levels`는 그 회원의 분석 결과 파일(`<CAREER_DATA_DIR>/lv-stat/profiles/`, 형식은 `lv-stat/service/CONTRACT.md`)을 먼저 읽는다. 있으면 저장된 LV(RDS)를 읽지 않고 공고 문장마다 그 자리에서 점수를 계산해 같은 모양으로 준다. DB에는 쓰지 않는다.
- 결과 파일이 없으면, 그리고 스위치가 꺼진 운영과 데모 계정은 지금처럼 RDS를 읽는다(`source: "RDS"`).
- 분석 결과로 계산한 답은 `source: "LV_STAT"`이다. 행마다 `usedCodes`(점수를 낸 카테고리, 레이더는 이 축에만 값을 놓음)가 있고 `referenceScore`·`referenceKind`는 null(파란 선 없음), `evaluationKind`는 `CONFIRMED`, `evaluatedAt`은 분석 시각이다. 답에는 `labels`(화면의 라벨 한 줄: 2단계 규칙 · LLM 보충 끔 · 제안 기준 · 본인 확인 안 됨), `identityVerified: false`, `methodVersion`(결과 파일의 method)이 더 있고, `sources`는 분석한 GitHub 계정 하나다.
- 공고 화면: LV_STAT 답은 맞는 행이 없어도 자료 1개로 세서 빈 차트와 라벨을 보인다('분석 자료 미등록'이 아님). RDS 답은 지금처럼 맞는 행이 있을 때만 쓴다. 분류 버전이 없는 공고는 분석 결과(`GET /api/lv-stat/analysis`의 profile)가 있으면 자료 1개로 센다. 2판에서 바뀜(아래).

## 스테이징 LV 서비스 2판의 공고별 점수 (2026-11-29 회원 응답 기준)

`CAREER_LV_STAT=on`이면 `GET /api/jobs/my-levels?jobId=…[&version=…]`는 로그인한 본인의 프로필(1판·2판)과 공고 줄 매핑 기록(`lv-stat/lines/`)으로 그 자리에서 점수를 계산한다. 이 응답의 `source`는 `LV_STAT`이다. 세션 확인과 입력 검사가 먼저이며, 비로그인·게스트는 401, 입력 오류는 400이다. 응답은 `private, no-store`다.

- `jobId`는 200자 이하이고 `version`은 생략하거나 비어 있지 않은 160자 이하 문자열로 보낸다. `LV_STAT`은 요청한 버전을 `taxonomyVersion`에 돌려주며, 생략하면 `""`다.
- 프로필이 없거나 스위치가 꺼졌거나 공유 데모 계정이면 저장 점수(`source: "RDS"`)를 조회한다. 이 경로에는 분류 버전이 필요하다. 버전이 없으면 400, 저장소가 연결되지 않았으면 503, 조회 실패는 502다.

### 회원이 받는 공고 점수

- `levels`에는 점수가 하나라도 있는 줄마다 한 행이 있다. `keywordId`는 줄 키이고 `text`는 `""`다. `categoryCodes`·`usedCodes`에는 점수를 낸 카테고리만, `categoryValues`에는 그 값 × 20인 정수(0~100)만 들어간다. 확인된 0도 포함한다. `score`는 확인된 값의 평균 × 20을 반올림한 정수다. `referenceScore`·`referenceKind`는 null, `evaluationKind`는 `CONFIRMED`, `evaluatedAt`은 분석 시각이다.
- `sources`는 본인의 분석에 사용한 GitHub 자료다. `axes`에는 값을 아는 줄이 있는 카테고리만 들어가며, 축마다 `score`(그 줄들의 카테고리 값 평균 × 20을 반올림한 정수)와 `lines`(그 줄 수)를 준다. `mapping`에는 `status`만 있다. 공고가 매핑 색인에 있으면 `mapped`, 아직 없으면 `not_mapped_yet`이다.
- `reference`는 같은 네임스페이스에서 그 공고에 지원 기록이 있는 다른 회원의 2판 프로필로 계산한다. 본인·게스트·데모·본인과 같은 GitHub 계정은 제외하고, GitHub 계정별로 가장 최근 분석을 사용한다. 공고의 모든 축에 값이 있는 사람이 3명 이상이면 종류(`APPLIED_MEMBERS`), 인원수(`count`), 축별 평균(`axes`)만 제공한다. 그 밖에는 null이다. 지원자 조회가 실패해도 본인 점수는 제공한다. 공고별 후보 목록은 60초 동안 재사용하며 지원에 성공하거나 분석을 삭제하면 즉시 무효화한다.

### 계산 원본과 관리자 진단

서버의 원본 행은 줄에서 재는 모든 `categoryCodes`를 담고 모름은 `unknownCodes`와 `categoryValues`의 null로 기록한다. 축에 일부 모름인 줄이 있으면 `unknownLines`로 세고, 줄이 모두 모름인 카테고리는 `unknownAxes`에 둔다. 원본에는 제외한 줄까지 센 `mapping.lines`, 내부 라벨(`labels`)과 본인 확인 여부(`identityVerified`), 계산 방식(`methodVersion`)과 프로필 판(`profileVersion`), 기술별 계산 상태(`phase2`)도 있다. 1판 프로필에서 특정 이름·갈래·종류·AI 도구로 재야 하는 카테고리는 모름이고 `phase2`는 null이다.

서버가 세션 회원의 관리자 역할을 확인하면 본인의 공고 점수 응답에 이 진단 자료를 담는다. 일반 회원과 역할 확인에 실패한 세션에는 위의 회원 응답을 준다. 역할 오류는 이름만 기록한다. [작업자·웹 계약](../../lv-stat/service/CONTRACT.md)

### 공고 화면

- 회원이 공고의 역량 분석 탭을 열면 화면은 `my-levels`를 조회한다. 공고 문장 응답에 분류 버전이 있을 때만 `version`을 붙인다. `LV_STAT`은 공고 줄 기록에 따른 점수를 그대로 쓰고, RDS는 현재 공고의 문장·카테고리와 일치하는 행만 표시한다. 화면은 503과 버전 없이 조회한 400을 자료 없음으로 처리하고, 다른 조회 오류에는 재시도 안내를 표시한다. `LV_STAT` 결과가 있으면 키워드 조회 실패나 분류된 문장이 없다는 안내를 생략한다.
- 레이더는 회원 응답의 `axes` 순서를 화면의 카테고리 순서로 맞추고 `axes[c].score`를 표시한다. 범례에는 `내 LV`를, 공개 가능한 평균이 있으면 `경쟁자 평균(n명)`도 표시한다. SVG 접근성 설명은 축 이름과 내 LV, 공개된 경쟁자 평균을 읽어 준다. 축이 1~2개면 같은 점수를 글로 보여 준다.
- 축이 있고 비교 평균이 없으면 `경쟁자가 3명 이상이면 비교선이 보입니다`라고 안내한다. 축이 없으면 빈 결과 안내를, 매핑 전이면 `이 공고의 요건 줄은 아직 매핑 전이에요.`도 표시한다. 모름 개수, 내부 라벨, 기술별 계산 진행 안내는 관리자 진단에 해당하며 이 화면의 본문·범례·접근성 설명에서 생략한다.

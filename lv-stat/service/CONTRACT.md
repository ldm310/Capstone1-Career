# 스테이징 LV 서비스 약속 (2026-11-27 첫 판, 2026-11-28 보완)

웹(Next.js)과 분석 작업자(Python)가 같은 EC2에서 파일로 주고받는 형식이다. 결정 배경은 [../CLAUDE.md](../CLAUDE.md)의 '스테이징 LV 서비스'.

## 공개 계정 전체 분석 (2026-12-02)

- `/analysis`와 로그인한 `/comparison`의 GitHub 입력은 개인 계정 URL이다. 선택적인 계정 탭 쿼리는 정규화하고 저장소·파일 경로, 외부 호스트, 인증정보, 포트, 제어문자는 거절한다. 실제 계정 작업 API에 연결하며 PDF는 별도로 등록한다.
- 소유 공개 레포 전체 페이지와 작성한 공개 커밋·PR 전체 검색에서 프로젝트를 찾는다. 본인 기여가 있는 포크·팀·조직·다른 소유자 레포도 후보에 넣으며, 40개/3페이지 제한은 없다. 작성 PR의 공개 head/base도 보완한다. 알려진 후보는 기본/main/develop/dev 브랜치에서 실제 본인 기여를 확인한다.
- GitHub 검색 1,000건 제한은 시간 구간 분할로 처리한다. 검색 응답이 불완전하면 같은 페이지를 1·2·4초 뒤에 다시 조회한다. 계속 불완전하면 확인된 날짜 범위를 더 나누고 고유 항목 수를 정상 응답의 총계와 대조한다. 최초 검색부터 불완전하면 한 건씩 조회해 양끝과 총계를 확인한다. 양끝을 확인할 수 없거나 한 초까지 나눠도 검색이 잘리는 경우, 페이지 누락·중복·총계 불일치는 분석 실패로 처리한다. API 호출 한도는 같은 페이지에서 기다렸다가 재시도한다. API가 찾지 못하는 외부 비기본 브랜치 전용·미색인·삭제·비공개 기여는 계정 URL만으로 보장할 수 없다.
- 기본 작업은 전체 시간 상한 없이 1·2단계를 끝낸다. 운영자가 명시적으로 `--max-minutes N`을 주면 전체 예산 초과 시 실패 처리하며 부분 결과를 완료로 게시하지 않는다. 개별 HTTP/git 제한, 무진행 자식 1,800초 보호, 메모리 400/512MB와 디스크 하한 2GiB는 유지한다.
- 작업자 내부 `fullAccount: true` 요청의 검색 목록·완료한 clone·색인은 원자적으로 저장하고 재시작 시 검증해 이어 간다. 저장소별 색인의 SHA-256이 성공 시 기록한 값과 다르거나 그 기록이 없으면 해당 저장소를 재색인한다. 브랜치마다 같은 경로의 실제 파일 판을 읽고, 상속된 본인 줄·커밋·같은 API는 한 번 센다. 규칙 단계는 다시 계산할 수 있고, 2단계는 비공개 초안과 완료한 묶음에서 재개한다. 성공·복구 불가능한 실패는 작업 폴더를 정리한다.
- 새 작업은 기술별 계산까지 `running`이다. 관리자 관측 → 완성된 프로필 → 요청 `done` 순서로 게시한다. 실행 중 이전 프로필을 새 완료 결과로 표시하지 않는다. 기본 분석의 `repos.found`는 조회 후보, `repos.analyzed`는 지원 브랜치에서 본인 커밋을 확인해 계산한 레포 수다. 빈 레포·기여가 없는 후보는 점수에서 제외한다.
- 화면의 첫 상태 조회가 실패하면 오류와 `상태 다시 확인`을 표시하고 5초 간격으로 GET을 재시도한다. 세션 만료는 이전 오류를 지우고 로그인 안내를 표시한다. 상태 재조회는 분석 요청을 생성하지 않는다.
- 아래 유한 시간 예산·98개 가상 묶음·완료 뒤 별도 phase2 상태는 구판 작업과 테스트의 호환 설명이다. 새 전체 계정 작업에는 해당 제한을 적용하지 않고 모든 기술 묶음을 처리한다. 레포의 실제 읽기·계산 실패와 서버 자원 부족은 별도 실패이며 완전한 분석으로 포장하지 않는다.

## 폴더

- 웹의 `CAREER_DATA_DIR`(스테이징 `~/career-data-staging`) 아래 `lv-stat/`를 쓴다. 작업자는 `--data-dir <CAREER_DATA_DIR>/lv-stat`로 받는다.
  - `jobs/<jobId>.json`: 분석 요청 한 건. 웹이 만들고(`queued`), 본인이 등록을 수정하거나 삭제할 수 있다. 시작 전 수정은 같은 요청을 바꾸고, 진행 중 수정은 기존 분석을 취소한 뒤 새 요청을 만든다. 웹과 작업자는 같은 큐 잠금으로 취소와 결과 게시를 조정한다.
  - `profiles/<profileKey>.json`: 사람마다 마지막 분석 결과. 작업자가 쓰고 웹은 분석 삭제 시 제거한다.
  - `deleted/<profileKey>.json`: 웹이 기록하는 마지막 삭제. 삭제한 요청의 생성 시각까지 이전 요청을 제외한다. 작업자는 진행 중에도 이 기록을 확인해 취소된 작업과 임시 자료를 정리하며 결과를 게시하지 않는다.
  - `work/`: 작업자의 임시 폴더(받은 레포). 분석이 끝나면 지운다.
- `profileKey` = `sha256(namespace + ":" + subjectId)`의 16진수 앞 32자.
- 모든 쓰기는 같은 폴더의 임시 파일에 쓴 뒤 `rename`으로 바꾼다(반쯤 쓴 파일을 읽지 않게). 임시 파일 이름은 `.`으로 시작하고 양쪽 모두 읽지 않는다.
- 요청·결과 파일은 소유자만 읽고 쓴다(0600). `lv-stat/`와 그 안의 `jobs/`·`profiles/`·`work/`는 0700이다(웹은 mode 0700으로, 작업자는 systemd `UMask=0077`로 만들고, 배포 스크립트가 `lv-stat/`를 배포마다 0700으로 맞춘다). 웹과 작업자는 같은 OS 사용자로 돈다.
- `jobId`는 서버가 만든 uuid v4(소문자)다. 양쪽 모두 이 모양이 아닌 파일 이름은 읽지 않는다.

## jobs/<jobId>.json

웹이 만들 때:

```json
{"id": "<uuid v4>", "namespace": "staging", "subjectId": "<로그인 사용자 id>", "login": "<GitHub 아이디>",
 "input": "<사용자가 넣은 주소>", "status": "queued", "createdAt": "<ISO 8601>"}
```

선택 헤더 `X-Analysis-Request-Id`에 유효한 UUID v4가 오면 웹이 요청의 선택 필드 `clientRequestId`로 보존한다. 실제 작업 `id`와 파일명은 서버가 생성한다. 이 필드는 권한에 쓰이지 않으며 본인 작업 조회에만 포함한다. 헤더 없는 기존 클라이언트와 작업 파일은 그대로 호환한다.

- POST 응답이 유실되면 이전 완료 결과를 숨기고 제출 식별자와 GitHub 계정(대소문자 무시)이 모두 같은 새 작업을 찾는다. 409는 이미 있는 해당 회원의 작업을 따라가되 이전 완료 작업은 제외한다. 적합한 정상 GET 세 번 연속 접수 기록이 없으면 확인을 끝내고 수동 재시도를 표시한다. 실패한 GET은 이 연속 횟수를 초기화한다. 자동으로 POST를 재전송하지 않는다. 실제 queued/running을 확인한 뒤의 진행 조회에는 전체 시간·횟수 제한이 없다.

작업자가 더하는 칸: `status`(`queued` → `running` → `done` | `failed`), `stage`(사람이 읽는 한국어 단계 이름), `progress`(`{"done": n, "total": m}`, 없으면 null), `startedAt`, `finishedAt`, `error`(실패 이유 한 줄, 한국어. 실패일 때만 있고 null로 쓰지 않는다), `profileKey`(done일 때).

- 쓰는 차례: 작업자는 프로필을 먼저 다 쓴 뒤에 요청을 `done`으로 바꾼다. 그래서 웹이 `done`을 본 때에는 그 요청의 프로필(`jobId`가 같음)이 이미 있다.
- 읽는 차례: 웹(`GET /api/lv-stat/analysis`)은 요청을 먼저, 프로필을 나중에 읽는다(함께 읽으면 `done`인 요청과 옛 프로필이 올 수 있다). 분석 칸은 요청이 `done`인데 프로필의 `jobId`가 그 요청이 아니면(없거나 다른 분석의 것) 끝나지 않은 것으로 보고 같은 간격(5초)으로 3번 더 읽는다(「Claude 임시값」). 그래도 다르면 읽기를 멈추고 `분석 결과를 불러오지 못했어요.`를 보인다. 결과를 기다리는 동안(요청이 done인데 결과가 그 요청의 것이 아니어서 더 읽는 3번) GET이 401이면 로그인 안내, 404면 칸을 그리지 않고 기다림을 바로 끝낸다(요청과 결과를 비우고 더 읽지 않는다). 그 밖의 200이 아닌 답, 모양이 맞지 않는 200(JSON이 아님 등), 연결 끊김은 더 읽는 3번 중 하나로 세고 그 글(끊김·모양이 다름은 `연결을 확인해 주세요.`)을 보이며 계속 읽는다. 3번을 다 써도 결과가 오지 않으면 읽기를 멈추고, 마지막 답이 실패였으면 그 글을, 아니면 `분석 결과를 불러오지 못했어요.`를 보인다. 칸에 다른 기다림을 더하는 작업도 이 규칙(401·404만 끝냄)을 따른다. 분석을 요청했는데 409면 그 글을 보이고 곧바로 한 번 읽어 진행 중인 요청을 따라간다. 그 글은 따라간 요청이 끝나거나(done·failed) 실패한 읽기의 글이 보이면 지워, 위의 글들을 가리지 않는다. 2판 결과가 `phase2: "running"`이면 요청이 `done`이어도 30초마다 다시 읽는다(최대 24번, 「Claude 임시값」 2단계 상한 10분 + 2분). 그사이 401·404만 기다림을 끝내고, 그 밖의 200이 아닌 답·모양이 다른 200·연결 끊김은 24번 중 한 번으로 세고 그 글을 보인다(요약은 유지한다). 이 기다림은 결과가 그 요청의 것일 때만이다(아니면 위의 3번). 24번을 다 써도 그 결과가 `running`이면 자동으로 읽기를 멈춘다. 실패한 읽기는 결과를 바꾸지 않으므로 마지막 읽기가 실패였어도 같고, 그 글도 그대로 보인다. 작업자는 밀린 1단계 요청을 먼저 돌리므로 2단계가 12분보다 늦게 끝날 수 있다. 새로 고치면 첫 읽기부터 다시 24번 더 읽는다.
- 웹은 있는 프로필 파일을 모양(아래 형식, 그 사람의 것인지 포함) 때문에 버리면 서버 기록에 `LV profile ignored` 한 줄을 남긴다(경로·내용은 남기지 않음). 첫 배포에서 두 쪽 약속이 어긋나면 보이게 하려는 것이다. 웹은 `lv-stat-profile/1`과 `/2`를 모두 읽는다. 2판은 웹이 읽는 칸(`dictVersion`·`phase2`·`usedTechs`·`detectable`·`aiTool`, 카테고리마다 `byTech`·`byKind`·`byBranch`, L이 아닌 카테고리의 `byLanguage`, 그 안의 `lv`)만 모양을 본다. `aiTool`은 `prStage`(0~5 정수)와 `trace`(`true`·`false`·`null`)다. `trace`가 `null`이면 작업자가 AI 도구 흔적을 확인하지 못했다는 뜻이다(약한 흔적만 있어 LLM 확인을 기다리는 등). `trace` 칸이 없거나 `prStage`가 `null`이면 버린다(2026-11-29 고침, 약속 C3: 확인하지 못한 흔적을 '없음'으로 읽어 거짓 0을 내지 않게 `null`을 더함).
- 작업자가 다시 시작하면 유효한 전체 계정 요청은 `queued`로 복구하고 중간 자료를 이어 쓴다. 동일 진행 지점에서 본체가 연속 세 번 비정상 종료되면 해당 요청을 실패로 닫고 다음 회원의 요청을 처리한다(작업자 내부 임시 기준). 새 진전과 정상 SIGTERM은 연속 횟수를 초기화한다. 구판의 복구할 수 없는 요청도 실패로 닫는다.

- 단계 이름: `레포 찾기` · `레포 받기` · `색인` · `규칙 적용` · `계산` · `기술별 계산` · `GitHub 호출 한도 대기` · `분석 재개 대기` · `끝` · `실패`. 아직 단계가 없는 요청은 웹에서 `대기`로 표시한다.
- 전체 계정 작업의 `running` · `GitHub 호출 한도 대기`에서 작업자는 단계와 건수를 함께 저장한다. 명시적 `progress: null`은 레포 찾기 중 대기다. 안전한 정수 `0 <= done < total`이면 색인 중 대기이며, 한도가 풀리면 같은 단계의 처리를 이어간다. 건수가 누락되거나 유효하지 않으면 웹은 어느 단계에서 멈췄는지 표시하지 않는다. `queued` · `분석 재개 대기`에 남은 이전 건수도 현재 진행의 근거로 쓰지 않는다.
- 작업자는 한 번에 하나만 돌리고, `createdAt`이 이른 것부터 집는다.
- 웹은 사용자마다 `queued`·`running`인 요청을 하나만 두고, 전체 `queued`가 20건이면 더 받지 않는다(「Claude 임시값」).
- 데모 계정(여럿이 함께 쓰는 공개 로그인)은 분석을 요청하지 못하고, 공고 화면도 프로필을 읽지 않는다(「제안」: 결과는 넣은 사람에게만 보인다). 회원의 2판 결과는 그 회원이 지원한 공고의 경쟁자 평균에 이름 없이 들어간다(3명 이상일 때, 사용자 결정 2026-12-03). 분석 칸이 이를 한 줄로 알린다.

## profiles/<profileKey>.json

2판(`lv-stat-profile/2`, 2026-11-29)이다. 1판 칸은 모두 그대로이고(`schema`·`method`만 2판 값) 2판 칸이 더 있다. 작업자는 2판만 쓴다. 옛 1판 프로필(`lv-stat-profile/1`, `method` `lv-stat-s2-20261127`)에는 2판 칸이 없고, 웹은 그것도 계속 읽는다(줄 점수는 아래 '공고 줄 점수'의 1판 규칙). 아래 예시는 1단계 프로필이다. `byKind`는 정의의 그 카테고리 종류를 모두 쓰지만 예시에는 일부만 적었다.

```json
{
  "schema": "lv-stat-profile/2",
  "method": "lv-stat-s2-20261128",
  "labels": ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
  "namespace": "staging", "subjectId": "...", "login": "...", "jobId": "...", "analyzedAt": "<ISO 8601>",
  "repos": {"found": 12, "analyzed": 11, "failed": 1, "notes": ["..."]},
  "dictVersion": "2026-11-28.1",
  "phase2": "running",
  "usedTechs": [],
  "detectable": {},
  "aiTool": {"prStage": 0, "trace": false},
  "categories": {
    "L": {"name": "프로그래밍 언어 활용", "lv": 3.3, "unknown": 0, "languages": {"Java": 3.3, "Python": 2.0}, "best": "Java",
          "variables": {"prog.commits:Java": {"value": 120, "stage": 3, "unknown": false},
                        "prog.lines:Java": {"value": 8000, "stage": 4, "unknown": false},
                        "prog.period:Java": {"value": 90, "stage": 3, "unknown": false},
                        "prog.commits:Python": {"value": 20, "stage": 2, "unknown": false},
                        "prog.lines:Python": {"value": 900, "stage": 2, "unknown": false},
                        "prog.period:Python": {"value": 10, "stage": 2, "unknown": false}},
          "byTech": {}, "byKind": {"language": {"lv": 3.3, "unknown": 0, "repos": 0}}, "byBranch": {}},
    "O": {"name": "운영 배포", "lv": 1.5, "unknown": 0,
          "variables": {"deploy.repos": {"value": 1, "stage": 1, "unknown": false},
                        "deploy.period": {"value": 20, "stage": 2, "unknown": false}},
          "byTech": {}, "byKind": {"cloud": {"lv": null, "unknown": 0, "repos": 0}, "ci": {"lv": null, "unknown": 0, "repos": 0}}, "byBranch": {}, "byLanguage": {}},
    "B": {"name": "백엔드 개발", "lv": 2.0, "unknown": 2, "note": "백엔드 게이트 통과 레포 1개",
          "variables": {"backend.gate": {"value": 1, "stage": null, "unknown": false},
                        "backend.login": {"value": 3.0, "stage": null, "unknown": false},
                        "backend.was": {"value": 2.0, "stage": null, "unknown": false},
                        "backend.api": {"value": null, "stage": null, "unknown": true},
                        "backend.log": {"value": 0.5, "stage": null, "unknown": false}},
          "byTech": {}, "byKind": {"backend_framework": {"lv": null, "unknown": 0, "repos": 0}},
          "byBranch": {"async": {"lv": null, "unknown": 0, "repos": 0}, "batch": {"lv": null, "unknown": 0, "repos": 0},
                       "realtime": {"lv": null, "unknown": 0, "repos": 0}, "external": {"lv": null, "unknown": 0, "repos": 0}}, "byLanguage": {}},
    "E": {"name": "데이터 엔지니어", "lv": 0.0, "unknown": 0,
          "variables": {"dataeng.dags": {"value": 0, "stage": 0, "unknown": false},
                        "dataeng.period": {"value": 0, "stage": 0, "unknown": false}},
          "byTech": {}, "byKind": {"data_platform": {"lv": null, "unknown": 0, "repos": 0}}, "byBranch": {"dataplatform": {"lv": null, "unknown": 0, "repos": 0}},
          "byLanguage": {}},
    "D": {"name": "데이터베이스", "lv": 2.7, "unknown": 0,
          "variables": {"database.depth": {"value": 3, "stage": 3, "unknown": false},
                        "database.tables": {"value": 5, "stage": 2, "unknown": false},
                        "database.period": {"value": 60, "stage": 3, "unknown": false}},
          "byTech": {}, "byKind": {"rdbms": {"lv": null, "unknown": 0, "repos": 0}, "nosql": {"lv": null, "unknown": 0, "repos": 0}}, "byBranch": {}, "byLanguage": {}},
    "F": {"name": "프론트엔드 앱", "lv": 0.0, "unknown": 1,
          "variables": {"api_calls": {"value": 0, "stage": 0, "unknown": false},
                        "data_io": {"value": null, "stage": null, "unknown": true},
                        "events": {"value": 0, "stage": 0, "unknown": false}},
          "byTech": {}, "byKind": {"frontend_framework": {"lv": null, "unknown": 0, "repos": 0}},
          "byBranch": {"external": {"lv": null, "unknown": 0, "repos": 0}, "mobile": {"lv": null, "unknown": 0, "repos": 0}}, "byLanguage": {}},
    "A": {"name": "AI 기술", "lv": 0.0, "unknown": 0,
          "variables": {"ai.integrations": {"value": 0, "stage": 0, "unknown": false},
                        "ai.techniques": {"value": 0, "stage": 0, "unknown": false},
                        "ai.features": {"value": 0, "stage": 0, "unknown": false}},
          "byTech": {}, "byKind": {"llm_api": {"lv": null, "unknown": 0, "repos": 0}},
          "byBranch": {"llm": {"lv": null, "unknown": 0, "repos": 0}, "ml": {"lv": null, "unknown": 0, "repos": 0}, "finetune_serving": {"lv": null, "unknown": 0, "repos": 0},
                       "mlops": {"lv": null, "unknown": 0, "repos": 0}, "vision": {"lv": null, "unknown": 0, "repos": 0}}, "byLanguage": {}}
  }
}
```

1판 칸:

- `lv`: 0.0~5.0(소수 첫째 자리). 그 카테고리의 변수가 모두 모름이면 `null`(판정 불가).
- `unknown`: 그 카테고리에서 확인하지 못한 변수·항목 수('모름 n개').
- `B`에는 `note`(한 줄 설명, 예: `백엔드 게이트 통과 레포 없음`, `백엔드 게이트를 판정하지 못함(LLM 보충 끔)`)가 더 있을 수 있다. 웹은 모르는 칸을 무시한다.
- `L.best`: 가장 높은 언어. 언어가 하나도 없으면 `null`.
- LLM 보충을 끈 판에서는 LLM 확인을 기다리는 변수를 '모름'으로 센다. 확인된 값이 0이면 평균에서 빼고, 0보다 크면 확인된 만큼으로 단계를 매긴다.
- `languages`: 언어 이름(GitHub Linguist 이름: `Java`, `Kotlin`, `Python`, `JavaScript`, `TypeScript`, `Go`, `C`, `C++`, `C#`, `Swift`, `Dart`, `Ruby`, `PHP`, `Rust`, `Scala` 등) → 그 언어의 LV.
- 팀 카테고리 코드 Q·S·H는 재지 않으므로 칸이 없다.

2판 칸(약속 C3, 2026-11-29):

- `method`: 2판은 `lv-stat-s2-20261128`이다(2단계 규칙 고침 5가지로 F 값 등이 바뀜). 1판은 `lv-stat-s2-20261127`이다.
- `dictVersion`: 분석에 쓴 정의 파일(`defs/techs.json`)의 `dictVersion`이다. 작업자는 정의 파일을 읽지 못하면 분석을 시작하지 않는다(요청 실패).
- `phase2`: 기술별 계산 상태. 재시작 시 검증 가능한 상태는 이어 돌며 상태가 소실된 구판의 `running`만 `skipped`로 바뀐다.
  - `running`: 1단계가 끝났고 2단계가 기다리거나 도는 중이다. 2단계가 이미 기록한 칸은 읽을 수 있다.
  - `done`: 2단계가 끝났다.
  - `cut`: 구판 2단계가 명시된 시간/묶음 상한에 닿은 기록. 새 전체 계정 작업은 이 상한으로 자르지 않는다.
  - `skipped`: 1단계만 돌렸거나, 꼬리표나 값싼 계산이 실패했으면 1단계 값이 남는다. 복구할 중간 상태가 없거나 구판 2단계를 자르는 데 실패했으면 그때까지 프로필에 기록한 기술별 칸이 남는다.
- `usedTechs`(내 줄에서 쓴 기술의 정규 이름)·`detectable`(카테고리마다 작업자가 잴 수 있는 이름)은 2단계 꼬리표가 채운다. 1단계와 `skipped`에서는 `[]`·`{}`다. 1단계는 내 줄의 의존성·import를 아직 읽지 않았기 때문이다.
- `aiTool`: `prStage`는 검증된 AI PR 수의 단계(0~5 정수, 값이 없으면 0)다. `trace`는 AI 도구 흔적이 있으면 `true`, 없으면 `false`, 작업자가 확인하지 못했으면 `null`이다.
- `githubSupplement`는 GitHub Haiku 보충을 켠 분석에서 보관한다. `status`에는 완료(`complete`), 일부 미확정(`partial`), 설정·SDK 누락(`invalid_budget`, `no_key`, `no_sdk`) 또는 중단(`interrupted`)을 기록한다. `calls`는 이번 실행의 새 요청 수, `reused`는 기존 장부 항목을 다시 확인한 횟수다. `candidates`는 관측 대상 수, `accepted`는 검증한 판정 수, `applied`는 1단계 집계기가 실제 반영한 대상 수다. `reasons`는 고정된 원인 코드별 건수다. 현재 단위에 결속되지 않았거나 집계기가 추가 근거를 요구한 모델 판정은 `application_needs_evidence`, 반영 후 후보가 남은 대상은 `remaining_candidates`로 센다. 프로필 라벨에는 반영한 판정 수를 표시한다.
- 작업자는 관리자 직접·공통 결정을 우선 적용하고 남은 본인 근거에 고정 모델 `claude-haiku-5-5`를 사용한다. 스위치 `LV_GITHUB_LLM_ENABLED=on`, 양수 `LV_GITHUB_LLM_BUDGET_USD`, 키와 SDK가 필요하다. 비용 장부는 작업 폴더 밖 `github-llm/github-llm.sqlite3`에 두며, 같은 범위·근거·요청의 확정 결과는 재사용한다. 응답 미확인 예약은 상한액으로 유지한다.
- 작업 폴더의 `github-llm-verdicts.json`은 고정 출처와 정규화 판정을 결속한다. 기술별 계산은 이 파일과 전체 관측으로 현재 부분집합의 단위를 다시 검사한다. 2단계 체크포인트가 파일의 내용을 검증한다.
- 관리자 관측의 `applications`와 관리자 명령 원장은 기존 보정 전용이다. `modelApplications`는 2단계가 끝난 관측에 게시한다. 원소는 `itemId`, `decisionId`(`llm-`과 SHA-256 해시), `revision`(1), `source`(`llm`), `effect`(`applied` 또는 `needsEvidence`), `variableId`, `optionId`를 담는다. `scopeModelApplications`의 원소는 `scopeKey`를 더한다. 부분 반영 항목은 `hasRemainingCandidates`로 남고 관리자는 직접 보정할 수 있다. 모델 이력의 `canRevoke`는 false다.
- `memberEvidence`는 새 2판 분석에서 선택적으로 보관하는 회원 근거다. 1단계의 규칙·관리자·모델 판정을 반영한 final을 프로필 측정값과 대조해 쓰며 2단계에도 같은 분석의 내역을 보존한다.
  - 현재 변수에 모델 판정을 실제 적용한 경우 `variables[변수].sources`에 `["llm"]`을 기록한다.
  - 최상위에는 `schema`(`lv-stat-member-evidence/1`), 해당 프로필의 `jobId`·`analyzedAt`, 허용 변수 id를 키로 하는 `variables`가 있다. 작업과 시각이 모두 같은 프로필에서 읽는다.
  - 변수마다 `aggregation`(`sum|union|period|average|maximum|score|gate`), `availability`(`available|partial|unavailable`), `repositories`(`[{name,value}]`)를 쓴다. 이름은 공개로 확인된 양의 GitHub 저장소 ID와 같은 메타데이터에 있던 정식 이름이다. 날짜 구간·고유 단위·평균은 저장소 관측값을 전체 집계 방식으로 검산한다. 확인한 0과 보관되지 않은 자료를 구분한다.
  - AI 기법의 선택적 `parts`는 `{llm,ml}` 개수다. 백엔드 네 점수 성분에는 선택된 B안의 `score`를 보관할 수 있다. `earned`·`max`는 득점과 유효 만점, `cap`은 적용 상한 또는 null, `ownPointsZero`는 생산자가 확인한 본인 점수 0 여부 또는 null이다. 점수가 있는 하위 항목은 `checks: [{id,points,repositories:[{name}]}]`에 둔다. 항목 id는 SEC1~7·WAS1~5·API1~9·LOG1~6에 한정하며 각 항목에 근거가 확인된 저장소만 연결한다.
  - 이 칸은 없어도 1·2판 프로필의 카테고리와 점수를 읽을 수 있다. 참조 형식은 [회원 역량 근거 설계](../docs/superpowers/specs/2026-11-30-member-evidence-design.md)에 있다.
- `variables`: 그 카테고리의 변수마다 `{value, stage, unknown}`이다. 키는 추출기 변수 id다(`prog.commits:<언어>`·`prog.lines:<언어>`·`prog.period:<언어>`, `deploy.repos`·`deploy.period`, `backend.gate`·`backend.login`·`backend.was`·`backend.api`·`backend.log`, `dataeng.dags`·`dataeng.period`, `database.depth`·`database.tables`·`database.period`, `api_calls`·`data_io`·`events`, `ai.integrations`·`ai.techniques`·`ai.features`).
  - `value`: 잰 수(기록 그대로). 모르면 `null`이다.
  - `stage`: 0~5 단계. 모르면 `null`이고, 백엔드 성분은 단계가 없어 언제나 `null`이다.
  - `unknown`: 그 변수를 카테고리의 '모름'으로 셌는지(단계가 없거나 LLM 확인을 기다림).
- 묶음(`byTech`·`byKind`·`byBranch`·`byLanguage`의 값)은 `{lv, unknown, repos}`다.
  - `lv`: 그 기술·종류·갈래·언어의 근거만으로 다시 센 그 카테고리의 LV(0.0~5.0)다. `null`은 '모름'이지 0이 아니다.
  - `unknown`: 그 계산의 모름 수다. `repos`: 그 값을 낸 범위의 크기다(B는 단위 수, 그 밖은 레포 수). 1단계 칸은 둘 다 0이다(1단계에는 꼬리표가 없어 단위를 모르므로, 아래 L `byKind.language`도 `repos`는 0이다).
- `byTech`: 기술의 정규 이름 → 묶음. kind `ai_tool`·`language`인 이름은 없다. 1단계에서는 `{}`이다.
- `byKind`: 정의 파일의 종류 중 categories에 그 카테고리가 있고 `ai_tool`이 아닌 것마다 칸이 있다(`ai_tool`은 줄 규칙 1번이 `aiTool`로 낸다). 1단계에서는 `lv` null 칸이다. 다만 L의 `byKind.language`는 1단계에도 구성 언어의 L LV 중 최고(`languages`의 최댓값)이고 2단계도 같은 `lv`를 쓴다. 언어가 없으면 L `lv`가 null일 때(프로그래밍 결과가 없거나 깨짐) null(모름)이고, L `lv`가 확인된 수(0.0)일 때만 0.0이다.
- `byBranch`: 작업자가 근거를 찾는 갈래 12쌍(B `async`·`batch`·`realtime`·`external`, F `external`·`mobile`, E `dataplatform`, A `llm`·`ml`·`finetune_serving`·`mlops`·`vision`) 중 그 카테고리의 것마다 칸이 있다. L·O는 `{}`이다. 1단계에서는 `lv` null 칸이다.
- `byLanguage`: L이 아닌 카테고리에만 있다. 언어 → 그 언어로 한 그 카테고리 근거만으로 센 묶음이다. L은 1판의 `languages`를 쓴다. 1단계에서는 `{}`이다.

## 기술별 계산 (2단계)

작업자(`phase2.py`, 2026-11-29)가 1단계 프로필(`phase2: "running"`)을 쓴 뒤 같은 작업 폴더(`work/<jobId>/`, 상태 파일 `phase2.json`)를 이어 받아 카테고리마다 `byTech`·`byKind`·`byBranch`·`byLanguage`를 채운다(설계 5.3, 2단계 규칙 고침 4). 웹은 `phase2.json`을 읽지 않는다.

- 하는 일(차례):
  1. 꼬리표(`s2/techtags.py`): 레포마다(빌드 폴더 단위, 아래) 내 줄로 쓴 이름(`used`)·언어·종류·갈래와 작업자가 잴 수 있는 이름(`detectable`).
  2. 값싼 계산(`s2/subset.py` 한 번): O·E·D·F·A의 칸마다 그 이름·종류·갈래·언어를 쓴 레포의 재료만으로 그 카테고리 LV를 다시 센다. 쓴 곳이 없는 종류·갈래는 계산 없이 `{lv: 0.0, unknown: 0, repos: 0}`이다. 쓴 곳이 없는 이름·언어는 쓰지 않은 것이라 칸이 없다(빈 단위를 subset에 보내면 확인된 0이 되므로 보내지 않는다). L은 `byKind.language`만 낸다(1단계와 같은 `lv` 규칙: 구성 언어의 L LV 중 최고, 언어가 없으면 L `lv`가 null일 때 null, 수일 때 0.0. `repos`는 언어 단위 수).
     - 언어 칸(`byLanguage`)은 꼬리표의 언어마다 L 밖의 카테고리에 둔다. 언어를 쓴 단위와 언어 이름의 `detectable`은 `final-prog.json`에 의존한다. 파일이 없거나 `finalize_error`가 있으면 오류 파일에 남은 변수와 기존 꼬리표의 언어 단위를 제외한다. 그 언어의 기술별 칸은 비우고 `detectable`에서도 언어 이름을 빼므로 웹은 모름으로 본다. 정상적으로 언어를 확인한 경우, SQL 계열 파일(생성 마이그레이션 제외)을 쓴 사람에게는 `D.byLanguage.SQL`이 생긴다. 쓰지 않은 사람은 칸이 없고 SQL이 `detectable.D`에 있어 웹이 0으로 본다.
  3. B 가상 사람: 같은 단위 묶음마다 그 단위만 가진 가상 사람(P02~P99, 98묶음까지)을 만들어 백엔드 추출기(`cat_backend_a`·`cat_backend_b`)와 마무리(`s2_final`)를 다시 돌리고, DB 깊이·운영 배포는 같은 단위의 레포 재료로 더해 B LV를 낸다(`subset.py` backend). 줄 수가 많은 묶음부터 돈다.
- 시간: 2단계에 쓴 시간의 합은 10분이다(「Claude 임시값」 `BUDGET_S = 600`, 설계 5.3). 대기열에 다음 분석이 오면 B 묶음 사이에서 멈추고(그 분석의 1단계를 먼저 돌린다) 남은 묶음부터 이어 돈다. 쓴 시간은 `phase2.json`의 `usedS`에 쌓는다.
- 대상: B만 줄 기록(`lines/`의 `mapped` 기록, `cause`가 있는 대체 답 포함)에 나온 이름·종류·갈래·언어로 가상 사람을 돌린다. 나머지(O·E·D·F·A)는 내가 쓴 이름·언어와 정의의 종류·갈래 전부를 센다. 줄에 없는 B 칸은 이렇다:
  - 단위가 내 모든 단위면 1단계 B 값 그대로(`repos` = 단위 수).
  - 그 단위의 레포 중 백엔드 게이트를 통과했거나 판정을 기다리는(LLM 보충 끔) 레포가 없으면 `{lv: 0.0, unknown: 0, repos: 단위 수}`.
  - 그 밖은 재지 않은 칸 `{lv: null, unknown: 0, repos: 단위 수}`(모름).
- 빌드 폴더 단위(R20·R35): 빌드 파일(`package.json`·`build.gradle`·`requirements.txt`·`manage.py` 등)이 있는 폴더가 둘 이상인 레포(모노레포)는 꼬리표를 빌드 폴더마다 붙인다. 값을 빌드 폴더마다 따로 세는 것은 B뿐이다: 가상 사람의 색인을 그 폴더의 파일(어느 빌드 폴더에도 없는 공유 파일 포함)과 그 파일을 바꾼 커밋으로 거른다. L·O·E·D·F·A는 레포 재료로 센다(폴더별 재료는 2단계 규칙 고침 5가지 밖이다). 알려진 섞임: 같은 레포 안의 두 백엔드는 B 값 안의 D 깊이·O를 레포 것으로 같이 쓴다. 한 앱이 빌드 폴더 여럿으로 나뉘면(멀티 모듈 Gradle·Maven, 루트 `requirements.txt` + `backend/manage.py` 등) B는 이름마다 그 폴더 몫만 센다.
- 잘린·안 잰 칸은 `lv` null(모름)이지 0이 아니다: 10분이나 묶음 수(98)에 닿아 못 센 칸, 실패한 가상 사람 묶음의 칸(추출기·마무리 실패, `subset.py`가 0이 아닌 코드로 끝남 등), 줄에 없어 재지 않은 B 칸. `repos`는 그 범위의 크기다(B는 단위 수, 그 밖은 레포 수).
- 1단계 마무리 파일(`out/P01/final-<키>.json`)이 없거나 `finalize_error`가 있으면, 그 파일을 근거로 하는 칸은 단위가 집계됐어도 `lv: null`이다. B `async`·`batch`는 `backend_a`, B `realtime`·`external`은 `backend_b`를 본다. O·E·D·F·A의 칸은 각각 `deploy`·`de`·`db`·`fe`·`ai`를 본다. `backend_a`의 근거를 쓸 수 없으면 B 칸 전체가 null이다. 1단계 B `lv`가 null이면 전체 단위와 게이트 레포가 없는 부분집합의 지름길도 null이다. O의 이름은 배포 근거로만 재므로 `deploy`의 근거를 쓸 수 없으면 `detectable.O`는 빈 목록이다.
- O 0 칸: O의 이름은 배포 근거로만 잰다(부록 A 23번). 꼬리표의 O `detectable`에 있고 `usedTechs`에 있지만 O에서 쓰지 않은 이름(예: B에서 SDK로만 쓴 `S3`)은 `byTech.O`에 `{lv: 0.0, unknown: 0, repos: 0}` 칸을 둔다. `deploy`의 근거를 쓸 수 없으면 이 칸도 null이다. 언어 칸은 `byLanguage`에 둔다.
- 배포 대상을 모르는 배포(꼬리표 `unknownTarget.O`: ssh·scp·self-hosted처럼 대상이 없는 배포 항목의 단위. 키가 없으면 빈 목록): 그 목록이 비지 않으면 정의 종류 `cloud`의 이름(정의 members) 중 O에서 쓰지 않은 이름은 `detectable.O`에서 빼고 O 0 칸도 두지 않는다. 그 대상이 그 클라우드였을 수 있으므로 웹은 그 이름의 O 줄(예: AWS)을 0이 아니라 모름으로 본다. O에서 쓴 cloud 이름이 하나도 없으면 `byKind.O.cloud`도 `{lv: null, unknown: 0, repos: 그 단위 수}`다.
- `detectable[C]` = 꼬리표의 잴 수 있는 이름 중 그 C의 `byTech`·`byLanguage` 칸이 `lv` null인 이름(썼는데 값을 못 낸 이름)과 썼는데 칸이 없는 이름, 위의 모르는 배포 대상 때문에 뺀 cloud 이름을 뺀 것이다. 그래서 웹이 0으로 보는 이름(칸 없음 + `detectable`)은 잴 수 있는데 내가 쓰지 않은 이름뿐이다. `usedTechs` = 꼬리표가 찾은 쓴 이름 전부(값을 냈든 못 냈든).
- `phase2` 상태(위 `profiles` 절):
  - `done`: 다 셌다(실패한 묶음의 칸은 null).
  - `cut`: 10분·묶음 수 상한에 닿았거나 작업자가 기다리는 2단계를 잘라 냈다. 남은 칸은 null이다. 꼬리표 전이나 값싼 계산 반영 전에 잘리면 1단계 칸을 보존하고 `usedTechs`·`detectable`은 각각 `[]`·`{}`다. B 묶음 단계에서 이어 돌 때 꼬리표 파일(`tags.json`)이 없으면 반영한 칸을 보존하고 `usedTechs`·`detectable`은 각각 `[]`·`{}`다. 웹은 반영된 칸의 `lv`를 읽고, 빠진 기술별 이름 칸을 모름으로 본다(L의 언어는 아래 규칙을 따른다).
  - `skipped`: 꼬리표나 값싼 계산이 시간 상한 말고 다른 까닭(`subset.py`가 0이 아닌 코드로 끝남 등)으로 실패하면 1단계 값이 남는다. 복구할 중간 상태가 없거나 구판 자르기에 실패하면 그때까지 기록한 기술별 칸을 보존한다. 어느 경우든 `usedTechs`는 `[]`, `detectable`은 `{}`다.
- 같은 사람의 새 분석이 프로필을 바꿨으면(`jobId`가 다름) 2단계는 그 프로필을 쓰지 않고 작업 폴더만 지운다. 작업자는 칸을 쓸 때마다 프로필을 다시 읽어 `jobId`를 본다.
- 끝나면(`done`·`cut`·`skipped`·새 분석) 작업 폴더를 지운다. 멈춘 동안(대기열의 1단계를 먼저 돌림)에는 남긴다.
- `running`인 동안에는 기술별 값이 아직 없거나 일부만 있다(값싼 계산 뒤 B 칸은 null). 웹 표시는 웹 절이 정한다.

## 공고 줄 점수 (2판, 웹이 읽을 때 계산)

웹(`frontend/lib/lv-stat/lines.ts`)이 공고 줄 기록(`lines/<lineKey>.json`)과 프로필로 그 자리에서 계산한다. 서버와 화면이 같은 함수를 쓰고, 줄 글은 보지 않는다.

- 점수를 내는 줄: `status`가 `mapped`인 줄만 낸다(`cause`가 있는 규칙 대체 답도 같다). 그 줄의 `categories` 중 L·O·B·E·D·F·A만 한 번씩, 기록 차례로 본다.
- 카테고리 c의 값(0~5 또는 모름)은 아래 1~5번 중 처음 맞는 규칙이 정한다. '칸'은 프로필 `categories.<c>`의 맵(`byTech`·`byKind`·`byBranch`·`byLanguage`, L은 `languages`) 항목이고, 맵은 자기 키만 본다(`constructor` 같은 이름도 칸이 없는 것).
  1. 줄의 `aiTool`이 참이고 c가 A: `aiTool.prStage`가 1 이상이면 그 단계, 아니면 `aiTool.trace`가 참이면 0.5, `null`(작업자가 흔적을 확인하지 못함)이면 모름, 거짓이면 0(2026-11-29 고침, 약속 C4 1번: `trace` `null`은 0이 아니라 모름).
  2. `names`에 category가 c인 이름이 있으면 그 이름들로만 낸다. 이름마다 그 이름의 칸이 후보다: c가 L이면 `languages[이름]`, L 밖에서 kind가 `language`인 이름은 `byLanguage[이름]`, 그 밖은 `byTech[이름]`. relation이 `example`이면 같은 종류 `byKind[kind]`도 후보다(W4). 값은 모름이 아닌 후보의 최댓값이고, 모두 모름이면 모름이다.
     - 칸이 있으면 그 `lv`이고, null이면 모름이다.
     - 칸이 없으면: L의 언어는 `categories.L.lv`가 숫자일 때만 0(안 쓴 언어)이고, null이면 모름이다(작업자가 L을 재지 못해 `languages`가 빈 맵. 2026-11-29 고침, 약속 C4 2번). 그 밖은 그 이름이 `usedTechs`에 있으면 모름(W1), `detectable[c]`에 있으면 0, 둘 다 아니면 모름(작업자가 잴 수 없는 이름. 거짓 0을 내지 않는다).
  3. `branches`에 category가 c인 갈래가 있으면 그 갈래들의 `byBranch[갈래]`로만 낸다. 칸이 있으면 그 `lv`이고 null이면 모름(W6), 칸이 없으면 모름(W2). 둘 다 `phase2`와 관계없다. 여럿이면 2번처럼 최댓값이다.
  4. `kinds`에 category가 c인 종류가 있으면 3번과 같게 `byKind[종류]`로만 낸다.
  5. 그 밖: `categories[c].lv`와 c의 `byTech`·`byKind`·`byBranch`·`byLanguage` 값(L은 `languages` 값도) 중 가장 높은 것. `lv`가 null인 칸은 빼고, `categories[c].lv`가 null이면 모름(W3).
- 1판 프로필(`lv-stat-profile/1`)에는 기술·종류·갈래·AI 도구 값이 없다. 그래서 1~4번이 c를 정할 줄(c가 A인 AI 도구 줄, category가 c인 이름·갈래·종류가 있는 줄)의 c는 모름이고(다시 분석하면 2판 값이 나온다), 아니면 5번을 1판 칸(`categories[c].lv`, L은 `languages`도)으로 낸다.
- 내부 점수 행(`lineRow`, 관리자 응답의 `levels`): `keywordId` = 줄 키, `text` = `""`, `categoryCodes` = 그 줄에서 재는 카테고리, `usedCodes`·`unknownCodes` = 그중 값이 있는 것·모름인 것, `categoryValues[c]` = 값 × 20(0~100 정수, 모름이면 null), `score` = 값이 있는 카테고리의 평균 × 20(0~100 정수), `referenceScore`·`referenceKind` = null, `evaluationKind` = `CONFIRMED`, `evaluatedAt` = 프로필 `analyzedAt`. 값이 하나도 없는 줄은 행이 없다.
- 축 값(`postingAxes`): 카테고리 c마다 그 공고 줄 중 c 값을 아는 줄의 평균 × 20을 반올림한 0~100 정수(`score`), 아는 줄 수(`lines`), 모름인 줄 수(`unknownLines`). 줄이 모두 모름인 c는 축 값 없이 모름인 줄 수만 둔다(`unknownAxes`). 그 공고의 축은 둘의 키를 합친 것이고(`postingAxisCodes`, 차례 L·O·B·E·D·F·A), 프로필과 관계없이 같다.

웹 보충(약속 C4에서 '없음'의 뜻):

- W1: 이름 칸이 없는데 그 이름이 `usedTechs`에 있으면 모름이다. L의 언어는 C4대로 0이다. 다만 `categories.L.lv`가 null이면 L의 언어도 모름이다(0은 L LV가 확인된 숫자일 때만, 2026-11-29 고침).
- W2: 없는 `byKind`·`byBranch` 칸은 `phase2`와 관계없이 모름이다. 0은 칸이 있고 `lv`가 0일 때만 나온다. 1단계의 종류·갈래 칸은 `lv` null로 시작한다(L의 `byKind.language`는 위 프로필 규칙을 따른다). 웹은 `cut`·`skipped`로 끝난 프로필에서도 이미 기록된 칸의 `lv`를 읽는다.
- W3: 5번에서 `categories[c].lv`가 null이면 그 줄의 c는 모름이다.
- W4: `example` 이름의 종류 `byKind[kind]`는 `lv`가 숫자일 때만 후보다. 칸이 없거나 `lv`가 null이면 후보가 아니다(0이 되지 않는다). 그래서 잴 수 없는 이름의 '예시' 줄은 그 종류 값이 있을 때만 값이 나고, 아니면 모름이다.
- W5: 계산은 0.1 단위 정수로 한다. `t = round(값 × 10)`, `categoryValues[c] = t × 2`, 행 `score` = `round(Σt × 2 ÷ 값이 있는 카테고리 수)`, 축 `score` = `round(Σt × 2 ÷ 아는 줄 수)`. 정확한 .5는 올림한다. 같은 줄 키는 한 번 센다. Q·S·H 등 모르는 코드는 무시한다.
- W6: `byKind`·`byBranch` 칸이 있는데 `lv`가 null이면(1단계가 null로 씀(L의 `byKind.language`는 뺌, 프로필 절), 2단계 cut·실패 묶음) 그 후보는 `phase2`와 관계없이 모름이다. 0은 칸이 있고 `lv`가 0일 때만 나온다(3·4번, W2). 후보가 여럿이면 모름이 아닌 후보의 최댓값이고, 모두 모름이면 모름이다.

1판 문장 점수(팀 문장, `lib/lv-stat/score.ts`)는 2판 공고 화면에서 쓰지 않는다. 그 파일은 정의 파일 재료(설계 5.1)라 지우지 않는다.

## 회원·관리자 응답 (웹)

- `GET /api/lv-stat/analysis`는 로그인한 본인의 마지막 요청과 프로필을 읽는다. 회원 프로필은 `schema`, `login`, `jobId`, `analyzedAt`, 레포 수(`found`, `analyzed`, `failed`), 일곱 카테고리의 `name`·`lv`만 담는다. 2판에는 자동 갱신에 필요한 `phase2`도 담는다. `lv: null`은 판정 불가이며 0점과 구분한다. 작업 요청(`job`)은 진행 조회와 재시도를 위한 기존 형식이다.
- `GET /api/jobs/my-levels`에서 회원의 `LV_STAT` 응답은 공고 ID·분류 버전·출처, 점수 행, 자료 출처 목록, 축별 점수와 해당 줄 수, 경쟁자 평균, 매핑 상태를 담는다. 행의 `categoryCodes`와 `usedCodes`는 실제 점수를 낸 카테고리이며, `categoryValues`에는 확인된 숫자만 들어간다. 같은 네임스페이스·공고의 지원 기록에서 본인·같은 GitHub·게스트·데모를 제외하고 GitHub 계정별 최신 2판 결과를 쓴다. 모든 축 점수가 있는 사람이 3명 이상이면 `reference`는 `kind: "APPLIED_MEMBERS"`, 인원수, 축별 정수 평균을 담는다. 인원이 부족하거나 지원자 조회가 실패하면 `reference`는 null이고 본인 점수는 제공한다. 데이터베이스에서 읽는 저장 점수와 데모 응답은 기존 계약을 따른다.
- 두 경로는 서버에서 로그인 세션의 회원 역할을 확인한다. 관리자는 본인 프로필 원본과 계산 진단을 볼 수 있다. 역할 조회에 실패하면 오류 이름만 기록하고 회원용 응답을 준다. 두 경로의 응답은 `Cache-Control: private, no-store`다.

## 스테이징 스위치 (웹)

작업자는 스테이징에만 있다. 웹의 분석 기능은 서버 설정 `CAREER_LV_STAT`가 정확히 `on`일 때만 켜진다(없거나 다른 값이면 꺼짐). 요청 때마다 읽는다.

- 켜는 곳: `deploy/web/deploy.sh`가 웹 서비스 파일에 `Environment=CAREER_LV_STAT=<값>`을 쓴다. 스테이징(3001번) `on`, 운영(main·3000번) `off`. 같은 이름이 그 환경의 `.env`(EnvironmentFile)에 있으면 그 값이 이긴다(systemd 규칙). 로컬 e2e(`frontend/playwright.config.ts`)와 계약 시험은 켜고 돈다.
- 꺼져 있으면: `GET`·`POST /api/lv-stat/analysis`는 세션·요청·결과 파일을 읽기 전에 404이고 데이터 폴더에 아무것도 만들지 않는다. `GET /api/lv-stat/mapping`·`/api/lv-stat/mapping/lines`는 세션을 읽기 전에 404다. `GET /api/jobs/my-levels`는 프로필을 읽지 않고 저장된 LV(RDS)만 읽는다. `/analysis`의 분석 칸은 GET이 404라 그리지 않는다(첫 GET이 답하기 전에도 그리지 않음). 공고 화면은 분석 칸 GET을 읽지 않고, my-levels를 버전 없이도 묻는다(꺼져 있으면 RDS 길이라 버전 없는 물음은 400 → 자료 없음).
- 막는 것: develop→main 병합 때 작업자가 없는 운영에 분석 기능이 나가 요청이 `queued`로 영영 남는 것.

## 매핑 점검 (웹)

공고 줄 매핑의 점검 숫자(`lines/report.json`, 수뿐이고 글은 없다)는 작업자만 쓰고 웹은 읽기만 한다.

- 숫자 API `GET /api/lv-stat/mapping`: 스위치가 꺼져 있으면 404, 비로그인·게스트는 401이다. 로그인한 일반 회원과 공유 데모 계정은 403이다. 서버가 관리자 역할을 확인한 뒤 보고서를 읽는다. 답은 `{"report": <점검 숫자 또는 null>}`이고 `Cache-Control: private, no-store`다.
- 옮기는 칸(약속 C2)은 아래 이름뿐이고, 웹(`readMappingReport`)이 새 객체로 옮긴다. 작업자만 쓰는 칸(`mapVersion`·`unknownTeamNames`)과 그 밖의 칸은 옮기지 않는다.
  - `schema`·`updatedAt`·`postings`·`lines`·`listed`·`listComplete`·`postingsFailed`·`postingsPending`
  - `byStatus`(`mapped`·`excluded_qsh`·`excluded_none`·`undecided`·`failed`)·`bySource`(`team`·`rule`·`llm`)·`byCategory`(`L`·`O`·`B`·`E`·`D`·`F`·`A`)·`byCause`(이유마다 줄 수, 키는 그대로)·`topNames`(`[이름, 줄 수]` 목록)
  - `llm`: `calls`·`timeouts`·`inputTokens`·`outputTokens`·`cacheWriteTokens`·`cacheReadTokens`·`usd`·`capUsd`·`capReached`·`byModel`·`pendingLines`·`estimateUsd`. `byModel`은 모델마다 `calls`·`timeouts`·`inputTokens`·`outputTokens`·`cacheWriteTokens`·`cacheReadTokens`·`usd`다. Task D8이 이 API로 `llm.cacheReadTokens > 0`인지와 `llm.timeouts`를 본다.
  - `run`: `startedAt`·`finishedAt`·`complete`
- `report`는 파일이 없거나 반쯤 쓴 JSON이면 null이다. 옮기는 칸이 하나라도 없거나 틀려도(`schema`가 `lv-stat-report/1`이 아님, 수가 0 이상 정수가 아님, 금액(`usd`·`capUsd`·`estimateUsd`)이 0 이상 유한수가 아니거나 `capUsd`가 0임, 시각을 날짜로 읽을 수 없음 등) 숫자 전체를 버려 null이고, 서버 기록 `LV mapping report ignored` 한 줄을 남긴다.
- 세션이나 숫자를 읽다가 그 밖의 오류(DB, 파일 권한, 그 자리가 폴더 등)가 나면 500 `매핑 점검 숫자를 불러오지 못했어요.`이고, 서버 기록 `LV mapping report failed`에는 오류 이름만 남긴다.

줄 목록(공고 글 포함)은 관리자만 본다.

- 목록 API `GET /api/lv-stat/mapping/lines?status=<종류>&offset=<n>`(`frontend/lib/server/lv-mapping.ts` `mappingLines`): 보는 차례는 스위치(꺼짐 404, 세션 전) → 비로그인·게스트 401 → 관리자(`memberRole`이 `ADMIN`)가 아니면 403 → 조회 조건이 틀리면 400 → 200이다. 답은 `Cache-Control: private, no-store`다.
  - `status`: `excluded_none`(`status` `excluded`·`reason` `none`, '카테고리 변수에 해당하지 못함') · `undecided` · `failed` 중 하나(Q·S·H로 뺀 줄과 `mapped` 줄은 목록이 없다). `offset`: 0~100000 정수, 없으면 0.
  - 답: `{"status", "total": <그 종류의 줄 수>, "offset", "items": [{"lineKey", "source": "team|rule|llm", "postingCount": <그 줄이 있는 공고 수>, "postings": [{"jobId": "be:<번호>", "href": "/jobs?job=be%3A<번호>&view=posting"}], "text": <줄 글 또는 null>}]}`.
  - 목록은 따로 둔 파일 없이 공고 색인(`lines/postings.json`)과 줄 기록으로 그때 만든다. 줄마다 그 줄이 있는 공고를 색인 차례(공고 번호 순)로 모으고, 기록은 64개씩 읽는다(「Claude 임시값」). 공고가 많은 줄이 먼저이고, 같으면 lineKey 순이다. 쪽마다 20줄, 줄마다 공고 링크 3개까지, 한 요청에서 줄 글을 받는 시간은 모두 25초까지다(「Claude 임시값」, `postingCount`는 다 센다. 25초는 스테이징 nginx가 답을 기다리는 기본 60초보다 넉넉히 짧다). 기록이 없거나 모양이 틀린 줄은 목록에 없다.
  - 줄 글(`text`): 그 줄이 있는 공고의 상세(`GET <BACKEND_URL>/api/postings/<번호>`. 한 번에 5초와, 그 요청의 25초에서 남은 시간 중 짧은 쪽까지 기다린다)를 받아 모든 모집 단위의 필수·우대 항목에서 lineKey가 같은 글을 찾는다. 쪽의 줄 차례로 돌며 글을 아직 못 찾은 줄마다 그 줄의 공고(색인 차례) 중 아직 받지 않은 첫 공고를 하나 받고, 다 돌면 다시 돈다(첫 바퀴는 줄마다 첫 공고). 받은 상세마다 그 쪽의 모든 줄을 찾으므로, 그 줄의 다음 공고는 상세를 받지 못했거나 받은 상세에 그 줄이 없을 때만 받는다. 한 요청에서 공고마다 한 번만 받는다(2026-11-29 고침: 전에는 첫 공고만 받았다). 저장·캐시하지 않고 서버 기록에도 남기지 않으므로 요청마다 다시 받는다. 백엔드 주소가 없으면 받지 않고 모두 null이다. 그 줄의 공고를 다 받아도 찾지 못하면 그 줄만 null이다. 받지 못하면 서버 기록 `LV posting detail failed {postingId, error}`를 남긴다(회원 id·계정 없음(공고 번호는 남김)). `error`는 상태 오류면 `Error: 백엔드 응답 <상태>`, 그 밖은 오류 이름(`TimeoutError` 등)이다. 25초를 다 쓰면 더 받지 않고, 남은 줄의 글은 null로 두고 서버 기록 `LV line text skipped {count}`(글을 못 찾았는데 받지 않은 공고가 남은 줄의 수만. 공고를 다 받은 줄은 세지 않는다)를 한 줄 남긴다. 그래서 백엔드가 멈춰도 쪽 전체가 아니라 그 줄들만 글이 빈다.
  - lineKey는 `## 공고 줄 기록 (lines/)`의 정의와 시험 값을 웹(`lineKey`)도 그대로 쓴다(표는 그 절에만 둔다).
  - 세션·역할·색인·줄 기록을 읽다가 그 밖의 오류(DB, 파일 권한, 그 자리가 폴더 등)가 나면 500 `매핑 줄 목록을 불러오지 못했어요.`이고, 서버 기록 `LV mapping lines failed`에는 오류 이름만 남긴다.

## 작업자 실행

```
python3 -I -u lv-stat/service/worker.py --data-dir <dir> [--once] [--max-minutes N] [--poll 5] [--self-check]
python3 -I -u lv-stat/service/worker.py --data-dir <dir> --map-postings [--retry-failed]
```

- 환경 변수: `LV_GITHUB_TOKEN`(없어도 돈다. 없으면 GitHub API 시간당 60번 제한), `ANTHROPIC_API_KEY`(줄 분류 LLM만 씀), `LV_LLM_ENABLED`(`on`일 때만 LLM을 부름, 그 밖은 규칙만), `LV_BACKEND_URL`(유닛이 `http://127.0.0.1:18081`을 줌), `LV_MAP_POSTINGS`(`off`(대소문자 무시)면 시작 매핑을 띄우지 않음. 배포는 쓰지 않으므로 기본은 켜짐). 앞의 셋은 작업자 환경 파일(`~/career-data-staging/lv-worker.env`, 0600, 배포 스크립트가 씀)에서 systemd가 넣고, 비밀값은 로그에 찍지 않는다. 매핑 자식에는 GitHub 토큰(`LV_GITHUB_TOKEN`·`GH_TOKEN`·`GITHUB_TOKEN`·`GH_ENTERPRISE_TOKEN`·`GITHUB_ENTERPRISE_TOKEN`)을 넘기지 않는다(매핑은 GitHub를 부르지 않음). 나머지는 그대로 간다.
- Python 3.10 이상, 표준 라이브러리와 `git`만 쓴다(예외는 줄 분류 LLM 모듈의 `anthropic` 하나, 아래). 받은 레포의 코드는 실행하지 않는다.
  - 판 폴더에 `venv/.lv-ready`가 있으면 systemd는 그 venv의 python3로 작업자를 돌린다(매핑 자식도 `sys.executable`로 같은 venv). 표준 라이브러리 밖의 꾸러미는 LLM 모듈(A7)의 `anthropic`(A11 `requirements-llm.lock`, 해시 고정) 하나다. venv가 없으면 시스템 python3로 돌고 `anthropic`을 불러오지 못하므로 줄 분류는 규칙만 쓴다(원인 `no_sdk`).
- 레포 찾기는 `repo_discovery.py`가 소유 목록·작성 커밋·작성 PR을 모두 읽는다. 소유 레포는 기본 브랜치 사전 커밋 검사로 제외하지 않는다. 공개 여부·정식 이름·GitHub ID를 확인하며 재조회·기간 분할로도 검색을 완성할 수 없거나 식별에 실패하면 요청을 실패로 처리한다.
- 기본 계정 분석에 누적 시간 상한은 없다. 명시적 CLI 시간 예산은 실패 경계이며, 시간을 넘긴 부분 결과를 완료로 게시하지 않는다. 구판 함수의 유한 마감 경로만 받기·색인·마무리 몫과 시간 상한 메모를 호환한다.
- 차례(전체 계정 기본 실행과 구판 후속 작업 호환, 2026-12-02):
  - 1단계: 레포 찾기부터 기본 계산까지 비공개 중간 결과를 만든다. 새 전체 계정 요청은 아직 `running`이며 같은 작업 폴더에서 2단계를 계속한다. 구판 요청의 이미 게시된 프로필은 호환한다.
  - 2단계: 기술별 계산. 새 전체 계정 작업은 누적 시간과 묶음 수 상한 없이 완료한 뒤 관측·프로필·done을 게시한다. 구판 후속 작업의 10분 예산은 호환한다.
  - 구판 후속 작업 스케줄: 대기 요청의 1단계가 늘 먼저 돈다. 대기 요청이 없을 때 기다리는 2단계 중 가장 이른 것(`phase2.json`의 `queuedAt`) 한 조각을 돌린다. 그사이 대기 요청이 생기면 2단계는 B 묶음 사이에서 멈추고(`paused`), 그 1단계를 돌린 뒤 남은 묶음부터 이어 돈다. 한 프로세스에서 차례로 돌므로 1단계와 2단계는 함께 돌지 않는다(메모리). 처리하다 예외가 나(요청 파일 쓰기 실패 등) 작업자가 도는 동안 건너뛰는 요청(`queued`로 남음)은 2단계를 멈추게 하지 않는다.
  - 새 요청이 들어왔다는 이유로 이전의 기다리는 2단계 작업을 버리지 않는다. 디스크·메모리 보호는 계속 적용한다.
  - 구판 2단계 조각에서 예외가 나면 작업자 로그에 예외 종류만 남기고 그 2단계를 자른다(`cut`). 자르기도 실패하면 종류만 남기고 작업 폴더를 지운 뒤, 그 분석(`jobId`가 같음)의 프로필이 아직 `running`이면 상태만 `skipped`로 바꾼다. 이미 기록한 기술별 칸과 `usedTechs`·`detectable`의 1단계 값(`[]`·`{}`)은 그대로다. 이 쓰기도 실패하면 다음 시작이 닫는다.
  - 다시 시작하면 유효한 전체 계정 checkpoint와 비공개 초안은 이어 쓴다. 구판 후속 상태도 유효하면 재개한다. 상태가 소실됐거나 요청·프로필과 일치하지 않는 자료를 성공으로 복구하지 않는다.
  - `--once`는 대기 요청 하나의 1단계와 그 요청의 2단계를 끝까지(멈추지 않고) 돌리고 끝난다.
  - 시작 때 띄운 줄 매핑 자식(아래 '시작 매핑', A10)은 1단계·2단계와 함께 돈다(같은 메모리 묶음 512MB).
- 400MB가 넘는 레포는 `--filter=blob:none`으로 받고, 내 커밋이 바꾼 경로의 판만 한 번에 받는다(「Claude 임시값」 400MB, 사용자 결정 2026-11-26). 「제안」(확인 전) 내 경로가 생긴 커밋에서 지워진 남의 파일의 판도 하나씩 받는다(blame이 이름 바꿈을 따라가게. 2026-11-26 결정보다 넓다). 받은 뒤에는 부분 clone 설정을 지워 더 받으러 가지 않는다(git 2.45 전 판에서도).
- 디스크 여유(「Claude 임시값」 2GiB): 전체 계정 작업은 부족하면 명시적으로 실패하며 부분 프로필을 게시하지 않는다. 아래 부분 결과·메모 규칙은 구판 유한 함수의 호환 동작이다. 작업 폴더는 운영 웹과 같은 디스크다. 받기 전마다 남은 공간에서 그 레포의 예상 크기(400MB 이하는 GitHub size, 큰 레포는 500MB(「Claude 임시값」, 2단계 실측 최대 309MB))를 뺀 값이 2GiB보다 작으면 그 레포부터는 받지 않고 `repos.notes`에 `디스크 여유가 모자라 레포 n개는 받지 못함`을 남긴다(하나도 못 받았으면 실패). 받기·색인 중에 남은 공간이 2GiB 밑으로 내려가도 그 단계를 멈춘다: 받기는 같은 메모(멈춘 레포와 뒤의 레포 수), 색인은 색인한 레포로 계속하며 `디스크 여유가 모자라 레포 n개는 색인하지 못함`. 받기 전 점검이 받기를 멈추면 작업자 로그에 경고 한 줄을 남긴다(레포 수(전체·받음·받기 실패·받지 않음), 남은 공간·그 레포를 받으면 남을 공간·남길 공간(MiB). 경로·레포 이름은 남기지 않는다).
- 메모리(「Claude 임시값」): 전체 계정 작업은 필수 단계 실패 시 부분 프로필을 게시하지 않는다. systemd 유닛이 `MemoryHigh=400M`·`MemoryMax=512M`로 묶는다(`deploy/lv-stat/deploy_worker.sh`). 첫 배포 로그에서 서버 메모리 1905MB 중 사용 가능 751MB였고, 운영 웹·스테이징 웹·백엔드와 같은 서버이기 때문이다. 한도를 넘어 자식 프로세스(git·색인·규칙) 하나가 죽어도 작업자는 계속 돈다(`OOMPolicy=continue`). 전체 계정 작업은 필수 단계가 실패하면 요청을 실패로 닫는다. 구판의 부분 결과에는 단계 실패 메모가 남을 수 있다. 다만 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수도 있다. 그러면 systemd가 10초 뒤 다시 켜고(`Restart=on-failure`. `OOMPolicy=continue`라 상태는 `Result=signal`·`ExecMainStatus=9`(SIGKILL)이고, journal에 `A process of this unit has been killed by the OOM killer.` 줄이 남는다), 하던 전체 계정 요청은 다시 켤 때 검증 가능한 중간 자료에서 재개한다. 같은 지점의 세 번째 연속 비정상 재시작에서는 실패로 닫는다. 복구할 자료가 없는 구판 요청은 중단 실패로 닫힌다.
- 멈추기: SIGTERM은 자식 프로세스 묶음을 정리하고 종료 코드 143으로 끝난다. 전체 계정 작업의 검증 가능한 중간 폴더는 보존해 다음 시작에 재개한다. 구판 유한 함수의 중단 정리는 종전 동작을 호환한다.
- `--self-check`는 배포 때 지금 데이터 폴더로 돈다. 요청을 닫거나 고치지 않고, 결과(`OK` 또는 `자체 점검 실패: …`)만 stdout에 찍는다. git 판은 찍지 않는다(배포 출력이 공개 CI 로그에 남음). 정의 파일 `defs/techs.json`이 `defs.load`의 검사를 지나지 못하면(깨진 JSON·없는 파일·형식 오류) `자체 점검 실패: 정의 파일이 맞지 않습니다: defs/techs.json`이다(잘못된 정의가 배포되지 않게).
- 시작 매핑(공고 줄 매핑, '공고 줄 기록 (lines/)'의 '매핑 실행'): 반복 모드의 작업자가 시작할 때(배포·다시 시작) 진행 중 요청을 복구한(recover) 다음 작업자와 같은 python3로 `worker.py --data-dir <dir> --map-postings` 자식 프로세스를 한 번 띄운다. 기다리지 않고 바로 분석 요청을 처리하므로 분석 대기열을 막지 않는다. 시작할 때마다 새 공고, cause가 UNAVAILABLE인 줄(`llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected`. LLM을 쓸 수 있게 됐을 때), 시도(`attempts`)가 3번 미만인 `failed` 줄을 다시 보낸다(설계 5.2 '줄마다 최대 3번'). 주기 확인은 없다. `--once`·`--self-check`·`LV_MAP_POSTINGS=off`이면 띄우지 않는다.
  - 로그(값은 찍지 않음): `줄 매핑을 띄움(pid N, LLM 켜짐 yes|no, LLM 키 yes|no)`, 띄우지 못하면 `줄 매핑을 띄우지 못함: <예외 종류>`(작업자는 계속 돈다). 고리를 돌 때마다 끝난 자식을 거두며 `줄 매핑 끝(종료 코드 N)`을 남긴다. 작업자가 멈출 때 자식이 아직 돌면 SIGTERM을 보낸다(자식은 그때까지의 색인·점검 숫자를 쓰고 끝난다. systemd에서는 유닛의 cgroup이 남은 자식을 함께 끝낸다). `--map-postings` 프로세스는 첫 SIGTERM에서만 끝나기 시작하고 뒤의 SIGTERM은 무시한다: `systemctl stop`이 cgroup의 모든 프로세스에 보내는 SIGTERM과 작업자의 terminate()가 겹쳐도 두 번째가 색인·점검 숫자 쓰기를 끊지 않는다(종료 코드 143).
  - 메모리: 매핑 자식은 작업자 유닛의 묶음(`MemoryHigh=400M`·`MemoryMax=512M`) 안에서 도는 분석과 같이 돈다(따로 묶지 않음). 한도를 넘어 매핑 자식이 죽어도 작업자는 계속 돈다(`OOMPolicy=continue`, 로그 `줄 매핑 끝(종료 코드 -9)`). 쓰지 못한 줄·공고는 다음 시작 매핑이 다시 한다.
- 손으로 돌리기(서버에 접속할 수 있는 사람, 명령은 `deploy/lv-stat/README.md`의 '서버에서 매핑만 손으로 돌리기'): 보통은 작업자를 다시 시작하면 된다(시작 매핑). 시도 3번을 다 쓴 `failed` 줄까지 보내려면 작업자를 멈추고, 작업자 환경 파일을 읽은 채로 `<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <dir> --map-postings --retry-failed`를 돌린 뒤 작업자를 다시 켠다(venv가 없는 판이면 시스템 python3. 이때는 원인 `no_sdk`로 규칙만). 작업자를 멈추는 까닭은 메모리다(작업자 유닛 512MB, 서버 사용 가능 약 751MB). 매핑 잠금 `.mapping.lock`은 `.worker.lock`과 따로라 잠금 때문은 아니다.
  - `--map-postings`는 이 프로세스에서 매핑 한 번을 돌리고 끝낸다(`--retry-failed`가 없으면 시작 매핑과 같은 규칙). `.worker.lock`은 잡지 않고 요청·work도 건드리지 않는다. 종료 코드: 매핑 실행이 끝나 보고서를 내면 0이다. 0은 모든 공고를 다 했다는 뜻이 아니다(시간 상한·연속 실패로 멈추거나 목록을 받지 못해도 0). 다 했는지는 끝날 때 남기는 한 줄 `줄 매핑 보고서: 공고 a/목록 b, 줄 c, 공고 실패 d, 남은 공고 e, 끝까지 yes|no`의 `끝까지`와 `lines/report.json`의 `run.complete`로 본다. 다른 매핑이 돌고 있으면 1, 그 밖의 오류도 1이다(로그에는 예외 종류 이름만. 예외 글·strerror에 경로·줄 글이 들 수 있다).
  - `--retry-failed`는 `--map-postings`와 같이만 쓰고, `--map-postings`는 `--once`·`--self-check`와 같이 쓰지 않는다(argparse 오류, 종료 코드 2).
  - GitHub 수동 워크플로는 두지 않는다(`workflow_dispatch`는 기본 브랜치 main에 있는 워크플로만 돌고, main은 건드리지 않는다).
- 매핑의 「Claude 임시값」: 상세 간격 1초, 한 번 실행 상한 60분, 상세가 연속 5번 실패하면 멈춤, LLM 묶음 한 번에 20줄. 줄마다 시도 3번은 설계 값이다.

## 사용자에게 보이는 글

사용자가 보는 글의 단일 목록이다. 글을 더하거나 바꾸는 작업은 이 절도 고친다(다른 화면의 글은 그 작업이 하위 절을 더한다). 줄 하나에 글 하나: `` - `글` — 이름(파일) · 언제 ``. `{n}`·`{n.n}`은 그때의 수, `<…>`는 그때의 값이다. 「Claude 임시값」 숫자가 든 글은 그 표시를 붙인다. 공고 글·계정 이름은 넣지 않는다.

줄의 파일: `github-lv-analysis.tsx`는 `frontend/components/analysis/`, `personal-job-comparison.tsx`·`saved-level-radar.tsx`는 `frontend/components/jobs/`, `analysis/route.ts`·`mapping/route.ts`·`mapping/lines/route.ts`는 `frontend/app/api/lv-stat/`, `lv-route.ts`·`lv-stat.ts`·`store.ts`는 `frontend/lib/server/`, `worker.py`·`analyze.py`·`s2/ghapi.py`·`s2/calc.py`는 `lv-stat/service/` 아래에 있다.

### 분석 칸

`/analysis`의 분석 칸이 그리는 글이다. 웹 API 오류와 요청 실패 글을 표시한다. 레포 메모는 관리자 진단 응답에 포함한다. 결과 요약은 모름 수·프로필 내부 라벨·기술별 계산 안내를 생략한다.

- `GitHub 계정 분석` — 제목(github-lv-analysis.tsx) · 칸을 그릴 때(첫 GET이 답한 뒤. 404면 그리지 않는다)
- `GitHub에서 확인되는 모든 공개 프로젝트에서 본인이 기여한 코드를 분석해요. 분석이 끝나면 공고별 LV와 역량 근거를 확인할 수 있어요.` — 안내(github-lv-analysis.tsx) · 칸을 그릴 때
- `지원한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)` — 경쟁자 안내(github-lv-analysis.tsx) · 칸을 그릴 때 안내 다음 줄에(로그인 안내·입력 칸 모두). 그 사람의 2판 결과가 그 사람이 지원한 공고의 경쟁자 평균(`GET /api/jobs/my-levels`의 `reference`)에 이름 없이 들어간다는 뜻이다
- `로그인, 회원가입` — 로그인 링크(github-lv-analysis.tsx) · GET·POST가 401일 때. 그 앞에 401의 글(`로그인이 필요합니다.`)을 보인다
- `https://github.com/아이디` — 입력 예시(github-lv-analysis.tsx) · 로그인한 회원의 입력 칸
- `분석 시작` — 단추(github-lv-analysis.tsx) · 로그인한 회원. 주소가 비었거나 보내는 중·진행 중이면 누를 수 없다
- `다시 시도` — 단추(github-lv-analysis.tsx) · 요청이 `failed`일 때(같은 주소로 다시 요청한다)
- `새 분석 요청을 확인하고 있어요.` — 접수 확인 글(github-lv-analysis.tsx) · POST 응답 유실 또는 충돌 뒤 해당 작업을 조회하는 동안
- `분석 요청의 접수를 확인하지 못했어요. 다시 시도해 주세요.` — 접수 확인 실패(github-lv-analysis.tsx) · 적합한 정상 GET 세 번 연속 해당 접수를 찾지 못한 경우. 기존 완료 카드는 숨기고 수동 재시도 단추를 표시한다.
- `대기` — 진행 글(github-lv-analysis.tsx `progressText`) · 요청이 queued·running인데 `stage`가 없을 때(웹이 막 만든 요청)
- `<단계> (<done>/<total>)` — 진행 글(github-lv-analysis.tsx `progressText`) · 요청이 queued·running일 때. `progress`가 없으면 `<단계>`만. `<단계>`는 작업자가 쓴 `stage`(위 단계 이름 목록)
- `<계정> · <분석 시각> 분석` — 요약 첫 줄(github-lv-analysis.tsx) · 결과가 있을 때(그 요청의 결과를 기다리는 중이 아니면). `<분석 시각>`은 한국 시각(`2026. 11. 28. 09:05` 꼴)
- `레포 {n}개 찾음 · 분석 {n}개 · 실패 {n}개` — 요약 레포 줄(github-lv-analysis.tsx) · 결과가 있을 때
- `<카테고리 이름> LV {n.n}` — 요약 목록(github-lv-analysis.tsx) · 결과가 있을 때 카테고리 7개마다(`lv`, 소수 첫째 자리). `<카테고리 이름>`은 프로필 `name`(s2/calc.py `NAMES`: `프로그래밍 언어 활용`·`운영 배포`·`백엔드 개발`·`데이터 엔지니어`·`데이터베이스`·`프론트엔드 앱`·`AI 기술`)
- `판정 불가` — 요약 목록(github-lv-analysis.tsx) · 그 카테고리의 `lv`가 null일 때 `LV {n.n}` 자리에
- `연결을 확인해 주세요.` — `offline`(github-lv-analysis.tsx) · 분석 요청(POST)이 끊겼을 때, 결과나 2단계(기술별 계산)를 기다리는 중 GET이 끊겼을 때, 답에 오류 글(`error`)이 없을 때, GET 200의 모양이 맞지 않을 때(JSON이 아님 등)
- `분석 결과를 불러오지 못했어요.` — `resultLost`(github-lv-analysis.tsx) · 요청이 done인데 3번(「Claude 임시값」 `extraReads`) 더 읽어도 그 요청의 결과가 오지 않고 마지막 답이 실패가 아닐 때. GET 500의 글과 같다
- `실패` — 요청 실패 글 자리(github-lv-analysis.tsx) · 요청이 `failed`인데 `error`가 없을 때

### 웹 API 오류(error)

`GET`·`POST /api/lv-stat/analysis`가 `{"error": "<글>"}`로 주는 글이다. 분석 칸은 받은 그대로 보인다(404면 칸을 그리지 않는다). 아래 `signIn`(401)과 `switchedOff`(404) 두 글은 `/api/lv-stat/` 아래 모든 route(분석·매핑 점검 숫자·매핑 줄 목록)가 같이 쓴다(lv-route.ts).

- `로그인이 필요합니다.` — `signIn`(lv-route.ts) · GET·POST 401: 로그인하지 않았거나 게스트일 때. 분석 칸은 이 글 뒤에 `로그인, 회원가입`을 보인다
- `GitHub 계정 주소를 넣어 주세요. 예: https://github.com/아이디` — `urlHelp` · POST 400: 개인 계정 URL 형식이 아닐 때. 저장소 경로는 허용하지 않는다.
- `요청이 많습니다. 15분 후 다시 시도해 주세요.` — `limited`(analysis/route.ts) · POST 429: 「Claude 임시값」 회원마다 15분에 6번을 넘었을 때(글은 store.ts `rateLimit`이 던진다)
- `GitHub 분석을 쓸 수 없어요.` — `switchedOff`(lv-route.ts) · GET·POST 404: 스테이징 스위치(`CAREER_LV_STAT`)가 꺼진 서버. 분석 칸은 그리지 않으므로 보이지 않는다
- `요청 출처를 확인할 수 없습니다.` — `POST`(analysis/route.ts) · 403: Origin이 없거나 다른 사이트이거나 `null`일 때
- `데모 계정은 GitHub 분석을 할 수 없어요.` — `POST`(analysis/route.ts) · 403: 여럿이 함께 쓰는 데모 계정일 때
- `분석 결과를 불러오지 못했어요.` — `GET`(analysis/route.ts `unexpected`) · GET 500: 요청·결과를 읽다 예상하지 못한 오류(파일 권한 등)가 났을 때. 분석 칸의 `resultLost`와 같은 글
- `분석 요청을 처리하지 못했어요.` — `POST`(analysis/route.ts `unexpected`) · POST 500: 요청을 만들다 예상하지 못한 오류가 났을 때
- `이미 분석 중이에요. 끝나면 다시 시도해 주세요.` — `createJob`(lv-stat.ts) · POST 409: 그 회원의 queued·running 요청이 이미 있을 때(「Claude 임시값」 사람마다 1건). 분석 칸은 이 글을 보이고 곧바로 한 번 읽어 그 요청을 따라간다. 그 요청이 done·failed로 읽히거나, 읽기가 실패해 그 글이 보이거나, 401·404이거나, 다시 분석을 요청하면 이 글을 지운다(요청이 없다고 읽히거나, 기다리는 중이 아닐 때 연결이 끊기면 남는다)
- `지금 분석 요청이 많아요. 잠시 뒤 다시 시도해 주세요.` — `createJob`(lv-stat.ts) · POST 503: 전체 queued 요청이 20건(「Claude 임시값」 `maxQueued`)일 때

### 요청 실패 글(jobs의 error)

작업자가 `failed`로 닫는 요청의 `error`다. 분석 칸은 받은 그대로 보인다(없으면 `실패`).

- `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.` — `MSG_RESTART`(worker.py) · 작업자가 다시 시작할 때 `running`이던 요청
- `분석 중 오류가 났습니다. 잠시 뒤 다시 시도해 주세요.` — `MSG_ERROR`(worker.py) · 이 목록의 다른 글이 아닌 분석 오류(자세한 것은 작업자 로그에만)
- `요청 형식이 맞지 않습니다. 다시 요청해 주세요.` — `MSG_BAD_JOB`(worker.py) · 요청 파일의 칸 모양이 맞지 않을 때
- `GitHub 아이디 형식이 맞지 않습니다. 주소를 확인해 주세요.` — `MSG_BAD_LOGIN`(worker.py) · `login`이 GitHub 아이디 꼴이 아닐 때
- `GitHub 계정을 찾을 수 없습니다. 주소를 확인해 주세요.` — `MSG_NO_USER`(analyze.py) · GitHub에 그 계정이 없을 때
- `개인 GitHub 계정 주소를 넣어 주세요(조직 계정은 분석하지 않습니다).` — `MSG_ORG`(analyze.py) · 조직 계정일 때
- `공개 레포에서 이 계정의 커밋을 찾지 못했습니다.` — `MSG_NO_REPOS`(analyze.py) · 분석할 레포가 하나도 없을 때
- `레포를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.` — `MSG_NO_CLONE`(analyze.py) · 레포를 하나도 받지 못했을 때(시간 상한·디스크 여유로 멈춘 때 포함)
- `레포를 색인하지 못했습니다. 잠시 뒤 다시 시도해 주세요.` — `MSG_NO_INDEX`(analyze.py) · 색인한 레포가 하나도 없을 때
- `GitHub 호출 한도에 걸렸습니다({n}분 뒤 다시 시도)` — `RateLimited`(s2/ghapi.py) · 레포 찾기나 색인에서 GitHub API 호출 한도(429, 또는 403 + 남은 횟수 0)에 걸렸을 때. `{n}`은 한도가 풀릴 때까지 남은 분(올림, 1 이상). 커밋 검색의 한도는 실패가 아니라 레포 메모다

### 레포 메모(repos.notes)

작업자가 원본 프로필의 `repos.notes`에 남기는 관리자 진단 메모다. 아래 시간/실패 뒤 부분 결과에 관한 메모는 구판 프로필과 유한 함수 호환용이다. 새 전체 계정 작업은 필수 분석을 마치지 못하면 실패하며, 이전 프로필을 보존한다.

- `포크 레포 {n}개는 뺌` — 구판 프로필에 남아 있을 수 있는 기록. 새 검색은 공개 포크도 후보로 분석한다.
- `커밋 검색을 하지 못해 남의 레포를 다 찾지 못함` — 구판 프로필 기록. 새 전체 검색은 같은 요청을 재시도하거나 명시적으로 실패한다.
- `레포가 많아 최근 40개만 봄` — 구판 프로필 기록. 새 검색에는 40개 제한이 없다.
- `시간 상한에 닿아 레포 {n}개는 받지 못함` — `_clone_all`(analyze.py) · 받기 몫(「Claude 임시값」 `CLONE_SHARE`)이 1분(「Claude 임시값」 `CLONE_MIN_S`)보다 적게 남았을 때, 또는 받기 몫에서 끊긴 clone이 있을 때(받는 중에 받기 몫이 다 됨. 받기 실패로 세지 않는다). `{n}`은 그 레포와 뒤의 레포 수
- `디스크 여유가 모자라 레포 {n}개는 받지 못함` — `NOTE_DISK_CLONE`(analyze.py) · 받기 전 남은 공간에서 그 레포의 예상 크기를 뺀 값이 2GiB(「Claude 임시값」 `DISK_FLOOR`)보다 작거나, 받는 중 남은 공간이 2GiB 밑으로 내려갔을 때. `{n}`은 그 레포와 뒤의 레포 수
- `레포 {n}개는 받지 못함` — `_clone_all`(analyze.py) · 받기(clone)가 실패한 레포가 있을 때
- `시간 상한에 닿아 레포 {n}개는 색인하지 못함` — `_index`(analyze.py) · 색인 몫(「Claude 임시값」 `INDEX_SHARE`)이 다 되어 색인을 멈췄을 때
- `디스크 여유가 모자라 레포 {n}개는 색인하지 못함` — `NOTE_DISK_INDEX`(analyze.py) · 색인 중 남은 공간이 2GiB(「Claude 임시값」 `DISK_FLOOR`) 밑으로 내려가 색인을 멈췄을 때
- `레포 {n}개는 색인하지 못함` — `_index`(analyze.py) · 색인이 실패한 레포가 있을 때
- `큰 레포 {n}개는 파일을 받지 못함` — `_index`(analyze.py) · 큰 레포(400MB 넘음, 「Claude 임시값」 `BIG_KB`)에서 내 경로의 파일을 받지 못했을 때
- `큰 레포에서 내 줄을 세지 못한 파일 {n}개` — `_index`(analyze.py) · 큰 레포에서 내 줄을 세지(blame) 못한 파일이 있을 때
- `규칙 적용 실패: <이름>` — `_rules`·`_drop_broken_vars`(analyze.py) · 추출기(`<이름>`: `cat_prog_deploy`·`cat_backend_a`·`cat_backend_b`·`cat_db`·`cat_de`·`cat_fe`·`cat_ai`)가 오류로 끝났거나, 그 추출기가 반쯤 쓴 결과를 지웠을 때
- `시간 상한에 닿아 규칙 {n}개는 적용하지 못함` — `_rules`(analyze.py) · 규칙 적용 몫(「Claude 임시값」 상한 4분 전까지)에 끝내지 못했거나 시작하지 못한 추출기가 있을 때
- `규칙 마무리 실패` — `_finish`(analyze.py) · 마무리(s2_final)가 실패했을 때
- `규칙 마무리 실패: <키>` — `_finish`(analyze.py) · 마무리 결과 `final-<키>.json`(`<키>`: `prog`·`deploy`·`backend_a`·`backend_b`·`de`·`db`·`fe`·`ai`)이 깨졌거나 그 카테고리를 마무리하지 못했을 때

### 공고 화면

공고 상세 '역량 분석' 탭의 레이더(`SavedLevelRadar`)가 `GET /api/jobs/my-levels`의 LV_STAT 2판 답(`axes`가 있는 답)으로 그리는 글이다. `axes`가 없는 답(RDS·체험 화면)에는 나오지 않는다. `<축 이름>`은 팀 카테고리 이름(`frontend/lib/skill-categories.ts`의 `name`)이다. 레이더와 접근성 설명에는 모름 줄 수·프로필 내부 라벨·기술별 계산 안내를 싣지 않는다.

- `경쟁자 평균({n}명)` — 범례(saved-level-radar.tsx `legendLabel`) · 파란 선이 있을 때: 답의 `reference`가 있고 모든 축에 그 값이 있을 때. `{n}`은 `reference.count`
- `경쟁자 평균` — 파란 선의 점 이름(saved-level-radar.tsx `competitorLabel`) · 파란 선이 있을 때. 점의 글(툴팁)은 `경쟁자 평균 LV {n}`
- `경쟁자가 3명 이상이면 비교선이 보입니다` — `noCompetitors`(saved-level-radar.tsx) · 축이 하나 이상인데 파란 선이 없을 때
- `이 공고의 요건 줄은 아직 매핑 전이에요.` — `notMappedYet`(personal-job-comparison.tsx) · 답의 `mapping.status`가 `not_mapped_yet`일 때 빈 결과 안내와 함께 보인다
- `, 경쟁자 평균 LV {n.n}` — 레이더 설명(saved-level-radar.tsx `description`, svg의 aria-label·desc) · 파란 선이 있을 때 축마다 `<축 이름>: 내 LV {n.n}` 뒤에
- ` (경쟁자 평균 {n.n})` — 숫자 줄(saved-level-radar.tsx) · 축이 3개 미만이라 차트 대신 `<축 이름> LV {n.n}`을 보일 때, 파란 선이 있을 조건이면 축마다 그 뒤에

### 매핑 점검

매핑 점검 API(`## 매핑 점검 (웹)`의 숫자 API와 관리자 줄 목록 API)가 `{"error": "<글>"}`로 주는 글이다. 401·404 글은 위 `### 웹 API 오류(error)`의 `signIn`·`switchedOff`다.

- `매핑 점검 숫자를 불러오지 못했어요.` — `GET`(mapping/route.ts `unexpected`) · GET 500: 세션이나 점검 숫자(`lines/report.json`)를 읽다 예상하지 못한 오류(DB, 파일 권한, 그 자리가 폴더 등)가 났을 때
- `관리자만 접근할 수 있습니다.` — 매핑 점검 숫자·줄 목록 GET 403. 서버가 보고서나 목록을 읽기 전에 관리자 권한을 확인한다
- `조회 조건을 확인해 주세요.` — `badQuery`(mapping/lines/route.ts) · 줄 목록 GET 400: `status`가 `excluded_none`·`undecided`·`failed`가 아니거나 `offset`이 0~100000 정수가 아닐 때
- `매핑 줄 목록을 불러오지 못했어요.` — `GET`(mapping/lines/route.ts `unexpected`) · 줄 목록 GET 500: 세션·역할·공고 색인·줄 기록을 읽다 예상하지 못한 오류(DB, 파일 권한, 그 자리가 폴더 등)가 났을 때

### 관리자 매핑 화면

`/admin?tab=lv-mapping`이 그리는 글이다. 관리자만 열고, 스테이징 스위치가 꺼진 서버에서는 404다. 관리자 탭 목록에는 넣지 않는다. 파일은 `frontend/components/admin/lv-mapping-board.tsx`와 `frontend/lib/lv-stat/mapping-view.ts`다. 위 `### 매핑 점검`의 API 글(`error`)은 받은 그대로 보인다. 답에 글이 없으면(끊김·JSON 아님) 그 API의 500 글(`매핑 점검 숫자를 불러오지 못했어요.`·`매핑 줄 목록을 불러오지 못했어요.`)을 보인다.

- `LV 공고 줄 매핑` — 제목(lv-mapping-board.tsx) · 화면을 그릴 때. 화면 영역 이름(aria-label)도 같다
- `불러오는 중…` — 읽는 글(lv-mapping-board.tsx) · 점검 숫자나 줄 목록을 읽는 동안 그 자리에
- `아직 매핑 점검 숫자가 없어요.` — 숫자 자리(lv-mapping-board.tsx) · 숫자 API의 `report`가 null일 때

숫자 줄 11개(mapping-view.ts `mappingSummaryLines`)는 `report`가 있을 때 숫자 자리에 아래 차례로 한 줄씩 보인다.

- `공고 {n}개 · 줄 {n}개` — 숫자 줄 1 · `postings`·`lines`
- `매핑 {n}줄 ({n.n}%) · 뺀 줄 {n}줄은 매핑률 분모에서 뺌` — 숫자 줄 2 · 매핑률 = `mapped` ÷ (`mapped` + `undecided` + `failed`), 소수 첫째 자리(0.1 단위 반올림). 분모가 0이면 `({n.n}%)` 자리에 `(—)`. 뺀 줄 = `excluded_qsh` + `excluded_none`
- `뺀 줄: 코드 품질·보안·임베디드 {n} · 카테고리 변수에 해당하지 못함 {n}` — 숫자 줄 3 · `excluded_qsh`·`excluded_none`
- `못 정한 줄 {n} · 실패한 줄 {n}` — 숫자 줄 4 · `undecided`·`failed`
- `이유별 줄: <이유> {n} · …` — 숫자 줄 5 · `byCause`에서 0이 아닌 이유. 아래 이유 이름을 그 차례로 쓰고, 모르는 키는 그 뒤에 report의 키 차례로 키 그대로 쓴다. 모두 0이거나 없으면 `이유별 줄: 없음`
- `출처: 팀 자료 {n} · 규칙 {n} · LLM {n}` — 숫자 줄 6 · `bySource`(`team`·`rule`·`llm`, mapped 줄만 셈)
- `카테고리별 줄: 프로그래밍 언어 활용 {n} · 운영 배포 {n} · 백엔드 개발 {n} · 데이터 엔지니어 {n} · 데이터베이스 {n} · 프론트엔드 앱 {n} · AI 기술 {n}` — 숫자 줄 7 · `byCategory`(`L`·`O`·`B`·`E`·`D`·`F`·`A`). 0도 쓴다. 이름은 s2/calc.py `NAMES`다
- `자주 나온 이름: <이름> {n} · …` — 숫자 줄 8 · `topNames` 차례. 없으면 `자주 나온 이름: 없음`
- `마지막 실행: 목록 {n}개(다 받음) · 상세 실패 {n}개 · 남은 공고 {n}개 · 다 끝남` — 숫자 줄 9 · `listed`·`postingsFailed`·`postingsPending`. `listComplete`가 거짓이면 `(다 받음)` 자리에 `(일부만 받음)`. 끝 글은 `run.complete`만 본다: 거짓이면 `다 끝남` 자리에 `다 끝나지 않음`(끝까지 돌았어도 상세 실패가 있으면 거짓이다)
- `LLM {n}번(Sonnet {n} · Haiku {n}) · ${n.nnnn} / $<상한>` — 숫자 줄 10 · `llm.calls`, `llm.byModel` 중 이름이 `claude-sonnet-`·`claude-haiku-`로 시작하는 모델의 `calls` 합, `llm.usd`(소수 넷째 자리), `<상한>`은 `capUsd` 그대로. `capReached`가 참이면 끝에 ` · 상한에 닿아 멈춤`
- `LLM을 기다리는 줄 {n} · 예상 ${n.nnnn}` — 숫자 줄 11 · `llm.pendingLines`·`llm.estimateUsd`(소수 넷째 자리)

이유 이름(숫자 줄 5가 쓰는 차례)이다.

- `LLM 꺼짐` — 이유 `llm_off`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `키 없음` — 이유 `no_key`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `SDK 없음` — 이유 `no_sdk`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `$10 상한` — 이유 `cap_reached`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `키 거절` — 이유 `key_rejected`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `호출 실패` — 이유 `api_error`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `답 모양이 틀림` — 이유 `bad_output`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때
- `LLM 거절` — 이유 `refusal`(mapping-view.ts `lineCauseLabels`) · 숫자 줄 5에서 그 이유가 0이 아닐 때

줄 목록(`GET /api/lv-stat/mapping/lines`)의 글이다. 줄 글은 API가 그때 백엔드에서 찾아 준 글(`text`)을 그대로 보인다.

- `카테고리 변수에 해당하지 못함` — 상태 단추(mapping-view.ts `lineStatusLabels`, `excluded_none`) · 화면을 그릴 때. 처음 고른 단추다. 단추를 누르면 그 종류의 첫 쪽을 읽는다
- `못 정한 줄` — 상태 단추(mapping-view.ts `lineStatusLabels`, `undecided`) · 화면을 그릴 때
- `실패한 줄` — 상태 단추(mapping-view.ts `lineStatusLabels`, `failed`) · 화면을 그릴 때
- `줄 상태` — 상태 단추 묶음 이름(lv-mapping-board.tsx, aria-label) · 화면을 그릴 때
- `줄 글을 불러오지 못했어요.` — 줄 글 자리(lv-mapping-board.tsx) · 그 줄의 `text`가 null일 때
- `<출처> · 공고 {n}개` — 줄마다(lv-mapping-board.tsx) · `<출처>`는 `팀 자료`·`규칙`·`LLM`(mapping-view.ts `lineSourceLabels`), `{n}`은 `postingCount`
- `공고 <번호>` — 공고 링크(lv-mapping-board.tsx) · 줄의 `postings`(3개까지)마다. `<번호>`는 `jobId`의 `be:` 뒤이고, 링크(`href`)는 새 탭에서 연다
- `해당하는 줄이 없어요.` — 줄 목록(lv-mapping-board.tsx) · 그 종류의 줄이 없을 때(`total` 0)
- `LV 공고 줄 페이지` — 쪽 넘김 이름(lv-mapping-board.tsx, `ListPagination`의 aria-label) · 줄 목록 아래. 쪽마다 20줄
- `다시 시도` — 단추(lv-mapping-board.tsx) · 점검 숫자나 줄 목록을 읽지 못해 그 오류 글을 보일 때 그 아래에. 누르면 그것만 다시 읽는다

## 공고 줄 기록 (lines/)

작업자의 줄 매핑(`mapping.py`)이 스테이징 공고의 필수·우대 줄마다 카테고리·이름·종류·갈래를 정해 쓰고, 웹은 읽기만 한다. 줄 분류 규칙은 설계 [../docs/superpowers/specs/2026-11-28-lv-posting-mapping-design.md](../docs/superpowers/specs/2026-11-28-lv-posting-mapping-design.md) 3장과 `classify.py`·`llm.py`의 머리 설명에 있다.

### 폴더와 권한

- 작업자의 `--data-dir`(`<CAREER_DATA_DIR>/lv-stat`) 아래 `lines/`다. 폴더는 0700, 파일은 0600이다. 쓰기는 같은 폴더의 임시 파일(`.`으로 시작)에 다 쓰고 fsync한 뒤 `rename`으로 바꾼다. 읽는 쪽은 `.`으로 시작하는 파일을 읽지 않는다.
- `lines/`의 파일은 `<lineKey>.json`(줄 기록, 이름 `^[0-9a-f]{64}\.json$`)·`postings.json`(공고 색인)·`report.json`(점검 숫자)뿐이다. `lists.json`은 없다(관리자 줄 목록은 색인과 기록으로 그때 만든다).
- 비용 기록은 `<data-dir>/llm-spend.json`(0600), 매핑 잠금은 `<data-dir>/.mapping.lock`(0600)이다.
- 공고 글(회사·제목·링크·줄 글)을 담을 칸은 어느 파일에도 없다. 줄 기록과 색인은 쓰기에서 정한 칸 밖의 칸을 막는다. 작업자 로그에도 수·공고 번호·예외 종류만 남긴다. 줄 글은 관리자 줄 목록(웹)만 그때 백엔드에서 읽어 보이고 저장하지 않는다.

### lineKey

1. NFC로 바꾼다.
2. Unicode White_Space 25자의 묶음을 한 칸으로 바꾼다. 25자는 U+0009–000D, 0020, 0085, 00A0, 1680, 2000–200A, 2028, 2029, 202F, 205F, 3000이다.
3. 앞뒤의 U+0000–U+0020을 지운다.
4. UTF-8로 바꿔 sha256의 소문자 16진수 64자로 낸다. 남은 글이 비면 키가 없다(그 줄은 뺀다).

- 백엔드 `SkillCategoryService.fingerprint`(NFC → 공백 묶음을 한 칸 → `trim()` → `getBytes(UTF_8)`)와 같은 키다. 짝 없는 surrogate는 백엔드처럼 `?`로 바꿔 잰다.
- 줄 항목의 글 그대로(앞에 `[모집 단위]`를 붙이기 전)로 잰다.
- 웹은 JS `trim()`·`\s`·Python `isspace()`의 목록을 쓰지 않는다. 이 25자와 U+0000–0020을 이스케이프(`\u{XXXX}`·`\xHH`, u 깃발)로 적은 정규식을 쓴다(정규식 리터럴 안에 날 U+2028을 넣으면 SyntaxError).
- 시험 값은 아래 표 하나다. A2 `tests/test_lines.py`의 `VECTORS`와 같은 19행, 같은 차례이고, `tests/test_mapping.py`가 이 표를 `VECTORS`와 맞춰 본다. 웹(C9)도 이 표를 따른다. 특수 글자는 모두 Python 이스케이프(`\xHH`·`\U0000XXXX`)로 적었다. JS에서는 같은 글자를 `\u{XXXX}`·`\xHH`로 쓴다. '의 NFD'는 그 글을 NFD로 바꾼 것이다.

| # | 줄 글(Python 이스케이프) | lineKey |
|---|---|---|
| 1 | `"Java 기반 백엔드 개발 경험"` | `50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec` |
| 2 | `"  Java\t기반 백엔드\n\n개발\U00003000경험 "` | `50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec` |
| 3 | `"자바 개발 경험"` | `8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd` |
| 4 | `"자바 개발 경험"`의 NFD | `8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd` |
| 5 | `" Java\U00003000/\t Spring\n경험 "` | `d8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35` |
| 6 | `"Java / Spring 경험"`의 NFD | `d8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35` |
| 7 | `"a b"` | `c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65` |
| 8 | `"a\x85b"` | `c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65` |
| 9 | `"a\xa0b"` | `c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65` |
| 10 | `"a\U00002028b"` | `c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65` |
| 11 | `"a\x1fb"` | `f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13` |
| 12 | `"\x01Java"` | `c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d` |
| 13 | `"Java"` | `c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d` |
| 14 | `"\xa0Java\U00002028"` | `c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d` |
| 15 | `"a\U0000feffb"` | `47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7` |
| 16 | `"a\U0000200bb"` | `8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884` |
| 17 | `"\U0000200bReact 경험"` | `58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4` |
| 18 | `"React 경험"` | `842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89` |
| 19 | `" \t\n"` | 키 없음 |

- 11: U+001F는 White_Space가 아니라 그대로 남는다. 12–14: 앞뒤의 U+0000–0020은 지운다(Java `trim()`). 앞뒤의 특수 공백은 한 칸이 된 뒤 지워진다. 15–17: U+FEFF·U+200B(폭 없는 공백)는 White_Space가 아니라 그대로 남는다.
- 표 밖의 시험 값(짝 없는 surrogate): `"합성 줄 " + chr(0xD800) + " 끝"`의 키는 `"합성 줄 ? 끝"`의 키 `aaa190db434ea29502b543ef30c14bcf2806447008da3f03cc594460de2ce1b7`이고, `"합성 " + chr(0xDC00) + chr(0xD800) + " 줄"`(거꾸로 놓인 반쪽 둘)은 `"합성 ?? 줄"`의 키 `2be8761805016809a6b174a5dba46f18591b25822972aca3db0367cdf449c5ac`다. 앞뒤를 지운 뒤 짝 없는 반쪽을 하나마다 `?`로 바꾸고, 짝이 맞는 둘(그림 글자 등)은 그대로 둔다(웹은 u 깃발 정규식 `\p{Cs}`로 바꾼다. Node의 UTF-8은 그대로 두면 U+FFFD로 잰다). 이 값은 위 표에 넣지 않는다: 표는 `lines.line_key`의 `VECTORS`이고, `line_key`는 이런 글에 UnicodeEncodeError를 내며 `?`로 바꾸는 것은 `backend_api._key`다. 작업자 `tests/test_backend_api.py`(`KQ`)와 웹 `tests/lv-stat-lines-contract.spec.ts`의 `line key`가 이 값을 본다.

### 줄 기록 `lines/<lineKey>.json`

```json
{"schema": "lv-stat-line/1", "lineKey": "<64 hex>", "mapVersion": "<dictVersion>/<rulesVersion>",
 "status": "mapped|excluded|undecided|failed", "reason": "qsh|none|null",
 "categories": ["B", "O"],
 "names": [{"name": "AWS", "kind": "cloud", "category": "O", "relation": "example|choose|all|none"}],
 "kinds": [{"kind": "rdbms", "category": "D"}],
 "branches": [{"branch": "llm", "category": "A"}],
 "aiTool": false,
 "source": "team|rule|llm", "cause": "<null|llm_off|no_key|no_sdk|cap_reached|key_rejected|api_error|bad_output|refusal>",
 "attempts": 0, "mappedAt": "<ISO 8601 Z>"}
```

- 칸은 정확히 위의 열넷이다(`cause`·`attempts` 포함. cause가 없으면 null, attempts가 없으면 0). 다른 칸은 쓰지 않는다(쓰기에서 막는다). 칸이 맞지 않거나 값·일관성(아래)이 틀린 기록은 작업자가 없는 것으로 보고 다시 분류한다.
- `mapVersion`: `<정의 판 dictVersion>/<규칙 판 RULES_VERSION>`(`classify.map_version`). 정의나 규칙·LLM 지시문이 바뀌어 판이 오르면 모든 줄을 다시 분류한다.
- `categories`: L O B E D F A 중 이 줄이 재는 카테고리(CODES 차례, Q·S·H 없음).
- `names`: (이름, 카테고리)마다 한 칸이고 이름은 정의의 정규 이름이다. `relation`은 팀 요건의 관계(예시 → `example`, 택1 → `choose`, 모두 → `all`, 능력만 → `none`)다. 줄 글 훑기·LLM으로 찾은 이름도 `none`이다(아래 예약 칸은 따로). 언어 이름(kind `language`)은 줄의 모든 카테고리마다 칸이 있다(C4 규칙 2의 c ≠ L 언어). 차례는 (이름 casefold, CODES, 종류, relation)이다.
- `kinds`는 (종류, CODES), `branches`는 (BRANCHES, CODES) 차례다. kind는 정의의 30개 이름만 쓴다. kind `ai_tool`은 `kinds`에 쓰지 않고 `aiTool: true`로 쓴다.
- `source`: `team`(정의에 있는 능력('기타' 아님)의 팀 요건이 하나라도 있는 줄. 능력이 '기타'이거나 정의에 없는 요건은 그 기술 이름만 쓰고 팀 자료로 치지 않는다), `rule`(그 밖에 규칙이 정함), `llm`(LLM이 정함).
- 예약 이름 `정의에 없는 이름`(`classify.UNKNOWN_NAME`)
  - 뜻: 정의(`defs/techs.json`)에 없는 기술이 적힌 줄의 이름 칸이다. 그 기술 이름(공고 글)은 남기지 않고 이 이름으로 대신한다. 정의의 이름·별칭이 아니다. 팀 기술이면 능력의 종류(없으면 `other`)로, 능력이 줄 글로 정한 apply의 카테고리마다 한 칸을 두고, relation은 팀 관계다(같은 칸은 한 번). 능력의 칸을 둘 수 없으면(모르는 능력·'기타'·apply가 빈 능력. 보안 일반 줄로 뺀 것은 아님) 그 줄은 LLM에 묻고, LLM을 쓸 수 없으면 규칙 답의 카테고리마다 (능력의 종류, 없으면 `other`; 팀 관계) 칸을 둔다. LLM이 낸 정의에 없는 이름은 LLM이 명시한 카테고리 중 규칙의 예약 칸이 없는 곳마다 (`other`, `all`) 칸이 된다. LLM 답을 쓰면 규칙의 이름 칸·예약 칸은 LLM 답의 카테고리에 닿는 것만 남는다(LLM이 정한다).
  - 웹(C4 규칙 2): 이 이름은 `byTech`·`detectable`에 없으므로 그 칸의 값은 「모름」이다. relation이 `example`일 때만 같은 종류의 값(`byKind[kind].lv`)이 후보가 된다. 그래서 그 카테고리는 카테고리 LV 전체(규칙 5)로 점수를 내지 않는다.
  - 점검 숫자: `unknownTeamNames`가 이런 이름을 센다. 이번 실행에서 분류한 줄의 정의에 없던 팀 기술·능력 이름 수이고, 칸 없이 센 이름(모르는 능력, 보안 일반 줄의 기술)도 들어간다. LLM이 낸 이름은 세지 않는다. `topNames`에는 넣지 않는다(기술 이름이 아니다).
- `mappedAt`: 그 기록을 쓴 시각(UTC).

### status·reason·cause·attempts

- `status`
  - `mapped`: 카테고리가 하나 이상이다.
  - `excluded`: 카테고리가 없고 `reason`이 `qsh`(코드 품질·테스트·보안·임베디드만) 또는 `none`(카테고리 변수에 해당하지 못함)이다.
  - `undecided`: 규칙이 정하지 못했고 LLM을 쓸 수 없었다.
  - `failed`: 규칙이 정하지 못했고 LLM에 보냈지만 답을 쓰지 못했다.
  - `reason`은 `excluded`일 때만 있고 다른 상태에서는 null이다. `mapped`가 아니면 categories·names·kinds·branches는 []이고 aiTool은 거짓이다.
- `cause`
  - null: 규칙이나 LLM이 정했다.
  - LLM을 쓸 수 없던 까닭(UNAVAILABLE): `llm_off`(LLM 스위치 `LV_LLM_ENABLED`가 `on`이 아님) · `no_key`(키 없음) · `no_sdk`(`anthropic`을 불러오지 못함) · `cap_reached`(누계 $10에 닿음, 또는 비용 기록을 읽거나 쓰지 못해 누계를 모름) · `key_rejected`(키가 거절됨, 401·403).
  - LLM에 보냈는데 답을 쓰지 못한 까닭(FAILED, 한 실행 안에서 다시 부른 뒤): `api_error`(호출 실패) · `bad_output`(쓸 수 없는 답) · `refusal`(Haiku까지 거절).
- 일관성: `undecided` ⇒ cause가 UNAVAILABLE, `failed` ⇒ cause가 FAILED, `source: llm` ⇒ cause null, `failed`·FAILED 원인·`source: llm`이면 attempts ≥ 1. `mapped`·`excluded`인데 cause가 있으면 LLM 대신 규칙의 대체 답(예: 화면 말 → F)을 쓴 줄이다. 웹은 그 줄을 버리지 않고 그대로 점수에 쓴다.
- `attempts`: 이 mapVersion에서 이 줄을 LLM에 보낸 실행 수다. 답을 받았거나 FAILED 원인으로 끝난 실행만 1씩 센다. 규칙만으로 정한 줄, UNAVAILABLE 원인(`cap_reached`·`key_rejected` 포함)으로 남은 줄, 실행이 끊겨 기록하지 못한 줄은 늘지 않는다. mapVersion이 바뀌면 0부터 다시 센다. 점수와는 무관하다.
- 다시 보내기(작업자 시작마다, 그리고 `--map-postings`): 기록이 없거나 mapVersion이 다른 줄, cause가 UNAVAILABLE인 줄(LLM을 쓸 수 있게 됐을 때. 시도 수와 무관), cause가 FAILED이고 attempts가 3(설계 5.2 '줄마다 최대 3번', `mapping.MAX_ATTEMPTS`) 미만인 줄(LLM을 쓸 수 있을 때)을 다시 분류한다. 그 밖의 줄은 공고를 다른 줄 때문에 다시 받아도 그대로 둔다. 서버 손 실행 `--retry-failed`는 3번을 다 쓴 FAILED 줄도 보낸다. 주기 확인은 없다.

### 공고 색인 `lines/postings.json`

```json
{"schema": "lv-stat-postings/1", "updatedAt": "<ISO 8601 Z>",
 "postings": {"<postingId>": {"jobId": "be:<postingId>", "lineKeys": ["<64 hex>", "..."], "mappedAt": "<ISO 8601 Z>"}}}
```

- 공고 번호는 숫자 글이고, 공고마다 칸은 `jobId`·`lineKeys`·`mappedAt`뿐이다.
- `lineKeys`: 그 공고의 필수·우대 줄(모든 모집 단위)의 서로 다른 키를 정렬한 것이다(겹친 줄은 한 번). 줄이 없는 공고는 `[]`이다.
- 색인은 없는 기록을 가리키지 않는다. 공고는 그 공고의 모든 키에 기록이 생긴 뒤에만 들어간다.
- 상세가 404인 공고(닫힌 공고)는 뺀다. 목록에 없는 공고는 목록을 끝까지 받았고, 남은 공고가 없고, 실행이 끊기지 않았을 때만 지운다. 목록 첫 쪽을 받지 못하면 색인 파일을 다시 쓰지 않는다.
- 공고 25개(「Claude 임시값」)를 넣을 때마다, 그리고 실행 끝에 쓴다.

### 점검 숫자 `lines/report.json`

수뿐이고 글은 없다. 실행 끝마다(끊겨도) 쓴다. 색인의 서로 다른 키마다 기록을 읽어 센다.

```json
{"schema": "lv-stat-report/1", "updatedAt": "<ISO 8601 Z>", "mapVersion": "<dictVersion>/<rulesVersion>",
 "listed": 0, "listComplete": true, "postings": 0, "postingsFailed": 0, "postingsPending": 0, "lines": 0,
 "byStatus": {"mapped": 0, "excluded_qsh": 0, "excluded_none": 0, "undecided": 0, "failed": 0},
 "bySource": {"team": 0, "rule": 0, "llm": 0},
 "byCategory": {"L": 0, "O": 0, "B": 0, "E": 0, "D": 0, "F": 0, "A": 0},
 "topNames": [["Java", 0]],
 "byCause": {"llm_off": 0, "no_key": 0, "no_sdk": 0, "cap_reached": 0, "key_rejected": 0, "api_error": 0, "bad_output": 0, "refusal": 0},
 "unknownTeamNames": 0,
 "llm": {"calls": 0, "timeouts": 0, "inputTokens": 0, "outputTokens": 0, "cacheWriteTokens": 0, "cacheReadTokens": 0, "usd": 0.0,
         "byModel": {"<응답 model>": {"calls": 0, "timeouts": 0, "inputTokens": 0, "outputTokens": 0, "cacheWriteTokens": 0, "cacheReadTokens": 0, "usd": 0.0}},
         "capUsd": 10.0, "capReached": false, "pendingLines": 0, "estimateUsd": 0.0},
 "run": {"startedAt": "<ISO 8601 Z>", "finishedAt": "<ISO 8601 Z>", "complete": true}}
```

- `listed`: 목록의 공고 수(목록을 받지 못하면 0). `listComplete`: 목록을 끝까지 받았는지. `postings`: 색인의 공고 수. `postingsFailed`: 이번에 상세를 받지 못했거나 다루지 못한 공고 수(아래 '매핑 실행'). `postingsPending`: 시간 상한·연속 실패·끊김으로 이번에 받지 않은 공고 수(끊기면 그때 처리하던 공고와 그 뒤 공고). `lines`: 색인의 서로 다른 키 수.
- `byStatus`: 상태마다 줄 수(excluded는 reason으로 나눔). `bySource`·`byCategory`·`topNames`는 `mapped` 줄만 센다. `byCategory`는 그 카테고리가 있는 줄 수다. `topNames`는 이름이 나온 줄 수의 `[이름, 수]` 목록이다. 수가 큰 차례, 같으면 이름(casefold) 차례로 20개(「Claude 임시값」)이고, 예약 이름은 넣지 않는다. `byCause`: 원인 8가지마다 줄 수(상태와 무관).
- `unknownTeamNames`·`mapVersion`은 작업자만 쓰는 칸이다(웹은 옮기지 않는다).
- `llm`: 비용 기록의 누계(`calls`는 답을 받은 호출, `timeouts`는 답이 없는 클라이언트 시간 초과, `usd`는 누계 금액, `byModel`은 응답 model마다)와 `capUsd`(10.0), `capReached`(LLM을 쓸 수 없는 원인이 `cap_reached`인지. 이번 실행에서 비용 기록을 쓰지 못했어도 참)다.
  - `pendingLines`: 다음 실행이 LLM을 쓸 수 있을 때 보낼 줄 수(cause가 UNAVAILABLE인 줄 + cause가 FAILED이고 attempts < 3인 줄). 3번을 다 쓴 줄은 `byStatus`·`byCause`에만 보인다.
  - `estimateUsd`: 그 줄을 지금 누계에서 보낼 때의 추정 금액(「Claude 임시값」, `llm.estimate_usd`. Sonnet은 누계 $5까지, 그 뒤 Haiku, $10에서 멈춤). 키 없이 처음 배포한 뒤 사용자에게 알릴 금액이다.
- `run`: `finishedAt`은 매 실행 끝에 쓴다(끊겨도). `complete`는 목록을 끝까지 받았고, 남은 공고·상세를 받지 못한 공고가 없고, 끊기지 않았을 때만 참이다.

### 비용 기록 `llm-spend.json`

```json
{"schema": "lv-stat-spend/1", "totalUsd": 0.0,
 "byModel": {"<model>": {"calls": 0, "timeouts": 0, "inputTokens": 0, "outputTokens": 0, "cacheWriteTokens": 0, "cacheReadTokens": 0, "usd": 0.0}},
 "days": {"YYYY-MM-DD": {"calls": 0, "timeouts": 0, "inputTokens": 0, "outputTokens": 0, "cacheWriteTokens": 0, "cacheReadTokens": 0, "usd": 0.0}}}
```

- LLM 모듈(`llm.py`)만 쓴다. 쌓을 때마다 파일 전체를 바꿔 쓴다. 답을 받은 호출은 응답의 `model`과 `usage`로, 클라이언트 시간 초과는 그 호출의 상한으로 값을 매긴다. `days`의 날짜는 UTC다. 값표와 모델 고르기는 `llm.py` 머리 설명에 있다.
- 파일이 있는데 읽지 못하면 누계를 모르므로 LLM을 부르지 않는다(`cap_reached`). 실행 중에 쓰지 못하면 그 실행은 더 보내지 않는다(아래).

### 매핑 실행

- 작업자가 시작할 때 자식 프로세스로 한 번, 그리고 서버에서 손으로 `--map-postings [--retry-failed]`로 돈다. 매핑 잠금 `.mapping.lock`은 작업자 잠금 `.worker.lock`과 따로다(작업자가 도는 동안 그 자식이 매핑을 돌린다). 다른 매핑이 잠금을 잡고 있으면 돌지 않는다. LLM은 잠금을 잡은 뒤에만 연다(비용 기록은 한 프로세스만 쓴다).
- 차례: 목록(진행 중 공고)을 받는다 → 받을 공고(새 공고, 그리고 다시 분류할 줄이 있는 공고)의 상세를 목록 차례로 1초 간격으로 받는다 → 줄마다 규칙으로 정하고, 정하지 못한 줄은 LLM 묶음(20줄씩, `llm.BATCH`)으로 보낸다(LLM을 쓸 수 없으면 대체 답이나 `undecided`와 그 원인) → 기록·색인·점검 숫자를 쓴다. 같은 줄은 한 실행에서 한 번만 분류한다.
- 멈춤: 상세가 5번 연속 실패하거나 실행이 60분을 넘으면 멈춘다(「Claude 임시값」 1초·60분·5번·25개). 시간 상한·연속 실패·끊김(아래)으로 받지 않은 공고는 `postingsPending`이다. 404는 실패로 세지 않는다. 상세 실패는 `postingsFailed`로 세고 다음 공고로 간다. 분석 요청 대기열은 막지 않는다(작업자와 따로 돈다).
- 공고 하나를 다루다 백엔드 오류 밖의 예외(예: 상세 모양 검사를 지난 `techs[]`의 항목이 객체가 아님)가 나면 그 공고도 `postingsFailed`로 세고 다음 공고로 간다(연속 실패에는 넣지 않는다). 그 공고의 줄은 하나도 쓰지 않고 색인에도 넣지 않는다(줄을 모두 분류한 뒤에 쓴다). 같은 줄이 뒤 공고에 있으면 그 공고에서 정한다. 그래서 모양이 틀린 공고 하나가 뒤 공고를 막지 않는다. 기록 쓰기·LLM 묶음의 예외는 실행을 끊는다.
- 끊김(예외·SIGTERM): 그때까지의 색인·점검 숫자를 쓰고 잠금을 푼 뒤 끝난다. 그때 처리하던 공고(색인에 넣지 못함)와 그 뒤 공고는 `postingsPending`으로 센다(받을 공고를 다 받은 뒤 마지막 묶음에서 끊기면 0). LLM 묶음에 남아 아직 보내지 않은 줄은 기록하지 않고, 그 줄이 있는 공고도 색인에 넣지 않는다(다음 실행이 다시 한다).
- 비용 기록을 쓰지 못하면(OSError) 이번 실행에서는 LLM에 더 보내지 않는다. 그 묶음과 남은 줄은 대체 답(없으면 `undecided`)과 원인 `cap_reached`로 쓴다(다음 시작이 다시 보낸다). 로그에는 예외 종류만 남긴다.
- 작업자 로그(수만): `줄 매핑 시작: 목록 N, 받을 공고 M, LLM yes|no(원인)`, `공고 목록 실패: <예외 종류>`, `공고 상세 실패 <번호>: <예외 종류>`, `공고 처리 실패 <번호>: <예외 종류>`, `줄 매핑 끝: 공고 a/목록 b, 줄 c, 매핑 d, 뺌 e, 못 정함 f, 실패 g(시도를 다 쓴 줄 j), 공고 실패 h, 남은 공고 i`(j는 attempts 3을 다 쓴 `failed` 줄).

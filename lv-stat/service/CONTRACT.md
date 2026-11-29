# 스테이징 LV 서비스 약속 (2026-11-27 첫 판, 2026-11-28 보완)

웹(Next.js)과 분석 작업자(Python)가 같은 EC2에서 파일로 주고받는 형식이다. 결정 배경은 [../CLAUDE.md](../CLAUDE.md)의 '스테이징 LV 서비스'.

## 폴더

- 웹의 `CAREER_DATA_DIR`(스테이징 `~/career-data-staging`) 아래 `lv-stat/`를 쓴다. 작업자는 `--data-dir <CAREER_DATA_DIR>/lv-stat`로 받는다.
  - `jobs/<jobId>.json`: 분석 요청 한 건. 웹이 만들고(`queued`), 그 뒤로는 작업자만 고친다.
  - `profiles/<profileKey>.json`: 사람마다 마지막 분석 결과. 작업자만 쓴다.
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

작업자가 더하는 칸: `status`(`queued` → `running` → `done` | `failed`), `stage`(사람이 읽는 한국어 단계 이름), `progress`(`{"done": n, "total": m}`, 없으면 null), `startedAt`, `finishedAt`, `error`(실패 이유 한 줄, 한국어. 실패일 때만 있고 null로 쓰지 않는다), `profileKey`(done일 때).

- 쓰는 차례: 작업자는 프로필을 먼저 다 쓴 뒤에 요청을 `done`으로 바꾼다. 그래서 웹이 `done`을 본 때에는 그 요청의 프로필(`jobId`가 같음)이 이미 있다.
- 읽는 차례: 웹(`GET /api/lv-stat/analysis`)은 요청을 먼저, 프로필을 나중에 읽는다(함께 읽으면 `done`인 요청과 옛 프로필이 올 수 있다). 분석 칸은 요청이 `done`인데 프로필의 `jobId`가 그 요청이 아니면(없거나 다른 분석의 것) 끝나지 않은 것으로 보고 같은 간격(5초)으로 3번 더 읽는다(「Claude 임시값」). 그래도 다르면 읽기를 멈추고 `분석 결과를 불러오지 못했어요.`를 보인다. 결과를 기다리는 동안(요청이 done인데 결과가 그 요청의 것이 아니어서 더 읽는 3번) GET이 401이면 로그인 안내, 404면 칸을 그리지 않고 기다림을 바로 끝낸다(요청과 결과를 비우고 더 읽지 않는다). 그 밖의 200이 아닌 답, 모양이 맞지 않는 200(JSON이 아님 등), 연결 끊김은 더 읽는 3번 중 하나로 세고 그 글(끊김·모양이 다름은 `연결을 확인해 주세요.`)을 보이며 계속 읽는다. 3번을 다 써도 결과가 오지 않으면 읽기를 멈추고, 마지막 답이 실패였으면 그 글을, 아니면 `분석 결과를 불러오지 못했어요.`를 보인다. 칸에 다른 기다림을 더하는 작업도 이 규칙(401·404만 끝냄)을 따른다. 분석을 요청했는데 409면 그 글을 보이고 곧바로 한 번 읽어 진행 중인 요청을 따라간다. 그 글은 따라간 요청이 끝나거나(done·failed) 실패한 읽기의 글이 보이면 지워, 위의 글들을 가리지 않는다. 2판 결과가 `phase2: "running"`이면 요청이 `done`이어도 30초마다 다시 읽는다(최대 24번, 「Claude 임시값」 2단계 상한 10분 + 2분). 그사이 401·404만 기다림을 끝내고, 그 밖의 200이 아닌 답·모양이 다른 200·연결 끊김은 24번 중 한 번으로 세고 그 글을 보인다(결과와 '기술별 계산 중'은 그대로). 이 기다림은 결과가 그 요청의 것일 때만이다(아니면 위의 3번). 24번을 다 써도 그 결과가 `running`이면 읽기를 멈추고 '기술별 계산 중' 아래에 `새로 고치면 다시 확인합니다`를 보인다. 실패한 읽기는 결과를 바꾸지 않으므로 마지막 읽기가 실패였어도 같고, 그 글도 그대로 보인다. 작업자는 밀린 1단계 요청을 먼저 돌리므로 2단계가 12분보다 늦게 끝날 수 있다. 새로 고치면 첫 읽기부터 다시 24번 더 읽는다.
- 웹은 있는 프로필 파일을 모양(아래 형식, 그 사람의 것인지 포함) 때문에 버리면 서버 기록에 `LV profile ignored` 한 줄을 남긴다(경로·내용은 남기지 않음). 첫 배포에서 두 쪽 약속이 어긋나면 보이게 하려는 것이다. 웹은 `lv-stat-profile/1`과 `/2`를 모두 읽는다. 2판은 웹이 읽는 칸(`dictVersion`·`phase2`·`usedTechs`·`detectable`·`aiTool`, 카테고리마다 `byTech`·`byKind`·`byBranch`, L이 아닌 카테고리의 `byLanguage`, 그 안의 `lv`)만 모양을 본다. `aiTool`은 `prStage`(0~5 정수)와 `trace`(`true`·`false`·`null`)다. `trace`가 `null`이면 작업자가 AI 도구 흔적을 확인하지 못했다는 뜻이다(약한 흔적만 있어 LLM 확인을 기다리는 등). `trace` 칸이 없거나 `prStage`가 `null`이면 버린다(2026-11-29 고침, 약속 C3: 확인하지 못한 흔적을 '없음'으로 읽어 거짓 0을 내지 않게 `null`을 더함).
- 작업자가 다시 시작하면 `running`이던 요청은 `failed`(`작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`)로 닫는다.

- 단계 이름: `레포 찾기` · `레포 받기` · `색인` · `규칙 적용` · `계산` · `끝` · `실패`. `대기`는 파일에 쓰이지 않는다(웹이 만든 요청에는 `stage`가 없고, 화면은 그때 `대기`로 보인다).
- 작업자는 한 번에 하나만 돌리고, `createdAt`이 이른 것부터 집는다.
- 웹은 사용자마다 `queued`·`running`인 요청을 하나만 두고, 전체 `queued`가 20건이면 더 받지 않는다(「Claude 임시값」).
- 데모 계정(여럿이 함께 쓰는 공개 로그인)은 분석을 요청하지 못하고, 공고 화면도 프로필을 읽지 않는다(「제안」: 결과는 넣은 사람에게만 보인다). 2판부터 그 사람이 ★한 공고의 경쟁자 평균에는 이름 없이 들어간다(3명 이상일 때, 사용자 결정 2026-11-28). 분석 칸이 이를 한 줄로 알린다.

## profiles/<profileKey>.json

```json
{
  "schema": "lv-stat-profile/1",
  "method": "lv-stat-s2-20261127",
  "labels": ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
  "namespace": "staging", "subjectId": "...", "login": "...", "jobId": "...", "analyzedAt": "<ISO 8601>",
  "repos": {"found": 12, "analyzed": 11, "failed": 1, "notes": ["..."]},
  "categories": {
    "L": {"name": "프로그래밍 활용", "lv": 3.3, "unknown": 0, "languages": {"Java": 3.3, "Python": 2.0}, "best": "Java"},
    "O": {"name": "운영 배포", "lv": 1.5, "unknown": 0},
    "B": {"name": "백엔드 개발", "lv": 2.0, "unknown": 2},
    "E": {"name": "데이터 엔지니어", "lv": 0.0, "unknown": 0},
    "D": {"name": "데이터베이스", "lv": 2.7, "unknown": 0},
    "F": {"name": "프론트엔드 앱", "lv": 0.0, "unknown": 1},
    "A": {"name": "AI 기술", "lv": 0.0, "unknown": 0}
  }
}
```

- `lv`: 0.0~5.0(소수 첫째 자리). 그 카테고리의 변수가 모두 모름이면 `null`(판정 불가).
- `unknown`: 그 카테고리에서 확인하지 못한 변수·항목 수('모름 n개').
- `B`에는 `note`(한 줄 설명, 예: `백엔드 게이트 통과 레포 없음`, `백엔드 게이트를 판정하지 못함(LLM 보충 끔)`)가 더 있을 수 있다. 웹은 모르는 칸을 무시한다.
- `L.best`: 가장 높은 언어. 언어가 하나도 없으면 `null`.
- LLM 보충을 끈 판에서는 LLM 확인을 기다리는 변수를 '모름'으로 센다. 확인된 값이 0이면 평균에서 빼고, 0보다 크면 확인된 만큼으로 단계를 매긴다.
- `languages`: 언어 이름(GitHub Linguist 이름: `Java`, `Kotlin`, `Python`, `JavaScript`, `TypeScript`, `Go`, `C`, `C++`, `C#`, `Swift`, `Dart`, `Ruby`, `PHP`, `Rust`, `Scala` 등) → 그 언어의 LV.
- 팀 카테고리 코드 Q·S·H는 재지 않으므로 칸이 없다.

## 공고 줄 점수 (2판, 웹이 읽을 때 계산)

웹(`frontend/lib/lv-stat/lines.ts`)이 공고 줄 기록(`lines/<lineKey>.json`)과 프로필로 그 자리에서 계산한다. 서버와 화면이 같은 함수를 쓰고, 줄 글은 보지 않는다.

- 점수를 내는 줄: `status`가 `mapped`인 줄만 낸다(`cause`가 있는 규칙 대체 답도 같다). 그 줄의 `categories` 중 L·O·B·E·D·F·A만 한 번씩, 기록 차례로 본다.
- 카테고리 c의 값(0~5 또는 모름)은 아래 1~5번 중 처음 맞는 규칙이 정한다. '칸'은 프로필 `categories.<c>`의 맵(`byTech`·`byKind`·`byBranch`·`byLanguage`, L은 `languages`) 항목이고, 맵은 자기 키만 본다(`constructor` 같은 이름도 칸이 없는 것).
  1. 줄의 `aiTool`이 참이고 c가 A: `aiTool.prStage`가 1 이상이면 그 단계, 아니면 `aiTool.trace`가 참이면 0.5, `null`(작업자가 흔적을 확인하지 못함)이면 모름, 거짓이면 0(2026-11-29 고침, 약속 C4 1번: `trace` `null`은 0이 아니라 모름).
  2. `names`에 category가 c인 이름이 있으면 그 이름들로만 낸다. 이름마다 그 이름의 칸이 후보다: c가 L이면 `languages[이름]`, L 밖에서 kind가 `language`인 이름은 `byLanguage[이름]`, 그 밖은 `byTech[이름]`. relation이 `example`이면 같은 종류 `byKind[kind]`도 후보다(W4). 값은 모름이 아닌 후보의 최댓값이고, 모두 모름이면 모름이다.
     - 칸이 있으면 그 `lv`이고, null이면 모름이다.
     - 칸이 없으면: L의 언어는 0(안 쓴 언어). 그 밖은 그 이름이 `usedTechs`에 있으면 모름(W1), `detectable[c]`에 있으면 0, 둘 다 아니면 모름(작업자가 잴 수 없는 이름. 거짓 0을 내지 않는다).
  3. `branches`에 category가 c인 갈래가 있으면 그 갈래들의 `byBranch[갈래]`로만 낸다. 칸이 있으면 그 `lv`이고 null이면 모름(W6), 칸이 없으면 모름(W2). 둘 다 `phase2`와 관계없다. 여럿이면 2번처럼 최댓값이다.
  4. `kinds`에 category가 c인 종류가 있으면 3번과 같게 `byKind[종류]`로만 낸다.
  5. 그 밖: `categories[c].lv`와 c의 `byTech`·`byKind`·`byBranch`·`byLanguage` 값(L은 `languages` 값도) 중 가장 높은 것. `lv`가 null인 칸은 빼고, `categories[c].lv`가 null이면 모름(W3).
- 1판 프로필(`lv-stat-profile/1`)에는 기술·종류·갈래·AI 도구 값이 없다. 그래서 1~4번이 c를 정할 줄(c가 A인 AI 도구 줄, category가 c인 이름·갈래·종류가 있는 줄)의 c는 모름이고(다시 분석하면 2판 값이 나온다), 아니면 5번을 1판 칸(`categories[c].lv`, L은 `languages`도)으로 낸다.
- 행(`lineRow`, `GET /api/jobs/my-levels`의 `levels`): `keywordId` = 줄 키, `text` = `""`, `categoryCodes` = 그 줄에서 재는 카테고리, `usedCodes`·`unknownCodes` = 그중 값이 있는 것·모름인 것, `categoryValues[c]` = 값 × 20(0~100 정수, 모름이면 null), `score` = 값이 있는 카테고리의 평균 × 20(0~100 정수), `referenceScore`·`referenceKind` = null, `evaluationKind` = `CONFIRMED`, `evaluatedAt` = 프로필 `analyzedAt`. 값이 하나도 없는 줄은 행이 없다.
- 축 값(`postingAxes`): 카테고리 c마다 그 공고 줄 중 c 값을 아는 줄의 평균 × 20을 반올림한 0~100 정수(`score`), 아는 줄 수(`lines`), 모름인 줄 수(`unknownLines`). 줄이 모두 모름인 c는 축 값 없이 모름인 줄 수만 둔다(`unknownAxes`). 그 공고의 축은 둘의 키를 합친 것이고(`postingAxisCodes`, 차례 L·O·B·E·D·F·A), 프로필과 관계없이 같다.

웹 보충(약속 C4에서 '없음'의 뜻):

- W1: 이름 칸이 없는데 그 이름이 `usedTechs`에 있으면 모름이다. L의 언어는 C4대로 0이다.
- W2: 없는 `byKind`·`byBranch` 칸은 `phase2`와 관계없이 모름이다. 0은 칸이 있고 `lv`가 0일 때만 나온다. 작업자는 `done`·`cut` 프로필에 정의의 종류·갈래 칸을 모두 쓰고(쓰지 않은 것은 `lv` 0 칸 `{lv: 0, unknown: 0, repos: 0}`), 1단계·`skipped` 프로필에는 `lv` null 칸으로 쓴다. 그래서 칸이 없는 것은 그 프로필을 잰 정의 판에 그 종류·갈래가 없을 때(옛 정의 판)뿐이다(2026-11-29 고침: 전에는 `done`이면 없는 칸이 0이었다).
- W3: 5번에서 `categories[c].lv`가 null이면 그 줄의 c는 모름이다.
- W4: `example` 이름의 종류 `byKind[kind]`는 `lv`가 숫자일 때만 후보다. 칸이 없거나 `lv`가 null이면 후보가 아니다(0이 되지 않는다). 그래서 잴 수 없는 이름의 '예시' 줄은 그 종류 값이 있을 때만 값이 나고, 아니면 모름이다.
- W5: 계산은 0.1 단위 정수로 한다. `t = round(값 × 10)`, `categoryValues[c] = t × 2`, 행 `score` = `round(Σt × 2 ÷ 값이 있는 카테고리 수)`, 축 `score` = `round(Σt × 2 ÷ 아는 줄 수)`. 정확한 .5는 올림한다. 같은 줄 키는 한 번 센다. Q·S·H 등 모르는 코드는 무시한다.
- W6: `byKind`·`byBranch` 칸이 있는데 `lv`가 null이면(1단계가 null로 씀, 2단계 cut·실패 묶음) 그 후보는 `phase2`와 관계없이 모름이다. 0은 칸이 있고 `lv`가 0일 때만 나온다(3·4번, W2). 후보가 여럿이면 모름이 아닌 후보의 최댓값이고, 모두 모름이면 모름이다.

1판 문장 점수(팀 문장, `lib/lv-stat/score.ts`)는 2판 공고 화면에서 쓰지 않는다. 그 파일은 정의 파일 재료(설계 5.1)라 지우지 않는다.

## 스테이징 스위치 (웹)

작업자는 스테이징에만 있다. 웹의 분석 기능은 서버 설정 `CAREER_LV_STAT`가 정확히 `on`일 때만 켜진다(없거나 다른 값이면 꺼짐). 요청 때마다 읽는다.

- 켜는 곳: `deploy/web/deploy.sh`가 웹 서비스 파일에 `Environment=CAREER_LV_STAT=<값>`을 쓴다. 스테이징(3001번) `on`, 운영(main·3000번) `off`. 같은 이름이 그 환경의 `.env`(EnvironmentFile)에 있으면 그 값이 이긴다(systemd 규칙). 로컬 e2e(`frontend/playwright.config.ts`)와 계약 시험은 켜고 돈다.
- 꺼져 있으면: `GET`·`POST /api/lv-stat/analysis`는 세션·요청·결과 파일을 읽기 전에 404이고 데이터 폴더에 아무것도 만들지 않는다. `GET /api/lv-stat/mapping`·`/api/lv-stat/mapping/lines`는 세션을 읽기 전에 404다. `GET /api/jobs/my-levels`는 프로필을 읽지 않고 저장된 LV(RDS)만 읽는다. `/analysis`의 분석 칸은 GET이 404라 그리지 않는다(첫 GET이 답하기 전에도 그리지 않음). 공고 화면은 분석 칸 GET을 읽지 않고, my-levels를 버전 없이도 묻는다(꺼져 있으면 RDS 길이라 버전 없는 물음은 400 → 자료 없음).
- 막는 것: develop→main 병합 때 작업자가 없는 운영에 분석 기능이 나가 요청이 `queued`로 영영 남는 것.

## 매핑 점검 (웹)

공고 줄 매핑의 점검 숫자(`lines/report.json`, 수뿐이고 글은 없다)는 작업자만 쓰고 웹은 읽기만 한다.

- 숫자 API `GET /api/lv-stat/mapping`: 로그인한 회원이 읽는다. 숫자뿐이라 데모 계정도 읽는다. 비로그인·게스트는 401, 스위치가 꺼져 있으면 404(위 절)다. 답은 `{"report": <점검 숫자 또는 null>}`이고 `Cache-Control: private, no-store`다.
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
  - 줄 글(`text`): 그 쪽의 줄마다 첫 공고의 상세(`GET <BACKEND_URL>/api/postings/<번호>`. 한 번에 5초와, 그 요청의 25초에서 남은 시간 중 짧은 쪽까지 기다린다)를 공고마다 한 번, 차례로 받아 모든 모집 단위의 필수·우대 항목에서 lineKey가 같은 글을 찾는다. 저장·캐시하지 않고 서버 기록에도 남기지 않으므로 요청마다 다시 받는다. 백엔드 주소가 없으면 받지 않고 모두 null이다. 찾지 못하거나 상세를 받지 못하면 그 줄만 null이다. 받지 못하면 서버 기록 `LV posting detail failed {postingId, error}`를 남긴다(회원 id·계정 없음(공고 번호는 남김)). `error`는 상태 오류면 `Error: 백엔드 응답 <상태>`, 그 밖은 오류 이름(`TimeoutError` 등)이다. 25초를 다 쓰면 더 받지 않고, 남은 줄의 글은 null로 두고 서버 기록 `LV line text skipped {count}`(받지 않은 줄 수만)를 한 줄 남긴다. 그래서 백엔드가 멈춰도 쪽 전체가 아니라 그 줄들만 글이 빈다.
  - lineKey는 `## 공고 줄 기록 (lines/)`의 정의와 시험 값을 웹(`lineKey`)도 그대로 쓴다(표는 그 절에만 둔다).
  - 세션·역할·색인·줄 기록을 읽다가 그 밖의 오류(DB, 파일 권한, 그 자리가 폴더 등)가 나면 500 `매핑 줄 목록을 불러오지 못했어요.`이고, 서버 기록 `LV mapping lines failed`에는 오류 이름만 남긴다.

## 작업자 실행

```
python3 -I -u lv-stat/service/worker.py --data-dir <dir> [--once] [--max-minutes 20] [--poll 5] [--self-check]
```

- 환경 변수: `LV_GITHUB_TOKEN`(없어도 돈다. 없으면 GitHub API 시간당 60번 제한), `ANTHROPIC_API_KEY`(줄 분류 LLM만 씀), `LV_LLM_ENABLED`(`on`일 때만 LLM을 부름, 그 밖은 규칙만), `LV_BACKEND_URL`(유닛이 `http://127.0.0.1:18081`을 줌). 앞의 셋은 작업자 환경 파일(`~/career-data-staging/lv-worker.env`, 0600, 배포 스크립트가 씀)에서 systemd가 넣고, 비밀값은 로그에 찍지 않는다.
- Python 3.10 이상, 표준 라이브러리와 `git`만 쓴다(예외는 줄 분류 LLM 모듈의 `anthropic` 하나, 아래). 받은 레포의 코드는 실행하지 않는다.
  - 판 폴더에 `venv/.lv-ready`가 있으면 systemd는 그 venv의 python3로 작업자를 돌린다(매핑 자식도 `sys.executable`로 같은 venv). 표준 라이브러리 밖의 꾸러미는 LLM 모듈(A7)의 `anthropic`(A11 `requirements-llm.lock`, 해시 고정) 하나다. venv가 없으면 시스템 python3로 돌고 `anthropic`을 불러오지 못하므로 줄 분류는 규칙만 쓴다(원인 `no_sdk`).
- 「제안」(확인 전) 레포 찾기에서 본인 소유 레포의 내 커밋 확인(기본 브랜치)이 GitHub 오류(5xx를 3번 다시 해도 실패, 2차 한도 403 등)면 그 레포를 빼지 않고 넣고 계속한다. 첫 오류 뒤로는 그 요청에서 내 커밋 확인을 더 하지 않고 뒤의 본인 소유 레포도 확인 없이 넣는다(다시 시도는 한 번만 쓴다. 레포마다 다시 시도하면 레포 찾기가 시간 상한을 넘을 수 있다). 이때 작업자 로그에 경고 한 줄을 남긴다(오류, 확인 없이 넣은 본인 소유 레포 수. 레포 이름은 남기지 않는다). 확인 없이 넣은 레포는 기본 브랜치에 내 커밋이 없어도 받고 색인하며, 40개(「Claude 임시값」 `MAX_REPOS`) 자리를 차지한다. 색인이 내 커밋을 다시 묻고, 그래도 실패하면 `repos.failed`로 센다(`레포 {n}개는 색인하지 못함`). 호출 한도(429, 또는 403 + 남은 횟수 0)는 지금처럼 요청 실패다.
- 분석 한 건의 시간 상한은 20분이다(「Claude 임시값」). 받기는 (상한 − 마무리 4분)의 50%, 색인은 80%까지 쓰고, 규칙 적용은 상한 4분 전까지, 마무리(s2_final·계산)는 각 2분 안에 끝낸다. 시간이 모자라면 받은 만큼으로 끝내고 `repos.notes`에 '시간 상한' 메모를 남긴다. 받기 몫이 다 되어 끊긴 레포는 받기 실패로 세지 않고 '시간 상한' 메모에 넣는다.
- 400MB가 넘는 레포는 `--filter=blob:none`으로 받고, 내 커밋이 바꾼 경로의 판만 한 번에 받는다(「Claude 임시값」 400MB, 사용자 결정 2026-11-26). 「제안」(확인 전) 내 경로가 생긴 커밋에서 지워진 남의 파일의 판도 하나씩 받는다(blame이 이름 바꿈을 따라가게. 2026-11-26 결정보다 넓다). 받은 뒤에는 부분 clone 설정을 지워 더 받으러 가지 않는다(git 2.45 전 판에서도).
- 디스크 여유(「Claude 임시값」 2GiB): 작업 폴더는 운영 웹과 같은 디스크다. 받기 전마다 남은 공간에서 그 레포의 예상 크기(400MB 이하는 GitHub size, 큰 레포는 500MB(「Claude 임시값」, 2단계 실측 최대 309MB))를 뺀 값이 2GiB보다 작으면 그 레포부터는 받지 않고 `repos.notes`에 `디스크 여유가 모자라 레포 n개는 받지 못함`을 남긴다(하나도 못 받았으면 실패). 받기·색인 중에 남은 공간이 2GiB 밑으로 내려가도 그 단계를 멈춘다: 받기는 같은 메모(멈춘 레포와 뒤의 레포 수), 색인은 색인한 레포로 계속하며 `디스크 여유가 모자라 레포 n개는 색인하지 못함`. 받기 전 점검이 받기를 멈추면 작업자 로그에 경고 한 줄을 남긴다(레포 수(전체·받음·받기 실패·받지 않음), 남은 공간·그 레포를 받으면 남을 공간·남길 공간(MiB). 경로·레포 이름은 남기지 않는다).
- 메모리(「Claude 임시값」): systemd 유닛이 `MemoryHigh=400M`·`MemoryMax=512M`로 묶는다(`deploy/lv-stat/deploy_worker.sh`). 첫 배포 로그에서 서버 메모리 1905MB 중 사용 가능 751MB였고, 운영 웹·스테이징 웹·백엔드와 같은 서버이기 때문이다. 한도를 넘어 자식 프로세스(git·색인·규칙) 하나가 죽어도 작업자는 계속 돈다(`OOMPolicy=continue`). 그 단계는 실패 메모로 남고, 계산(calc)이 죽으면 그 요청은 실패한다. 다만 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수도 있다. 그러면 systemd가 10초 뒤 다시 켜고(`Restart=on-failure`. `OOMPolicy=continue`라 상태는 `Result=signal`·`ExecMainStatus=9`(SIGKILL)이고, journal에 `A process of this unit has been killed by the OOM killer.` 줄이 남는다), 하던 요청은 다시 켤 때 `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`로 닫힌다.
- 멈추기: SIGTERM(`systemctl stop`)이면 받던 git·색인 자식 프로세스를 끝내고 `work/<jobId>`를 지운 뒤 종료 코드 143으로 끝난다. 유닛은 143을 성공으로 보므로(`SuccessExitStatus=143`) 멈춘 뒤 `failed`가 아니라 `inactive`로 남는다. 그 요청은 `running`으로 남고, 다음에 켤 때 위의 다시 시작 규칙으로 닫힌다.
- `--self-check`는 배포 때 지금 데이터 폴더로 돈다. 요청을 닫거나 고치지 않고, 결과(`OK` 또는 `자체 점검 실패: …`)만 stdout에 찍는다. git 판은 찍지 않는다(배포 출력이 공개 CI 로그에 남음).

## 사용자에게 보이는 글

사용자가 보는 글의 단일 목록이다. 글을 더하거나 바꾸는 작업은 이 절도 고친다(다른 화면의 글은 그 작업이 하위 절을 더한다). 줄 하나에 글 하나: `` - `글` — 이름(파일) · 언제 ``. `{n}`·`{n.n}`은 그때의 수, `<…>`는 그때의 값이다. 「Claude 임시값」 숫자가 든 글은 그 표시를 붙인다. 공고 글·계정 이름은 넣지 않는다.

줄의 파일: `github-lv-analysis.tsx`는 `frontend/components/analysis/`, `personal-job-comparison.tsx`·`saved-level-radar.tsx`는 `frontend/components/jobs/`, `analysis/route.ts`·`mapping/route.ts`·`mapping/lines/route.ts`는 `frontend/app/api/lv-stat/`, `lv-route.ts`·`lv-stat.ts`·`store.ts`는 `frontend/lib/server/`, `worker.py`·`analyze.py`·`s2/ghapi.py`·`s2/calc.py`는 `lv-stat/service/` 아래에 있다.

### 분석 칸

`/analysis`의 분석 칸이 그리는 글이다. 아래 웹 API 오류·요청 실패 글·레포 메모는 받은 그대로 보인다.

- `GitHub 계정으로 공고별 LV 보기` — 제목(github-lv-analysis.tsx) · 칸을 그릴 때(첫 GET이 답한 뒤. 404면 그리지 않는다)
- `분석이 끝나면 공고 상세의 레이더 차트에 공고마다 LV가 나와요.` — 안내(github-lv-analysis.tsx) · 칸을 그릴 때
- `★한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)` — 경쟁자 안내(github-lv-analysis.tsx) · 칸을 그릴 때 안내 다음 줄에(로그인 안내·입력 칸 모두). 그 사람의 2판 결과가 그 사람이 ★한 공고의 경쟁자 평균(`GET /api/jobs/my-levels`의 `reference`)에 이름 없이 들어간다는 뜻이다
- `로그인, 회원가입` — 로그인 링크(github-lv-analysis.tsx) · GET·POST가 401일 때. 그 앞에 401의 글(`로그인이 필요합니다.`)을 보인다
- `https://github.com/아이디` — 입력 예시(github-lv-analysis.tsx) · 로그인한 회원의 입력 칸
- `분석 시작` — 단추(github-lv-analysis.tsx) · 로그인한 회원. 주소가 비었거나 보내는 중·진행 중이면 누를 수 없다
- `다시 시도` — 단추(github-lv-analysis.tsx) · 요청이 `failed`일 때(같은 주소로 다시 요청한다)
- `대기` — 진행 글(github-lv-analysis.tsx `progressText`) · 요청이 queued·running인데 `stage`가 없을 때(웹이 막 만든 요청)
- `<단계> (<done>/<total>)` — 진행 글(github-lv-analysis.tsx `progressText`) · 요청이 queued·running일 때. `progress`가 없으면 `<단계>`만. `<단계>`는 작업자가 쓴 `stage`(`레포 찾기`·`레포 받기`·`색인`·`규칙 적용`·`계산`)
- `<계정> · <분석 시각> 분석` — 요약 첫 줄(github-lv-analysis.tsx) · 결과가 있을 때(그 요청의 결과를 기다리는 중이 아니면). `<분석 시각>`은 한국 시각(`2026. 11. 28. 09:05` 꼴)
- `레포 {n}개 찾음 · 분석 {n}개 · 실패 {n}개` — 요약 레포 줄(github-lv-analysis.tsx) · 결과가 있을 때. 그 아래에 레포 메모를 한 줄씩 보인다
- `<카테고리 이름> LV {n.n}` — 요약 목록(github-lv-analysis.tsx) · 결과가 있을 때 카테고리 7개마다(`lv`, 소수 첫째 자리). `<카테고리 이름>`은 프로필 `name`(s2/calc.py `NAMES`: `프로그래밍 활용`·`운영 배포`·`백엔드 개발`·`데이터 엔지니어`·`데이터베이스`·`프론트엔드 앱`·`AI 기술`)
- `판정 불가` — 요약 목록(github-lv-analysis.tsx) · 그 카테고리의 `lv`가 null일 때 `LV {n.n}` 자리에
- `모름 {n}개` — 요약 목록(github-lv-analysis.tsx) · 그 카테고리의 `unknown`이 1 이상일 때 그 줄 끝에 가운뎃점 뒤로
- `2단계 규칙 · LLM 보충 끔 · 제안 기준 · 본인 확인 안 됨` — 라벨 줄(analyze.py `LABELS`) · 결과가 있을 때 요약 끝에. 분석 칸은 프로필 `labels`를 가운뎃점으로 이어 보인다
- `다시 분석하면 기술별 역량이 나옵니다` — `lvProfileHints.reanalyse`(saved-level-radar.tsx) · 결과가 1판(`lv-stat-profile/1`)일 때 요약의 라벨 줄 아래에(github-lv-analysis.tsx `profileHints`)
- `기술별 계산 중` — `lvProfileHints.computing`(saved-level-radar.tsx) · 결과가 2판이고 `phase2`가 `running`일 때 요약의 라벨 줄 아래에(`profileHints`). 30초마다 다시 읽는 동안과 읽기를 멈춘 뒤 모두 보인다
- `새로 고치면 다시 확인합니다` — `refreshHint`(github-lv-analysis.tsx) · 그 요청의 2판 결과를 24번(「Claude 임시값」 `phase2Reads`) 더 읽어도 `phase2`가 `running`이라 읽기를 멈췄을 때 `기술별 계산 중` 아래에
- `연결을 확인해 주세요.` — `offline`(github-lv-analysis.tsx) · 분석 요청(POST)이 끊겼을 때, 결과나 2단계(기술별 계산)를 기다리는 중 GET이 끊겼을 때, 답에 오류 글(`error`)이 없을 때, GET 200의 모양이 맞지 않을 때(JSON이 아님 등)
- `분석 결과를 불러오지 못했어요.` — `resultLost`(github-lv-analysis.tsx) · 요청이 done인데 3번(「Claude 임시값」 `extraReads`) 더 읽어도 그 요청의 결과가 오지 않고 마지막 답이 실패가 아닐 때. GET 500의 글과 같다
- `실패` — 요청 실패 글 자리(github-lv-analysis.tsx) · 요청이 `failed`인데 `error`가 없을 때

### 웹 API 오류(error)

`GET`·`POST /api/lv-stat/analysis`가 `{"error": "<글>"}`로 주는 글이다. 분석 칸은 받은 그대로 보인다(404면 칸을 그리지 않는다). 아래 `signIn`(401)과 `switchedOff`(404) 두 글은 `/api/lv-stat/` 아래 모든 route(분석·매핑 점검 숫자·매핑 줄 목록)가 같이 쓴다(lv-route.ts).

- `로그인이 필요합니다.` — `signIn`(lv-route.ts) · GET·POST 401: 로그인하지 않았거나 게스트일 때. 분석 칸은 이 글 뒤에 `로그인, 회원가입`을 보인다
- `GitHub 계정 주소를 넣어 주세요. 예: https://github.com/아이디` — `urlHelp`(analysis/route.ts) · POST 400: 주소가 `https://github.com/<아이디>[/<레포>][/]` 꼴이 아닐 때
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

작업자가 프로필 `repos.notes`에 남기는 메모다. 분석 칸은 요약의 레포 줄 아래에 남긴 차례대로 한 줄씩 보인다.

- `포크 레포 {n}개는 뺌` — `discover`(analyze.py) · 본인 소유 레포 중 포크가 있을 때(포크는 분석하지 않는다)
- `커밋 검색을 하지 못해 남의 레포를 다 찾지 못함` — `NOTE_SEARCH`(analyze.py) · 커밋 검색(`_searched`)이 GitHub 호출 한도나 오류로 멈췄을 때(찾은 만큼으로 계속한다)
- `레포가 많아 최근 40개만 봄` — `discover`(analyze.py) · 분석할 레포가 40개(「Claude 임시값」 `MAX_REPOS`)보다 많을 때(최근 push 순으로 자른다)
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

공고 상세 '역량 분석' 탭의 레이더(`SavedLevelRadar`)가 `GET /api/jobs/my-levels`의 LV_STAT 2판 답(`axes`가 있는 답)으로 그리는 글이다. `axes`가 없는 답(RDS·체험 화면)에는 나오지 않는다. `<축 이름>`은 팀 카테고리 이름(`frontend/lib/skill-categories.ts`의 `name`)이다.

- `경쟁자 평균({n}명) · 본인 확인 안 됨` — 범례(saved-level-radar.tsx `legendLabel`) · 파란 선이 있을 때: 답의 `reference`가 있고 모든 축에 그 값이 있을 때(라벨 줄이 있어도 그린다). `{n}`은 `reference.count`
- `경쟁자 평균` — 파란 선의 점 이름(saved-level-radar.tsx `competitorLabel`) · 파란 선이 있을 때. 점의 글(툴팁)은 `경쟁자 평균 LV {n}`
- `경쟁자가 3명 이상이면 비교선이 보입니다` — `noCompetitors`(saved-level-radar.tsx) · 축이 하나 이상인데 파란 선이 없을 때
- `모름: <축 이름> {n}줄 · …` — 모름 줄(saved-level-radar.tsx) · 축의 `unknownLines`가 1 이상이거나 `unknownAxes`에 카테고리가 있을 때. 카테고리 차례로 한 줄에 둔다. 빈 차트에도 보인다
- `다시 분석하면 기술별 역량이 나옵니다` — `lvProfileHints.reanalyse`(saved-level-radar.tsx) · 답의 `profileVersion`이 1일 때 라벨 줄 아래에(personal-job-comparison.tsx `levelHints`). 빈 차트에도 보인다
- `기술별 계산 중` — `lvProfileHints.computing`(saved-level-radar.tsx) · 답의 `phase2`가 `running`일 때 라벨 줄 아래에(`levelHints`). 빈 차트에도 보인다
- `이 공고의 요건 줄은 아직 매핑 전이에요.` — `notMappedYet`(personal-job-comparison.tsx) · 답의 `mapping.status`가 `not_mapped_yet`일 때 라벨 줄 아래에(`levelHints`). 행·축이 없어 빈 차트와 함께 보인다
- `, 경쟁자 평균 LV {n.n}` — 레이더 설명(saved-level-radar.tsx `description`, svg의 aria-label·desc) · 파란 선이 있을 때 축마다 `<축 이름>: 내 LV {n.n}` 뒤에
- `, 모름 {n}줄` — 레이더 설명(saved-level-radar.tsx `description`) · 그 축의 `unknownLines`가 1 이상일 때 그 축 설명 끝에
- ` (경쟁자 평균 {n.n})` — 숫자 줄(saved-level-radar.tsx) · 축이 3개 미만이라 차트 대신 `<축 이름> LV {n.n}`을 보일 때, 파란 선이 있을 조건이면 축마다 그 뒤에

### 매핑 점검

매핑 점검 API(`## 매핑 점검 (웹)`의 숫자 API와 관리자 줄 목록 API)가 `{"error": "<글>"}`로 주는 글이다. 401·404 글은 위 `### 웹 API 오류(error)`의 `signIn`·`switchedOff`다.

- `매핑 점검 숫자를 불러오지 못했어요.` — `GET`(mapping/route.ts `unexpected`) · GET 500: 세션이나 점검 숫자(`lines/report.json`)를 읽다 예상하지 못한 오류(DB, 파일 권한, 그 자리가 폴더 등)가 났을 때
- `관리자만 접근할 수 있습니다.` — `adminOnly`(mapping/lines/route.ts) · 줄 목록 GET 403: 로그인한 회원이 관리자(`memberRole`이 `ADMIN`)가 아닐 때(조회 조건보다 먼저 본다)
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
- `카테고리별 줄: 프로그래밍 활용 {n} · 운영 배포 {n} · 백엔드 개발 {n} · 데이터 엔지니어 {n} · 데이터베이스 {n} · 프론트엔드 앱 {n} · AI 기술 {n}` — 숫자 줄 7 · `byCategory`(`L`·`O`·`B`·`E`·`D`·`F`·`A`). 0도 쓴다. 이름은 s2/calc.py `NAMES`다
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
